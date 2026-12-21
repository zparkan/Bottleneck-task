from fastapi import APIRouter, Depends, Query
from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session, joinedload, load_only, selectinload

from app.core.database import get_db
from app.dependencies import get_current_user
from app.models.order import Order, OrderItem
from app.models.product import Product
from app.models.user import User
from app.schemas.order import OrderItemResponse, OrderListItem, OrderListResponse

router = APIRouter(prefix="/v1/orders", tags=["orders"])


@router.get("", response_model=OrderListResponse)
def list_orders(
    q: str | None = Query(None, description="جستجو بر اساس نام محصول داخل سفارش (مثل عسل)"),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    base_filter = [Order.buyer_id == current_user.id]

    if q:
        # Use EXISTS semi-join instead of IN (SELECT ... DISTINCT)
        subq = (
            select(1)
            .select_from(OrderItem)
            .join(Product, Product.id == OrderItem.product_id)
            .where(OrderItem.order_id == Order.id, Product.name.ilike(f"%{q}%"))
        )
        base_filter.append(exists(subq))

    total = db.scalar(select(func.count()).select_from(Order).where(*base_filter))
    orders = db.scalars(
        select(Order)
        .where(*base_filter)
        .options(
            selectinload(Order.items)
            .joinedload(OrderItem.product)
            .options(load_only(Product.id, Product.name))
        )
        .order_by(Order.created_at.desc(), Order.id.desc())
        .limit(limit)
        .offset((page - 1) * limit)
    ).all()

    items = [
        OrderListItem(
            id=order.id,
            total_price=int(order.total_price),
            created_at=order.created_at,
            items=[
                OrderItemResponse(
                    product_id=it.product_id,
                    product_name=it.product.name,
                    quantity=it.quantity,
                    unit_price=int(it.unit_price),
                )
                for it in order.items
            ],
        )
        for order in orders
    ]

    return OrderListResponse(items=items, total=total or 0, page=page)
