"""Merchant resolution: description → merchant (spec §8.2).

Order: the user's own aliases (from merges and renames) → built-in aliases (longest
first) → fuzzy match against the user's known merchants → create a new user merchant.
"""

import uuid
from dataclasses import dataclass

from rapidfuzz import fuzz, process
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.categorization.merchant_data import BUILTIN_MERCHANTS
from app.categorization.text import display_name, merchant_key, tokens
from app.models import Merchant, MerchantAlias

FUZZY_CUTOFF = 90


@dataclass(frozen=True)
class AliasEntry:
    tokens: tuple[str, ...]
    method: str  # prefix | contains | exact
    merchant_id: uuid.UUID


@dataclass(frozen=True)
class Match:
    merchant_id: uuid.UUID
    via: str  # alias | fuzzy | new
    score: float


def _alias_tokens(alias: str) -> tuple[str, str]:
    method = "contains" if alias.startswith("~") else "prefix"
    return " ".join(tokens(alias.lstrip("~"))), method


def sync_builtin_merchants(db: Session) -> None:
    """Idempotently mirror merchant_data.py into the database (run at startup)."""
    existing = {m.builtin_key: m for m in db.scalars(select(Merchant).where(Merchant.builtin_key.is_not(None)))}
    seen_aliases: set[str] = set()
    for b in BUILTIN_MERCHANTS:
        m = existing.get(b.key)
        if m is None:
            m = Merchant(id=uuid.uuid4(), builtin_key=b.key)
            db.add(m)
        m.normalized_name, m.default_category_key, m.merchant_type = b.name, b.category, b.category
        m.country, m.website = b.country, b.website
        db.flush()
        wanted: dict[str, str] = {}
        for raw in b.aliases:
            alias, method = _alias_tokens(raw)
            if alias and alias not in seen_aliases:
                seen_aliases.add(alias)
                wanted[alias] = method
        current = {
            a.alias: a for a in db.scalars(select(MerchantAlias).where(MerchantAlias.merchant_id == m.id, MerchantAlias.user_id.is_(None)))
        }
        for alias, row in current.items():
            if alias not in wanted:
                db.delete(row)
        for alias, method in wanted.items():
            if alias in current:
                current[alias].matching_method = method
            else:
                db.add(MerchantAlias(merchant_id=m.id, user_id=None, alias=alias, matching_method=method))
    gone = set(existing) - {b.key for b in BUILTIN_MERCHANTS}
    if gone:
        db.execute(delete(Merchant).where(Merchant.builtin_key.in_(gone)))
    db.commit()
    _BUILTIN_CACHE.clear()


_BUILTIN_CACHE: list[AliasEntry] = []


def _builtin_aliases(db: Session) -> list[AliasEntry]:
    if not _BUILTIN_CACHE:
        rows = db.execute(select(MerchantAlias.alias, MerchantAlias.matching_method, MerchantAlias.merchant_id).where(MerchantAlias.user_id.is_(None)))
        entries = [AliasEntry(tuple(a.split()), meth, mid) for a, meth, mid in rows]
        _BUILTIN_CACHE.extend(sorted(entries, key=lambda e: -len(e.tokens)))
    return _BUILTIN_CACHE


def _matches(entry: AliasEntry, toks: list[str], key: str) -> bool:
    n = len(entry.tokens)
    if entry.method == "exact":
        return key == " ".join(entry.tokens)
    if entry.method == "prefix":
        return tuple(toks[:n]) == entry.tokens
    return any(tuple(toks[i : i + n]) == entry.tokens for i in range(len(toks) - n + 1))


class MerchantResolver:
    """One per user per batch; caches lookups and creates merchants lazily."""

    def __init__(self, db: Session, user_id: uuid.UUID):
        self.db, self.user_id = db, user_id
        self.builtin = _builtin_aliases(db)
        rows = db.execute(
            select(MerchantAlias.alias, MerchantAlias.matching_method, MerchantAlias.merchant_id).where(MerchantAlias.user_id == user_id)
        )
        self.user_aliases = sorted((AliasEntry(tuple(a.split()), m, mid) for a, m, mid in rows), key=lambda e: -len(e.tokens))
        merchants = db.scalars(select(Merchant).where(Merchant.user_id == user_id))
        self.redirect = {m.id: m.merged_into_id for m in merchants if m.merged_into_id}
        self.user_keys = {e.tokens: e.merchant_id for e in self.user_aliases if e.method == "exact"}
        self._cache: dict[str, Match | None] = {}

    def _final(self, merchant_id: uuid.UUID) -> uuid.UUID:
        seen = set()
        while merchant_id in self.redirect and merchant_id not in seen:
            seen.add(merchant_id)
            merchant_id = self.redirect[merchant_id]
        return merchant_id

    def resolve(self, description: str, create: bool = True) -> Match | None:
        if description in self._cache:
            return self._cache[description]
        toks = tokens(description)
        key = merchant_key(description)
        result: Match | None = None
        for entry in (*self.user_aliases, *self.builtin):
            if _matches(entry, toks, key):
                result = Match(self._final(entry.merchant_id), "alias", 1.0)
                break
        if result is None and key:
            choices = {" ".join(k): k for k in self.user_keys}
            best = process.extractOne(key, list(choices), scorer=fuzz.ratio, score_cutoff=FUZZY_CUTOFF)
            if best:
                result = Match(self._final(self.user_keys[choices[best[0]]]), "fuzzy", best[1] / 100)
            elif create:
                result = Match(self._create(key), "new", 1.0)
        self._cache[description] = result
        return result

    def _create(self, key: str) -> uuid.UUID:
        m = Merchant(id=uuid.uuid4(), user_id=self.user_id, normalized_name=display_name(key))
        self.db.add(m)
        self.db.add(MerchantAlias(merchant_id=m.id, user_id=self.user_id, alias=key, matching_method="exact"))
        self.db.flush()
        entry = AliasEntry(tuple(key.split()), "exact", m.id)
        self.user_aliases.append(entry)
        self.user_keys[entry.tokens] = m.id
        return m.id
