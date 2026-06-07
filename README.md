# Automated Follow-Up System for Creator Outreach

Automates follow-ups to interested TikTok affiliate creators who reply to outreach
emails **but haven't yet shared their WhatsApp contact and address** — reducing
drop-offs and handing off cleanly to a human agent when needed.

The system ingests replies across multiple sending mailboxes, classifies intent with
an LLM, sends a predefined ask for contact details, schedules exactly one timed
follow-up, and **stops + escalates to a human** the moment the creator responds or
shares contact info. Every stage and stop reason is persisted for analysis.

---

## 1. How it maps to the assignment deliverables

| Deliverable | Where |
|---|---|
| **System Design** (end-to-end flow) | [`docs/design/PHASE_2_SYSTEM_DESIGN.md`](docs/design/PHASE_2_SYSTEM_DESIGN.md) + [diagram below](#3-architecture) |
| **System Components** (each module + role) | [Components](#4-components) below; code under `backend/app/` |
| **Tools, APIs & Integrations** | [Stack](#2-stack) below; [`docs/architecture/ARCHITECTURE.md`](docs/architecture/ARCHITECTURE.md) |
| **Requirement-to-code proof** | [`docs/architecture/ARCHITECTURE.md`](docs/architecture/ARCHITECTURE.md) + automated tests in `backend/tests/unit/` |
| **Working code** (end-to-end replies & follow-ups) | `backend/` |
| **Database schema** (track every stage + stop reason) | `database/schema/` + [`docs/design/PHASE_3_DATABASE_ARCHITECTURE.md`](docs/design/PHASE_3_DATABASE_ARCHITECTURE.md) |
| **Working demo** | `backend/scripts/demo_system.py` — see [Run the demo](#6-run-the-demo) |

The full (verbose) design narrative lives in [`docs/design/`](docs/design/). The architecture and requirement-mapping proof points are documented in [`docs/architecture/ARCHITECTURE.md`](docs/architecture/ARCHITECTURE.md).

---

## 2. Stack

| Concern | Choice | Why |
|---|---|---|
| **Database** | **PostgreSQL** | Relational integrity, JSONB audit payloads, range partitioning for the event/message logs. The production datastore. |
| API | FastAPI | Async, receives Gmail push webhooks. |
| Async processing | Celery + Redis | Decouples ingest → classify → follow-up; handles concurrency & retries. |
| Intent classification | OpenAI (JSON mode) + regex backstop | LLM for nuance, deterministic regex to catch phone/address misses. |
| Email | Gmail API (OAuth2, push + history) | Multi-mailbox send/receive, read/unread control. |

---

## 3. Architecture

```
 Gmail (3 mailboxes)
        │ push notification (Pub/Sub)
        ▼
   FastAPI webhook ──enqueue──► Celery: ingest history
                                     │ persist inbound Message
                                     ▼
                            Celery: classify_thread
                                     │ OpenAI + regex → intent + contacts
                                     ▼
                          Workflow state machine (FSM)
              ┌──────────────┬───────────────┬─────────────────┐
   NOT_INTERESTED      INTERESTED        CONTACT_SHARED     HUMAN_ESCALATION
        │            (no contact)             │                   │
      close      schedule Stage 1        save contacts        mark UNREAD,
                 (immediate ask)         + escalate           stop follow-ups
                       │
                 Celery beat: send_due → send Stage 1, mark READ
                       │
                 auto-schedule Stage 2 (+24h)
                       │
           creator replies? ──yes──► stop, cancel Stage 2, mark UNREAD (human takes over)
                       └──no (24h)──► send Stage 2 follow-up
```

---

## 4. Components

| Module | Path | Role |
|---|---|---|
| **Orchestrator** | `app/services/core/orchestrator.py` | Glues classify → persist → workflow → Gmail side-effects for one reply. |
| **Intent classifier** | `app/services/core/intent_classifier.py` | LLM prompt + JSON parsing + regex contact extraction (5 intents). |
| **Workflow state machine** | `app/services/core/workflow_service.py` | Validated FSM transitions, stop conditions, follow-up scheduling. |
| **Gmail / OAuth** | `app/services/external/` | Gmail send/read/unread, OAuth token lifecycle. |
| **Repositories** | `app/repositories/` | One per aggregate (threads, followups, workflow, audit, …) — DB access isolation. |
| **Workers** | `app/workers/` | Celery tasks: ingest history, classify, send due follow-ups, cleanup. |
| **Models** | `app/models/domain.py` | SQLAlchemy ORM, cross-dialect UUID/JSON types. |

---

## 5. How the rules are enforced (spec → code)

| Spec rule | Implementation |
|---|---|
| Trigger: interested reply, no WhatsApp/address | `IntentClassifier` → `INTERESTED`/`CLARIFICATION_REQUIRED` with no contact detected. |
| No follow-up if contact already in first reply | `INTERESTED_CONTACT_SHARED` → save contacts + escalate, never schedules. |
| Stage 1 predefined ask, then **mark read** | `send_followup()` sends template, `mark_as_read`. |
| Stage 2 follow-up after 1 day if no response | Stage 2 auto-scheduled (`delay_hours=24`) after Stage 1 is sent. |
| Reply to a follow-up → **stop + mark unread** | Reply after a follow-up forces `HUMAN_ESCALATION`; pending follow-ups cancelled, thread set unread. |
| Max 1 automated follow-up | Campaign has 2 stages (immediate ask + 1 nudge); scheduling stops when no further stage template exists. |
| Delegation to humans | `HUMAN_ESCALATION` path + `escalations` table. |
| Track every stage + stop reason | `workflow_states` (current) + append-only `workflow_events` (history) + `followup_executions` + `intent_classifications`. |

---

## 6. Run the demo

A real end-to-end run against PostgreSQL — **no API keys required for core flow**.
Only the OpenAI and Gmail boundaries are stubbed; the orchestrator, FSM and
repositories are the real production code paths.

**Note:** Ensure you have a PostgreSQL instance running and the `DATABASE_URL` 
is correctly set in `backend/.env`.

```bash
cd backend
python3.13 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python scripts/demo_system.py
```

It walks the full lifecycle and asserts each step (`ALL CHECKS PASSED ✅`):
Stage 1 scheduled → Stage 1 sent → **Stage 2 auto-scheduled** → creator replies →
**escalate, Stage 2 cancelled, thread marked unread**, then prints the reconstructed
`workflow_events` audit trail.

### Full stack (Postgres + Redis + Celery)

```bash
cp backend/.env.example backend/.env   # add OPENAI_API_KEY + Google OAuth creds
docker compose up --build              # Postgres, Redis, API, worker, beat, flower, prometheus
```

---

## 7. Tests

```bash
cd backend && source .venv/bin/activate
pytest -q
```

---

## 8. Repository layout

```
backend/        FastAPI app, Celery workers, services, repositories, tests, demo
database/       PostgreSQL schema (tables, partitioning, indexes)
infra/          Dockerfiles, Postgres/Prometheus/pgAdmin config
docs/           architecture/  + design/ (full phase-by-phase design narrative)
docker-compose.yml / .prod.yml
```
