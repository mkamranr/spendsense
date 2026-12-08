import uuid

from pydantic import BaseModel, ConfigDict, Field

HEX_COLOR = r"^#[0-9A-Fa-f]{6}$"


class CategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    parent_id: uuid.UUID | None = None
    description: str | None = Field(default=None, max_length=255)
    icon: str | None = Field(default=None, max_length=40, pattern=r"^[a-z0-9-]+$")
    color: str = Field(default="#8B8D98", pattern=HEX_COLOR)


class CategoryUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    parent_id: uuid.UUID | None = None
    description: str | None = Field(default=None, max_length=255)
    icon: str | None = Field(default=None, max_length=40, pattern=r"^[a-z0-9-]+$")
    color: str | None = Field(default=None, pattern=HEX_COLOR)
    is_active: bool | None = None


class CategoryMerge(BaseModel):
    target_id: uuid.UUID


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    parent_id: uuid.UUID | None
    system_key: str | None
    name: str
    description: str | None
    icon: str | None
    color: str
    sort_order: int
    is_system: bool
    is_active: bool


class CategoryTreeNode(CategoryOut):
    children: list["CategoryTreeNode"] = []
