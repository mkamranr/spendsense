"""The single place that decides whether data may go to an AI provider, and what it
looks like when it does (spec §9.6). Every AI feature goes through ``gate`` and the
payload builders here; nothing else builds model input from user data.

Never sent: statement files, card names or numbers, account numbers, the user's name or
email, dates, transaction IDs, or anything about other users.
"""

import re
from dataclasses import dataclass
from decimal import Decimal

from app.categorization.text import strip_tail, tokens
from app.llm.network import effective_type
from app.models import AIProvider, Transaction, UserAISettings

FEATURES = ("categorization", "insights", "merchant_names", "assistant")

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_LONG_NUMBER = re.compile(r"\d[\d\s-]{3,}\d")  # card, account, phone, reference numbers
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{10,30}\b")


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str = ""
    destination: str = ""  # local | cloud


def gate(settings: UserAISettings | None, provider: AIProvider | None, feature: str) -> Decision:
    if settings is None or not settings.ai_enabled:
        return Decision(False, "AI features are turned off.")
    if provider is None or not provider.is_enabled:
        return Decision(False, "No AI provider is enabled.")
    if settings.privacy_level == "never":
        return Decision(False, "Your privacy setting doesn't allow sending data to AI.")
    where = effective_type(provider.provider_type, provider.base_url)
    if where == "cloud":
        if settings.privacy_level != "cloud":
            return Decision(False, f"{provider.provider_name} is a cloud service, and your privacy setting allows local AI only.", where)
        if settings.cloud_consent_at is None:
            return Decision(False, "Cloud AI needs your explicit consent first.", where)
    if feature == "categorization" and not settings.feature_categorization:
        return Decision(False, "AI categorization is turned off.", where)
    if feature == "assistant" and not settings.feature_assistant:
        return Decision(False, "The AI assistant is turned off.", where)
    if feature == "merchant_names" and not settings.feature_merchant_names:
        return Decision(False, "AI merchant naming is turned off.", where)
    if feature == "insights":
        if not settings.feature_insights:
            return Decision(False, "AI insights are turned off.", where)
        if not settings.allow_aggregates:
            return Decision(False, "Your privacy setting doesn't allow sending aggregated spending figures.", where)
    return Decision(True, "", where)


def mask(text: str) -> str:
    text = _EMAIL.sub("[email]", text or "")
    text = _IBAN.sub("[account]", text)
    return _LONG_NUMBER.sub("#", text)


def describe(txn: Transaction, sharing: str) -> str:
    """Anonymized = the cleaned merchant words only (no numbers, references or branch
    locations). Full = the original description with long numbers and emails masked."""
    if sharing == "full":
        return mask(txn.original_description)[:120]
    words = [t for t in strip_tail(tokens(txn.original_description)) if not any(c.isdigit() for c in t)]
    return " ".join(words[:6]) or "UNKNOWN"


def categorization_payload(txns: list[Transaction], categories: list[dict], sharing: str) -> dict:
    """``categories``: [{"code", "name", "group"}]. Transactions are indexed, not identified."""
    return {
        "categories": categories,
        "transactions": [
            {
                "i": i,
                "description": describe(t, sharing),
                "amount": float((t.amount or Decimal(0)).quantize(Decimal("0.01"))),
                "currency": t.currency,
                "type": "credit (refund)" if t.direction == "credit" else "purchase",
            }
            for i, t in enumerate(txns)
        ],
    }
