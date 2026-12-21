from datetime import datetime

from pydantic import BaseModel, ConfigDict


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
