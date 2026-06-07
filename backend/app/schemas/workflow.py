from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class GmailWebhookPayload(BaseModel):
    email_address: str = Field(alias="emailAddress")
    history_id: str = Field(alias="historyId")


class ThreadSummary(BaseModel):
    thread_id: str
    gmail_thread_id: str
    creator_email: str
    subject: str | None = None
    current_state: str | None = None
    last_message_at: datetime | None = None


class HealthResponse(BaseModel):
    status: str
    environment: str
