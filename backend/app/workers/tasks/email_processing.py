from __future__ import annotations

import asyncio
import logging
from uuid import UUID

from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models import EmailAccount, FollowupExecution, Message, EmailThread, Creator
from app.repositories.audit import AuditRepository
from app.repositories.threads import ThreadRepository
from app.services.external.gmail_service import GmailService
from app.services.core.orchestrator import ReplyOrchestrator
from app.services.utilities.encryption import EncryptionService
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="gmail.ingest_history", bind=True, max_retries=3)
def ingest_gmail_history_task(self, account_id: str, history_id: str) -> None:
    try:
        asyncio.run(_ingest_gmail_history(UUID(account_id), history_id))
    except Exception as exc:
        logger.error(f"ingest_gmail_history_task failed: {exc}")
        raise self.retry(exc=exc, countdown=60)


async def _ingest_gmail_history(account_id: UUID, history_id: str) -> None:
    """
    Ingest Gmail history for an account:
    1. Fetch messages from Gmail API history
    2. Create/update Message records in the database
    3. Detect inbound messages from creators
    4. Enqueue classification tasks for new inbound messages
    """
    async with SessionLocal() as session:
        account = await session.get(EmailAccount, account_id)
        if account is None:
            logger.warning(f"Account {account_id} not found")
            return

        settings = get_settings()
        encryption = EncryptionService(settings.encryption_key)
        gmail = GmailService(account, encryption)
        threads = ThreadRepository(session)

        try:
            # Fetch history records since last synced history_id
            start_history = account.watch_history_id or history_id
            history_response = gmail.list_history(str(start_history), max_results=100)

            messages_to_classify: list[UUID] = []

            # Process history records
            for history_record in history_response.get("history", []):
                for message_added in history_record.get("messagesAdded", []):
                    raw_message = gmail.get_message(message_added["message"]["id"])
                    parsed = gmail.parse_message(raw_message)

                    # Gmail threadId is an opaque hex string, NOT our UUID PK.
                    # Resolve the internal thread via (gmail_thread_id, account).
                    gmail_thread_id = raw_message.get("threadId")
                    thread = await threads.get_thread_by_gmail_id(gmail_thread_id, account_id)
                    if thread is None:
                        logger.debug(
                            f"Thread {gmail_thread_id} not found for account {account_id}, skipping message"
                        )
                        continue
                    thread_id = thread.id

                    # Check if this is an inbound message (from creator)
                    is_inbound = parsed.from_email != account.email

                    # Create or update Message record
                    msg_record = Message(
                        gmail_message_id=parsed.id,
                        thread_id=thread_id,
                        email_account_id=account_id,
                        direction="inbound" if is_inbound else "outbound",
                        from_email=parsed.from_email,
                        to_emails=parsed.to_emails,
                        cc_emails=parsed.cc_emails or [],
                        subject=parsed.subject,
                        body_text=parsed.body_text,
                        body_html=parsed.body_html,
                        snippet=parsed.snippet,
                        gmail_labels=parsed.labels,
                        sent_at=parsed.sent_at,
                        is_automated=False,
                        automation_stage=None,
                    )
                    session.add(msg_record)
                    await session.flush()
                    
                    # If inbound, mark for classification
                    if is_inbound:
                        messages_to_classify.append(thread_id)
                    
                    # Update thread metadata
                    if thread:
                        thread.last_message_at = parsed.sent_at
                        thread.message_count = (thread.message_count or 0) + 1
                        if not thread.subject and parsed.subject:
                            thread.subject = parsed.subject
            
            # Update account history tracking
            account.watch_history_id = int(history_response.get("historyId", history_id))
            
            await AuditRepository(session).create_audit_log(
                entity_type="email_account",
                entity_id=str(account_id),
                action="history_ingested",
                after_data={
                    "history_id": history_id,
                    "messages_ingested": len(history_response.get("history", [])),
                },
            )
            
            await session.commit()
            
            # Enqueue classification tasks for new inbound messages
            for thread_id in messages_to_classify:
                classify_thread_task.delay(str(thread_id))
                
        except Exception as exc:
            logger.error(f"Error ingesting history for account {account_id}: {exc}")
            await session.rollback()
            raise



@celery_app.task(name="workflow.classify_thread")
def classify_thread_task(thread_id: str) -> None:
    asyncio.run(_classify_thread(UUID(thread_id)))


async def _classify_thread(thread_id: UUID) -> None:
    settings = get_settings()
    async with SessionLocal() as session:
        orchestrator = ReplyOrchestrator(session, settings)
        await orchestrator.classify_latest_reply(thread_id)
        await session.commit()


@celery_app.task(name="followups.send_due")
def send_due_followups_task() -> None:
    asyncio.run(_send_due_followups())


async def _send_due_followups() -> None:
    from datetime import datetime, timezone
    
    async with SessionLocal() as session:
        # Find all pending follow-ups that are due (scheduled_at <= now)
        result = await session.execute(
            select(FollowupExecution).where(
                FollowupExecution.status.in_(["PENDING", "SCHEDULED"]),
                FollowupExecution.scheduled_at <= datetime.now(timezone.utc),
            )
        )
        rows = list(result.scalars().all())
        orchestrator = ReplyOrchestrator(session, get_settings())
        
        for row in rows:
            try:
                await orchestrator.send_followup(row.id)
            except Exception as exc:
                logger.error(f"Error sending followup {row.id}: {exc}")
                row.retry_count = (row.retry_count or 0) + 1
                if row.retry_count >= 3:
                    row.status = "FAILED"
                    row.error_message = str(exc)
                else:
                    row.status = "PENDING"
        
        await session.commit()


@celery_app.task(name="system.cleanup_stale_jobs")
def cleanup_stale_jobs_task() -> None:
    asyncio.run(_cleanup_stale_jobs())


async def _cleanup_stale_jobs() -> None:
    """
    Daily cleanup task:
    - Move stale retry queue items to dead letter queue
    - Archive old audit logs
    - Clean up old LLM request records
    """
    from datetime import datetime, timezone, timedelta
    
    try:
        async with SessionLocal() as session:
            from app.models import RetryQueue, DeadLetterJob, LlmRequest, AuditLog
            
            # Move stale retries (> 5 days old) to dead letter
            stale_cutoff = datetime.now(timezone.utc) - timedelta(days=5)
            result = await session.execute(
                select(RetryQueue).where(
                    RetryQueue.created_at < stale_cutoff,
                    RetryQueue.status == "PENDING",
                )
            )
            stale_retries = result.scalars().all()
            
            for retry in stale_retries:
                dlq = DeadLetterJob(
                    task_name=retry.task_name,
                    task_args=retry.task_args,
                    task_kwargs=retry.task_kwargs,
                    error_message=f"Stale retry after {retry.retry_count} attempts",
                    retry_count=retry.retry_count,
                    entity_type=retry.entity_type,
                    entity_id=retry.entity_id,
                )
                session.add(dlq)
                await session.delete(retry)
            
            # Clean up old LLM request records (keep 30 days)
            llm_cutoff = datetime.now(timezone.utc) - timedelta(days=30)
            await session.execute(
                __import__("sqlalchemy").delete(LlmRequest).where(
                    LlmRequest.created_at < llm_cutoff
                )
            )
            
            # Archive old audit logs (keep 90 days, summarize older ones)
            audit_cutoff = datetime.now(timezone.utc) - timedelta(days=90)
            await session.execute(
                __import__("sqlalchemy").delete(AuditLog).where(
                    AuditLog.created_at < audit_cutoff
                )
            )
            
            await session.commit()
            logger.info("Cleanup completed successfully")
            
    except Exception as exc:
        logger.error(f"Error in cleanup_stale_jobs: {exc}")
