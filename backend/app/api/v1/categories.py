import uuid

from fastapi import APIRouter, status

from app.api.dependencies import CurrentUser, DbSession
from app.schemas.category import CategoryCreate, CategoryMerge, CategoryOut, CategoryTreeNode, CategoryUpdate
from app.services import category_service

router = APIRouter(prefix="/categories", tags=["categories"])


@router.get("", response_model=list[CategoryOut])
def list_categories(user: CurrentUser, db: DbSession) -> list[CategoryOut]:
    return [CategoryOut.model_validate(c) for c in category_service.list_categories(db, user.id)]


@router.get("/tree", response_model=list[CategoryTreeNode])
def category_tree(user: CurrentUser, db: DbSession) -> list[CategoryTreeNode]:
    return category_service.build_tree(category_service.list_categories(db, user.id))


@router.post("", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
def create_category(data: CategoryCreate, user: CurrentUser, db: DbSession) -> CategoryOut:
    return CategoryOut.model_validate(category_service.create_category(db, user.id, data))


@router.put("/{category_id}", response_model=CategoryOut)
def update_category(category_id: uuid.UUID, data: CategoryUpdate, user: CurrentUser, db: DbSession) -> CategoryOut:
    return CategoryOut.model_validate(category_service.update_category(db, user.id, category_id, data))


@router.post("/{category_id}/merge", response_model=CategoryOut)
def merge_category(category_id: uuid.UUID, data: CategoryMerge, user: CurrentUser, db: DbSession) -> CategoryOut:
    return CategoryOut.model_validate(category_service.merge_categories(db, user.id, category_id, data.target_id))


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(category_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    category_service.delete_category(db, user.id, category_id)
