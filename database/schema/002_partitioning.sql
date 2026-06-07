-- =============================================================================
-- FILE: 002_partitioning.sql
-- PROJECT: TikTok Affiliate Email Automation System
-- DESCRIPTION: Monthly range partitions for messages, audit_logs,
--              workflow_events, and llm_requests. Includes automatic
--              partition creation function and pg_cron scheduling.
-- AUTHOR: System
-- DATE: 2026-06-06
-- =============================================================================

SET search_path TO affiliate, public;

-- =============================================================================
-- SECTION 1: HELPER — partition creation and immutability trigger attachment
-- =============================================================================

-- Helper: creates a named monthly partition for a given parent table.
-- Also installs the immutability trigger on audit_log partitions.
CREATE OR REPLACE FUNCTION affiliate.fn_create_monthly_partition(
    p_schema        TEXT,
    p_parent_table  TEXT,
    p_year          INT,
    p_month         INT
)
RETURNS VOID
LANGUAGE plpgsql
AS $$
DECLARE
    v_partition_name  TEXT;
    v_start_date      DATE;
    v_end_date        DATE;
    v_sql             TEXT;
BEGIN
    -- Compute date boundaries
    v_start_date     := make_date(p_year, p_month, 1);
    v_end_date       := v_start_date + INTERVAL '1 month';
    v_partition_name := format('%s_%s_%s', p_parent_table, p_year, lpad(p_month::TEXT, 2, '0'));

    -- Build and execute CREATE TABLE ... PARTITION OF
    v_sql := format(
        'CREATE TABLE IF NOT EXISTS %I.%I '
        'PARTITION OF %I.%I '
        'FOR VALUES FROM (%L) TO (%L)',
        p_schema, v_partition_name,
        p_schema, p_parent_table,
        v_start_date::TIMESTAMPTZ,
        v_end_date::TIMESTAMPTZ
    );
    EXECUTE v_sql;

    RAISE NOTICE 'Created partition: %.%', p_schema, v_partition_name;

    -- If this is an audit_logs partition, attach the immutability trigger
    IF p_parent_table = 'audit_logs' THEN
        v_sql := format(
            'CREATE OR REPLACE TRIGGER trg_audit_logs_immutable '
            'BEFORE UPDATE OR DELETE ON %I.%I '
            'FOR EACH ROW EXECUTE FUNCTION %I.fn_audit_logs_immutable()',
            p_schema, v_partition_name, p_schema
        );
        EXECUTE v_sql;
        RAISE NOTICE 'Attached immutability trigger to %', v_partition_name;
    END IF;
END;
$$;

COMMENT ON FUNCTION affiliate.fn_create_monthly_partition(TEXT, TEXT, INT, INT) IS
    'Creates a monthly range partition for a given partitioned table and optionally '
    'attaches the audit_logs immutability trigger. Safe to call multiple times (IF NOT EXISTS).';


-- =============================================================================
-- SECTION 2: MESSAGES — monthly partitions for 2026 and 2027
-- =============================================================================

-- 2026
SELECT affiliate.fn_create_monthly_partition('affiliate', 'messages', 2026, 1);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'messages', 2026, 2);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'messages', 2026, 3);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'messages', 2026, 4);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'messages', 2026, 5);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'messages', 2026, 6);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'messages', 2026, 7);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'messages', 2026, 8);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'messages', 2026, 9);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'messages', 2026, 10);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'messages', 2026, 11);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'messages', 2026, 12);

-- 2027
SELECT affiliate.fn_create_monthly_partition('affiliate', 'messages', 2027, 1);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'messages', 2027, 2);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'messages', 2027, 3);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'messages', 2027, 4);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'messages', 2027, 5);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'messages', 2027, 6);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'messages', 2027, 7);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'messages', 2027, 8);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'messages', 2027, 9);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'messages', 2027, 10);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'messages', 2027, 11);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'messages', 2027, 12);


-- =============================================================================
-- SECTION 3: AUDIT_LOGS — monthly partitions for 2026 and 2027
-- (Immutability triggers attached automatically by fn_create_monthly_partition)
-- =============================================================================

-- 2026
SELECT affiliate.fn_create_monthly_partition('affiliate', 'audit_logs', 2026, 1);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'audit_logs', 2026, 2);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'audit_logs', 2026, 3);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'audit_logs', 2026, 4);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'audit_logs', 2026, 5);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'audit_logs', 2026, 6);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'audit_logs', 2026, 7);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'audit_logs', 2026, 8);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'audit_logs', 2026, 9);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'audit_logs', 2026, 10);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'audit_logs', 2026, 11);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'audit_logs', 2026, 12);

-- 2027
SELECT affiliate.fn_create_monthly_partition('affiliate', 'audit_logs', 2027, 1);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'audit_logs', 2027, 2);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'audit_logs', 2027, 3);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'audit_logs', 2027, 4);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'audit_logs', 2027, 5);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'audit_logs', 2027, 6);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'audit_logs', 2027, 7);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'audit_logs', 2027, 8);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'audit_logs', 2027, 9);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'audit_logs', 2027, 10);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'audit_logs', 2027, 11);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'audit_logs', 2027, 12);


-- =============================================================================
-- SECTION 4: WORKFLOW_EVENTS — monthly partitions for 2026 and 2027
-- =============================================================================

-- 2026
SELECT affiliate.fn_create_monthly_partition('affiliate', 'workflow_events', 2026, 1);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'workflow_events', 2026, 2);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'workflow_events', 2026, 3);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'workflow_events', 2026, 4);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'workflow_events', 2026, 5);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'workflow_events', 2026, 6);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'workflow_events', 2026, 7);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'workflow_events', 2026, 8);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'workflow_events', 2026, 9);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'workflow_events', 2026, 10);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'workflow_events', 2026, 11);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'workflow_events', 2026, 12);

-- 2027
SELECT affiliate.fn_create_monthly_partition('affiliate', 'workflow_events', 2027, 1);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'workflow_events', 2027, 2);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'workflow_events', 2027, 3);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'workflow_events', 2027, 4);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'workflow_events', 2027, 5);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'workflow_events', 2027, 6);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'workflow_events', 2027, 7);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'workflow_events', 2027, 8);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'workflow_events', 2027, 9);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'workflow_events', 2027, 10);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'workflow_events', 2027, 11);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'workflow_events', 2027, 12);


-- =============================================================================
-- SECTION 5: LLM_REQUESTS — monthly partitions for 2026 and 2027
-- =============================================================================

-- 2026
SELECT affiliate.fn_create_monthly_partition('affiliate', 'llm_requests', 2026, 1);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'llm_requests', 2026, 2);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'llm_requests', 2026, 3);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'llm_requests', 2026, 4);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'llm_requests', 2026, 5);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'llm_requests', 2026, 6);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'llm_requests', 2026, 7);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'llm_requests', 2026, 8);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'llm_requests', 2026, 9);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'llm_requests', 2026, 10);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'llm_requests', 2026, 11);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'llm_requests', 2026, 12);

-- 2027
SELECT affiliate.fn_create_monthly_partition('affiliate', 'llm_requests', 2027, 1);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'llm_requests', 2027, 2);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'llm_requests', 2027, 3);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'llm_requests', 2027, 4);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'llm_requests', 2027, 5);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'llm_requests', 2027, 6);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'llm_requests', 2027, 7);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'llm_requests', 2027, 8);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'llm_requests', 2027, 9);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'llm_requests', 2027, 10);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'llm_requests', 2027, 11);
SELECT affiliate.fn_create_monthly_partition('affiliate', 'llm_requests', 2027, 12);


-- =============================================================================
-- SECTION 6: AUTO-PARTITION MAINTENANCE FUNCTION
-- Creates the NEXT month's partitions for all 4 partitioned tables.
-- Designed to be called by pg_cron on the 25th of each month.
-- =============================================================================

CREATE OR REPLACE FUNCTION affiliate.fn_create_next_month_partitions()
RETURNS VOID
LANGUAGE plpgsql
AS $$
DECLARE
    v_next_month  DATE;
    v_year        INT;
    v_month       INT;
    v_tables      TEXT[] := ARRAY['messages', 'audit_logs', 'workflow_events', 'llm_requests'];
    v_table       TEXT;
BEGIN
    -- Target: the calendar month AFTER the current month
    v_next_month := date_trunc('month', NOW()) + INTERVAL '1 month';
    v_year       := EXTRACT(YEAR  FROM v_next_month)::INT;
    v_month      := EXTRACT(MONTH FROM v_next_month)::INT;

    RAISE NOTICE 'Partition maintenance: creating partitions for %-%',
        v_year, lpad(v_month::TEXT, 2, '0');

    FOREACH v_table IN ARRAY v_tables LOOP
        BEGIN
            PERFORM affiliate.fn_create_monthly_partition('affiliate', v_table, v_year, v_month);
        EXCEPTION WHEN OTHERS THEN
            RAISE WARNING 'Failed to create partition for %.% (%-%): %',
                'affiliate', v_table, v_year, v_month, SQLERRM;
        END;
    END LOOP;

    -- Log the maintenance run
    INSERT INTO affiliate.audit_logs (entity_type, entity_id, action, actor, new_values)
    VALUES (
        'system',
        '00000000-0000-0000-0000-000000000000',
        'PARTITION_MAINTENANCE',
        'pg_cron',
        jsonb_build_object(
            'year',   v_year,
            'month',  v_month,
            'tables', v_tables
        )
    );

    RAISE NOTICE 'Partition maintenance complete for %-%',
        v_year, lpad(v_month::TEXT, 2, '0');
END;
$$;

COMMENT ON FUNCTION affiliate.fn_create_next_month_partitions() IS
    'Creates partitions for the upcoming calendar month across all 4 partitioned tables. '
    'Intended to be scheduled via pg_cron on the 25th of every month.';

GRANT EXECUTE ON FUNCTION affiliate.fn_create_next_month_partitions() TO affiliate_app;


-- =============================================================================
-- SECTION 7: DATA RETENTION / ARCHIVAL FUNCTION
-- Detaches and optionally drops expired partitions per retention policy.
-- messages: 2 years, audit_logs: 7 years, llm_requests: 1 year, workflow_events: 2 years
-- =============================================================================

CREATE OR REPLACE FUNCTION affiliate.fn_archive_expired_partitions(
    p_dry_run BOOLEAN DEFAULT TRUE
)
RETURNS TABLE (
    schema_name       TEXT,
    partition_name    TEXT,
    parent_table      TEXT,
    partition_start   DATE,
    action_taken      TEXT
)
LANGUAGE plpgsql
AS $$
DECLARE
    -- Retention cutoff dates
    v_messages_cutoff        DATE := CURRENT_DATE - INTERVAL '2 years';
    v_audit_logs_cutoff      DATE := CURRENT_DATE - INTERVAL '7 years';
    v_llm_requests_cutoff    DATE := CURRENT_DATE - INTERVAL '1 year';
    v_workflow_events_cutoff DATE := CURRENT_DATE - INTERVAL '2 years';

    r RECORD;
BEGIN
    FOR r IN
        SELECT
            n.nspname                              AS schema_name,
            c.relname                              AS partition_name,
            p.relname                              AS parent_table,
            -- Extract year and month from partition name suffix (table_YYYY_MM)
            to_date(
                substring(c.relname FROM '_(\d{4}_\d{2})$'),
                'YYYY_MM'
            )                                      AS partition_start
        FROM pg_inherits i
        JOIN pg_class    c ON c.oid = i.inhrelid
        JOIN pg_class    p ON p.oid = i.inhparent
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'affiliate'
          AND p.relname IN ('messages', 'audit_logs', 'llm_requests', 'workflow_events')
          AND c.relname ~ '_\d{4}_\d{2}$'
        ORDER BY p.relname, c.relname
    LOOP
        -- Determine if this partition is past its retention cutoff
        IF (r.parent_table = 'messages'        AND r.partition_start < v_messages_cutoff)
        OR (r.parent_table = 'audit_logs'      AND r.partition_start < v_audit_logs_cutoff)
        OR (r.parent_table = 'llm_requests'    AND r.partition_start < v_llm_requests_cutoff)
        OR (r.parent_table = 'workflow_events' AND r.partition_start < v_workflow_events_cutoff)
        THEN
            IF p_dry_run THEN
                schema_name    := r.schema_name;
                partition_name := r.partition_name;
                parent_table   := r.parent_table;
                partition_start := r.partition_start;
                action_taken   := 'DRY_RUN: Would detach and drop';
                RETURN NEXT;
            ELSE
                -- Detach from parent first (non-destructive step)
                EXECUTE format(
                    'ALTER TABLE %I.%I DETACH PARTITION %I.%I',
                    r.schema_name, r.parent_table,
                    r.schema_name, r.partition_name
                );

                -- Copy to archive schema before dropping (optional: comment out if not archiving)
                -- EXECUTE format('CREATE SCHEMA IF NOT EXISTS affiliate_archive');
                -- EXECUTE format('ALTER TABLE %I.%I SET SCHEMA affiliate_archive', r.schema_name, r.partition_name);

                -- Drop the detached partition
                EXECUTE format('DROP TABLE IF EXISTS %I.%I', r.schema_name, r.partition_name);

                -- Log the archival
                INSERT INTO affiliate.audit_logs (entity_type, entity_id, action, actor, new_values)
                VALUES (
                    'system',
                    '00000000-0000-0000-0000-000000000000',
                    'PARTITION_ARCHIVED',
                    'pg_cron',
                    jsonb_build_object(
                        'partition', r.partition_name,
                        'parent',    r.parent_table,
                        'start',     r.partition_start
                    )
                );

                schema_name    := r.schema_name;
                partition_name := r.partition_name;
                parent_table   := r.parent_table;
                partition_start := r.partition_start;
                action_taken   := 'DETACHED AND DROPPED';
                RETURN NEXT;
            END IF;
        END IF;
    END LOOP;
END;
$$;

COMMENT ON FUNCTION affiliate.fn_archive_expired_partitions(BOOLEAN) IS
    'Detaches and drops partitions that have exceeded their retention policy. '
    'Call with p_dry_run=TRUE (default) to preview. Set p_dry_run=FALSE to execute. '
    'Retention: messages=2yr, audit_logs=7yr, llm_requests=1yr, workflow_events=2yr.';

GRANT EXECUTE ON FUNCTION affiliate.fn_archive_expired_partitions(BOOLEAN) TO affiliate_app;


-- =============================================================================
-- SECTION 8: pg_cron SCHEDULING
-- Requires the pg_cron extension (CREATE EXTENSION pg_cron).
-- Run as a superuser or a role with pg_cron privileges.
-- The cron.schedule() calls are wrapped in DO blocks so they do not fail
-- if pg_cron is not installed in this environment.
-- =============================================================================

DO $$
BEGIN
    -- Only schedule if pg_cron extension is available
    IF EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_cron') THEN

        -- 1. Create next month's partitions on the 25th of every month at 02:00 UTC
        PERFORM cron.schedule(
            'affiliate-partition-maintenance',
            '0 2 25 * *',
            $$SELECT affiliate.fn_create_next_month_partitions();$$
        );

        -- 2. Archive expired partitions on the 1st of every month at 03:00 UTC
        --    (dry_run=FALSE — change to TRUE if you want to preview first)
        PERFORM cron.schedule(
            'affiliate-partition-archival',
            '0 3 1 * *',
            $$SELECT affiliate.fn_archive_expired_partitions(FALSE);$$
        );

        -- 3. Reset daily_send_count on all email accounts at midnight UTC
        PERFORM cron.schedule(
            'affiliate-reset-daily-send-count',
            '0 0 * * *',
            $$UPDATE affiliate.email_accounts SET daily_send_count = 0 WHERE is_active = TRUE;$$
        );

        RAISE NOTICE 'pg_cron jobs scheduled successfully.';

    ELSE
        RAISE NOTICE 'pg_cron not installed — cron jobs not scheduled. '
                     'Run CREATE EXTENSION pg_cron as superuser and re-execute this block.';
    END IF;
END $$;


-- =============================================================================
-- SECTION 9: PARTITION INVENTORY VIEW
-- Useful for monitoring which partitions exist and their row estimates.
-- =============================================================================

CREATE OR REPLACE VIEW affiliate.v_partition_inventory AS
SELECT
    n.nspname                                           AS schema_name,
    p.relname                                           AS parent_table,
    c.relname                                           AS partition_name,
    pg_get_expr(c.relpartbound, c.oid, TRUE)            AS partition_range,
    pg_size_pretty(pg_total_relation_size(c.oid))       AS total_size,
    pg_size_pretty(pg_relation_size(c.oid))             AS data_size,
    c.reltuples::BIGINT                                 AS estimated_rows,
    to_date(substring(c.relname FROM '_(\d{4}_\d{2})$'), 'YYYY_MM') AS partition_month
FROM pg_inherits i
JOIN pg_class    c ON c.oid = i.inhrelid
JOIN pg_class    p ON p.oid = i.inhparent
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'affiliate'
  AND p.relname IN ('messages', 'audit_logs', 'workflow_events', 'llm_requests')
  AND c.relname ~ '_\d{4}_\d{2}$'
ORDER BY p.relname, c.relname;

COMMENT ON VIEW affiliate.v_partition_inventory IS
    'Lists all monthly partitions for the 4 partitioned tables with size and row estimates.';

GRANT SELECT ON affiliate.v_partition_inventory TO affiliate_app, affiliate_readonly;


-- =============================================================================
-- SECTION 10: MANUAL MAINTENANCE SCRIPT (psql-compatible)
-- Save as: scripts/run_partition_maintenance.sh
-- Usage: psql $DATABASE_URL -c "SELECT affiliate.fn_create_next_month_partitions();"
-- =============================================================================

-- The following comment block documents the equivalent shell script:
/*
#!/bin/bash
# =============================================================================
# scripts/run_partition_maintenance.sh
# Manually triggers partition maintenance.
# Suitable for cron if pg_cron is not available.
#
# Usage:
#   DATABASE_URL="postgresql://affiliate_app:password@localhost:5432/affiliate_db" \
#   ./run_partition_maintenance.sh
#
# Add to system cron (crontab -e):
#   0 2 25 * * /path/to/scripts/run_partition_maintenance.sh >> /var/log/partition_maintenance.log 2>&1
# =============================================================================

set -euo pipefail

: "${DATABASE_URL:?DATABASE_URL environment variable is required}"

echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] Starting partition maintenance..."

psql "$DATABASE_URL" --no-psqlrc --tuples-only -c \
    "SELECT affiliate.fn_create_next_month_partitions();"

echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] Partition maintenance complete."

echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] Running archival (dry run)..."

psql "$DATABASE_URL" --no-psqlrc -c \
    "SELECT schema_name, partition_name, parent_table, partition_start, action_taken \
     FROM affiliate.fn_archive_expired_partitions(TRUE) \
     ORDER BY parent_table, partition_start;"

echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] Done."
*/

-- =============================================================================
-- END OF FILE: 002_partitioning.sql
-- =============================================================================
