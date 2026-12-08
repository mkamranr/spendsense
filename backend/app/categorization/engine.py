"""Layered, LLM-independent categorization (spec §8.1).

  1. Manual category on the transaction        → never touched by the engine
  2. User rules (lowest priority number first) → source "user_rule"
  3. Learned: the user set this merchant to the same category on their two most
     recent manual corrections                 → source "learned"
  4. Built-in merchant database                → source "merchant"
  5. Keyword / transaction-type patterns       → source "keyword"
  6. Optional LLM, batched afterwards by ai_service for what's still uncategorized → "llm"
  7. Nothing matched                           → uncategorized
Card payments are never categorized: they are not spending.
"""

import uuid
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.categorization.keywords import TYPE_CATEGORY, keyword_category
from app.categorization.rules import TxnView, compile_rule
from app.models import CategorizationRule, Category, Merchant, ReviewStatus, Transaction, TransactionType

CONFIDENCE = {
    "user_rule": Decimal("0.99"),
    "learned": Decimal("0.90"),
    "merchant": Decimal("0.95"),
    "merchant_fuzzy": Decimal("0.80"),
    "type": Decimal("0.90"),
    "keyword": Decimal("0.70"),
}


@dataclass(frozen=True)
class Suggestion:
    category_id: uuid.UUID
    source: str
    confidence: Decimal
    rule_id: uuid.UUID | None = None


class CategorizationEngine:
    def __init__(self, db: Session, user_id: uuid.UUID):
        self.db, self.user_id = db, user_id
        cats = list(db.scalars(select(Category).where(Category.user_id == user_id, Category.deleted_at.is_(None))))
        # Only active categories may be suggested; a hidden category is a user's "don't use this".
        self.by_key = {c.system_key: c.id for c in cats if c.system_key and c.is_active}
        self.active_ids = {c.id for c in cats if c.is_active}
        rules = db.scalars(
            select(CategorizationRule)
            .where(CategorizationRule.user_id == user_id, CategorizationRule.is_active.is_(True))
            .order_by(CategorizationRule.priority, CategorizationRule.created_at.desc())
        )
        self.rules = [(r, compile_rule(r)) for r in rules if r.category_id in self.active_ids]
        self.learned = self._learned()
        self._merchants: dict[uuid.UUID, Merchant] = {}

    def _learned(self) -> dict[uuid.UUID, uuid.UUID]:
        rows = self.db.execute(
            select(Transaction.merchant_id, Transaction.category_id)
            .where(
                Transaction.user_id == self.user_id,
                Transaction.is_manually_categorized.is_(True),
                Transaction.review_status == ReviewStatus.APPROVED,
                Transaction.merchant_id.is_not(None),
                Transaction.category_id.is_not(None),
            )
            .order_by(Transaction.merchant_id, Transaction.updated_at.desc())
        )
        recent: dict[uuid.UUID, list[uuid.UUID]] = {}
        for merchant_id, category_id in rows:
            recent.setdefault(merchant_id, [])
            if len(recent[merchant_id]) < 2:
                recent[merchant_id].append(category_id)
        return {m: c[0] for m, c in recent.items() if len(c) == 2 and c[0] == c[1] and c[0] in self.active_ids}

    def merchant(self, merchant_id: uuid.UUID | None) -> Merchant | None:
        if merchant_id is None:
            return None
        if merchant_id not in self._merchants:
            m = self.db.get(Merchant, merchant_id)
            if m is not None:
                self._merchants[merchant_id] = m
        return self._merchants.get(merchant_id)

    def view(self, txn: Transaction, display_name: str | None = None) -> TxnView:
        m = self.merchant(txn.merchant_id)
        return TxnView(
            description=txn.original_description,
            merchant_id=txn.merchant_id,
            merchant_name=display_name or (m.normalized_name if m else None),
            merchant_country=m.country if m else None,
            amount=txn.amount,
        )

    def suggest(self, txn: Transaction, via_fuzzy: bool = False) -> Suggestion | None:
        if txn.transaction_type == TransactionType.PAYMENT:
            return None
        view = self.view(txn)
        for rule, matches in self.rules:
            if matches(view):
                return Suggestion(rule.category_id, "user_rule", CONFIDENCE["user_rule"], rule.id)
        type_key = TYPE_CATEGORY.get(txn.transaction_type.value)
        if type_key and type_key in self.by_key:
            return Suggestion(self.by_key[type_key], "keyword", CONFIDENCE["type"])
        if txn.merchant_id in self.learned:
            return Suggestion(self.learned[txn.merchant_id], "learned", CONFIDENCE["learned"])
        m = self.merchant(txn.merchant_id)
        if m is not None and m.default_category_key in self.by_key:
            conf = CONFIDENCE["merchant_fuzzy" if via_fuzzy else "merchant"]
            return Suggestion(self.by_key[m.default_category_key], "merchant", conf)
        key = keyword_category(txn.original_description) or (keyword_category(m.normalized_name) if m else None)
        if key and key in self.by_key:
            return Suggestion(self.by_key[key], "keyword", CONFIDENCE["keyword"])
        return None
