"""
Locust load test for Online Shop (Basalam-like) API.

Run interactively (Web UI on http://localhost:8089):
    locust -f locustfile.py --host http://127.0.0.1:8000

Run headless (example):
    locust -f locustfile.py --host http://127.0.0.1:8000 --users 50 --spawn-rate 10 --run-time 30s --headless --csv docs/results/run

Optional env vars:
    MAX_PRODUCT_ID  (default 100000)
    MAX_STORE_ID    (default 5000)
    AUTH_TEST=1     (runs ONLY CPU-bound login test to isolate bcrypt cost)
"""

import os
import random

import requests
from locust import HttpUser, between, task

MAX_PRODUCT_ID = int(os.getenv("MAX_PRODUCT_ID", "20"))
MAX_STORE_ID = int(os.getenv("MAX_STORE_ID", "5"))
AUTH_TEST = os.getenv("AUTH_TEST", "0") == "1"

CITIES = ["تهران", "اصفهان", "مشهد", "شیراز", "تبریز", "قم", "یزد", "کرمان", "رشت", "اهواز"]
SEARCH_TERMS = ["عسل", "زعفران", "پسته", "چای", "خرما", "روغن", "گلاب"]


class ShopUser(HttpUser):
    wait_time = between(0.1, 0.5)
    token = None

    def on_start(self):
        # Login once per simulated user via raw requests so bcrypt setup doesn't pollute DB-read latency percentiles
        if not AUTH_TEST:
            resp = requests.post(
                f"{self.host}/v1/auth/login",
                json={"username": "loadtest_user", "password": "Password123!"},
                timeout=15,
            )
            if resp.status_code == 200:
                self.token = resp.json()["token"]

    @property
    def auth_headers(self):
        if self.token:
            return {"Authorization": f"Bearer {self.token}"}
        return {}

    @task(0 if AUTH_TEST else 3)
    def list_products_default(self):
        self.client.get(
            "/v1/products?page=1&limit=20",
            name="GET /v1/products (default)",
        )

    @task(0 if AUTH_TEST else 2)
    def list_products_search(self):
        term = random.choice(SEARCH_TERMS)
        self.client.get(
            f"/v1/products?q={term}&page=1&limit=20",
            name="GET /v1/products?q=...",
        )

    @task(0 if AUTH_TEST else 3)
    def list_products_filtered_sorted(self):
        city = random.choice(CITIES)
        min_price = random.choice([50_000, 100_000, 500_000])
        max_price = min_price + 2_000_000
        min_rating = random.choice([3.0, 3.5, 4.0])
        sort = random.choice(["price_asc", "price_desc", "sales_desc"])
        self.client.get(
            f"/v1/products?city={city}&min_price={min_price}&max_price={max_price}&min_rating={min_rating}&sort={sort}&page=1&limit=20",
            name="GET /v1/products (filter+join+sort)",
        )

    @task(0 if AUTH_TEST else 2)
    def get_product_detail(self):
        pid = random.randint(1, MAX_PRODUCT_ID)
        self.client.get(
            f"/v1/products/{pid}",
            name="GET /v1/products/{id}",
        )

    @task(0 if AUTH_TEST else 2)
    def get_store_products(self):
        sid = random.randint(1, MAX_STORE_ID)
        self.client.get(
            f"/v1/stores/{sid}/products?page=1&limit=20",
            name="GET /v1/stores/{id}/products",
        )

    @task(0 if AUTH_TEST else 1)
    def get_store_detail(self):
        sid = random.randint(1, MAX_STORE_ID)
        self.client.get(
            f"/v1/stores/{sid}",
            name="GET /v1/stores/{id}",
        )

    @task(0 if AUTH_TEST else 2)
    def list_orders_search(self):
        if not self.token:
            return
        self.client.get(
            "/v1/orders?q=عسل&page=1&limit=20",
            headers=self.auth_headers,
            name="GET /v1/orders?q=عسل",
        )

    @task(0 if AUTH_TEST else 1)
    def get_me(self):
        if not self.token:
            return
        self.client.get(
            "/v1/users/me",
            headers=self.auth_headers,
            name="GET /v1/users/me",
        )

    @task(1 if AUTH_TEST else 0)
    def auth_login_cpu_test(self):
        self.client.post(
            "/v1/auth/login",
            json={"username": "loadtest_user", "password": "Password123!"},
            name="POST /v1/auth/login (bcrypt)",
        )
