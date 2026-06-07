from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from app.models import Creator, EmailThread, WorkflowStateSnapshot
from app.schemas.workflow import ThreadSummary
from app.services.core.orchestrator import ReplyOrchestrator
from app.core.config import get_settings

router = APIRouter(prefix="/api/v1/threads", tags=["threads"])


@router.get("", response_model=list[ThreadSummary])
async def list_threads(session: AsyncSession = Depends(get_session)) -> list[ThreadSummary]:
    result = await session.execute(
        select(EmailThread, Creator, WorkflowStateSnapshot)
        .join(Creator, Creator.id == EmailThread.creator_id)
        .outerjoin(WorkflowStateSnapshot, WorkflowStateSnapshot.thread_id == EmailThread.id)
        .order_by(EmailThread.last_message_at.desc())
    )
    rows = []
    for thread, creator, workflow in result.all():
        rows.append(
            ThreadSummary(
                thread_id=str(thread.id),
                gmail_thread_id=thread.gmail_thread_id,
                creator_email=creator.email,
                subject=thread.subject,
                current_state=workflow.current_state if workflow else None,
                last_message_at=thread.last_message_at,
            )
        )
    return rows


@router.post("/{thread_id}/classify")
async def classify_thread(thread_id: str, session: AsyncSession = Depends(get_session)) -> dict:
    orchestrator = ReplyOrchestrator(session, get_settings())
    try:
        action = await orchestrator.classify_latest_reply(thread_id=UUID(thread_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    await session.commit()
    return {"thread_id": thread_id, "action": action.value}
