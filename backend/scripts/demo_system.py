"""
End-to-end working demo (real DB, no external services).

Runs the ACTUAL orchestrator + workflow state machine + repositories against
PostgreSQL. The OpenAI classifier and the Gmail client are the only things
stubbed (so the demo needs no API keys or network), everything else is the real
code path that runs in production.

It demonstrates the full corrected flow:

    Phase 1  Creator replies "interested" (no contact)  -> Stage 1 scheduled
    Phase 2  Stage 1 reply is sent                       -> Stage 2 auto-scheduled
    Phase 3  Creator replies to the follow-up            -> escalate to human,
                                                            Stage 2 cancelled,
                                                            thread marked unread

Run:  python scripts/demo_system.py
"""
import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone
from uuid import uuid4

# --- Force dummy secrets BEFORE importing app modules ---
os.environ.setdefault("ENCRYPTION_KEY", "lWKLmNKs18sPMZhAhOQEMFQRtvIxo2qyccT-SMDramY=")
os.environ.setdefault("OPENAI_API_KEY", "demo-not-used")

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

import app.services.core.orchestrator as orchestrator_module  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.models.domain import (  # noqa: E402
    Creator,
    EmailAccount,
    EmailThread,
    FollowupCampaign,
    FollowupExecution,
    FollowupStage,
    Message,
    WorkflowEvent,
    WorkflowStateSnapshot,
)
from app.services.core.intent_classifier import (  # noqa: E402
    ClassificationFlags,
    ContactInfo,
    IntentCategory,
    IntentClassificationResult,
)
from app.services.core.orchestrator import ReplyOrchestrator  # noqa: E402
from app.services.core.workflow_service import WorkflowAction  # noqa: E402


# --------------------------------------------------------------------------- #
# Stubs: the only two boundaries we don't want to hit for real.
# --------------------------------------------------------------------------- #
class FakeGmail:
    """No-op stand-in for GmailService — records what it was asked to do."""

    sent: list = []
    read_calls: list = []
    unread_calls: list = []

    def __init__(self, account=None, encryption_service=None):
        pass

    def send_reply(self, thread_id, to_email, subject, body, in_reply_to=None):
        FakeGmail.sent.append({"to": to_email, "subject": subject, "body": body})
        # Real Gmail returns the sent message id; mirror that so the orchestrator
        # can persist + link the outbound Message row.
        return f"sent-{len(FakeGmail.sent)}"

    def mark_as_read(self, thread_id):
        FakeGmail.read_calls.append(thread_id)

    def mark_as_unread(self, thread_id):
        FakeGmail.unread_calls.append(thread_id)


def _interested_no_contact() -> IntentClassificationResult:
    return IntentClassificationResult(
        primary_intent=IntentCategory.INTERESTED,
        confidence=0.96,
        reasoning="Creator is interested but shared no WhatsApp/address.",
        contact_detected=ContactInfo(),
        flags=ClassificationFlags(is_positive_response=True),
        prompt_version="demo",
    )


def _stub_classifier(orch: ReplyOrchestrator, result: IntentClassificationResult) -> None:
    orch.classifier.classify = lambda **kwargs: result  # type: ignore[assignment]


# --------------------------------------------------------------------------- #
def line(title=""):
    print("\n" + "-" * 64)
    if title:
        print(title)
        print("-" * 64)


def check(label: str, ok: bool) -> bool:
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    return ok


async def main() -> int:
    settings = get_settings()
    engine = create_async_engine(settings.database_url)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with engine.begin() as conn:
        # Create the affiliate schema if it doesn't exist
        await conn.execute(text("CREATE SCHEMA IF NOT EXISTS affiliate"))
        await conn.run_sync(Base.metadata.create_all)

    # Patch the Gmail boundary inside the orchestrator module namespace.
    orchestrator_module.GmailService = FakeGmail

    print("=" * 64)
    print("   TIKTOK AFFILIATE OUTREACH — END-TO-END DEMO (real Postgres)")
    print("=" * 64)

    # ---- Seed baseline data -------------------------------------------------
    account_id, creator_id, thread_id, campaign_id = uuid4(), uuid4(), uuid4(), uuid4()
    stage1_id, stage2_id = uuid4(), uuid4()
    async with Session() as s:
        # Multi-mailbox demonstration: seeding 3 accounts
        s.add(EmailAccount(id=account_id, email="manager1@brand.com",
                           display_name="Brand Manager 1",
                           oauth_credentials_encrypted="x", is_active=True))
        s.add(EmailAccount(id=uuid4(), email="manager2@brand.com",
                           display_name="Brand Manager 2",
                           oauth_credentials_encrypted="x", is_active=True))
        s.add(EmailAccount(id=uuid4(), email="manager3@brand.com",
                           display_name="Brand Manager 3",
                           oauth_credentials_encrypted="x", is_active=True))
        
        s.add(Creator(id=creator_id, email="star@tiktok.com", name="TikTok Star"))
        s.add(EmailThread(id=thread_id, gmail_thread_id="gmail-thread-abc",
                          email_account_id=account_id, creator_id=creator_id,
                          subject="Collab opportunity", is_read=True))
        s.add(WorkflowStateSnapshot(thread_id=thread_id, current_state="AWAITING_REPLY",
                                    campaign_id=campaign_id))
        s.add(FollowupCampaign(id=campaign_id, name="Creator Outreach",
                               is_active=True, max_stages=2))
        s.add(FollowupStage(id=stage1_id, campaign_id=campaign_id, stage_number=1,
                            delay_hours=0, subject_template="Re: {{subject}}",
                            body_template="Could you share your WhatsApp contact and "
                                          "address with me? I will ask my team to "
                                          "connect with you immediately."))
        s.add(FollowupStage(id=stage2_id, campaign_id=campaign_id, stage_number=2,
                            delay_hours=24, subject_template="Re: {{subject}} — Just checking in",
                            body_template="Just checking in — can you please share your "
                                          "WhatsApp contact so we can connect quickly?"))
        s.add(Message(id=uuid4(), gmail_message_id="m1", thread_id=thread_id,
                      email_account_id=account_id, direction="inbound",
                      from_email="star@tiktok.com", to_emails=["manager1@brand.com"],
                      subject="Re: Collab opportunity",
                      body_text="Sounds interesting! Tell me more about the collab.",
                      sent_at=datetime.now(timezone.utc)))
        await s.commit()

    ok = True

    # ---- Phase 1: first reply -> Stage 1 scheduled --------------------------
    line("PHASE 1: creator replies 'interested' (no contact shared)")
    async with Session() as s:
        orch = ReplyOrchestrator(s, settings)
        _stub_classifier(orch, _interested_no_contact())
        action = await orch.classify_latest_reply(thread_id)
        await s.commit()
    print(f"  workflow action = {action.value}")
    ok &= check("classified INTERESTED -> SCHEDULE_FOLLOWUP",
                action == WorkflowAction.SCHEDULE_FOLLOWUP)

    async with Session() as s:
        rows = (await s.execute(
            select(FollowupExecution).where(FollowupExecution.thread_id == thread_id)
            .order_by(FollowupExecution.stage_number))).scalars().all()
    ok &= check("Stage 1 execution created (status PENDING, ~immediate)",
                len(rows) == 1 and rows[0].stage_number == 1 and rows[0].status == "PENDING")

    # ---- Phase 2: send Stage 1 -> Stage 2 auto-scheduled (BUG-1 FIX) --------
    line("PHASE 2: Stage 1 reply is sent (should auto-schedule Stage 2)")
    stage1_exec_id = rows[0].id
    async with Session() as s:
        orch = ReplyOrchestrator(s, settings)
        await orch.send_followup(stage1_exec_id)
        await s.commit()
    print(f"  outbound message sent: \"{FakeGmail.sent[-1]['body'][:60]}...\"")
    ok &= check("thread marked READ on follow-up send", len(FakeGmail.read_calls) >= 1)

    async with Session() as s:
        rows = (await s.execute(
            select(FollowupExecution).where(FollowupExecution.thread_id == thread_id)
            .order_by(FollowupExecution.stage_number))).scalars().all()
        state = (await s.execute(select(WorkflowStateSnapshot)
                 .where(WorkflowStateSnapshot.thread_id == thread_id))).scalar_one()
    by_stage = {r.stage_number: r for r in rows}
    ok &= check("Stage 1 now SENT", by_stage.get(1) is not None and by_stage[1].status == "SENT")
    ok &= check("Stage 1 linked to outbound Message + idempotency key set",
                by_stage.get(1) is not None and by_stage[1].message_id is not None
                and bool(by_stage[1].idempotency_key))
    stage2_ok = (2 in by_stage and by_stage[2].status == "PENDING"
                 and by_stage[2].scheduled_at > datetime.now(timezone.utc).replace(tzinfo=by_stage[2].scheduled_at.tzinfo) + timedelta(hours=20))
    ok &= check("Stage 2 AUTO-SCHEDULED ~24h out  <-- Bug-1 fix", stage2_ok)
    ok &= check("workflow state advanced to FOLLOWUP_SCHEDULED",
                state.current_state == "FOLLOWUP_SCHEDULED")

    # ---- Phase 3: creator replies to follow-up -> escalate + cancel --------
    line("PHASE 3: creator replies to the follow-up (stop condition)")
    async with Session() as s:
        s.add(Message(id=uuid4(), gmail_message_id="m2", thread_id=thread_id,
                      email_account_id=account_id, direction="inbound",
                      from_email="star@tiktok.com", to_emails=["manager1@brand.com"],
                      subject="Re: Collab opportunity",
                      body_text="Yes still keen, what are the next steps?",
                      sent_at=datetime.now(timezone.utc) + timedelta(minutes=5)))
        await s.commit()
    async with Session() as s:
        orch = ReplyOrchestrator(s, settings)
        _stub_classifier(orch, _interested_no_contact())
        action2 = await orch.classify_latest_reply(thread_id)
        await s.commit()
    print(f"  workflow action = {action2.value}")
    ok &= check("reply-after-follow-up -> ESCALATE_TO_HUMAN  <-- Bug-1 fix",
                action2 == WorkflowAction.ESCALATE_TO_HUMAN)

    async with Session() as s:
        rows = (await s.execute(
            select(FollowupExecution).where(FollowupExecution.thread_id == thread_id))).scalars().all()
        thread = (await s.execute(select(EmailThread)
                  .where(EmailThread.id == thread_id))).scalar_one()
        events = (await s.execute(select(WorkflowEvent)
                  .where(WorkflowEvent.thread_id == thread_id))).scalars().all()
    by_stage = {r.stage_number: r for r in rows}
    ok &= check("pending Stage 2 CANCELLED (follow-ups stopped)",
                by_stage.get(2) is not None and by_stage[2].status == "CANCELLED")
    ok &= check("thread marked UNREAD for human takeover", thread.is_read is False)
    ok &= check("Gmail thread flipped to unread", len(FakeGmail.unread_calls) >= 1)

    # ---- Audit trail summary ------------------------------------------------
    line("AUDIT TRAIL (workflow_events — full lifecycle is reconstructable)")
    for e in sorted(events, key=lambda x: x.occurred_at):
        print(f"  {e.from_state or '-':>20} --{e.event_type:<22}--> {e.to_state or '-'}")

    line()
    print(f"RESULT: {'ALL CHECKS PASSED ✅' if ok else 'SOME CHECKS FAILED ❌'}")
    print("=" * 64)
    await engine.dispose()
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
