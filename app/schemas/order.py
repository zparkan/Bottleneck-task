from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class OrderCreateItem(BaseModel):
    product_id: int = Field(..., ge=1)
    quantity: int = Field(..., ge=1, le=1000)


class OrderCreateRequest(BaseModel):
    items: list[OrderCreateItem] = Field(..., min_length=1)


class OrderCreateResponse(BaseModel):
    id: int
    total_price: int
    created_at: datetime
    invalidated_keys: int = 0
    cache_mode: str


class OrderItemResponse(BaseModel):
    product_id: int
    product_name: str
    quantity: int
    unit_price: int

    model_config = ConfigDict(from_attributes=True)


class OrderListItem(BaseModel):
    id: int
    total_price: int
    created_at: datetime
    items: list[OrderItemResponse]

    model_config = ConfigDict(from_attributes=True)


class OrderListResponse(BaseModel):
    items: list[OrderListItem]
    total: int
    page: int
