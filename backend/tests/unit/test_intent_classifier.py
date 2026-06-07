from __future__ import annotations

import json
from unittest.mock import MagicMock

from app.services.core.intent_classifier import IntentCategory, IntentClassifier


def _mock_client(payload: dict) -> MagicMock:
    client = MagicMock()
    response = MagicMock()
    response.choices = [MagicMock()]
    response.choices[0].message.content = json.dumps(payload)
    response.usage = MagicMock(prompt_tokens=10, completion_tokens=10, total_tokens=20)
    client.chat.completions.create.return_value = response
    return client


def test_interested_contact_shared_upgrades_with_regex() -> None:
    client = _mock_client(
        {
            "primary_intent": "INTERESTED",
            "confidence": 0.92,
            "reasoning": "Positive reply",
            "secondary_intents": [],
            "contact_detected": {"whatsapp": None, "phone": None, "address": None},
            "requires_human_review": False,
            "flags": {
                "is_rejection": False,
                "is_opt_out": False,
                "wants_email_only": False,
                "is_clarification_question": False,
                "is_positive_response": True,
            },
        }
    )
    classifier = IntentClassifier(openai_api_key="sk-test", client=client)
    result = classifier.classify(
        email_body="Sounds good. WhatsApp me on 9876543210",
        email_subject="Re: Collab",
        thread_history=[],
    )
    assert result.primary_intent == IntentCategory.INTERESTED_CONTACT_SHARED
    assert result.contact_detected.whatsapp == "+919876543210"


def test_email_only_reply_stays_human_escalation() -> None:
    client = _mock_client(
        {
            "primary_intent": "HUMAN_ESCALATION",
            "confidence": 0.96,
            "reasoning": "Asked to stay on email",
            "secondary_intents": [],
            "contact_detected": {"whatsapp": None, "phone": None, "address": None},
            "requires_human_review": True,
            "flags": {
                "is_rejection": False,
                "is_opt_out": False,
                "wants_email_only": True,
                "is_clarification_question": False,
                "is_positive_response": True,
            },
        }
    )
    classifier = IntentClassifier(openai_api_key="sk-test", client=client)
    result = classifier.classify(
        email_body="Let's continue on email. No WhatsApp please.",
        email_subject="Re: Offer",
        thread_history=[],
    )
    assert result.primary_intent == IntentCategory.HUMAN_ESCALATION
    assert result.flags.wants_email_only is True
