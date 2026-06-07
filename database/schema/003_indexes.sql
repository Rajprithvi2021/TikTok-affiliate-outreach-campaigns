-- =============================================================================
-- FILE: 003_indexes.sql
-- PROJECT: TikTok Affiliate Email Automation System
-- DESCRIPTION: Additional composite and covering indexes for critical query
--              patterns: scheduler polling, dashboard, reporting, audit trail,
--              and human operator queues.
--              All indexes use CONCURRENTLY to allow creation without blocking
--              production writes. Run this file outside of a transaction block:
--                  psql $DATABASE_URL -f 003_indexes.sql
-- AUTHOR: System
-- DATE: 2026-06-06
-- =============================================================================

SET search_path TO affiliate, public;

-- =============================================================================
-- NOTE: CREATE INDEX CONCURRENTLY cannot run inside a transaction block.
-- If applying via Alembic or a migration runner, ensure op.execute() calls
-- are made with execution_options={"autocommit": True} or use
-- with op.get_context().autocommit_block():
-- =============================================================================


-- =============================================================================
-- SECTION 1: workflow_states — follow-up scheduler polling
-- Query: "Give me all threads in state X that have been there since T, 
--         ordered by state_entered_at, where campaign = C"
-- =============================================================================

-- Primary scheduler poll: find threads awaiting next follow-up
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_ws_state_entered_campaign
ON affiliate.workflow_states (current_state, state_entered_at, campaign_id)
INCLUDE (thread_id, current_stage_number);

COMMENT ON INDEX affiliate.idx_ws_state_entered_campaign IS
    'Supports scheduler queries: fetch threads in a given state since a given time, '
    'for a specific campaign. INCLUDE avoids heap fetch for thread_id and stage.';

-- Secondary: campaign-level state summary for reporting
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_ws_campaign_state_count
ON affiliate.workflow_states (campaign_id, current_state)
INCLUDE (current_stage_number, state_entered_at)
WHERE campaign_id IS NOT NULL;

COMMENT ON INDEX affiliate.idx_ws_campaign_state_count IS
    'Partial index for campaign-scoped state aggregation queries (WHERE campaign_id IS NOT NULL).';

-- Dashboard: threads stuck in a state longer than expected
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_ws_state_entered_asc
ON affiliate.workflow_states (current_state, state_entered_at ASC);

COMMENT ON INDEX affiliate.idx_ws_state_entered_asc IS
    'Ascending sort on state_entered_at for detecting stale/stuck threads.';


-- =============================================================================
-- SECTION 2: followup_executions — scheduler due-task polling
-- Query: "SELECT * FROM followup_executions WHERE status IN ('PENDING','SCHEDULED')
--         AND scheduled_at <= NOW() ORDER BY scheduled_at ASC LIMIT N"
-- =============================================================================

-- Primary scheduler index: pending/scheduled tasks due now
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_fe_status_scheduled_at_pending
ON affiliate.followup_executions (scheduled_at ASC)
INCLUDE (id, thread_id, campaign_id, stage_id, stage_number, retry_count)
WHERE status IN ('PENDING', 'SCHEDULED');

COMMENT ON INDEX affiliate.idx_fe_status_scheduled_at_pending IS
    'Partial covering index for scheduler: retrieves due follow-up tasks without a heap scan. '
    'Filtered on PENDING/SCHEDULED to keep the index small.';

-- Secondary: per-thread stage history lookup
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_fe_thread_stage_status
ON affiliate.followup_executions (thread_id, stage_number, status)
INCLUDE (scheduled_at, sent_at, message_id);

COMMENT ON INDEX affiliate.idx_fe_thread_stage_status IS
    'Supports per-thread follow-up stage lookup: "What stages have been sent for thread X?"';

-- Celery task correlation: look up execution by task ID
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_fe_celery_task_id
ON affiliate.followup_executions (celery_task_id)
WHERE celery_task_id IS NOT NULL;

COMMENT ON INDEX affiliate.idx_fe_celery_task_id IS
    'Partial index for Celery task callback lookups (only for rows that have a task ID).';

-- FAILED executions for alerting and retry review
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_fe_failed_at
ON affiliate.followup_executions (failed_at DESC)
INCLUDE (thread_id, stage_number, failure_reason, retry_count)
WHERE status = 'FAILED';

COMMENT ON INDEX affiliate.idx_fe_failed_at IS
    'Partial index for monitoring dashboards: recent follow-up failures.';


-- =============================================================================
-- SECTION 3: messages — thread analysis and audit
-- Query: "All messages for thread X, inbound, by sent_at DESC"
-- Query: "All automated outbound messages in date range"
-- =============================================================================

-- Full thread conversation view: direction + automation flag
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_msg_thread_dir_auto_sent
ON affiliate.messages (thread_id, direction, is_automated, sent_at DESC);

COMMENT ON INDEX affiliate.idx_msg_thread_dir_auto_sent IS
    'Composite index for thread conversation queries filtered by direction and automation flag. '
    'Covers the common "show all inbound messages for thread X" query pattern.';

-- Outbound automated messages by date range for reporting
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_msg_automated_outbound_sent
ON affiliate.messages (sent_at DESC)
WHERE direction = 'outbound' AND is_automated = TRUE;

COMMENT ON INDEX affiliate.idx_msg_automated_outbound_sent IS
    'Partial index: all automated outbound messages ordered by sent_at for campaign reporting.';

-- Inbound unclassified messages (no intent classification yet)
-- Used by the classification worker to find messages needing processing
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_msg_inbound_created
ON affiliate.messages (created_at DESC)
INCLUDE (id, sent_at, thread_id, email_account_id)
WHERE direction = 'inbound';

COMMENT ON INDEX affiliate.idx_msg_inbound_created IS
    'Partial index on inbound messages ordered by arrival time; used by the classification worker.';

-- Account-level daily metrics
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_msg_account_sent_auto
ON affiliate.messages (email_account_id, sent_at DESC, is_automated)
WHERE direction = 'outbound';

COMMENT ON INDEX affiliate.idx_msg_account_sent_auto IS
    'Supports per-account daily send volume and automation rate queries.';


-- =============================================================================
-- SECTION 4: intent_classifications — reporting and review queue
-- Query: "All INTERESTED classifications in the last 30 days"
-- Query: "All classifications requiring human review ordered by created_at"
-- =============================================================================

-- Primary reporting index: intent distribution over time
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_ic_intent_created_at
ON affiliate.intent_classifications (primary_intent, created_at DESC)
INCLUDE (confidence, whatsapp_detected, address_detected, phone_detected, thread_id);

COMMENT ON INDEX affiliate.idx_ic_intent_created_at IS
    'Covering index for intent distribution reporting. INCLUDE avoids heap fetch for '
    'confidence and contact detection flags.';

-- Human review queue: unreviewed high-priority classifications
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_ic_review_queue
ON affiliate.intent_classifications (created_at ASC)
INCLUDE (message_id, thread_id, primary_intent, confidence)
WHERE requires_human_review = TRUE AND reviewed_at IS NULL;

COMMENT ON INDEX affiliate.idx_ic_review_queue IS
    'Partial covering index for the human review queue: only unreviewed records. '
    'Ascending created_at ensures oldest-first processing (FIFO).';

-- LLM model performance comparison
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_ic_model_intent_confidence
ON affiliate.intent_classifications (llm_model, primary_intent, confidence)
WHERE llm_model IS NOT NULL;

COMMENT ON INDEX affiliate.idx_ic_model_intent_confidence IS
    'Supports A/B model comparisons: intent accuracy and confidence by model.';

-- Contact extraction hit rate reporting
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_ic_contact_detected
ON affiliate.intent_classifications (created_at DESC)
WHERE whatsapp_detected = TRUE OR address_detected = TRUE OR phone_detected = TRUE;

COMMENT ON INDEX affiliate.idx_ic_contact_detected IS
    'Partial index for contact extraction analytics: only rows where a contact was found.';


-- =============================================================================
-- SECTION 5: escalations — human operator queue
-- Query: "OPEN/ASSIGNED escalations, ordered by priority then created_at"
-- Query: "Escalations assigned to operator X"
-- =============================================================================

-- Primary queue index: open tickets by priority (urgency-first, FIFO within priority)
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_esc_queue_priority_created
ON affiliate.escalations (
    CASE priority
        WHEN 'urgent' THEN 1
        WHEN 'high'   THEN 2
        WHEN 'normal' THEN 3
        WHEN 'low'    THEN 4
        ELSE 5
    END ASC,
    created_at ASC
)
INCLUDE (id, thread_id, creator_id, assigned_to, reason)
WHERE status IN ('OPEN', 'ASSIGNED');

COMMENT ON INDEX affiliate.idx_esc_queue_priority_created IS
    'Functional covering index for the operator queue. Sorts by numeric priority weight '
    'then FIFO created_at. Partial filter on actionable statuses only.';

-- Per-operator workload: "my assigned escalations"
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_esc_assigned_to_status
ON affiliate.escalations (assigned_to, status, created_at DESC)
WHERE assigned_to IS NOT NULL;

COMMENT ON INDEX affiliate.idx_esc_assigned_to_status IS
    'Partial index for per-operator workload view: assigned escalations by status.';

-- Thread-level escalation lookup
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_esc_thread_status
ON affiliate.escalations (thread_id, status, created_at DESC);

COMMENT ON INDEX affiliate.idx_esc_thread_status IS
    'Supports thread detail page: "Has this thread been escalated? What is the status?"';

-- SLA monitoring: escalations open longer than expected
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_esc_open_created_asc
ON affiliate.escalations (priority, created_at ASC)
INCLUDE (id, thread_id, assigned_to, reason)
WHERE status = 'OPEN';

COMMENT ON INDEX affiliate.idx_esc_open_created_asc IS
    'Partial index for SLA breach detection: open tickets sorted oldest-first per priority.';


-- =============================================================================
-- SECTION 6: creators — O(1) email lookup and list filtering
-- =============================================================================

-- Primary key lookup by email (already UNIQUE, but explicit comment for clarity)
-- The UNIQUE constraint creates the btree index automatically.
-- We add a covering index to avoid heap fetches in the most common query:
-- SELECT id, name, tiktok_handle, status FROM creators WHERE email = $1

CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_creators_email_covering
ON affiliate.creators (email)
INCLUDE (id, name, tiktok_handle, status, source);

COMMENT ON INDEX affiliate.idx_creators_email_covering IS
    'Covering index for the primary email lookup. INCLUDE avoids heap fetch '
    'when selecting id, name, tiktok_handle, status.';

-- Blacklist check: is this email blacklisted?
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_creators_email_blacklisted
ON affiliate.creators (email)
WHERE status = 'blacklisted';

COMMENT ON INDEX affiliate.idx_creators_email_blacklisted IS
    'Partial index for fast blacklist checks before sending any outreach.';

-- TikTok handle lookup (for creator profile enrichment)
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_creators_handle_lower
ON affiliate.creators (lower(tiktok_handle))
WHERE tiktok_handle IS NOT NULL;

COMMENT ON INDEX affiliate.idx_creators_handle_lower IS
    'Case-insensitive TikTok handle lookup using lower(). '
    'Use WHERE lower(tiktok_handle) = lower($1) in queries.';

-- Bulk status filter with creation time for campaign planning
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_creators_status_source_created
ON affiliate.creators (status, source, created_at DESC)
INCLUDE (id, email, name, tiktok_handle);

COMMENT ON INDEX affiliate.idx_creators_status_source_created IS
    'Covering index for campaign dashboard: active creators by source channel with creation time.';

-- Full-text search on creator name (trigram for ILIKE queries)
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_creators_name_trgm
ON affiliate.creators USING GIN (name gin_trgm_ops)
WHERE name IS NOT NULL;

COMMENT ON INDEX affiliate.idx_creators_name_trgm IS
    'Trigram GIN index for fast ILIKE name searches (requires pg_trgm extension).';


-- =============================================================================
-- SECTION 7: creator_contacts — contact lookup by creator and type
-- =============================================================================

-- Primary: fetch all contacts for a creator, filtered by type
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_cc_creator_type_verified
ON affiliate.creator_contacts (creator_id, contact_type, is_verified)
INCLUDE (id, contact_value, contact_value_hash, detected_by, confidence);

COMMENT ON INDEX affiliate.idx_cc_creator_type_verified IS
    'Covering index for fetching a creator''s contacts by type and verification status. '
    'INCLUDE avoids heap fetch for value, hash, source, and confidence.';

-- Deduplication: check if a contact hash already exists globally
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_cc_type_hash
ON affiliate.creator_contacts (contact_type, contact_value_hash);

COMMENT ON INDEX affiliate.idx_cc_type_hash IS
    'Supports cross-creator deduplication: does this phone/WhatsApp belong to another creator?';

-- Unverified contacts pending review
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_cc_unverified
ON affiliate.creator_contacts (created_at ASC)
INCLUDE (creator_id, contact_type, detected_by, confidence)
WHERE is_verified = FALSE;

COMMENT ON INDEX affiliate.idx_cc_unverified IS
    'Partial index for the contact verification queue: unverified contacts FIFO.';


-- =============================================================================
-- SECTION 8: audit_logs — full audit trail query by entity
-- Query: "Give me all audit events for entity X of type Y, newest first"
-- Query: "All SENT actions in the last 24 hours"
-- =============================================================================

-- Primary audit trail: entity-scoped full history
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_al_entity_id_type_created
ON affiliate.audit_logs (entity_id, entity_type, created_at DESC)
INCLUDE (action, actor, old_values, new_values);

COMMENT ON INDEX affiliate.idx_al_entity_id_type_created IS
    'Primary audit trail index: all events for a given entity UUID and type, newest first. '
    'INCLUDE covers the most common read columns to avoid heap fetches.';

-- Action-based search: compliance queries across all entities
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_al_action_created
ON affiliate.audit_logs (action, created_at DESC)
INCLUDE (entity_type, entity_id, actor);

COMMENT ON INDEX affiliate.idx_al_action_created IS
    'Index for compliance queries: "All SENT actions in the last 7 days across all entities."';

-- Actor-based search: "What did actor X do?"
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_al_actor_created
ON affiliate.audit_logs (actor, created_at DESC)
INCLUDE (entity_type, entity_id, action);

COMMENT ON INDEX affiliate.idx_al_actor_created IS
    'Supports per-actor audit reports: all actions by a specific system component or user.';

-- Entity type + action for aggregate compliance reporting
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_al_entity_type_action_created
ON affiliate.audit_logs (entity_type, action, created_at DESC);

COMMENT ON INDEX affiliate.idx_al_entity_type_action_created IS
    'Aggregate reporting: "How many ESCALATED events occurred for threads this month?"';


-- =============================================================================
-- SECTION 9: llm_requests — cost and performance analytics
-- =============================================================================

-- Daily cost rollup per model
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_llm_model_created_cost
ON affiliate.llm_requests (model, created_at DESC)
INCLUDE (prompt_tokens, completion_tokens, total_tokens, cost_usd, latency_ms, status);

COMMENT ON INDEX affiliate.idx_llm_model_created_cost IS
    'Covering index for per-model cost and latency analytics.';

-- Failed/rate-limited call monitoring
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_llm_non_success_created
ON affiliate.llm_requests (created_at DESC)
INCLUDE (model, status, error_message, latency_ms)
WHERE status != 'SUCCESS';

COMMENT ON INDEX affiliate.idx_llm_non_success_created IS
    'Partial index for LLM error monitoring dashboard: only non-successful calls.';


-- =============================================================================
-- SECTION 10: retry_queue — worker polling
-- =============================================================================

-- Worker polling: pending jobs due for retry
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_rq_pending_next_retry
ON affiliate.retry_queue (next_retry_at ASC)
INCLUDE (id, job_type, job_payload, retry_count, max_retries)
WHERE status = 'PENDING';

COMMENT ON INDEX affiliate.idx_rq_pending_next_retry IS
    'Covering index for the retry worker poll: PENDING jobs due for next attempt. '
    'Ascending next_retry_at ensures chronological ordering.';

-- Dead job monitoring
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_rq_dead_created
ON affiliate.retry_queue (created_at DESC)
INCLUDE (job_type, retry_count, last_error)
WHERE status = 'DEAD';

COMMENT ON INDEX affiliate.idx_rq_dead_created IS
    'Partial index for monitoring dead-letter jobs: shows what is failing permanently.';


-- =============================================================================
-- SECTION 11: processing_jobs — active job dashboard
-- =============================================================================

-- Active jobs by type and status
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_pj_type_status_created
ON affiliate.processing_jobs (job_type, status, created_at DESC)
INCLUDE (celery_task_id, entity_type, entity_id, worker_hostname);

COMMENT ON INDEX affiliate.idx_pj_type_status_created IS
    'Covering index for the active jobs dashboard filtered by type and status.';

-- Stale job detection: PROCESSING jobs started long ago
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_pj_processing_started
ON affiliate.processing_jobs (started_at ASC)
WHERE status = 'PROCESSING';

COMMENT ON INDEX affiliate.idx_pj_processing_started IS
    'Partial index for detecting stale/hung jobs: PROCESSING records ordered by start time.';


-- =============================================================================
-- SECTION 12: email_threads — unread thread queue
-- =============================================================================

-- Unread threads ordered by last activity (newest first)
CREATE INDEX CONCURRENTLY IF NOT EXISTS
    idx_et_unread_last_message
ON affiliate.email_threads (last_message_at DESC)
INCLUDE (id, creator_id, email_account_id, subject, message_count)
WHERE is_read = FALSE;

COMMENT ON INDEX affiliate.idx_et_unread_last_message IS
    'Covering partial index for the unread thread inbox view. '
    'Only indexes unread threads, keeping the index compact.';


-- =============================================================================
-- SECTION 13: INDEX HEALTH VIEW
-- Useful for identifying unused or bloated indexes post-deployment.
-- =============================================================================

CREATE OR REPLACE VIEW affiliate.v_index_health AS
SELECT
    schemaname,
    tablename,
    indexname,
    pg_size_pretty(pg_relation_size(indexrelid))  AS index_size,
    idx_scan                                       AS scans,
    idx_tup_read                                   AS tuples_read,
    idx_tup_fetch                                  AS tuples_fetched,
    CASE
        WHEN idx_scan = 0 THEN 'UNUSED'
        WHEN idx_scan < 10 THEN 'RARELY_USED'
        ELSE 'ACTIVE'
    END                                            AS usage_status
FROM pg_stat_user_indexes
JOIN pg_index USING (indexrelid)
WHERE schemaname = 'affiliate'
ORDER BY idx_scan ASC, pg_relation_size(indexrelid) DESC;

COMMENT ON VIEW affiliate.v_index_health IS
    'Index utilisation statistics for the affiliate schema. '
    'Helps identify unused indexes consuming storage and slowing writes.';

GRANT SELECT ON affiliate.v_index_health TO affiliate_readonly, affiliate_app;


-- =============================================================================
-- END OF FILE: 003_indexes.sql
-- =============================================================================
