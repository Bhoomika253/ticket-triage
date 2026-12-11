import json
import random
import re
import time
from typing import Any, Optional

from google import genai
from google.genai import types
from google.genai.errors import APIError
from pydantic import ValidationError

from app.config import Settings, get_settings
from app.models import TriageResult

MAX_MALFORMED_RETRIES = 3
MAX_RATE_LIMIT_RETRIES = 4
BASE_BACKOFF_SECONDS = 1.5

TRIAGE_PROMPT_TEMPLATE = """You are a senior customer support triage assistant.
Analyze the support ticket below and return ONLY a single valid JSON object (no markdown fences, no commentary) matching these exact keys and allowed values:

{{
  "category": "Billing" | "Bug report" | "Account" | "Other",
  "priority": "P1" | "P2" | "P3" | "P4",
  "sentiment": "Frustrated" | "Neutral" | "Positive",
  "team": "Payments" | "Engineering" | "Account Support" | "General Support",
  "reply": "<drafted first reply to the customer>"
}}

Classification rules:
- category:
  - "Billing": charges, double billing, refunds, promo codes, invoices, payment failures, payout or card transaction disputes.
  - "Bug report": app or website features not working (including coupon errors), app crashes, broken UI, error codes, checkout failures caused by software defects, latency/outage bugs, and data showing to the wrong user.
  - "Account": login issues, 2FA/OTP problems, locked/suspended accounts, password resets, profile/KYC verification.
  - "Other": general inquiries, feature requests, delivery/store feedback, compliments, or anything not fitting above.
- priority:
  - "P1": fraud, unauthorized access/transactions, any charge the customer does not recognise, security breach, exposure of other people's data, or widespread service outage.
  - "P2": money stuck/missing/incorrectly charged or customer's account access is blocked.
  - "P3": normal functional issue, minor bug, wrong, missing or damaged items, ordinary complaints, or standard billing/order problem with workaround or no urgent block. Never P4.
  - "P4": questions, how-to requests, suggestions, praise, positive/neutral feedback, and routine requests such as invoices or account closure.
- sentiment:
  - "Frustrated": clear emotion or pressure in the wording (anger, disappointment, urgency, "still not fixed"). Plainly stating a problem is Neutral.
  - "Neutral": matter-of-fact, calm inquiry or standard report.
  - "Positive": appreciative, polite compliment, or happy feedback.
- team:
  - "Payments": billing, charges, refunds, payouts, card/bank/payment gateway issues.
  - "Engineering": software bugs, app or website features not working (including coupon errors), crashes, outages, API/app errors, data showing to the wrong user, and security/fraud technical incidents.
  - "Account Support": logins, locked accounts, 2FA, identity verification, account permissions.
  - "General Support": general questions, feedback, order status inquiries, non-technical requests.
- reply:
  - Write a concise, empathetic, professional first reply addressed to the customer.
  - NEVER claim or imply that a refund, credit, reversal, or technical fix has already been processed or completed. Only state that we have received the report and are reviewing/investigating or escalating it.

Ticket Subject: {subject}
Ticket Body:
{body}
"""


class TriageConfigError(RuntimeError):
    """Raised when Gemini API configuration is missing or invalid."""


class TriageExecutionError(RuntimeError):
    """Raised when triage fails after exhausting retries."""


def _strip_code_fences(raw_text: str) -> str:
    text = raw_text.strip()
    fence_match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL | re.IGNORECASE)
    if fence_match:
        return fence_match.group(1).strip()
    return text


def _is_rate_limit_error(exc: Exception) -> bool:
    if isinstance(exc, APIError):
        code = getattr(exc, "code", None)
        if code == 429:
            return True
    msg = str(exc).lower()
    return any(
        token in msg
        for token in ("429", "resource_exhausted", "rate limit", "quota", "too many requests")
    )


def _compute_backoff(attempt: int) -> float:
    return BASE_BACKOFF_SECONDS * (2 ** attempt) + random.uniform(0.1, 0.6)


def build_prompt(subject: str, body: str) -> str:
    clean_subject = subject.strip() or "(No subject)"
    clean_body = body.strip()
    return TRIAGE_PROMPT_TEMPLATE.format(subject=clean_subject, body=clean_body)


def parse_and_validate_response(raw_text: Optional[str]) -> TriageResult:
    if not raw_text or not raw_text.strip():
        raise ValueError("Model returned an empty response.")
    cleaned = _strip_code_fences(raw_text)
    parsed: Any = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("Model output JSON must be an object.")
    return TriageResult.model_validate(parsed)


def triage_ticket(
    subject: str,
    body: str,
    settings: Optional[Settings] = None,
    client: Optional[genai.Client] = None,
) -> TriageResult:
    """
    Call Gemini with a single strict-JSON prompt, validate output with Pydantic,
    retry up to 3 times on malformed output, and back off on rate limits.
    """
    cfg = settings or get_settings()
    if client is None:
        if not cfg.gemini_api_key or cfg.gemini_api_key == "your_gemini_api_key_here":
            raise TriageConfigError(
                "GEMINI_API_KEY is not configured. Add a valid key to .env."
            )
        client = genai.Client(api_key=cfg.gemini_api_key)

    prompt = build_prompt(subject=subject, body=body)
    config = types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=TriageResult,
        temperature=0.1,
    )

    malformed_attempts = 0
    rate_limit_attempts = 0
    last_error: Optional[Exception] = None

    while True:
        try:
            response = client.models.generate_content(
                model=cfg.gemini_model,
                contents=prompt,
                config=config,
            )
            raw_text = getattr(response, "text", None)
            return parse_and_validate_response(raw_text)
        except (json.JSONDecodeError, ValidationError, ValueError) as exc:
            last_error = exc
            malformed_attempts += 1
            if malformed_attempts > MAX_MALFORMED_RETRIES:
                raise TriageExecutionError(
                    f"Malformed AI response after {MAX_MALFORMED_RETRIES} retries: {exc}"
                ) from exc
        except Exception as exc:
            if _is_rate_limit_error(exc):
                last_error = exc
                if rate_limit_attempts >= MAX_RATE_LIMIT_RETRIES:
                    raise TriageExecutionError(
                        f"Rate limited after {MAX_RATE_LIMIT_RETRIES} backoff attempts: {exc}"
                    ) from exc
                delay = _compute_backoff(rate_limit_attempts)
                rate_limit_attempts += 1
                time.sleep(delay)
                continue
            raise TriageExecutionError(f"Gemini API request failed: {exc}") from exc
