"""
Locust load test specifically for heavy analytics endpoints (Cache task).

Compares:
  1. CACHE_MODE=off           (no cache — every request aggregates PostgreSQL)
  2. CACHE_MODE=ttl           (Redis Cache-Aside with TTL=60s)
  3. CACHE_MODE=invalidation  (Redis Cache-Aside without TTL, invalidated on POST /v1/orders)

Env vars:
  HOT_STORES (default 20) — number of popular stores queried repeatedly
"""

import os
import random

from locust import HttpUser, between, task

HOT_STORES = int(os.getenv("HOT_STORES", "20"))


class CacheAnalyticsUser(HttpUser):
    wait_time = between(0.05, 0.25)

    @task(2)
    def platform_analytics(self):
        self.client.get(
            "/v1/analytics/platform",
            name="GET /v1/analytics/platform",
        )

    @task(3)
    def top_products(self):
        limit = random.choice([10, 20])
        self.client.get(
            f"/v1/analytics/top-products?limit={limit}",
            name="GET /v1/analytics/top-products",
        )

    @task(5)
    def store_stats(self):
        sid = random.randint(1, HOT_STORES)
        self.client.get(
            f"/v1/stores/{sid}/stats",
            name="GET /v1/stores/{id}/stats",
        )
