from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, load_only

from app.core.database import get_db
from app.dependencies import get_current_user
from app.models.product import Product
from app.models.store import Store
from app.models.user import User
from app.schemas.product import ProductCreate, ProductListResponse, ProductResponse
from app.schemas.store import StoreCreate, StoreResponse

router = APIRouter(prefix="/v1/stores", tags=["stores"])


@router.post("", response_model=StoreResponse, status_code=status.HTTP_201_CREATED)
def create_store(
    payload: StoreCreate,
    current_user: User = Depends(get_current_user),  # بدون توکن: 401
    db: Session = Depends(get_db),
):
    # صاحب غرفه از توکن می‌آید، نه از چیزی که کاربر می‌فرستد (امن‌تر)
    store = Store(
        owner_id=current_user.id,
        name=payload.name,
        city=payload.city,
        description=payload.description,
    )
    db.add(store)
    db.commit()
    db.refresh(store)
    return store


@router.get("/{store_id}", response_model=StoreResponse)
def get_store(store_id: int, db: Session = Depends(get_db)):
    store = db.get(Store, store_id)
    if store is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Store not found")
    return store


@router.get("/{store_id}/products", response_model=ProductListResponse)
def list_store_products(
    store_id: int,
    sort: Literal["newest", "price_asc", "price_desc", "sales_desc"] = "newest",
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    store = db.get(Store, store_id)
    if store is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Store not found")

    order = {
        "newest": (Product.created_at.desc(), Product.id.desc()),
        "price_asc": (Product.price.asc(), Product.id.asc()),
        "price_desc": (Product.price.desc(), Product.id.asc()),
        "sales_desc": (Product.sales_count.desc(), Product.id.desc()),
    }[sort]

    conditions = [Product.store_id == store_id]
    total = db.scalar(select(func.count()).select_from(Product).where(*conditions))
    products = db.scalars(
        select(Product)
        .where(*conditions)
        .options(
            load_only(
                Product.id,
                Product.store_id,
                Product.name,
                Product.price,
                Product.rating,
                Product.sales_count,
                Product.stock,
                Product.created_at,
            )
        )
        .order_by(*order)
        .limit(limit)
        .offset((page - 1) * limit)
    ).all()

    # Reuse the already-fetched store object instead of issuing an extra JOIN
    items = [
        {
            "id": p.id,
            "name": p.name,
            "price": int(p.price),
            "rating": float(p.rating),
            "sales_count": p.sales_count,
            "stock": p.stock,
            "store": {"id": store.id, "name": store.name, "city": store.city},
        }
        for p in products
    ]
    return {"items": items, "total": total, "page": page}


@router.post(
    "/{store_id}/products",
    response_model=ProductResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_product(
    store_id: int,
    payload: ProductCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    store = db.get(Store, store_id)
    if store is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Store not found")
    if store.owner_id != current_user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You are not the owner of this store")

    product = Product(store_id=store.id, **payload.model_dump())
    db.add(product)
    db.commit()
    db.refresh(product)
    return product