"""
Runs EXPLAIN (ANALYZE, BUFFERS) on the key SQL queries and saves results to JSON.

Usage:
    python scripts/explain_queries.py --label 1m_before
    python scripts/explain_queries.py --label 1m_after
"""

import argparse
import json
import os
import sys

from sqlalchemy import text

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from app.core.database import engine

QUERIES = {
    "products_default_page1": """
        SELECT p.id, p.name, p.price, p.rating, p.sales_count, p.stock, s.id, s.name, s.city
        FROM products p
        JOIN stores s ON s.id = p.store_id
        ORDER BY p.created_at DESC, p.id DESC
        LIMIT 20 OFFSET 0
    """,
    "products_count_all": """
        SELECT COUNT(*) FROM products
    """,
    "products_search_honey": """
        SELECT p.id, p.name, p.price, p.rating, p.sales_count, p.stock, s.id, s.name, s.city
        FROM products p
        JOIN stores s ON s.id = p.store_id
        WHERE p.name ILIKE '%عسل%'
        ORDER BY p.created_at DESC, p.id DESC
        LIMIT 20 OFFSET 0
    """,
    "products_filter_city_price_rating_sales": """
        SELECT p.id, p.name, p.price, p.rating, p.sales_count, p.stock, s.id, s.name, s.city
        FROM products p
        JOIN stores s ON s.id = p.store_id
        WHERE s.city = 'اصفهان'
          AND p.price BETWEEN 100000 AND 2000000
          AND p.rating >= 4.0
        ORDER BY p.sales_count DESC, p.id DESC
        LIMIT 20 OFFSET 0
    """,
    "store_products_page1": """
        SELECT p.id, p.name, p.price, p.rating, p.sales_count, p.stock
        FROM products p
        WHERE p.store_id = 42
        ORDER BY p.created_at DESC, p.id DESC
        LIMIT 20 OFFSET 0
    """,
    "orders_search_honey_in": """
        SELECT o.id, o.total_price, o.created_at
        FROM orders o
        WHERE o.buyer_id = 1
          AND o.id IN (
              SELECT oi.order_id
              FROM order_items oi
              JOIN products p ON p.id = oi.product_id
              WHERE p.name ILIKE '%عسل%'
          )
        ORDER BY o.created_at DESC, o.id DESC
        LIMIT 20 OFFSET 0
    """,
    "orders_search_honey_exists": """
        SELECT o.id, o.total_price, o.created_at
        FROM orders o
        WHERE o.buyer_id = 1
          AND EXISTS (
              SELECT 1
              FROM order_items oi
              JOIN products p ON p.id = oi.product_id
              WHERE oi.order_id = o.id
                AND p.name ILIKE '%عسل%'
          )
        ORDER BY o.created_at DESC, o.id DESC
        LIMIT 20 OFFSET 0
    """,
    "products_deep_offset_page5000": """
        SELECT p.id, p.name, p.price, p.rating, p.sales_count, p.stock
        FROM products p
        ORDER BY p.created_at DESC, p.id DESC
        LIMIT 20 OFFSET 100000
    """,
}


def run_explain(label: str):
    out_dir = os.path.join(ROOT, "docs", "results")
    os.makedirs(out_dir, exist_ok=True)
    results = {}

    with engine.connect() as conn:
        db_size = conn.execute(text("SELECT pg_size_pretty(pg_database_size(current_database()))")).scalar()
        row_counts = {
            t: conn.execute(text(f"SELECT count(*) FROM {t}")).scalar()
            for t in ["users", "stores", "products", "orders", "order_items"]
        }
        idx_count = conn.execute(text(
            "SELECT count(*) FROM pg_indexes WHERE schemaname='public'"
        )).scalar()

        print(f"\n=== EXPLAIN ANALYZE [{label}] | DB={db_size} | indexes={idx_count} ===")
        for name, sql in QUERIES.items():
            # Skip deep offset on tiny DB
            if name == "products_deep_offset_page5000" and row_counts["products"] < 100_000:
                continue
            plan_json = conn.execute(
                text(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}")
            ).scalar()
            plan = plan_json[0]
            exec_ms = plan["Execution Time"]
            plan_ms = plan["Planning Time"]
            root_node = plan["Plan"]["Node Type"]
            # Collect top scan node types
            nodes = []
            def walk(n):
                nt = n.get("Node Type", "")
                rel = n.get("Relation Name", "")
                idx = n.get("Index Name", "")
                if rel:
                    label_n = f"{nt}({rel}" + (f" via {idx}" if idx else "") + ")"
                    nodes.append(label_n)
                for sub in n.get("Plans", []):
                    walk(sub)
            walk(plan["Plan"])
            results[name] = {
                "execution_time_ms": round(exec_ms, 3),
                "planning_time_ms": round(plan_ms, 3),
                "root_node": root_node,
                "scans": nodes,
                "shared_hit_blocks": plan["Plan"].get("Shared Hit Blocks", 0),
                "shared_read_blocks": plan["Plan"].get("Shared Read Blocks", 0),
            }
            print(f"  {name:42s}: {exec_ms:9.2f} ms | {', '.join(nodes[:3])}")

    payload = {
        "label": label,
        "db_size": db_size,
        "index_count": idx_count,
        "row_counts": row_counts,
        "queries": results,
    }
    out_path = os.path.join(out_dir, f"explain_{label}.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"Saved: {out_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True)
    args = parser.parse_args()
    run_explain(args.label)
