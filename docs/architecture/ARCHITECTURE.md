# Architecture & Deliverables

This single document contains the three non-code deliverables the assignment asks for:

1. [System Design](#1-system-design) — end-to-end flow from reply to follow-up completion or human delegation
2. [System Components](#2-system-components) — each logical module and its role
3. [Tools, APIs & Integrations](#3-tools-apis--integrations) — external services and connectors

It then maps every spec rule to the code that enforces it, records two deliberate
interpretation decisions, and explains the database-schema authority. The longer,
phase-by-phase design narrative lives under [`docs/design/`](../design/) and is
**optional reading** — everything needed to evaluate the system is here.

---

## 1. System Design

### End-to-end flow

```
 Gmail (3 mailboxes)
        │  Pub/Sub push notification (fallback: unread polling)
        ▼
   FastAPI webhook ──enqueue──► Celery: ingest_history
                                     │ fetch new messages, persist inbound Message
                                     ▼
                            Celery: classify_thread
                                     │ OpenAI (JSON mode) + regex backstop
                                     ▼
                          Workflow state machine (FSM)
        ┌───────────────┬──────────────────┬───────────────────┬───────────────────┐
   NOT_INTERESTED   INTERESTED        INTERESTED_CONTACT      HUMAN_ESCALATION
        │           (no contact)        _SHARED                     │
      close       schedule Stage 1    save contacts          mark UNREAD,
                  (immediate ask)     + escalate             stop follow-ups
                       │
              Celery beat: send_due_followups
                       │ send Stage 1, mark thread READ
                       ▼
              auto-schedule Stage 2 (+24h nudge)
                       │
        creator replies? ──yes──► STOP: cancel Stage 2, mark UNREAD (human takes over)
                       └──no, 24h elapsed──► send Stage 2, then no further stages
```

### Lifecycle of one reply (states)

`AWAITING_REPLY → REPLY_RECEIVED → CLASSIFYING →` one of:

| Classification | Next state | Action |
|---|---|---|
| INTERESTED (no contact) | `FOLLOWUP_SCHEDULED` → `FOLLOWUP_SENT` | Send Stage 1 ask, mark read, schedule Stage 2 |
| INTERESTED_CONTACT_SHARED | `CONTACT_SHARED` → `CLOSED_COMPLETED` | Save contacts, escalate to human |
| NOT_INTERESTED | `CLOSED_NOT_INTERESTED` / `CLOSED_OPT_OUT` | Close, no follow-ups |
| HUMAN_ESCALATION / reply-after-follow-up | `ESCALATED` | Cancel pending follow-ups, mark **unread** |

Every transition is appended to `workflow_events`; the current state + stop reason
live in `workflow_states`. The whole lifecycle of any thread is reconstructable from
those two tables.

---

## 2. System Components

| Module | Path | Role |
|---|---|---|
| **Orchestrator** | `app/services/core/orchestrator.py` | Glues classify → persist → workflow → Gmail side-effects for one reply. The single entry point a worker calls. |
| **Intent classifier** | `app/services/core/intent_classifier.py` | LLM prompt + JSON parsing + regex contact extraction. 5 intents; regex augments/validates the LLM. |
| **Workflow state machine** | `app/services/core/workflow_service.py` | Validated FSM transitions, stop conditions, follow-up scheduling. |
| **Gmail service** | `app/services/external/gmail_service.py` | Send/receive, read/unread labels, OAuth refresh, Pub/Sub watch, history sync. |
| **OAuth service** | `app/services/external/oauth_service.py` | Google OAuth token lifecycle. |
| **Repositories** | `app/repositories/` | One per aggregate (threads, followups, workflow, audit, llm, …) — isolates DB access. |
| **Workers** | `app/workers/` | Celery tasks: ingest history, classify thread, send due follow-ups, cleanup. |
| **Models** | `app/models/domain.py` | SQLAlchemy ORM — the authoritative runtime schema. |

---

## 3. Tools, APIs & Integrations

| Concern | Choice | Why |
|---|---|---|
| **Database** | PostgreSQL | Relational integrity, JSONB audit payloads, range partitioning for high-volume event/message logs. |
| **API layer** | FastAPI | Async; receives the Gmail Pub/Sub push webhook. |
| **Async processing** | Celery + Redis | Decouples ingest → classify → follow-up; gives concurrency (≥10 in flight), retries, and a timed beat scheduler for the 24h nudge. |
| **Intent classification** | OpenAI Chat Completions, JSON mode (`gpt-4o-mini` default) | Nuanced intent; `response_format=json_object` + few-shot prompt for structured output. Deterministic regex backstop catches phone/address the LLM misses. |
| **Email** | Gmail API (OAuth2) | Multi-mailbox send/receive, `threads.modify` for read/unread, `users.watch` push + `history.list` incremental sync. |
| **Phone parsing** | `phonenumbers` | Normalises detected numbers to E.164. |

External integration surface: **Gmail API**, **Google OAuth2 / Pub/Sub**, **OpenAI API**.

### Meeting the constraints

- **3 mailboxes** — each is an `email_accounts` row; a thread is keyed by
  `(gmail_thread_id, email_account_id)`, so the same Gmail thread id across mailboxes
  never collides.
- **600+ replies/day, ≥10 concurrent** — Celery workers process threads in parallel
  (queues: `gmail`, `classification`, `followups`); the webhook only enqueues, so
  ingestion never blocks.
- **Async, ≤2 min/reply** — classification and sending are out-of-band Celery tasks
  with retry/backoff.

---

## 4. Spec rule → code

| Spec rule | Where it is enforced |
|---|---|
| Trigger: interested reply, no WhatsApp/address | `IntentClassifier` → `INTERESTED` / `CLARIFICATION_REQUIRED` with no contact detected |
| No follow-up if contact already in first reply | Regex/LLM upgrade to `INTERESTED_CONTACT_SHARED` → save + escalate, never schedules (`workflow_service.process_new_reply`) |
| Stage 1 predefined ask, then **mark read** | `orchestrator.send_followup()` sends template, then `gmail.mark_as_read` |
| Stage 2 follow-up after 1 day if no response | Stage 2 auto-scheduled (`delay_hours=24`) once Stage 1 is sent |
| Reply to a follow-up → **stop + mark unread** | `sent_followups > 0` forces `HUMAN_ESCALATION`; pending follow-ups cancelled, thread + Gmail set unread |
| Delegation to humans | `HUMAN_ESCALATION` path + `escalations` table |
| Track every stage + stop reason | `workflow_states` (current + stop_reason) + append-only `workflow_events` + `followup_executions` + `intent_classifications` |
| Intent recognition into categories | 5 categories in `IntentCategory`, classified by the LLM prompt |

Automated tests covering these paths: `backend/tests/unit/`.

---

## 5. Two deliberate interpretation decisions

The brief is internally inconsistent in two places. We resolved each explicitly:

**A. How many automated follow-ups?** §6 says "Maximum of 1 follow-up"; §7 says "no
more than 2 automated follow-ups". We implement **Stage 1 = the initial contact-detail
ask** (the predefined message) **plus Stage 2 = one nudge after 24h** — i.e. one
*nudge* follow-up, two automated outbound messages total. This satisfies both readings.
The cap is data-driven: scheduling stops when no further `followup_stages` row exists
(`max_stages` on the campaign), so changing the policy is a config change, not a code
change.

**B. "Both WhatsApp AND address" vs "shares any of whatsapp/contact → stop".** The
objective (§2) wants *both*; the stop condition (§5) stops on *any*. We follow the stop
condition: the moment **any** contact detail arrives we stop automation and **escalate
to a human**, who closes the remaining gap (e.g. asks for the address if only WhatsApp
was shared). This avoids robotically re-pestering a creator who has already engaged,
while still driving toward both details — just with a person in the loop. Detected
details are stored per-type in `creator_contacts`, so "has whatsapp but not address" is
a queryable state.

---

## 6. Database schema authority

The **ORM in `app/models/domain.py` is the source of truth** — it is what the app and
the demo build (`Base.metadata.create_all`). The hand-written DDL in
[`database/schema/`](../../database/schema/) is the canonical *design reference*
(partitioning, indexes, triggers, CHECK constraints, column comments) and is a strict
superset of the ORM. Two intentional naming differences between the compact ORM and the
richer DDL:

| ORM (runtime) | DDL (reference) | Note |
|---|---|---|
| `followup_executions.error_message` | `failure_reason` | same column, different name |
| `llm_requests.thread_id` / `input_tokens` / `output_tokens` / `success` | `message_id` / `prompt_tokens` / `completion_tokens` / `status` | ORM tracks telemetry at thread grain with a compact column set |

See [`docs/design/PHASE_3_DATABASE_ARCHITECTURE.md`](../design/PHASE_3_DATABASE_ARCHITECTURE.md)
for the full table-by-table rationale.
