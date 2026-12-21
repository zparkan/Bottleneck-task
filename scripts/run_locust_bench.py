"""
Starts FastAPI (uvicorn) cleanly, waits for /health, runs a headless Locust benchmark,
records CSV stats, and cleanly terminates uvicorn.

Usage:
    python scripts/run_locust_bench.py --name locust_empty --users 30 --spawn-rate 10 --duration 25s --max-product 20 --max-store 5
"""

import argparse
import os
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES_DIR = os.path.join(ROOT, "docs", "results")
os.makedirs(RES_DIR, exist_ok=True)


def wait_for_health(url: str, timeout: float = 20.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.3)
    raise RuntimeError(f"Server did not become healthy at {url} within {timeout}s")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True)
    parser.add_argument("--users", type=int, default=30)
    parser.add_argument("--spawn-rate", type=int, default=10)
    parser.add_argument("--duration", default="25s")
    parser.add_argument("--max-product", type=int, default=20)
    parser.add_argument("--max-store", type=int, default=5)
    parser.add_argument("--auth-test", action="store_true")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    py = sys.executable
    host = f"http://127.0.0.1:{args.port}"
    csv_prefix = os.path.join(RES_DIR, args.name)

    server = subprocess.Popen(
        [py, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(args.port), "--log-level", "warning"],
        cwd=ROOT,
    )
    try:
        wait_for_health(f"{host}/health")
        print(f"\n=== Running Locust [{args.name}]: users={args.users}, spawn={args.spawn_rate}, duration={args.duration} ===")
        env = os.environ.copy()
        env["MAX_PRODUCT_ID"] = str(args.max_product)
        env["MAX_STORE_ID"] = str(args.max_store)
        env["AUTH_TEST"] = "1" if args.auth_test else "0"

        cmd = [
            py, "-m", "locust",
            "-f", os.path.join(ROOT, "locustfile.py"),
            "--host", host,
            "--users", str(args.users),
            "--spawn-rate", str(args.spawn_rate),
            "--run-time", args.duration,
            "--headless",
            "--only-summary",
            "--csv", csv_prefix,
            "--html", f"{csv_prefix}.html",
        ]
        res = subprocess.run(cmd, cwd=ROOT, env=env)
        print(f"Locust finished with code {res.returncode} -> {csv_prefix}_stats.csv")
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()


if __name__ == "__main__":
    main()
