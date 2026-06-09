from __future__ import annotations

import os
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

def get_table_args(table_name: str, schema: str = "affiliate", constraints: tuple = ()) -> dict | tuple:
    """Helper to handle schema for PostgreSQL."""
    args = {"schema": schema}
    if constraints:
        return constraints + (args,)
    return args

def get_json_type():
    """Use JSONB for PostgreSQL."""
    return JSONB

def get_uuid_type():
    """Use native UUID for PostgreSQL."""
    return PG_UUID(as_uuid=True)

class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )


class EmailAccount(TimestampMixin, Base):
    __tablename__ = "email_accounts"
    __table_args__ = get_table_args("email_accounts")

    id: Mapped[uuid.UUID] = mapped_column(get_uuid_type(), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    display_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    oauth_credentials_encrypted: Mapped[str] = mapped_column(Text)
    credentials_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    watch_expiry: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    watch_resource_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    watch_history_id: Mapped[int | None] = mapped_column(nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    daily_send_count: Mapped[int] = mapped_column(Integer, default=0)
    daily_send_limit: Mapped[int] = mapped_column(Integer, default=500)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Creator(TimestampMixin, Base):
    __tablename__ = "creators"
    __table_args__ = get_table_args("creators")

    id: Mapped[uuid.UUID] = mapped_column(get_uuid_type(), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    tiktok_handle: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(50), default="active")
    source: Mapped[str | None] = mapped_column(String(100), nullable=True)


class CreatorContact(Base):
    __tablename__ = "creator_contacts"
    __table_args__ = get_table_args(
        "creator_contacts",
        constraints=(UniqueConstraint("creator_id", "contact_type", "contact_value_hash"),)
    )

    id: Mapped[uuid.UUID] = mapped_column(get_uuid_type(), primary_key=True, default=uuid.uuid4)
    creator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("creators.id", ondelete="CASCADE"))
    contact_type: Mapped[str] = mapped_column(String(50))
    contact_value: Mapped[str] = mapped_column(Text)
    contact_value_hash: Mapped[str] = mapped_column(String(64))
    detected_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Numeric(5, 4), nullable=True)
    raw_extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class EmailThread(TimestampMixin, Base):
    __tablename__ = "email_threads"
    __table_args__ = get_table_args(
        "email_threads",
        constraints=(UniqueConstraint("gmail_thread_id", "email_account_id"),)
    )

    id: Mapped[uuid.UUID] = mapped_column(get_uuid_type(), primary_key=True, default=uuid.uuid4)
    gmail_thread_id: Mapped[str] = mapped_column(String(255))
    email_account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("email_accounts.id"))
    creator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("creators.id"))
    subject: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    message_count: Mapped[int] = mapped_column(Integer, default=0)


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = get_table_args("messages")

    id: Mapped[uuid.UUID] = mapped_column(get_uuid_type(), primary_key=True, default=uuid.uuid4)
    gmail_message_id: Mapped[str] = mapped_column(String(255))
    thread_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("email_threads.id"))
    email_account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("email_accounts.id"))
    direction: Mapped[str] = mapped_column(String(10))
    from_email: Mapped[str] = mapped_column(String(255))
    to_emails: Mapped[list[str]] = mapped_column(get_json_type())
    cc_emails: Mapped[list[str] | None] = mapped_column(get_json_type(), nullable=True)
    subject: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    body_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    body_html: Mapped[str | None] = mapped_column(Text, nullable=True)
    snippet: Mapped[str | None] = mapped_column(Text, nullable=True)
    gmail_labels: Mapped[list[str] | None] = mapped_column(get_json_type(), nullable=True)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    is_automated: Mapped[bool] = mapped_column(Boolean, default=False)
    automation_stage: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class IntentClassification(Base):
    __tablename__ = "intent_classifications"
    __table_args__ = get_table_args("intent_classifications")

    id: Mapped[uuid.UUID] = mapped_column(get_uuid_type(), primary_key=True, default=uuid.uuid4)
    message_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("messages.id"))
    thread_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("email_threads.id"))
    primary_intent: Mapped[str] = mapped_column(String(50))
    secondary_intents: Mapped[list[str] | None] = mapped_column(get_json_type(), nullable=True)
    confidence: Mapped[float] = mapped_column(Numeric(5, 4))
    whatsapp_detected: Mapped[bool] = mapped_column(Boolean, default=False)
    address_detected: Mapped[bool] = mapped_column(Boolean, default=False)
    phone_detected: Mapped[bool] = mapped_column(Boolean, default=False)
    extracted_whatsapp: Mapped[str | None] = mapped_column(String(50), nullable=True)
    extracted_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    llm_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    raw_llm_response: Mapped[dict | None] = mapped_column(get_json_type(), nullable=True)
    requires_human_review: Mapped[bool] = mapped_column(Boolean, default=False)
    reviewed_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_overridden_intent: Mapped[str | None] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class FollowupCampaign(TimestampMixin, Base):
    __tablename__ = "followup_campaigns"
    __table_args__ = get_table_args("followup_campaigns")

    id: Mapped[uuid.UUID] = mapped_column(get_uuid_type(), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255), unique=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    max_stages: Mapped[int] = mapped_column(Integer, default=2)


class FollowupStage(TimestampMixin, Base):
    __tablename__ = "followup_stages"
    __table_args__ = get_table_args(
        "followup_stages",
        constraints=(UniqueConstraint("campaign_id", "stage_number"),)
    )

    id: Mapped[uuid.UUID] = mapped_column(get_uuid_type(), primary_key=True, default=uuid.uuid4)
    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("followup_campaigns.id"))
    stage_number: Mapped[int] = mapped_column(Integer)
    delay_hours: Mapped[int] = mapped_column(Integer)
    subject_template: Mapped[str] = mapped_column(Text)
    body_template: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class FollowupExecution(TimestampMixin, Base):
    __tablename__ = "followup_executions"
    __table_args__ = get_table_args("followup_executions")

    id: Mapped[uuid.UUID] = mapped_column(get_uuid_type(), primary_key=True, default=uuid.uuid4)
    thread_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("email_threads.id"))
    campaign_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("followup_campaigns.id"))
    stage_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("followup_stages.id"))
    stage_number: Mapped[int] = mapped_column(Integer)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(50), default="PENDING")
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    # FK to the outbound Message row created when the follow-up is actually sent
    # (nullable until the send succeeds). Lets us trace a stage execution to the
    # exact email that went out.
    message_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("messages.id"), nullable=True)
    celery_task_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(255), nullable=True)


class WorkflowStateSnapshot(TimestampMixin, Base):
    __tablename__ = "workflow_states"
    __table_args__ = get_table_args("workflow_states")

    thread_id: Mapped[uuid.UUID] = mapped_column(
        get_uuid_type(),
        ForeignKey("email_threads.id"),
        primary_key=True,
    )
    current_state: Mapped[str] = mapped_column(String(100))
    previous_state: Mapped[str | None] = mapped_column(String(100), nullable=True)
    current_stage_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    state_entered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("followup_campaigns.id"), nullable=True)
    stop_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    state_metadata: Mapped[dict] = mapped_column("metadata", get_json_type(), default=dict)


class WorkflowEvent(Base):
    __tablename__ = "workflow_events"
    __table_args__ = get_table_args("workflow_events")

    id: Mapped[uuid.UUID] = mapped_column(get_uuid_type(), primary_key=True, default=uuid.uuid4)
    thread_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("email_threads.id"))
    event_type: Mapped[str] = mapped_column(String(100))
    from_state: Mapped[str | None] = mapped_column(String(100), nullable=True)
    to_state: Mapped[str | None] = mapped_column(String(100), nullable=True)
    event_metadata: Mapped[dict] = mapped_column("metadata", get_json_type(), default=dict)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    actor_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    actor_id: Mapped[str | None] = mapped_column(String(255), nullable=True)


class Escalation(TimestampMixin, Base):
    __tablename__ = "escalations"
    __table_args__ = get_table_args("escalations")

    id: Mapped[uuid.UUID] = mapped_column(get_uuid_type(), primary_key=True, default=uuid.uuid4)
    thread_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("email_threads.id"))
    creator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("creators.id"))
    reason: Mapped[str] = mapped_column(Text)
    priority: Mapped[str] = mapped_column(String(50), default="normal")
    status: Mapped[str] = mapped_column(String(50), default="OPEN")
    assigned_to: Mapped[str | None] = mapped_column(String(255), nullable=True)
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = get_table_args("audit_logs")

    id: Mapped[uuid.UUID] = mapped_column(get_uuid_type(), primary_key=True, default=uuid.uuid4)
    entity_type: Mapped[str] = mapped_column(String(100))
    entity_id: Mapped[uuid.UUID] = mapped_column(get_uuid_type())
    action: Mapped[str] = mapped_column(String(100))
    old_values: Mapped[dict | None] = mapped_column("old_values", get_json_type(), nullable=True)
    new_values: Mapped[dict | None] = mapped_column("new_values", get_json_type(), nullable=True)
    actor: Mapped[str | None] = mapped_column(String(255), nullable=True)
    audit_metadata: Mapped[dict] = mapped_column("metadata", get_json_type(), default=dict)
    ip_address: Mapped[str | None] = mapped_column(INET, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class RetryQueue(TimestampMixin, Base):
    __tablename__ = "retry_queue"
    __table_args__ = get_table_args("retry_queue")

    id: Mapped[uuid.UUID] = mapped_column(get_uuid_type(), primary_key=True, default=uuid.uuid4)
    task_name: Mapped[str] = mapped_column(String(255))
    task_args: Mapped[dict] = mapped_column(get_json_type(), default=dict)
    task_kwargs: Mapped[dict] = mapped_column(get_json_type(), default=dict)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    max_retries: Mapped[int] = mapped_column(Integer, default=5)
    next_retry_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(50), default="PENDING")
    entity_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(String(255), nullable=True)


class DeadLetterJob(TimestampMixin, Base):
    __tablename__ = "dead_letter_jobs"
    __table_args__ = get_table_args("dead_letter_jobs")

    id: Mapped[uuid.UUID] = mapped_column(get_uuid_type(), primary_key=True, default=uuid.uuid4)
    task_name: Mapped[str] = mapped_column(String(255))
    task_args: Mapped[dict] = mapped_column(get_json_type(), default=dict)
    task_kwargs: Mapped[dict] = mapped_column(get_json_type(), default=dict)
    error_message: Mapped[str] = mapped_column(Text)
    error_traceback: Mapped[str | None] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    entity_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class SystemSettings(Base):
    __tablename__ = "system_settings"
    __table_args__ = get_table_args("system_settings")

    id: Mapped[uuid.UUID] = mapped_column(get_uuid_type(), primary_key=True, default=uuid.uuid4)
    setting_key: Mapped[str] = mapped_column("key", String(255), unique=True)
    setting_value: Mapped[str] = mapped_column("value", Text)
    data_type: Mapped[str] = mapped_column("value_type", String(50), default="string")
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_secret: Mapped[bool] = mapped_column("is_encrypted", Boolean, default=False)
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow)


class LlmRequest(Base):
    # Telemetry table for every LLM call (cost / latency / error-rate analytics).
    # Note: this ORM model keeps a deliberately compact column set — it tracks
    # at the thread grain (`thread_id`) and uses `input_tokens`/`output_tokens` +
    # a boolean `success`. The richer reference DDL in database/schema/ records
    # the same data at message grain with `prompt_tokens`/`completion_tokens` and
    # a `status` enum. See docs/design/PHASE_3_DATABASE_ARCHITECTURE.md ("Schema
    # authority") for the mapping.
    __tablename__ = "llm_requests"
    __table_args__ = get_table_args("llm_requests")

    id: Mapped[uuid.UUID] = mapped_column(get_uuid_type(), primary_key=True, default=uuid.uuid4)
    thread_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("email_threads.id"))
    model: Mapped[str] = mapped_column(String(100))
    prompt_version: Mapped[str] = mapped_column(String(50))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float | None] = mapped_column(Numeric(10, 6), nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    success: Mapped[bool] = mapped_column(Boolean, default=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class ProcessingJob(TimestampMixin, Base):
    # Tracks in-flight async (Celery) jobs and ties them back to a domain entity,
    # so a stuck/failed job can be traced to the thread/account it was acting on.
    __tablename__ = "processing_jobs"
    __table_args__ = get_table_args("processing_jobs")

    id: Mapped[uuid.UUID] = mapped_column(get_uuid_type(), primary_key=True, default=uuid.uuid4)
    job_type: Mapped[str] = mapped_column(String(100))
    celery_task_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    entity_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(get_uuid_type(), nullable=True)
    status: Mapped[str] = mapped_column(String(50), default="QUEUED")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    worker_hostname: Mapped[str | None] = mapped_column(String(255), nullable=True)
    job_metadata: Mapped[dict] = mapped_column("metadata", get_json_type(), default=dict)
