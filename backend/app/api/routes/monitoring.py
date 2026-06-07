"""
Monitoring and observability routes.

Exposes system health, queue status, and performance metrics.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from app.repositories.retry_queue import RetryQueueRepository, DeadLetterJobRepository
from app.repositories.llm_requests import LlmRequestRepository

router = APIRouter(prefix="/api/v1/monitoring", tags=["monitoring"])


@router.get("/health")
async def health_check() -> dict:
    """Simple health check endpoint."""
    return {
        "status": "healthy",
        "service": "tiktok-affiliate-automation",
        "version": "1.0.0",
    }


@router.get("/system/metrics")
async def get_system_metrics(session: AsyncSession = Depends(get_session)) -> dict:
    """
    Get system-wide metrics including queue status and LLM stats.
    
    Returns:
        Dictionary with retry queue status, dead-letter queue stats, and LLM metrics.
    """
    retry_repo = RetryQueueRepository(session)
    dlq_repo = DeadLetterJobRepository(session)
    llm_repo = LlmRequestRepository(session)

    # Get retry queue metrics
    pending_retries = await session.execute(
        __import__("sqlalchemy").select(
            __import__("sqlalchemy").func.count(
                __import__("app.models", fromlist=["RetryQueue"]).RetryQueue.id
            )
        ).where(
            __import__("app.models", fromlist=["RetryQueue"]).RetryQueue.status == "PENDING"
        )
    )
    pending_count = pending_retries.scalar() or 0

    # Get dead-letter queue count by task
    dlq_by_task = await dlq_repo.get_count_by_task_name()
    dlq_total = sum(dlq_by_task.values())

    # Get LLM stats
    llm_stats = await llm_repo.get_stats_by_model()
    llm_cost_24h_result = await session.execute(
        __import__("sqlalchemy").select(
            __import__("sqlalchemy").func.sum(
                __import__("app.models", fromlist=["LlmRequest"]).LlmRequest.cost_usd
            )
        ).where(
            __import__("app.models", fromlist=["LlmRequest"]).LlmRequest.created_at
            >= __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
            - __import__("datetime").timedelta(hours=24)
        )
    )
    llm_cost_24h = float(llm_cost_24h_result.scalar() or 0)

    return {
        "retry_queue": {
            "pending": pending_count,
            "dlq_total": dlq_total,
            "dlq_by_task": dlq_by_task,
        },
        "llm": {
            "stats_by_model": llm_stats,
            "cost_24h_usd": llm_cost_24h,
        },
    }


@router.get("/retry-queue/pending")
async def get_pending_retries(
    limit: int = 50,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Get pending retry queue entries."""
    retry_repo = RetryQueueRepository(session)
    retries = await retry_repo.get_due_for_retry(limit=limit)
    
    return {
        "count": len(retries),
        "items": [
            {
                "id": str(r.id),
                "task_name": r.task_name,
                "retry_count": r.retry_count,
                "max_retries": r.max_retries,
                "next_retry_at": r.next_retry_at.isoformat(),
                "entity_type": r.entity_type,
                "entity_id": r.entity_id,
                "last_error": r.last_error,
            }
            for r in retries
        ],
    }


@router.get("/dead-letter-queue/unresolved")
async def get_unresolved_dlq(
    limit: int = 50,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Get unresolved dead-letter queue entries."""
    dlq_repo = DeadLetterJobRepository(session)
    dlq_items = await dlq_repo.get_unresolved(limit=limit)
    
    return {
        "count": len(dlq_items),
        "items": [
            {
                "id": str(d.id),
                "task_name": d.task_name,
                "error_message": d.error_message[:200],  # Truncate
                "retry_count": d.retry_count,
                "entity_type": d.entity_type,
                "entity_id": d.entity_id,
                "created_at": d.created_at.isoformat(),
            }
            for d in dlq_items
        ],
    }


@router.get("/llm/cost-summary")
async def get_llm_cost_summary(
    days: int = 30,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Get LLM cost summary for the last N days."""
    llm_repo = LlmRequestRepository(session)
    return await llm_repo.get_cost_summary(days=days)


@router.get("/llm/error-rate")
async def get_llm_error_rate(
    hours: int = 24,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Get LLM error rate for the last N hours."""
    llm_repo = LlmRequestRepository(session)
    error_rate = await llm_repo.get_error_rate(hours=hours)
    
    return {
        "hours": hours,
        "error_rate": error_rate,
        "error_percentage": round(error_rate * 100, 2),
    }
