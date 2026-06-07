# PHASE 2: SYSTEM DESIGN
## TikTok Affiliate Email Automation System

 
**Technology:** FastAPI + PostgreSQL + Redis + Celery + OpenAI

---

## HIGH-LEVEL ARCHITECTURE

```
┌─────────────────────────────────────────────────────────────────────────┐
│                           EXTERNAL SYSTEMS                              │
├─────────────────────────────────────────────────────────────────────────┤
│  ┌──────────────────┐  ┌──────────────────┐  ┌──────────────────┐     │
│  │   Gmail API      │  │   Pub/Sub        │  │   OpenAI API     │     │
│  │  (Send/Receive)  │  │  (Push watch)    │  │  (Classification)│     │
│  └──────────────────┘  └──────────────────┘  └──────────────────┘     │
└─────────────────────────────────────────────────────────────────────────┘
                               ▲                       ▲
                               │                       │
                 ┌─────────────┘                       │
                 │           ┌───────────────────────┬─┴─────────────┐
                 │           │                       │               │
┌────────────────▼───────────▼──────────────────────┴───────────────┴────┐
│                    FASTAPI APPLICATION SERVER                          │
├────────────────────────────────────────────────────────────────────────┤
│  ┌─────────────────────────────────────┐                              │
│  │  API Routes (FastAPI Endpoints)     │                              │
│  ├─────────────────────────────────────┤                              │
│  │  POST   /api/v1/gmail/webhook       │ ← Gmail push notifications   │
│  │  GET    /api/v1/threads             │ ← List email threads         │
│  │  POST   /api/v1/threads/{id}/classify│ ← Manual classification     │
│  │  POST   /api/v1/oauth/google/start  │ ← OAuth flow                │
│  │  GET    /api/v1/oauth/google/callback│ ← OAuth callback           │
│  │  GET    /api/v1/health              │ ← Health check              │
│  └─────────────────────────────────────┘                              │
│                         │                                              │
│  ┌──────────────────────▼────────────────────────────────────────┐   │
│  │              CORE SERVICE LAYER                               │   │
│  ├───────────────────────────────────────────────────────────────┤   │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐        │   │
│  │  │ Orchestrator │  │ Classification│ │   Workflow   │        │   │
│  │  │              │  │   Service    │  │   Service    │        │   │
│  │  └──────────────┘  └──────────────┘  └──────────────┘        │   │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐        │   │
│  │  │Gmail Service │  │ OAuth Service│  │ Encryption   │        │   │
│  │  │              │  │              │  │   Service    │        │   │
│  │  └──────────────┘  └──────────────┘  └──────────────┘        │   │
│  └───────────────────────────────────────────────────────────────┘   │
│                         │                                              │
│  ┌──────────────────────▼────────────────────────────────────────┐   │
│  │           REPOSITORY LAYER (Data Access)                     │   │
│  ├───────────────────────────────────────────────────────────────┤   │
│  │  ThreadRepository │ WorkflowRepository │ FollowupRepository   │   │
│  │  AuditRepository  │ CreatorRepository  │ ContactRepository    │   │
│  └───────────────────────────────────────────────────────────────┘   │
│                         │                                              │
└─────────────────────────┼──────────────────────────────────────────────┘
                          │
                          │ Async Tasks
                          │ (Celery Queue)
        ┌─────────────────▼──────────────────┬──────────────────┐
        │                                    │                  │
┌───────▼────────────────┐  ┌──────────────▼─┴──────────────┐  │
│   REDIS (Message Queue) │  │   POSTGRES DATABASE           │  │
│                        │  │   (Primary Data Store)        │  │
│ ┌────────────────────┐ │  │ ┌──────────────────────────┐  │  │
│ │ Job Queue: Tasks  │ │  │ │ Affiliate Schema:       │  │  │
│ │ Result Store      │ │  │ │ - email_accounts        │  │  │
│ │ Cache: Config     │ │  │ │ - creators              │  │  │
│ │ Session Store     │ │  │ │ - email_threads         │  │  │
│ │ Rate Limiter      │ │  │ │ - messages              │  │  │
│ └────────────────────┘ │  │ │ - intent_classifications│  │  │
│                        │  │ │ - followup_campaigns    │  │  │
│                        │  │ │ - followup_stages       │  │  │
│                        │  │ │ - followup_executions   │  │  │
│                        │  │ │ - workflow_events       │  │  │
│                        │  │ │ - creator_contacts      │  │  │
│                        │  │ │ - audit_logs            │  │  │
│                        │  │ │ - escalations           │  │  │
│                        │  │ │ - dead_letter_jobs      │  │  │
│                        │  │ └──────────────────────────┘  │  │
│                        │  │                               │  │
│                        │  │ Indexes, Triggers, Views      │  │
│                        │  │ (Partitioned by date if >1TB) │  │
│                        │  └───────────────────────────────┘  │
└────────────────────────┴───────────────────────────────────┘  │
                                                                 │
        ┌────────────────────────────────────────────────────────┘
        │
┌───────▼────────────────────────────────────────────────────────────┐
│              CELERY WORKER POOL (Distributed Processing)           │
├────────────────────────────────────────────────────────────────────┤
│  ┌──────────────────┐  ┌──────────────────┐  ┌──────────────────┐ │
│  │  Worker-1        │  │  Worker-2        │  │  Worker-N        │ │
│  ├──────────────────┤  ├──────────────────┤  ├──────────────────┤ │
│  │ Celery Tasks:    │  │ Celery Tasks:    │  │ Celery Tasks:    │ │
│  │ • process_reply  │  │ • process_reply  │  │ • process_reply  │ │
│  │ • classify_intent│  │ • classify_intent│  │ • classify_intent│ │
│  │ • send_followup  │  │ • send_followup  │  │ • send_followup  │ │
│  │ • escalate       │  │ • escalate       │  │ • escalate       │ │
│  │ • retry_failed   │  │ • retry_failed   │  │ • retry_failed   │ │
│  │ • sync_gmail     │  │ • sync_gmail     │  │ • sync_gmail     │ │
│  └──────────────────┘  └──────────────────┘  └──────────────────┘ │
│                                                                    │
│  ┌────────────────────────────────────────────────────────────┐   │
│  │           SCHEDULED TASKS (Celery Beat)                   │   │
│  ├────────────────────────────────────────────────────────────┤   │
│  │  • hourly: sync_gmail_accounts (fallback polling)         │   │
│  │  • daily: send_scheduled_followups                        │   │
│  │  • daily: clean_expired_workflows                         │   │
│  │  • daily: reset_daily_send_counts                         │   │
│  │  • every 5min: process_dead_letter_queue                  │   │
│  └────────────────────────────────────────────────────────────┘   │
└────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────┐
│              OBSERVABILITY & MONITORING                             │
├─────────────────────────────────────────────────────────────────────┤
│  ┌────────────────┐  ┌────────────────┐  ┌────────────────┐        │
│  │ Prometheus     │  │ Grafana        │  │ OpenTelemetry  │        │
│  │ (Metrics)      │  │ (Dashboards)   │  │ (Tracing)      │        │
│  └────────────────┘  └────────────────┘  └────────────────┘        │
│  ┌────────────────┐  ┌────────────────┐  ┌────────────────┐        │
│  │ Sentry         │  │ Structured Log │  │ CloudWatch/    │        │
│  │ (Error Track)  │  │ (JSON logs)    │  │ ELK Stack      │        │
│  └────────────────┘  └────────────────┘  └────────────────┘        │
└─────────────────────────────────────────────────────────────────────┘
```

---

## COMPONENT RESPONSIBILITIES

### 1. **FastAPI Application Server**
- **Role:** HTTP API endpoint for external systems and webhooks
- **Responsibilities:**
  - Accept Gmail push notifications from Pub/Sub
  - Provide REST API for UI/external systems
  - OAuth token exchange and management
  - Request validation and error handling
  - OpenTelemetry span creation for tracing
- **Scalability:** Stateless; scales horizontally (Gunicorn + Load Balancer)
- **Deployment:** 2-4 instances behind load balancer

### 2. **Orchestrator Service**
- **Role:** Central coordination engine
- **Responsibilities:**
  - Classify incoming replies using intent classifier
  - Extract contact information (WhatsApp, phone, address)
  - Determine next action (follow-up, escalate, close)
  - Update workflow state machine
  - Coordinate with Gmail service for read/unread marking
  - Store classification results and audit logs
- **Key Decision Point:** Handles all stop conditions

### 3. **Intent Classifier Service**
- **Role:** AI-powered email intent analysis
- **Responsibilities:**
  - Call OpenAI GPT-4o with optimized prompt
  - Parse JSON response for intent, confidence, contact info
  - Implement fallback if API fails
  - Track LLM API costs and usage
  - Log raw responses for future training data
- **Confidence Scoring:** 0.0-1.0 (thresholds: >0.8 = confident, 0.6-0.8 = review)

### 4. **Workflow Service**
- **Role:** State machine executor
- **Responsibilities:**
  - Validate state transitions
  - Execute transition actions
  - Record workflow events (audit trail)
  - Schedule follow-ups based on campaign config
  - Determine escalation conditions
  - Handle terminal state closure
- **State Transitions:** Enforced via VALID_TRANSITIONS dict

### 5. **Gmail Service**
- **Role:** Gmail API integration layer
- **Responsibilities:**
  - Send follow-up emails
  - Mark threads as read/unread
  - Get thread history for context
  - Handle OAuth token refresh
  - Encrypt/decrypt OAuth credentials
  - Rate limiting and retry logic
- **Dual Mode:** Pub/Sub (real-time) + Polling (fallback)

### 6. **Repository Layer**
- **Role:** Data access abstraction
- **Responsibilities:**
  - CRUD operations for all entities
  - Query building and parameterization
  - Transaction management
  - Connection pooling via SQLAlchemy
- **Repositories:** ThreadRepository, WorkflowRepository, FollowupRepository, AuditRepository, CreatorRepository

### 7. **Celery Worker Pool**
- **Role:** Background task processing
- **Responsibilities:**
  - Process incoming email notifications
  - Classify intent (can be CPU-intensive)
  - Send follow-up emails
  - Handle escalations
  - Implement retry logic (exponential backoff)
  - Dead-letter queue handling
- **Concurrency:** 5-10 workers × 10 processes = 50-100 concurrent tasks
- **Scaling:** Add more workers as needed (linear scaling)

### 8. **Celery Beat Scheduler**
- **Role:** Scheduled task execution
- **Responsibilities:**
  - Hourly Gmail account polling (fallback)
  - Daily follow-up dispatch
  - Daily workflow cleanup
  - Dead-letter queue processing
  - Report generation

### 9. **PostgreSQL Database**
- **Role:** Source of truth for all business data
- **Responsibilities:**
  - ACID transaction support
  - Audit logging and event tracking
  - Complex queries for reporting
  - JSONB fields for flexible metadata
- **Partitioning:** Daily partitions by `created_at` (after 1 year or 1TB)

### 10. **Redis Cache & Queue**
- **Role:** In-memory data store + message broker
- **Responsibilities:**
  - Celery task queue and results
  - Session storage
  - Rate limiting (token bucket)
  - Configuration cache
  - Real-time metrics
- **Data:** No critical data stored (can be flushed)

---

## COMMUNICATION FLOW

### Data Flow Path: Email Arrives → Creator Responds → Automation Decision

```
Gmail Inbox (Creator reply arrives)
        │
        ├─→ Path 1: Pub/Sub (Real-time, <1 min)
        │   ├─→ Google Cloud Pub/Sub topic receives notification
        │   └─→ HTTP POST to FastAPI /gmail/webhook endpoint
        │
        └─→ Path 2: Polling (Fallback, <60 min)
            ├─→ Celery Beat triggers hourly sync_gmail_accounts task
            └─→ Gmail API list/get messages since last historyId
                │
                └─→ FastAPI /gmail/webhook endpoint (internal trigger)

        │ (Both paths converge here)
        ├─→ FastAPI validates notification
        ├─→ Enqueues Celery task: process_reply()
        └─→ Returns 200 OK immediately (non-blocking)

Celery Worker receives task
        ├─→ Fetch thread, creator, latest message from DB
        ├─→ Extract email body, history context
        ├─→ Enqueue: classify_intent() task
        │   ├─→ Call OpenAI GPT-4o with prompt
        │   ├─→ Parse JSON response
        │   ├─→ Extract contact info (WhatsApp, phone, address)
        │   ├─→ Store IntentClassification record
        │   └─→ Return to orchestrator
        │
        ├─→ Orchestrator.classify_latest_reply()
        │   ├─→ Check stop conditions:
        │   │   ├─→ Is NOT_INTERESTED? → Close workflow
        │   │   ├─→ Contact shared? → Escalate
        │   │   ├─→ Creator replied after automation? → Escalate
        │   │   └─→ Wants email only? → Escalate
        │   │
        │   ├─→ Determine WorkflowAction (enum)
        │   │   ├─→ SCHEDULE_FOLLOWUP (if interested, no contact)
        │   │   ├─→ CLOSE_WORKFLOW (if not interested)
        │   │   ├─→ ESCALATE_TO_HUMAN (if complex)
        │   │   └─→ NO_ACTION (if already contacted)
        │   │
        │   └─→ Update workflow state → event log
        │
        └─→ Execute action
            ├─→ If SCHEDULE_FOLLOWUP:
            │   ├─→ Create FollowupExecution record
            │   ├─→ Schedule Celery task: send_followup (delay=24h)
            │   └─→ Mark thread as READ (if not already escalating)
            │
            ├─→ If ESCALATE_TO_HUMAN:
            │   ├─→ Mark thread as UNREAD (for human attention)
            │   ├─→ Create Escalation record
            │   └─→ Notify via Slack/email (optional)
            │
            └─→ If CLOSE_WORKFLOW:
                ├─→ Record stop reason
                ├─→ Update WorkflowState → CLOSED_*
                └─→ Archive thread

Database captures complete audit trail
        └─→ audit_logs table: all state changes, user actions, timestamps
```

---

## SEQUENCE DIAGRAMS

### Sequence 1: Incoming Email Flow

```
Creator                    Gmail API           Pub/Sub           FastAPI           Celery          PostgreSQL
  │                            │                  │                │                │                │
  │ Sends reply to             │                  │                │                │                │
  │ outreach email             │                  │                │                │                │
  ├───────────────────────────→│                  │                │                │                │
  │                            │                  │                │                │                │
  │                            │ Pushes to        │                │                │                │
  │                            ├─────────────────→│                │                │                │
  │                            │                  │                │                │                │
  │                            │                  │ POST /webhook  │                │                │
  │                            │                  ├───────────────→│                │                │
  │                            │                  │                │ Enqueue        │                │
  │                            │                  │ ←───────────────process_reply() │                │
  │                            │                  │      200 OK    ├───────────────→│                │
  │                            │                  │                │                │ Fetch thread  │
  │                            │                  │                │                ├───────────────→│
  │                            │                  │                │                │←───────────────┤
  │                            │                  │                │                │  (thread data) │
  │                            │                  │                │                │                │
  │                            │                  │                │                │ Call OpenAI   │
  │                            │                  │                │                │  (async)      │
  │                            │                  │                │                │                │
  │                            │                  │                │                │ Store         │
  │                            │                  │                │                │ Classification│
  │                            │                  │                │                ├───────────────→│
  │                            │                  │                │                │←───────────────┤
  │                            │                  │                │                │                │
  │                            │                  │                │ Send followup  │                │
  │                            │                  │                │ (schedule 24h) │                │
  │                            │                  │                │                │ Schedule task │
  │                            │                  │                │                ├───────────────→│
  │                            │                  │                │                │ (deferred)    │
  │                            │                  │                │                │                │
  │                            │                  │                │                │ Mark thread   │
  │                            │                  │                │                │ as READ       │
  │                            │                  │                │                ├───────────────→│
  │                            │                  │                │                │←───────────────┤
```

### Sequence 2: Intent Classification Flow

```
Celery Worker              OpenAI API         Python Service         PostgreSQL
       │                       │                    │                    │
       │ classify_intent()     │                    │                    │
       │ task arrives         │                    │                    │
       │                       │                    │                    │
       │ Extract email body   │                    │                    │
       ├───────────────────────→ Build prompt     │                    │
       │                       │  (with history)   │                    │
       │                       │                   │                    │
       │                       │ POST /complete   │                    │
       │                       ├────────────────→│                    │
       │                       │                   │                    │
       │                       │←─── JSON result───┤                    │
       │                       │                   │                    │
       │ Parse response        │                    │                    │
       │ Extract intent,      │                    │                    │
       │ confidence,          │                    │                    │
       │ contact info         │                    │                    │
       │                       │                    │                    │
       │                       │                    │ Store              │
       │                       │                    │ IntentClassification
       │                       │                    ├───────────────────→│
       │                       │                    │                    │
       │                       │                    │ Extract & Encrypt │
       │                       │                    │ CreatorContact    │
       │                       │                    ├───────────────────→│
       │                       │                    │                    │
       │ Return classification │                    │                    │
       │ result to Orchestrator │                    │                    │
```

### Sequence 3: Follow-up Execution Flow

```
Celery Beat          Celery Worker         Gmail API        PostgreSQL
       │                   │                    │                │
       │ Scheduled task    │                    │                │
       │ (24h after 1st)   │                    │                │
       ├──────────────────→│                    │                │
       │                   │ Load FollowupStage │                │
       │                   │ template           │                │
       │                   ├───────────────────────────────────→│
       │                   │←───────────────────────────────────┤
       │                   │   (subject, body)  │                │
       │                   │                    │                │
       │                   │ Render template    │                │
       │                   │ (substitute tokens)│                │
       │                   │                    │                │
       │                   │ Call Gmail.send_reply() │           │
       │                   │ (encrypted creds)  │                │
       │                   │                    │                │
       │                   │                    │ POST /send    │
       │                   │                    ├──────→ Gmail  │
       │                   │                    │                │
       │                   │                    │←── 200 OK ────│
       │                   │                    │                │
       │                   │ Record execution   │                │
       │                   │ (message_id, timestamp) ───────────→│
       │                   │                    │                │
       │                   │ Update workflow    │                │
       │                   │ → FOLLOWUP_SENT    ├───────────────→│
       │                   │                    │                │
       │                   │ Mark thread as READ│                │
       │                   ├───────────────────────────────────→│
```

### Sequence 4: Escalation Flow

```
Classification    Workflow Service       Gmail Service      Escalation         Notification
     Result            │                      │                │                   │
         │              │                      │                │                   │
         │ Requires     │                      │                │                   │
         │ human review │                      │                │                   │
         ├─────────────→│                      │                │                   │
         │              │                      │                │                   │
         │              │ Check stop           │                │                   │
         │              │ condition:           │                │                   │
         │              │ Creator replied to   │                │                   │
         │              │ automation?          │                │                   │
         │              │                      │                │                   │
         │              │ Mark thread UNREAD   │                │                   │
         │              │ (for human inbox)    ├───────────────→│                   │
         │              │                      │                │                   │
         │              │ Create Escalation    │                │                   │
         │              │ record               │                │                   │
         │              ├────────────────────────────────────→│                   │
         │              │                      │                │                   │
         │              │                      │                │                   │
         │              │ Send Slack           │                │                   │
         │              │ notification         ├───────────────────────────────────→│
         │              │                      │                │                   │
         │              │ Workflow state       │                │                   │
         │              │ → ESCALATED          │                │                   │
         │              ├────────────────────────────────────→│                   │
         │              │                      │                │                   │
         │              │ Return WorkflowAction: │                │                   │
         │              │ ESCALATE_TO_HUMAN    │                │                   │
         │              └─────────────────────→│                │                   │
```

### Sequence 5: Stop Condition Flow

```
Latest Message      Classification      Workflow Check        Action
      │                   │                   │                  │
      │ Extract intent    │                   │                  │
      ├──────────────────→│                   │                  │
      │                   │                   │                  │
      │ Intent:           │                   │                  │
      │ NOT_INTERESTED    │                   │                  │
      │←──────────────────┤                   │                  │
      │                   │                   │                  │
      │                   │ Stop condition    │                  │
      │                   │ met: NOT_INTERESTED│                 │
      │                   ├──────────────────→│                  │
      │                   │                   │                  │
      │                   │                   │ Close workflow   │
      │                   │                   │ Record reason    │
      │                   │                   ├────────────────→│
      │                   │                   │                  │
      │                   │ Return:           │                  │
      │                   │ CLOSE_WORKFLOW    │                  │
      │                   └──────────────────→│                  │
      │                   │                   │                  │
      │                   │                   │ Update thread    │
      │                   │                   │ state: CLOSED_*  │
      │                   │                   ├────────────────→│
      │                   │                   │                  │
      │                   │                   │ Archive thread   │
      │                   │                   ├────────────────→│
```

---

## EVENT FLOW DIAGRAMS

### Event: Reply Received → Classification → Action

```
START: Email received from creator
  │
  ├─→ [EVENT] REPLY_RECEIVED
  │   └─→ Trigger: process_reply() task
  │   └─→ Store: email_threads.message_count++
  │   └─→ Store: audit_log (action: "reply_received")
  │
  ├─→ [STATE TRANSITION] AWAITING_REPLY → REPLY_RECEIVED
  │   └─→ Record: workflow_events (event_type: "REPLY_RECEIVED")
  │
  ├─→ [PROCESS] Extract email body, subject, thread history
  │   └─→ Call: IntentClassifier.classify()
  │
  ├─→ [EVENT] CLASSIFICATION_COMPLETE
  │   └─→ Store: intent_classifications (primary_intent, confidence, contacts)
  │   └─→ Store: creator_contacts (if WhatsApp/address extracted)
  │   └─→ Store: audit_log (action: "classification_complete", intent: X)
  │
  ├─→ [DECISION POINT] Check stop conditions
  │   │
  │   ├─ Condition: Contact shared?
  │   │  └─→ [STATE] CONTACT_SHARED
  │   │  └─→ [EVENT] STOP_CONDITION_MET (reason: CONTACT_SHARED)
  │   │  └─→ [ACTION] SAVE_CONTACTS_AND_ESCALATE
  │   │  └─→ Mark thread UNREAD → audit_log
  │   │  └─→ Create Escalation → notification
  │   │  └─→ END
  │   │
  │   ├─ Condition: Creator replied to automation?
  │   │  └─→ [EVENT] STOP_CONDITION_MET (reason: CREATOR_REPLIED_TO_AUTO)
  │   │  └─→ [ACTION] ESCALATE_TO_HUMAN
  │   │  └─→ Mark thread UNREAD → audit_log
  │   │  └─→ Create Escalation
  │   │  └─→ END
  │   │
  │   ├─ Condition: Wants email-only?
  │   │  └─→ [EVENT] STOP_CONDITION_MET (reason: EMAIL_ONLY)
  │   │  └─→ [ACTION] ESCALATE_TO_HUMAN
  │   │  └─→ Mark thread UNREAD
  │   │  └─→ END
  │   │
  │   ├─ Condition: NOT_INTERESTED?
  │   │  └─→ [STATE] CLOSED_NOT_INTERESTED
  │   │  └─→ [EVENT] STOP_CONDITION_MET (reason: NOT_INTERESTED)
  │   │  └─→ [ACTION] CLOSE_WORKFLOW
  │   │  └─→ Mark thread READ
  │   │  └─→ END
  │   │
  │   └─ Condition: INTERESTED & no contact?
  │      └─→ [STATE] INTERESTED
  │      └─→ [EVENT] FOLLOWUP_SCHEDULED
  │      └─→ [ACTION] SCHEDULE_FOLLOWUP
  │      └─→ Create FollowupExecution (scheduled for 24h)
  │      └─→ Mark thread READ
  │      └─→ Continue...
  │
  ├─→ [STATE TRANSITION] CLASSIFYING → target state
  │
  ├─→ [EVENT] ESCALATION_CREATED (if escalating)
  │   └─→ Store: escalations
  │   └─→ Notify: Slack/Email
  │   └─→ audit_log
  │
  ├─→ [STATE TRANSITION] * → ESCALATED (if escalating)
  │   └─→ Record: workflow_events
  │
  └─→ END: Workflow state updated, audit trail complete
```

---

## STATE MACHINE DESIGN

### Lead Lifecycle States

```
                    ┌─────────────────────┐
                    │  OUTREACH_SENT      │
                    │  (Initial state)    │
                    └──────────┬──────────┘
                               │
                               ├─→ [No immediate response]
                               │
                    ┌──────────▼──────────┐
                    │  AWAITING_REPLY     │
                    │  (Waiting for email)│
                    └──────────┬──────────┘
                               │
                               ├─→ [Creator replies]
                               │
                    ┌──────────▼──────────┐
                    │  REPLY_RECEIVED     │
                    │  (Email arrived)    │
                    └──────────┬──────────┘
                               │
                               ├─→ [Analyze]
                               │
                    ┌──────────▼──────────┐
                    │  CLASSIFYING        │
                    │  (LLM processing)   │
                    └──────────┬──────────┘
                               │
        ┌──────────────────────┼──────────────────────┬──────────────────┐
        │                      │                      │                  │
        ├─→ INTERESTED         ├─→ CONTACT_SHARED    ├─→ NOT_INTERESTED ├─→ ESCALATED
        │   (no contact info)  │   (got details)     │   (rejected)     │   (complex)
        │   │                  │   │                 │   │              │   │
        │   ├─→ [Schedule]     │   ├─→ [Escalate]    │   ├─→ [Close]    │   ├─→ [Human review]
        │   │                  │   │                 │   │              │   │
        │   ├─→ FOLLOWUP_SCHED │   ├─→ ESCALATED    │   ├─→ CLOSED_NOT │   ├─→ (human decides)
        │   │                  │   │   (marked       │   │   _INTERESTED │   │
        │   ├─→ [24h delay]    │   │    unread)     │   │   (marked read)│   │
        │   │                  │   │                 │   │              │   │
        │   ├─→ FOLLOWUP_SENT  │   ├─→ [Optional]    │   └─→ TERMINAL   │   ├─→ INTERESTED
        │   │  (1st follow-up) │   │  [Human reply]  │                  │   │  [Contact info]
        │   │                  │   │                 │                  │   │
        │   ├─→ AWAITING_REPLY │   │                 │                  │   ├─→ CONTACT_SHARED
        │   │  (wait 24h)      │   ├─→ INTERESTED   │                  │   │
        │   │                  │   │ (if they add    │                  │   ├─→ CLOSED_COMPLETED
        │   ├─→ [No response]  │   │  contact after) │                  │   │
        │   │                  │   │                 │                  │   └─→ TERMINAL
        │   ├─→ [Max followups?│   └─→ CLOSED_COMPL │                  │
        │   │   Check campaign]│      ETED (archived)│                  │
        │   │                  │      TERMINAL      │                  │
        │   ├─→ FOLLOWUP_SCHED │                    │                  │
        │   │  (2nd if allowed)│                    │                  │
        │   │                  │                    │                  │
        │   └─→ ...more cycles │                    │                  │
        │      until max/30days│                    │                  │
        │                      │                    │                  │
        └──────────────────────┴────────────────────┴──────────────────┘
                               │
        ┌──────────────────────┼──────────────────────┐
        │                      │                      │
        ├─→ CLOSED_STALE      ├─→ CLOSED_OPT_OUT    ├─→ ERROR
        │   (no reply 30d)     │   (creator opted out)│  (processing failed)
        │   │                  │   │                 │  │
        │   └─→ TERMINAL       │   └─→ TERMINAL      │  ├─→ [Retry]
        │                      │                     │  │
        │                      │                     │  ├─→ CLASSIFYING
        │                      │                     │  │ (retry classification)
        │                      │                     │  │
        │                      │                     │  └─→ [After max retries]
        │                      │                     │    → CLOSED_STALE
        │                      │                     │    → TERMINAL
        │                      │                     │
        │                      │                     │
        ▼                      ▼                     ▼
    [ARCHIVE]             [ARCHIVE]             [DEAD LETTER]
 (Completed)            (Do Not Contact)     (Retry/Investigate)

Legend:
  TERMINAL = No further state transitions possible
  [Action] = Automated action triggered by state change
  Transition = WorkflowEventType recorded
```

### State Transition Rules

```python
# Valid transitions from each state (enforced in WorkflowService)

OUTREACH_SENT → {AWAITING_REPLY, FOLLOWUP_SCHEDULED, CLOSED_STALE}
AWAITING_REPLY → {REPLY_RECEIVED, FOLLOWUP_SCHEDULED, CLOSED_STALE}
REPLY_RECEIVED → {CLASSIFYING}
CLASSIFYING → {
    INTERESTED,
    FOLLOWUP_SCHEDULED,
    CONTACT_SHARED,
    ESCALATED,
    CLOSED_NOT_INTERESTED,
    CLOSED_OPT_OUT,
    ERROR
}
INTERESTED → {FOLLOWUP_SCHEDULED, ESCALATED, CLOSED_COMPLETED, CLOSED_NOT_INTERESTED}
FOLLOWUP_SCHEDULED → {FOLLOWUP_SENT, REPLY_RECEIVED, CLOSED_STALE}
FOLLOWUP_SENT → {AWAITING_REPLY, REPLY_RECEIVED, FOLLOWUP_SCHEDULED, CLOSED_STALE}
CONTACT_SHARED → {ESCALATED, CLOSED_COMPLETED}
ESCALATED → {CLOSED_COMPLETED, CLOSED_NOT_INTERESTED, INTERESTED}
ERROR → {AWAITING_REPLY, CLASSIFYING, CLOSED_STALE}

# Terminal states (no outgoing transitions)
CLOSED_NOT_INTERESTED → {}
CLOSED_OPT_OUT → {}
CLOSED_COMPLETED → {}
CLOSED_STALE → {}
```

### WorkflowAction Decision Logic

```python
def determine_workflow_action(
    classification_result: IntentClassificationResult,
    followup_count: int,
    campaign_max_stages: int,
    thread_age_days: int
) → WorkflowAction:

    # STOP CONDITION 1: Creator already replied to automation
    if followup_count > 0 and received_new_message:
        return WorkflowAction.ESCALATE_TO_HUMAN

    # STOP CONDITION 2: Contact info shared
    if (classification_result.whatsapp_detected or
        classification_result.address_detected or
        classification_result.phone_detected):
        return WorkflowAction.SAVE_CONTACTS_AND_ESCALATE

    # STOP CONDITION 3: Creator wants email-only
    if classification_result.flags.wants_email_only:
        return WorkflowAction.ESCALATE_TO_HUMAN

    # STOP CONDITION 4: Not interested
    if classification_result.primary_intent == IntentCategory.NOT_INTERESTED:
        return WorkflowAction.CLOSE_WORKFLOW

    # STOP CONDITION 5: Requires human review (low confidence)
    if classification_result.requires_human_review:
        return WorkflowAction.ESCALATE_TO_HUMAN

    # STOP CONDITION 6: Max followups reached
    if followup_count >= campaign_max_stages:
        return WorkflowAction.CLOSE_WORKFLOW

    # STOP CONDITION 7: Thread too old (30 days)
    if thread_age_days >= 30:
        return WorkflowAction.CLOSE_WORKFLOW

    # DEFAULT: Schedule follow-up (if interested & no contact)
    if classification_result.primary_intent == IntentCategory.INTERESTED:
        return WorkflowAction.SCHEDULE_FOLLOWUP

    # Fallback
    return WorkflowAction.NO_ACTION
```

---

## CONFIGURATION & EXTENSIBILITY

### Campaign Configuration (Database-Driven)

The system supports configurable follow-up campaigns **without code changes**:

```sql
-- Allows 1, 2, 5+ follow-ups via configuration only

INSERT INTO affiliate.followup_campaigns
  (id, name, max_stages, is_active)
VALUES
  (uuid1, 'Standard - 1 Followup', 1, true),
  (uuid2, 'Aggressive - 3 Followups', 3, true),
  (uuid3, 'Extended - 5 Followups', 5, true);

INSERT INTO affiliate.followup_stages
  (campaign_id, stage_number, delay_hours, subject_template, body_template)
VALUES
  (uuid1, 1, 24, 'Quick question about contact info', 'Hi {{creator_name}},\n\n...'),
  (uuid2, 1, 24, 'Question about contact details', 'Hi {{creator_name}},\n\n...'),
  (uuid2, 2, 72, 'Following up on collab interest', 'Hi {{creator_name}},\n\n...'),
  (uuid2, 3, 168, 'Last chance - interested?', 'Hi {{creator_name}},\n\n...');

-- Workflow automatically respects max_stages configuration
-- No code deployment needed to change follow-up behavior
```

---

## AUDIT & OBSERVABILITY

### Event Logging

Every workflow transition creates an event:

```sql
INSERT INTO affiliate.workflow_events (
    workflow_id, event_type, from_state, to_state,
    trigger_reason, actor, metadata, timestamp
)
VALUES (
    workflow_uuid,
    'CLASSIFICATION_COMPLETE',
    'CLASSIFYING',
    'INTERESTED',
    'intent=INTERESTED, confidence=0.92',
    'system:celery_worker_1',
    '{"intent":"INTERESTED","confidence":0.92,"model":"gpt-4o-mini"}',
    NOW()
);
```

### Audit Trail Completeness

The database enables **complete lead journey reconstruction**:

1. Original outreach email (messages table)
2. All creator replies (messages table)
3. Intent classification results (intent_classifications table)
4. Workflow state transitions (workflow_events table)
5. Follow-ups sent (followup_executions table)
6. Contact information extracted (creator_contacts table)
7. All system actions (audit_logs table)
8. Escalations (escalations table)

---

**PHASE 2 STATUS:** ✅ COMPLETE

**Document Output:**
- High-level architecture diagram (ASCII)
- Component responsibilities
- Communication flows
- 5 sequence diagrams
- Event flow diagrams
- State machine design with transitions
- Configuration design
- Audit & observability strategy

**Next Phase:** PHASE 3 — Database Architecture
