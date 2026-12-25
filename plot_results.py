from pathlib import Path
import pandas as pd
import matplotlib.pyplot as plt
import numpy as np

BASE_DIR = Path(__file__).resolve().parent
df_q = pd.read_csv(BASE_DIR / "query_benchmark_results.csv")

# Colors
PG_COLOR = "#336791"     # PostgreSQL blue
MONGO_COLOR = "#00ED64"  # MongoDB green

# --- FIGURE 1: Bar Chart (Mean Latency at 100,000 POIs) ---
df_100k = df_q[df_q["tier"] == 100000]
queries = ["Q1", "Q2", "Q3", "Q4"]
labels = ["Q1\n(2 km Radius)", "Q2\n(10-NN)", "Q3\n(Point-in-Polygon)", "Q4\n(5 km + Filter)"]

pg_means = [df_100k[(df_100k["database"] == "PostgreSQL/PostGIS") & (df_100k["query"] == q)]["mean_ms"].values[0] for q in queries]
mongo_means = [df_100k[(df_100k["database"] == "MongoDB") & (df_100k["query"] == q)]["mean_ms"].values[0] for q in queries]

x = np.arange(len(queries))
width = 0.36

fig, ax = plt.subplots(figsize=(9, 5.2))
bars1 = ax.bar(x - width/2, pg_means, width, label="PostgreSQL/PostGIS", color=PG_COLOR)
bars2 = ax.bar(x + width/2, mongo_means, width, label="MongoDB", color=MONGO_COLOR, edgecolor="#116149")

ax.set_ylabel("Mean Latency (ms)", fontsize=11)
ax.set_title("Figure 1: Mean Query Latency Comparison at 100,000 POIs", fontsize=13, fontweight="bold")
ax.set_xticks(x)
ax.set_xticklabels(labels, fontsize=10)
ax.legend()
ax.grid(axis="y", linestyle="--", alpha=0.5)

for bar in bars1:
    h = bar.get_height()
    ax.text(bar.get_x() + bar.get_width()/2, h + 3, f"{h:.2f}", ha="center", va="bottom", fontsize=8.5)
for bar in bars2:
    h = bar.get_height()
    ax.text(bar.get_x() + bar.get_width()/2, h + 3, f"{h:.2f}", ha="center", va="bottom", fontsize=8.5)

plt.tight_layout()
plt.savefig(BASE_DIR / "figure1_latency_100k.png", dpi=300)
plt.close()

# --- FIGURE 2: 2x2 Line Graph (Scalability Across Tiers 100 to 100,000) ---
fig, axes = plt.subplots(2, 2, figsize=(11, 7.5))
titles = {
    "Q1": "Q1: 2 km Radius Search",
    "Q2": "Q2: 10-Nearest Neighbors (k-NN)",
    "Q3": "Q3: Point-in-Polygon",
    "Q4": "Q4: 5 km Radius + Attribute Filter",
}

for ax, q in zip(axes.flat, queries):
    for db_name, color, marker in [
        ("PostgreSQL/PostGIS", PG_COLOR, "o"),
        ("MongoDB", "#008844", "s"),
    ]:
        sub = df_q[(df_q["database"] == db_name) & (df_q["query"] == q)].sort_values("tier")
        ax.plot(sub["tier"], sub["mean_ms"], marker=marker, linewidth=2, color=color, label=db_name)

    ax.set_title(titles[q], fontsize=11, fontweight="bold")
    ax.set_xscale("log")
    ax.set_xlabel("Dataset Tier (Number of POIs, log scale)")
    ax.set_ylabel("Mean Latency (ms)")
    ax.set_xticks([100, 1000, 10000, 100000])
    ax.set_xticklabels(["100", "1k", "10k", "100k"])
    ax.grid(True, linestyle="--", alpha=0.5)
    ax.legend(fontsize=8.5)

fig.suptitle("Figure 2: Spatial Query Latency Scalability (100 to 100,000 POIs)", fontsize=13, fontweight="bold")
plt.tight_layout(rect=[0, 0, 1, 0.96])
plt.savefig(BASE_DIR / "figure2_scalability.png", dpi=300)
plt.close()

print("Saved figure1_latency_100k.png and figure2_scalability.png!")