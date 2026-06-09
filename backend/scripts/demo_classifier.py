"""
Live intent-classifier demo (real OpenAI call, no database).

Runs the ACTUAL production prompt (app/services/core/intent_classifier.py) against
a battery of representative creator replies and prints the structured result for
each — intent, confidence, detected contacts, flags, and the model's reasoning.

This complements demo_system.py: that script proves the end-to-end workflow with
the classifier stubbed; THIS script proves the classifier / prompt itself.

Run:
    export OPENAI_API_KEY=sk-...        # a real key is required
    # optional: export OPENAI_MODEL=gpt-4o-mini   (default)
    python scripts/demo_classifier.py

If OPENAI_API_KEY is unset the script exits with a clear message instead of
making a doomed API call.
"""
from __future__ import annotations

import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import get_settings  # noqa: E402
from app.services.core.intent_classifier import IntentClassifier  # noqa: E402


# Each case is (label, what we expect the system to do, the raw email body).
SAMPLES: list[tuple[str, str, str]] = [
    (
        "Interested, no contact",
        "→ should schedule Stage 1 ask",
        "Sounds interesting! Tell me more about the collab and the products.",
    ),
    (
        "Interested + WhatsApp + address",
        "→ should STOP + escalate (contact captured)",
        "Yes I'm in! WhatsApp me on +91 98765 43210. "
        "Ship samples to Flat 3B, Sector 22, Gurugram 122001.",
    ),
    (
        "Interested + only WhatsApp (address still missing)",
        "→ contact shared → human follows up for the address",
        "Keen! Reach me on WhatsApp 9811122233.",
    ),
    (
        "Clarification question",
        "→ interested-style, may delegate to human",
        "What commission do you offer and how many videos per month?",
    ),
    (
        "Not interested / opt-out",
        "→ should close, no follow-ups",
        "Not interested, please remove me from your list.",
    ),
    (
        "Email-only preference",
        "→ should escalate to human (overrides WhatsApp handoff)",
        "Happy to explore but I'd prefer to keep everything on email, no WhatsApp.",
    ),
    (
        "Ambiguous / non-English",
        "→ should escalate to human",
        "Hola, me interesa pero no hablo inglés muy bien.",
    ),
]


def main() -> int:
    settings = get_settings()
    if not settings.openai_api_key or settings.openai_api_key in {"", "demo-not-used"}:
        print(
            "OPENAI_API_KEY is not set.\n"
            "This demo makes real OpenAI calls. Set a key and re-run:\n"
            "    export OPENAI_API_KEY=sk-...\n"
            "    python scripts/demo_classifier.py"
        )
        return 2

    classifier = IntentClassifier(
        openai_api_key=settings.openai_api_key,
        model=settings.openai_model,
    )

    print("=" * 72)
    print(f"   LIVE INTENT CLASSIFIER DEMO  (model={settings.openai_model})")
    print("=" * 72)

    for label, expectation, body in SAMPLES:
        result = classifier.classify(
            email_body=body,
            email_subject="Re: Collab opportunity",
            thread_history=[],
        )
        contacts = result.contact_detected
        print(f"\n● {label}")
        print(f"  expectation : {expectation}")
        print(f"  reply       : {body}")
        print(f"  intent      : {result.primary_intent.value}  (confidence {result.confidence:.2f})")
        print(
            "  contacts    : "
            f"whatsapp={contacts.whatsapp or '-'}  "
            f"phone={contacts.phone or '-'}  "
            f"address={contacts.address or '-'}"
        )
        print(
            "  flags       : "
            f"opt_out={result.flags.is_opt_out}  "
            f"email_only={result.flags.wants_email_only}  "
            f"clarification={result.flags.is_clarification_question}  "
            f"human_review={result.requires_human_review}"
        )
        print(f"  reasoning   : {result.reasoning}")

    print("\n" + "=" * 72)
    print("Done. Each result above is the real prompt output that drives the FSM.")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
