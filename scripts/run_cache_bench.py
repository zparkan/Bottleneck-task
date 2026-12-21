"""
End-to-end Redis cache benchmark & verification suite.

Runs:
  1. Single-request cold vs warm timing on the 3 heavy analytics endpoints.
  2. Locust load tests (20 users, 30s each — keeps DB responsive while showing dramatic delta):
       - cache_off          (CACHE_MODE=off)
       - cache_ttl          (CACHE_MODE=ttl, TTL=60s)
       - cache_invalidation (CACHE_MODE=invalidation, no TTL)
  3. Records Redis cache stats (hits, misses, hit_ratio, keys_count, used_memory_human).
  4. Runs functional verification comparing:
       - TTL mode stale-data behavior after POST /v1/orders
       - Invalidation mode immediate freshness after POST /v1/orders

Outputs:
  - docs/results/cache_*_stats.csv / _stats_history.csv / .html
  - docs/results/cache_summary.json
"""

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES_DIR = os.path.join(ROOT, "docs", "results")
os.makedirs(RES_DIR, exist_ok=True)

PORT = 8001
HOST = f"http://127.0.0.1:{PORT}"


def find_redis_server() -> str | None:
    found = shutil.which("redis-server")
    if found:
        return found
    local_app = os.environ.get("LOCALAPPDATA", "")
    winget_dir = os.path.join(local_app, "Microsoft", "WinGet", "Packages")
    if os.path.isdir(winget_dir):
        for dirpath, _, filenames in os.walk(winget_dir):
            if "redis-server.exe" in filenames:
                return os.path.join(dirpath, "redis-server.exe")
    return None


def is_port_open(host: str, port: int) -> bool:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def start_redis_if_needed():
    if is_port_open("127.0.0.1", 6379):
        print("Redis is already running on 127.0.0.1:6379")
        return None
    exe = find_redis_server()
    if not exe:
        raise RuntimeError("redis-server.exe not found")
    print(f"Starting Redis server: {exe}")
    proc = subprocess.Popen(
        [exe, "--port", "6379", "--bind", "127.0.0.1", "--save", "", "--appendonly", "no"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(30):
        if is_port_open("127.0.0.1", 6379):
            print("Redis started and listening on 127.0.0.1:6379")
            return proc
        time.sleep(0.2)
    proc.terminate()
    raise RuntimeError("Redis failed to start on 127.0.0.1:6379")


def wait_for_health(url: str, timeout: float = 25.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.3)
    raise RuntimeError(f"Server did not become healthy at {url}")


def http_json(method: str, path: str, body: dict | None = None, headers: dict | None = None, timeout: float = 60.0):
    hdrs = {"Content-Type": "application/json"}
    if headers:
        hdrs.update(headers)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(f"{HOST}{path}", data=data, headers=hdrs, method=method)
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return resp.status, json.loads(raw), dict(resp.headers), elapsed_ms


def start_server(cache_mode: str, ttl_seconds: int = 60):
    env = os.environ.copy()
    env["CACHE_MODE"] = cache_mode
    env["CACHE_TTL_SECONDS"] = str(ttl_seconds)
    env["REDIS_URL"] = "redis://127.0.0.1:6379/0"
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(PORT), "--log-level", "warning"],
        cwd=ROOT,
        env=env,
    )
    wait_for_health(f"{HOST}/health")
    return proc


def stop_proc(proc):
    if proc is None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


def measure_single_requests(endpoints: list[str]) -> dict:
    results = {}
    for ep in endpoints:
        _, _, hdrs, ms = http_json("GET", ep)
        results[ep] = {
            "elapsed_ms": round(ms, 2),
            "x_cache": hdrs.get("X-Cache", hdrs.get("x-cache", "")),
            "cache_control": hdrs.get("Cache-Control", hdrs.get("cache-control", "")),
        }
    return results


def run_locust(name: str, users: int = 20, spawn_rate: int = 10, duration: str = "25s", hot_stores: int = 20):
    csv_prefix = os.path.join(RES_DIR, name)
    env = os.environ.copy()
    env["HOT_STORES"] = str(hot_stores)
    cmd = [
        sys.executable, "-m", "locust",
        "-f", os.path.join(ROOT, "locustfile_cache.py"),
        "--host", HOST,
        "--users", str(users),
        "--spawn-rate", str(spawn_rate),
        "--run-time", duration,
        "--headless",
        "--only-summary",
        "--csv", csv_prefix,
        "--html", f"{csv_prefix}.html",
    ]
    print(f"\n=== Running Locust [{name}]: users={users}, duration={duration}, hot_stores={hot_stores} ===")
    res = subprocess.run(cmd, cwd=ROOT, env=env)
    print(f"Locust [{name}] exited with code {res.returncode}")
    return res.returncode


def login_demo_user() -> str:
    _, data, _, _ = http_json(
        "POST",
        "/v1/auth/login",
        body={"username": "loadtest_user", "password": "Password123!"},
    )
    return data["token"]


def pick_product_for_store(store_id: int) -> dict:
    _, data, _, _ = http_json("GET", f"/v1/stores/{store_id}/products?page=1&limit=1")
    return data["items"][0]


def verify_mode_behavior(cache_mode: str, token: str, store_id: int = 1, product_id: int | None = None) -> dict:
    headers = {"Authorization": f"Bearer {token}"}
    http_json("DELETE", "/v1/cache")

    # 1. Cold read (MISS)
    _, before, h1, ms1 = http_json("GET", f"/v1/stores/{store_id}/stats")
    # 2. Warm read (HIT)
    _, warm, h2, ms2 = http_json("GET", f"/v1/stores/{store_id}/stats")
    # 3. Create a new order for a product in this store
    _, order_resp, _, _ = http_json(
        "POST",
        "/v1/orders",
        body={"items": [{"product_id": product_id, "quantity": 1}]},
        headers=headers,
    )
    # 4. Read immediately after order creation
    _, after, h3, ms3 = http_json("GET", f"/v1/stores/{store_id}/stats")
    # 5. One more read (to prove re-cached HIT in invalidation mode)
    _, after2, h4, ms4 = http_json("GET", f"/v1/stores/{store_id}/stats")

    return {
        "mode": cache_mode,
        "store_id": store_id,
        "product_id": product_id,
        "order_created_id": order_resp["id"],
        "invalidated_keys": order_resp["invalidated_keys"],
        "cold_read": {
            "x_cache": h1.get("X-Cache", h1.get("x-cache")),
            "ms": round(ms1, 2),
            "total_orders": before["total_orders"],
            "total_units_sold": before["total_units_sold"],
            "total_revenue": before["total_revenue"],
        },
        "warm_read": {
            "x_cache": h2.get("X-Cache", h2.get("x-cache")),
            "ms": round(ms2, 2),
            "total_orders": warm["total_orders"],
            "total_units_sold": warm["total_units_sold"],
            "total_revenue": warm["total_revenue"],
        },
        "after_order_read_1": {
            "x_cache": h3.get("X-Cache", h3.get("x-cache")),
            "ms": round(ms3, 2),
            "total_orders": after["total_orders"],
            "total_units_sold": after["total_units_sold"],
            "total_revenue": after["total_revenue"],
            "is_stale": after["total_orders"] == before["total_orders"],
        },
        "after_order_read_2": {
            "x_cache": h4.get("X-Cache", h4.get("x-cache")),
            "ms": round(ms4, 2),
            "total_orders": after2["total_orders"],
            "total_units_sold": after2["total_units_sold"],
            "total_revenue": after2["total_revenue"],
        },
    }


def prewarm_hot_keys(hot_stores: int = 20):
    print(f"Pre-warming hot cache keys (platform, top-products 10/20, stores 1..{hot_stores})...")
    http_json("GET", "/v1/analytics/platform")
    http_json("GET", "/v1/analytics/top-products?limit=10")
    http_json("GET", "/v1/analytics/top-products?limit=20")
    for sid in range(1, hot_stores + 1):
        http_json("GET", f"/v1/stores/{sid}/stats")


def main():
    redis_proc = start_redis_if_needed()
    summary = {
        "single_request": {},
        "cache_stats": {},
        "verification": {},
    }
    key_endpoints = [
        "/v1/analytics/platform",
        "/v1/analytics/top-products?limit=10",
        "/v1/stores/1/stats",
    ]

    try:
        # ------------------------------------------------------------------
        # Stage 1: CACHE_MODE=off (baseline — no cache)
        # ------------------------------------------------------------------
        print("\n================ STAGE 1: CACHE_MODE=off ================")
        srv = start_server("off")
        try:
            summary["single_request"]["off"] = measure_single_requests(key_endpoints)
            print("Single req (off):", json.dumps(summary["single_request"]["off"], indent=2))
            run_locust("cache_off", users=15, spawn_rate=5, duration="35s", hot_stores=20)
            _, stats, _, _ = http_json("GET", "/v1/cache/stats")
            summary["cache_stats"]["off"] = stats
        finally:
            stop_proc(srv)

        # ------------------------------------------------------------------
        # Stage 2: CACHE_MODE=ttl (Redis Cache-Aside with TTL=60s)
        # ------------------------------------------------------------------
        print("\n================ STAGE 2: CACHE_MODE=ttl (60s) ================")
        srv = start_server("ttl", ttl_seconds=60)
        try:
            http_json("DELETE", "/v1/cache")
            token = login_demo_user()
            prod = pick_product_for_store(1)
            summary["verification"]["ttl"] = verify_mode_behavior("ttl", token, store_id=1, product_id=prod["id"])
            print("TTL verification:", json.dumps(summary["verification"]["ttl"], indent=2))

            http_json("DELETE", "/v1/cache")
            # Record true cold MISS timings, then warm HIT timings
            summary["single_request"]["ttl_cold"] = measure_single_requests(key_endpoints)
            summary["single_request"]["ttl_warm"] = measure_single_requests(key_endpoints)
            print("Single req (ttl_cold):", json.dumps(summary["single_request"]["ttl_cold"], indent=2))
            print("Single req (ttl_warm):", json.dumps(summary["single_request"]["ttl_warm"], indent=2))

            # Pre-warm remaining hot keys so steady-state Locust measures Redis without a cold-start stampede
            prewarm_hot_keys(20)
            run_locust("cache_ttl", users=15, spawn_rate=5, duration="25s", hot_stores=20)
            _, stats, _, _ = http_json("GET", "/v1/cache/stats")
            summary["cache_stats"]["ttl"] = stats
            print("Redis stats (ttl):", json.dumps(stats, indent=2))
        finally:
            stop_proc(srv)

        # ------------------------------------------------------------------
        # Stage 3: CACHE_MODE=invalidation (Redis Cache-Aside, NO TTL)
        # ------------------------------------------------------------------
        print("\n================ STAGE 3: CACHE_MODE=invalidation (no TTL) ================")
        srv = start_server("invalidation")
        try:
            http_json("DELETE", "/v1/cache")
            token = login_demo_user()
            prod = pick_product_for_store(1)
            summary["verification"]["invalidation"] = verify_mode_behavior(
                "invalidation", token, store_id=1, product_id=prod["id"]
            )
            print("Invalidation verification:", json.dumps(summary["verification"]["invalidation"], indent=2))

            http_json("DELETE", "/v1/cache")
            summary["single_request"]["inv_cold"] = measure_single_requests(key_endpoints)
            summary["single_request"]["inv_warm"] = measure_single_requests(key_endpoints)

            prewarm_hot_keys(20)
            run_locust("cache_invalidation", users=15, spawn_rate=5, duration="25s", hot_stores=20)
            _, stats, _, _ = http_json("GET", "/v1/cache/stats")
            summary["cache_stats"]["invalidation"] = stats
            print("Redis stats (invalidation):", json.dumps(stats, indent=2))
        finally:
            stop_proc(srv)

        out_path = os.path.join(RES_DIR, "cache_summary.json")
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)
        print(f"\nSaved summary -> {out_path}")
    finally:
        stop_proc(redis_proc)


if __name__ == "__main__":
    main()
