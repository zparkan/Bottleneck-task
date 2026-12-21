from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session, joinedload, load_only, selectinload

from app.core.cache import CACHE_MODE, invalidate_order_related_caches
from app.core.database import get_db
from app.dependencies import get_current_user
from app.models.order import Order, OrderItem
from app.models.product import Product
from app.models.user import User
from app.schemas.order import (
    OrderCreateRequest,
    OrderCreateResponse,
    OrderItemResponse,
    OrderListItem,
    OrderListResponse,
)

router = APIRouter(prefix="/v1/orders", tags=["orders"])


@router.post("", response_model=OrderCreateResponse, status_code=status.HTTP_201_CREATED)
def create_order(
    payload: OrderCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Create a new order and update product sales_count.
    When CACHE_MODE=invalidation (no TTL), immediately invalidates affected Redis keys:
      - store_stats:{store_id}
      - analytics:platform
      - analytics:top_products:*
    When CACHE_MODE=ttl, leaves cached entries untouched so TTL expiry / stale-data behavior can be demonstrated.
    """
    product_ids = list({it.product_id for it in payload.items})
    products = db.scalars(select(Product).where(Product.id.in_(product_ids))).all()
    product_map = {p.id: p for p in products}

    missing = [pid for pid in product_ids if pid not in product_map]
    if missing:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            f"Products not found: {missing}",
        )

    total_price = 0
    affected_stores: set[int] = set()
    order = Order(buyer_id=current_user.id, total_price=0)
    db.add(order)
    db.flush()

    for it in payload.items:
        p = product_map[it.product_id]
        line_total = int(p.price) * it.quantity
        total_price += line_total
        affected_stores.add(p.store_id)
        p.sales_count = (p.sales_count or 0) + it.quantity
        db.add(
            OrderItem(
                order_id=order.id,
                product_id=p.id,
                quantity=it.quantity,
                unit_price=p.price,
            )
        )

    order.total_price = total_price
    db.commit()
    db.refresh(order)

    invalidated = invalidate_order_related_caches(affected_stores)
    return OrderCreateResponse(
        id=order.id,
        total_price=int(order.total_price),
        created_at=order.created_at,
        invalidated_keys=invalidated,
        cache_mode=CACHE_MODE,
    )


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
