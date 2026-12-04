"""Create report charts from the CSV files in results/. Saves PNGs to charts/."""
import os
import polars as pl
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

os.makedirs("charts", exist_ok=True)
COLORS = {"row": "#4C72B0", "columnar": "#DD8452", "hybrid": "#55A868"}
LAYS = ["row", "columnar", "hybrid"]

def bars(ax, groups, values, title, ylabel):
    w = 0.26
    for i, lay in enumerate(LAYS):
        xs = [g + (i - 1) * w for g in range(len(groups))]
        ax.bar(xs, [values[(g, lay)] for g in groups], w, label=lay, color=COLORS[lay])
    ax.set_xticks(range(len(groups)), groups)
    ax.set_title(title); ax.set_ylabel(ylabel); ax.legend(frameon=False)
    ax.spines[["top", "right"]].set_visible(False)

# 1. Storage: table vs index size (largest data size)
s = pl.read_csv("results/sizes.csv")
big = s.filter(pl.col("weeks") == s["weeks"].max())
fig, ax = plt.subplots(figsize=(6, 4))
ax.bar(LAYS, [big.filter(pl.col("layout") == l)["table_mb"][0] for l in LAYS], label="table", color="#4C72B0")
ax.bar(LAYS, [big.filter(pl.col("layout") == l)["index_mb"][0] for l in LAYS],
       bottom=[big.filter(pl.col("layout") == l)["table_mb"][0] for l in LAYS], label="indexes", color="#C44E52")
ax.set_title(f"Storage size by layout ({big['interactions'][0]:,} interactions)"); ax.set_ylabel("MB")
ax.legend(frameon=False); ax.spines[["top", "right"]].set_visible(False)
fig.tight_layout(); fig.savefig("charts/storage.png", dpi=200); plt.close(fig)

# 2. Query latency at the largest size
q = pl.read_csv("results/queries.csv")
qb = q.filter(pl.col("weeks") == q["weeks"].max())
groups = ["popularity", "similarity", "top10"]
vals = {(r["query"], r["layout"]): r["median_ms"] for r in qb.iter_rows(named=True)}
fig, ax = plt.subplots(figsize=(7, 4))
bars(ax, groups, vals, "Query latency by layout (median of 5 runs)", "milliseconds")
fig.tight_layout(); fig.savefig("charts/query_latency.png", dpi=200); plt.close(fig)

# 3. Scaling: each query vs data size
fig, axes = plt.subplots(1, 3, figsize=(12, 3.8))
for ax, qn in zip(axes, groups):
    for lay in LAYS:
        d = q.filter((pl.col("query") == qn) & (pl.col("layout") == lay)).sort("interactions")
        ax.plot(d["interactions"] / 1e6, d["median_ms"], marker="o", label=lay, color=COLORS[lay])
    ax.set_title(qn); ax.set_xlabel("interactions (millions)"); ax.set_ylabel("ms")
    ax.spines[["top", "right"]].set_visible(False)
axes[0].legend(frameon=False)
fig.tight_layout(); fig.savefig("charts/scaling.png", dpi=200); plt.close(fig)

# 4. Insert throughput
ins = pl.read_csv("results/inserts.csv")
ib = ins.filter(pl.col("weeks") == ins["weeks"].max())
fig, ax = plt.subplots(figsize=(6, 4))
ax.bar(LAYS, [ib.filter(pl.col("layout") == l)["events_per_s"][0] for l in LAYS], color=[COLORS[l] for l in LAYS])
ax.set_title("Single-row insert throughput"); ax.set_ylabel("events per second")
ax.spines[["top", "right"]].set_visible(False)
fig.tight_layout(); fig.savefig("charts/inserts.png", dpi=200); plt.close(fig)

# 5. In-database vs Python baseline
if os.path.exists("results/python_baseline.csv"):
    b = pl.read_csv("results/python_baseline.csv")
    fig, ax = plt.subplots(figsize=(7, 4)); w = 0.38
    xs = range(b.height)
    ax.bar([x - w / 2 for x in xs], b["sql_ms"], w, label="in-database SQL", color="#4C72B0")
    ax.bar([x + w / 2 for x in xs], b["python_compute_ms"], w, label="Python compute", color="#DD8452")
    ax.bar([x + w / 2 for x in xs], b["export_ms"], w, bottom=b["python_compute_ms"], label="export to Python", color="#8C8C8C")
    ax.set_xticks(list(xs), b["query"]); ax.set_ylabel("milliseconds")
    ax.set_title(f"In-database vs. Python baseline ({b['mb_transferred'][0]} MB transferred)")
    ax.legend(frameon=False); ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig("charts/python_baseline.png", dpi=200); plt.close(fig)

# 6. Mixed workload
if os.path.exists("results/mixed.csv"):
    m = pl.read_csv("results/mixed.csv")
    fig, ax = plt.subplots(figsize=(6, 4)); w = 0.38
    xs = range(m.height)
    ax.bar([x - w / 2 for x in xs], m["top10_idle_ms"], w, label="idle", color="#8C8C8C")
    ax.bar([x + w / 2 for x in xs], m["top10_under_load_ms"], w, label="while inserting", color="#C44E52")
    ax.set_xticks(list(xs), m["layout"]); ax.set_ylabel("top-10 query ms")
    ax.set_title("Top-10 latency under a concurrent insert stream")
    ax.legend(frameon=False); ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig("charts/mixed.png", dpi=200); plt.close(fig)

print("Charts saved to charts/:", ", ".join(sorted(os.listdir("charts"))))
