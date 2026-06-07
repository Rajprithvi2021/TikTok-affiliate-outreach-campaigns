from __future__ import annotations

import asyncio
import uuid

from app.services.core.intent_classifier import (
    ClassificationFlags,
    ContactInfo,
    IntentCategory,
    IntentClassificationResult,
)
from app.services.core.workflow_service import WorkflowAction, WorkflowService, WorkflowState


class FakeWorkflowRepo:
    def __init__(self) -> None:
        self.state: WorkflowState | None = None
        self.campaign_id = uuid.uuid4()

    async def get_current_state(self, thread_id: uuid.UUID) -> WorkflowState | None:
        del thread_id
        return self.state

    async def update_state(
        self,
        thread_id: uuid.UUID,
        new_state: WorkflowState,
        campaign_id: uuid.UUID | None = None,
        stop_reason: str | None = None,
        metadata: dict | None = None,
    ) -> None:
        del thread_id, campaign_id, stop_reason, metadata
        self.state = new_state

    async def get_campaign_id_for_thread(self, thread_id: uuid.UUID) -> uuid.UUID:
        del thread_id
        return self.campaign_id


class FakeAuditRepo:
    def __init__(self) -> None:
        self.events: list[dict] = []

    async def create_workflow_event(self, **kwargs) -> None:
        self.events.append(kwargs)


class FakeFollowupRepo:
    def __init__(self, sent_count: int = 0, max_stages: int = 2) -> None:
        self.sent_count = sent_count
        self.max_stages = max_stages
        self.cancelled = False

    async def count_sent_followups(self, thread_id: uuid.UUID) -> int:
        del thread_id
        return self.sent_count

    async def get_max_stages_for_thread(self, thread_id: uuid.UUID) -> int:
        del thread_id
        return self.max_stages

    async def cancel_pending_for_thread(self, thread_id: uuid.UUID, reason: str) -> int:
        del thread_id, reason
        self.cancelled = True
        return 1

    async def get_stage_template(self, campaign_id: uuid.UUID, stage_number: int):
        del campaign_id
        if stage_number > self.max_stages:
            return None

        class Template:
            id = uuid.uuid4()
            delay_hours = 0

        return Template()

    async def create_followup_execution(self, **kwargs):
        class Execution:
            id = uuid.uuid4()

        del kwargs
        return Execution()


def test_interested_reply_schedules_followup() -> None:
    service = WorkflowService(FakeWorkflowRepo(), FakeAuditRepo(), FakeFollowupRepo())
    result = IntentClassificationResult(
        primary_intent=IntentCategory.INTERESTED,
        confidence=0.95,
        reasoning="interested",
        contact_detected=ContactInfo(),
        flags=ClassificationFlags(is_positive_response=True),
    )
    action = asyncio.run(service.process_new_reply(uuid.uuid4(), result))
    assert action == WorkflowAction.SCHEDULE_FOLLOWUP


def test_reply_after_automation_escalates() -> None:
    service = WorkflowService(FakeWorkflowRepo(), FakeAuditRepo(), FakeFollowupRepo(sent_count=1))
    result = IntentClassificationResult(
        primary_intent=IntentCategory.INTERESTED,
        confidence=0.70,
        reasoning="needs human",
        contact_detected=ContactInfo(),
        flags=ClassificationFlags(is_positive_response=True),
        requires_human_review=True,
    )
    action = asyncio.run(service.process_new_reply(uuid.uuid4(), result))
    assert action == WorkflowAction.ESCALATE_TO_HUMAN


def test_contact_shared_reply_avoids_followup_and_escalates() -> None:
    service = WorkflowService(FakeWorkflowRepo(), FakeAuditRepo(), FakeFollowupRepo())
    result = IntentClassificationResult(
        primary_intent=IntentCategory.INTERESTED_CONTACT_SHARED,
        confidence=0.98,
        reasoning="Creator shared WhatsApp and address",
        contact_detected=ContactInfo(whatsapp="+919876543210", address="Flat 3B, Gurugram"),
        flags=ClassificationFlags(is_positive_response=True),
    )

    action = asyncio.run(service.process_new_reply(uuid.uuid4(), result))

    assert action == WorkflowAction.SAVE_CONTACTS_AND_ESCALATE


def test_email_only_reply_requires_human_review() -> None:
    service = WorkflowService(FakeWorkflowRepo(), FakeAuditRepo(), FakeFollowupRepo())
    result = IntentClassificationResult(
        primary_intent=IntentCategory.HUMAN_ESCALATION,
        confidence=0.97,
        reasoning="Creator prefers email only",
        contact_detected=ContactInfo(),
        flags=ClassificationFlags(wants_email_only=True),
        requires_human_review=True,
    )

    action = asyncio.run(service.process_new_reply(uuid.uuid4(), result))

    assert action == WorkflowAction.ESCALATE_TO_HUMAN
