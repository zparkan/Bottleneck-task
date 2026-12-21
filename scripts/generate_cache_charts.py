"""
Generates presentation-ready comparison charts for the Redis Caching task.
Saves PNGs to docs/charts/cache_*.png without overwriting the previous load-test charts.
"""

import csv
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES_DIR = os.path.join(ROOT, "docs", "results")
CHART_DIR = os.path.join(ROOT, "docs", "charts")
os.makedirs(CHART_DIR, exist_ok=True)

plt.rcParams.update({
    "figure.facecolor": "white",
    "axes.facecolor": "#f8fafc",
    "axes.grid": True,
    "grid.color": "#e2e8f0",
    "grid.linestyle": "--",
    "grid.linewidth": 0.7,
    "font.size": 10,
})


def load_stats_csv(prefix: str) -> dict:
    path = os.path.join(RES_DIR, f"{prefix}_stats.csv")
    if not os.path.exists(path):
        return {}
    rows = {}
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            name = r["Name"]
            rows[name] = {
                "requests": int(float(r["Request Count"] or 0)),
                "failures": int(float(r["Failure Count"] or 0)),
                "avg": float(r["Average Response Time"] or 0),
                "p50": float(r["50%"] or 0),
                "p95": float(r["95%"] or 0),
                "p99": float(r["99%"] or 0),
                "rps": float(r["Requests/s"] or 0),
            }
    return rows


def _to_float(val):
    if not val or val == "N/A":
        return np.nan
    return float(val)


def load_history_csv(prefix: str):
    path = os.path.join(RES_DIR, f"{prefix}_stats_history.csv")
    if not os.path.exists(path):
        return None
    ts, rps, p50, p95 = [], [], [], []
    with open(path, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        t0 = None
        for r in reader:
            if r["Name"] != "Aggregated":
                continue
            t = int(r["Timestamp"])
            if t0 is None:
                t0 = t
            ts.append(t - t0)
            rps.append(_to_float(r["Requests/s"]))
            p50.append(_to_float(r["50%"]))
            p95.append(_to_float(r["95%"]))
    return dict(t=ts, rps=rps, p50=p50, p95=p95)


def fmt_ms(v: float) -> str:
    if v >= 1000:
        return f"{v/1000:.2f}s"
    if v >= 10:
        return f"{v:.0f} ms"
    return f"{v:.1f} ms"


def chart_overall():
    off = load_stats_csv("cache_off")
    ttl = load_stats_csv("cache_ttl")
    inv = load_stats_csv("cache_invalidation")
    if "Aggregated" not in off or "Aggregated" not in ttl or "Aggregated" not in inv:
        print("Missing aggregated CSVs for chart_overall")
        return

    metrics = ["Avg", "P50", "P95", "P99"]
    v_off = [off["Aggregated"][k] for k in ("avg", "p50", "p95", "p99")]
    v_ttl = [ttl["Aggregated"][k] for k in ("avg", "p50", "p95", "p99")]
    v_inv = [inv["Aggregated"][k] for k in ("avg", "p50", "p95", "p99")]

    x = np.arange(len(metrics))
    w = 0.25
    fig, ax = plt.subplots(figsize=(10.5, 5.2))
    b1 = ax.bar(x - w, v_off, w, label="No Cache (PostgreSQL)", color="#ef4444")
    b2 = ax.bar(x, v_ttl, w, label="Redis Cache (TTL=60s)", color="#3b82f6")
    b3 = ax.bar(x + w, v_inv, w, label="Redis Cache (Invalidation, No TTL)", color="#10b981")
    ax.set_yscale("log")
    for bars in (b1, b2, b3):
        for bar in bars:
            h = bar.get_height()
            ax.annotate(fmt_ms(h), (bar.get_x() + bar.get_width() / 2, h),
                        ha="center", va="bottom", fontsize=8, fontweight="bold",
                        xytext=(0, 2), textcoords="offset points")
    ax.set_xticks(x)
    ax.set_xticklabels(metrics)
    ax.set_ylabel("Response Time (ms, log scale) — lower is better")
    ax.set_ylim(1, max(v_off) * 3.0)
    ax.set_title("Heavy Analytics APIs (1M Dataset): Latency Before vs After Redis Cache", fontweight="bold")
    ax.legend()
    plt.tight_layout()
    plt.savefig(os.path.join(CHART_DIR, "cache_01_latency_comparison.png"), dpi=150)
    plt.close()

    # 2. RPS comparison
    labels = ["No Cache\n(PostgreSQL)", "Redis Cache\n(TTL = 60s)", "Redis Cache\n(Invalidation, No TTL)"]
    rpss = [off["Aggregated"]["rps"], ttl["Aggregated"]["rps"], inv["Aggregated"]["rps"]]
    colors = ["#ef4444", "#3b82f6", "#10b981"]

    fig, ax = plt.subplots(figsize=(9, 4.8))
    bars = ax.bar(np.arange(3), rpss, 0.5, color=colors)
    base = rpss[0] if rpss[0] > 0 else 1.0
    for i, bar in enumerate(bars):
        h = bar.get_height()
        extra = f"\n({h/base:.1f}x)" if i > 0 and rpss[0] > 0 else ""
        ax.annotate(f"{h:.1f} RPS{extra}", (bar.get_x() + bar.get_width() / 2, h),
                    ha="center", va="bottom", fontsize=10, fontweight="bold",
                    xytext=(0, 4), textcoords="offset points")
    ax.set_xticks(np.arange(3))
    ax.set_xticklabels(labels)
    ax.set_ylabel("Throughput (Requests / sec) — higher is better")
    ax.set_ylim(0, max(rpss) * 1.28)
    ax.set_title("Heavy Analytics APIs Throughput: Before vs After Redis Cache (15 Users)", fontweight="bold")
    plt.tight_layout()
    plt.savefig(os.path.join(CHART_DIR, "cache_02_rps_comparison.png"), dpi=150)
    plt.close()


def chart_per_endpoint():
    off = load_stats_csv("cache_off")
    ttl = load_stats_csv("cache_ttl")
    inv = load_stats_csv("cache_invalidation")
    endpoints = [
        "GET /v1/analytics/platform",
        "GET /v1/analytics/top-products",
        "GET /v1/stores/{id}/stats",
    ]
    present = [e for e in endpoints if e in ttl and e in inv]
    if not present:
        return

    y = np.arange(len(present))
    h = 0.25
    fig, ax = plt.subplots(figsize=(10.5, 5.2))
    v_off = [off.get(e, {"p50": 35000})["p50"] for e in present]
    v_ttl = [ttl[e]["p50"] for e in present]
    v_inv = [inv[e]["p50"] for e in present]

    b1 = ax.barh(y + h, v_off, h, label="No Cache (PostgreSQL)", color="#ef4444")
    b2 = ax.barh(y, v_ttl, h, label="Redis Cache (TTL=60s)", color="#3b82f6")
    b3 = ax.barh(y - h, v_inv, h, label="Redis Cache (Invalidation, No TTL)", color="#10b981")
    ax.set_xscale("log")

    for i, bar in enumerate(b1):
        w = bar.get_width()
        txt = ">35s (no completed)" if present[i] not in off else fmt_ms(w)
        ax.annotate(txt, (w, bar.get_y() + bar.get_height() / 2),
                    va="center", ha="left", fontsize=8.5, fontweight="bold",
                    xytext=(4, 0), textcoords="offset points")
    for bars in (b2, b3):
        for bar in bars:
            w = bar.get_width()
            ax.annotate(fmt_ms(w), (w, bar.get_y() + bar.get_height() / 2),
                        va="center", ha="left", fontsize=8.5, fontweight="bold",
                        xytext=(4, 0), textcoords="offset points")

    ax.set_yticks(y)
    ax.set_yticklabels([e.replace("GET ", "") for e in present], fontsize=9.5)
    ax.set_xlabel("Median Response Time P50 (ms, log scale) — lower is better")
    ax.set_xlim(1, max(v_off) * 16.0)
    ax.set_title("Per-Endpoint P50 Latency: PostgreSQL Aggregation vs Redis Cache", fontweight="bold", pad=38)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.02), ncol=3, frameon=True)
    plt.tight_layout()
    plt.savefig(os.path.join(CHART_DIR, "cache_03_per_endpoint_p50.png"), dpi=150)
    plt.close()


def chart_cold_vs_warm():
    path = os.path.join(RES_DIR, "cache_summary.json")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        summary = json.load(f)

    cold = summary.get("single_request", {}).get("ttl_cold", {})
    warm = summary.get("single_request", {}).get("ttl_warm", {})
    if not cold or not warm:
        return

    eps = list(cold.keys())
    cold_ms = [cold[e]["elapsed_ms"] for e in eps]
    warm_ms = [warm[e]["elapsed_ms"] for e in eps]
    short = [e.replace("/v1/", "") for e in eps]

    x = np.arange(len(eps))
    w = 0.34
    fig, ax = plt.subplots(figsize=(9.8, 4.9))
    b1 = ax.bar(x - w / 2, cold_ms, w, label="Cold MISS (PostgreSQL)", color="#f97316")
    b2 = ax.bar(x + w / 2, warm_ms, w, label="Warm HIT (Redis)", color="#10b981")
    ax.set_yscale("log")
    for i in range(len(eps)):
        c_val, w_val = cold_ms[i], warm_ms[i]
        ax.annotate(fmt_ms(c_val), (b1[i].get_x() + b1[i].get_width() / 2, c_val),
                    ha="center", va="bottom", fontsize=8.5, fontweight="bold", xytext=(0, 2), textcoords="offset points")
        sp = f"\n({c_val/w_val:.0f}x faster)" if w_val > 0 else ""
        ax.annotate(f"{fmt_ms(w_val)}{sp}", (b2[i].get_x() + b2[i].get_width() / 2, w_val),
                    ha="center", va="bottom", fontsize=8, fontweight="bold", xytext=(0, 2), textcoords="offset points")
    ax.set_xticks(x)
    ax.set_xticklabels(short)
    ax.set_ylabel("Single Request Latency (ms, log scale)")
    ax.set_ylim(0.5, max(cold_ms) * 3.5)
    ax.set_title("Single Request: Cold Cache MISS (DB) vs Warm Cache HIT (Redis)", fontweight="bold")
    ax.legend()
    plt.tight_layout()
    plt.savefig(os.path.join(CHART_DIR, "cache_04_cold_vs_warm.png"), dpi=150)
    plt.close()


def chart_timeline():
    h_off = load_history_csv("cache_off")
    h_ttl = load_history_csv("cache_ttl")
    h_inv = load_history_csv("cache_invalidation")
    if not h_off or not h_ttl or not h_inv:
        return

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10.2, 6.6))
    ax1.plot(h_off["t"], h_off["rps"], color="#ef4444", linewidth=2, marker="o", markersize=3, label="No Cache")
    ax1.plot(h_ttl["t"], h_ttl["rps"], color="#3b82f6", linewidth=2, marker="o", markersize=3, label="Redis TTL=60s")
    ax1.plot(h_inv["t"], h_inv["rps"], color="#10b981", linewidth=2, marker="o", markersize=3, label="Redis Invalidation (No TTL)")
    ax1.set_ylabel("Requests / sec (RPS)")
    ax1.set_title("Locust Time-Series (Heavy Analytics): Throughput (RPS)", fontweight="bold")
    ax1.legend()

    ax2.plot(h_off["t"], h_off["p95"], color="#ef4444", linewidth=2, marker="o", markersize=3, label="No Cache P95")
    ax2.plot(h_ttl["t"], h_ttl["p95"], color="#3b82f6", linewidth=2, marker="o", markersize=3, label="Redis TTL=60s P95")
    ax2.plot(h_inv["t"], h_inv["p95"], color="#10b981", linewidth=2, marker="o", markersize=3, label="Redis Invalidation P95")
    ax2.set_yscale("log")
    ax2.set_xlabel("Elapsed Time (s)")
    ax2.set_ylabel("P95 Response Time (ms, log scale)")
    ax2.set_title("Locust Time-Series (Heavy Analytics): P95 Response Time", fontweight="bold")
    ax2.legend()

    plt.tight_layout()
    plt.savefig(os.path.join(CHART_DIR, "cache_05_timeline.png"), dpi=150)
    plt.close()


if __name__ == "__main__":
    chart_overall()
    chart_per_endpoint()
    chart_cold_vs_warm()
    chart_timeline()
    print("Generated cache charts:", sorted(f for f in os.listdir(CHART_DIR) if f.startswith("cache_")))
