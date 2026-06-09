from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import FollowupCampaign, FollowupExecution, FollowupStage


class FollowupRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def count_sent_followups(self, thread_id: UUID) -> int:
        result = await self.session.execute(
            select(func.count(FollowupExecution.id)).where(
                FollowupExecution.thread_id == thread_id,
                FollowupExecution.status == "SENT",
            )
        )
        return int(result.scalar_one())

    async def get_max_stages_for_thread(self, thread_id: UUID) -> int:
        del thread_id
        result = await self.session.execute(
            select(func.max(FollowupStage.stage_number))
            .join(FollowupCampaign, FollowupCampaign.id == FollowupStage.campaign_id)
            .where(FollowupCampaign.is_active.is_(True), FollowupStage.is_active.is_(True))
        )
        value = result.scalar_one_or_none()
        return int(value or 0)

    async def get_stage_template(self, campaign_id: UUID, stage_number: int) -> FollowupStage | None:
        result = await self.session.execute(
            select(FollowupStage).where(
                FollowupStage.campaign_id == campaign_id,
                FollowupStage.stage_number == stage_number,
                FollowupStage.is_active.is_(True),
            )
        )
        return result.scalar_one_or_none()

    async def create_followup_execution(
        self,
        thread_id: UUID,
        campaign_id: UUID,
        stage_number: int,
        template_id: UUID,
        delay_hours: int,
    ) -> FollowupExecution:
        execution = FollowupExecution(
            thread_id=thread_id,
            campaign_id=campaign_id,
            stage_id=template_id,
            stage_number=stage_number,
            scheduled_at=datetime.now(timezone.utc) + timedelta(hours=delay_hours),
            status="PENDING",
            # Deterministic per (thread, stage): the UNIQUE constraint blocks a
            # duplicate stage from ever being scheduled for the same thread, and
            # the send path treats it as the dedupe key on retry.
            idempotency_key=f"followup:{thread_id}:{stage_number}",
        )
        self.session.add(execution)
        await self.session.flush()
        return execution

    async def cancel_pending_for_thread(self, thread_id: UUID, reason: str) -> int:
        result = await self.session.execute(
            select(FollowupExecution).where(
                FollowupExecution.thread_id == thread_id,
                FollowupExecution.status.in_(["PENDING", "SCHEDULED"]),
            )
        )
        rows = list(result.scalars().all())
        for row in rows:
            row.status = "CANCELLED"
            row.error_message = reason
        await self.session.flush()
        return len(rows)
