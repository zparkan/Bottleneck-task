"""
Fast PostgreSQL seeder using SQL generate_series for load-testing stages.

Usage:
    python scripts/seed_db.py --scale empty
    python scripts/seed_db.py --scale 100k
    python scripts/seed_db.py --scale 1m
"""

import argparse
import shutil
import time

from sqlalchemy import text

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from app.core.database import engine
from app.core.security import hash_password

SCALES = {
    "empty": dict(users=10, stores=5, products=20, orders=10, order_items=20),
    "100k": dict(users=20_000, stores=5_000, products=100_000, orders=100_000, order_items=250_000),
    "1m": dict(users=100_000, stores=20_000, products=1_000_000, orders=1_000_000, order_items=2_500_000),
}

CITIES = [
    "تهران",
    "اصفهان",
    "مشهد",
    "شیراز",
    "تبریز",
    "قم",
    "یزد",
    "کرمان",
    "رشت",
    "اهواز",
]

PRODUCT_NAMES = [
    "عسل طبیعی سبلان",
    "عسل کنار جنوب",
    "عسل گون کوهستان",
    "زعفران قائنات درجه یک",
    "پسته اکبری رفسنجان",
    "چای بهاره لاهیجان",
    "خرما مضافتی بم",
    "روغن زیتون فرابکر رودبار",
    "گلاب دوآتیشه کاشان",
    "بادام مامایی چهارمحال",
    "انجیر خشک استهبان",
    "زیره سبز کرمان",
    "سوهان لقمه قم",
    "گز پسته اصفهان",
    "گردو پوست کاغذی تویسرکان",
    "زرشک پفکی بیرجند",
    "شیره انگور ملایر",
    "رب انار محلی شمال",
    "عرقیات گیاهی شیراز",
    "ظروف مسی دست ساز زنجان",
]

STORE_PREFIXES = [
    "غرفه ارگانیک",
    "محصولات خانگی",
    "سرای سنتی",
    "فروشگاه محلی",
    "باغ و مزرعه",
]

DESCRIPTIONS = [
    "محصول تازه و باکیفیت، مستقیم از تولیدکننده محلی با ضمانت اصالت.",
    "تولید شده به روش سنتی و کاملاً طبیعی بدون مواد نگهدارنده.",
    "بسته بندی بهداشتی و ارسال سریع به سراسر کشور.",
]


def ensure_schema(conn):
    """Add new columns if they don't exist yet on an already-created DB."""
    conn.execute(text(
        "ALTER TABLE stores ADD COLUMN IF NOT EXISTS city VARCHAR(50) NOT NULL DEFAULT 'تهران'"
    ))
    conn.execute(text(
        "ALTER TABLE products ADD COLUMN IF NOT EXISTS rating NUMERIC(2,1) NOT NULL DEFAULT 0.0"
    ))
    conn.execute(text(
        "ALTER TABLE products ADD COLUMN IF NOT EXISTS sales_count INTEGER NOT NULL DEFAULT 0"
    ))
    conn.commit()


def check_disk():
    data_dir = "D:/"
    free_gb = shutil.disk_usage(data_dir).free / 1e9
    print(f"Free space on {data_dir}: {free_gb:.2f} GB")
    if free_gb < 5.0:
        raise RuntimeError(f"Low disk space on {data_dir} ({free_gb:.2f} GB). Aborting seed.")


def sql_array(items: list[str]) -> str:
    escaped = ["'" + s.replace("'", "''") + "'" for s in items]
    return "ARRAY[" + ", ".join(escaped) + "]"


def seed(scale_name: str):
    cfg = SCALES[scale_name]
    check_disk()
    t0 = time.perf_counter()

    # Hash ONE password once (avoiding 100k x bcrypt during seeding!)
    pw_hash = hash_password("Password123!")

    with engine.connect() as conn:
        ensure_schema(conn)

        print(f"\n=== Seeding scale: {scale_name} ({cfg}) ===")
        conn.execute(text(
            "TRUNCATE TABLE order_items, orders, cart_items, carts, products, stores, users RESTART IDENTITY CASCADE"
        ))
        conn.commit()

        # 1. Users
        t1 = time.perf_counter()
        conn.execute(text("""
            INSERT INTO users (username, password_hash, wallet_balance, created_at)
            SELECT
                CASE WHEN g = 1 THEN 'loadtest_user' ELSE 'user_' || g END,
                :pw_hash,
                (g % 50) * 100000,
                NOW() - ((g % 365) || ' days')::interval
            FROM generate_series(1, :n) AS g
        """), {"pw_hash": pw_hash, "n": cfg["users"]})
        conn.commit()
        print(f"  users:       {cfg['users']:>10,} rows ({time.perf_counter()-t1:.2f}s)")

        # 2. Carts (1 per user)
        t1 = time.perf_counter()
        conn.execute(text("""
            INSERT INTO carts (user_id)
            SELECT id FROM users
        """))
        conn.commit()
        print(f"  carts:       {cfg['users']:>10,} rows ({time.perf_counter()-t1:.2f}s)")

        # 3. Stores
        t1 = time.perf_counter()
        cities_sql = sql_array(CITIES)
        prefixes_sql = sql_array(STORE_PREFIXES)
        conn.execute(text(f"""
            INSERT INTO stores (owner_id, name, city, description, created_at)
            SELECT
                1 + (g % :u),
                ({prefixes_sql})[1 + (g % {len(STORE_PREFIXES)})] || ' ' || ({cities_sql})[1 + (g % {len(CITIES)})] || ' ' || g,
                ({cities_sql})[1 + (g % {len(CITIES)})],
                'تولیدکننده و فروشنده محصولات بومی و باکیفیت در سراسر ایران',
                NOW() - ((g % 365) || ' days')::interval
            FROM generate_series(1, :n) AS g
        """), {"u": cfg["users"], "n": cfg["stores"]})
        conn.commit()
        print(f"  stores:      {cfg['stores']:>10,} rows ({time.perf_counter()-t1:.2f}s)")

        # 4. Products (note: ~15% contain 'عسل' for realistic search selectivity)
        t1 = time.perf_counter()
        names_sql = sql_array(PRODUCT_NAMES)
        descs_sql = sql_array(DESCRIPTIONS)
        conn.execute(text(f"""
            INSERT INTO products (store_id, name, description, price, rating, sales_count, stock, created_at)
            SELECT
                1 + (g % :s),
                ({names_sql})[1 + (g % {len(PRODUCT_NAMES)})] || ' مدل ' || g,
                ({descs_sql})[1 + (g % {len(DESCRIPTIONS)})],
                (10 + ((g::bigint * 37) % 4990)) * 1000,
                ROUND((1.0 + ((g::bigint * 17) % 41) / 10.0)::numeric, 1),
                ((g::bigint * 13) % 5000)::integer,
                g % 200,
                NOW() - ((g % 365) || ' days')::interval - ((g % 86400) || ' seconds')::interval
            FROM generate_series(1, :n) AS g
        """), {"s": cfg["stores"], "n": cfg["products"]})
        conn.commit()
        print(f"  products:    {cfg['products']:>10,} rows ({time.perf_counter()-t1:.2f}s)")

        # 5. Orders (ensure user 1 'loadtest_user' gets a realistic set of orders too!)
        t1 = time.perf_counter()
        conn.execute(text("""
            INSERT INTO orders (buyer_id, total_price, created_at)
            SELECT
                CASE
                    WHEN g <= LEAST(50, :n) THEN 1
                    ELSE 1 + (g % :u)
                END,
                (50 + (g * 23 % 2000)) * 1000,
                NOW() - ((g % 365) || ' days')::interval - ((g % 86400) || ' seconds')::interval
            FROM generate_series(1, :n) AS g
        """), {"u": cfg["users"], "n": cfg["orders"]})
        conn.commit()
        print(f"  orders:      {cfg['orders']:>10,} rows ({time.perf_counter()-t1:.2f}s)")

        # 6. Order Items (make sure user 1's first 5 orders include a honey product id=1 or 2)
        t1 = time.perf_counter()
        conn.execute(text("""
            INSERT INTO order_items (order_id, product_id, quantity, unit_price)
            SELECT
                1 + ((g - 1) % :o),
                CASE
                    WHEN g <= LEAST(5, :n) THEN 1 + (g % 3)
                    ELSE 1 + ((g::bigint * 7919) % :p)::integer
                END,
                1 + (g % 4),
                (20 + ((g::bigint * 19) % 1000)) * 1000
            FROM generate_series(1, :n) AS g
        """), {"o": cfg["orders"], "p": cfg["products"], "n": cfg["order_items"]})
        conn.commit()
        print(f"  order_items: {cfg['order_items']:>10,} rows ({time.perf_counter()-t1:.2f}s)")

        # Update planner stats
        print("  Running ANALYZE ...")
        conn.execute(text("ANALYZE users, carts, stores, products, orders, order_items"))
        conn.commit()

        db_size = conn.execute(text("SELECT pg_size_pretty(pg_database_size(current_database()))")).scalar()
        print(f"\nDONE in {time.perf_counter()-t0:.2f}s | Database size: {db_size}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--scale", choices=SCALES.keys(), required=True)
    args = parser.parse_args()
    seed(args.scale)
