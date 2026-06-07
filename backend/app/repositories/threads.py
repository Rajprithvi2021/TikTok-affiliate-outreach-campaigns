from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Creator, EmailAccount, EmailThread, FollowupCampaign, Message


class ThreadRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_account_by_email(self, email: str) -> EmailAccount | None:
        result = await self.session.execute(
            select(EmailAccount).where(EmailAccount.email == email)
        )
        return result.scalar_one_or_none()

    async def get_account_by_id(self, account_id: UUID) -> EmailAccount | None:
        result = await self.session.execute(
            select(EmailAccount).where(EmailAccount.id == account_id)
        )
        return result.scalar_one_or_none()

    async def get_thread(self, thread_id: UUID) -> EmailThread | None:
        result = await self.session.execute(select(EmailThread).where(EmailThread.id == thread_id))
        return result.scalar_one_or_none()

    async def get_thread_by_gmail_id(
        self, gmail_thread_id: str, email_account_id: UUID
    ) -> EmailThread | None:
        """Resolve our internal thread from Gmail's opaque threadId.

        Gmail thread IDs are hex strings, not UUIDs, so they can never be used
        as our primary key directly — they are looked up against the
        (gmail_thread_id, email_account_id) unique pair.
        """
        result = await self.session.execute(
            select(EmailThread).where(
                EmailThread.gmail_thread_id == gmail_thread_id,
                EmailThread.email_account_id == email_account_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_message(self, message_id: UUID) -> Message | None:
        result = await self.session.execute(select(Message).where(Message.id == message_id))
        return result.scalar_one_or_none()

    async def get_latest_inbound_message(self, thread_id: UUID) -> Message | None:
        result = await self.session.execute(
            select(Message)
            .where(Message.thread_id == thread_id, Message.direction == "inbound")
            .order_by(Message.sent_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def get_thread_history(self, thread_id: UUID, limit: int = 5) -> list[str]:
        result = await self.session.execute(
            select(Message.body_text)
            .where(Message.thread_id == thread_id)
            .order_by(Message.sent_at.desc())
            .limit(limit)
        )
        return [row for row in result.scalars().all() if row]

    async def get_campaign_id_for_thread(self, thread_id: UUID) -> UUID:
        result = await self.session.execute(
            select(FollowupCampaign.id)
            .where(FollowupCampaign.is_active.is_(True))
            .order_by(FollowupCampaign.created_at.asc())
            .limit(1)
        )
        campaign_id = result.scalar_one_or_none()
        if campaign_id is None:
            raise ValueError("No active follow-up campaign found")
        return campaign_id

    async def mark_thread_read_state(self, thread_id: UUID, is_read: bool) -> None:
        thread = await self.get_thread(thread_id)
        if thread is None:
            raise ValueError(f"Thread {thread_id} not found")
        thread.is_read = is_read
        await self.session.flush()

    async def get_creator(self, creator_id: UUID) -> Creator | None:
        result = await self.session.execute(select(Creator).where(Creator.id == creator_id))
        return result.scalar_one_or_none()
