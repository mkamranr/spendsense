import uuid
from collections.abc import Iterable
from decimal import Decimal
from typing import Literal

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.categorization.engine import CategorizationEngine, Suggestion
from app.categorization.merchants import MerchantResolver
from app.categorization.rules import RuleError, compile_rule, describe, validate
from app.categorization.text import tokens
from app.core.exceptions import AppError, Conflict, NotFound
from app.models import (
    CategorizationEvent,
    CategorizationRule,
    Category,
    Merchant,
    MerchantAlias,
    ReviewStatus,
    Transaction,
    TransactionType,
    UserMerchantSetting,
)
from app.core.logging import log
from app.services import audit

Scope = Literal["this", "merchant_future", "merchant_all"]
# Only these describe a purchase from somebody; payments, fees and interest have no merchant.
MERCHANT_TYPES = (TransactionType.PURCHASE, TransactionType.REFUND, TransactionType.REVERSAL, TransactionType.UNKNOWN)


# ------------------------------------------------------------------ applying categories

def _event(db: Session, txn: Transaction, new: uuid.UUID | None, source: str, confidence: Decimal | None, rule_id: uuid.UUID | None) -> None:
    if txn.category_id != new:
        db.add(CategorizationEvent(user_id=txn.user_id, transaction_id=txn.id, from_category_id=txn.category_id,
                                   to_category_id=new, source=source, confidence=confidence, rule_id=rule_id))


def apply_suggestion(db: Session, txn: Transaction, s: Suggestion | None) -> bool:
    """Record the engine's suggestion; change the category only if the user hasn't set one."""
    txn.suggested_category_id = s.category_id if s else None
    txn.suggestion_source = s.source if s else None
    txn.suggestion_confidence = s.confidence if s else None
    txn.suggestion_reason = None  # only AI suggestions carry a reason; set by the AI service
    if txn.is_manually_categorized:
        return False
    changed = txn.category_id != (s.category_id if s else None)
    _event(db, txn, s.category_id if s else None, s.source if s else "default", s.confidence if s else None, s.rule_id if s else None)
    txn.category_id = s.category_id if s else None
    txn.categorization_source = s.source if s else None
    txn.categorization_confidence = s.confidence if s else None
    txn.categorization_rule_id = s.rule_id if s else None
    return changed


def categorize_new(db: Session, user_id: uuid.UUID, txns: Iterable[Transaction]) -> None:
    """Pipeline step: resolve merchants, then suggest categories (statement processing)."""
    resolver = MerchantResolver(db, user_id)
    engine = CategorizationEngine(db, user_id)
    for t in txns:
        fuzzy = False
        if t.transaction_type in MERCHANT_TYPES:
            match = resolver.resolve(t.original_description)
            if match:
                t.merchant_id, fuzzy = match.merchant_id, match.via == "fuzzy"
        apply_suggestion(db, t, engine.suggest(t, via_fuzzy=fuzzy))
    _bump_rule_counts(db, user_id)
    # Step 6: optional AI, only for what the rules couldn't place. Any failure leaves the
    # non-AI result as it is (spec Phase 5 acceptance: fall back to the rule engine).
    leftovers = [t for t in txns if t.category_id is None and not t.is_manually_categorized]
    if leftovers:
        from app.services import ai_service

        try:
            ai_service.categorize(db, user_id, leftovers)
        except Exception:  # noqa: BLE001 - AI must never break statement processing
            log.exception("ai.categorize_unexpected")
            db.rollback()


def recategorize(db: Session, user_id: uuid.UUID, transactions: list[Transaction] | None = None) -> int:
    """Re-run the engine over transactions the user hasn't categorized by hand."""
    if transactions is None:
        transactions = list(db.scalars(
            select(Transaction).where(Transaction.user_id == user_id, Transaction.is_manually_categorized.is_(False))
        ))
    engine = CategorizationEngine(db, user_id)
    changed = sum(apply_suggestion(db, t, engine.suggest(t)) for t in transactions)
    _bump_rule_counts(db, user_id)
    db.commit()
    return changed


def _bump_rule_counts(db: Session, user_id: uuid.UUID) -> None:
    db.flush()
    counts = dict(db.execute(
        select(Transaction.categorization_rule_id, func.count())
        .where(Transaction.user_id == user_id, Transaction.categorization_rule_id.is_not(None))
        .group_by(Transaction.categorization_rule_id)
    ).all())
    for rule in db.scalars(select(CategorizationRule).where(CategorizationRule.user_id == user_id)):
        rule.match_count = counts.get(rule.id, 0)


def _category(db: Session, user_id: uuid.UUID, category_id: uuid.UUID) -> Category:
    cat = db.scalar(select(Category).where(Category.id == category_id, Category.user_id == user_id, Category.deleted_at.is_(None)))
    if cat is None:
        raise NotFound("Category not found.")
    return cat


def set_category(db: Session, user_id: uuid.UUID, txn: Transaction, category_id: uuid.UUID | None, scope: Scope = "this") -> dict:
    """A human correction (spec §8.4). It always wins over automatic suggestions.

    this            — only this transaction
    merchant_future — this one, plus a rule for every future transaction from the merchant
                      (rows still awaiting review count as future)
    merchant_all    — the rule, plus every existing transaction from the merchant
    """
    if category_id is not None:
        _category(db, user_id, category_id)
    if scope != "this" and (category_id is None or txn.merchant_id is None):
        raise AppError("This transaction has no merchant, so the change can only apply to it alone.")

    _event(db, txn, category_id, "manual", None, None)
    txn.category_id = category_id
    txn.is_manually_categorized = category_id is not None
    txn.categorization_source = "manual" if category_id else None
    txn.categorization_confidence = None
    txn.categorization_rule_id = None
    result: dict = {"updated": 1, "rule_id": None}

    if scope != "this":
        rule = upsert_merchant_rule(db, user_id, txn.merchant_id, category_id)
        result["rule_id"] = rule.id
        others = select(Transaction).where(
            Transaction.user_id == user_id, Transaction.merchant_id == txn.merchant_id, Transaction.id != txn.id
        )
        if scope == "merchant_future":
            others = others.where(Transaction.review_status == ReviewStatus.PENDING, Transaction.is_manually_categorized.is_(False))
        rule_suggestion = Suggestion(category_id, "user_rule", Decimal("0.99"), rule.id)
        for other in db.scalars(others):
            other.is_manually_categorized = False
            apply_suggestion(db, other, rule_suggestion)
            result["updated"] += 1
        _bump_rule_counts(db, user_id)
    audit.record(db, user_id, "transaction.categorize", "transaction", txn.id, scope=scope, updated=result["updated"])
    db.commit()
    return result


# ------------------------------------------------------------------ rules

def upsert_merchant_rule(db: Session, user_id: uuid.UUID, merchant_id: uuid.UUID, category_id: uuid.UUID) -> CategorizationRule:
    rule = db.scalar(select(CategorizationRule).where(
        CategorizationRule.user_id == user_id, CategorizationRule.match_type == "merchant",
        CategorizationRule.merchant_id == merchant_id, CategorizationRule.min_amount.is_(None), CategorizationRule.max_amount.is_(None),
    ))
    names = merchant_names(db, user_id, [merchant_id])
    if rule is None:
        rule = CategorizationRule(user_id=user_id, match_type="merchant", merchant_id=merchant_id, priority=50, source="correction",
                                  rule_name=f"{names.get(merchant_id, 'Merchant')}")
        db.add(rule)
    rule.category_id, rule.is_active = category_id, True
    db.flush()
    return rule


def list_rules(db: Session, user_id: uuid.UUID) -> list[tuple[CategorizationRule, str]]:
    rules = list(db.scalars(select(CategorizationRule).where(CategorizationRule.user_id == user_id)
                            .order_by(CategorizationRule.priority, CategorizationRule.created_at.desc())))
    names = merchant_names(db, user_id, [r.merchant_id for r in rules if r.merchant_id])
    return [(r, describe(r, names.get(r.merchant_id))) for r in rules]


def get_rule(db: Session, user_id: uuid.UUID, rule_id: uuid.UUID) -> CategorizationRule:
    rule = db.scalar(select(CategorizationRule).where(CategorizationRule.id == rule_id, CategorizationRule.user_id == user_id))
    if rule is None:
        raise NotFound("Rule not found.")
    return rule


def _check_merchant_visible(db: Session, user_id: uuid.UUID, merchant_id: uuid.UUID) -> Merchant:
    m = db.scalar(select(Merchant).where(Merchant.id == merchant_id, or_(Merchant.user_id == user_id, Merchant.user_id.is_(None))))
    if m is None:
        raise NotFound("Merchant not found.")
    return m


def save_rule(db: Session, user_id: uuid.UUID, data: dict, rule: CategorizationRule | None = None) -> CategorizationRule:
    merged = {**({} if rule is None else {
        "rule_name": rule.rule_name, "match_type": rule.match_type, "match_value": rule.match_value, "merchant_id": rule.merchant_id,
        "min_amount": rule.min_amount, "max_amount": rule.max_amount, "category_id": rule.category_id,
        "priority": rule.priority, "is_active": rule.is_active}), **data}
    try:
        merged["match_value"] = validate(merged["match_type"], merged.get("match_value"), merged.get("merchant_id"),
                                         merged.get("min_amount"), merged.get("max_amount"))
    except RuleError as exc:
        raise AppError(str(exc)) from exc
    if merged["match_type"] != "merchant":
        merged["merchant_id"] = None
    else:
        _check_merchant_visible(db, user_id, merged["merchant_id"])
    _category(db, user_id, merged["category_id"])
    if rule is None:
        rule = CategorizationRule(user_id=user_id, source="manual")
        db.add(rule)
    for k, v in merged.items():
        setattr(rule, k, v)
    if not rule.rule_name:
        rule.rule_name = (merged.get("match_value") or "Merchant rule")[:120]
    audit.record(db, user_id, "rule.save", "categorization_rule", rule.id)
    db.commit()
    return rule


def delete_rule(db: Session, user_id: uuid.UUID, rule_id: uuid.UUID) -> None:
    rule = get_rule(db, user_id, rule_id)
    db.execute(update(Transaction).where(Transaction.categorization_rule_id == rule.id).values(categorization_rule_id=None))
    db.delete(rule)
    db.commit()


def test_rule(db: Session, user_id: uuid.UUID, data: dict, limit: int = 8) -> tuple[int, list[Transaction]]:
    try:
        value = validate(data["match_type"], data.get("match_value"), data.get("merchant_id"), data.get("min_amount"), data.get("max_amount"))
    except RuleError as exc:
        raise AppError(str(exc)) from exc
    probe = CategorizationRule(match_type=data["match_type"], match_value=value, merchant_id=data.get("merchant_id"),
                               min_amount=data.get("min_amount"), max_amount=data.get("max_amount"))
    matches = compile_rule(probe)
    engine = CategorizationEngine(db, user_id)
    hits = [t for t in db.scalars(select(Transaction).where(Transaction.user_id == user_id).order_by(Transaction.transaction_date.desc()))
            if matches(engine.view(t))]
    return len(hits), hits[:limit]


# ------------------------------------------------------------------ merchants

def merchant_names(db: Session, user_id: uuid.UUID, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    wanted = {i for i in ids if i}
    if not wanted:
        return {}
    names = dict(db.execute(select(Merchant.id, Merchant.normalized_name).where(Merchant.id.in_(wanted))).all())
    overrides = db.execute(select(UserMerchantSetting.merchant_id, UserMerchantSetting.display_name).where(
        UserMerchantSetting.user_id == user_id, UserMerchantSetting.merchant_id.in_(wanted), UserMerchantSetting.display_name.is_not(None)))
    names.update(dict(overrides.all()))
    return names


def list_merchants(db: Session, user_id: uuid.UUID, q: str | None = None) -> list[dict]:
    stats = db.execute(
        select(Transaction.merchant_id, func.count(), func.max(Transaction.transaction_date))
        .where(Transaction.user_id == user_id, Transaction.merchant_id.is_not(None))
        .group_by(Transaction.merchant_id)
    ).all()
    counts = {mid: (n, last) for mid, n, last in stats}
    merchants = list(db.scalars(select(Merchant).where(
        or_(Merchant.id.in_(counts), Merchant.user_id == user_id), Merchant.merged_into_id.is_(None))))
    ids = [m.id for m in merchants]
    names = merchant_names(db, user_id, ids)
    rules = {r.merchant_id: r for r in db.scalars(select(CategorizationRule).where(
        CategorizationRule.user_id == user_id, CategorizationRule.match_type == "merchant",
        CategorizationRule.merchant_id.in_(ids), CategorizationRule.min_amount.is_(None), CategorizationRule.max_amount.is_(None)))}
    by_key = dict(db.execute(select(Category.system_key, Category.id).where(Category.user_id == user_id, Category.system_key.is_not(None))).all())
    aliases: dict[uuid.UUID, list[str]] = {}
    for mid, alias, owner in db.execute(select(MerchantAlias.merchant_id, MerchantAlias.alias, MerchantAlias.user_id).where(
            MerchantAlias.merchant_id.in_(ids), or_(MerchantAlias.user_id == user_id, MerchantAlias.user_id.is_(None)))):
        aliases.setdefault(mid, []).append(alias)
    out = []
    for m in merchants:
        name = names.get(m.id, m.normalized_name)
        if q and q.lower() not in name.lower() and not any(q.upper() in a for a in aliases.get(m.id, [])):
            continue
        n, last = counts.get(m.id, (0, None))
        rule = rules.get(m.id)
        out.append({
            "id": m.id, "name": name, "builtin_name": m.normalized_name if m.builtin_key else None,
            "is_builtin": m.builtin_key is not None, "country": m.country, "website": m.website,
            "default_category_id": by_key.get(m.default_category_key) if m.default_category_key else None,
            "rule_category_id": rule.category_id if rule else None, "rule_id": rule.id if rule else None,
            "transaction_count": n, "last_seen": last, "aliases": sorted(aliases.get(m.id, [])),
        })
    return sorted(out, key=lambda r: (-r["transaction_count"], r["name"].lower()))


def rename_merchant(db: Session, user_id: uuid.UUID, merchant_id: uuid.UUID, name: str | None) -> None:
    m = _check_merchant_visible(db, user_id, merchant_id)
    setting = db.scalar(select(UserMerchantSetting).where(UserMerchantSetting.user_id == user_id, UserMerchantSetting.merchant_id == m.id))
    if m.user_id == user_id and name:
        m.normalized_name = name.strip()[:120]
        if setting:
            setting.display_name = None
    else:
        if setting is None:
            setting = UserMerchantSetting(user_id=user_id, merchant_id=m.id)
            db.add(setting)
        setting.display_name = name.strip()[:120] if name else None
    db.commit()


def set_merchant_category(db: Session, user_id: uuid.UUID, merchant_id: uuid.UUID, category_id: uuid.UUID | None, apply_existing: bool) -> int:
    _check_merchant_visible(db, user_id, merchant_id)
    if category_id is None:
        rule = db.scalar(select(CategorizationRule).where(CategorizationRule.user_id == user_id, CategorizationRule.match_type == "merchant",
                                                          CategorizationRule.merchant_id == merchant_id))
        if rule:
            db.execute(update(Transaction).where(Transaction.categorization_rule_id == rule.id).values(categorization_rule_id=None))
            db.delete(rule)
    else:
        _category(db, user_id, category_id)
        upsert_merchant_rule(db, user_id, merchant_id, category_id)
    db.flush()
    txns = list(db.scalars(select(Transaction).where(Transaction.user_id == user_id, Transaction.merchant_id == merchant_id,
                                                     Transaction.is_manually_categorized.is_(False))))
    if not apply_existing:
        txns = [t for t in txns if t.review_status == ReviewStatus.PENDING]
    return recategorize(db, user_id, txns)


def merge_merchants(db: Session, user_id: uuid.UUID, source_id: uuid.UUID, target_id: uuid.UUID) -> None:
    """Fold one of the user's merchants into another (e.g. two spellings of one shop)."""
    if source_id == target_id:
        raise AppError("Choose a different merchant.")
    source = db.scalar(select(Merchant).where(Merchant.id == source_id, Merchant.user_id == user_id))
    if source is None:
        raise AppError("Only merchants discovered in your statements can be merged; built-in merchants can't.")
    target = _check_merchant_visible(db, user_id, target_id)
    if target.merged_into_id:
        raise Conflict("That merchant was itself merged into another.")
    db.execute(update(MerchantAlias).where(MerchantAlias.merchant_id == source.id, MerchantAlias.user_id == user_id)
               .values(merchant_id=target.id))
    db.execute(update(Transaction).where(Transaction.user_id == user_id, Transaction.merchant_id == source.id)
               .values(merchant_id=target.id))
    for rule in db.scalars(select(CategorizationRule).where(CategorizationRule.merchant_id == source.id, CategorizationRule.user_id == user_id)):
        db.delete(rule)
    source.merged_into_id = target.id
    audit.record(db, user_id, "merchant.merge", "merchant", source.id, target_id=str(target.id))
    db.flush()
    recategorize(db, user_id, list(db.scalars(select(Transaction).where(
        Transaction.user_id == user_id, Transaction.merchant_id == target.id, Transaction.is_manually_categorized.is_(False)))))


def add_alias(db: Session, user_id: uuid.UUID, merchant_id: uuid.UUID, alias: str, method: str) -> int:
    """Teach SpendSense another spelling; re-resolves the user's transactions that now match."""
    _check_merchant_visible(db, user_id, merchant_id)
    cleaned = " ".join(tokens(alias))
    if len(cleaned) < 2:
        raise AppError("The alias is too short.")
    exists = db.scalar(select(MerchantAlias).where(MerchantAlias.alias == cleaned, MerchantAlias.user_id == user_id))
    if exists:
        raise Conflict("You already use this alias for a merchant.")
    db.add(MerchantAlias(merchant_id=merchant_id, user_id=user_id, alias=cleaned, matching_method=method))
    db.flush()
    resolver = MerchantResolver(db, user_id)
    moved = []
    for t in db.scalars(select(Transaction).where(Transaction.user_id == user_id, Transaction.transaction_type.in_(MERCHANT_TYPES))):
        match = resolver.resolve(t.original_description, create=False)
        if match and match.merchant_id == merchant_id and t.merchant_id != merchant_id:
            t.merchant_id = merchant_id
            moved.append(t)
    recategorize(db, user_id, [t for t in moved if not t.is_manually_categorized])
    db.commit()
    return len(moved)


def history(db: Session, user_id: uuid.UUID, txn_id: uuid.UUID) -> list[CategorizationEvent]:
    return list(db.scalars(select(CategorizationEvent).where(
        CategorizationEvent.user_id == user_id, CategorizationEvent.transaction_id == txn_id).order_by(CategorizationEvent.created_at)))

