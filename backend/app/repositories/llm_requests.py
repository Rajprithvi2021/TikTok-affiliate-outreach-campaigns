"""
Repository for LLM request tracking and analytics.

Tracks all OpenAI API calls for cost analysis, performance monitoring, and debugging.
"""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
from typing import Optional
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import LlmRequest


class LlmRequestRepository:
    """Manages LLM request tracking."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_request(
        self,
        thread_id: UUID,
        model: str,
        prompt_version: str,
        input_tokens: int = 0,
        output_tokens: int = 0,
        latency_ms: int | None = None,
        cost_usd: float | None = None,
        success: bool = True,
        error_message: str | None = None,
    ) -> LlmRequest:
        """
        Record an LLM request.

        Args:
            thread_id: The email thread UUID.
            model: Model name (e.g., 'gpt-4o-mini').
            prompt_version: Version of the classification prompt.
            input_tokens: Tokens in the prompt.
            output_tokens: Tokens in the completion.
            latency_ms: Response time in milliseconds.
            cost_usd: Cost of the request in USD.
            success: Whether the request succeeded.
            error_message: Error message if failed.

        Returns:
            The created LlmRequest record.
        """
        record = LlmRequest(
            thread_id=thread_id,
            model=model,
            prompt_version=prompt_version,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
            cost_usd=cost_usd,
            success=success,
            error_message=error_message,
        )
        self.session.add(record)
        await self.session.flush()
        return record

    async def get_stats_by_model(self) -> dict:
        """Get aggregate statistics grouped by model."""
        result = await self.session.execute(
            select(
                LlmRequest.model,
                func.count(LlmRequest.id).label("request_count"),
                func.avg(LlmRequest.input_tokens).label("avg_input_tokens"),
                func.avg(LlmRequest.output_tokens).label("avg_output_tokens"),
                func.avg(LlmRequest.latency_ms).label("avg_latency_ms"),
                func.sum(LlmRequest.cost_usd).label("total_cost_usd"),
                func.avg(LlmRequest.cost_usd).label("avg_cost_usd"),
                func.sum(
                    func.cast(
                        LlmRequest.success,
                        __import__("sqlalchemy").Integer,
                    )
                ).label("success_count"),
            )
            .group_by(LlmRequest.model)
        )
        
        stats = {}
        for row in result.all():
            stats[row[0]] = {
                "request_count": row[1],
                "avg_input_tokens": float(row[2] or 0),
                "avg_output_tokens": float(row[3] or 0),
                "avg_latency_ms": float(row[4] or 0),
                "total_cost_usd": float(row[5] or 0),
                "avg_cost_usd": float(row[6] or 0),
                "success_count": row[7] or 0,
                "error_count": row[1] - (row[7] or 0),
            }
        return stats

    async def get_cost_estimate_daily(self) -> dict:
        """Get daily cost estimates for the last 30 days."""
        cutoff = datetime.now(timezone.utc) - timedelta(days=30)
        
        result = await self.session.execute(
            select(
                func.date(LlmRequest.created_at).label("date"),
                func.sum(LlmRequest.cost_usd).label("total_cost"),
                func.count(LlmRequest.id).label("request_count"),
            )
            .where(LlmRequest.created_at >= cutoff)
            .group_by(func.date(LlmRequest.created_at))
            .order_by(func.date(LlmRequest.created_at).desc())
        )
        
        return {str(row[0]): {"cost": float(row[1] or 0), "requests": row[2]} for row in result.all()}

    async def get_by_thread(self, thread_id: UUID) -> list[LlmRequest]:
        """Get all LLM requests for a thread."""
        result = await self.session.execute(
            select(LlmRequest)
            .where(LlmRequest.thread_id == thread_id)
            .order_by(LlmRequest.created_at.desc())
        )
        return list(result.scalars().all())

    async def get_error_rate(self, hours: int = 24) -> float:
        """Get error rate for requests in the last N hours."""
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        
        result = await self.session.execute(
            select(
                func.count(LlmRequest.id).label("total"),
                func.sum(
                    func.cast(
                        ~LlmRequest.success,
                        __import__("sqlalchemy").Integer,
                    )
                ).label("errors"),
            ).where(LlmRequest.created_at >= cutoff)
        )
        
        total, errors = result.one()
        if total == 0:
            return 0.0
        return float((errors or 0) / total)

    async def get_cost_summary(self, days: int = 30) -> dict:
        """Get cost summary for the last N days."""
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        
        result = await self.session.execute(
            select(
                func.sum(LlmRequest.cost_usd).label("total_cost"),
                func.count(LlmRequest.id).label("total_requests"),
                func.count(
                    __import__("sqlalchemy").case(
                        (LlmRequest.success.is_(False), 1),
                    )
                ).label("failed_requests"),
            ).where(LlmRequest.created_at >= cutoff)
        )
        
        total_cost, total_requests, failed_requests = result.one()
        return {
            "total_cost_usd": float(total_cost or 0),
            "total_requests": total_requests or 0,
            "successful_requests": (total_requests or 0) - (failed_requests or 0),
            "failed_requests": failed_requests or 0,
            "avg_cost_per_request": float((total_cost or 0) / (total_requests or 1)),
            "success_rate": float(
                ((total_requests or 1) - (failed_requests or 0)) / (total_requests or 1)
            ),
        }
