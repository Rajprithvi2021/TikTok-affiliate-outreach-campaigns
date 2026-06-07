"""
Workflow state machine service.

Manages the lifecycle of outreach threads through a set of well-defined states
with explicit transition rules.  All state changes are persisted to a
workflow_events audit trail.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional

import structlog

from app.services.core.intent_classifier import IntentCategory, IntentClassificationResult

logger = structlog.get_logger(__name__)


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class WorkflowState(str, Enum):
    """All possible states a thread workflow can be in."""
    OUTREACH_SENT = "OUTREACH_SENT"
    AWAITING_REPLY = "AWAITING_REPLY"
    REPLY_RECEIVED = "REPLY_RECEIVED"
    CLASSIFYING = "CLASSIFYING"
    FOLLOWUP_SCHEDULED = "FOLLOWUP_SCHEDULED"
    FOLLOWUP_SENT = "FOLLOWUP_SENT"
    INTERESTED = "INTERESTED"
    CONTACT_SHARED = "CONTACT_SHARED"
    ESCALATED = "ESCALATED"
    CLOSED_NOT_INTERESTED = "CLOSED_NOT_INTERESTED"
    CLOSED_OPT_OUT = "CLOSED_OPT_OUT"
    CLOSED_COMPLETED = "CLOSED_COMPLETED"
    CLOSED_STALE = "CLOSED_STALE"
    ERROR = "ERROR"


class WorkflowEventType(str, Enum):
    REPLY_RECEIVED = "REPLY_RECEIVED"
    CLASSIFICATION_COMPLETE = "CLASSIFICATION_COMPLETE"
    FOLLOWUP_SCHEDULED = "FOLLOWUP_SCHEDULED"
    FOLLOWUP_SENT = "FOLLOWUP_SENT"
    ESCALATION_CREATED = "ESCALATION_CREATED"
    STOP_CONDITION_MET = "STOP_CONDITION_MET"
    MANUAL_CLOSE = "MANUAL_CLOSE"
    MANUAL_ESCALATE = "MANUAL_ESCALATE"
    STALE_TIMEOUT = "STALE_TIMEOUT"
    ERROR_OCCURRED = "ERROR_OCCURRED"


class StopCondition(str, Enum):
    NOT_INTERESTED = "NOT_INTERESTED"
    OPT_OUT = "OPT_OUT"
    CONTACT_SHARED = "CONTACT_SHARED"
    MAX_FOLLOWUPS_REACHED = "MAX_FOLLOWUPS_REACHED"
    STALE = "STALE"
    MANUAL = "MANUAL"


class WorkflowAction(str, Enum):
    SCHEDULE_FOLLOWUP = "SCHEDULE_FOLLOWUP"
    CLOSE_WORKFLOW = "CLOSE_WORKFLOW"
    ESCALATE_TO_HUMAN = "ESCALATE_TO_HUMAN"
    SAVE_CONTACTS_AND_ESCALATE = "SAVE_CONTACTS_AND_ESCALATE"
    NO_ACTION = "NO_ACTION"


# ---------------------------------------------------------------------------
# Valid state transitions
# ---------------------------------------------------------------------------

VALID_TRANSITIONS: Dict[WorkflowState, List[WorkflowState]] = {
    WorkflowState.OUTREACH_SENT: [
        WorkflowState.AWAITING_REPLY,
        WorkflowState.FOLLOWUP_SCHEDULED,
        WorkflowState.CLOSED_STALE,
    ],
    WorkflowState.AWAITING_REPLY: [
        WorkflowState.REPLY_RECEIVED,
        WorkflowState.FOLLOWUP_SCHEDULED,
        WorkflowState.CLOSED_STALE,
    ],
    WorkflowState.REPLY_RECEIVED: [
        WorkflowState.CLASSIFYING,
    ],
    WorkflowState.CLASSIFYING: [
        WorkflowState.INTERESTED,
        WorkflowState.FOLLOWUP_SCHEDULED,
        WorkflowState.CONTACT_SHARED,
        WorkflowState.ESCALATED,
        WorkflowState.CLOSED_NOT_INTERESTED,
        WorkflowState.CLOSED_OPT_OUT,
        WorkflowState.ERROR,
    ],
    WorkflowState.INTERESTED: [
        WorkflowState.FOLLOWUP_SCHEDULED,
        WorkflowState.ESCALATED,
        WorkflowState.CLOSED_COMPLETED,
        WorkflowState.CLOSED_NOT_INTERESTED,
    ],
    WorkflowState.FOLLOWUP_SCHEDULED: [
        WorkflowState.FOLLOWUP_SENT,
        WorkflowState.REPLY_RECEIVED,
        WorkflowState.CLOSED_STALE,
    ],
    WorkflowState.FOLLOWUP_SENT: [
        WorkflowState.AWAITING_REPLY,
        WorkflowState.REPLY_RECEIVED,
        WorkflowState.FOLLOWUP_SCHEDULED,
        WorkflowState.CLOSED_STALE,
    ],
    WorkflowState.CONTACT_SHARED: [
        WorkflowState.ESCALATED,
        WorkflowState.CLOSED_COMPLETED,
    ],
    WorkflowState.ESCALATED: [
        WorkflowState.CLOSED_COMPLETED,
        WorkflowState.CLOSED_NOT_INTERESTED,
        WorkflowState.INTERESTED,
    ],
    WorkflowState.ERROR: [
        WorkflowState.AWAITING_REPLY,
        WorkflowState.CLASSIFYING,
        WorkflowState.CLOSED_STALE,
    ],
    # Terminal states — no outgoing transitions
    WorkflowState.CLOSED_NOT_INTERESTED: [],
    WorkflowState.CLOSED_OPT_OUT: [],
    WorkflowState.CLOSED_COMPLETED: [],
    WorkflowState.CLOSED_STALE: [],
}


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class InvalidTransitionError(Exception):
    """Raised when an attempted state transition is not in VALID_TRANSITIONS."""

    def __init__(self, from_state: WorkflowState, to_state: WorkflowState) -> None:
        super().__init__(
            f"Invalid workflow transition: {from_state.value} → {to_state.value}"
        )
        self.from_state = from_state
        self.to_state = to_state


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------

@dataclass
class WorkflowTransitionResult:
    thread_id: uuid.UUID
    from_state: WorkflowState
    to_state: WorkflowState
    event_type: WorkflowEventType
    metadata: dict
    transitioned_at: datetime


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------

class WorkflowService:
    """
    Workflow state machine for email outreach threads.

    Args:
        workflow_repo:  Repository for workflow_states table.
        audit_repo:     Repository for workflow_events / audit_logs tables.
        followup_repo:  Repository for followup_executions table.
    """

    def __init__(
        self,
        workflow_repo: Any,
        audit_repo: Any,
        followup_repo: Any,
    ) -> None:
        self._workflow_repo = workflow_repo
        self._audit_repo = audit_repo
        self._followup_repo = followup_repo
        self._log = logger.bind(service="workflow")

    # ------------------------------------------------------------------
    # Core processing
    # ------------------------------------------------------------------

    async def process_new_reply(
        self,
        thread_id: uuid.UUID,
        classification: IntentClassificationResult,
    ) -> WorkflowAction:
        """
        Given a fresh intent classification, determine and execute the
        correct workflow action for the thread.

        Args:
            thread_id:      UUID of the EmailThread.
            classification: Output of IntentClassifier.classify().

        Returns:
            The :class:`WorkflowAction` that was taken.
        """
        log = self._log.bind(thread_id=str(thread_id), intent=classification.primary_intent)
        log.info("workflow_process_reply_start")

        # Move to CLASSIFYING first
        await self.transition_state(thread_id, WorkflowEventType.REPLY_RECEIVED, {})
        await self.transition_state(thread_id, WorkflowEventType.REPLY_RECEIVED, {"phase": "classification"})

        intent = classification.primary_intent
        action: WorkflowAction

        if intent == IntentCategory.NOT_INTERESTED:
            stop_condition = (
                StopCondition.OPT_OUT
                if classification.flags.is_opt_out
                else StopCondition.NOT_INTERESTED
            )
            await self.handle_stop_condition(thread_id, stop_condition, classification.reasoning)
            action = WorkflowAction.CLOSE_WORKFLOW

        elif intent == IntentCategory.INTERESTED_CONTACT_SHARED:
            await self.transition_state(
                thread_id,
                WorkflowEventType.CLASSIFICATION_COMPLETE,
                {"intent": intent.value, "contact": True},
            )
            await self.handle_stop_condition(
                thread_id, StopCondition.CONTACT_SHARED, "Contact details shared by creator"
            )
            action = WorkflowAction.SAVE_CONTACTS_AND_ESCALATE

        elif intent == IntentCategory.HUMAN_ESCALATION:
            await self.transition_state(
                thread_id,
                WorkflowEventType.ESCALATION_CREATED,
                {"intent": intent.value, "reason": classification.reasoning},
            )
            action = WorkflowAction.ESCALATE_TO_HUMAN

        elif intent in (IntentCategory.INTERESTED, IntentCategory.CLARIFICATION_REQUIRED):
            if classification.flags.wants_email_only or classification.requires_human_review:
                await self.transition_state(
                    thread_id,
                    WorkflowEventType.ESCALATION_CREATED,
                    {"intent": intent.value, "reason": classification.reasoning},
                )
                action = WorkflowAction.ESCALATE_TO_HUMAN
                log.info("workflow_process_reply_complete", action=action)
                return action
            # Check whether we should still schedule follow-ups
            stop = await self.check_stop_conditions(thread_id, classification)
            if stop:
                await self.handle_stop_condition(
                    thread_id,
                    stop,
                    "Stop condition met during INTERESTED handling",
                )
                action = WorkflowAction.CLOSE_WORKFLOW
            else:
                await self.transition_state(
                    thread_id,
                    WorkflowEventType.CLASSIFICATION_COMPLETE,
                    {"intent": intent.value},
                )
                followup = await self.schedule_followup(thread_id, campaign_id=None)
                action = WorkflowAction.SCHEDULE_FOLLOWUP if followup else WorkflowAction.NO_ACTION
        else:
            action = WorkflowAction.NO_ACTION

        log.info("workflow_process_reply_complete", action=action)
        return action

    # ------------------------------------------------------------------
    # State transitions
    # ------------------------------------------------------------------

    async def transition_state(
        self,
        thread_id: uuid.UUID,
        event_type: WorkflowEventType,
        metadata: dict,
    ) -> WorkflowState:
        """
        Compute and apply the next workflow state given the current state
        and the incoming event.

        Args:
            thread_id:  Thread UUID.
            event_type: The event that triggered this transition.
            metadata:   Arbitrary context to store in the event log.

        Returns:
            The new :class:`WorkflowState`.

        Raises:
            InvalidTransitionError: If the target state is not reachable from
                                    the current state.
        """
        current = await self._workflow_repo.get_current_state(thread_id)
        if current is None:
            current = WorkflowState.AWAITING_REPLY

        target = self._resolve_target_state(current, event_type, metadata)

        allowed = VALID_TRANSITIONS.get(current, [])
        if target not in allowed:
            raise InvalidTransitionError(current, target)

        await self._workflow_repo.update_state(thread_id, target)
        await self._audit_repo.create_workflow_event(
            thread_id=thread_id,
            event_type=event_type.value,
            from_state=current.value,
            to_state=target.value,
            metadata=metadata,
            occurred_at=datetime.now(timezone.utc),
        )
        self._log.info(
            "workflow_state_transitioned",
            thread_id=str(thread_id),
            from_state=current,
            to_state=target,
            event_type=event_type,
        )
        return target

    def _resolve_target_state(
        self,
        current: WorkflowState,
        event_type: WorkflowEventType,
        metadata: dict,
    ) -> WorkflowState:
        """Map (current_state, event_type) → target_state."""
        _map: Dict[tuple, WorkflowState] = {
            (WorkflowState.OUTREACH_SENT, WorkflowEventType.REPLY_RECEIVED): WorkflowState.REPLY_RECEIVED,
            (WorkflowState.AWAITING_REPLY, WorkflowEventType.REPLY_RECEIVED): WorkflowState.REPLY_RECEIVED,
            (WorkflowState.REPLY_RECEIVED, WorkflowEventType.REPLY_RECEIVED): WorkflowState.CLASSIFYING,
            (WorkflowState.CLASSIFYING, WorkflowEventType.CLASSIFICATION_COMPLETE): self._intent_to_state(metadata),
            (WorkflowState.CLASSIFYING, WorkflowEventType.ESCALATION_CREATED): WorkflowState.ESCALATED,
            (WorkflowState.CLASSIFYING, WorkflowEventType.STOP_CONDITION_MET): self._stop_to_state(metadata),
            (WorkflowState.INTERESTED, WorkflowEventType.FOLLOWUP_SCHEDULED): WorkflowState.FOLLOWUP_SCHEDULED,
            (WorkflowState.INTERESTED, WorkflowEventType.ESCALATION_CREATED): WorkflowState.ESCALATED,
            (WorkflowState.FOLLOWUP_SCHEDULED, WorkflowEventType.FOLLOWUP_SENT): WorkflowState.FOLLOWUP_SENT,
            # A creator reply can land while a follow-up is still scheduled (the
            # Stage-2 nudge is pending) — route it back through classification so
            # the stop/escalation logic runs instead of raising.
            (WorkflowState.FOLLOWUP_SCHEDULED, WorkflowEventType.REPLY_RECEIVED): WorkflowState.REPLY_RECEIVED,
            (WorkflowState.FOLLOWUP_SENT, WorkflowEventType.REPLY_RECEIVED): WorkflowState.REPLY_RECEIVED,
            (WorkflowState.FOLLOWUP_SENT, WorkflowEventType.FOLLOWUP_SCHEDULED): WorkflowState.FOLLOWUP_SCHEDULED,
            (WorkflowState.CONTACT_SHARED, WorkflowEventType.ESCALATION_CREATED): WorkflowState.ESCALATED,
            (WorkflowState.ERROR, WorkflowEventType.REPLY_RECEIVED): WorkflowState.AWAITING_REPLY,
        }

        key = (current, event_type)
        if key in _map:
            result = _map[key]
            # Handle cases where the map value is a WorkflowState (not a method return)
            return result if isinstance(result, WorkflowState) else WorkflowState.ERROR

        # Default fallback
        self._log.warning(
            "workflow_unresolved_transition",
            current=current,
            event=event_type,
        )
        return WorkflowState.ERROR

    def _intent_to_state(self, metadata: dict) -> WorkflowState:
        intent = metadata.get("intent", "")
        if metadata.get("contact"):
            return WorkflowState.CONTACT_SHARED
        mapping = {
            "INTERESTED": WorkflowState.INTERESTED,
            "CLARIFICATION_REQUIRED": WorkflowState.INTERESTED,
            "NOT_INTERESTED": WorkflowState.CLOSED_NOT_INTERESTED,
            "INTERESTED_CONTACT_SHARED": WorkflowState.CONTACT_SHARED,
            "HUMAN_ESCALATION": WorkflowState.ESCALATED,
        }
        return mapping.get(str(intent), WorkflowState.ERROR)

    def _stop_to_state(self, metadata: dict) -> WorkflowState:
        condition = metadata.get("condition", "")
        mapping = {
            StopCondition.NOT_INTERESTED.value: WorkflowState.CLOSED_NOT_INTERESTED,
            StopCondition.OPT_OUT.value: WorkflowState.CLOSED_OPT_OUT,
            StopCondition.CONTACT_SHARED.value: WorkflowState.CLOSED_COMPLETED,
            StopCondition.MAX_FOLLOWUPS_REACHED.value: WorkflowState.CLOSED_STALE,
            StopCondition.STALE.value: WorkflowState.CLOSED_STALE,
            StopCondition.MANUAL.value: WorkflowState.CLOSED_COMPLETED,
        }
        return mapping.get(condition, WorkflowState.CLOSED_STALE)

    # ------------------------------------------------------------------
    # Stop conditions
    # ------------------------------------------------------------------

    async def check_stop_conditions(
        self,
        thread_id: uuid.UUID,
        classification: IntentClassificationResult,
    ) -> Optional[StopCondition]:
        """
        Check whether any stop condition applies to the thread.

        Checks (in priority order):
        1. Opt-out flag
        2. NOT_INTERESTED intent
        3. Contact already shared (completed)
        4. Maximum follow-up stages exhausted

        Returns:
            A :class:`StopCondition` if one applies, else None.
        """
        if classification.flags.is_opt_out:
            return StopCondition.OPT_OUT

        if classification.primary_intent == IntentCategory.NOT_INTERESTED:
            return StopCondition.NOT_INTERESTED

        if classification.primary_intent == IntentCategory.INTERESTED_CONTACT_SHARED:
            return StopCondition.CONTACT_SHARED

        followup_count = await self._followup_repo.count_sent_followups(thread_id)
        max_stages = await self._followup_repo.get_max_stages_for_thread(thread_id)
        if followup_count >= max_stages:
            return StopCondition.MAX_FOLLOWUPS_REACHED

        return None

    async def handle_stop_condition(
        self,
        thread_id: uuid.UUID,
        condition: StopCondition,
        reason: str,
    ) -> None:
        """
        Apply a stop condition: transition state and cancel any pending follow-ups.

        Args:
            thread_id:  Thread UUID.
            condition:  The stop condition that was triggered.
            reason:     Human-readable explanation for the audit log.
        """
        log = self._log.bind(thread_id=str(thread_id), condition=condition)
        log.info("workflow_stop_condition", reason=reason)

        current_state = await self._workflow_repo.get_current_state(thread_id)
        await self._followup_repo.cancel_pending_for_thread(thread_id, reason=reason)

        await self._audit_repo.create_workflow_event(
            thread_id=thread_id,
            event_type=WorkflowEventType.STOP_CONDITION_MET.value,
            from_state=current_state.value if current_state else None,
            to_state=self._stop_to_state({"condition": condition.value}).value,
            metadata={"condition": condition.value, "reason": reason},
            occurred_at=datetime.now(timezone.utc),
        )

        await self._workflow_repo.update_state(
            thread_id,
            self._stop_to_state({"condition": condition.value}),
            stop_reason=reason,
        )

    async def cancel_workflow(self, thread_id: uuid.UUID, reason: str) -> None:
        """
        Manually cancel a workflow and close the thread.

        Args:
            thread_id: Thread UUID.
            reason:    Cancellation reason stored in the audit log.
        """
        self._log.info("workflow_cancelled", thread_id=str(thread_id), reason=reason)
        await self.handle_stop_condition(thread_id, StopCondition.MANUAL, reason)

    # ------------------------------------------------------------------
    # Follow-up scheduling
    # ------------------------------------------------------------------

    async def schedule_followup(
        self,
        thread_id: uuid.UUID,
        campaign_id: Optional[uuid.UUID],
    ) -> Any:
        """
        Schedule the next follow-up stage for the thread.

        Determines which stage to schedule based on how many have already
        been sent and whether further stages exist in the campaign.

        Args:
            thread_id:   Thread UUID.
            campaign_id: Campaign UUID (for template lookup). When None the
                         service will attempt to resolve it from the thread.

        Returns:
            A FollowupExecution ORM object, or None if no further stages exist.
        """
        if campaign_id is None:
            campaign_id = await self._workflow_repo.get_campaign_id_for_thread(thread_id)

        sent_count = await self._followup_repo.count_sent_followups(thread_id)
        next_stage = sent_count + 1

        template = await self._followup_repo.get_stage_template(campaign_id, next_stage)
        if template is None:
            self._log.info(
                "no_more_followup_stages",
                thread_id=str(thread_id),
                next_stage=next_stage,
            )
            return None

        execution = await self._followup_repo.create_followup_execution(
            thread_id=thread_id,
            campaign_id=campaign_id,
            stage_number=next_stage,
            template_id=template.id,
            delay_hours=template.delay_hours,
        )

        await self.transition_state(
            thread_id,
            WorkflowEventType.FOLLOWUP_SCHEDULED,
            {"stage": next_stage, "execution_id": str(execution.id)},
        )

        self._log.info(
            "workflow_followup_scheduled",
            thread_id=str(thread_id),
            stage=next_stage,
            execution_id=str(execution.id),
        )
        return execution
