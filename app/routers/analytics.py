from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.cache import (
    apply_cache_headers,
    get_cache_stats,
    get_cached,
    reset_cache_and_metrics,
    set_cached,
)
from app.core.database import get_db
from app.schemas.analytics import PlatformAnalyticsResponse, TopProductsResponse

router = APIRouter(tags=["analytics"])


@router.get("/v1/analytics/platform", response_model=PlatformAnalyticsResponse)
def get_platform_analytics(response: Response, db: Session = Depends(get_db)):
    """
    Platform-wide heavy aggregation across stores, products, orders, and order_items (2.5M rows):
      - total GMV & average cart/order value
      - sales breakdown grouped by store city
    """
    cache_key = "analytics:platform"
    cached, status = get_cached(cache_key)
    if cached is not None:
        apply_cache_headers(response, status)
        return cached

    summary_row = db.execute(
        text(
            """
            SELECT
                (SELECT COUNT(*) FROM stores) AS total_stores,
                (SELECT COUNT(*) FROM products) AS total_products,
                COUNT(*) AS total_orders,
                COALESCE(SUM(total_price), 0) AS total_gmv,
                COALESCE(AVG(total_price), 0) AS avg_cart_value
            FROM orders
            """
        )
    ).mappings().one()

    total_units = int(
        db.scalar(text("SELECT COALESCE(SUM(quantity), 0) FROM order_items")) or 0
    )

    city_rows = db.execute(
        text(
            """
            SELECT
                s.city,
                COUNT(DISTINCT s.id) AS stores_count,
                COUNT(DISTINCT oi.order_id) AS total_orders,
                COALESCE(SUM(oi.quantity), 0) AS total_units_sold,
                COALESCE(SUM(oi.quantity * oi.unit_price), 0) AS total_revenue
            FROM stores s
            JOIN products p ON p.store_id = s.id
            JOIN order_items oi ON oi.product_id = p.id
            GROUP BY s.city
            ORDER BY total_revenue DESC
            """
        )
    ).mappings().all()

    data = {
        "total_stores": int(summary_row["total_stores"]),
        "total_products": int(summary_row["total_products"]),
        "total_orders": int(summary_row["total_orders"]),
        "total_units_sold": total_units,
        "total_gmv": int(summary_row["total_gmv"]),
        "avg_cart_value": round(float(summary_row["avg_cart_value"]), 2),
        "sales_by_city": [
            {
                "city": r["city"],
                "stores_count": int(r["stores_count"]),
                "total_orders": int(r["total_orders"]),
                "total_units_sold": int(r["total_units_sold"]),
                "total_revenue": int(r["total_revenue"]),
            }
            for r in city_rows
        ],
    }

    set_cached(cache_key, data)
    apply_cache_headers(response, status)
    return data


@router.get("/v1/analytics/top-products", response_model=TopProductsResponse)
def get_top_products(
    response: Response,
    limit: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db),
):
    """
    Top best-selling products aggregated directly from order_items (2.5M rows)
    joined with products and stores.
    """
    cache_key = f"analytics:top_products:{limit}"
    cached, status = get_cached(cache_key)
    if cached is not None:
        apply_cache_headers(response, status)
        return cached

    rows = db.execute(
        text(
            """
            SELECT
                p.id AS product_id,
                p.name,
                s.id AS store_id,
                s.name AS store_name,
                s.city,
                COALESCE(SUM(oi.quantity), 0) AS units_sold,
                COALESCE(SUM(oi.quantity * oi.unit_price), 0) AS total_revenue
            FROM order_items oi
            JOIN products p ON p.id = oi.product_id
            JOIN stores s ON s.id = p.store_id
            GROUP BY p.id, p.name, s.id, s.name, s.city
            ORDER BY units_sold DESC, total_revenue DESC
            LIMIT :limit
            """
        ),
        {"limit": limit},
    ).mappings().all()

    data = {
        "limit": limit,
        "items": [
            {
                "product_id": int(r["product_id"]),
                "name": r["name"],
                "store_id": int(r["store_id"]),
                "store_name": r["store_name"],
                "city": r["city"],
                "units_sold": int(r["units_sold"]),
                "total_revenue": int(r["total_revenue"]),
            }
            for r in rows
        ],
    }

    set_cached(cache_key, data)
    apply_cache_headers(response, status)
    return data


@router.get("/v1/cache/stats")
def cache_stats():
    """Inspect current cache mode, hit/miss counters, hit ratio, and Redis memory usage."""
    return get_cache_stats()


@router.delete("/v1/cache")
def flush_cache():
    """Clear cache keys and reset hit/miss counters (for benchmarking/admin)."""
    reset_cache_and_metrics()
    return {"status": "flushed"}
