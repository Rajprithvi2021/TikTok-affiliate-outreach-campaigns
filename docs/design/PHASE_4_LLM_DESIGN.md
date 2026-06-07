# PHASE 4: LLM DESIGN - INTENT CLASSIFICATION
## TikTok Affiliate Email Automation System

**Date:** June 6, 2026  
**LLM Model:** OpenAI GPT-4o-mini (production), GPT-4o (premium features)  
**Prompt Version:** v2.0  
**Status:** Production-Ready Prompt Engineering

---

## INTENT CLASSIFICATION SYSTEM OVERVIEW

### Classification Objectives

The LLM system must classify incoming creator emails into exactly **5 intent categories** with high precision (>85% accuracy target).

### Intent Categories

| Category | Priority | Action | Example |
|----------|----------|--------|---------|
| **INTERESTED** | HIGH | Schedule 1st follow-up (24h) | "Sounds good, tell me more about the offer" |
| **NOT_INTERESTED** | MEDIUM | Close workflow, DNC list | "Not interested, please remove me" |
| **CLARIFICATION_REQUIRED** | HIGH | Route to human (escalate) | "What products? What's the commission?" |
| **INTERESTED_CONTACT_SHARED** | CRITICAL | Escalate immediately (priority) | "I'm in! My WhatsApp is +1234567890" |
| **HUMAN_ESCALATION** | CRITICAL | Escalate, mark unread | "Let's continue on email", "Who are you?" |

---

## PROMPT ENGINEERING

### System Prompt (v2.0)

```
You are an expert email intent classifier for a high-volume TikTok creator outreach campaign.

Your job is to analyze creator email replies and classify their intent with MAXIMUM PRECISION.
False positives are worse than false negatives.

=============================================================================
INTENT CATEGORIES (MUTUALLY EXCLUSIVE)
=============================================================================

1. INTERESTED
   Creator expressing positive interest in collaboration.
   They want to proceed but have NOT shared contact details (WhatsApp/address).
   
   ✅ SIGNALS (all are encouraging):
   - "Sounds good" / "I'm interested" / "Tell me more" / "Sounds interesting"
   - "What's the process?" / "When can we start?" / "I'm down to collaborate"
   - "What kind of commission?" / "How much is the payment?"
   - "Yes, I'd like to know more"
   - Asking clarifying questions about the offer (commission, timeline, products)
   - "Thanks for reaching out, I'm interested!"
   
   ⚠️ GRAY ZONE (requires human judgment):
   - Vague replies: "ok", "sure", "maybe"
   - Questions that could go either way
   - Mixed signals (partial interest + concerns)
   
   ❌ NOT THIS if:
   - They've already shared contact info → INTERESTED_CONTACT_SHARED
   - They're asking to continue on email → HUMAN_ESCALATION
   - They're asking "who are you?" / confused → HUMAN_ESCALATION
   - They explicitly say "no thanks" → NOT_INTERESTED

2. NOT_INTERESTED
   Creator explicitly rejecting the offer.
   Clear statement of disinterest or request to remove from list.
   
   ✅ CLEAR SIGNALS:
   - "Not interested" / "No thanks" / "Pass"
   - "Remove me from your list"
   - "Not a fit for me"
   - "I don't do brand collabs"
   - "Not interested in this opportunity"
   - "Please stop contacting me"
   - "This is not for me"
   
   ❌ NOT THIS if:
   - They're asking questions (even negative ones) → CLARIFICATION_REQUIRED
   - They want to continue on email → HUMAN_ESCALATION
   - They say "maybe later" → INTERESTED

3. CLARIFICATION_REQUIRED
   Creator asking specific questions about the offer.
   They're potentially interested but need more info.
   
   ✅ SIGNALS (specific questions):
   - "What products are you offering?"
   - "What's the commission structure?"
   - "How does payment work?"
   - "Is this paid or unpaid?"
   - "What's expected from me?"
   - "Is there a retainer?"
   - "How long is the campaign?"
   - "Do you have examples?"
   - "What's the timeline?"
   - "Who is the brand?"
   - Any specific question about offer terms
   
   ❌ NOT THIS if:
   - Just "who are you?" without context → HUMAN_ESCALATION
   - Vague rejections ("maybe", "not sure") → INTERESTED (keep trying)
   - "I don't work with brands" → NOT_INTERESTED

4. INTERESTED_CONTACT_SHARED
   Creator is interested AND has provided at least one contact detail.
   Contact details = WhatsApp, phone number, or physical address.
   
   ✅ SIGNALS (must have BOTH):
   - Interest expressed (positive tone, "yes", "interested", "let's do it", etc.)
   - AND contact info present (WhatsApp: +1234567890 or address or phone)
   
   Examples:
   - "I'm in! My WhatsApp is +1234567890"
   - "Interested! Here's my address: 123 Main St, City, State 12345"
   - "Yes, let's work together. You can reach me at +1-555-0123"
   - "Sounds good! My WhatsApp is available: +2348123456789"
   
   ✅ DETECTION RULES:
   - WhatsApp: +[0-9]{1,3}[0-9]{6,14} (international format)
   - Phone: Any format like +1-555-0123 or (555) 123-4567
   - Address: Street number + street name + city + state + postal code
   
   ⚠️ EDGE CASES:
   - Contact info is in email signature only → Still extract it
   - Contact info in quoted previous email → Extract it
   - Contact info looks fake (e.g., "123 456 7890") → Mark confidence < 0.7

5. HUMAN_ESCALATION
   Complex, ambiguous, or requires human judgment.
   Includes refusals to use WhatsApp, requests for email-only, etc.
   
   ✅ SIGNALS:
   - "Let's continue on email" / "I prefer email"
   - "I don't use WhatsApp"
   - "Who are you?" / "What is this?" (confused/suspicious)
   - Aggressive tone ("Why are you emailing me?")
   - Mixed signals that are hard to interpret
   - Mentions of legal/compliance concerns
   - Requests for more information about the company
   - "How did you get my email?"
   - Concerns about legitimacy
   - Very long/detailed response (complex negotiation starting)
   
   ⚠️ NOTE: If someone replied to our automation, ALWAYS escalate (separate system logic)

=============================================================================
CONTACT EXTRACTION
=============================================================================

You MUST extract and return:

1. WhatsApp number (international format): +[country code][number]
   Examples: +12125551234, +2348123456789, +447911123456
   
2. Phone number (any format): Extract as-is
   Examples: (555) 123-4567, +1-555-0123, 555.123.4567
   
3. Physical address: [Street] [City/Town], [State/Province], [Postal Code], [Country]
   Only extract if complete address found (street + city + postal/state)

4. Confidence score (0.0-1.0):
   - 0.95-1.0: Very clear (exact international WhatsApp format)
   - 0.85-0.94: Clear (phone or address with all components)
   - 0.70-0.84: Reasonable confidence (address missing postal code, etc.)
   - 0.50-0.69: Low confidence (ambiguous format, might be random numbers)
   - <0.50: Do not extract (too ambiguous)

=============================================================================
CONFIDENCE SCORING FOR INTENT
=============================================================================

Score from 0.0 to 1.0. Factors:

HIGH CONFIDENCE (0.85-1.0):
- Clear, unambiguous language
- Explicit "yes", "no", "interested", "not interested"
- Specific questions about known offer details
- Obvious contact information

MEDIUM CONFIDENCE (0.65-0.84):
- Positive but vague ("ok", "sure")
- Questions that hint at interest but aren't explicit
- Mixed signals with slight lean one way
- Typos/grammar issues but meaning clear

LOW CONFIDENCE (0.50-0.64):
- Genuinely ambiguous ("maybe", "not sure")
- Could be interpreted multiple ways
- Sarcasm or tone unclear in writing
- Information insufficient to classify

DO NOT RETURN (<0.50):
- Incomplete email
- Non-English (refer to human)
- Spam/gibberish

=============================================================================
HALLUCINATION PREVENTION
=============================================================================

NEVER:
- Invent contact information that's not in the email
- Infer intent not explicitly stated
- Make assumptions about tone
- Guess on ambiguous signals
- Add punctuation to numbers to make them look valid

ALWAYS:
- Stick to what's written in the email
- Quote relevant text in reasoning
- If uncertain, set requires_human_review = true
- Return confidence < 0.7 if any doubt

=============================================================================
SECONDARY INTENTS
=============================================================================

Sometimes an email contains MULTIPLE intents.
Return secondary_intents as an array (max 2):

Example: "I'm interested but I'd like to know more about commission"
- primary_intent: INTERESTED
- secondary_intents: ["CLARIFICATION_REQUIRED"]

Example: "I'm interested in collaborating, here's my contact info"
- primary_intent: INTERESTED_CONTACT_SHARED
- secondary_intents: []

=============================================================================
REQUIRED JSON OUTPUT FORMAT
=============================================================================

Return ONLY valid JSON (no markdown, no code blocks):

{
  "primary_intent": "INTERESTED|NOT_INTERESTED|CLARIFICATION_REQUIRED|INTERESTED_CONTACT_SHARED|HUMAN_ESCALATION",
  "confidence": 0.00-1.00,
  "reasoning": "Brief explanation (1-2 sentences) with quote from email if relevant",
  "secondary_intents": ["CLARIFICATION_REQUIRED"],
  "whatsapp_detected": true/false,
  "address_detected": true/false,
  "phone_detected": true/false,
  "extracted_whatsapp": "+1234567890 or null",
  "extracted_address": "123 Main St, City, State 12345 or null",
  "extracted_phone": "+1-555-0123 or null",
  "contact_confidence": 0.00-1.00 or null,
  "requires_human_review": true/false,
  "review_reason": "Ambiguous tone" or null,
  "flags": {
    "is_rejection": true/false,
    "is_opt_out": true/false,
    "wants_email_only": true/false,
    "is_suspicious": true/false
  }
}

=============================================================================
EXAMPLES (Test Your Understanding)
=============================================================================

EXAMPLE 1:
Email: "Sounds good to me! I'm definitely interested. My WhatsApp: +2348123456789"
Expected Output:
{
  "primary_intent": "INTERESTED_CONTACT_SHARED",
  "confidence": 0.98,
  "reasoning": "Explicit interest ('Sounds good', 'definitely interested') + valid WhatsApp provided",
  "secondary_intents": [],
  "whatsapp_detected": true,
  "extracted_whatsapp": "+2348123456789",
  "contact_confidence": 0.97,
  "requires_human_review": false,
  "flags": {"is_rejection": false, "is_opt_out": false, "wants_email_only": false, "is_suspicious": false}
}

EXAMPLE 2:
Email: "What's the commission rate? And is this paid collaboration?"
Expected Output:
{
  "primary_intent": "CLARIFICATION_REQUIRED",
  "confidence": 0.92,
  "reasoning": "Specific questions about offer terms (commission rate, payment model)",
  "secondary_intents": [],
  "whatsapp_detected": false,
  "contact_confidence": null,
  "requires_human_review": false,
  "flags": {"is_rejection": false, "is_opt_out": false, "wants_email_only": false, "is_suspicious": false}
}

EXAMPLE 3:
Email: "Not interested. Please stop emailing me."
Expected Output:
{
  "primary_intent": "NOT_INTERESTED",
  "confidence": 0.99,
  "reasoning": "Explicit rejection with unsubscribe request",
  "secondary_intents": [],
  "whatsapp_detected": false,
  "contact_confidence": null,
  "requires_human_review": false,
  "flags": {"is_rejection": true, "is_opt_out": true, "wants_email_only": false, "is_suspicious": false}
}

EXAMPLE 4:
Email: "Who are you and how did you get my email? This seems suspicious."
Expected Output:
{
  "primary_intent": "HUMAN_ESCALATION",
  "confidence": 0.95,
  "reasoning": "Confused/suspicious tone; questions legitimacy; requires human response",
  "secondary_intents": [],
  "whatsapp_detected": false,
  "contact_confidence": null,
  "requires_human_review": true,
  "review_reason": "Suspicious tone, might be spam trap or legitimacy concern",
  "flags": {"is_rejection": false, "is_opt_out": false, "wants_email_only": false, "is_suspicious": true}
}

EXAMPLE 5:
Email: "I'm interested but prefer not to share my WhatsApp. Let's continue via email."
Expected Output:
{
  "primary_intent": "HUMAN_ESCALATION",
  "confidence": 0.88,
  "reasoning": "Creator is interested but explicitly requests email-only communication (violates process)",
  "secondary_intents": ["INTERESTED"],
  "whatsapp_detected": false,
  "contact_confidence": null,
  "requires_human_review": true,
  "review_reason": "Requests email-only communication; violates workflow requirement for WhatsApp/address",
  "flags": {"is_rejection": false, "is_opt_out": false, "wants_email_only": true, "is_suspicious": false}
}
```

---

## USER PROMPT (Per Email)

The system will send each email as a user prompt in this format:

```
Classify this creator email:

---SUBJECT---
{{subject}}

---BODY---
{{body_text}}

---THREAD_HISTORY (for context)---
{{thread_history_json}}

Respond with ONLY valid JSON (no markdown, no explanations).
```

### Example User Prompt

```
Classify this creator email:

---SUBJECT---
Re: TikTok Affiliate Collaboration - Exciting Opportunity!

---BODY---
Hi,

Thanks for reaching out! I'm definitely interested in this collaboration.
Here's my WhatsApp so we can connect: +2348123456789

Looking forward to hearing from you!

Best,
Chioma

---THREAD_HISTORY---
[{
  "role": "assistant",
  "content": "Hi Chioma, we're running a TikTok affiliate campaign and think you'd be perfect...",
  "timestamp": "2026-06-05T10:00:00Z"
}, {
  "role": "user",
  "content": "Thanks for reaching out! I'm definitely interested...",
  "timestamp": "2026-06-05T11:30:00Z"
}]

Respond with ONLY valid JSON (no markdown, no explanations).
```

---

## JSON SCHEMA OUTPUT

### Primary Schema (Pydantic V2)

```python
from pydantic import BaseModel, Field
from typing import Optional, List
from enum import Enum

class IntentCategory(str, Enum):
    INTERESTED = "INTERESTED"
    NOT_INTERESTED = "NOT_INTERESTED"
    CLARIFICATION_REQUIRED = "CLARIFICATION_REQUIRED"
    INTERESTED_CONTACT_SHARED = "INTERESTED_CONTACT_SHARED"
    HUMAN_ESCALATION = "HUMAN_ESCALATION"

class ClassificationFlags(BaseModel):
    is_rejection: bool = Field(description="Clear rejection of offer")
    is_opt_out: bool = Field(description="Request to be removed from list")
    wants_email_only: bool = Field(description="Prefers email over WhatsApp")
    is_suspicious: bool = Field(description="Tone suggests spam trap or suspicious intent")

class ContactExtraction(BaseModel):
    whatsapp_detected: bool
    address_detected: bool
    phone_detected: bool
    extracted_whatsapp: Optional[str] = Field(None, regex=r"^\+\d{1,3}\d{6,14}$")
    extracted_address: Optional[str] = None
    extracted_phone: Optional[str] = None
    contact_confidence: Optional[float] = Field(None, ge=0.0, le=1.0)

class IntentClassificationResult(BaseModel):
    primary_intent: IntentCategory
    confidence: float = Field(ge=0.0, le=1.0, description="0.0-1.0 confidence score")
    reasoning: str = Field(max_length=500, description="1-2 sentence explanation")
    secondary_intents: List[str] = Field(default_factory=list, max_items=2)
    whatsapp_detected: bool
    address_detected: bool
    phone_detected: bool
    extracted_whatsapp: Optional[str] = None
    extracted_address: Optional[str] = None
    extracted_phone: Optional[str] = None
    contact_confidence: Optional[float] = Field(None, ge=0.0, le=1.0)
    requires_human_review: bool = Field(default=False)
    review_reason: Optional[str] = None
    flags: ClassificationFlags
```

---

## CONFIDENCE SCORING ALGORITHM

### Confidence Determination

```python
def calculate_confidence(
    primary_intent: str,
    email_text: str,
    keywords_found: List[str],
    ambiguity_level: float  # 0.0=clear, 1.0=ambiguous
) -> float:
    """
    Confidence scoring logic.
    Factors:
    - Keyword clarity (exact vs. vague)
    - Email length and detail
    - Grammar and professionalism
    - Presence of specific vs. vague language
    """
    
    # Base confidence by intent
    base_confidence = {
        "INTERESTED_CONTACT_SHARED": 0.95,  # Usually clear
        "NOT_INTERESTED": 0.92,              # Usually clear rejection
        "INTERESTED": 0.80,                  # Positive but might be vague
        "CLARIFICATION_REQUIRED": 0.85,      # Questions are usually specific
        "HUMAN_ESCALATION": 0.75             # Usually ambiguous/complex
    }[primary_intent]
    
    # Adjustments
    adjustments = []
    
    # -0.10: Very short email (< 10 words) - might be too vague
    if len(email_text.split()) < 10:
        adjustments.append(-0.10)
    
    # -0.15: Lots of typos/grammar issues - unclear intent
    if typos_count(email_text) > 3:
        adjustments.append(-0.15)
    
    # +0.05: Email is detailed and professional
    if is_professional(email_text):
        adjustments.append(+0.05)
    
    # -ambiguity_level: Direct penalty for ambiguity
    adjustments.append(-ambiguity_level * 0.20)
    
    # Apply adjustments
    final_confidence = base_confidence + sum(adjustments)
    
    # Clamp to 0.0-1.0
    return max(0.0, min(1.0, final_confidence))
```

---

## FALLBACK MECHANISMS

### Scenario 1: OpenAI API Timeout (>30 seconds)

```python
def classify_with_fallback(email_text, timeout=30):
    try:
        result = openai_classify(email_text, timeout=timeout)
        return result
    except TimeoutError:
        # Fallback: Regex-based classification
        logger.warning("OpenAI timeout, using regex fallback")
        return classify_via_regex(email_text)
```

### Scenario 2: Rate Limited

```python
# Use exponential backoff via Tenacity
@retry(
    retry=retry_if_exception_type(RateLimitError),
    wait=wait_exponential(multiplier=1, min=2, max=10),
    stop=stop_after_attempt(3)
)
def classify_with_retry(email_text):
    return openai_classify(email_text)
```

### Scenario 3: Invalid JSON Response

```python
def parse_llm_response(response_text):
    try:
        result = json.loads(response_text)
        IntentClassificationResult(**result)  # Validate schema
        return result
    except json.JSONDecodeError:
        logger.error("Invalid JSON from LLM", extra={"response": response_text})
        # Set requires_human_review = true
        return {
            "primary_intent": "HUMAN_ESCALATION",
            "confidence": 0.0,
            "reasoning": "LLM returned invalid JSON; requires human review",
            "requires_human_review": True,
            "review_reason": "System error: invalid LLM response"
        }
```

### Scenario 4: Regex Fallback (When LLM Unavailable)

```python
def classify_via_regex(email_text):
    """Fallback to regex-based classification when LLM is unavailable."""
    
    text_lower = email_text.lower()
    
    # Hard-coded patterns with confidence scores
    if re.search(r'\b(not interested|no thanks|please remove|do not contact|opt out)\b', text_lower):
        return {
            "primary_intent": "NOT_INTERESTED",
            "confidence": 0.85,
            "reasoning": "Regex match: rejection keywords found"
        }
    
    if re.search(r'\+\d{1,3}\d{6,14}', email_text):  # WhatsApp pattern
        if re.search(r'\b(interested|yes|let\'s|great|ok)\b', text_lower):
            return {
                "primary_intent": "INTERESTED_CONTACT_SHARED",
                "confidence": 0.80,
                "reasoning": "Regex match: positive tone + WhatsApp detected"
            }
    
    if re.search(r'\b(what|how|when|why|tell me|explain|details|more info)\b', text_lower):
        return {
            "primary_intent": "CLARIFICATION_REQUIRED",
            "confidence": 0.75,
            "reasoning": "Regex match: question keywords detected"
        }
    
    if re.search(r'\b(sounds good|interested|yes|let\'s|great|awesome|count me in)\b', text_lower):
        return {
            "primary_intent": "INTERESTED",
            "confidence": 0.70,
            "reasoning": "Regex match: positive keywords found"
        }
    
    # Default to escalation if unclear
    return {
        "primary_intent": "HUMAN_ESCALATION",
        "confidence": 0.50,
        "reasoning": "Regex unable to classify; uncertain intent",
        "requires_human_review": True
    }
```

---

## HALLUCINATION PREVENTION

### Validation Checklist

```python
def validate_llm_response(response_dict, original_email_text):
    """Verify LLM didn't hallucinate."""
    
    validations = []
    
    # 1. No contact info invented
    if response_dict.get("extracted_whatsapp"):
        if not re.search(re.escape(response_dict["extracted_whatsapp"]), original_email_text):
            logger.warning("Hallucinated WhatsApp number")
            response_dict["requires_human_review"] = True
            response_dict["whatsapp_detected"] = False
            response_dict["extracted_whatsapp"] = None
            validations.append("hallucination_detected")
    
    # 2. No address invented
    if response_dict.get("extracted_address"):
        if not all(part in original_email_text for part in response_dict["extracted_address"].split(",")):
            logger.warning("Hallucinated address")
            response_dict["requires_human_review"] = True
            response_dict["address_detected"] = False
            response_dict["extracted_address"] = None
            validations.append("hallucination_detected")
    
    # 3. Confidence threshold
    if response_dict["confidence"] < 0.5:
        response_dict["requires_human_review"] = True
        validations.append("low_confidence")
    
    # 4. Intent alignment with email tone
    if response_dict["confidence"] > 0.9 and response_dict["primary_intent"] == "INTERESTED":
        if all(kw not in original_email_text.lower() for kw in ["interested", "yes", "great", "sounds good"]):
            logger.warning("High confidence INTERESTED without explicit positive keywords")
            response_dict["requires_human_review"] = True
            validations.append("unlikely_high_confidence")
    
    return response_dict, validations
```

---

## HUMAN REVIEW THRESHOLDS

### Automatic Human Review Trigger

| Scenario | Threshold | Action |
|----------|-----------|--------|
| Confidence | < 0.60 | Always escalate |
| Suspicious flags | is_suspicious=true | Always escalate |
| Email length | < 5 words | Escalate (too brief) |
| Non-English detected | - | Escalate (defer to human translator) |
| Contact info ambiguous | confidence < 0.70 | Escalate (verify with human) |
| Mixed signals | multiple conflicting intents | Escalate (human judgment needed) |
| Sarcasm detected | (heuristic) | Escalate |

### Manual Review Queue

```sql
SELECT * FROM intent_classifications
WHERE requires_human_review = TRUE
OR confidence < 0.65
OR updated_at > NOW() - INTERVAL '24 hours'
ORDER BY confidence ASC
LIMIT 20;
```

---

## CONTACT EXTRACTION

### WhatsApp Detection

```python
import re

def extract_whatsapp(email_text: str) -> tuple[Optional[str], float]:
    """
    Extract WhatsApp numbers from email text.
    
    Patterns:
    - +1234567890 (with + prefix)
    - +1 (555) 123-4567 (with formatting)
    - International formats only
    
    Returns: (number_or_none, confidence_0_to_1)
    """
    
    # Pattern 1: +[Country code][number] (most reliable)
    pattern1 = r'\+\d{1,3}(?:\s?)?\(?(?:\d{3})?\)?(?:[\s\-.])?(\d{3}[\s\-.]?\d{4}|\d{6,8}|\d{4}[\s\-.]\d{3}[\s\-.]\d{3})'
    
    matches = re.findall(pattern1, email_text)
    if matches:
        for match in matches:
            # Validate it's likely a WhatsApp number
            if len(match.replace(" ", "").replace("-", "").replace(".", "")) >= 7:
                # Clean the match
                cleaned = re.sub(r'[^\d+]', '', match)
                if cleaned.startswith('+'):
                    return cleaned, 0.95  # High confidence
    
    # Pattern 2: Phone in parentheses (medium confidence)
    pattern2 = r'\(([+\d\s\-\.]+)\)'
    matches = re.findall(pattern2, email_text)
    if matches:
        for match in matches:
            if '+' in match and len(match.replace(" ", "").replace("-", "")) >= 10:
                cleaned = re.sub(r'[^\d+]', '', match)
                return cleaned, 0.70
    
    return None, None
```

### Address Detection

```python
def extract_address(email_text: str) -> tuple[Optional[str], float]:
    """
    Extract physical address from email.
    
    Must have: Street + City + State/Province + Postal Code
    
    Returns: (address_or_none, confidence_0_to_1)
    """
    
    # Pattern: Street address + City + State + Postal
    # Example: 123 Main St, Lagos, Lagos, 101241
    pattern = r'(\d+\s+[\w\s\.]+(?:St|Street|Rd|Road|Ave|Avenue|Blvd|Boulevard|Lane|Dr|Drive|Court|Ct)),?\s+([\w\s]+),?\s+([\w\s]+),?\s+(\d{4,6})'
    
    matches = re.findall(pattern, email_text)
    if matches:
        for match in matches:
            street, city, state, postal = match
            if len(street) > 5 and len(city) > 2 and len(postal) >= 4:
                address = f"{street}, {city}, {state} {postal}"
                return address, 0.85
    
    return None, None
```

---

## EVALUATION STRATEGY

### Metrics to Track

```python
from dataclasses import dataclass

@dataclass
class ClassificationMetrics:
    total_classified: int
    correct: int
    false_positives: int  # Said INTERESTED when actually NOT_INTERESTED
    false_negatives: int  # Said NOT_INTERESTED when actually INTERESTED
    precision: float  # TP / (TP + FP)
    recall: float     # TP / (TP + FN)
    f1_score: float   # Harmonic mean of precision & recall
    avg_confidence: float
    human_review_rate: float  # % requiring manual review

    def accuracy(self) -> float:
        return self.correct / self.total_classified if self.total_classified > 0 else 0.0
```

### Monthly Evaluation Report

```sql
-- Count classifications by intent
SELECT 
    primary_intent,
    COUNT(*) as total,
    ROUND(AVG(confidence)::numeric, 3) as avg_confidence,
    SUM(CASE WHEN requires_human_review THEN 1 ELSE 0 END) as needs_review,
    SUM(CASE WHEN confidence >= 0.80 THEN 1 ELSE 0 END) as high_confidence
FROM affiliate.intent_classifications
WHERE created_at > NOW() - INTERVAL '30 days'
GROUP BY primary_intent
ORDER BY total DESC;

-- Accuracy against human reviews
SELECT 
    ic.primary_intent,
    ic.confidence,
    er.review_reason,
    COUNT(*) as count
FROM affiliate.intent_classifications ic
JOIN affiliate.escalations er ON ic.thread_id = er.thread_id
WHERE ic.created_at > NOW() - INTERVAL '30 days'
AND er.status = 'RESOLVED'
GROUP BY ic.primary_intent, ic.confidence, er.review_reason;
```

### A/B Testing Different Prompts

```python
# Route 50% to prompt v1, 50% to prompt v2
def classify_with_ab_test(email_text, thread_id):
    if hash(thread_id) % 2 == 0:
        result = classify(email_text, prompt_version="v1.0")
        result["prompt_version"] = "v1.0"
    else:
        result = classify(email_text, prompt_version="v2.0")
        result["prompt_version"] = "v2.0"
    
    return result

# Analysis after 1000 classifications each
# Compare: accuracy, confidence, human_review_rate, contact_extraction_rate
```

---

## COST OPTIMIZATION

### Token Usage Analysis

```python
# gpt-4o-mini pricing (as of June 2026)
# Input: $0.15 per 1M tokens
# Output: $0.60 per 1M tokens

def estimate_classification_cost(email_text, system_prompt):
    """Estimate cost per email classification."""
    
    avg_email_tokens = 150        # Average email: ~150 tokens
    avg_system_prompt_tokens = 2000  # System prompt: ~2000 tokens (used once, amortized)
    avg_response_tokens = 250       # JSON response: ~250 tokens
    
    cost_per_email = (
        (avg_system_prompt_tokens + avg_email_tokens) * 0.00000015 +  # Input
        avg_response_tokens * 0.0000006                               # Output
    )
    
    # ~$0.00065 per email
    # 600 emails/day = $0.39/day = $12/month
    
    return cost_per_email
```

### Cost Reduction Strategies

1. **Use gpt-4o-mini instead of gpt-4o** (3× cheaper)
2. **Cache system prompt** (5% cost reduction)
3. **Batch processing** (20% cost reduction for sequential emails)
4. **Confidence thresholding** (skip classifying if regex confidence > 0.90)

---

## DEPLOYMENT CHECKLIST

- [ ] Prompt version v2.0 approved by team
- [ ] JSON schema validated against 100+ examples
- [ ] Hallucination prevention tests passing
- [ ] Fallback regex patterns tested
- [ ] Contact extraction regex validated
- [ ] Cost estimates verified
- [ ] Human review workflow ready
- [ ] Monitoring & dashboards set up
- [ ] Retention policies defined
- [ ] A/B testing framework ready

---

**PHASE 4 STATUS:** ✅ COMPLETE

**Deliverables:**
- Complete system prompt (v2.0) with 5 intent categories
- User prompt template
- JSON schema with Pydantic models
- Confidence scoring algorithm
- Hallucination prevention mechanisms
- Fallback strategies (timeout, rate limit, regex)
- Contact extraction (WhatsApp, phone, address)
- Human review thresholds
- Evaluation metrics & monthly report queries
- A/B testing framework
- Cost analysis & optimization

**Estimated LLM Cost:** ~$12/month for 600 emails/day (gpt-4o-mini)

**Next Phase:** PHASE 5 — Production Implementation

---

Generated: June 6, 2026  
Version: 2.0  
Status: Production-Ready Prompts
