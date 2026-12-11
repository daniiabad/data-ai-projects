"""Draws the README charts for acts 2 and 4:
  images/reconciliation.png - from gold_kpi_reconciliation: waterfall from the legacy FPY to the official one
                              (one bar per fix) and the daily gap before and after the fixes;
  images/migration.png      - from migration_runs: rows kept by MERGE accumulation vs INSERT OVERWRITE.

Run: python tools/plot_story.py [--profile acme-free] [--schema workspace.acme_quality]
"""
import argparse
import json
import pathlib
import subprocess

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--profile", default="acme-free")
ap.add_argument("--schema", default="workspace.acme_quality")
a = ap.parse_args()
sql = f"""SELECT kpi_date, vehicles_inspected, naive_defective, cohort_defective, boundary_defective, filter_defective,
                 official_defective FROM {a.schema}.gold_kpi_reconciliation ORDER BY kpi_date"""
query = lambda q: json.loads(subprocess.run(["databricks", "experimental", "aitools", "tools", "query", q, "--profile", a.profile,
                                            "--output", "json"], capture_output=True, text=True, encoding="utf-8", check=True).stdout)
rows = [{k: (v if k == "kpi_date" else int(v)) for k, v in r.items()} for r in query(sql)]
n = sum(r["vehicles_inspected"] for r in rows)
fpy = {k: 100 * (1 - sum(r[k] for r in rows) / n) for k in
       ("naive_defective", "cohort_defective", "boundary_defective", "filter_defective", "official_defective")}
assert abs(fpy["filter_defective"] - fpy["official_defective"]) < 1e-9, "the last fix must land on the official figure"

RED, GREEN, NAVY, GREY = "#E4572E", "#1C9A8A", "#1F3A5F", "#8A94A6"
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4), gridspec_kw={"width_ratios": [1, 1.3]})
steps = [("Legacy\nreport", fpy["naive_defective"]), ("Same\ncohort", fpy["cohort_defective"]),
         ("`>=` at the\nboundary", fpy["boundary_defective"]), ("No hidden\nfilter", fpy["filter_defective"])]
prev = None
for i, (label, v) in enumerate(steps):
    if prev is None:
        ax1.bar(i, v, color=GREY)
    else:
        ax1.bar(i, v - prev, bottom=prev, color=GREEN if v > prev else RED)
    ax1.text(i, max(v, prev or v) + 0.15, f"{v:.2f}%" if prev is None else f"{v - prev:+.2f} pp", ha="center", fontsize=9)
    prev = v
ax1.bar(len(steps), fpy["official_defective"], color=NAVY)
ax1.text(len(steps), fpy["official_defective"] + 0.15, f"{fpy['official_defective']:.2f}%", ha="center", fontsize=9)
ax1.set_xticks(range(len(steps) + 1), [s[0] for s in steps] + ["Official"])
lo = min(v for _, v in steps) - 1.5
ax1.set_ylim(lo, max(v for _, v in steps) + 1)
ax1.set_ylabel("First-pass yield, whole period (%)")
ax1.set_title("From the legacy figure to the official one", loc="left")

days = [r["kpi_date"] for r in rows]
gap = lambda k: [100 * (r["official_defective"] - r[k]) / r["vehicles_inspected"] for r in rows]
ax2.plot(days, gap("naive_defective"), color=RED, lw=1, label="legacy - official")
ax2.plot(days, gap("filter_defective"), color=GREEN, lw=2, label="after the fixes - official (0 every day)")
ax2.axhline(0, color=GREY, lw=0.8)
ax2.set_ylabel("FPY gap (pp)")
ax2.set_xticks(days[::21], [d[5:] for d in days[::21]])
ax2.legend(frameon=False, fontsize=9)
ax2.set_title("Daily gap", loc="left")
for ax in (ax1, ax2):
    ax.spines[["top", "right"]].set_visible(False)
fig.tight_layout()
dest = pathlib.Path(__file__).resolve().parents[1] / "images" / "reconciliation.png"
fig.savefig(dest, dpi=120)
print({k: round(v, 2) for k, v in fpy.items()}, "->", dest)

runs = query(f"SELECT CAST(as_of AS STRING) d, accumulated_rows, overwrite_plus_legacy_rows FROM {a.schema}.migration_runs ORDER BY as_of")
fig, ax = plt.subplots(figsize=(9, 3.6))
d = [r["d"] for r in runs]
ax.plot(d, [int(r["accumulated_rows"]) for r in runs], color=GREEN, lw=2, label="legacy export + daily MERGE (nothing lost)")
ax.plot(d, [int(r["overwrite_plus_legacy_rows"]) for r in runs], color=RED, lw=2, label="legacy export + INSERT OVERWRITE of the window")
ax.set_ylabel("defects in the target table")
ax.set_xticks(d[::7], [x[5:] for x in d[::7]])
ax.legend(frameon=False, fontsize=9)
ax.set_title("After the cutover: the source only keeps vehicles still in the plant", loc="left")
ax.spines[["top", "right"]].set_visible(False)
fig.tight_layout()
fig.savefig(dest.with_name("migration.png"), dpi=120)
print("written migration.png")
