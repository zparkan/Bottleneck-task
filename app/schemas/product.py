from pydantic import BaseModel, ConfigDict, Field

from app.schemas.store import StoreBrief


class ProductCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(..., min_length=1, max_length=150)
    description: str | None = None
    price: int = Field(..., ge=0, le=999_999_999_999)  # ستون دیتابیس ۱۲ رقمی است
    stock: int = Field(0, ge=0)


class ProductResponse(BaseModel):
    id: int
    name: str
    description: str | None
    price: int
    rating: float
    sales_count: int
    stock: int

    model_config = ConfigDict(from_attributes=True)


class ProductListItem(BaseModel):
    id: int
    name: str
    price: int
    rating: float
    sales_count: int
    stock: int
    store: StoreBrief

    model_config = ConfigDict(from_attributes=True)


class ProductListResponse(BaseModel):
    items: list[ProductListItem]
    total: int
    page: int
    has_next: bool = False
    total_is_capped: bool = False


class ProductDetail(ProductResponse):
    store: StoreBrief