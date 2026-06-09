-- =============================================================================
-- FILE: 001_initial_schema.sql
-- PROJECT: TikTok Affiliate Email Automation System
-- DESCRIPTION: Initial database schema with all 17 core tables, indexes,
--              triggers, constraints, seed data, and GRANT statements.
-- AUTHOR: System
-- DATE: 2026-06-06
-- =============================================================================

-- Enable required extensions
CREATE EXTENSION IF NOT EXISTS "pgcrypto";      -- gen_random_uuid(), pgp_sym_encrypt
CREATE EXTENSION IF NOT EXISTS "pg_trgm";       -- trigram indexes for ILIKE searches
CREATE EXTENSION IF NOT EXISTS "btree_gin";     -- GIN indexes on scalar types
CREATE EXTENSION IF NOT EXISTS "citext";        -- case-insensitive text

-- =============================================================================
-- SCHEMA SETUP
-- =============================================================================

CREATE SCHEMA IF NOT EXISTS affiliate;
SET search_path TO affiliate, public;

-- =============================================================================
-- SECTION 1: SHARED TRIGGER FUNCTION — updated_at auto-maintenance
-- =============================================================================

CREATE OR REPLACE FUNCTION affiliate.fn_set_updated_at()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$;

COMMENT ON FUNCTION affiliate.fn_set_updated_at() IS
    'Generic trigger function that sets updated_at to NOW() on every UPDATE.';

-- =============================================================================
-- SECTION 2: TABLE DEFINITIONS
-- =============================================================================

-- -----------------------------------------------------------------------------
-- TABLE 1: email_accounts
-- Stores Gmail/SMTP accounts used to send and receive campaign emails.
-- Each account has OAuth credentials (encrypted at rest) and Gmail push
-- notification watch metadata for real-time inbound processing.
-- -----------------------------------------------------------------------------

CREATE TABLE affiliate.email_accounts (
    id                       UUID        NOT NULL DEFAULT gen_random_uuid(),
    email                    VARCHAR(255) NOT NULL,
    display_name             VARCHAR(255),
    oauth_credentials_encrypted TEXT     NOT NULL,   -- AES-256 encrypted JSON blob
    watch_expiry             TIMESTAMPTZ,             -- Gmail push notification expiry (renew < 7 days)
    watch_resource_id        VARCHAR(255),            -- Gmail API watchResourceId
    watch_history_id         BIGINT,                  -- Last processed Gmail historyId
    is_active                BOOLEAN     NOT NULL DEFAULT TRUE,
    daily_send_count         INT         NOT NULL DEFAULT 0,
    daily_send_limit         INT         NOT NULL DEFAULT 500,
    last_sync_at             TIMESTAMPTZ,             -- Last time this account was polled/synced
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT email_accounts_pkey     PRIMARY KEY (id),
    CONSTRAINT email_accounts_email_uq UNIQUE (email),
    CONSTRAINT email_accounts_daily_send_count_nonneg CHECK (daily_send_count >= 0),
    CONSTRAINT email_accounts_daily_send_limit_pos   CHECK (daily_send_limit > 0)
);

COMMENT ON TABLE  affiliate.email_accounts                            IS 'Gmail/SMTP accounts used to send and receive affiliate campaign emails.';
COMMENT ON COLUMN affiliate.email_accounts.id                         IS 'Surrogate primary key — UUID v4.';
COMMENT ON COLUMN affiliate.email_accounts.email                      IS 'Full email address used as sender/receiver identity.';
COMMENT ON COLUMN affiliate.email_accounts.display_name               IS 'Human-readable sender name shown in the From header.';
COMMENT ON COLUMN affiliate.email_accounts.oauth_credentials_encrypted IS 'AES-256 encrypted JSON containing access_token, refresh_token, token_expiry, scopes.';
COMMENT ON COLUMN affiliate.email_accounts.watch_expiry               IS 'When the Gmail Pub/Sub push watch expires. Must be renewed before this time.';
COMMENT ON COLUMN affiliate.email_accounts.watch_resource_id          IS 'Opaque resource identifier returned by gmail.users.watch().';
COMMENT ON COLUMN affiliate.email_accounts.watch_history_id           IS 'Highest historyId processed; used as startHistoryId for incremental sync.';
COMMENT ON COLUMN affiliate.email_accounts.is_active                  IS 'FALSE disables sending and stops watch renewal for this account.';
COMMENT ON COLUMN affiliate.email_accounts.daily_send_count           IS 'Emails sent today; reset to 0 by the nightly maintenance job.';
COMMENT ON COLUMN affiliate.email_accounts.daily_send_limit           IS 'Maximum emails this account may send per calendar day.';
COMMENT ON COLUMN affiliate.email_accounts.last_sync_at               IS 'Timestamp of the last successful push notification or poll cycle.';

CREATE INDEX idx_email_accounts_is_active    ON affiliate.email_accounts (is_active);
CREATE INDEX idx_email_accounts_watch_expiry ON affiliate.email_accounts (watch_expiry)
    WHERE watch_expiry IS NOT NULL;

CREATE TRIGGER trg_email_accounts_updated_at
    BEFORE UPDATE ON affiliate.email_accounts
    FOR EACH ROW EXECUTE FUNCTION affiliate.fn_set_updated_at();


-- -----------------------------------------------------------------------------
-- TABLE 2: creators
-- Core table for TikTok creator/influencer records.
-- Each creator is uniquely identified by email address.
-- -----------------------------------------------------------------------------

CREATE TABLE affiliate.creators (
    id              UUID        NOT NULL DEFAULT gen_random_uuid(),
    email           VARCHAR(255) NOT NULL,
    name            VARCHAR(255),
    tiktok_handle   VARCHAR(255),
    status          VARCHAR(50) NOT NULL DEFAULT 'active',
    source          VARCHAR(100),                               -- e.g. 'csv_import', 'manual', 'scraper'
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT creators_pkey      PRIMARY KEY (id),
    CONSTRAINT creators_email_uq  UNIQUE (email),
    CONSTRAINT creators_status_ck CHECK (status IN ('active', 'blacklisted', 'completed'))
);

COMMENT ON TABLE  affiliate.creators              IS 'TikTok creators/influencers targeted by the affiliate outreach campaigns.';
COMMENT ON COLUMN affiliate.creators.id           IS 'Surrogate primary key — UUID v4.';
COMMENT ON COLUMN affiliate.creators.email        IS 'Primary contact email; must be unique across all creators.';
COMMENT ON COLUMN affiliate.creators.name         IS 'Creator full name or display name as known.';
COMMENT ON COLUMN affiliate.creators.tiktok_handle IS 'TikTok @handle (without @) for reference/reporting.';
COMMENT ON COLUMN affiliate.creators.status       IS 'Lifecycle state: active=being outreached, blacklisted=do-not-contact, completed=deal closed.';
COMMENT ON COLUMN affiliate.creators.source       IS 'Acquisition channel (csv_import / manual / scraper / referral).';

CREATE INDEX idx_creators_email         ON affiliate.creators (email);
CREATE INDEX idx_creators_tiktok_handle ON affiliate.creators (tiktok_handle)
    WHERE tiktok_handle IS NOT NULL;
CREATE INDEX idx_creators_status        ON affiliate.creators (status);
CREATE INDEX idx_creators_status_created ON affiliate.creators (status, created_at DESC);

CREATE TRIGGER trg_creators_updated_at
    BEFORE UPDATE ON affiliate.creators
    FOR EACH ROW EXECUTE FUNCTION affiliate.fn_set_updated_at();


-- -----------------------------------------------------------------------------
-- TABLE 3: creator_contacts
-- Additional contact methods detected in reply emails (WhatsApp, phone, address).
-- contact_value is stored encrypted; contact_value_hash (SHA-256) allows
-- deduplication without decrypting.
-- -----------------------------------------------------------------------------

CREATE TABLE affiliate.creator_contacts (
    id                    UUID        NOT NULL DEFAULT gen_random_uuid(),
    creator_id            UUID        NOT NULL,
    contact_type          VARCHAR(50) NOT NULL,   -- whatsapp / address / phone / other
    contact_value         TEXT        NOT NULL,   -- Encrypted PII
    contact_value_hash    VARCHAR(64) NOT NULL,   -- SHA-256(plaintext) for dedup
    detected_by           VARCHAR(50),            -- llm / regex / manual
    confidence            DECIMAL(5,4),           -- 0.0000–1.0000
    raw_extracted_text    TEXT,                   -- Original text snippet before normalisation
    is_verified           BOOLEAN     NOT NULL DEFAULT FALSE,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT creator_contacts_pkey   PRIMARY KEY (id),
    CONSTRAINT creator_contacts_uq     UNIQUE (creator_id, contact_type, contact_value_hash),
    CONSTRAINT creator_contacts_fk_creator FOREIGN KEY (creator_id)
        REFERENCES affiliate.creators (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT creator_contacts_type_ck CHECK (contact_type IN ('whatsapp', 'address', 'phone', 'other')),
    CONSTRAINT creator_contacts_detected_by_ck CHECK (detected_by IN ('llm', 'regex', 'manual')),
    CONSTRAINT creator_contacts_confidence_ck CHECK (confidence BETWEEN 0.0 AND 1.0)
);

COMMENT ON TABLE  affiliate.creator_contacts                   IS 'Additional PII contact data extracted from creator reply emails.';
COMMENT ON COLUMN affiliate.creator_contacts.id                IS 'Surrogate primary key — UUID v4.';
COMMENT ON COLUMN affiliate.creator_contacts.creator_id        IS 'FK to creators — the owning creator.';
COMMENT ON COLUMN affiliate.creator_contacts.contact_type      IS 'Type of contact: whatsapp, address, phone, other.';
COMMENT ON COLUMN affiliate.creator_contacts.contact_value     IS 'Encrypted PII value (AES-256). Decrypt in application layer only.';
COMMENT ON COLUMN affiliate.creator_contacts.contact_value_hash IS 'SHA-256 hex digest of the plaintext value for deduplication queries.';
COMMENT ON COLUMN affiliate.creator_contacts.detected_by       IS 'How the contact was extracted: llm / regex / manual.';
COMMENT ON COLUMN affiliate.creator_contacts.confidence        IS 'Extraction confidence score from LLM or regex classifier (0–1).';
COMMENT ON COLUMN affiliate.creator_contacts.raw_extracted_text IS 'Verbatim text span from which the contact was parsed.';
COMMENT ON COLUMN affiliate.creator_contacts.is_verified       IS 'TRUE after a human operator has validated this contact.';

CREATE INDEX idx_creator_contacts_creator_id   ON affiliate.creator_contacts (creator_id);
CREATE INDEX idx_creator_contacts_type         ON affiliate.creator_contacts (contact_type);
CREATE INDEX idx_creator_contacts_creator_type ON affiliate.creator_contacts (creator_id, contact_type);
CREATE INDEX idx_creator_contacts_hash         ON affiliate.creator_contacts (contact_value_hash);


-- -----------------------------------------------------------------------------
-- TABLE 4: email_threads
-- Groups individual messages into Gmail thread conversations.
-- One thread ↔ one creator ↔ one email_account.
-- -----------------------------------------------------------------------------

CREATE TABLE affiliate.email_threads (
    id                UUID        NOT NULL DEFAULT gen_random_uuid(),
    gmail_thread_id   VARCHAR(255) NOT NULL,
    email_account_id  UUID        NOT NULL,
    creator_id        UUID        NOT NULL,
    subject           VARCHAR(1000),
    is_read           BOOLEAN     NOT NULL DEFAULT FALSE,
    last_message_at   TIMESTAMPTZ,
    message_count     INT         NOT NULL DEFAULT 0,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT email_threads_pkey       PRIMARY KEY (id),
    CONSTRAINT email_threads_gmail_uq   UNIQUE (gmail_thread_id, email_account_id),
    CONSTRAINT email_threads_fk_account FOREIGN KEY (email_account_id)
        REFERENCES affiliate.email_accounts (id) ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT email_threads_fk_creator FOREIGN KEY (creator_id)
        REFERENCES affiliate.creators (id) ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT email_threads_message_count_nonneg CHECK (message_count >= 0)
);

COMMENT ON TABLE  affiliate.email_threads                    IS 'Gmail conversation threads grouping messages for a specific creator.';
COMMENT ON COLUMN affiliate.email_threads.id                 IS 'Surrogate primary key — UUID v4.';
COMMENT ON COLUMN affiliate.email_threads.gmail_thread_id    IS 'Native Gmail threadId (opaque string).';
COMMENT ON COLUMN affiliate.email_threads.email_account_id   IS 'FK to email_accounts — which account owns this thread.';
COMMENT ON COLUMN affiliate.email_threads.creator_id         IS 'FK to creators — which creator this thread belongs to.';
COMMENT ON COLUMN affiliate.email_threads.subject            IS 'Subject line of the first message in the thread.';
COMMENT ON COLUMN affiliate.email_threads.is_read            IS 'FALSE if the latest inbound message has not been reviewed.';
COMMENT ON COLUMN affiliate.email_threads.last_message_at    IS 'Timestamp of the most recent message in the thread.';
COMMENT ON COLUMN affiliate.email_threads.message_count      IS 'Denormalised count of messages; incremented on insert for fast reads.';

CREATE INDEX idx_email_threads_creator_id      ON affiliate.email_threads (creator_id);
CREATE INDEX idx_email_threads_is_read         ON affiliate.email_threads (is_read) WHERE is_read = FALSE;
CREATE INDEX idx_email_threads_last_message_at ON affiliate.email_threads (last_message_at DESC);
CREATE INDEX idx_email_threads_account         ON affiliate.email_threads (email_account_id);

CREATE TRIGGER trg_email_threads_updated_at
    BEFORE UPDATE ON affiliate.email_threads
    FOR EACH ROW EXECUTE FUNCTION affiliate.fn_set_updated_at();


-- -----------------------------------------------------------------------------
-- TABLE 5: messages
-- Individual email messages, partitioned by sent_at (monthly ranges).
-- The partition key must be included in every index on this table.
-- -----------------------------------------------------------------------------

CREATE TABLE affiliate.messages (
    id                UUID        NOT NULL DEFAULT gen_random_uuid(),
    gmail_message_id  VARCHAR(255) NOT NULL,
    thread_id         UUID        NOT NULL,
    email_account_id  UUID        NOT NULL,
    direction         VARCHAR(10) NOT NULL,    -- inbound / outbound
    from_email        VARCHAR(255) NOT NULL,
    to_emails         TEXT[]      NOT NULL,
    cc_emails         TEXT[],
    subject           VARCHAR(1000),
    body_text         TEXT,
    body_html         TEXT,
    snippet           TEXT,                    -- Gmail 200-char snippet
    gmail_labels      TEXT[],
    sent_at           TIMESTAMPTZ NOT NULL,
    is_automated      BOOLEAN     NOT NULL DEFAULT FALSE,
    automation_stage  INT,                     -- Follow-up stage number that generated this message
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT messages_pkey         PRIMARY KEY (id, sent_at),
    CONSTRAINT messages_gmail_msg_uq UNIQUE (gmail_message_id, sent_at),
    CONSTRAINT messages_fk_thread    FOREIGN KEY (thread_id)
        REFERENCES affiliate.email_threads (id) ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT messages_fk_account   FOREIGN KEY (email_account_id)
        REFERENCES affiliate.email_accounts (id) ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT messages_direction_ck CHECK (direction IN ('inbound', 'outbound')),
    CONSTRAINT messages_automation_stage_ck CHECK (automation_stage IS NULL OR automation_stage >= 1)
) PARTITION BY RANGE (sent_at);

COMMENT ON TABLE  affiliate.messages                  IS 'Individual email messages, range-partitioned by sent_at (monthly).';
COMMENT ON COLUMN affiliate.messages.id               IS 'Surrogate primary key — UUID v4 (composite PK with sent_at for partitioning).';
COMMENT ON COLUMN affiliate.messages.gmail_message_id IS 'Native Gmail messageId (globally unique within Gmail).';
COMMENT ON COLUMN affiliate.messages.thread_id        IS 'FK to email_threads — the parent conversation.';
COMMENT ON COLUMN affiliate.messages.email_account_id IS 'FK to email_accounts — which account sent/received this message.';
COMMENT ON COLUMN affiliate.messages.direction        IS 'inbound = received from creator; outbound = sent by us.';
COMMENT ON COLUMN affiliate.messages.from_email       IS 'Sender email address.';
COMMENT ON COLUMN affiliate.messages.to_emails        IS 'Array of recipient email addresses.';
COMMENT ON COLUMN affiliate.messages.cc_emails        IS 'Array of CC email addresses.';
COMMENT ON COLUMN affiliate.messages.body_text        IS 'Plain-text version of the message body.';
COMMENT ON COLUMN affiliate.messages.body_html        IS 'HTML version of the message body.';
COMMENT ON COLUMN affiliate.messages.snippet          IS 'Gmail-generated 200-character preview snippet.';
COMMENT ON COLUMN affiliate.messages.gmail_labels     IS 'Array of Gmail label IDs attached to this message.';
COMMENT ON COLUMN affiliate.messages.sent_at          IS 'When the message was sent (partition key — do not update).';
COMMENT ON COLUMN affiliate.messages.is_automated     IS 'TRUE if this message was generated by the automation system.';
COMMENT ON COLUMN affiliate.messages.automation_stage IS 'Which follow-up stage number produced this outbound message.';

-- Indexes on the parent table — PostgreSQL propagates to partitions
CREATE INDEX idx_messages_thread_id      ON affiliate.messages (thread_id, sent_at DESC);
CREATE INDEX idx_messages_direction      ON affiliate.messages (direction, sent_at DESC);
CREATE INDEX idx_messages_is_automated   ON affiliate.messages (is_automated, sent_at DESC);
CREATE INDEX idx_messages_account        ON affiliate.messages (email_account_id, sent_at DESC);
CREATE INDEX idx_messages_thread_dir_auto ON affiliate.messages (thread_id, direction, is_automated, sent_at DESC);


-- -----------------------------------------------------------------------------
-- TABLE 6: intent_classifications
-- LLM-generated intent analysis for each inbound message.
-- Captures extracted contact details, model metadata, and human override info.
-- -----------------------------------------------------------------------------

CREATE TABLE affiliate.intent_classifications (
    id                       UUID        NOT NULL DEFAULT gen_random_uuid(),
    message_id               UUID        NOT NULL,
    thread_id                UUID        NOT NULL,
    primary_intent           VARCHAR(50) NOT NULL,
    secondary_intents        TEXT[],
    confidence               DECIMAL(5,4) NOT NULL,
    whatsapp_detected        BOOLEAN     NOT NULL DEFAULT FALSE,
    address_detected         BOOLEAN     NOT NULL DEFAULT FALSE,
    phone_detected           BOOLEAN     NOT NULL DEFAULT FALSE,
    extracted_whatsapp       VARCHAR(50),
    extracted_address        TEXT,
    extracted_phone          VARCHAR(50),
    llm_model                VARCHAR(100),
    prompt_version           VARCHAR(50),
    raw_llm_response         JSONB,
    requires_human_review    BOOLEAN     NOT NULL DEFAULT FALSE,
    reviewed_by              VARCHAR(255),
    reviewed_at              TIMESTAMPTZ,
    review_overridden_intent VARCHAR(50),
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT intent_classifications_pkey         PRIMARY KEY (id),
    CONSTRAINT intent_classifications_fk_message   FOREIGN KEY (message_id, created_at)
        REFERENCES affiliate.messages (id, sent_at) ON DELETE CASCADE ON UPDATE CASCADE
        DEFERRABLE INITIALLY DEFERRED,
    CONSTRAINT intent_classifications_fk_thread    FOREIGN KEY (thread_id)
        REFERENCES affiliate.email_threads (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT intent_classifications_primary_ck   CHECK (primary_intent IN (
        'INTERESTED',
        'NOT_INTERESTED',
        'CLARIFICATION_REQUIRED',
        'INTERESTED_CONTACT_SHARED',
        'HUMAN_ESCALATION'
    )),
    CONSTRAINT intent_classifications_confidence_ck CHECK (confidence BETWEEN 0.0 AND 1.0),
    CONSTRAINT intent_classifications_override_ck   CHECK (review_overridden_intent IN (
        'INTERESTED',
        'NOT_INTERESTED',
        'CLARIFICATION_REQUIRED',
        'INTERESTED_CONTACT_SHARED',
        'HUMAN_ESCALATION'
    ) OR review_overridden_intent IS NULL)
);

COMMENT ON TABLE  affiliate.intent_classifications                        IS 'LLM intent classifications for inbound creator messages.';
COMMENT ON COLUMN affiliate.intent_classifications.id                     IS 'Surrogate primary key — UUID v4.';
COMMENT ON COLUMN affiliate.intent_classifications.message_id             IS 'FK to messages — the inbound message being classified.';
COMMENT ON COLUMN affiliate.intent_classifications.thread_id              IS 'FK to email_threads — denormalised for fast thread-level queries.';
COMMENT ON COLUMN affiliate.intent_classifications.primary_intent         IS 'Top-level intent bucket assigned by the LLM.';
COMMENT ON COLUMN affiliate.intent_classifications.secondary_intents      IS 'Additional intent labels (e.g. ["ASK_COMMISSION","ASK_TIMELINE"]).';
COMMENT ON COLUMN affiliate.intent_classifications.confidence             IS 'LLM confidence score for primary_intent (0–1).';
COMMENT ON COLUMN affiliate.intent_classifications.whatsapp_detected      IS 'TRUE if a WhatsApp number was found in the message.';
COMMENT ON COLUMN affiliate.intent_classifications.address_detected       IS 'TRUE if a postal address was found in the message.';
COMMENT ON COLUMN affiliate.intent_classifications.phone_detected         IS 'TRUE if a phone number was found in the message.';
COMMENT ON COLUMN affiliate.intent_classifications.extracted_whatsapp     IS 'Normalised WhatsApp number (E.164 format).';
COMMENT ON COLUMN affiliate.intent_classifications.extracted_address      IS 'Full extracted postal address text.';
COMMENT ON COLUMN affiliate.intent_classifications.extracted_phone        IS 'Normalised phone number (E.164 format).';
COMMENT ON COLUMN affiliate.intent_classifications.llm_model              IS 'Model identifier used (e.g. gpt-4o-mini, gemini-1.5-flash).';
COMMENT ON COLUMN affiliate.intent_classifications.prompt_version         IS 'Versioned prompt template identifier (e.g. v1.2.0).';
COMMENT ON COLUMN affiliate.intent_classifications.raw_llm_response       IS 'Full raw JSON response from the LLM API for debugging.';
COMMENT ON COLUMN affiliate.intent_classifications.requires_human_review  IS 'TRUE when confidence < threshold or intent = HUMAN_ESCALATION.';
COMMENT ON COLUMN affiliate.intent_classifications.reviewed_by            IS 'Email of the human operator who reviewed this classification.';
COMMENT ON COLUMN affiliate.intent_classifications.reviewed_at            IS 'When the human review was completed.';
COMMENT ON COLUMN affiliate.intent_classifications.review_overridden_intent IS 'Human-corrected intent, if different from primary_intent.';

CREATE INDEX idx_intent_cls_message_id       ON affiliate.intent_classifications (message_id);
CREATE INDEX idx_intent_cls_primary_intent   ON affiliate.intent_classifications (primary_intent, created_at DESC);
CREATE INDEX idx_intent_cls_human_review     ON affiliate.intent_classifications (requires_human_review, created_at DESC)
    WHERE requires_human_review = TRUE;
CREATE INDEX idx_intent_cls_thread_id        ON affiliate.intent_classifications (thread_id, created_at DESC);
CREATE INDEX idx_intent_cls_created_at       ON affiliate.intent_classifications (created_at DESC);


-- -----------------------------------------------------------------------------
-- TABLE 7: followup_campaigns
-- Defines a named multi-stage follow-up drip campaign.
-- Multiple campaigns can exist; each thread is bound to one campaign via
-- workflow_states.
-- -----------------------------------------------------------------------------

CREATE TABLE affiliate.followup_campaigns (
    id          UUID        NOT NULL DEFAULT gen_random_uuid(),
    name        VARCHAR(255) NOT NULL,
    description TEXT,
    is_active   BOOLEAN     NOT NULL DEFAULT TRUE,
    max_stages  INT         NOT NULL DEFAULT 1,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT followup_campaigns_pkey      PRIMARY KEY (id),
    CONSTRAINT followup_campaigns_name_uq   UNIQUE (name),
    CONSTRAINT followup_campaigns_stages_ck CHECK (max_stages >= 1)
);

COMMENT ON TABLE  affiliate.followup_campaigns            IS 'Named multi-stage follow-up campaign definitions.';
COMMENT ON COLUMN affiliate.followup_campaigns.id         IS 'Surrogate primary key — UUID v4.';
COMMENT ON COLUMN affiliate.followup_campaigns.name       IS 'Unique human-readable campaign name.';
COMMENT ON COLUMN affiliate.followup_campaigns.description IS 'Optional description of campaign purpose/audience.';
COMMENT ON COLUMN affiliate.followup_campaigns.is_active  IS 'FALSE disables scheduling of new executions for this campaign.';
COMMENT ON COLUMN affiliate.followup_campaigns.max_stages IS 'Total number of follow-up stages in this campaign.';

CREATE INDEX idx_followup_campaigns_is_active ON affiliate.followup_campaigns (is_active);

CREATE TRIGGER trg_followup_campaigns_updated_at
    BEFORE UPDATE ON affiliate.followup_campaigns
    FOR EACH ROW EXECUTE FUNCTION affiliate.fn_set_updated_at();


-- -----------------------------------------------------------------------------
-- TABLE 8: followup_stages
-- Defines the template and timing for each stage of a follow-up campaign.
-- subject_template and body_template support {{creator_name}} placeholders.
-- -----------------------------------------------------------------------------

CREATE TABLE affiliate.followup_stages (
    id               UUID        NOT NULL DEFAULT gen_random_uuid(),
    campaign_id      UUID        NOT NULL,
    stage_number     INT         NOT NULL,   -- 1-based sequence within campaign
    delay_hours      INT         NOT NULL,   -- Hours to wait after previous stage
    subject_template TEXT        NOT NULL,
    body_template    TEXT        NOT NULL,
    is_active        BOOLEAN     NOT NULL DEFAULT TRUE,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT followup_stages_pkey        PRIMARY KEY (id),
    CONSTRAINT followup_stages_uq          UNIQUE (campaign_id, stage_number),
    CONSTRAINT followup_stages_fk_campaign FOREIGN KEY (campaign_id)
        REFERENCES affiliate.followup_campaigns (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT followup_stages_stage_num_pos CHECK (stage_number >= 1),
    CONSTRAINT followup_stages_delay_nonneg  CHECK (delay_hours >= 0)
);

COMMENT ON TABLE  affiliate.followup_stages                  IS 'Individual stage definitions within a follow-up campaign.';
COMMENT ON COLUMN affiliate.followup_stages.id               IS 'Surrogate primary key — UUID v4.';
COMMENT ON COLUMN affiliate.followup_stages.campaign_id      IS 'FK to followup_campaigns — the parent campaign.';
COMMENT ON COLUMN affiliate.followup_stages.stage_number     IS '1-based stage index within the campaign (must be unique per campaign).';
COMMENT ON COLUMN affiliate.followup_stages.delay_hours      IS 'Hours to wait after the previous stage (or initial outreach for stage 1).';
COMMENT ON COLUMN affiliate.followup_stages.subject_template IS 'Email subject Jinja2-style template; supports {{creator_name}}.';
COMMENT ON COLUMN affiliate.followup_stages.body_template    IS 'Email body Jinja2-style template; supports {{creator_name}}, {{unsubscribe_link}}.';
COMMENT ON COLUMN affiliate.followup_stages.is_active        IS 'FALSE skips this stage during execution planning.';

CREATE INDEX idx_followup_stages_campaign_id ON affiliate.followup_stages (campaign_id, stage_number);

CREATE TRIGGER trg_followup_stages_updated_at
    BEFORE UPDATE ON affiliate.followup_stages
    FOR EACH ROW EXECUTE FUNCTION affiliate.fn_set_updated_at();


-- -----------------------------------------------------------------------------
-- TABLE 9: followup_executions
-- Tracks each scheduled/sent follow-up email per thread per stage.
-- Status lifecycle: PENDING → SCHEDULED → SENT / FAILED / CANCELLED
-- celery_task_id links to the Celery async task.
-- -----------------------------------------------------------------------------

CREATE TABLE affiliate.followup_executions (
    id              UUID        NOT NULL DEFAULT gen_random_uuid(),
    thread_id       UUID        NOT NULL,
    campaign_id     UUID        NOT NULL,
    stage_id        UUID        NOT NULL,
    stage_number    INT         NOT NULL,
    status          VARCHAR(50) NOT NULL DEFAULT 'PENDING',
    scheduled_at    TIMESTAMPTZ NOT NULL,
    sent_at         TIMESTAMPTZ,
    failed_at       TIMESTAMPTZ,
    failure_reason  TEXT,
    retry_count     INT         NOT NULL DEFAULT 0,
    celery_task_id  VARCHAR(255),
    message_id      UUID,                   -- FK set after successful send
    idempotency_key VARCHAR(255),           -- guards against duplicate sends on task retry
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT followup_executions_pkey        PRIMARY KEY (id),
    CONSTRAINT followup_executions_idem_uq     UNIQUE (idempotency_key),
    CONSTRAINT followup_executions_fk_thread   FOREIGN KEY (thread_id)
        REFERENCES affiliate.email_threads (id) ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT followup_executions_fk_campaign FOREIGN KEY (campaign_id)
        REFERENCES affiliate.followup_campaigns (id) ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT followup_executions_fk_stage    FOREIGN KEY (stage_id)
        REFERENCES affiliate.followup_stages (id) ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT followup_executions_status_ck   CHECK (status IN (
        'PENDING', 'SCHEDULED', 'SENT', 'CANCELLED', 'FAILED'
    )),
    CONSTRAINT followup_executions_retry_nonneg CHECK (retry_count >= 0),
    CONSTRAINT followup_executions_stage_pos    CHECK (stage_number >= 1)
);

COMMENT ON TABLE  affiliate.followup_executions                IS 'Per-thread follow-up execution tracking records.';
COMMENT ON COLUMN affiliate.followup_executions.id             IS 'Surrogate primary key — UUID v4.';
COMMENT ON COLUMN affiliate.followup_executions.thread_id      IS 'FK to email_threads — the conversation being followed up.';
COMMENT ON COLUMN affiliate.followup_executions.campaign_id    IS 'FK to followup_campaigns — the campaign governing this execution.';
COMMENT ON COLUMN affiliate.followup_executions.stage_id       IS 'FK to followup_stages — the specific stage template to use.';
COMMENT ON COLUMN affiliate.followup_executions.stage_number   IS 'Denormalised stage number for fast scheduler queries.';
COMMENT ON COLUMN affiliate.followup_executions.status         IS 'Execution lifecycle state.';
COMMENT ON COLUMN affiliate.followup_executions.scheduled_at   IS 'Timestamp when this execution is due to send.';
COMMENT ON COLUMN affiliate.followup_executions.sent_at        IS 'Timestamp when the email was successfully sent.';
COMMENT ON COLUMN affiliate.followup_executions.failed_at      IS 'Timestamp of final failure (after max retries).';
COMMENT ON COLUMN affiliate.followup_executions.failure_reason IS 'Human-readable failure description or exception message.';
COMMENT ON COLUMN affiliate.followup_executions.retry_count    IS 'Number of send attempts made so far.';
COMMENT ON COLUMN affiliate.followup_executions.celery_task_id IS 'Celery async task ID for correlation with task broker.';
COMMENT ON COLUMN affiliate.followup_executions.message_id     IS 'FK to messages — set after the follow-up is successfully sent.';

CREATE INDEX idx_followup_exec_status_sched  ON affiliate.followup_executions (status, scheduled_at)
    WHERE status IN ('PENDING', 'SCHEDULED');
CREATE INDEX idx_followup_exec_thread_id     ON affiliate.followup_executions (thread_id, stage_number);
CREATE INDEX idx_followup_exec_celery        ON affiliate.followup_executions (celery_task_id)
    WHERE celery_task_id IS NOT NULL;
CREATE INDEX idx_followup_exec_status        ON affiliate.followup_executions (status, created_at DESC);

CREATE TRIGGER trg_followup_executions_updated_at
    BEFORE UPDATE ON affiliate.followup_executions
    FOR EACH ROW EXECUTE FUNCTION affiliate.fn_set_updated_at();


-- -----------------------------------------------------------------------------
-- TABLE 10: workflow_states
-- Current FSM state for each email thread. One row per thread (UNIQUE on
-- thread_id). Updated atomically as the workflow progresses.
-- -----------------------------------------------------------------------------

CREATE TABLE affiliate.workflow_states (
    id                   UUID        NOT NULL DEFAULT gen_random_uuid(),
    thread_id            UUID        NOT NULL,
    current_state        VARCHAR(100) NOT NULL,
    previous_state       VARCHAR(100),
    current_stage_number INT         NOT NULL DEFAULT 0,
    campaign_id          UUID,
    stop_reason          VARCHAR(255),
    metadata             JSONB       NOT NULL DEFAULT '{}',
    state_entered_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT workflow_states_pkey       PRIMARY KEY (id),
    CONSTRAINT workflow_states_thread_uq  UNIQUE (thread_id),
    CONSTRAINT workflow_states_fk_thread  FOREIGN KEY (thread_id)
        REFERENCES affiliate.email_threads (id) ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT workflow_states_fk_campaign FOREIGN KEY (campaign_id)
        REFERENCES affiliate.followup_campaigns (id) ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT workflow_states_stage_nonneg CHECK (current_stage_number >= 0)
);

COMMENT ON TABLE  affiliate.workflow_states                    IS 'Current FSM state snapshot for each active email thread.';
COMMENT ON COLUMN affiliate.workflow_states.id                 IS 'Surrogate primary key — UUID v4.';
COMMENT ON COLUMN affiliate.workflow_states.thread_id          IS 'FK to email_threads (UNIQUE) — one state record per thread.';
COMMENT ON COLUMN affiliate.workflow_states.current_state      IS 'Current FSM state name (e.g. AWAITING_REPLY, FOLLOW_UP_1, CLOSED).';
COMMENT ON COLUMN affiliate.workflow_states.previous_state     IS 'FSM state before the most recent transition.';
COMMENT ON COLUMN affiliate.workflow_states.current_stage_number IS '0 = initial outreach sent; 1+ = which follow-up stage is active.';
COMMENT ON COLUMN affiliate.workflow_states.campaign_id        IS 'FK to followup_campaigns — which campaign this thread is enrolled in.';
COMMENT ON COLUMN affiliate.workflow_states.stop_reason        IS 'Reason for entering a terminal state (CLOSED/BLACKLISTED/etc).';
COMMENT ON COLUMN affiliate.workflow_states.metadata           IS 'Arbitrary key-value metadata attached to the current state.';
COMMENT ON COLUMN affiliate.workflow_states.state_entered_at   IS 'Timestamp when the current state was first entered.';

CREATE INDEX idx_workflow_states_current_state  ON affiliate.workflow_states (current_state);
CREATE INDEX idx_workflow_states_state_entered  ON affiliate.workflow_states (current_state, state_entered_at);
CREATE INDEX idx_workflow_states_campaign_id    ON affiliate.workflow_states (campaign_id)
    WHERE campaign_id IS NOT NULL;

CREATE TRIGGER trg_workflow_states_updated_at
    BEFORE UPDATE ON affiliate.workflow_states
    FOR EACH ROW EXECUTE FUNCTION affiliate.fn_set_updated_at();


-- -----------------------------------------------------------------------------
-- TABLE 11: workflow_events
-- Append-only event log of every FSM state transition, partitioned by
-- created_at (monthly). Never update or delete rows in this table.
-- -----------------------------------------------------------------------------

CREATE TABLE affiliate.workflow_events (
    id             UUID        NOT NULL DEFAULT gen_random_uuid(),
    thread_id      UUID        NOT NULL,
    event_type     VARCHAR(100) NOT NULL,
    from_state     VARCHAR(100),
    to_state       VARCHAR(100),
    triggered_by   VARCHAR(255),           -- system / human / scheduler
    event_payload  JSONB       NOT NULL DEFAULT '{}',
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT workflow_events_pkey      PRIMARY KEY (id, created_at),
    CONSTRAINT workflow_events_fk_thread FOREIGN KEY (thread_id)
        REFERENCES affiliate.email_threads (id) ON DELETE RESTRICT ON UPDATE CASCADE
) PARTITION BY RANGE (created_at);

COMMENT ON TABLE  affiliate.workflow_events                IS 'Append-only FSM event log, range-partitioned by created_at (monthly).';
COMMENT ON COLUMN affiliate.workflow_events.id             IS 'Surrogate primary key — UUID v4 (composite with created_at for partitioning).';
COMMENT ON COLUMN affiliate.workflow_events.thread_id      IS 'FK to email_threads — which thread triggered the event.';
COMMENT ON COLUMN affiliate.workflow_events.event_type     IS 'Event name (e.g. REPLY_RECEIVED, FOLLOW_UP_SENT, ESCALATED).';
COMMENT ON COLUMN affiliate.workflow_events.from_state     IS 'FSM state before the transition.';
COMMENT ON COLUMN affiliate.workflow_events.to_state       IS 'FSM state after the transition.';
COMMENT ON COLUMN affiliate.workflow_events.triggered_by   IS 'Actor that triggered this event.';
COMMENT ON COLUMN affiliate.workflow_events.event_payload  IS 'Arbitrary structured data related to the event.';

CREATE INDEX idx_workflow_events_thread_id  ON affiliate.workflow_events (thread_id, created_at DESC);
CREATE INDEX idx_workflow_events_type       ON affiliate.workflow_events (event_type, created_at DESC);


-- -----------------------------------------------------------------------------
-- TABLE 12: escalations
-- Tracks threads requiring human attention, with assignment and resolution.
-- -----------------------------------------------------------------------------

CREATE TABLE affiliate.escalations (
    id                UUID        NOT NULL DEFAULT gen_random_uuid(),
    thread_id         UUID        NOT NULL,
    creator_id        UUID        NOT NULL,
    reason            VARCHAR(255) NOT NULL,
    priority          VARCHAR(20) NOT NULL DEFAULT 'normal',
    status            VARCHAR(50) NOT NULL DEFAULT 'OPEN',
    assigned_to       VARCHAR(255),
    assigned_at       TIMESTAMPTZ,
    resolved_at       TIMESTAMPTZ,
    resolution_notes  TEXT,
    metadata          JSONB       NOT NULL DEFAULT '{}',
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT escalations_pkey        PRIMARY KEY (id),
    CONSTRAINT escalations_fk_thread   FOREIGN KEY (thread_id)
        REFERENCES affiliate.email_threads (id) ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT escalations_fk_creator  FOREIGN KEY (creator_id)
        REFERENCES affiliate.creators (id) ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT escalations_priority_ck CHECK (priority IN ('low', 'normal', 'high', 'urgent')),
    CONSTRAINT escalations_status_ck   CHECK (status IN ('OPEN', 'ASSIGNED', 'RESOLVED', 'CLOSED'))
);

COMMENT ON TABLE  affiliate.escalations                  IS 'Human escalation tickets for threads requiring manual intervention.';
COMMENT ON COLUMN affiliate.escalations.id               IS 'Surrogate primary key — UUID v4.';
COMMENT ON COLUMN affiliate.escalations.thread_id        IS 'FK to email_threads — the escalated conversation.';
COMMENT ON COLUMN affiliate.escalations.creator_id       IS 'FK to creators — denormalised for faster queue queries.';
COMMENT ON COLUMN affiliate.escalations.reason           IS 'Why this was escalated (e.g. "Low confidence classification").';
COMMENT ON COLUMN affiliate.escalations.priority         IS 'Urgency level: low / normal / high / urgent.';
COMMENT ON COLUMN affiliate.escalations.status           IS 'Ticket lifecycle: OPEN → ASSIGNED → RESOLVED → CLOSED.';
COMMENT ON COLUMN affiliate.escalations.assigned_to      IS 'Email/username of the human operator assigned to this ticket.';
COMMENT ON COLUMN affiliate.escalations.assigned_at      IS 'When the ticket was assigned to the current operator.';
COMMENT ON COLUMN affiliate.escalations.resolved_at      IS 'When the ticket was resolved.';
COMMENT ON COLUMN affiliate.escalations.resolution_notes IS 'Free-text notes on how the escalation was resolved.';
COMMENT ON COLUMN affiliate.escalations.metadata         IS 'Arbitrary structured metadata (e.g. classification confidence).';

CREATE INDEX idx_escalations_status          ON affiliate.escalations (status, priority, created_at DESC);
CREATE INDEX idx_escalations_assigned_to     ON affiliate.escalations (assigned_to)
    WHERE assigned_to IS NOT NULL;
CREATE INDEX idx_escalations_thread_id       ON affiliate.escalations (thread_id);
CREATE INDEX idx_escalations_open_priority   ON affiliate.escalations (priority, created_at DESC)
    WHERE status IN ('OPEN', 'ASSIGNED');

CREATE TRIGGER trg_escalations_updated_at
    BEFORE UPDATE ON affiliate.escalations
    FOR EACH ROW EXECUTE FUNCTION affiliate.fn_set_updated_at();


-- -----------------------------------------------------------------------------
-- TABLE 13: audit_logs
-- Immutable append-only audit trail of all system actions.
-- Protected by a trigger that prevents UPDATE and DELETE.
-- Partitioned by created_at (monthly).
-- -----------------------------------------------------------------------------

CREATE TABLE affiliate.audit_logs (
    id           UUID        NOT NULL DEFAULT gen_random_uuid(),
    entity_type  VARCHAR(100) NOT NULL,   -- thread / creator / message / workflow / followup
    entity_id    UUID        NOT NULL,
    action       VARCHAR(100) NOT NULL,
    actor        VARCHAR(255) NOT NULL,   -- system / celery-worker / human-email
    old_values   JSONB,
    new_values   JSONB,
    metadata     JSONB       NOT NULL DEFAULT '{}',
    ip_address   INET,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT audit_logs_pkey PRIMARY KEY (id, created_at)
) PARTITION BY RANGE (created_at);

COMMENT ON TABLE  affiliate.audit_logs             IS 'Immutable append-only audit log, range-partitioned by created_at (monthly).';
COMMENT ON COLUMN affiliate.audit_logs.id          IS 'Surrogate primary key — UUID v4 (composite with created_at for partitioning).';
COMMENT ON COLUMN affiliate.audit_logs.entity_type IS 'Type of entity being audited: thread, creator, message, workflow, followup.';
COMMENT ON COLUMN affiliate.audit_logs.entity_id   IS 'UUID of the entity being audited.';
COMMENT ON COLUMN affiliate.audit_logs.action      IS 'Action verb (e.g. CREATED, UPDATED, SENT, ESCALATED, RESOLVED).';
COMMENT ON COLUMN affiliate.audit_logs.actor       IS 'Who performed the action (system, celery-worker, or human email address).';
COMMENT ON COLUMN affiliate.audit_logs.old_values  IS 'JSON snapshot of the entity before the action.';
COMMENT ON COLUMN affiliate.audit_logs.new_values  IS 'JSON snapshot of the entity after the action.';
COMMENT ON COLUMN affiliate.audit_logs.ip_address  IS 'Source IP address if triggered by an HTTP request.';

CREATE INDEX idx_audit_logs_entity       ON affiliate.audit_logs (entity_type, entity_id, created_at DESC);
CREATE INDEX idx_audit_logs_action       ON affiliate.audit_logs (action, created_at DESC);
CREATE INDEX idx_audit_logs_created_at   ON affiliate.audit_logs (created_at DESC);

-- Trigger: prevent UPDATE or DELETE on audit_logs (append-only enforcement)
CREATE OR REPLACE FUNCTION affiliate.fn_audit_logs_immutable()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION
        'audit_logs is append-only. UPDATE and DELETE operations are forbidden. '
        'Table: %, Operation: %', TG_TABLE_NAME, TG_OP;
    RETURN NULL;
END;
$$;

COMMENT ON FUNCTION affiliate.fn_audit_logs_immutable() IS
    'Raises an exception on any UPDATE or DELETE attempt against audit_logs partitions.';

-- NOTE: This trigger must be applied to each monthly partition after creation.
-- The helper function below creates it automatically. See 002_partitioning.sql.


-- -----------------------------------------------------------------------------
-- TABLE 14: retry_queue
-- Dead-letter/retry queue for jobs that fail transiently.
-- Workers poll for PENDING items where next_retry_at <= NOW().
-- -----------------------------------------------------------------------------

CREATE TABLE affiliate.retry_queue (
    id              UUID        NOT NULL DEFAULT gen_random_uuid(),
    task_name       VARCHAR(255) NOT NULL,
    task_args       JSONB       NOT NULL DEFAULT '{}',
    task_kwargs     JSONB       NOT NULL DEFAULT '{}',
    status          VARCHAR(50) NOT NULL DEFAULT 'PENDING',
    max_retries     INT         NOT NULL DEFAULT 5,
    retry_count     INT         NOT NULL DEFAULT 0,
    next_retry_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_error      TEXT,
    entity_type     VARCHAR(100),
    entity_id       VARCHAR(255),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT retry_queue_pkey        PRIMARY KEY (id),
    CONSTRAINT retry_queue_status_ck   CHECK (status IN ('PENDING', 'PROCESSING', 'COMPLETED', 'DEAD', 'EXHAUSTED')),
    CONSTRAINT retry_queue_retries_ck  CHECK (retry_count >= 0 AND max_retries >= 1),
    CONSTRAINT retry_queue_count_max   CHECK (retry_count <= max_retries)
);

COMMENT ON TABLE  affiliate.retry_queue                  IS 'Persistent retry queue for transiently failing async tasks.';
COMMENT ON COLUMN affiliate.retry_queue.id               IS 'Surrogate primary key — UUID v4.';
COMMENT ON COLUMN affiliate.retry_queue.task_name        IS 'Name of the Celery task to retry.';
COMMENT ON COLUMN affiliate.retry_queue.task_args        IS 'Positional arguments of the Celery task.';
COMMENT ON COLUMN affiliate.retry_queue.task_kwargs       IS 'Keyword arguments of the Celery task.';
COMMENT ON COLUMN affiliate.retry_queue.status           IS 'Lifecycle: PENDING → PROCESSING → COMPLETED / DEAD / EXHAUSTED.';
COMMENT ON COLUMN affiliate.retry_queue.max_retries      IS 'Maximum number of retry attempts before marking EXHAUSTED.';
COMMENT ON COLUMN affiliate.retry_queue.retry_count      IS 'Number of attempts made so far.';
COMMENT ON COLUMN affiliate.retry_queue.next_retry_at    IS 'Earliest timestamp for the next retry attempt (exponential backoff).';
COMMENT ON COLUMN affiliate.retry_queue.last_error       IS 'Most recent error message or traceback.';
COMMENT ON COLUMN affiliate.retry_queue.entity_type      IS 'Domain entity type (e.g. thread).';
COMMENT ON COLUMN affiliate.retry_queue.entity_id        IS 'UUID or string identifier of the entity.';

CREATE INDEX idx_retry_queue_status_next   ON affiliate.retry_queue (status, next_retry_at)
    WHERE status IN ('PENDING', 'PROCESSING');
CREATE INDEX idx_retry_queue_task_name     ON affiliate.retry_queue (task_name, status);
CREATE INDEX idx_retry_queue_entity        ON affiliate.retry_queue (entity_type, entity_id)
    WHERE entity_id IS NOT NULL;

CREATE TRIGGER trg_retry_queue_updated_at
    BEFORE UPDATE ON affiliate.retry_queue
    FOR EACH ROW EXECUTE FUNCTION affiliate.fn_set_updated_at();


-- -----------------------------------------------------------------------------
-- TABLE 14b: dead_letter_jobs
-- Celery tasks that have failed permanently and require human resolution.
-- -----------------------------------------------------------------------------

CREATE TABLE affiliate.dead_letter_jobs (
    id               UUID        NOT NULL DEFAULT gen_random_uuid(),
    task_name        VARCHAR(255) NOT NULL,
    task_args        JSONB       NOT NULL DEFAULT '{}',
    task_kwargs      JSONB       NOT NULL DEFAULT '{}',
    error_message    TEXT        NOT NULL,
    error_traceback  TEXT,
    retry_count      INT         NOT NULL DEFAULT 0,
    entity_type      VARCHAR(100),
    entity_id        VARCHAR(255),
    resolved_at      TIMESTAMPTZ,
    resolution_notes TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT dead_letter_jobs_pkey PRIMARY KEY (id)
);

COMMENT ON TABLE  affiliate.dead_letter_jobs                  IS 'Celery tasks that have failed permanently.';
COMMENT ON COLUMN affiliate.dead_letter_jobs.id               IS 'Surrogate primary key — UUID v4.';
COMMENT ON COLUMN affiliate.dead_letter_jobs.task_name        IS 'Name of the Celery task that failed.';
COMMENT ON COLUMN affiliate.dead_letter_jobs.task_args        IS 'Positional arguments of the Celery task.';
COMMENT ON COLUMN affiliate.dead_letter_jobs.task_kwargs       IS 'Keyword arguments of the Celery task.';
COMMENT ON COLUMN affiliate.dead_letter_jobs.error_message    IS 'Exception error message.';
COMMENT ON COLUMN affiliate.dead_letter_jobs.error_traceback  IS 'Exception traceback details.';
COMMENT ON COLUMN affiliate.dead_letter_jobs.retry_count      IS 'Number of retries attempted before failing.';
COMMENT ON COLUMN affiliate.dead_letter_jobs.entity_type      IS 'Domain entity type (e.g. thread).';
COMMENT ON COLUMN affiliate.dead_letter_jobs.entity_id        IS 'UUID or identifier of the entity.';
COMMENT ON COLUMN affiliate.dead_letter_jobs.resolved_at      IS 'When this dead letter job was resolved.';
COMMENT ON COLUMN affiliate.dead_letter_jobs.resolution_notes IS 'Notes detailing how the failure was resolved.';

CREATE INDEX idx_dead_letter_jobs_task_name ON affiliate.dead_letter_jobs (task_name);
CREATE INDEX idx_dead_letter_jobs_status    ON affiliate.dead_letter_jobs (resolved_at) WHERE resolved_at IS NULL;
CREATE INDEX idx_dead_letter_jobs_created   ON affiliate.dead_letter_jobs (created_at DESC);

CREATE TRIGGER trg_dead_letter_jobs_updated_at
    BEFORE UPDATE ON affiliate.dead_letter_jobs
    FOR EACH ROW EXECUTE FUNCTION affiliate.fn_set_updated_at();


-- -----------------------------------------------------------------------------
-- TABLE 15: system_settings
-- Runtime configuration store. Supports encrypted secrets, typed values,
-- and operational flags.
-- -----------------------------------------------------------------------------

CREATE TABLE affiliate.system_settings (
    id           UUID        NOT NULL DEFAULT gen_random_uuid(),
    key          VARCHAR(255) NOT NULL,
    value        TEXT        NOT NULL,
    value_type   VARCHAR(50) NOT NULL DEFAULT 'string',
    description  TEXT,
    is_encrypted BOOLEAN     NOT NULL DEFAULT FALSE,
    updated_by   VARCHAR(255),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT system_settings_pkey      PRIMARY KEY (id),
    CONSTRAINT system_settings_key_uq    UNIQUE (key),
    CONSTRAINT system_settings_type_ck   CHECK (value_type IN ('string', 'integer', 'boolean', 'json'))
);

COMMENT ON TABLE  affiliate.system_settings              IS 'Runtime key-value configuration store.';
COMMENT ON COLUMN affiliate.system_settings.id           IS 'Surrogate primary key — UUID v4.';
COMMENT ON COLUMN affiliate.system_settings.key          IS 'Unique configuration key name (dot-notation recommended: feature.param).';
COMMENT ON COLUMN affiliate.system_settings.value        IS 'Configuration value (plaintext or encrypted depending on is_encrypted).';
COMMENT ON COLUMN affiliate.system_settings.value_type   IS 'Data type hint for deserialisation: string, integer, boolean, json.';
COMMENT ON COLUMN affiliate.system_settings.description  IS 'Human-readable description of what this setting controls.';
COMMENT ON COLUMN affiliate.system_settings.is_encrypted IS 'TRUE if the value column is AES-256 encrypted.';
COMMENT ON COLUMN affiliate.system_settings.updated_by   IS 'Email/username of the person who last changed this setting.';

CREATE TRIGGER trg_system_settings_updated_at
    BEFORE UPDATE ON affiliate.system_settings
    FOR EACH ROW EXECUTE FUNCTION affiliate.fn_set_updated_at();


-- -----------------------------------------------------------------------------
-- TABLE 16: llm_requests
-- Telemetry and cost tracking for every LLM API call.
-- Partitioned by created_at (monthly) — retained for 1 year.
-- -----------------------------------------------------------------------------

CREATE TABLE affiliate.llm_requests (
    id                UUID        NOT NULL DEFAULT gen_random_uuid(),
    message_id        UUID,                   -- nullable: some calls not linked to a message
    model             VARCHAR(100) NOT NULL,
    prompt_version    VARCHAR(50),
    system_prompt     TEXT,
    user_prompt       TEXT,
    response_text     TEXT,
    response_parsed   JSONB,
    prompt_tokens     INT,
    completion_tokens INT,
    total_tokens      INT,
    cost_usd          DECIMAL(10,6),
    latency_ms        INT,
    status            VARCHAR(50) NOT NULL,
    error_message     TEXT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT llm_requests_pkey        PRIMARY KEY (id, created_at),
    CONSTRAINT llm_requests_status_ck   CHECK (status IN ('SUCCESS', 'FAILED', 'TIMEOUT', 'RATE_LIMITED')),
    CONSTRAINT llm_requests_tokens_nonneg CHECK (
        (prompt_tokens IS NULL OR prompt_tokens >= 0) AND
        (completion_tokens IS NULL OR completion_tokens >= 0) AND
        (total_tokens IS NULL OR total_tokens >= 0)
    ),
    CONSTRAINT llm_requests_latency_nonneg CHECK (latency_ms IS NULL OR latency_ms >= 0)
) PARTITION BY RANGE (created_at);

COMMENT ON TABLE  affiliate.llm_requests                   IS 'LLM API call telemetry and cost tracking, range-partitioned by created_at (monthly).';
COMMENT ON COLUMN affiliate.llm_requests.id                IS 'Surrogate primary key — UUID v4 (composite with created_at for partitioning).';
COMMENT ON COLUMN affiliate.llm_requests.message_id        IS 'Optional FK to messages — the message that triggered this LLM call.';
COMMENT ON COLUMN affiliate.llm_requests.model             IS 'LLM model identifier (e.g. gpt-4o-mini, gemini-1.5-flash).';
COMMENT ON COLUMN affiliate.llm_requests.prompt_version    IS 'Versioned prompt template used for this call.';
COMMENT ON COLUMN affiliate.llm_requests.system_prompt     IS 'System-role prompt text sent to the model.';
COMMENT ON COLUMN affiliate.llm_requests.user_prompt       IS 'User-role prompt text sent to the model.';
COMMENT ON COLUMN affiliate.llm_requests.response_text     IS 'Raw text from the model''s completion.';
COMMENT ON COLUMN affiliate.llm_requests.response_parsed   IS 'Structured JSONB parse of the response (post-processing).';
COMMENT ON COLUMN affiliate.llm_requests.prompt_tokens     IS 'Input token count reported by the API.';
COMMENT ON COLUMN affiliate.llm_requests.completion_tokens IS 'Output token count reported by the API.';
COMMENT ON COLUMN affiliate.llm_requests.total_tokens      IS 'Total tokens (prompt + completion) reported by the API.';
COMMENT ON COLUMN affiliate.llm_requests.cost_usd          IS 'Calculated cost in USD based on model pricing.';
COMMENT ON COLUMN affiliate.llm_requests.latency_ms        IS 'Wall-clock latency of the API call in milliseconds.';
COMMENT ON COLUMN affiliate.llm_requests.status            IS 'API call outcome: SUCCESS, FAILED, TIMEOUT, or RATE_LIMITED.';
COMMENT ON COLUMN affiliate.llm_requests.error_message     IS 'Error detail if status is not SUCCESS.';

CREATE INDEX idx_llm_requests_message_id  ON affiliate.llm_requests (message_id, created_at DESC)
    WHERE message_id IS NOT NULL;
CREATE INDEX idx_llm_requests_status      ON affiliate.llm_requests (status, created_at DESC);
CREATE INDEX idx_llm_requests_model       ON affiliate.llm_requests (model, created_at DESC);
CREATE INDEX idx_llm_requests_created_at  ON affiliate.llm_requests (created_at DESC);


-- -----------------------------------------------------------------------------
-- TABLE 17: processing_jobs
-- Active job tracking — correlates Celery task IDs with domain entities.
-- Short-lived records; COMPLETED/FAILED rows are cleaned up by maintenance.
-- -----------------------------------------------------------------------------

CREATE TABLE affiliate.processing_jobs (
    id               UUID        NOT NULL DEFAULT gen_random_uuid(),
    job_type         VARCHAR(100) NOT NULL,
    celery_task_id   VARCHAR(255),
    entity_type      VARCHAR(100),
    entity_id        UUID,
    status           VARCHAR(50) NOT NULL DEFAULT 'QUEUED',
    started_at       TIMESTAMPTZ,
    completed_at     TIMESTAMPTZ,
    error_message    TEXT,
    worker_hostname  VARCHAR(255),
    metadata         JSONB       NOT NULL DEFAULT '{}',
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT processing_jobs_pkey        PRIMARY KEY (id),
    CONSTRAINT processing_jobs_celery_uq   UNIQUE (celery_task_id),
    CONSTRAINT processing_jobs_status_ck   CHECK (status IN ('QUEUED', 'PROCESSING', 'COMPLETED', 'FAILED'))
);

COMMENT ON TABLE  affiliate.processing_jobs                  IS 'Active Celery job tracking with domain entity correlation.';
COMMENT ON COLUMN affiliate.processing_jobs.id               IS 'Surrogate primary key — UUID v4.';
COMMENT ON COLUMN affiliate.processing_jobs.job_type         IS 'Job category (e.g. CLASSIFY_MESSAGE, SEND_FOLLOWUP, SYNC_GMAIL).';
COMMENT ON COLUMN affiliate.processing_jobs.celery_task_id   IS 'Unique Celery task ID for direct task lookup.';
COMMENT ON COLUMN affiliate.processing_jobs.entity_type      IS 'Domain entity type this job operates on.';
COMMENT ON COLUMN affiliate.processing_jobs.entity_id        IS 'UUID of the domain entity this job operates on.';
COMMENT ON COLUMN affiliate.processing_jobs.status           IS 'Job lifecycle: QUEUED → PROCESSING → COMPLETED / FAILED.';
COMMENT ON COLUMN affiliate.processing_jobs.started_at       IS 'When the Celery worker picked up this job.';
COMMENT ON COLUMN affiliate.processing_jobs.completed_at     IS 'When the job reached a terminal state.';
COMMENT ON COLUMN affiliate.processing_jobs.error_message    IS 'Error message or traceback on failure.';
COMMENT ON COLUMN affiliate.processing_jobs.worker_hostname   IS 'Hostname of the Celery worker that executed the job.';
COMMENT ON COLUMN affiliate.processing_jobs.metadata         IS 'Arbitrary structured metadata attached by the job.';

CREATE INDEX idx_processing_jobs_status      ON affiliate.processing_jobs (status, created_at DESC);
CREATE INDEX idx_processing_jobs_type        ON affiliate.processing_jobs (job_type, status);
CREATE INDEX idx_processing_jobs_entity      ON affiliate.processing_jobs (entity_type, entity_id)
    WHERE entity_id IS NOT NULL;
CREATE INDEX idx_processing_jobs_created_at  ON affiliate.processing_jobs (created_at DESC);

CREATE TRIGGER trg_processing_jobs_updated_at
    BEFORE UPDATE ON affiliate.processing_jobs
    FOR EACH ROW EXECUTE FUNCTION affiliate.fn_set_updated_at();


-- =============================================================================
-- SECTION 3: SEED DATA — system_settings
-- =============================================================================

INSERT INTO affiliate.system_settings (key, value, value_type, description, is_encrypted, updated_by) VALUES
    -- Follow-up scheduling
    ('followup.default_campaign_name',  'Default Affiliate Campaign', 'string',  'Name of the default follow-up campaign to use when no campaign is specified.', FALSE, 'system'),
    ('followup.scheduler_poll_interval_seconds', '60', 'integer', 'How often (seconds) the scheduler polls for due follow-up executions.', FALSE, 'system'),
    ('followup.max_concurrent_sends',   '10',   'integer', 'Maximum number of follow-up emails the system will send simultaneously.', FALSE, 'system'),

    -- Intent classification thresholds
    ('classification.confidence_threshold',       '0.80', 'string', 'Minimum LLM confidence to act without human review.', FALSE, 'system'),
    ('classification.human_review_threshold',     '0.60', 'string', 'Confidence below this requires mandatory human review.', FALSE, 'system'),
    ('classification.default_model',              'gpt-4o-mini', 'string', 'Default LLM model for intent classification.', FALSE, 'system'),
    ('classification.prompt_version',             'v1.0.0', 'string', 'Current prompt template version for intent classification.', FALSE, 'system'),

    -- Email sending limits
    ('email.daily_send_limit_per_account', '500', 'integer', 'Default daily email send limit per Gmail account.', FALSE, 'system'),
    ('email.send_batch_size',             '50',  'integer', 'Number of emails to batch before pausing for rate limiting.', FALSE, 'system'),
    ('email.send_rate_delay_ms',          '200', 'integer', 'Delay in milliseconds between batched email sends.', FALSE, 'system'),

    -- Gmail watch renewal
    ('gmail.watch_renewal_lead_hours',   '24',   'integer', 'Hours before watch_expiry to trigger automatic renewal.', FALSE, 'system'),
    ('gmail.history_sync_interval_min',  '5',    'integer', 'Fallback poll interval in minutes if push notifications fail.', FALSE, 'system'),

    -- Escalation routing
    ('escalation.default_priority',      'normal', 'string', 'Default priority for auto-generated escalation tickets.', FALSE, 'system'),
    ('escalation.auto_assign_enabled',   'false',  'boolean', 'Whether to automatically assign escalations to available operators.', FALSE, 'system'),

    -- Data retention (days)
    ('retention.messages_days',          '730',  'integer', 'Messages retention period in days (2 years).', FALSE, 'system'),
    ('retention.audit_logs_days',        '2555', 'integer', 'Audit log retention period in days (7 years).', FALSE, 'system'),
    ('retention.llm_requests_days',      '365',  'integer', 'LLM request telemetry retention period in days (1 year).', FALSE, 'system'),
    ('retention.processing_jobs_days',   '30',   'integer', 'Processing job record retention period in days.', FALSE, 'system'),

    -- Feature flags
    ('feature.auto_followup_enabled',    'true',  'boolean', 'Master switch for the automated follow-up system.', FALSE, 'system'),
    ('feature.contact_extraction_enabled','true', 'boolean', 'Master switch for WhatsApp/address/phone extraction from replies.', FALSE, 'system'),
    ('feature.audit_logging_enabled',    'true',  'boolean', 'Master switch for audit logging.', FALSE, 'system'),

    -- Encryption
    ('encryption.key_version',           '1',     'integer', 'Current encryption key version used for new encrypted values.', FALSE, 'system')
ON CONFLICT (key) DO NOTHING;


-- =============================================================================
-- SECTION 4: SEED DATA — followup_campaigns and followup_stages
-- =============================================================================

-- Default single-stage affiliate outreach follow-up campaign
WITH inserted_campaign AS (
    INSERT INTO affiliate.followup_campaigns (name, description, is_active, max_stages)
    VALUES (
        'Default Affiliate Campaign',
        'Default 2-stage follow-up for TikTok affiliate outreach. '
        'Stage 1 immediately requests WhatsApp and address. Stage 2 at 24h requests WhatsApp again if there is no reply.',
        TRUE,
        2
    )
    ON CONFLICT (name) DO NOTHING
    RETURNING id
)
INSERT INTO affiliate.followup_stages (campaign_id, stage_number, delay_hours, subject_template, body_template, is_active)
SELECT
    c.id,
    s.stage_number,
    s.delay_hours,
    s.subject_template,
    s.body_template,
    TRUE
FROM inserted_campaign c
CROSS JOIN (
    VALUES
    (
        1,
        0,
        'Re: TikTok Affiliate Collaboration',
        E'Hi {{creator_name}},\n\n'
        'Could you share your WhatsApp contact and address with me? '
        'I will ask my team to connect with you immediately.\n\n'
        'Best regards,\n{{sender_name}}'
    ),
    (
        2,
        24,
        'Re: TikTok Affiliate Opportunity — Just checking in',
        E'Hi {{creator_name}},\n\n'
        'Just checking in — can you please share your WhatsApp contact so we can connect quickly?\n\n'
        'Best,\n{{sender_name}}'
    )
) AS s(stage_number, delay_hours, subject_template, body_template)
WHERE c.id IS NOT NULL;


-- =============================================================================
-- SECTION 5: ROLE AND GRANT STATEMENTS
-- =============================================================================

-- Create application role (idempotent)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'affiliate_app') THEN
        CREATE ROLE affiliate_app WITH LOGIN PASSWORD 'CHANGE_ME_IN_PRODUCTION';
    END IF;
END $$;

-- Create read-only role for reporting/analytics
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'affiliate_readonly') THEN
        CREATE ROLE affiliate_readonly WITH LOGIN PASSWORD 'CHANGE_ME_READONLY_IN_PRODUCTION';
    END IF;
END $$;

-- Grant schema usage
GRANT USAGE ON SCHEMA affiliate TO affiliate_app;
GRANT USAGE ON SCHEMA affiliate TO affiliate_readonly;

-- Application role: full DML access
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA affiliate TO affiliate_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA affiliate TO affiliate_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA affiliate
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO affiliate_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA affiliate
    GRANT USAGE, SELECT ON SEQUENCES TO affiliate_app;

-- Restrict audit_logs: app user may only INSERT (never UPDATE/DELETE)
REVOKE UPDATE, DELETE ON affiliate.audit_logs FROM affiliate_app;

-- Read-only role: SELECT only
GRANT SELECT ON ALL TABLES IN SCHEMA affiliate TO affiliate_readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA affiliate
    GRANT SELECT ON TABLES TO affiliate_readonly;

-- Grant execute on helper functions
GRANT EXECUTE ON FUNCTION affiliate.fn_set_updated_at() TO affiliate_app;
GRANT EXECUTE ON FUNCTION affiliate.fn_audit_logs_immutable() TO affiliate_app;


-- =============================================================================
-- SECTION 6: MISCELLANEOUS UTILITY VIEWS
-- =============================================================================

-- View: active threads with current workflow state for dashboard
CREATE OR REPLACE VIEW affiliate.v_active_threads AS
SELECT
    t.id                           AS thread_id,
    t.gmail_thread_id,
    t.subject,
    t.last_message_at,
    t.message_count,
    t.is_read,
    c.id                           AS creator_id,
    c.email                        AS creator_email,
    c.name                         AS creator_name,
    c.tiktok_handle,
    c.status                       AS creator_status,
    ws.current_state,
    ws.previous_state,
    ws.current_stage_number,
    ws.state_entered_at,
    ea.email                       AS account_email
FROM affiliate.email_threads t
JOIN affiliate.creators         c  ON c.id  = t.creator_id
JOIN affiliate.email_accounts   ea ON ea.id = t.email_account_id
LEFT JOIN affiliate.workflow_states ws ON ws.thread_id = t.id
WHERE c.status = 'active';

COMMENT ON VIEW affiliate.v_active_threads IS
    'Dashboard view of active creator threads with their current workflow state.';

GRANT SELECT ON affiliate.v_active_threads TO affiliate_app, affiliate_readonly;

-- View: pending follow-up executions due for sending
CREATE OR REPLACE VIEW affiliate.v_due_followups AS
SELECT
    fe.id                          AS execution_id,
    fe.thread_id,
    fe.campaign_id,
    fe.stage_id,
    fe.stage_number,
    fe.scheduled_at,
    fe.retry_count,
    fs.subject_template,
    fs.body_template,
    t.gmail_thread_id,
    t.creator_id,
    c.email                        AS creator_email,
    c.name                         AS creator_name,
    ea.email                       AS sender_email,
    ea.id                          AS email_account_id
FROM affiliate.followup_executions fe
JOIN affiliate.followup_stages  fs ON fs.id = fe.stage_id
JOIN affiliate.email_threads    t  ON t.id  = fe.thread_id
JOIN affiliate.creators         c  ON c.id  = t.creator_id
JOIN affiliate.email_accounts   ea ON ea.id = t.email_account_id
WHERE fe.status IN ('PENDING', 'SCHEDULED')
  AND fe.scheduled_at <= NOW()
  AND ea.is_active = TRUE
  AND ea.daily_send_count < ea.daily_send_limit
  AND c.status = 'active';

COMMENT ON VIEW affiliate.v_due_followups IS
    'Scheduler view of follow-up executions that are due and eligible to send.';

GRANT SELECT ON affiliate.v_due_followups TO affiliate_app;

-- View: open escalation queue
CREATE OR REPLACE VIEW affiliate.v_escalation_queue AS
SELECT
    e.id                           AS escalation_id,
    e.thread_id,
    e.reason,
    e.priority,
    e.status,
    e.assigned_to,
    e.assigned_at,
    e.created_at,
    c.email                        AS creator_email,
    c.name                         AS creator_name,
    c.tiktok_handle,
    t.subject                      AS thread_subject,
    t.last_message_at,
    ic.primary_intent,
    ic.confidence
FROM affiliate.escalations e
JOIN affiliate.creators      c  ON c.id  = e.creator_id
JOIN affiliate.email_threads t  ON t.id  = e.thread_id
LEFT JOIN LATERAL (
    SELECT primary_intent, confidence
    FROM affiliate.intent_classifications ic2
    WHERE ic2.thread_id = e.thread_id
    ORDER BY ic2.created_at DESC
    LIMIT 1
) ic ON TRUE
WHERE e.status IN ('OPEN', 'ASSIGNED')
ORDER BY
    CASE e.priority
        WHEN 'urgent' THEN 1
        WHEN 'high'   THEN 2
        WHEN 'normal' THEN 3
        WHEN 'low'    THEN 4
    END,
    e.created_at ASC;

COMMENT ON VIEW affiliate.v_escalation_queue IS
    'Human operator queue of open and assigned escalations, ordered by priority then age.';

GRANT SELECT ON affiliate.v_escalation_queue TO affiliate_app, affiliate_readonly;


-- =============================================================================
-- END OF FILE: 001_initial_schema.sql
-- =============================================================================
