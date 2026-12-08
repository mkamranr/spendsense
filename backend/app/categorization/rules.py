"""User rule validation and matching (spec §8.3)."""

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from app.models.categorization_rule import MATCH_TYPES, CategorizationRule

TEXT_TYPES = ("exact", "contains", "starts_with", "ends_with", "regex")
# Nested quantifiers like (a+)+ can backtrack catastrophically.
_NESTED_QUANTIFIER = re.compile(r"\((?:[^()\\]|\\.)*[+*}](?:[^()\\]|\\.)*\)\s*[+*{]")


class RuleError(ValueError):
    pass


@dataclass(frozen=True)
class TxnView:
    """What rules can see about a transaction."""

    description: str
    merchant_id: uuid.UUID | None
    merchant_name: str | None
    merchant_country: str | None
    amount: Decimal | None


def _norm(s: str | None) -> str:
    return re.sub(r"\s+", " ", (s or "").upper()).strip()


def validate(match_type: str, match_value: str | None, merchant_id: uuid.UUID | None,
             min_amount: Decimal | None, max_amount: Decimal | None) -> str | None:
    """Returns the cleaned match value or raises RuleError with a user-facing message."""
    if match_type not in MATCH_TYPES:
        raise RuleError("Unknown match type.")
    if min_amount is not None and max_amount is not None and min_amount > max_amount:
        raise RuleError("The minimum amount is larger than the maximum.")
    if match_type == "merchant":
        if not merchant_id:
            raise RuleError("Choose a merchant.")
        return None
    value = (match_value or "").strip()
    if not value:
        raise RuleError("Enter the text to match.")
    if match_type == "country":
        if not re.fullmatch(r"[A-Za-z]{2}", value):
            raise RuleError("Use a two-letter country code, such as AE or PK.")
        return value.upper()
    if match_type == "regex":
        if len(value) > 200:
            raise RuleError("Regular expressions are limited to 200 characters.")
        if _NESTED_QUANTIFIER.search(value):
            raise RuleError("This pattern has nested repetition, which can be very slow. Simplify it.")
        try:
            re.compile(value, re.I)
        except re.error as exc:
            raise RuleError(f"Invalid regular expression: {exc.msg}.") from exc
        return value
    return value[:200]


def compile_rule(rule: CategorizationRule) -> Callable[[TxnView], bool]:
    mt, value = rule.match_type, _norm(rule.match_value)
    lo, hi = rule.min_amount, rule.max_amount
    rx = re.compile(rule.match_value or "", re.I) if mt == "regex" else None

    def text_ok(t: TxnView) -> bool:
        for target in (_norm(t.description), _norm(t.merchant_name)):
            if not target:
                continue
            if (
                (mt == "exact" and target == value)
                or (mt == "contains" and value in target)
                or (mt == "starts_with" and target.startswith(value))
                or (mt == "ends_with" and target.endswith(value))
                or (mt == "regex" and rx is not None and rx.search(target))
            ):
                return True
        return False

    def matches(t: TxnView) -> bool:
        if lo is not None and (t.amount is None or t.amount < lo):
            return False
        if hi is not None and (t.amount is None or t.amount > hi):
            return False
        if mt == "merchant":
            return t.merchant_id is not None and t.merchant_id == rule.merchant_id
        if mt == "country":
            return (t.merchant_country or "") == value
        return text_ok(t)

    return matches


def describe(rule: CategorizationRule, merchant_name: str | None = None) -> str:
    amount = ""
    if rule.min_amount is not None and rule.max_amount is not None:
        amount = f" and amount {rule.min_amount:g}–{rule.max_amount:g}"
    elif rule.min_amount is not None:
        amount = f" and amount ≥ {rule.min_amount:g}"
    elif rule.max_amount is not None:
        amount = f" and amount ≤ {rule.max_amount:g}"
    base = {
        "exact": f"description is “{rule.match_value}”",
        "contains": f"description contains “{rule.match_value}”",
        "starts_with": f"description starts with “{rule.match_value}”",
        "ends_with": f"description ends with “{rule.match_value}”",
        "regex": f"description matches /{rule.match_value}/",
        "merchant": f"merchant is {merchant_name or 'a merchant'}",
        "country": f"merchant country is {rule.match_value}",
    }[rule.match_type]
    return base + amount
