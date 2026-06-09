# Automated Follow-Up System for Creator Outreach

Automates follow-ups to interested TikTok affiliate creators who reply to outreach
emails **but haven't shared their WhatsApp contact and address** — reducing drop-offs
and handing off cleanly to a human the moment a creator engages.

It ingests replies across 3 mailboxes, classifies intent with an LLM (+ regex backstop),
sends a predefined ask for contact details, schedules one timed nudge, and **stops +
escalates to a human** as soon as the creator responds or shares contact info. Every
stage and stop reason is persisted for analysis.

---

## Start here

| You want… | Go to |
|---|---|
| **The 3 design deliverables** (System Design, Components, Tools/APIs) | **[`docs/architecture/ARCHITECTURE.md`](docs/architecture/ARCHITECTURE.md)** |
| **Run the end-to-end flow** | [`make demo`](#run-the-demos) → `backend/scripts/demo_system.py` |
| **See the LLM/prompt work live** | [`make demo-llm`](#run-the-demos) → `backend/scripts/demo_classifier.py` |
| **The code** | `backend/app/` |
| **Database schema** | `backend/app/models/domain.py` (runtime) + `database/schema/` (reference DDL) |

`ARCHITECTURE.md` is the one document a reviewer needs. The phase-by-phase narrative in
[`docs/design/`](docs/design/) and the production-hardening material are **optional** —
see [Deeper design docs](#deeper-design-docs-optional).

---

## Stack

| Concern | Choice | Why |
|---|---|---|
| Database | PostgreSQL | Relational integrity, JSONB audit payloads, partitioned event logs |
| API | FastAPI | Async; receives the Gmail push webhook |
| Async | Celery + Redis | Concurrency (≥10 in flight), retries, timed 24h nudge |
| Classification | OpenAI (JSON mode) + regex backstop | LLM for nuance; deterministic regex catches phone/address |
| Email | Gmail API (OAuth2) | Multi-mailbox send/receive, read/unread, push + history sync |

Architecture diagram and the full spec-rule → code mapping live in
[`ARCHITECTURE.md`](docs/architecture/ARCHITECTURE.md).

---

## Two interpretation decisions

The brief contradicts itself in two places; both are resolved deliberately and
documented in [`ARCHITECTURE.md §5`](docs/architecture/ARCHITECTURE.md#5-two-deliberate-interpretation-decisions):

- **Follow-up count** (§6 "max 1" vs §7 "no more than 2") → Stage 1 ask + one 24h nudge.
- **"Both contacts" vs "any contact stops"** (§2 vs §5) → stop + escalate to a human on
  any contact detail; the human closes the remaining gap.

---

## Run the demos

Both run the **real** orchestrator, FSM, and repositories.

```bash
make demo        # full end-to-end flow against Postgres (classifier + Gmail stubbed)
make demo-llm    # the real classifier/prompt vs sample replies (needs OPENAI_API_KEY)
```

`make demo` starts a throwaway Postgres via Docker, runs `demo_system.py`, and asserts
each step (`ALL CHECKS PASSED ✅`): Stage 1 scheduled → Stage 1 sent (thread marked
read) → **Stage 2 auto-scheduled** → creator replies → **escalate, Stage 2 cancelled,
thread marked unread**, then prints the reconstructed `workflow_events` audit trail.

Manual equivalent (needs Python 3.11+ and a reachable Postgres):

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/postgres \
  python scripts/demo_system.py
OPENAI_API_KEY=sk-... python scripts/demo_classifier.py
```

### Full stack

```bash
cp backend/.env.example backend/.env   # add OPENAI_API_KEY + Google OAuth creds
docker compose up --build              # Postgres, Redis, API, worker, beat, flower, prometheus
```

---

## Tests

```bash
cd backend && pip install -r requirements.txt
pytest -q       # unit tests for the classifier, workflow FSM, and webhook
```

---

## Repository layout

```
backend/app/        services (orchestrator, classifier, workflow), repositories, workers, models
backend/scripts/    demo_system.py (end-to-end) · demo_classifier.py (live LLM) · seed_*.py
database/schema/    reference DDL (tables, partitioning, indexes)
docs/architecture/  ARCHITECTURE.md  ← the deliverables doc
docs/design/        optional phase-by-phase narrative
infra/              Dockerfiles, Postgres/Prometheus config
```

---

## Deeper design docs (optional)

These document the production-hardening journey (observability, security, scaling) and
the reasoning behind each choice. **Not required** to evaluate the core system — the
running system is intentionally lean; these describe how it would harden for production.

- [`docs/design/PHASE_1_ARCHITECTURE_STUDY.md`](docs/design/PHASE_1_ARCHITECTURE_STUDY.md) — option analysis & tradeoffs
- [`docs/design/PHASE_2_SYSTEM_DESIGN.md`](docs/design/PHASE_2_SYSTEM_DESIGN.md) — detailed flows & sequence diagrams
- [`docs/design/PHASE_3_DATABASE_ARCHITECTURE.md`](docs/design/PHASE_3_DATABASE_ARCHITECTURE.md) — table-by-table schema rationale
- [`docs/design/PHASE_4_LLM_DESIGN.md`](docs/design/PHASE_4_LLM_DESIGN.md) — prompt design & intent taxonomy
- [`docs/design/PHASE_5_PRODUCTION_IMPLEMENTATION_OVERVIEW.md`](docs/design/PHASE_5_PRODUCTION_IMPLEMENTATION_OVERVIEW.md) — production implementation
- [`docs/design/PHASES_6-12_ROADMAP_AND_VALIDATION.md`](docs/design/PHASES_6-12_ROADMAP_AND_VALIDATION.md) — future hardening roadmap
