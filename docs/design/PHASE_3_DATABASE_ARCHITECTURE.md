# PHASE 3: DATABASE ARCHITECTURE
## TikTok Affiliate Email Automation System

**Date:** June 6, 2026  
**Database:** PostgreSQL 15+  
**Schema:** `affiliate` (isolated namespace)  
**Status:** Production-Ready Schema Design

---

## SCHEMA AUTHORITY (read first)

The **ORM in `backend/app/models/domain.py` is the runtime source of truth** — it is
what the application and the demo actually build. The DDL in `database/schema/*.sql`
is the canonical **design reference** (partitioning, indexes, triggers, CHECK
constraints, column comments) and is kept a strict superset of the ORM. Two columns
are intentionally named differently between the compact runtime ORM and the richer
reference DDL:

| ORM (runtime) | DDL (reference) | Note |
|---|---|---|
| `followup_executions.error_message` | `failure_reason` | same column, different name |
| `llm_requests.thread_id` / `input_tokens` / `output_tokens` / `success` | `message_id` / `prompt_tokens` / `completion_tokens` / `status` | ORM tracks LLM telemetry at thread grain with a compact column set |

Everything else lines up one-to-one.

---

## ENTITY RELATIONSHIP DIAGRAM

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    DATABASE SCHEMA: AFFILIATE                           │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  ┌──────────────────────┐      ┌──────────────────────────────────┐   │
│  │ email_accounts       │      │ creators                         │   │
│  ├──────────────────────┤      ├──────────────────────────────────┤   │
│  │ PK  id (UUID)        │      │ PK  id (UUID)                   │   │
│  │     email (UNIQUE)   │      │     email (UNIQUE)              │   │
│  │     display_name     │      │     name                        │   │
│  │     oauth_creds_enc  │      │     tiktok_handle               │   │
│  │     watch_expiry     │      │     status                      │   │
│  │     is_active        │      │     source                      │   │
│  │     daily_send_count │      │     created_at (PARTITION KEY)  │   │
│  │     created_at       │      │     updated_at                  │   │
│  └──────────────────────┘      └──────────────────────────────────┘   │
│           │                              │                             │
│           │1                             │1                            │
│           │                              │                             │
│           │ N                            │ N                           │
│           └──────────────────────────────┼──────────────────────────┐  │
│                                          │                          │  │
│  ┌──────────────────────────────────────▼──────────────────────┐  │  │
│  │ email_threads                                               │  │  │
│  ├──────────────────────────────────────────────────────────┤  │  │
│  │ PK  id (UUID)                                             │  │  │
│  │ FK  email_account_id → email_accounts                    │  │  │
│  │ FK  creator_id → creators                               │  │  │
│  │     gmail_thread_id (UNIQUE with email_account_id)      │  │  │
│  │     subject                                              │  │  │
│  │     is_read                                              │  │  │
│  │     last_message_at                                      │  │  │
│  │     message_count                                        │  │  │
│  │     created_at (PARTITION KEY)                          │  │  │
│  │     updated_at                                           │  │  │
│  └──────────────────────────────────────────────────────────┘  │  │
│           │                                                       │  │
│           │ N                                                     │  │
│           │                                                       │  │
│  ┌────────▼──────────────────────────────────────────────────┐  │  │
│  │ messages                                                   │  │  │
│  ├────────────────────────────────────────────────────────┤  │  │
│  │ PK  id (UUID)                                           │  │  │
│  │ FK  thread_id → email_threads                          │  │  │
│  │ FK  email_account_id → email_accounts                │  │  │
│  │     gmail_message_id (UNIQUE)                         │  │  │
│  │     direction (INBOUND|OUTBOUND)                      │  │  │
│  │     from_email, to_emails[], cc_emails[]             │  │  │
│  │     subject, body_text, body_html, snippet            │  │  │
│  │     gmail_labels[]                                    │  │  │
│  │     sent_at                                            │  │  │
│  │     is_automated, automation_stage                    │  │  │
│  │     created_at (PARTITION KEY)                       │  │  │
│  └────────────────────────────────────────────────────────┘  │  │
│           │                                                    │  │
│           │ N                                                  │  │
│           │                                                    │  │
│  ┌────────▼──────────────────────────────────────────────┐   │  │
│  │ intent_classifications                               │   │  │
│  ├────────────────────────────────────────────────────┤   │  │
│  │ PK  id (UUID)                                       │   │  │
│  │ FK  message_id → messages                         │   │  │
│  │ FK  thread_id → email_threads                     │   │  │
│  │     primary_intent (INTERESTED|NOT_INTERESTED|...) │   │  │
│  │     secondary_intents[] (ARRAY)                   │   │  │
│  │     confidence (0.0-1.0)                          │   │  │
│  │     whatsapp_detected, address_detected, phone... │   │  │
│  │     extracted_whatsapp, extracted_address, phone  │   │  │
│  │     llm_model, prompt_version, raw_llm_response  │   │  │
│  │     requires_human_review, reviewed_by, reviewed_at│  │  │
│  │     created_at (PARTITION KEY)                   │   │  │
│  └────────────────────────────────────────────────────┘   │  │
│           │                                                 │  │
│           └─────────────────────────────────────────────────┘  │
│                                                                 │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │ creator_contacts                                         │  │
│  ├──────────────────────────────────────────────────────────┤  │
│  │ PK  id (UUID)                                            │  │
│  │ FK  creator_id → creators                              │  │
│  │ UQ  (creator_id, contact_type, contact_value_hash)     │  │
│  │     contact_type (whatsapp|phone|address|email)       │  │
│  │     contact_value (ENCRYPTED AES-256)                 │  │
│  │     contact_value_hash (SHA-256 for dedup)            │  │
│  │     detected_by (llm|manual|regex)                    │  │
│  │     confidence (0.0-1.0)                              │  │
│  │     raw_extracted_text (plaintext for debugging)      │  │
│  │     is_verified (boolean, manual verification)        │  │
│  │     created_at                                        │  │
│  └──────────────────────────────────────────────────────────┘  │
│                                                                 │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │ followup_campaigns                                       │  │
│  ├──────────────────────────────────────────────────────────┤  │
│  │ PK  id (UUID)                                            │  │
│  │     name (UNIQUE - e.g., "Standard - 1 Followup")      │  │
│  │     description                                        │  │
│  │     is_active                                          │  │
│  │     max_stages (1, 2, 5, etc. - configurable)         │  │
│  │     created_at                                        │  │
│  │     updated_at                                        │  │
│  └──────────────────────────────────────────────────────────┘  │
│           │                                                     │
│           │ 1:N                                                 │
│           │                                                     │
│  ┌────────▼──────────────────────────────────────────────────┐ │
│  │ followup_stages                                          │ │
│  ├────────────────────────────────────────────────────────┤ │
│  │ PK  id (UUID)                                           │ │
│  │ FK  campaign_id → followup_campaigns                  │ │
│  │ UQ  (campaign_id, stage_number)                       │ │
│  │     stage_number (1, 2, 3, ... - position in campaign)│ │
│  │     delay_hours (24, 48, 72, etc.)                   │ │
│  │     subject_template (with {{creator_name}})        │ │
│  │     body_template (with {{creator_name}})           │ │
│  │     is_active                                        │ │
│  │     created_at, updated_at                          │ │
│  └────────────────────────────────────────────────────────┘ │
│           │                                                   │
│           │ 1:N                                               │
│           │                                                   │
│  ┌────────▼────────────────────────────────────────────────────┐
│  │ followup_executions                                         │
│  ├────────────────────────────────────────────────────────────┤
│  │ PK  id (UUID)                                               │
│  │ FK  thread_id → email_threads                             │
│  │ FK  stage_id → followup_stages                           │
│  │     scheduled_for (timestamp)                             │
│  │     sent_at (timestamp, NULL until sent)                 │
│  │     status (PENDING|SENT|FAILED|SKIPPED)                │
│  │     gmail_message_id (after sending)                    │
│  │     error_message (if FAILED)                          │
│  │     retry_count (0, 1, 2, ...)                        │
│  │     created_at (PARTITION KEY)                        │
│  │     updated_at                                        │
│  └────────────────────────────────────────────────────────────┘
│                                                                 │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │ workflow_events                                          │  │
│  ├──────────────────────────────────────────────────────────┤  │
│  │ PK  id (UUID)                                            │  │
│  │ FK  thread_id → email_threads                           │  │
│  │     event_type (REPLY_RECEIVED|CLASSIFICATION|...)     │  │
│  │     from_state (previous workflow state)               │  │
│  │     to_state (new workflow state)                      │  │
│  │     trigger_reason (string, optional metadata)        │  │
│  │     actor (system:celery_worker_1 | user:email)      │  │
│  │     metadata (JSONB: confidence, intent, etc.)       │  │
│  │     created_at (PARTITION KEY, IMMUTABLE)            │  │
│  └──────────────────────────────────────────────────────────┘  │
│                                                                 │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │ escalations                                              │  │
│  ├──────────────────────────────────────────────────────────┤  │
│  │ PK  id (UUID)                                            │  │
│  │ FK  thread_id → email_threads                           │  │
│  │     reason (CONTACT_SHARED|HUMAN_REVIEW|CLARIF...)   │  │
│  │     description (human-readable reason)                │  │
│  │     assigned_to (user email or NULL for inbox)       │  │
│  │     status (OPEN|IN_REVIEW|RESOLVED)                 │  │
│  │     resolved_at (NULL until resolved)                 │  │
│  │     resolution_notes                                  │  │
│  │     created_at (PARTITION KEY)                        │  │
│  │     updated_at                                        │  │
│  └──────────────────────────────────────────────────────────┘  │
│                                                                 │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │ audit_logs                                               │  │
│  ├──────────────────────────────────────────────────────────┤  │
│  │ PK  id (UUID)                                            │  │
│  │     entity_type (thread|escalation|contact|campaign)   │  │
│  │     entity_id (UUID of the entity)                     │  │
│  │     action (created|updated|deleted|classified|...)   │  │
│  │     actor (system:celery | user:email)                │  │
│  │     before_data (JSONB, NULL for creates)            │  │
│  │     after_data (JSONB)                                │  │
│  │     reason (user-provided or system generated)       │  │
│  │     created_at (PARTITION KEY, IMMUTABLE)            │  │
│  └──────────────────────────────────────────────────────────┘  │
│                                                                 │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │ dead_letter_jobs                                         │  │
│  ├──────────────────────────────────────────────────────────┤  │
│  │ PK  id (UUID)                                            │  │
│  │     job_type (process_reply|classify|send_followup)   │  │
│  │     payload (JSONB: thread_id, parameters)            │  │
│  │     error_message (exception details)                 │  │
│  │     retry_count (0, 1, 2, ... max 5)                 │  │
│  │     last_retry_at                                     │  │
│  │     status (PENDING|QUARANTINED|RESOLVED|ARCHIVED)  │  │
│  │     created_at (PARTITION KEY)                        │  │
│  └──────────────────────────────────────────────────────────┘  │
│                                                                 │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │ system_settings                                          │  │
│  ├──────────────────────────────────────────────────────────┤  │
│  │ PK  key (VARCHAR 255)                                    │  │
│  │     value (TEXT)                                        │  │
│  │     data_type (string|integer|boolean|json)           │  │
│  │     description                                        │  │
│  │     updated_by (user email)                           │  │
│  │     updated_at                                        │  │
│  └──────────────────────────────────────────────────────────┘  │
│                                                                 │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │ llm_requests                                             │  │
│  ├──────────────────────────────────────────────────────────┤  │
│  │ PK  id (UUID)                                            │  │
│  │ FK  thread_id → email_threads (optional)               │  │
│  │     model (gpt-4o-mini, gpt-4o, etc.)                 │  │
│  │     prompt_version (v1.0, v1.1, etc.)                │  │
│  │     tokens_in, tokens_out                             │  │
│  │     cost (calculated from token counts)               │  │
│  │     latency_ms                                        │  │
│  │     status (success|timeout|rate_limit|error)        │  │
│  │     error_message (if not success)                   │  │
│  │     created_at (PARTITION KEY)                       │  │
│  └──────────────────────────────────────────────────────────┘  │
│                                                                 │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │ processing_jobs                                          │  │
│  ├──────────────────────────────────────────────────────────┤  │
│  │ PK  id (UUID)                                            │  │
│  │     job_type (sync_gmail|send_followups|cleanup)      │  │
│  │     status (RUNNING|COMPLETED|FAILED)                 │  │
│  │     started_at                                        │  │
│  │     completed_at                                      │  │
│  │     records_processed (count)                         │  │
│  │     errors_count                                      │  │
│  │     error_details (JSONB)                             │  │
│  │     metadata (JSONB: parameters, results)            │  │
│  │     created_at (PARTITION KEY)                        │  │
│  └──────────────────────────────────────────────────────────┘  │
│                                                                 │
└─────────────────────────────────────────────────────────────────────────┘

Legend:
  PK = Primary Key
  FK = Foreign Key (enforced with ON DELETE CASCADE where specified)
  UQ = Unique Constraint
  PARTITION KEY = Used for table partitioning strategy
  ENCRYPTED = Value is encrypted using AES-256 in application layer
  ARRAY = PostgreSQL array type (native support)
  JSONB = PostgreSQL JSONB type (queryable JSON)
```

---

## DETAILED TABLE SPECIFICATIONS

### TABLE 1: email_accounts

**Purpose:** Stores Gmail/SMTP accounts authorized to send and receive emails

```sql
CREATE TABLE affiliate.email_accounts (
    id                       UUID        NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    email                    VARCHAR(255) NOT NULL UNIQUE,
    display_name             VARCHAR(255),
    oauth_credentials_encrypted TEXT     NOT NULL,  -- AES-256 encrypted JSON
    watch_expiry             TIMESTAMPTZ,           -- Gmail watch expires; renew < 7 days
    watch_resource_id        VARCHAR(255),          -- Opaque; returned by gmail.users.watch()
    watch_history_id         BIGINT,                -- For incremental sync
    is_active                BOOLEAN     NOT NULL DEFAULT TRUE,
    daily_send_count         INT         NOT NULL DEFAULT 0,
    daily_send_limit         INT         NOT NULL DEFAULT 500,
    last_sync_at             TIMESTAMPTZ,
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    CONSTRAINT email_accounts_daily_send_count_nonneg CHECK (daily_send_count >= 0),
    CONSTRAINT email_accounts_daily_send_limit_pos   CHECK (daily_send_limit > 0),
    CONSTRAINT email_accounts_watch_expiry_future    CHECK (watch_expiry > NOW())
);

CREATE INDEX idx_email_accounts_is_active    ON affiliate.email_accounts (is_active);
CREATE INDEX idx_email_accounts_watch_expiry ON affiliate.email_accounts (watch_expiry)
    WHERE watch_expiry IS NOT NULL;
CREATE INDEX idx_email_accounts_last_sync    ON affiliate.email_accounts (last_sync_at DESC)
    WHERE last_sync_at IS NOT NULL;

CREATE TRIGGER trg_email_accounts_updated_at
    BEFORE UPDATE ON affiliate.email_accounts
    FOR EACH ROW
    EXECUTE FUNCTION affiliate.fn_set_updated_at();

-- Columns
-- - oauth_credentials_encrypted: JSON{"access_token":"...", "refresh_token":"...", "expires_at": ISOdate}
--   Encrypted with AES-256 using ENCRYPTION_KEY environment variable
-- - watch_history_id: Allows partial Gmail sync (only sync since last historyId, not all messages)
```

---

### TABLE 2: creators

**Purpose:** Core table for TikTok creators/influencers

```sql
CREATE TABLE affiliate.creators (
    id                       UUID        NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    email                    VARCHAR(255) NOT NULL UNIQUE,
    name                     VARCHAR(255),
    tiktok_handle            VARCHAR(255),
    status                   VARCHAR(50) NOT NULL DEFAULT 'active',
        -- active|unsubscribed|opt_out|do_not_contact|never_responded
    source                   VARCHAR(100),  -- where we got their email (campaign_1, dataset_2, manual, etc.)
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_creators_status           ON affiliate.creators (status);
CREATE INDEX idx_creators_email_partial    ON affiliate.creators (email) WHERE status = 'active';
CREATE INDEX idx_creators_tiktok_handle    ON affiliate.creators (tiktok_handle)
    WHERE tiktok_handle IS NOT NULL;

CREATE TRIGGER trg_creators_updated_at
    BEFORE UPDATE ON affiliate.creators
    FOR EACH ROW
    EXECUTE FUNCTION affiliate.fn_set_updated_at();
```

---

### TABLE 3: email_threads

**Purpose:** Represents Gmail conversation threads between brand and creator

```sql
CREATE TABLE affiliate.email_threads (
    id                       UUID        NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    email_account_id         UUID        NOT NULL,
    creator_id               UUID        NOT NULL,
    gmail_thread_id          VARCHAR(255) NOT NULL,
    subject                  VARCHAR(1000),
    is_read                  BOOLEAN     NOT NULL DEFAULT FALSE,  -- In Gmail UI (workflow state)
    last_message_at          TIMESTAMPTZ,
    message_count            INT         NOT NULL DEFAULT 0,
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    CONSTRAINT fk_threads_email_account FOREIGN KEY (email_account_id)
        REFERENCES affiliate.email_accounts(id) ON DELETE CASCADE,
    CONSTRAINT fk_threads_creator FOREIGN KEY (creator_id)
        REFERENCES affiliate.creators(id) ON DELETE CASCADE,
    CONSTRAINT uq_threads_gmail_thread_account UNIQUE (gmail_thread_id, email_account_id)
);

CREATE INDEX idx_threads_email_account     ON affiliate.email_threads (email_account_id);
CREATE INDEX idx_threads_creator           ON affiliate.email_threads (creator_id);
CREATE INDEX idx_threads_is_read            ON affiliate.email_threads (is_read);
CREATE INDEX idx_threads_last_message       ON affiliate.email_threads (last_message_at DESC);
CREATE INDEX idx_threads_created            ON affiliate.email_threads (created_at DESC);

CREATE TRIGGER trg_threads_updated_at
    BEFORE UPDATE ON affiliate.email_threads
    FOR EACH ROW
    EXECUTE FUNCTION affiliate.fn_set_updated_at();
```

---

### TABLE 4: messages

**Purpose:** Individual email messages within threads

```sql
CREATE TABLE affiliate.messages (
    id                       UUID        NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    thread_id                UUID        NOT NULL,
    email_account_id         UUID        NOT NULL,
    gmail_message_id         VARCHAR(255) NOT NULL UNIQUE,
    direction                VARCHAR(10) NOT NULL,  -- INBOUND|OUTBOUND
    from_email               VARCHAR(255) NOT NULL,
    to_emails                TEXT[]      NOT NULL,
    cc_emails                TEXT[],
    subject                  VARCHAR(1000),
    body_text                TEXT,       -- plaintext version
    body_html                TEXT,       -- HTML version
    snippet                  TEXT,       -- Gmail's 140-char preview
    gmail_labels             TEXT[],     -- e.g., ['INBOX', 'UNREAD', 'STARRED']
    sent_at                  TIMESTAMPTZ NOT NULL,
    is_automated             BOOLEAN     NOT NULL DEFAULT FALSE,  -- System-generated?
    automation_stage         INT,        -- 1, 2, 3, etc. (which follow-up)
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    CONSTRAINT fk_messages_thread FOREIGN KEY (thread_id)
        REFERENCES affiliate.email_threads(id) ON DELETE CASCADE,
    CONSTRAINT fk_messages_account FOREIGN KEY (email_account_id)
        REFERENCES affiliate.email_accounts(id) ON DELETE CASCADE,
    CONSTRAINT chk_messages_direction CHECK (direction IN ('INBOUND', 'OUTBOUND')),
    CONSTRAINT chk_messages_automation_stage CHECK (automation_stage IS NULL OR automation_stage > 0)
);

CREATE INDEX idx_messages_thread             ON affiliate.messages (thread_id);
CREATE INDEX idx_messages_direction          ON affiliate.messages (direction);
CREATE INDEX idx_messages_sent_at             ON affiliate.messages (sent_at DESC);
CREATE INDEX idx_messages_created             ON affiliate.messages (created_at DESC);
CREATE INDEX idx_messages_is_automated        ON affiliate.messages (is_automated);
CREATE INDEX idx_messages_account_sent        ON affiliate.messages (email_account_id, sent_at DESC);

-- GIN index for searching labels
CREATE INDEX idx_messages_labels              ON affiliate.messages USING GIN (gmail_labels);
```

---

### TABLE 5: intent_classifications

**Purpose:** LLM-based intent classification results for each creator reply

```sql
CREATE TABLE affiliate.intent_classifications (
    id                       UUID        NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    message_id               UUID        NOT NULL,
    thread_id                UUID        NOT NULL,
    primary_intent           VARCHAR(50) NOT NULL,
        -- INTERESTED|NOT_INTERESTED|CLARIFICATION_REQUIRED|INTERESTED_CONTACT_SHARED|HUMAN_ESCALATION
    secondary_intents        TEXT[],     -- Array of additional intents detected
    confidence               NUMERIC(5,4) NOT NULL,  -- 0.0000-1.0000
    whatsapp_detected        BOOLEAN     NOT NULL DEFAULT FALSE,
    address_detected         BOOLEAN     NOT NULL DEFAULT FALSE,
    phone_detected           BOOLEAN     NOT NULL DEFAULT FALSE,
    extracted_whatsapp       VARCHAR(50),
    extracted_address        TEXT,
    extracted_phone          VARCHAR(50),
    llm_model                VARCHAR(100),  -- gpt-4o-mini, gpt-4o, etc.
    prompt_version           VARCHAR(50),   -- v1.0, v1.1, etc. for A/B testing
    raw_llm_response         JSONB,         -- Full LLM JSON response (audit)
    requires_human_review    BOOLEAN     NOT NULL DEFAULT FALSE,
    reviewed_by              VARCHAR(255),
    reviewed_at              TIMESTAMPTZ,
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    CONSTRAINT fk_classifications_message FOREIGN KEY (message_id)
        REFERENCES affiliate.messages(id) ON DELETE CASCADE,
    CONSTRAINT fk_classifications_thread FOREIGN KEY (thread_id)
        REFERENCES affiliate.email_threads(id) ON DELETE CASCADE,
    CONSTRAINT chk_classifications_confidence CHECK (confidence >= 0 AND confidence <= 1)
);

CREATE INDEX idx_classifications_message     ON affiliate.intent_classifications (message_id);
CREATE INDEX idx_classifications_thread      ON affiliate.intent_classifications (thread_id);
CREATE INDEX idx_classifications_primary     ON affiliate.intent_classifications (primary_intent);
CREATE INDEX idx_classifications_confidence  ON affiliate.intent_classifications (confidence DESC);
CREATE INDEX idx_classifications_needs_review ON affiliate.intent_classifications (requires_human_review)
    WHERE requires_human_review = TRUE;
CREATE INDEX idx_classifications_created     ON affiliate.intent_classifications (created_at DESC);

-- JSONB index for searching within raw_llm_response
CREATE INDEX idx_classifications_llm_response ON affiliate.intent_classifications USING GIN (raw_llm_response);
```

---

### TABLE 6: creator_contacts

**Purpose:** Encrypted contact information extracted from emails (WhatsApp, phone, address)

```sql
CREATE TABLE affiliate.creator_contacts (
    id                       UUID        NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    creator_id               UUID        NOT NULL,
    contact_type             VARCHAR(50) NOT NULL,  -- whatsapp|phone|address|email
    contact_value            TEXT        NOT NULL,  -- AES-256 encrypted
    contact_value_hash       VARCHAR(64) NOT NULL,  -- SHA-256 hash for dedup/lookup
    detected_by              VARCHAR(50),           -- llm|regex|manual|gmail_header
    confidence               NUMERIC(5,4),          -- 0.0000-1.0000 (NULL for manual)
    raw_extracted_text       TEXT,                  -- Plaintext original for debugging
    is_verified              BOOLEAN     NOT NULL DEFAULT FALSE,  -- Human reviewed & confirmed
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    CONSTRAINT fk_contacts_creator FOREIGN KEY (creator_id)
        REFERENCES affiliate.creators(id) ON DELETE CASCADE,
    CONSTRAINT chk_contacts_type CHECK (contact_type IN ('whatsapp', 'phone', 'address', 'email')),
    CONSTRAINT uq_contacts_creator_type_hash UNIQUE (creator_id, contact_type, contact_value_hash)
);

CREATE INDEX idx_contacts_creator           ON affiliate.creator_contacts (creator_id);
CREATE INDEX idx_contacts_type              ON affiliate.creator_contacts (contact_type);
CREATE INDEX idx_contacts_hash              ON affiliate.creator_contacts (contact_value_hash);
CREATE INDEX idx_contacts_verified          ON affiliate.creator_contacts (is_verified);
CREATE INDEX idx_contacts_confidence        ON affiliate.creator_contacts (confidence DESC)
    WHERE confidence IS NOT NULL;

-- Note: contact_value is encrypted at rest. Application layer handles encryption/decryption.
--       contact_value_hash allows deduplication without exposing plaintext.
```

---

### TABLE 7: followup_campaigns

**Purpose:** Configurable follow-up campaign templates (1, 2, 5+ stages without code changes)

```sql
CREATE TABLE affiliate.followup_campaigns (
    id                       UUID        NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    name                     VARCHAR(255) NOT NULL UNIQUE,
        -- e.g., "Standard - 1 Followup", "Aggressive - 3 Followups"
    description              TEXT,
    is_active                BOOLEAN     NOT NULL DEFAULT TRUE,
    max_stages               INT         NOT NULL DEFAULT 2,  -- 1, 2, 5, etc. - CONFIGURABLE!
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    CONSTRAINT chk_campaigns_max_stages CHECK (max_stages > 0 AND max_stages <= 10)
);

CREATE INDEX idx_campaigns_is_active         ON affiliate.followup_campaigns (is_active);

CREATE TRIGGER trg_campaigns_updated_at
    BEFORE UPDATE ON affiliate.followup_campaigns
    FOR EACH ROW
    EXECUTE FUNCTION affiliate.fn_set_updated_at();

-- Example data (no code changes needed):
-- INSERT INTO affiliate.followup_campaigns (name, max_stages) VALUES
--   ('1-Stage Campaign', 1),
--   ('2-Stage Campaign', 2),
--   ('5-Stage Campaign', 5);
```

---

### TABLE 8: followup_stages

**Purpose:** Individual stage templates within a campaign (subject, body, delay)

```sql
CREATE TABLE affiliate.followup_stages (
    id                       UUID        NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    campaign_id              UUID        NOT NULL,
    stage_number             INT         NOT NULL,  -- 1, 2, 3, ...
    delay_hours              INT         NOT NULL,  -- 24, 48, 72, ...
    subject_template         VARCHAR(1000) NOT NULL,
    body_template            TEXT        NOT NULL,  -- Can include {{creator_name}}
    is_active                BOOLEAN     NOT NULL DEFAULT TRUE,
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    CONSTRAINT fk_stages_campaign FOREIGN KEY (campaign_id)
        REFERENCES affiliate.followup_campaigns(id) ON DELETE CASCADE,
    CONSTRAINT uq_stages_campaign_number UNIQUE (campaign_id, stage_number),
    CONSTRAINT chk_stages_stage_number CHECK (stage_number > 0),
    CONSTRAINT chk_stages_delay_hours CHECK (delay_hours > 0 AND delay_hours < 720)
        -- Max 30 days
);

CREATE INDEX idx_stages_campaign             ON affiliate.followup_stages (campaign_id);
CREATE INDEX idx_stages_is_active            ON affiliate.followup_stages (is_active);

CREATE TRIGGER trg_stages_updated_at
    BEFORE UPDATE ON affiliate.followup_stages
    FOR EACH ROW
    EXECUTE FUNCTION affiliate.fn_set_updated_at();

-- Example: 3-stage campaign
-- INSERT INTO affiliate.followup_stages (campaign_id, stage_number, delay_hours, subject_template, body_template)
-- VALUES
--   (uuid1, 1, 24, 'Quick question', 'Hi {{creator_name}}, ...'),
--   (uuid1, 2, 72, 'Following up', 'Hi {{creator_name}}, ...'),
--   (uuid1, 3, 168, 'Last chance', 'Hi {{creator_name}}, ...');
```

---

### TABLE 9: followup_executions

**Purpose:** Track each sent follow-up (instance of a stage for a thread)

```sql
CREATE TABLE affiliate.followup_executions (
    id                       UUID        NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    thread_id                UUID        NOT NULL,
    stage_id                 UUID        NOT NULL,
    scheduled_for            TIMESTAMPTZ NOT NULL,
    sent_at                  TIMESTAMPTZ,           -- NULL until sent
    status                   VARCHAR(50) NOT NULL DEFAULT 'PENDING',
        -- PENDING|SENT|FAILED|SKIPPED
    gmail_message_id         VARCHAR(255),          -- Assigned after sending
    error_message            TEXT,                  -- If FAILED
    retry_count              INT         NOT NULL DEFAULT 0,
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    CONSTRAINT fk_executions_thread FOREIGN KEY (thread_id)
        REFERENCES affiliate.email_threads(id) ON DELETE CASCADE,
    CONSTRAINT fk_executions_stage FOREIGN KEY (stage_id)
        REFERENCES affiliate.followup_stages(id) ON DELETE CASCADE,
    CONSTRAINT chk_executions_status CHECK (status IN ('PENDING', 'SENT', 'FAILED', 'SKIPPED')),
    CONSTRAINT chk_executions_retry CHECK (retry_count >= 0 AND retry_count <= 5)
);

CREATE INDEX idx_executions_thread           ON affiliate.followup_executions (thread_id);
CREATE INDEX idx_executions_scheduled        ON affiliate.followup_executions (scheduled_for)
    WHERE status = 'PENDING';
CREATE INDEX idx_executions_status           ON affiliate.followup_executions (status);
CREATE INDEX idx_executions_sent_at          ON affiliate.followup_executions (sent_at DESC);

CREATE TRIGGER trg_executions_updated_at
    BEFORE UPDATE ON affiliate.followup_executions
    FOR EACH ROW
    EXECUTE FUNCTION affiliate.fn_set_updated_at();
```

---

### TABLE 10: workflow_events

**Purpose:** Immutable audit trail of every state transition and workflow event

```sql
CREATE TABLE affiliate.workflow_events (
    id                       UUID        NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    thread_id                UUID        NOT NULL,
    event_type               VARCHAR(100) NOT NULL,
        -- REPLY_RECEIVED|CLASSIFICATION_COMPLETE|FOLLOWUP_SCHEDULED|FOLLOWUP_SENT|
        -- ESCALATION_CREATED|STOP_CONDITION_MET|MANUAL_CLOSE|MANUAL_ESCALATE|
        -- STALE_TIMEOUT|ERROR_OCCURRED
    from_state               VARCHAR(50),           -- Previous workflow state (NULL if initial)
    to_state                 VARCHAR(50),           -- New workflow state
    trigger_reason           TEXT,                  -- Why did this transition happen?
    actor                    VARCHAR(255) NOT NULL, -- "system:celery_worker_1" or "user:admin@..."
    metadata                 JSONB,                 -- Additional context (intent, confidence, etc.)
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    CONSTRAINT fk_events_thread FOREIGN KEY (thread_id)
        REFERENCES affiliate.email_threads(id) ON DELETE CASCADE
);

-- Create partition on created_at (daily, auto-managed)
CREATE INDEX idx_events_thread               ON affiliate.workflow_events (thread_id);
CREATE INDEX idx_events_type                 ON affiliate.workflow_events (event_type);
CREATE INDEX idx_events_created              ON affiliate.workflow_events (created_at DESC);
CREATE INDEX idx_events_metadata             ON affiliate.workflow_events USING GIN (metadata);

-- NOTE: This table is APPEND-ONLY. No UPDATE or DELETE operations allowed (enforce via trigger).
```

---

### TABLE 11: escalations

**Purpose:** Track threads escalated for human review

```sql
CREATE TABLE affiliate.escalations (
    id                       UUID        NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    thread_id                UUID        NOT NULL,
    reason                   VARCHAR(100) NOT NULL,
        -- CONTACT_SHARED|HUMAN_REVIEW|CLARIFICATION_NEEDED|CREATOR_REPLIED_TO_AUTO|
        -- EMAIL_ONLY_REQUEST|COMPLEX_DISCUSSION
    description              TEXT,
    assigned_to              VARCHAR(255),          -- User email or NULL (inbox for all)
    status                   VARCHAR(50) NOT NULL DEFAULT 'OPEN',
        -- OPEN|IN_REVIEW|RESOLVED
    resolved_at              TIMESTAMPTZ,
    resolution_notes         TEXT,
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    CONSTRAINT fk_escalations_thread FOREIGN KEY (thread_id)
        REFERENCES affiliate.email_threads(id) ON DELETE CASCADE,
    CONSTRAINT chk_escalations_status CHECK (status IN ('OPEN', 'IN_REVIEW', 'RESOLVED')),
    CONSTRAINT chk_escalations_resolved_at CHECK (
        (status = 'RESOLVED' AND resolved_at IS NOT NULL) OR
        (status != 'RESOLVED' AND resolved_at IS NULL)
    )
);

CREATE INDEX idx_escalations_thread          ON affiliate.escalations (thread_id);
CREATE INDEX idx_escalations_status          ON affiliate.escalations (status);
CREATE INDEX idx_escalations_assigned        ON affiliate.escalations (assigned_to)
    WHERE assigned_to IS NOT NULL;
CREATE INDEX idx_escalations_created         ON affiliate.escalations (created_at DESC);

CREATE TRIGGER trg_escalations_updated_at
    BEFORE UPDATE ON affiliate.escalations
    FOR EACH ROW
    EXECUTE FUNCTION affiliate.fn_set_updated_at();
```

---

### TABLE 12: audit_logs

**Purpose:** General-purpose audit logging for compliance and debugging

```sql
CREATE TABLE affiliate.audit_logs (
    id                       UUID        NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    entity_type              VARCHAR(100) NOT NULL,  -- thread|escalation|contact|campaign|account|user
    entity_id                VARCHAR(255) NOT NULL,  -- UUID of the entity being audited
    action                   VARCHAR(100) NOT NULL,
        -- created|updated|deleted|classified|escalated|resolved|marked_read|marked_unread
    actor                    VARCHAR(255) NOT NULL,  -- "system:celery" or "user:admin@..."
    before_data              JSONB,                  -- NULL for creates
    after_data               JSONB,
    reason                   TEXT,                   -- Why did this action happen?
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    CONSTRAINT chk_audit_entity_id CHECK (entity_id ~ '^[0-9a-f\-]{36}$' OR entity_id ~ '^\w+@[\w.]+$')
        -- UUID or email format
);

CREATE INDEX idx_audit_entity                ON affiliate.audit_logs (entity_type, entity_id);
CREATE INDEX idx_audit_action                ON affiliate.audit_logs (action);
CREATE INDEX idx_audit_actor                 ON affiliate.audit_logs (actor);
CREATE INDEX idx_audit_created               ON affiliate.audit_logs (created_at DESC);
CREATE INDEX idx_audit_created_partitioned   ON affiliate.audit_logs (created_at DESC)
    WHERE created_at > NOW() - INTERVAL '90 days';  -- Recent audits

-- APPEND-ONLY trigger can be added to prevent accidental DELETE
```

---

### TABLE 13: dead_letter_jobs

**Purpose:** Failed Celery tasks that need human review

```sql
CREATE TABLE affiliate.dead_letter_jobs (
    id                       UUID        NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    job_type                 VARCHAR(100) NOT NULL,
        -- process_reply|classify_intent|send_followup|escalate|sync_gmail
    payload                  JSONB       NOT NULL,  -- Original task parameters
    error_message            TEXT        NOT NULL,  -- Exception message
    error_traceback          TEXT,                  -- Full stack trace
    retry_count              INT         NOT NULL DEFAULT 0,
    last_retry_at            TIMESTAMPTZ,
    status                   VARCHAR(50) NOT NULL DEFAULT 'PENDING',
        -- PENDING|RETRY_SCHEDULED|QUARANTINED|RESOLVED|ARCHIVED
    resolution_notes         TEXT,
    resolved_by              VARCHAR(255),
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    CONSTRAINT chk_dlj_retry_count CHECK (retry_count >= 0 AND retry_count <= 5)
);

CREATE INDEX idx_dlj_job_type                ON affiliate.dead_letter_jobs (job_type);
CREATE INDEX idx_dlj_status                  ON affiliate.dead_letter_jobs (status);
CREATE INDEX idx_dlj_created                 ON affiliate.dead_letter_jobs (created_at DESC);
CREATE INDEX idx_dlj_last_retry              ON affiliate.dead_letter_jobs (last_retry_at);

CREATE TRIGGER trg_dlj_updated_at
    BEFORE UPDATE ON affiliate.dead_letter_jobs
    FOR EACH ROW
    EXECUTE FUNCTION affiliate.fn_set_updated_at();
```

---

### TABLE 14: system_settings

**Purpose:** Configuration key-value store (single source of truth for runtime settings)

```sql
CREATE TABLE affiliate.system_settings (
    key                      VARCHAR(255) NOT NULL PRIMARY KEY,
    value                    TEXT        NOT NULL,
    data_type                VARCHAR(50) NOT NULL,  -- string|integer|boolean|json|float
    description              TEXT,
    updated_by               VARCHAR(255),
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    CONSTRAINT chk_settings_data_type CHECK (
        data_type IN ('string', 'integer', 'boolean', 'json', 'float')
    )
);

-- Example entries:
-- key: classification_confidence_threshold
-- value: 0.80
-- data_type: float
-- key: max_follow_ups
-- value: 2
-- data_type: integer
-- key: enable_pub_sub
-- value: true
-- data_type: boolean
```

---

### TABLE 15: llm_requests

**Purpose:** Track all LLM API calls for cost tracking and performance monitoring

```sql
CREATE TABLE affiliate.llm_requests (
    id                       UUID        NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    thread_id                UUID,       -- NULL for system-level calls
    model                    VARCHAR(100) NOT NULL,  -- gpt-4o-mini, gpt-4o, etc.
    prompt_version           VARCHAR(50),
    tokens_in                INT         NOT NULL,
    tokens_out               INT         NOT NULL,
    cost                     NUMERIC(10,6) NOT NULL,  -- USD
    latency_ms               INT         NOT NULL,
    status                   VARCHAR(50) NOT NULL,
        -- success|timeout|rate_limit|authentication_error|other_error
    error_message            TEXT,
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    CONSTRAINT fk_llm_thread FOREIGN KEY (thread_id)
        REFERENCES affiliate.email_threads(id) ON DELETE SET NULL
);

CREATE INDEX idx_llm_thread                  ON affiliate.llm_requests (thread_id);
CREATE INDEX idx_llm_model                   ON affiliate.llm_requests (model);
CREATE INDEX idx_llm_status                  ON affiliate.llm_requests (status);
CREATE INDEX idx_llm_created                 ON affiliate.llm_requests (created_at DESC);
CREATE INDEX idx_llm_cost                    ON affiliate.llm_requests (cost DESC)
    WHERE status = 'success';

-- Query for cost tracking: SELECT SUM(cost) FROM llm_requests WHERE created_at > NOW() - INTERVAL '1 month';
```

---

### TABLE 16: processing_jobs

**Purpose:** Scheduled job execution logs (hourly syncs, daily cleanups, etc.)

```sql
CREATE TABLE affiliate.processing_jobs (
    id                       UUID        NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
    job_type                 VARCHAR(100) NOT NULL,
        -- sync_gmail_accounts|send_scheduled_followups|clean_stale_workflows|
        -- reset_daily_send_counts|process_dead_letter_queue|generate_reports
    status                   VARCHAR(50) NOT NULL,
        -- RUNNING|COMPLETED|FAILED|PARTIAL
    started_at               TIMESTAMPTZ NOT NULL,
    completed_at             TIMESTAMPTZ,
    records_processed        INT,
    records_failed           INT,
    error_details            JSONB,      -- If FAILED or PARTIAL
    metadata                 JSONB,      -- Job-specific data (parameters, results)
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_jobs_type                   ON affiliate.processing_jobs (job_type);
CREATE INDEX idx_jobs_status                 ON affiliate.processing_jobs (status);
CREATE INDEX idx_jobs_started                ON affiliate.processing_jobs (started_at DESC);
```

---

## INDEXING STRATEGY

### Composite Indexes (for common queries)

```sql
-- Frequently queried: "Get unread threads for an account"
CREATE INDEX idx_threads_account_unread ON affiliate.email_threads (email_account_id, is_read DESC)
    WHERE is_read = FALSE;

-- "Get pending follow-ups to send"
CREATE INDEX idx_executions_pending_scheduled ON affiliate.followup_executions (scheduled_for)
    WHERE status = 'PENDING' AND scheduled_for <= NOW();

-- "Get recent messages for a thread"
CREATE INDEX idx_messages_thread_sent ON affiliate.messages (thread_id, sent_at DESC);

-- "Get inbound messages for classification"
CREATE INDEX idx_messages_inbound_unclassified ON affiliate.messages (thread_id, direction)
    WHERE direction = 'INBOUND' AND created_at > NOW() - INTERVAL '30 days';

-- "Get active escalations"
CREATE INDEX idx_escalations_status_created ON affiliate.escalations (status, created_at DESC)
    WHERE status IN ('OPEN', 'IN_REVIEW');

-- "Get creator contacts by type"
CREATE INDEX idx_contacts_type_verified ON affiliate.creator_contacts (contact_type, is_verified);
```

### Full-Text Search (optional, for advanced queries)

```sql
-- Create trigram indexes for fuzzy text search
CREATE INDEX idx_creators_email_trigram ON affiliate.creators USING GIN (email gin_trgm_ops);
CREATE INDEX idx_creators_name_trigram  ON affiliate.creators USING GIN (name gin_trgm_ops);

-- Usage: SELECT * FROM affiliate.creators WHERE email % 'jon@example.com';
```

---

## PARTITIONING STRATEGY

### Partition by Date (for large tables)

When a table reaches >1 GB:

```sql
-- Partition messages table by month (created_at)
ALTER TABLE affiliate.messages
    PARTITION BY RANGE (created_at);

CREATE TABLE affiliate.messages_2026_06 PARTITION OF affiliate.messages
    FOR VALUES FROM ('2026-06-01') TO ('2026-07-01');

CREATE TABLE affiliate.messages_2026_07 PARTITION OF affiliate.messages
    FOR VALUES FROM ('2026-07-01') TO ('2026-08-01');

-- Auto-create partitions via script (monthly)
-- Aggregate queries benefit: SELECT * FROM messages WHERE created_at > NOW() - INTERVAL '90 days'
--   → Scans only 3 partitions instead of entire table
```

### Partition Plan

| Table | Size Trigger | Key | Frequency |
|-------|---|---|---|
| messages | 500 MB | created_at | Monthly |
| workflow_events | 500 MB | created_at | Monthly |
| audit_logs | 1 GB | created_at | Monthly |
| intent_classifications | 250 MB | created_at | Monthly |
| llm_requests | 250 MB | created_at | Monthly |
| Others | - | N/A | Not partitioned |

---

## CONSTRAINTS & REFERENTIAL INTEGRITY

### Cascading Deletes

```sql
-- If creator is deleted, all related data cascades:
creator_id → email_threads → messages → intent_classifications
          → creator_contacts
          → escalations

-- If email_account deleted:
email_account_id → email_threads → messages
                → followup_executions (via thread)
```

### Check Constraints

- confidence scores between 0.0 and 1.0
- daily_send_count >= 0, daily_send_limit > 0
- stage_number > 0, delay_hours > 0
- retry_count <= 5
- status values from enum
- workflow state values valid

---

## MIGRATION STRATEGY

### Initial Setup (Phase 1)

```bash
# 1. Create schema
alembic init alembic

# 2. Generate initial migration from ORM models
alembic revision --autogenerate -m "001_initial_schema"

# 3. Run migration (creates all tables)
alembic upgrade head

# 4. Load seed data (campaigns, system settings)
psql -f scripts/seed_data.sql
```

### Ongoing Migrations (Phase 2+)

```bash
# Add new field to intent_classifications table
alembic revision -m "002_add_classification_score"
# Edit alembic/versions/002_*.py to add column
alembic upgrade head

# Add partitioning (when messages > 500 MB)
alembic revision -m "003_partition_messages_table"
alembic upgrade head
```

### Backward Compatibility

- All new columns have DEFAULT values
- Never delete columns (mark as deprecated instead)
- New constraints use WHERE clauses to exclude existing data

---

## DATA RETENTION & ARCHIVAL

### Retention Policy

| Table | Retention | Action |
|-------|-----------|--------|
| email_threads | 2 years | Archive to S3, then delete |
| messages | 2 years | Archive to S3, then delete |
| intent_classifications | 1 year | Archive to S3, then delete |
| audit_logs | 2 years | Archive to S3, then delete |
| workflow_events | 2 years | Archive to S3, then delete |
| creator_contacts | 5 years | Keep encrypted (GDPR) |
| creator_contacts (deleted) | 30 days | Purge after deletion |
| escalations | 2 years | Archive |
| dead_letter_jobs | 90 days | Archive then delete |
| llm_requests | 1 year | Archive for cost analysis |

### Archival Process

```sql
-- Example: Archive messages older than 2 years
INSERT INTO s3_archive.messages
SELECT * FROM affiliate.messages
WHERE created_at < NOW() - INTERVAL '2 years';

DELETE FROM affiliate.messages
WHERE created_at < NOW() - INTERVAL '2 years';

-- Run nightly as scheduled Celery task
```

---

## QUERY EXAMPLES

### Find all interested creators with no contact info

```sql
SELECT DISTINCT c.id, c.email, c.name
FROM affiliate.creators c
WHERE c.id IN (
    SELECT DISTINCT et.creator_id
    FROM affiliate.email_threads et
    WHERE et.id IN (
        SELECT DISTINCT ic.thread_id
        FROM affiliate.intent_classifications ic
        WHERE ic.primary_intent = 'INTERESTED'
        AND ic.confidence > 0.80
        AND ic.address_detected = FALSE
        AND ic.whatsapp_detected = FALSE
        AND ic.phone_detected = FALSE
    )
    AND NOT EXISTS (
        SELECT 1 FROM affiliate.escalations e
        WHERE e.thread_id = et.id AND e.status != 'RESOLVED'
    )
)
ORDER BY c.created_at DESC;
```

### Complete lead journey audit trail

```sql
SELECT 
    we.created_at,
    we.event_type,
    we.from_state,
    we.to_state,
    we.trigger_reason,
    ic.primary_intent,
    ic.confidence,
    m.direction,
    m.subject,
    m.body_text
FROM affiliate.workflow_events we
LEFT JOIN affiliate.intent_classifications ic 
    ON we.thread_id = ic.thread_id
LEFT JOIN affiliate.messages m 
    ON ic.message_id = m.id
WHERE we.thread_id = $1
ORDER BY we.created_at ASC;
```

### Cost analysis (LLM spending)

```sql
SELECT 
    model,
    DATE(created_at) as date,
    COUNT(*) as requests,
    ROUND(SUM(tokens_in)::numeric, 0) as total_tokens_in,
    ROUND(SUM(tokens_out)::numeric, 0) as total_tokens_out,
    ROUND(SUM(cost)::numeric, 2) as total_cost,
    ROUND(AVG(latency_ms)::numeric, 1) as avg_latency_ms
FROM affiliate.llm_requests
WHERE created_at > NOW() - INTERVAL '30 days'
GROUP BY model, DATE(created_at)
ORDER BY date DESC, model;
```

---

## DATABASE CONNECTION POOLING

```python
# SQLAlchemy async configuration (backend/app/db/session.py)
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.pool import NullPool, QueuePool

engine = create_async_engine(
    DATABASE_URL,
    echo=False,
    # Connection pool configuration
    poolclass=QueuePool,
    pool_size=20,           # Connections per worker process
    max_overflow=40,        # Additional connections when needed
    pool_pre_ping=True,     # Test connection before using (prevents "lost connection" errors)
    pool_recycle=3600,      # Recycle connections every hour
)
```

---

## BACKUP & DISASTER RECOVERY

### Backup Strategy

```bash
# Daily full backup (compressed, retained 30 days)
pg_dump -Fc -h localhost -U postgres affiliate > backups/affiliate_$(date +%Y%m%d).sql.gz

# Backup size: ~100-200 MB (compressed)
# Retention: 30 days

# Continuous archiving (for point-in-time recovery)
# WAL-G or similar tool configured in PostgreSQL
```

### Point-in-Time Recovery

```sql
-- Restore to specific timestamp
SELECT pg_switch_wal();  -- Flush current WAL
-- Run: pg_basebackup + replay WAL files up to target time
```

---

**PHASE 3 STATUS:** ✅ COMPLETE

**Deliverables:**
- Complete ER diagram (ASCII)
- 16 detailed table specifications
- Constraints, indexes, triggers
- Partitioning strategy (ready for >1 GB tables)
- Migration strategy (Alembic)
- Data retention & archival policy
- Query examples for audit trails & analysis
- Backup & disaster recovery strategy

**Next Phase:** PHASE 4 — LLM Design (Intent Classification)

---

Generated: June 6, 2026  
Version: 1.0  
Status: Production-Ready
