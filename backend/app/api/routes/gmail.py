from __future__ import annotations

import base64
import json

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_app_settings, get_session
from app.core.config import Settings
from app.repositories.audit import AuditRepository
from app.repositories.threads import ThreadRepository
from app.schemas.workflow import GmailWebhookPayload
from app.workers.tasks import ingest_gmail_history_task

router = APIRouter(prefix="/api/v1/gmail", tags=["gmail"])


@router.post("/webhook", status_code=status.HTTP_202_ACCEPTED)
async def gmail_webhook(
    payload: dict,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_app_settings),
    x_goog_resource_state: str | None = Header(default=None),
) -> Response:
    del settings
    message = payload.get("message")
    if not message or "data" not in message:
        raise HTTPException(status_code=400, detail="Invalid Pub/Sub message")

    decoded = base64.b64decode(message["data"]).decode("utf-8")
    event = GmailWebhookPayload.model_validate(json.loads(decoded))
    account = await ThreadRepository(session).get_account_by_email(event.email_address)
    if account is None:
        raise HTTPException(status_code=404, detail="Email account not found")

    await AuditRepository(session).create_audit_log(
        entity_type="email_account",
        entity_id=str(account.id),
        action="gmail_watch_event_received",
        after_data={"history_id": event.history_id, "resource_state": x_goog_resource_state},
    )
    await session.commit()
    background_tasks.add_task(ingest_gmail_history_task.delay, str(account.id), event.history_id)
    return Response(status_code=status.HTTP_202_ACCEPTED)
