import uuid

from fastapi import APIRouter, Query, status

from app.api.dependencies import CurrentUser, DbSession
from app.schemas.categorization import (
    AliasIn,
    EventOut,
    MerchantCategory,
    MerchantMerge,
    MerchantOut,
    MerchantUpdate,
    RuleIn,
    RuleOut,
    RuleTest,
    RuleTestResult,
    RuleUpdate,
)
from app.services import categorization_service as svc
from app.services.serializers import transactions_out

rules = APIRouter(prefix="/rules", tags=["rules"])
merchants = APIRouter(prefix="/merchants", tags=["merchants"])
categorization = APIRouter(prefix="/categorization", tags=["categorization"])


def _rule_out(rule, description: str) -> RuleOut:  # noqa: ANN001
    out = RuleOut.model_validate(rule)
    out.description = description
    return out


@rules.get("", response_model=list[RuleOut])
def list_rules(user: CurrentUser, db: DbSession) -> list[RuleOut]:
    return [_rule_out(r, d) for r, d in svc.list_rules(db, user.id)]


@rules.post("", response_model=RuleOut, status_code=status.HTTP_201_CREATED)
def create_rule(data: RuleIn, user: CurrentUser, db: DbSession) -> RuleOut:
    rule = svc.save_rule(db, user.id, data.model_dump())
    return next(_rule_out(r, d) for r, d in svc.list_rules(db, user.id) if r.id == rule.id)


@rules.put("/{rule_id}", response_model=RuleOut)
def update_rule(rule_id: uuid.UUID, data: RuleUpdate, user: CurrentUser, db: DbSession) -> RuleOut:
    rule = svc.save_rule(db, user.id, data.model_dump(exclude_unset=True), svc.get_rule(db, user.id, rule_id))
    return next(_rule_out(r, d) for r, d in svc.list_rules(db, user.id) if r.id == rule.id)


@rules.delete("/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_rule(rule_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    svc.delete_rule(db, user.id, rule_id)


@rules.post("/test", response_model=RuleTestResult)
def test_rule(data: RuleTest, user: CurrentUser, db: DbSession) -> RuleTestResult:
    count, samples = svc.test_rule(db, user.id, data.model_dump())
    return RuleTestResult(count=count, samples=[t.model_dump(mode="json") for t in transactions_out(db, user.id, samples)])


@categorization.post("/recategorize")
def recategorize(user: CurrentUser, db: DbSession) -> dict[str, int]:
    """Re-run rules and the merchant database over everything not categorized by hand."""
    return {"changed": svc.recategorize(db, user.id)}


@categorization.get("/history/{txn_id}", response_model=list[EventOut])
def history(txn_id: uuid.UUID, user: CurrentUser, db: DbSession) -> list[EventOut]:
    return [EventOut.model_validate(e) for e in svc.history(db, user.id, txn_id)]


@merchants.get("", response_model=list[MerchantOut])
def list_merchants(user: CurrentUser, db: DbSession, q: str | None = Query(None, max_length=80)) -> list[MerchantOut]:
    return [MerchantOut(**m) for m in svc.list_merchants(db, user.id, q)]


@merchants.put("/{merchant_id}")
def rename_merchant(merchant_id: uuid.UUID, data: MerchantUpdate, user: CurrentUser, db: DbSession) -> dict[str, bool]:
    svc.rename_merchant(db, user.id, merchant_id, data.name)
    return {"ok": True}


@merchants.put("/{merchant_id}/category")
def merchant_category(merchant_id: uuid.UUID, data: MerchantCategory, user: CurrentUser, db: DbSession) -> dict[str, int]:
    return {"changed": svc.set_merchant_category(db, user.id, merchant_id, data.category_id, data.apply_to_existing)}


@merchants.post("/{merchant_id}/merge")
def merge(merchant_id: uuid.UUID, data: MerchantMerge, user: CurrentUser, db: DbSession) -> dict[str, bool]:
    svc.merge_merchants(db, user.id, merchant_id, data.target_id)
    return {"ok": True}


@merchants.post("/aliases", status_code=status.HTTP_201_CREATED)
def add_alias(data: AliasIn, user: CurrentUser, db: DbSession) -> dict[str, int]:
    return {"rematched": svc.add_alias(db, user.id, data.merchant_id, data.alias, data.matching_method)}
