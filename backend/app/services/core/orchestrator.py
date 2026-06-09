from __future__ import annotations

import logging
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models import CreatorContact, IntentClassification
from app.repositories.audit import AuditRepository
from app.repositories.followups import FollowupRepository
from app.repositories.threads import ThreadRepository
from app.repositories.workflow import WorkflowRepository
from app.services.utilities.encryption import EncryptionService
from app.services.external.gmail_service import GmailService
from app.services.core.intent_classifier import IntentClassifier
from app.services.core.workflow_service import (
    WorkflowAction,
    WorkflowEventType,
    WorkflowService,
    WorkflowState,
)

logger = logging.getLogger(__name__)


class ReplyOrchestrator:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.threads = ThreadRepository(session)
        self.audit = AuditRepository(session)
        self.followups = FollowupRepository(session)
        self.workflow_repo = WorkflowRepository(session)
        self.workflow = WorkflowService(self.workflow_repo, self.audit, self.followups)
        self.classifier = IntentClassifier(
            openai_api_key=settings.openai_api_key,
            model=settings.openai_model,
        )
        self.encryption = EncryptionService(settings.encryption_key)

    async def classify_latest_reply(self, thread_id: UUID) -> WorkflowAction:
        thread = await self.threads.get_thread(thread_id)
        if thread is None:
            raise ValueError(f"Thread {thread_id} not found")

        latest = await self.threads.get_latest_inbound_message(thread_id)
        if latest is None:
            raise ValueError(f"No inbound message found for thread {thread_id}")

        history = await self.threads.get_thread_history(thread_id)
        sent_followups = await self.followups.count_sent_followups(thread_id)
        result = self.classifier.classify(
            email_body=latest.body_text or latest.snippet or "",
            email_subject=latest.subject or thread.subject or "",
            thread_history=list(reversed(history)),
        )
        if sent_followups > 0 or result.flags.wants_email_only:
            result.primary_intent = result.primary_intent.HUMAN_ESCALATION
            result.requires_human_review = True
            result.reasoning = (
                "Creator replied after automation or requested email-only communication; "
                "thread requires human review."
            )

        record = IntentClassification(
            message_id=latest.id,
            thread_id=thread_id,
            primary_intent=result.primary_intent.value,
            secondary_intents=result.secondary_intents,
            confidence=result.confidence,
            whatsapp_detected=bool(result.contact_detected.whatsapp),
            address_detected=bool(result.contact_detected.address),
            phone_detected=bool(result.contact_detected.phone),
            extracted_whatsapp=result.contact_detected.whatsapp,
            extracted_address=result.contact_detected.address,
            extracted_phone=result.contact_detected.phone,
            llm_model=self.settings.openai_model,
            prompt_version=result.prompt_version,
            raw_llm_response=result.raw_response,
            requires_human_review=result.requires_human_review,
        )
        self.session.add(record)
        await self.session.flush()

        if result.contact_detected.whatsapp:
            await self._upsert_contact(thread.creator_id, "whatsapp", result.contact_detected.whatsapp, result.confidence)
        if result.contact_detected.phone:
            await self._upsert_contact(thread.creator_id, "phone", result.contact_detected.phone, result.confidence)
        if result.contact_detected.address:
            await self._upsert_contact(thread.creator_id, "address", result.contact_detected.address, result.confidence)

        action = await self.workflow.process_new_reply(thread_id, result)
        if action == WorkflowAction.ESCALATE_TO_HUMAN:
            # Stop condition: a human is taking over, so cancel any pending
            # follow-ups (e.g. the Stage-2 nudge scheduled after Stage 1) and
            # flip the thread to unread so an agent picks it up.
            await self.followups.cancel_pending_for_thread(
                thread_id, reason="Escalated to human; automated follow-ups stopped"
            )
            account = await self.threads.get_account_by_id(thread.email_account_id)
            if account is not None:
                gmail = GmailService(account=account, encryption_service=self.encryption)
                gmail.mark_as_unread(thread.gmail_thread_id)
            await self.threads.mark_thread_read_state(thread.id, False)
        await self.audit.create_audit_log(
            entity_type="thread",
            entity_id=str(thread_id),
            action="reply_classified",
            after_data={
                "intent": result.primary_intent.value,
                "confidence": result.confidence,
                "action": action.value,
            },
        )
        return action

    async def _upsert_contact(
        self,
        creator_id: UUID,
        contact_type: str,
        plaintext: str,
        confidence: float,
    ) -> None:
        record = CreatorContact(
            creator_id=creator_id,
            contact_type=contact_type,
            contact_value=self.encryption.encrypt(plaintext),
            contact_value_hash=self.encryption.hash_value(plaintext),
            detected_by="llm",
            confidence=confidence,
            raw_extracted_text=plaintext,
        )
        self.session.add(record)
        await self.session.flush()

    async def send_followup(self, execution_id: UUID) -> None:
        from datetime import datetime, timezone
        from sqlalchemy import select

        from app.models import FollowupExecution, FollowupStage, Message

        result = await self.session.execute(
            select(FollowupExecution).where(FollowupExecution.id == execution_id)
        )
        execution = result.scalar_one()

        # Idempotency guard: if this execution has already been sent (e.g. the
        # Celery task is retried after a transient failure that happened *after*
        # the Gmail send), do not send a second copy to the creator.
        if execution.status == "SENT":
            logger.info(
                "followup_already_sent_skipping",
                extra={"execution_id": str(execution.id), "idempotency_key": execution.idempotency_key},
            )
            return

        thread = await self.threads.get_thread(execution.thread_id)
        if thread is None:
            raise ValueError("Thread not found for follow-up execution")
        creator = await self.threads.get_creator(thread.creator_id)
        account = await self.threads.get_account_by_id(thread.email_account_id)
        stage = await self.session.get(FollowupStage, execution.stage_id)
        if creator is None or account is None or stage is None:
            raise ValueError("Missing related follow-up entities")

        gmail = GmailService(account=account, encryption_service=self.encryption)
        subject = (stage.subject_template or thread.subject or "").replace("{{creator_name}}", creator.name or creator.email)
        body = (stage.body_template or "").replace("{{creator_name}}", creator.name or creator.email)
        sent_message_id = gmail.send_reply(
            thread_id=thread.gmail_thread_id,
            to_email=creator.email,
            subject=subject,
            body=body,
            in_reply_to=thread.gmail_thread_id,
        )
        gmail.mark_as_read(thread.gmail_thread_id)
        await self.threads.mark_thread_read_state(thread.id, True)

        now = datetime.now(timezone.utc)
        # Persist the outbound follow-up as a Message and link it to the execution,
        # so a stage execution is traceable to the exact email that went out.
        outbound = Message(
            gmail_message_id=sent_message_id or f"local-{execution.id}",
            thread_id=thread.id,
            email_account_id=account.id,
            direction="outbound",
            from_email=account.email,
            to_emails=[creator.email],
            subject=subject,
            body_text=body,
            sent_at=now,
            is_automated=True,
            automation_stage=execution.stage_number,
        )
        self.session.add(outbound)
        await self.session.flush()

        execution.status = "SENT"
        execution.sent_at = now
        execution.message_id = outbound.id
        if not execution.idempotency_key:
            execution.idempotency_key = f"followup:{thread.id}:{execution.stage_number}"

        # Advance the workflow state to FOLLOWUP_SENT so the FSM stays in sync
        # with reality (previously the snapshot was left at FOLLOWUP_SCHEDULED).
        await self.workflow_repo.update_state(thread.id, WorkflowState.FOLLOWUP_SENT)
        await self.audit.create_workflow_event(
            thread_id=thread.id,
            event_type=WorkflowEventType.FOLLOWUP_SENT.value,
            from_state=WorkflowState.FOLLOWUP_SCHEDULED.value,
            to_state=WorkflowState.FOLLOWUP_SENT.value,
            metadata={"execution_id": str(execution.id), "stage_number": execution.stage_number},
        )
        await self.audit.create_audit_log(
            entity_type="followup_execution",
            entity_id=str(execution.id),
            action="followup_sent",
            after_data={"thread_id": str(thread.id), "stage_number": execution.stage_number},
        )
        await self.session.flush()

        # Chain the next stage (e.g. schedule the Stage-2 nudge once Stage 1 has
        # been sent). schedule_followup() is a no-op when no further stage
        # template exists, which naturally enforces the max-stage cap. A failure
        # here must not undo the send that already happened, so it is isolated.
        try:
            await self.workflow.schedule_followup(thread.id, execution.campaign_id)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning(
                "followup_chain_schedule_failed",
                extra={"thread_id": str(thread.id), "error": str(exc)},
            )
