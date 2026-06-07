"""
Intent classification service.

Uses OpenAI's GPT-4o in JSON mode to classify creator email replies into one
of five intent categories. Regex-based contact extraction (WhatsApp / phone /
physical address) runs in parallel before calling the LLM so the LLM result
can be validated / augmented.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, List, Optional

import structlog
from openai import OpenAI, BadRequestError, RateLimitError, APIError
from tenacity import (
    after_log,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

try:
    import phonenumbers
    from phonenumbers import PhoneNumberFormat, NumberParseException
    _PHONENUMBERS_AVAILABLE = True
except ImportError:
    _PHONENUMBERS_AVAILABLE = False

logger = structlog.get_logger(__name__)

# ---------------------------------------------------------------------------
# Enums & dataclasses
# ---------------------------------------------------------------------------

class IntentCategory(str, Enum):
    INTERESTED = "INTERESTED"
    NOT_INTERESTED = "NOT_INTERESTED"
    CLARIFICATION_REQUIRED = "CLARIFICATION_REQUIRED"
    INTERESTED_CONTACT_SHARED = "INTERESTED_CONTACT_SHARED"
    HUMAN_ESCALATION = "HUMAN_ESCALATION"


@dataclass
class ContactInfo:
    whatsapp: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None


@dataclass
class ClassificationFlags:
    is_rejection: bool = False
    is_opt_out: bool = False
    wants_email_only: bool = False
    is_clarification_question: bool = False
    is_positive_response: bool = False


@dataclass
class IntentClassificationResult:
    primary_intent: IntentCategory
    confidence: float
    reasoning: str
    secondary_intents: List[str] = field(default_factory=list)
    contact_detected: ContactInfo = field(default_factory=ContactInfo)
    requires_human_review: bool = False
    flags: ClassificationFlags = field(default_factory=ClassificationFlags)
    raw_response: Optional[dict] = field(default=None, repr=False)
    prompt_version: str = "v1.0"


# ---------------------------------------------------------------------------
# System prompt
# ---------------------------------------------------------------------------

PROMPT_VERSION = "v1.0"

SYSTEM_PROMPT = """
You are an expert email intent classifier for a TikTok affiliate outreach campaign system.
Your job is to analyze creator replies to outreach emails and classify their intent with
high precision.

=============================================================================
INTENT CATEGORIES
=============================================================================

1. INTERESTED
   The creator is expressing a positive response and wants to learn more or
   proceed with the collaboration. They have NOT yet shared contact details.

   Signals:
   - Positive, enthusiastic language ("sounds good", "I'm interested", "tell me more")
   - Questions about next steps, products, timelines
   - Agreement to participate in principle
   - Statements like "happy to collab", "let's do this", "count me in"

   Examples:
   - "Sounds good! Tell me more about the collab"
   - "Hi! I'd love to know more details."
   - "This looks interesting, what are the products?"
   - "Sure, let's talk more about this opportunity."
   - "I'm open to it. What would be my commission rate?"

2. NOT_INTERESTED
   The creator is explicitly declining, rejecting the offer, asking to be
   removed, or expressing disinterest.

   Signals:
   - Explicit rejection ("not interested", "no thanks", "pass")
   - Opt-out / unsubscribe requests ("please remove me", "stop emailing me")
   - Rude or dismissive language
   - Statements about being too busy or not doing this type of work
   - "I don't do brand deals"

   Examples:
   - "Not interested, please remove me from your list."
   - "Thanks but no thanks."
   - "I don't do paid promotions."
   - "Please unsubscribe me."
   - "I'm not available for brand deals right now."

3. CLARIFICATION_REQUIRED
   The creator is asking specific questions or wants more information before
   deciding. They have NOT said yes or no definitively.

   Signals:
   - Direct questions ("what commission?", "which products?", "how many videos?")
   - Requests for more details ("can you send a brief?", "what are the terms?")
   - Conditional statements ("it depends on...", "I'd need to know...")
   - Seeking clarification about the campaign structure or compensation

   Examples:
   - "What commission do you offer?"
   - "Can you tell me more about the products?"
   - "How many videos would I need to make per month?"
   - "What are your payment terms?"
   - "Would I need to use a specific hashtag?"

4. INTERESTED_CONTACT_SHARED
   The creator has expressed interest AND shared contact details (WhatsApp
   number, phone number, or physical/mailing address) in the same reply.
   This is the highest-value signal.

   Signals:
   - Presence of a phone number starting with +91, 91, 0, or a 10-digit Indian number
   - International phone numbers in any format
   - Physical address (flat number, sector, city, PIN code, state)
   - WhatsApp invitation ("message me on WhatsApp: +91XXXXXXXXXX")

   Examples:
   - "Interested! My WhatsApp is +91 9876543210"
   - "+91 9876543210, Flat 3B, Sector 22, Gurugram 122001"
   - "You can reach me at 98765 43210 on WhatsApp"
   - "Sure! Contact me: +44 7911 123456"
   - "Send products to: 12 MG Road, Bengaluru, Karnataka 560001"

5. HUMAN_ESCALATION
   The reply is unusual, ambiguous, or contains signals that require a human
   agent to decide how to respond. Use this when none of the above clearly
   apply, or when the creator expresses preferences that require manual handling.

   Signals:
   - Creator prefers to keep communication on email only (no WhatsApp)
   - Threats, legal warnings, or complaints
   - Non-English language
   - Auto-reply / out-of-office messages
   - Highly ambiguous intent
   - Sensitive content (harassment, abuse, legal threats)
   - Creator asks to speak to a manager or senior person

   Examples:
   - "I'd prefer to keep communication on email"
   - "This seems like spam. I'm reporting you."
   - "Hola, me interesa pero no hablo inglés bien."
   - "I'm out of office until next month."
   - "Please have your legal department contact mine."

=============================================================================
CONTACT DETECTION RULES
=============================================================================

PHONE / WHATSAPP DETECTION:
- Indian format: +91 XXXXXXXXXX, 91XXXXXXXXXX, 0XXXXXXXXXX, or standalone 10-digit numbers
- International: +[country_code] followed by digits (e.g., +44 7911 123456, +1 555 000 1234)
- Numbers embedded in text: extract and normalize to E.164 format if possible
- If the creator explicitly mentions "WhatsApp" near a number, classify as whatsapp

ADDRESS DETECTION:
- Look for: flat/apartment numbers, sector/area names, city names, state names, PIN codes
- Indian PIN codes are 6 digits
- Patterns: "Flat 3B", "Sector 22", "MG Road", "Bengaluru 560001", "Maharashtra"
- Capture the full address span

=============================================================================
CONFIDENCE SCORING RULES
=============================================================================

- 0.95–1.00: Very strong, unambiguous signal
- 0.85–0.94: Clear signal with minor ambiguity
- 0.70–0.84: Reasonable inference, some uncertainty
- 0.50–0.69: Ambiguous — consider requiring human review
- Below 0.50: Very uncertain — set requires_human_review: true

=============================================================================
ANTI-HALLUCINATION RULES
=============================================================================

- DO NOT invent contact information not present in the email
- DO NOT classify as INTERESTED_CONTACT_SHARED unless an actual number or
  address appears verbatim in the email text
- DO NOT mark is_opt_out: true unless the creator explicitly asks to unsubscribe
  or be removed
- If you are uncertain, prefer HUMAN_ESCALATION over a wrong classification
- Your reasoning should cite specific phrases from the email

=============================================================================
FEW-SHOT EXAMPLES
=============================================================================

--- Example 1 ---
Input email: "Sounds good! Tell me more about the collab"
Expected JSON:
{
  "primary_intent": "INTERESTED",
  "confidence": 0.95,
  "reasoning": "Creator responds positively with 'Sounds good' and requests more information, indicating genuine interest without sharing contact details.",
  "secondary_intents": [],
  "contact_detected": {
    "whatsapp": null,
    "phone": null,
    "address": null
  },
  "requires_human_review": false,
  "flags": {
    "is_rejection": false,
    "is_opt_out": false,
    "wants_email_only": false,
    "is_clarification_question": false,
    "is_positive_response": true
  }
}

--- Example 2 ---
Input email: "+91 9876543210, Flat 3B, Sector 22, Gurugram 122001"
Expected JSON:
{
  "primary_intent": "INTERESTED_CONTACT_SHARED",
  "confidence": 0.99,
  "reasoning": "Creator directly shared an Indian mobile number (+91 9876543210) and a physical address (Flat 3B, Sector 22, Gurugram 122001), which strongly indicates interest and readiness to proceed.",
  "secondary_intents": ["INTERESTED"],
  "contact_detected": {
    "whatsapp": "+919876543210",
    "phone": "+919876543210",
    "address": "Flat 3B, Sector 22, Gurugram 122001"
  },
  "requires_human_review": true,
  "flags": {
    "is_rejection": false,
    "is_opt_out": false,
    "wants_email_only": false,
    "is_clarification_question": false,
    "is_positive_response": true
  }
}

--- Example 3 ---
Input email: "Not interested, please remove me"
Expected JSON:
{
  "primary_intent": "NOT_INTERESTED",
  "confidence": 0.98,
  "reasoning": "Creator explicitly states 'Not interested' and requests removal from the list, which is an unambiguous rejection and opt-out.",
  "secondary_intents": [],
  "contact_detected": {
    "whatsapp": null,
    "phone": null,
    "address": null
  },
  "requires_human_review": false,
  "flags": {
    "is_rejection": true,
    "is_opt_out": true,
    "wants_email_only": false,
    "is_clarification_question": false,
    "is_positive_response": false
  }
}

--- Example 4 ---
Input email: "What commission do you offer?"
Expected JSON:
{
  "primary_intent": "CLARIFICATION_REQUIRED",
  "confidence": 0.93,
  "reasoning": "Creator asks a specific question about commission rates before committing. This is a clarification-seeking response without a definitive yes or no.",
  "secondary_intents": [],
  "contact_detected": {
    "whatsapp": null,
    "phone": null,
    "address": null
  },
  "requires_human_review": false,
  "flags": {
    "is_rejection": false,
    "is_opt_out": false,
    "wants_email_only": false,
    "is_clarification_question": true,
    "is_positive_response": false
  }
}

--- Example 5 ---
Input email: "I'd prefer to keep communication on email"
Expected JSON:
{
  "primary_intent": "HUMAN_ESCALATION",
  "confidence": 0.97,
  "reasoning": "Creator expresses a preference to remain on email-only communication, which overrides the standard WhatsApp handoff workflow and requires a human agent to manage the follow-up appropriately.",
  "secondary_intents": [],
  "contact_detected": {
    "whatsapp": null,
    "phone": null,
    "address": null
  },
  "requires_human_review": true,
  "flags": {
    "is_rejection": false,
    "is_opt_out": false,
    "wants_email_only": true,
    "is_clarification_question": false,
    "is_positive_response": false
  }
}

=============================================================================
OUTPUT FORMAT — STRICT
=============================================================================

You MUST return ONLY a single JSON object. No prose, no markdown, no code
fences. The JSON must conform exactly to this schema:

{
  "primary_intent": "INTERESTED | NOT_INTERESTED | CLARIFICATION_REQUIRED | INTERESTED_CONTACT_SHARED | HUMAN_ESCALATION",
  "confidence": <float between 0.0 and 1.0>,
  "reasoning": "<brief explanation citing specific phrases>",
  "secondary_intents": [],
  "contact_detected": {
    "whatsapp": "<E.164 number string or null>",
    "phone": "<E.164 number string or null>",
    "address": "<full address string or null>"
  },
  "requires_human_review": <true | false>,
  "flags": {
    "is_rejection": <true | false>,
    "is_opt_out": <true | false>,
    "wants_email_only": <true | false>,
    "is_clarification_question": <true | false>,
    "is_positive_response": <true | false>
  }
}
""".strip()


# ---------------------------------------------------------------------------
# Regex patterns
# ---------------------------------------------------------------------------

# Indian phone: +91, 91, 0, or bare 10-digit starting with 6-9
_RE_INDIAN_PHONE = re.compile(
    r"""
    (?:
        (?:\+91|91|0)          # prefix
        [\s\-.]?               # optional separator
        [6-9]\d{9}             # 10-digit mobile
    )
    |
    (?<!\d)                    # not preceded by digit
    [6-9]\d{9}                 # bare 10-digit
    (?!\d)                     # not followed by digit
    """,
    re.VERBOSE,
)

# International: +<1-3 digit country code> then digits/spaces/dashes
_RE_INTL_PHONE = re.compile(
    r"\+(?!91)[1-9]\d{0,2}[\s\-.]?\(?\d{1,4}\)?[\s\-.]?\d{1,4}[\s\-.]?\d{1,9}",
)

# Address patterns: flat/house/door + sector/area + city + PIN
_RE_ADDRESS = re.compile(
    r"""
    (?:
        (?:flat|house|apt|apartment|door|plot|shop|unit|room|floor)\s*[\#\-]?\s*\w+[\w\s,]*
        |
        \b(?:sector|block|phase|nagar|colony|layout|extension|enclave|vihar)\s+\w[\w\s,]*
    )
    (?:[\s,]+(?:[\w\s\-]+?))?   # optional street / area continuation
    (?:[\s,]+\d{6})?            # optional 6-digit PIN
    """,
    re.VERBOSE | re.IGNORECASE,
)

# WhatsApp explicit mention near a number
_RE_WHATSAPP_MENTION = re.compile(r"whatsapp", re.IGNORECASE)


# ---------------------------------------------------------------------------
# Classifier
# ---------------------------------------------------------------------------

class IntentClassifier:
    """
    Classifies creator email reply intent using GPT-4o in JSON mode.

    Args:
        openai_api_key: OpenAI API key.
        model:          OpenAI model to use (default: "gpt-4o").
        temperature:    Sampling temperature (0 for deterministic).
    """

    def __init__(
        self,
        openai_api_key: str,
        model: str = "gpt-4o",
        temperature: float = 0.0,
        client: OpenAI | None = None,
    ) -> None:
        self._client = client or OpenAI(api_key=openai_api_key)
        self._model = model
        self._temperature = temperature
        self._log = logger.bind(model=model)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def classify(
        self,
        email_body: str,
        email_subject: str,
        thread_history: List[str],
    ) -> IntentClassificationResult:
        """
        Classify the intent of an incoming creator email reply.

        Args:
            email_body:     Plain-text body of the latest reply.
            email_subject:  Subject line of the email.
            thread_history: List of previous message bodies (oldest first),
                            up to the last 5 messages for context.

        Returns:
            :class:`IntentClassificationResult` with full classification details.
            On any LLM failure, returns HUMAN_ESCALATION with low confidence.
        """
        user_prompt = self._build_user_prompt(email_body, email_subject, thread_history)
        self._log.info("intent_classify_start", subject=email_subject[:80])

        raw_dict = self._call_llm_with_retry(user_prompt)
        if raw_dict is None:
            self._log.warning("intent_classify_llm_failed_fallback")
            return self._fallback_result()

        result = self._parse_llm_response(raw_dict, email_body)
        self._log.info(
            "intent_classify_complete",
            intent=result.primary_intent,
            confidence=result.confidence,
        )
        return result

    def detect_contacts(self, text: str) -> ContactInfo:
        """
        Pure-regex contact extraction. Runs independently of the LLM.

        Args:
            text: Any text to scan for phone numbers and addresses.

        Returns:
            :class:`ContactInfo` with normalised values where found.
        """
        phone: Optional[str] = None
        whatsapp: Optional[str] = None
        address: Optional[str] = None

        # --- Phone detection (Indian first, then international) ---
        indian_matches = _RE_INDIAN_PHONE.findall(text)
        intl_matches = _RE_INTL_PHONE.findall(text)

        raw_number: Optional[str] = None
        if indian_matches:
            raw_number = indian_matches[0].strip()
        elif intl_matches:
            raw_number = intl_matches[0].strip()

        if raw_number:
            normalised = self._normalise_phone(raw_number, default_region="IN")
            if normalised:
                phone = normalised
                # If WhatsApp is explicitly mentioned near the number
                if _RE_WHATSAPP_MENTION.search(text):
                    whatsapp = normalised
                else:
                    # Indian numbers default to WhatsApp (common usage pattern)
                    if normalised.startswith("+91"):
                        whatsapp = normalised

        # --- Address detection ---
        addr_match = _RE_ADDRESS.search(text)
        if addr_match:
            address = addr_match.group(0).strip().strip(",")

        return ContactInfo(whatsapp=whatsapp, phone=phone, address=address)

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _build_user_prompt(
        self,
        email_body: str,
        email_subject: str,
        thread_history: List[str],
    ) -> str:
        """Construct the user-facing part of the prompt."""
        history_block = ""
        if thread_history:
            formatted = "\n\n---\n\n".join(
                f"[Message {i + 1}]:\n{msg}" for i, msg in enumerate(thread_history[-5:])
            )
            history_block = f"""
=== PREVIOUS THREAD HISTORY (for context only) ===
{formatted}
=== END THREAD HISTORY ===

"""

        return (
            f"{history_block}"
            f"=== EMAIL TO CLASSIFY ===\n"
            f"Subject: {email_subject}\n\n"
            f"{email_body}\n"
            f"=== END EMAIL ===\n\n"
            f"Classify the intent of the email above. Return ONLY valid JSON."
        )

    @retry(
        retry=retry_if_exception_type((RateLimitError, APIError)),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        stop=stop_after_attempt(3),
        after=after_log(logging.getLogger(__name__), logging.WARNING),
        reraise=False,
    )
    def _call_llm_with_retry(self, user_prompt: str) -> Optional[dict]:
        """Call OpenAI with JSON mode and return parsed dict, or None on failure."""
        try:
            response = self._client.chat.completions.create(
                model=self._model,
                temperature=self._temperature,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                max_tokens=800,
            )
            content = response.choices[0].message.content or ""
            parsed: dict = json.loads(content)
            self._log.debug(
                "llm_call_ok",
                tokens_prompt=response.usage.prompt_tokens if response.usage else None,
                tokens_completion=response.usage.completion_tokens if response.usage else None,
            )
            return parsed
        except json.JSONDecodeError as exc:
            self._log.error("llm_json_parse_error", error=str(exc))
            return None
        except BadRequestError as exc:
            self._log.error("llm_bad_request", error=str(exc))
            return None
        except Exception as exc:
            self._log.error("llm_unexpected_error", error=str(exc))
            raise  # Let tenacity handle retryable errors

    def _parse_llm_response(self, raw: dict, original_text: str) -> IntentClassificationResult:
        """
        Parse and validate the LLM JSON response into an
        :class:`IntentClassificationResult`, augmenting with regex-detected
        contacts when LLM missed them.
        """
        try:
            primary_intent = IntentCategory(raw.get("primary_intent", "HUMAN_ESCALATION"))
        except ValueError:
            primary_intent = IntentCategory.HUMAN_ESCALATION

        confidence = float(raw.get("confidence", 0.5))
        confidence = max(0.0, min(1.0, confidence))

        reasoning = str(raw.get("reasoning", ""))
        secondary_intents = list(raw.get("secondary_intents", []))

        raw_contact = raw.get("contact_detected", {}) or {}
        llm_contact = ContactInfo(
            whatsapp=raw_contact.get("whatsapp"),
            phone=raw_contact.get("phone"),
            address=raw_contact.get("address"),
        )

        # Augment with regex detection to catch LLM misses
        regex_contact = self.detect_contacts(original_text)
        merged_contact = ContactInfo(
            whatsapp=llm_contact.whatsapp or regex_contact.whatsapp,
            phone=llm_contact.phone or regex_contact.phone,
            address=llm_contact.address or regex_contact.address,
        )

        # Upgrade intent if regex found contacts but LLM missed the category
        if (merged_contact.whatsapp or merged_contact.phone or merged_contact.address):
            if primary_intent == IntentCategory.INTERESTED:
                primary_intent = IntentCategory.INTERESTED_CONTACT_SHARED

        raw_flags = raw.get("flags", {}) or {}
        flags = ClassificationFlags(
            is_rejection=bool(raw_flags.get("is_rejection", False)),
            is_opt_out=bool(raw_flags.get("is_opt_out", False)),
            wants_email_only=bool(raw_flags.get("wants_email_only", False)),
            is_clarification_question=bool(raw_flags.get("is_clarification_question", False)),
            is_positive_response=bool(raw_flags.get("is_positive_response", False)),
        )

        requires_human_review = bool(raw.get("requires_human_review", False))
        if confidence < 0.5:
            requires_human_review = True

        return IntentClassificationResult(
            primary_intent=primary_intent,
            confidence=confidence,
            reasoning=reasoning,
            secondary_intents=secondary_intents,
            contact_detected=merged_contact,
            requires_human_review=requires_human_review,
            flags=flags,
            raw_response=raw,
            prompt_version=PROMPT_VERSION,
        )

    @staticmethod
    def _normalise_phone(raw: str, default_region: str = "IN") -> Optional[str]:
        """
        Normalise a raw phone string to E.164 format.

        Falls back to the cleaned raw string if phonenumbers is unavailable
        or the number is unparseable.
        """
        cleaned = re.sub(r"[\s\-.()\u00a0]", "", raw)
        if not _PHONENUMBERS_AVAILABLE:
            # Best-effort: prepend +91 for bare 10-digit Indian numbers
            if re.fullmatch(r"[6-9]\d{9}", cleaned):
                return f"+91{cleaned}"
            return cleaned if cleaned.startswith("+") else None

        try:
            parsed = phonenumbers.parse(raw, default_region)
            if phonenumbers.is_valid_number(parsed):
                return phonenumbers.format_number(parsed, PhoneNumberFormat.E164)
        except NumberParseException:
            pass
        return None

    @staticmethod
    def _fallback_result() -> IntentClassificationResult:
        """Return a safe HUMAN_ESCALATION result when classification fails."""
        return IntentClassificationResult(
            primary_intent=IntentCategory.HUMAN_ESCALATION,
            confidence=0.1,
            reasoning="Classification service failed; routing to human review.",
            requires_human_review=True,
            flags=ClassificationFlags(),
            prompt_version=PROMPT_VERSION,
        )
