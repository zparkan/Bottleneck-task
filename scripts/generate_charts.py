"""
Generates clean, presentation-ready comparison charts from Locust CSVs and
EXPLAIN ANALYZE JSONs. Saves PNGs to docs/charts/.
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
            if name.startswith("[setup]"):
                continue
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
    ts, rps, p50, p95, p99, users = [], [], [], [], [], []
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
            p99.append(_to_float(r["99%"]))
            users.append(int(float(r["User Count"] or 0)))
    return dict(t=ts, rps=rps, p50=p50, p95=p95, p99=p99, users=users)


def load_explain(label: str):
    path = os.path.join(RES_DIR, f"explain_{label}.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def fmt_ms(v: float) -> str:
    if v >= 1000:
        return f"{v/1000:.1f}s"
    return f"{v:.0f}"


def chart_scaling():
    stages = [
        ("Empty\n(20 prod)", "locust_empty"),
        ("100K\n(Before)", "locust_100k_before"),
        ("1M\n(Before)", "locust_1m_before"),
        ("1M\n(Round 1:\nIdx+Pool)", "locust_1m_after"),
        ("1M\n(Round 2:\n+CappedCnt)", "locust_1m_final"),
    ]
    labels, p50s, p95s, p99s, avgs, rpss = [], [], [], [], [], []
    for lbl, pref in stages:
        data = load_stats_csv(pref)
        if "Aggregated" not in data:
            continue
        agg = data["Aggregated"]
        labels.append(lbl)
        avgs.append(agg["avg"])
        p50s.append(agg["p50"])
        p95s.append(agg["p95"])
        p99s.append(agg["p99"])
        rpss.append(agg["rps"])

    x = np.arange(len(labels))
    w = 0.2

    # 1. Latency percentiles across all stages (log scale so 16ms and 19,000ms are both readable!)
    fig, ax = plt.subplots(figsize=(11, 5.5))
    b1 = ax.bar(x - 1.5*w, avgs, w, label="Avg", color="#94a3b8")
    b2 = ax.bar(x - 0.5*w, p50s, w, label="P50 (Median)", color="#3b82f6")
    b3 = ax.bar(x + 0.5*w, p95s, w, label="P95", color="#f59e0b")
    b4 = ax.bar(x + 1.5*w, p99s, w, label="P99", color="#ef4444")
    ax.set_yscale("log")
    for bars in (b1, b2, b3, b4):
        for bar in bars:
            h = bar.get_height()
            ax.annotate(fmt_ms(h), (bar.get_x()+bar.get_width()/2, h),
                        ha="center", va="bottom", fontsize=7.5, xytext=(0, 2), textcoords="offset points")
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("Response Time (ms, log scale) — lower is better")
    ax.set_ylim(5, max(p99s) * 2.5)
    ax.set_title("Latency Percentiles Across DB Scales & Optimization Rounds (30 Users)", fontweight="bold")
    ax.legend(loc="upper left")
    plt.tight_layout()
    plt.savefig(os.path.join(CHART_DIR, "01_scaling_latency.png"), dpi=150)
    plt.close()

    # 2. RPS across all stages
    colors = ["#0ea5e9", "#f97316", "#ef4444", "#eab308", "#10b981"]
    fig, ax = plt.subplots(figsize=(9.5, 5))
    bars = ax.bar(x, rpss, 0.52, color=colors[:len(labels)])
    for bar in bars:
        h = bar.get_height()
        ax.annotate(f"{h:.1f} RPS", (bar.get_x()+bar.get_width()/2, h),
                    ha="center", va="bottom", fontsize=9.5, fontweight="bold", xytext=(0, 4), textcoords="offset points")
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("Throughput (Requests / sec) — higher is better")
    ax.set_ylim(0, max(rpss) * 1.22)
    ax.set_title("Throughput (RPS) Across DB Scales & Optimization Rounds (30 Users)", fontweight="bold")
    plt.tight_layout()
    plt.savefig(os.path.join(CHART_DIR, "02_scaling_rps.png"), dpi=150)
    plt.close()


def chart_before_after():
    before = load_stats_csv("locust_1m_before")
    round1 = load_stats_csv("locust_1m_after")
    final = load_stats_csv("locust_1m_final")
    if not before or not final:
        return

    # Include all endpoints present in final (note: orders?q=honey timed out in before!)
    endpoints = [k for k in final.keys() if k != "Aggregated"]
    endpoints.sort(key=lambda k: before.get(k, {"p50": 40000})["p50"], reverse=True)

    short_labels = [
        e.replace("GET /v1/", "").replace("?q=عسل", "?q=honey") + (" *" if e not in before else "")
        for e in endpoints
    ]
    y = np.arange(len(endpoints))
    h = 0.26

    # 3. Per-endpoint P50: Before vs Round 1 vs Final
    b_p50 = [before[e]["p50"] if e in before else 40000 for e in endpoints]
    r1_p50 = [round1[e]["p50"] if e in round1 else 0 for e in endpoints]
    f_p50 = [final[e]["p50"] for e in endpoints]

    fig, ax = plt.subplots(figsize=(11.5, 6.5))
    bars_b = ax.barh(y + h, b_p50, h, label="Before (No Indexes)", color="#ef4444")
    bars_r1 = ax.barh(y, r1_p50, h, label="Round 1 (Indexes + Pool + EXISTS)", color="#f59e0b")
    bars_f = ax.barh(y - h, f_p50, h, label="Round 2 (+ Capped Count & limit+1)", color="#10b981")
    ax.set_xscale("log")
    for bars, is_before in [(bars_b, True), (bars_r1, False), (bars_f, False)]:
        for i, bar in enumerate(bars):
            w = bar.get_width()
            txt = ">40s (stalled)" if (is_before and endpoints[i] not in before) else f"{fmt_ms(w)}" + ("" if w >= 1000 else " ms")
            ax.annotate(txt, (w, bar.get_y()+bar.get_height()/2),
                        va="center", ha="left", fontsize=7.5, xytext=(4, 0), textcoords="offset points")
    ax.set_yticks(y)
    ax.set_yticklabels(short_labels, fontsize=9)
    ax.set_xlabel("Median Response Time P50 (ms, log scale) — lower is better")
    ax.set_xlim(5, 180000)
    ax.set_title("1M Dataset (2.5M Order Items): Per-Endpoint P50 Latency Evolution", fontweight="bold", pad=28)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.01), ncol=3, frameon=True)
    fig.text(0.01, 0.01, "* orders?q=honey had no completed responses during the 40s Before run due to pool saturation (>40s).", fontsize=8, color="#64748b")
    plt.tight_layout(rect=[0, 0.03, 1, 1])
    plt.savefig(os.path.join(CHART_DIR, "03_before_after_p50.png"), dpi=150)
    plt.close()

    # 4. Overall summary Before vs Final
    ba = before["Aggregated"]
    fa = final["Aggregated"]
    metrics = ["Avg", "P50", "P95", "P99"]
    bv = [ba["avg"], ba["p50"], ba["p95"], ba["p99"]]
    fv = [fa["avg"], fa["p50"], fa["p95"], fa["p99"]]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.2, 4.9), gridspec_kw={"width_ratios": [1.4, 1]})
    x = np.arange(len(metrics))
    w = 0.35
    r1 = ax1.bar(x - w/2, bv, w, label="Before (No Indexes)", color="#ef4444")
    r2 = ax1.bar(x + w/2, fv, w, label="Final (Optimized)", color="#10b981")
    ax1.set_yscale("log")
    for bars in (r1, r2):
        for bar in bars:
            vh = bar.get_height()
            ax1.annotate(fmt_ms(vh), (bar.get_x()+bar.get_width()/2, vh),
                         ha="center", va="bottom", fontsize=8.5, fontweight="bold", xytext=(0, 2), textcoords="offset points")
    ax1.set_xticks(x)
    ax1.set_xticklabels(metrics)
    ax1.set_ylim(10, 60000)
    ax1.set_ylabel("Response Time (ms, log scale)")
    ax1.set_title("Overall Latency (1M Dataset)", fontweight="bold")
    ax1.legend()

    xr = np.arange(2)
    rr = ax2.bar(xr, [ba["rps"], fa["rps"]], 0.48, color=["#ef4444", "#10b981"])
    for bar in rr:
        vh = bar.get_height()
        ax2.annotate(f"{vh:.1f} RPS", (bar.get_x()+bar.get_width()/2, vh),
                     ha="center", va="bottom", fontsize=10.5, fontweight="bold", xytext=(0, 3), textcoords="offset points")
    ax2.set_xticks(xr)
    ax2.set_xticklabels(["Before\n(No Indexes)", "Final\n(Optimized)"])
    ax2.set_ylabel("Throughput (RPS) — higher is better")
    ax2.set_ylim(0, fa["rps"] * 1.25)
    ax2.set_title("Overall Throughput: 49x Improvement", fontweight="bold")

    plt.tight_layout()
    plt.savefig(os.path.join(CHART_DIR, "04_before_after_summary.png"), dpi=150)
    plt.close()


def chart_explain():
    b = load_explain("1m_before")
    a = load_explain("1m_after")
    if not b or not a:
        return

    keys = [k for k in b["queries"].keys() if k in a["queries"]]
    keys.sort(key=lambda k: b["queries"][k]["execution_time_ms"], reverse=True)
    bt = [b["queries"][k]["execution_time_ms"] for k in keys]
    at = [a["queries"][k]["execution_time_ms"] for k in keys]
    labels = [k.replace("_", " ") for k in keys]

    y = np.arange(len(keys))
    h = 0.36
    fig, ax = plt.subplots(figsize=(11, 6.2))
    rb = ax.barh(y + h/2, bt, h, label="Before Indexes (Seq Scan)", color="#ef4444")
    ra = ax.barh(y - h/2, at, h, label="After Indexes (B-tree / Composite / GIN)", color="#10b981")
    ax.set_xscale("log")
    for bar in rb:
        w = bar.get_width()
        ax.annotate(f"{w:.1f} ms", (w, bar.get_y()+bar.get_height()/2),
                    va="center", ha="left", fontsize=8, xytext=(4, 0), textcoords="offset points")
    for bar in ra:
        w = bar.get_width()
        ax.annotate(f"{w:.2f} ms", (w, bar.get_y()+bar.get_height()/2),
                    va="center", ha="left", fontsize=8, xytext=(4, 0), textcoords="offset points")
    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=9)
    ax.set_xlabel("PostgreSQL Execution Time (ms, log scale) — lower is better")
    ax.set_title("EXPLAIN ANALYZE at 1M Rows: Before vs After Indexes", fontweight="bold", pad=28)
    ax.set_xlim(left=0.5, right=max(bt) * 6)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.01), ncol=2, frameon=True)
    plt.tight_layout()
    plt.savefig(os.path.join(CHART_DIR, "05_explain_analyze.png"), dpi=150)
    plt.close()


def chart_timeline():
    hb = load_history_csv("locust_1m_before")
    hf = load_history_csv("locust_1m_final")
    if not hb or not hf:
        return

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10.2, 6.8), sharex=False)
    ax1.plot(hb["t"], hb["rps"], color="#ef4444", linewidth=2, marker="o", markersize=3, label="Before (No Indexes)")
    ax1.plot(hf["t"], hf["rps"], color="#10b981", linewidth=2, marker="o", markersize=3, label="Final (Optimized)")
    ax1.set_ylabel("Requests / sec (RPS)")
    ax1.set_title("Locust Time-Series (1M Dataset): Throughput (RPS)", fontweight="bold")
    ax1.legend()

    ax2.plot(hb["t"], hb["p95"], color="#ef4444", linewidth=2, marker="o", markersize=3, label="Before P95")
    ax2.plot(hf["t"], hf["p95"], color="#10b981", linewidth=2, marker="o", markersize=3, label="Final P95")
    ax2.set_yscale("log")
    ax2.set_xlabel("Elapsed Time (s)")
    ax2.set_ylabel("P95 Response Time (ms, log scale)")
    ax2.set_title("Locust Time-Series (1M Dataset): P95 Response Time", fontweight="bold")
    ax2.legend()

    plt.tight_layout()
    plt.savefig(os.path.join(CHART_DIR, "06_locust_timeline.png"), dpi=150)
    plt.close()


def chart_auth():
    auth = load_stats_csv("locust_auth_bcrypt")
    final = load_stats_csv("locust_1m_final")
    if "Aggregated" not in auth or "Aggregated" not in final:
        return

    labels = ["POST /v1/auth/login\n(CPU-bound bcrypt, 20 users)", "Mixed Read/Search API\n(1M Final, 30 users)"]
    p50 = [auth["Aggregated"]["p50"], final["Aggregated"]["p50"]]
    p95 = [auth["Aggregated"]["p95"], final["Aggregated"]["p95"]]
    rps = [auth["Aggregated"]["rps"], final["Aggregated"]["rps"]]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.7))
    x = np.arange(2)
    w = 0.34
    b1 = ax1.bar(x - w/2, p50, w, label="P50 (ms)", color="#8b5cf6")
    b2 = ax1.bar(x + w/2, p95, w, label="P95 (ms)", color="#f59e0b")
    for bars in (b1, b2):
        for bar in bars:
            vh = bar.get_height()
            ax1.annotate(fmt_ms(vh), (bar.get_x()+bar.get_width()/2, vh),
                         ha="center", va="bottom", fontsize=9, fontweight="bold", xytext=(0, 2), textcoords="offset points")
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, fontsize=9)
    ax1.set_ylabel("Response Time (ms)")
    ax1.set_ylim(0, max(p95) * 1.18)
    ax1.set_title("CPU-bound Auth (bcrypt) vs DB Reads", fontweight="bold")
    ax1.legend()

    br = ax2.bar(x, rps, 0.45, color=["#8b5cf6", "#10b981"])
    for bar in br:
        vh = bar.get_height()
        ax2.annotate(f"{vh:.1f} RPS", (bar.get_x()+bar.get_width()/2, vh),
                     ha="center", va="bottom", fontsize=10, fontweight="bold", xytext=(0, 3), textcoords="offset points")
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, fontsize=9)
    ax2.set_ylabel("Throughput (RPS)")
    ax2.set_ylim(0, max(rps) * 1.25)
    ax2.set_title("Throughput: bcrypt vs Optimized 1M API", fontweight="bold")

    plt.tight_layout()
    plt.savefig(os.path.join(CHART_DIR, "07_auth_bcrypt_vs_db.png"), dpi=150)
    plt.close()


if __name__ == "__main__":
    chart_scaling()
    chart_before_after()
    chart_explain()
    chart_timeline()
    chart_auth()
    print("Generated charts:", sorted(os.listdir(CHART_DIR)))
