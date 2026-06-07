"""
Repository for retry queue and dead-letter job management.

Handles persistence and querying of failed tasks that need retry or have
exceeded retry limits.
"""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import DeadLetterJob, RetryQueue


class RetryQueueRepository:
    """Manages retry queue operations."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add_to_retry_queue(
        self,
        task_name: str,
        task_args: dict,
        task_kwargs: dict,
        max_retries: int = 5,
        delay_seconds: int = 60,
        entity_type: str | None = None,
        entity_id: str | None = None,
    ) -> RetryQueue:
        """
        Add a failed task to the retry queue.

        Args:
            task_name: Name of the Celery task to retry.
            task_args: Task positional arguments.
            task_kwargs: Task keyword arguments.
            max_retries: Maximum retry attempts.
            delay_seconds: Delay before next retry attempt.
            entity_type: Type of entity this task operates on (e.g., 'thread', 'account').
            entity_id: ID of the entity.

        Returns:
            The created RetryQueue record.
        """
        next_retry_at = datetime.now(timezone.utc) + timedelta(seconds=delay_seconds)
        
        retry = RetryQueue(
            task_name=task_name,
            task_args=task_args,
            task_kwargs=task_kwargs,
            max_retries=max_retries,
            retry_count=0,
            next_retry_at=next_retry_at,
            status="PENDING",
            entity_type=entity_type,
            entity_id=entity_id,
        )
        self.session.add(retry)
        await self.session.flush()
        return retry

    async def get_due_for_retry(self, limit: int = 100) -> list[RetryQueue]:
        """
        Get all tasks that are due for retry (next_retry_at <= now).

        Args:
            limit: Maximum number of tasks to return.

        Returns:
            List of RetryQueue records.
        """
        result = await self.session.execute(
            select(RetryQueue)
            .where(
                RetryQueue.status == "PENDING",
                RetryQueue.next_retry_at <= datetime.now(timezone.utc),
            )
            .limit(limit)
        )
        return list(result.scalars().all())

    async def increment_retry_count(
        self,
        retry_id: UUID,
        error_message: str | None = None,
        delay_seconds: int = 120,
    ) -> RetryQueue:
        """
        Increment retry count and reschedule next attempt.

        Args:
            retry_id: RetryQueue record ID.
            error_message: Error message from the failed attempt.
            delay_seconds: Delay until next retry.

        Returns:
            Updated RetryQueue record.
        """
        retry = await self.session.get(RetryQueue, retry_id)
        if retry is None:
            raise ValueError(f"RetryQueue {retry_id} not found")

        retry.retry_count += 1
        retry.last_error = error_message
        
        if retry.retry_count >= retry.max_retries:
            retry.status = "EXHAUSTED"
        else:
            retry.next_retry_at = datetime.now(timezone.utc) + timedelta(seconds=delay_seconds)

        await self.session.flush()
        return retry

    async def move_to_dead_letter(
        self,
        retry_id: UUID,
        error_traceback: str | None = None,
    ) -> DeadLetterJob:
        """
        Move a retry queue entry to dead-letter queue.

        Args:
            retry_id: RetryQueue record ID.
            error_traceback: Full error traceback.

        Returns:
            The created DeadLetterJob record.
        """
        retry = await self.session.get(RetryQueue, retry_id)
        if retry is None:
            raise ValueError(f"RetryQueue {retry_id} not found")

        dlq = DeadLetterJob(
            task_name=retry.task_name,
            task_args=retry.task_args,
            task_kwargs=retry.task_kwargs,
            error_message=retry.last_error or "Max retries exhausted",
            error_traceback=error_traceback,
            retry_count=retry.retry_count,
            entity_type=retry.entity_type,
            entity_id=retry.entity_id,
        )
        self.session.add(dlq)
        await self.session.delete(retry)
        await self.session.flush()
        return dlq

    async def get_retry_count_by_entity(
        self,
        entity_type: str,
        entity_id: str,
    ) -> int:
        """Get count of pending retries for a specific entity."""
        result = await self.session.execute(
            select(func.count(RetryQueue.id)).where(
                RetryQueue.entity_type == entity_type,
                RetryQueue.entity_id == entity_id,
                RetryQueue.status == "PENDING",
            )
        )
        return int(result.scalar_one() or 0)


class DeadLetterJobRepository:
    """Manages dead-letter job operations."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_unresolved(self, limit: int = 100) -> list[DeadLetterJob]:
        """Get all unresolved dead-letter jobs."""
        result = await self.session.execute(
            select(DeadLetterJob)
            .where(DeadLetterJob.resolved_at.is_(None))
            .order_by(DeadLetterJob.created_at.asc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def resolve(
        self,
        dlq_id: UUID,
        resolution_notes: str,
    ) -> DeadLetterJob:
        """Mark a dead-letter job as resolved."""
        dlq = await self.session.get(DeadLetterJob, dlq_id)
        if dlq is None:
            raise ValueError(f"DeadLetterJob {dlq_id} not found")

        dlq.resolved_at = datetime.now(timezone.utc)
        dlq.resolution_notes = resolution_notes
        await self.session.flush()
        return dlq

    async def get_count_by_task_name(self) -> dict[str, int]:
        """Get count of unresolved dead-letter jobs grouped by task name."""
        result = await self.session.execute(
            select(
                DeadLetterJob.task_name,
                func.count(DeadLetterJob.id).label("count"),
            )
            .where(DeadLetterJob.resolved_at.is_(None))
            .group_by(DeadLetterJob.task_name)
        )
        return {row[0]: row[1] for row in result.all()}
