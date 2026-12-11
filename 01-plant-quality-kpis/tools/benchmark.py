"""Query benchmark on the SQL warehouse: the performance lessons of the original project, measured
again on the replica. Each query runs --runs times with the result cache bypassed (unique comment);
the median wall time (client side, includes the round trip) is reported.

Run: python tools/benchmark.py [--profile acme-free] [--schema workspace.acme_quality]
Writes docs/benchmark.csv and images/benchmark.png.
"""
import argparse
import csv
import json
import pathlib
import statistics
import subprocess
import time
import uuid

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
PAIRS = [  # (lesson, slow variant, fast variant)
    ("Compute the KPI from raw facts at query time vs read the vehicle-grain gold table",
     ("raw facts", """SELECT CAST(p.pass_ts AS DATE) d, COUNT(DISTINCT p.vin) inspected,
                             COUNT(DISTINCT CASE WHEN x.vin IS NOT NULL THEN p.vin END) defective
                      FROM {s}.silver_checkpoint_passes p
                      LEFT JOIN (SELECT DISTINCT vin FROM {s}.silver_defects WHERE detected_at IN ('END_OF_LINE','FINAL_INSPECTION')) x USING (vin)
                      WHERE p.checkpoint = 'FINAL_INSPECTION' GROUP BY 1"""),
     ("gold table", "SELECT inspection_date, COUNT(*), COUNT_IF(inline_defects > 0) FROM {s}.gold_vehicle_quality WHERE is_inspected GROUP BY 1")),
    ("Look up a value row by row (correlated subquery) vs compute it once with a window",
     ("row by row", """SELECT d.defect_id, (SELECT MAX(p.pass_ts) FROM {s}.silver_checkpoint_passes p WHERE p.vin = d.vin) last_pass
                       FROM {s}.silver_defects d"""),
     ("window", """SELECT defect_id, last_pass FROM {s}.silver_defects
                   JOIN (SELECT vin, MAX(pass_ts) last_pass FROM {s}.silver_checkpoint_passes GROUP BY vin) USING (vin)""")),
    ("Bring every row to the client and aggregate there vs aggregate in the warehouse",
     ("all rows to client", "SELECT * FROM {s}.gold_defects"),
     ("aggregate in SQL", "SELECT zone, COUNT(*) FROM {s}.gold_defects GROUP BY zone")),
]


def run(sql, profile):
    t = time.perf_counter()
    out = subprocess.run(["databricks", "experimental", "aitools", "tools", "query", f"/* bench {uuid.uuid4()} */ " + sql,
                          "--profile", profile, "--output", "json"], capture_output=True, text=True, encoding="utf-8")
    if out.returncode:
        raise RuntimeError(out.stderr[:300])
    return time.perf_counter() - t, len(json.loads(out.stdout))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="acme-free")
    ap.add_argument("--schema", default="workspace.acme_quality")
    ap.add_argument("--runs", type=int, default=5)
    a = ap.parse_args()
    run("SELECT 1", a.profile)  # wake the warehouse
    results = []
    for lesson, *variants in PAIRS:
        for name, sql in variants:
            times, n = zip(*(run(sql.format(s=a.schema), a.profile) for _ in range(a.runs)))
            results.append({"lesson": lesson, "variant": name, "median_s": round(statistics.median(times), 2), "rows_returned": n[0]})
            print(results[-1])
    (ROOT / "docs").mkdir(exist_ok=True)
    with open(ROOT / "docs" / "benchmark.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(results[0]))
        w.writeheader()
        w.writerows(results)
    fig, ax = plt.subplots(figsize=(8, 3.4))
    labels = [r["variant"] for r in results]
    ax.barh(labels[::-1], [r["median_s"] for r in results][::-1],
            color=["#1C9A8A" if i % 2 else "#E4572E" for i in range(len(results))][::-1])
    for i, r in enumerate(results[::-1]):
        ax.text(r["median_s"], i, f"  {r['median_s']} s · {r['rows_returned']:,} rows", va="center", fontsize=8)
    ax.set_xlabel("median seconds (client side)")
    ax.set_title("Same answer, different cost (red = slow pattern, green = fix)", loc="left")
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    fig.tight_layout()
    fig.savefig(ROOT / "images" / "benchmark.png", dpi=120)
    print("written docs/benchmark.csv and images/benchmark.png")


if __name__ == "__main__":
    main()
