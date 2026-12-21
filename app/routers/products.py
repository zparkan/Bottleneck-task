from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, contains_eager, joinedload, load_only

from app.core.database import get_db
from app.models.product import Product
from app.models.store import Store
from app.schemas.product import ProductDetail, ProductListResponse

router = APIRouter(prefix="/v1/products", tags=["products"])


COUNT_CAP = 1000


def _estimated_product_count(db: Session) -> int:
    """Fast O(1) row-count estimate from PostgreSQL statistics for unfiltered listings."""
    est = db.scalar(text("SELECT reltuples::bigint FROM pg_class WHERE relname = 'products'"))
    if est is not None and est >= 0:
        return int(est)
    return int(db.scalar(select(func.count()).select_from(Product)) or 0)


@router.get("", response_model=ProductListResponse)
def list_products(
    q: str | None = Query(None, description="جستجو در نام محصول"),
    min_price: int | None = Query(None, ge=0, description="حداقل قیمت"),
    max_price: int | None = Query(None, ge=0, description="حداکثر قیمت"),
    min_rating: float | None = Query(None, ge=0, le=5, description="حداقل امتیاز محصول"),
    city: str | None = Query(None, description="فیلتر بر اساس شهر غرفه"),
    sort: Literal["newest", "price_asc", "price_desc", "sales_desc"] = "newest",
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    include_total: bool = Query(True, description="محاسبه تعداد کل نتایج (false برای صفحه‌بندی سریع‌تر)"),
    exact_count: bool = Query(False, description="شمارش دقیق حتی برای بیش از ۱۰۰۰ نتیجه (کند روی دیتای بزرگ)"),
    db: Session = Depends(get_db),
):
    conditions = []
    if q:
        conditions.append(Product.name.ilike(f"%{q}%"))
    if min_price is not None:
        conditions.append(Product.price >= min_price)
    if max_price is not None:
        conditions.append(Product.price <= max_price)
    if min_rating is not None:
        conditions.append(Product.rating >= min_rating)

    order = {
        "newest": (Product.created_at.desc(), Product.id.desc()),
        "price_asc": (Product.price.asc(), Product.id.asc()),
        "price_desc": (Product.price.desc(), Product.id.asc()),
        "sales_desc": (Product.sales_count.desc(), Product.id.desc()),
    }[sort]

    product_cols = load_only(
        Product.id,
        Product.store_id,
        Product.name,
        Product.price,
        Product.rating,
        Product.sales_count,
        Product.stock,
        Product.created_at,
    )
    store_cols = load_only(Store.id, Store.name, Store.city)

    items_stmt = select(Product)
    if city:
        conditions.append(Store.city == city)
        items_stmt = items_stmt.join(Store, Product.store_id == Store.id).options(
            product_cols,
            contains_eager(Product.store).options(store_cols),
        )
    else:
        items_stmt = items_stmt.options(
            product_cols,
            joinedload(Product.store).options(store_cols),
        )

    total_is_capped = False
    if not include_total:
        total = -1
    elif not conditions and not exact_count:
        total = _estimated_product_count(db)
        total_is_capped = True
    elif exact_count:
        count_stmt = select(func.count()).select_from(Product)
        if city:
            count_stmt = count_stmt.join(Store, Product.store_id == Store.id)
        total = int(db.scalar(count_stmt.where(*conditions)) or 0)
    else:
        # Capped count avoids reading tens of thousands of heap pages just for a pagination badge
        subq = select(1).select_from(Product)
        if city:
            subq = subq.join(Store, Product.store_id == Store.id)
        subq = subq.where(*conditions).limit(COUNT_CAP + 1).subquery()
        counted = int(db.scalar(select(func.count()).select_from(subq)) or 0)
        if counted > COUNT_CAP:
            total = COUNT_CAP
            total_is_capped = True
        else:
            total = counted

    # Fetch limit + 1 to detect whether a next page exists in O(limit)
    rows = db.scalars(
        items_stmt.where(*conditions)
        .order_by(*order)
        .limit(limit + 1)
        .offset((page - 1) * limit)
    ).all()
    has_next = len(rows) > limit
    products = rows[:limit]

    return {
        "items": products,
        "total": total,
        "page": page,
        "has_next": has_next,
        "total_is_capped": total_is_capped,
    }


@router.get("/{product_id}", response_model=ProductDetail)
def get_product(product_id: int, db: Session = Depends(get_db)):
    product = db.scalar(
        select(Product).options(joinedload(Product.store)).where(Product.id == product_id)
    )
    if product is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")
    return product