"""Optional AI (spec §9). Everything here is additive: when AI is off, unreachable or
returns nonsense, SpendSense behaves exactly as without it."""

import hashlib
import json
import re
import uuid
from dataclasses import asdict
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.analytics.filters import Filters
from app.categorization.text import display_name, merchant_key
from app.core.encryption import EncryptionNotConfigured, encrypt_secret
from app.core.exceptions import AppError, Forbidden, NotFound
from app.core.logging import log
from app.llm import policy
from app.llm.base import LLMError
from app.llm.network import UnsafeURL, effective_type, validate_base_url
from app.llm.presets import DEFAULT_CONFIG, PRESETS
from app.llm.provider_factory import build
from app.models import AIInsight, AIProvider, AuditLog, Category, Merchant, Transaction, TransactionType, User, UserAISettings
from app.services import analytics_service, audit

PROMPTS = Path(__file__).resolve().parents[1] / "llm" / "prompts"
CATEGORIZATION_PROMPT = (PROMPTS / "categorization.txt").read_text()
INSIGHTS_PROMPT = (PROMPTS / "insights.txt").read_text()
BATCH_SIZE = 20
TOKENS_PER_ROW = 70  # one result line (category, merchant, confidence, short reason) with headroom
MAX_PER_RUN = 200
AI_CONFIDENCE_CAP = Decimal("0.80")  # an AI guess never outranks a known merchant (0.95) or a rule (0.99)
MIN_CONFIDENCE = 0.4
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def _clean(text: object, limit: int) -> str:
    return _CONTROL.sub(" ", str(text or "")).strip()[:limit]


# ------------------------------------------------------------------ settings

def get_settings(db: Session, user_id: uuid.UUID) -> UserAISettings:
    s = db.scalar(select(UserAISettings).where(UserAISettings.user_id == user_id))
    if s is None:
        # Concurrent worker threads may get here together for one user: insert-if-absent.
        from sqlalchemy.dialects.postgresql import insert

        db.execute(insert(UserAISettings).values(user_id=user_id).on_conflict_do_nothing(index_elements=["user_id"]))
        db.commit()
        s = db.scalar(select(UserAISettings).where(UserAISettings.user_id == user_id))
    return s


def update_settings(db: Session, user_id: uuid.UUID, changes: dict) -> UserAISettings:
    s = get_settings(db, user_id)
    consent = changes.pop("cloud_consent", None)
    if changes.get("privacy_level") == "cloud" and s.cloud_consent_at is None and not consent:
        raise AppError("Allowing cloud AI needs your explicit consent.")
    for k, v in changes.items():
        setattr(s, k, v)
    if s.privacy_level == "cloud" and consent:
        s.cloud_consent_at = s.cloud_consent_at or datetime.now(UTC)
    if s.privacy_level != "cloud":
        s.cloud_consent_at = None  # consent is per decision; leaving cloud withdraws it
    audit.record(db, user_id, "ai.settings", "ai_settings", s.id, privacy_level=s.privacy_level, ai_enabled=s.ai_enabled)
    db.commit()
    return s


# ------------------------------------------------------------------ providers

def list_providers(db: Session, user_id: uuid.UUID) -> list[AIProvider]:
    return list(db.scalars(select(AIProvider).where(AIProvider.user_id == user_id).order_by(AIProvider.created_at)))


def get_provider(db: Session, user_id: uuid.UUID, provider_id: uuid.UUID) -> AIProvider:
    p = db.scalar(select(AIProvider).where(AIProvider.id == provider_id, AIProvider.user_id == user_id))
    if p is None:
        raise NotFound("AI provider not found.")
    return p


def active_provider(db: Session, user_id: uuid.UUID) -> AIProvider | None:
    return db.scalar(select(AIProvider).where(AIProvider.user_id == user_id, AIProvider.is_enabled.is_(True)))


def save_provider(db: Session, user_id: uuid.UUID, data: dict, row: AIProvider | None = None) -> AIProvider:
    if row is None:
        row = AIProvider(user_id=user_id, configuration_json=dict(DEFAULT_CONFIG))
        db.add(row)
    if "preset" in data and data["preset"] not in PRESETS:
        raise AppError("Unknown provider preset.")
    if "base_url" in data:
        try:
            data["base_url"] = validate_base_url(data["base_url"])
        except UnsafeURL as exc:
            raise AppError(str(exc)) from exc
    key = data.pop("api_key", None)
    if key is not None:
        if key == "":
            row.encrypted_api_key, row.api_key_hint = None, None
        else:
            try:
                row.encrypted_api_key = encrypt_secret(key)
            except EncryptionNotConfigured as exc:
                raise AppError("This server has no encryption key configured (SPENDSENSE_ENCRYPTION_KEY), so API keys can't be stored safely.") from exc
            row.api_key_hint = key[-4:]
    config = data.pop("configuration", None)
    if config:
        row.configuration_json = {**DEFAULT_CONFIG, **(row.configuration_json or {}), **config}
    for k, v in data.items():
        setattr(row, k, v)
    if row.is_enabled:
        db.flush()
        db.execute(update(AIProvider).where(AIProvider.user_id == user_id, AIProvider.id != row.id).values(is_enabled=False))
    row.last_test_ok = None if {"base_url", "model_name"} & data.keys() or key is not None else row.last_test_ok
    audit.record(db, user_id, "ai.provider.save", "ai_provider", row.id, preset=row.preset,
                 destination=effective_type(row.provider_type, row.base_url))
    db.commit()
    return row


def delete_provider(db: Session, user_id: uuid.UUID, provider_id: uuid.UUID) -> None:
    db.delete(get_provider(db, user_id, provider_id))
    db.commit()


def test_provider(db: Session, user_id: uuid.UUID, provider_id: uuid.UUID) -> dict:
    """Sends no personal data: lists models and asks for a fixed JSON reply."""
    row = get_provider(db, user_id, provider_id)
    client = build(row)
    models = client.list_models()
    result = {"ok": False, "latency_ms": None, "models": models, "model_available": None, "message": ""}
    try:
        reply = client.chat_json('Reply with exactly {"ok": true}', '{"ping": 1}')
        result.update(ok=reply.data.get("ok") is True or bool(reply.data), latency_ms=reply.latency_ms,
                      message=f"Connected to {row.model_name} in {reply.latency_ms} ms.")
    except LLMError as exc:
        result["message"] = exc.message
    if models:
        result["model_available"] = row.model_name in models
        if not result["model_available"] and not result["ok"]:
            result["message"] += f" The server offers: {', '.join(models[:8])}."
    row.last_test_ok, row.last_tested_at = result["ok"], datetime.now(UTC)
    audit.record(db, user_id, "ai.test", "ai_provider", row.id, ok=result["ok"], latency_ms=result["latency_ms"])
    db.commit()
    return result


def _log_call(db: Session, user_id: uuid.UUID, feature: str, row: AIProvider, **meta: object) -> None:
    audit.record(db, user_id, f"ai.{feature}", "ai_provider", row.id, provider=row.provider_name, model=row.model_name,
                 destination=effective_type(row.provider_type, row.base_url), **meta)


# ------------------------------------------------------------------ categorization (engine step 6)

def _category_codes(db: Session, user_id: uuid.UUID) -> tuple[list[dict], dict[str, uuid.UUID]]:
    cats = list(db.scalars(select(Category).where(Category.user_id == user_id, Category.deleted_at.is_(None), Category.is_active.is_(True))))
    by_id = {c.id: c for c in cats}
    leaves = [c for c in cats if c.parent_id or not any(x.parent_id == c.id for x in cats)]
    leaves.sort(key=lambda c: ((by_id[c.parent_id].sort_order if c.parent_id in by_id else c.sort_order), c.sort_order, c.name))
    listing, codes = [], {}
    for n, c in enumerate(leaves, start=1):
        code = f"C{n}"
        codes[code] = c.id
        listing.append({"code": code, "name": c.name, "group": by_id[c.parent_id].name if c.parent_id in by_id else c.name})
    return listing, codes


def categorize(db: Session, user_id: uuid.UUID, txns: list[Transaction], *, raise_errors: bool = False) -> dict:
    """Suggest categories for transactions the rules left uncategorized. Manual categories
    are never touched; failures leave the non-AI result in place."""
    from app.categorization.engine import Suggestion
    from app.services.categorization_service import apply_suggestion

    settings, row = get_settings(db, user_id), active_provider(db, user_id)
    decision = policy.gate(settings, row, "categorization")
    if not decision.allowed:
        if raise_errors:
            raise Forbidden(decision.reason)
        return {"sent": 0, "applied": 0, "skipped_reason": decision.reason}
    todo = [t for t in txns if not t.is_manually_categorized and t.category_id is None and t.transaction_type != TransactionType.PAYMENT][:MAX_PER_RUN]
    if not todo:
        return {"sent": 0, "applied": 0}
    listing, codes = _category_codes(db, user_id)
    client = build(row)
    names_allowed = policy.gate(settings, row, "merchant_names").allowed
    applied, errors = 0, []
    queue = [todo[start : start + BATCH_SIZE] for start in range(0, len(todo), BATCH_SIZE)]
    while queue:
        batch = queue.pop(0)
        payload = policy.categorization_payload(batch, listing, settings.description_sharing)
        try:
            reply = client.chat_json(CATEGORIZATION_PROMPT, json.dumps(payload, ensure_ascii=False),
                                     max_tokens=TOKENS_PER_ROW * len(batch) + 200, expect_key="results")
        except LLMError as exc:
            if exc.kind == "truncated" and len(batch) > 1:
                # The reply hit the model's limit: ask again for half as many at a time.
                half = len(batch) // 2
                queue[:0] = [batch[:half], batch[half:]]
                continue
            errors.append(exc.kind)
            log.warning("ai.categorize_failed", kind=exc.kind)
            if raise_errors and not applied:
                _log_call(db, user_id, "categorize", row, sent=len(batch), applied=0, ok=False, error=exc.kind)
                db.commit()
                raise AppError(f"AI categorization failed: {exc.message}") from exc
            continue
        results = reply.data.get("results")
        seen: set[int] = set()
        for item in results if isinstance(results, list) else []:
            if not isinstance(item, dict):
                continue
            i, code = item.get("i"), item.get("category")
            # Validate everything: index in this batch, once only, and a code we offered.
            if not isinstance(i, int) or not 0 <= i < len(batch) or i in seen or code not in codes:
                continue
            try:
                conf = float(item.get("confidence", 0))
            except (TypeError, ValueError):
                continue
            if not 0 <= conf <= 1 or conf < MIN_CONFIDENCE:
                continue
            seen.add(i)
            t = batch[i]
            s = Suggestion(codes[code], "llm", min(AI_CONFIDENCE_CAP, Decimal(str(round(conf, 2)))))
            apply_suggestion(db, t, s)
            t.suggestion_reason = _clean(item.get("reason"), 200) or None
            applied += 1
            if names_allowed:
                _maybe_name_merchant(db, user_id, t, item.get("merchant"))
        _log_call(db, user_id, "categorize", row, sent=len(batch), applied=len(seen), ok=True, latency_ms=reply.latency_ms)
    db.commit()
    return {"sent": len(todo), "applied": applied, **({"errors": errors} if errors else {})}


def _maybe_name_merchant(db: Session, user_id: uuid.UUID, t: Transaction, name: object) -> None:
    """Only renames merchants SpendSense created automatically and the user hasn't renamed."""
    clean = _clean(name, 60)
    if not t.merchant_id or not re.fullmatch(r"[\w&'.,\- ]{2,60}", clean):
        return
    m = db.get(Merchant, t.merchant_id)
    if m is None or m.user_id != user_id or m.builtin_key:
        return
    if m.normalized_name == display_name(merchant_key(t.original_description)):
        m.normalized_name = clean


def categorize_uncategorized(db: Session, user_id: uuid.UUID) -> dict:
    txns = list(db.scalars(
        select(Transaction).where(Transaction.user_id == user_id, Transaction.category_id.is_(None),
                                  Transaction.is_manually_categorized.is_(False)).order_by(Transaction.transaction_date.desc()).limit(MAX_PER_RUN)
    ))
    return categorize(db, user_id, txns, raise_errors=True)


# ------------------------------------------------------------------ insights

def insights_payload(db: Session, user: User, f: Filters) -> dict:
    """Aggregates only: no descriptions, dates of single purchases, card details or IDs."""
    o = analytics_service.overview(db, user, f)
    cats = analytics_service.categories(db, f)[:10]
    m = analytics_service.merchants(db, f, limit=5)
    d = analytics_service.daily(db, f)
    p = analytics_service.patterns(db, user, f)
    comp = analytics_service.comparison(db, f)
    num = lambda v: float(v) if v is not None else None  # noqa: E731
    return {
        "currency": f.currency,
        "period": {"from": f.period.start.isoformat(), "to": o.period.end.isoformat()},
        "totals": {"net_spend": num(o.net_spend), "gross_spend": num(o.gross_spend), "refunds": num(o.refunds),
                   "fees_and_interest": num(o.fees), "transactions": o.transaction_count, "average_purchase": num(o.average_transaction),
                   "previous_period_net_spend": num(o.previous_net_spend), "change_pct": num(o.change_pct)},
        "categories": [{"name": c.name, "amount": num(c.amount), "share_pct": num(c.percentage), "previous_amount": num(c.previous_amount),
                        "change_pct": num(c.change_pct), "transactions": c.count} for c in cats],
        "top_merchants": [{"name": x.name, "amount": num(x.amount), "transactions": x.count} for x in m.top_by_spend],
        "new_merchants": len(m.new_merchants),
        "daily": {"average": num(d.average), "unusually_high_days": sum(1 for x in d.days if x.unusual)},
        "weekday_vs_weekend": {"weekday_daily_average": num(p.weekday_daily_average), "weekend_daily_average": num(p.weekend_daily_average)},
        "comparisons": [{"label": r.label, "amount": num(r.amount), "change_pct": num(r.change_pct)} for r in comp.rows],
    }


def _scope_key(user_id: uuid.UUID, payload: dict, row: AIProvider) -> str:
    raw = json.dumps({"u": str(user_id), "p": payload, "m": row.model_name, "b": row.base_url}, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()


def insights(db: Session, user: User, f: Filters, refresh: bool = False) -> dict:
    settings, row = get_settings(db, user.id), active_provider(db, user.id)
    decision = policy.gate(settings, row, "insights")
    if not decision.allowed:
        raise Forbidden(decision.reason)
    payload = insights_payload(db, user, f)
    if not payload["totals"]["transactions"]:
        raise AppError("There's no spending in this view to describe.")
    key = _scope_key(user.id, payload, row)
    cached = db.scalar(select(AIInsight).where(AIInsight.user_id == user.id, AIInsight.scope_key == key).order_by(AIInsight.created_at.desc()))
    if cached and not refresh:
        return {**cached.content, "cached": True, "created_at": cached.created_at.isoformat(), "provider": cached.provider_name, "model": cached.model_name}
    try:
        reply = build(row).chat_json(INSIGHTS_PROMPT, json.dumps(payload, ensure_ascii=False), max_tokens=1500, expect_key="summary")
    except LLMError as exc:
        _log_call(db, user.id, "insights", row, ok=False, error=exc.kind)
        db.commit()
        raise AppError(f"Couldn't generate insights: {exc.message}") from exc
    category_names = {c["name"] for c in payload["categories"]}
    obs = reply.data.get("observations")
    content = {
        "summary": _clean(reply.data.get("summary"), 600),
        "observations": [
            {"title": _clean(o.get("title"), 60), "detail": _clean(o.get("detail"), 240),
             "category": o.get("category") if o.get("category") in category_names else None}
            for o in (obs if isinstance(obs, list) else [])[:5]
            if isinstance(o, dict) and _clean(o.get("detail"), 240)
        ],
    }
    if not content["summary"] and not content["observations"]:
        _log_call(db, user.id, "insights", row, ok=False, error="bad_output")
        db.commit()
        raise AppError("The model's reply didn't contain any insights. Try again or use a different model.")
    db.add(AIInsight(user_id=user.id, scope_key=key, provider_name=row.provider_name, model_name=row.model_name, content=content))
    _log_call(db, user.id, "insights", row, ok=True, latency_ms=reply.latency_ms)
    db.commit()
    return {**content, "cached": False, "created_at": datetime.now(UTC).isoformat(), "provider": row.provider_name, "model": row.model_name}


# ------------------------------------------------------------------ transparency

def preview(db: Session, user: User, f: Filters) -> dict:
    """Exactly what would be sent right now, built by the same code that sends it."""
    settings, row = get_settings(db, user.id), active_provider(db, user.id)
    sample = list(db.scalars(select(Transaction).where(Transaction.user_id == user.id, Transaction.transaction_type != TransactionType.PAYMENT)
                             .order_by(Transaction.created_at.desc()).limit(3)))
    listing, _ = _category_codes(db, user.id)
    return {
        "destination": None if row is None else {"name": row.provider_name, "base_url": row.base_url, "model": row.model_name,
                                                  "type": effective_type(row.provider_type, row.base_url),
                                                  "declared_type": row.provider_type},
        "categorization": {"decision": asdict(policy.gate(settings, row, "categorization")),
                           "system_prompt": CATEGORIZATION_PROMPT,
                           "payload": policy.categorization_payload(sample, listing[:6] + ([{"code": "…", "name": f"{len(listing) - 6} more", "group": ""}] if len(listing) > 6 else []), settings.description_sharing)},
        "insights": {"decision": asdict(policy.gate(settings, row, "insights")), "system_prompt": INSIGHTS_PROMPT,
                     "payload": insights_payload(db, user, f)},
    }


def activity(db: Session, user_id: uuid.UUID, limit: int = 20) -> list[dict]:
    rows = db.scalars(select(AuditLog).where(AuditLog.user_id == user_id, AuditLog.action.in_(("ai.categorize", "ai.insights", "ai.test")))
                      .order_by(AuditLog.created_at.desc()).limit(limit))
    return [{"action": r.action.removeprefix("ai."), "at": r.created_at.isoformat(), **r.meta} for r in rows]
