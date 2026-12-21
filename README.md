# Online Shop API

A REST API for an online marketplace, built with **FastAPI**, **PostgreSQL** and **SQLAlchemy 2.0**.

## Implemented endpoints

| Method | Path | Access | Description |
|--------|------|--------|-------------|
| POST | `/v1/auth/register` | public | Register (also creates an empty cart) |
| POST | `/v1/auth/login` | public | Login, returns a JWT token |
| GET | `/v1/users/me` | login | Current user info |
| POST | `/v1/stores` | login | Create a store (supports `city`) |
| GET | `/v1/stores/{store_id}` | public | Store details |
| GET | `/v1/stores/{store_id}/stats` | public | Store sales analytics (orders, units, GMV, averages, top 5 products) — Redis cached |
| GET | `/v1/stores/{store_id}/products` | public | Paginated products of a store |
| POST | `/v1/stores/{store_id}/products` | store owner | Add a product to a store |
| GET | `/v1/products` | public | List/search products (`q`, `min_price`, `max_price`, `min_rating`, `city`, `sort`, `page`, `limit`, `include_total`, `exact_count`) |
| GET | `/v1/products/{product_id}` | public | Product details |
| GET | `/v1/orders` | login | Current user's orders (`q` searches orders by product name, e.g. `عسل`) |
| POST | `/v1/orders` | login | Create a new order (invalidates affected Redis keys when `CACHE_MODE=invalidation`) |
| GET | `/v1/analytics/platform` | public | Platform-wide GMV, avg cart value & sales by city — Redis cached |
| GET | `/v1/analytics/top-products` | public | Best-selling products across `order_items` — Redis cached |
| GET | `/v1/cache/stats` | public | Cache mode, hits, misses, hit ratio & Redis memory usage |
| DELETE | `/v1/cache` | public | Flush cache and reset metrics |

## Redis caching report & benchmarks

See the full Persian caching report with concepts, TTL vs Invalidation proof, `Hit Ratio`, and comparison charts in [`docs/CACHE_REPORT.md`](docs/CACHE_REPORT.md).

```bash
# Run full before/after Redis cache benchmark (off | ttl | invalidation)
python scripts/run_cache_bench.py

# Regenerate cache comparison charts in docs/charts/cache_*.png
python scripts/generate_cache_charts.py
```

## Load testing & optimization report

See the full Persian report with real metrics, `EXPLAIN ANALYZE` results, and charts in [`docs/REPORT.md`](docs/REPORT.md).

```bash
# Install load-testing & charting tools
pip install -r requirements-dev.txt

# Seed mock data (empty | 100k | 1m)
python scripts/seed_db.py --scale 1m

# Apply or drop secondary + GIN trigram indexes
python scripts/apply_sql.py scripts/add_indexes.sql
python scripts/apply_sql.py scripts/drop_indexes.sql

# Run EXPLAIN ANALYZE snapshots
python scripts/explain_queries.py --label 1m_after

# Run Locust Web UI
locust -f locustfile.py --host http://127.0.0.1:8000

# Run headless Locust benchmark
python scripts/run_locust_bench.py --name locust_1m_final --users 30 --spawn-rate 10 --duration 40s --max-product 1000000 --max-store 20000

# Regenerate comparison charts in docs/charts/
python scripts/generate_charts.py
```

## Setup

1. Install PostgreSQL and create a database named `shop_db`.
2. Clone the repo and create a virtual environment:
   ```bash
   python -m venv venv
   venv\Scripts\activate        # Linux/macOS: source venv/bin/activate
   pip install -r requirements.txt
   ```
3. Copy `.env.example` to `.env` and fill it in:
   ```
   DATABASE_URL=postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/shop_db
   SECRET_KEY=any-long-random-string
   ```
4. Run:
   ```bash
   uvicorn app.main:app --reload
   ```
5. Open http://127.0.0.1:8000/docs (Swagger UI). Tables are created automatically on startup.

## Project structure

```
app/
├── main.py            # app creation, routers, create_all
├── dependencies.py    # get_current_user (JWT auth)
├── core/              # database connection, password hashing, token creation
├── models/            # SQLAlchemy models (one file per table group)
├── schemas/           # Pydantic request/response schemas
└── routers/           # API endpoints (auth, users, stores, products)
```

Database design: see the ERD of the project (users, stores, products, carts, cart_items, orders, order_items).