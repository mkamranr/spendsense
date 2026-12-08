import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AppError, Conflict, NotFound
from app.models import Category, Transaction
from app.schemas.category import CategoryCreate, CategoryTreeNode, CategoryUpdate
from app.seed.categories import DEFAULT_CATEGORIES
from app.services import audit


def seed_default_categories(db: Session, user_id: uuid.UUID) -> None:
    for p_order, parent in enumerate(DEFAULT_CATEGORIES):
        parent_row = Category(
            user_id=user_id,
            system_key=parent.key,
            name=parent.name,
            color=parent.color,
            icon=parent.icon,
            sort_order=p_order,
            is_system=True,
        )
        db.add(parent_row)
        db.flush()
        for c_order, child in enumerate(parent.children):
            db.add(
                Category(
                    user_id=user_id,
                    parent_id=parent_row.id,
                    system_key=child.key,
                    name=child.name,
                    color=parent.color,
                    icon=child.icon,
                    sort_order=c_order,
                    is_system=True,
                )
            )


def _live(user_id: uuid.UUID):
    return select(Category).where(Category.user_id == user_id, Category.deleted_at.is_(None))


def list_categories(db: Session, user_id: uuid.UUID) -> list[Category]:
    return list(db.scalars(_live(user_id).order_by(Category.sort_order, Category.name)))


def build_tree(categories: list[Category]) -> list[CategoryTreeNode]:
    nodes = {c.id: CategoryTreeNode.model_validate(c) for c in categories}
    roots: list[CategoryTreeNode] = []
    for c in categories:
        node = nodes[c.id]
        if c.parent_id and c.parent_id in nodes:
            nodes[c.parent_id].children.append(node)
        else:
            roots.append(node)
    return roots


def get_category(db: Session, user_id: uuid.UUID, category_id: uuid.UUID) -> Category:
    cat = db.scalar(_live(user_id).where(Category.id == category_id))
    if cat is None:
        raise NotFound("Category not found.")
    return cat


def _validate_parent(db: Session, user_id: uuid.UUID, parent_id: uuid.UUID | None, self_id: uuid.UUID | None) -> None:
    if parent_id is None:
        return
    if parent_id == self_id:
        raise AppError("A category cannot be its own parent.")
    parent = get_category(db, user_id, parent_id)
    if parent.parent_id is not None:
        raise AppError("Categories support two levels: choose a top-level parent.")
    if self_id is not None and db.scalar(_live(user_id).where(Category.parent_id == self_id).limit(1)):
        raise AppError("This category has subcategories, so it must stay top-level.")


def _commit_unique(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise Conflict("A category with this name already exists here.") from exc


def create_category(db: Session, user_id: uuid.UUID, data: CategoryCreate) -> Category:
    _validate_parent(db, user_id, data.parent_id, None)
    color = data.color
    if data.parent_id and data.color == "#8B8D98":
        color = get_category(db, user_id, data.parent_id).color
    cat = Category(user_id=user_id, **data.model_dump(exclude={"color"}), color=color, sort_order=999)
    cat.id = uuid.uuid4()
    db.add(cat)
    audit.record(db, user_id, "category.create", "category", cat.id)
    _commit_unique(db)
    return cat


def update_category(db: Session, user_id: uuid.UUID, category_id: uuid.UUID, data: CategoryUpdate) -> Category:
    cat = get_category(db, user_id, category_id)
    changes = data.model_dump(exclude_unset=True)
    if "parent_id" in changes:
        _validate_parent(db, user_id, changes["parent_id"], cat.id)
    if cat.system_key == "other" and changes.get("is_active") is False:
        raise AppError("'Other' is the fallback category and cannot be disabled.")
    for field, value in changes.items():
        setattr(cat, field, value)
    audit.record(db, user_id, "category.update", "category", cat.id, fields=sorted(changes))
    _commit_unique(db)
    return cat


def delete_category(db: Session, user_id: uuid.UUID, category_id: uuid.UUID) -> None:
    cat = get_category(db, user_id, category_id)
    if cat.is_system:
        raise AppError("Default categories can be renamed or disabled, but not deleted.")
    now = datetime.now(UTC)
    # Children move up to top level rather than disappearing.
    db.execute(update(Category).where(Category.parent_id == cat.id).values(parent_id=None))
    cat.deleted_at = now
    db.execute(update(Transaction).where(Transaction.category_id == cat.id).values(category_id=None))
    audit.record(db, user_id, "category.delete", "category", cat.id)
    db.commit()


def merge_categories(db: Session, user_id: uuid.UUID, source_id: uuid.UUID, target_id: uuid.UUID) -> Category:
    if source_id == target_id:
        raise AppError("Choose a different category to merge into.")
    source = get_category(db, user_id, source_id)
    target = get_category(db, user_id, target_id)
    if source.system_key == "other":
        raise AppError("'Other' cannot be merged away.")
    if target.parent_id == source.id:
        raise AppError("Cannot merge a category into one of its own subcategories.")

    # Subcategories of the source re-home under the target (or its parent, keeping two levels).
    new_parent = target.id if target.parent_id is None else target.parent_id
    db.execute(
        update(Category).where(Category.parent_id == source.id, Category.user_id == user_id).values(parent_id=new_parent)
    )
    db.execute(
        update(Transaction)
        .where(Transaction.user_id == user_id, Transaction.category_id == source.id)
        .values(category_id=target.id)
    )
    # Rules and merchant overrides are re-pointed here once those tables exist (Phase 3).
    source.merged_into_id = target.id
    source.deleted_at = datetime.now(UTC)
    audit.record(db, user_id, "category.merge", "category", source.id, target_id=str(target.id))
    db.commit()
    return target
