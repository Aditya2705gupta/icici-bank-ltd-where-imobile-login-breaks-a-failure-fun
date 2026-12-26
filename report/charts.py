"""Draws the two report charts from the SQL results on Neon: report/dip.png and report/heat.png.
Run after helpers.py: .venv/bin/python report/charts.py"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from helpers import run  # noqa: E402

NEG, POS, INK, GREY = "#b3112e", "#0d7a24", "#0a1317", "#445564"
plt.rcParams.update({"font.family": "Helvetica", "font.size": 9, "axes.edgecolor": "#ccd3db", "axes.labelcolor": GREY,
                     "xtick.color": GREY, "ytick.color": INK, "axes.spines.top": False, "axes.spines.right": False})

labels = run("bucket_scorecard").drop_duplicates("error_type").set_index("error_type").label
week = run("session_kpis").query("week != 'all'").week.max()

d = run("dip_by_bucket").query("week == @week and platform == 'all' and band == 'all'").sort_values("change_pts")
fig, ax = plt.subplots(figsize=(6.4, 2.6), dpi=200)
ax.barh([labels[e] for e in d.error_type], d.change_pts, color=[NEG if v > 0 else POS for v in d.change_pts], height=0.6)
for y, v in enumerate(d.change_pts):
    ax.text(v + (0.03 if v >= 0 else -0.03), y, f"{v:+.2f}", va="center", ha="left" if v >= 0 else "right", color=INK)
ax.axvline(0, color="#ccd3db", lw=1)
ax.set_xlabel("Points of login success lost this week against last week (synthetic sample)")
ax.set_xlim(min(d.change_pts.min() - 0.3, -0.5), d.change_pts.max() + 0.4)
fig.tight_layout()
fig.savefig(ROOT / "report" / "dip.png")

h = run("failures_by_hour").query("week == @week and platform == 'all'")
grid = h.pivot(index="error_type", columns="hours", values="per_1000_attempts")
grid = grid.loc[grid.sum(axis=1).sort_values().index]
fig, ax = plt.subplots(figsize=(6.4, 2.8), dpi=200)
ax.imshow(grid.values, cmap="Reds", aspect="auto")
ax.set_xticks(range(len(grid.columns)), grid.columns)
ax.set_yticks(range(len(grid.index)), [labels[e] for e in grid.index])
for i in range(grid.shape[0]):
    for j in range(grid.shape[1]):
        v = grid.values[i, j]
        ax.text(j, i, f"{v:.0f}", ha="center", va="center", color="white" if v > grid.values.max() * 0.55 else INK, fontsize=8)
ax.set_xlabel("Hours (IST). Cells: failed attempts per 1,000 attempts, this week")
for s in ax.spines.values():
    s.set_visible(False)
fig.tight_layout()
fig.savefig(ROOT / "report" / "heat.png")
print("wrote report/dip.png and report/heat.png")
