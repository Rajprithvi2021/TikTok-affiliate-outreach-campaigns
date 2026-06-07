from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog, WorkflowEvent


class AuditRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_workflow_event(
        self,
        thread_id: UUID,
        event_type: str,
        from_state: str | None,
        to_state: str | None,
        metadata: dict,
        occurred_at: datetime | None = None,
    ) -> WorkflowEvent:
        event = WorkflowEvent(
            thread_id=thread_id,
            event_type=event_type,
            from_state=from_state,
            to_state=to_state,
            event_metadata=metadata,
            occurred_at=occurred_at or datetime.now(timezone.utc),
        )
        self.session.add(event)
        await self.session.flush()
        return event

    async def create_audit_log(
        self,
        entity_type: str,
        entity_id: str,
        action: str,
        after_data: dict | None = None,
        before_data: dict | None = None,
        actor_type: str | None = "system",
        actor_id: str | None = None,
    ) -> AuditLog:
        log = AuditLog(
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            old_values=before_data,
            new_values=after_data,
            actor=actor_type or "system",
            audit_metadata={"actor_id": actor_id} if actor_id else {},
        )
        self.session.add(log)
        await self.session.flush()
        return log
