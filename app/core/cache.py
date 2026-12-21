"""
Redis cache helper supporting three explicit modes via environment variables:
  - off:          Caching disabled (baseline DB queries)
  - ttl:          Cache-Aside with TTL (no manual invalidation on writes)
  - invalidation: Cache-Aside without TTL (keys persist until manually invalidated on POST /v1/orders)

Tracks Hit / Miss / Invalidation counters in Redis so Hit Ratio can be inspected via GET /v1/cache/stats.
Fails open gracefully if Redis is temporarily unavailable.
"""

import json
import logging
import os
from typing import Any

import redis

logger = logging.getLogger(__name__)

REDIS_URL = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0")
CACHE_MODE = os.getenv("CACHE_MODE", "invalidation").strip().lower()
CACHE_TTL_SECONDS = int(os.getenv("CACHE_TTL_SECONDS", "60"))

# Metric keys (stored in Redis so multiple workers share accurate stats)
METRIC_HITS = "metrics:cache:hits"
METRIC_MISSES = "metrics:cache:misses"
METRIC_INVALIDATIONS = "metrics:cache:invalidations"

_client: redis.Redis | None = None


def get_redis_client() -> redis.Redis | None:
    global _client
    if CACHE_MODE == "off":
        return None
    if _client is None:
        _client = redis.Redis.from_url(
            REDIS_URL,
            decode_responses=True,
            socket_connect_timeout=1.5,
            socket_timeout=1.5,
            max_connections=50,
        )
    return _client


def get_cached(key: str) -> tuple[Any | None, str]:
    """
    Returns (value, status) where status is 'HIT', 'MISS', or 'BYPASS'.
    """
    client = get_redis_client()
    if client is None:
        return None, "BYPASS"

    try:
        raw = client.get(key)
        if raw is not None:
            client.incr(METRIC_HITS)
            return json.loads(raw), "HIT"
        client.incr(METRIC_MISSES)
        return None, "MISS"
    except Exception as exc:
        logger.warning("Redis GET failed for %s: %s", key, exc)
        return None, "BYPASS"


def set_cached(key: str, value: Any) -> None:
    """
    Stores JSON-serialized value in Redis.
    - ttl mode: uses EX = CACHE_TTL_SECONDS
    - invalidation mode: stores without expiration (no TTL)
    """
    client = get_redis_client()
    if client is None:
        return

    try:
        payload = json.dumps(value, ensure_ascii=False, default=str)
        if CACHE_MODE == "ttl":
            client.setex(key, CACHE_TTL_SECONDS, payload)
        else:
            # invalidation mode (no TTL): stays cached until invalidated
            client.set(key, payload)
    except Exception as exc:
        logger.warning("Redis SET failed for %s: %s", key, exc)


def invalidate_keys(keys: list[str]) -> int:
    """Deletes exact keys. Only used when CACHE_MODE == 'invalidation'."""
    if CACHE_MODE != "invalidation" or not keys:
        return 0
    client = get_redis_client()
    if client is None:
        return 0
    try:
        deleted = client.delete(*keys)
        if deleted:
            client.incrby(METRIC_INVALIDATIONS, deleted)
        return int(deleted)
    except Exception as exc:
        logger.warning("Redis DELETE failed for %s: %s", keys, exc)
        return 0


def invalidate_pattern(pattern: str) -> int:
    """Deletes keys matching a glob pattern via SCAN (safe, non-blocking)."""
    if CACHE_MODE != "invalidation":
        return 0
    client = get_redis_client()
    if client is None:
        return 0
    try:
        deleted = 0
        batch: list[str] = []
        for k in client.scan_iter(match=pattern, count=200):
            batch.append(k)
            if len(batch) >= 200:
                deleted += int(client.delete(*batch))
                batch.clear()
        if batch:
            deleted += int(client.delete(*batch))
        if deleted:
            client.incrby(METRIC_INVALIDATIONS, deleted)
        return deleted
    except Exception as exc:
        logger.warning("Redis SCAN/DELETE failed for %s: %s", pattern, exc)
        return 0


def invalidate_order_related_caches(store_ids: set[int]) -> int:
    """
    Invalidates all cached analytics affected by a new order:
      - store sales stats for each affected store
      - platform-wide analytics
      - top-selling products leaderboard (all limit variants)
    """
    if CACHE_MODE != "invalidation":
        return 0
    exact_keys = ["analytics:platform"] + [f"store_stats:{sid}" for sid in store_ids]
    deleted = invalidate_keys(exact_keys)
    deleted += invalidate_pattern("analytics:top_products:*")
    return deleted


def get_cache_stats() -> dict[str, Any]:
    client = get_redis_client()
    if client is None:
        return {
            "mode": CACHE_MODE,
            "ttl_seconds": None,
            "connected": False,
            "hits": 0,
            "misses": 0,
            "hit_ratio": 0.0,
            "invalidations": 0,
            "keys_count": 0,
            "used_memory_human": "0B",
        }
    try:
        hits = int(client.get(METRIC_HITS) or 0)
        misses = int(client.get(METRIC_MISSES) or 0)
        invalidations = int(client.get(METRIC_INVALIDATIONS) or 0)
        total = hits + misses
        info_mem = client.info("memory")
        return {
            "mode": CACHE_MODE,
            "ttl_seconds": CACHE_TTL_SECONDS if CACHE_MODE == "ttl" else None,
            "connected": True,
            "hits": hits,
            "misses": misses,
            "hit_ratio": round(hits / total, 4) if total > 0 else 0.0,
            "invalidations": invalidations,
            "keys_count": int(client.dbsize()),
            "used_memory_human": info_mem.get("used_memory_human", "0B"),
        }
    except Exception as exc:
        logger.warning("Redis stats failed: %s", exc)
        return {
            "mode": CACHE_MODE,
            "ttl_seconds": CACHE_TTL_SECONDS if CACHE_MODE == "ttl" else None,
            "connected": False,
            "error": str(exc),
        }


def reset_cache_and_metrics() -> None:
    client = get_redis_client()
    if client is None:
        return
    client.flushdb()


def apply_cache_headers(response, cache_status: str) -> None:
    response.headers["X-Cache"] = cache_status
    response.headers["X-Cache-Mode"] = CACHE_MODE
    if CACHE_MODE == "ttl" and cache_status in ("HIT", "MISS"):
        response.headers["Cache-Control"] = f"public, max-age={CACHE_TTL_SECONDS}"
    elif CACHE_MODE == "invalidation" and cache_status in ("HIT", "MISS"):
        response.headers["Cache-Control"] = "no-cache"
    else:
        response.headers["Cache-Control"] = "no-store"
