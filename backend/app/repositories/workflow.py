from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import FollowupCampaign, WorkflowStateSnapshot
from app.services.core.workflow_service import WorkflowState


class WorkflowRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_current_state(self, thread_id: UUID) -> WorkflowState | None:
        result = await self.session.execute(
            select(WorkflowStateSnapshot).where(WorkflowStateSnapshot.thread_id == thread_id)
        )
        snapshot = result.scalar_one_or_none()
        if snapshot is None:
            return None
        return WorkflowState(snapshot.current_state)

    async def update_state(
        self,
        thread_id: UUID,
        new_state: WorkflowState,
        campaign_id: UUID | None = None,
        stop_reason: str | None = None,
        metadata: dict | None = None,
    ) -> WorkflowStateSnapshot:
        result = await self.session.execute(
            select(WorkflowStateSnapshot).where(WorkflowStateSnapshot.thread_id == thread_id)
        )
        snapshot = result.scalar_one_or_none()
        now = datetime.now(timezone.utc)
        if snapshot is None:
            snapshot = WorkflowStateSnapshot(
                thread_id=thread_id,
                current_state=new_state.value,
                previous_state=None,
                state_entered_at=now,
                campaign_id=campaign_id,
                stop_reason=stop_reason,
                state_metadata=metadata or {},
            )
            self.session.add(snapshot)
        else:
            snapshot.previous_state = snapshot.current_state
            snapshot.current_state = new_state.value
            snapshot.state_entered_at = now
            if campaign_id is not None:
                snapshot.campaign_id = campaign_id
            if stop_reason is not None:
                snapshot.stop_reason = stop_reason
            if metadata is not None:
                snapshot.state_metadata = metadata
        await self.session.flush()
        return snapshot

    async def get_campaign_id_for_thread(self, thread_id: UUID) -> UUID:
        # Prefer the campaign already bound to this thread's workflow state, so a
        # thread keeps using the campaign it was enrolled in even when several
        # active campaigns exist. Fall back to the oldest active campaign only
        # when the thread has no campaign recorded yet.
        bound = await self.session.execute(
            select(WorkflowStateSnapshot.campaign_id).where(
                WorkflowStateSnapshot.thread_id == thread_id,
                WorkflowStateSnapshot.campaign_id.is_not(None),
            )
        )
        bound_id = bound.scalar_one_or_none()
        if bound_id is not None:
            return bound_id

        result = await self.session.execute(
            select(FollowupCampaign.id)
            .where(FollowupCampaign.is_active.is_(True))
            .order_by(FollowupCampaign.created_at.asc())
            .limit(1)
        )
        campaign_id = result.scalar_one_or_none()
        if campaign_id is None:
            raise ValueError("No active follow-up campaign configured")
        return campaign_id
