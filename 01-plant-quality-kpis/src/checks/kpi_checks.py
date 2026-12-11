"""Daily data-quality gate, run by the job after the metric view is (re)created.

Fails the job if the reconciled KPI no longer matches the official figure on any day, or if
the metric view disagrees with the gold table it is built on. Same idea as the KPI
"fingerprint" kept during the original project: a refactor must not move a number silently.
"""
import argparse

ap = argparse.ArgumentParser()
ap.add_argument("--catalog", required=True)
ap.add_argument("--schema", required=True)
a = ap.parse_args()
s = f"`{a.catalog}`.`{a.schema}`"

checks = {
    "reconciled FPY == official FPY on every day":
        f"SELECT COUNT(*) FROM {s}.gold_kpi_reconciliation WHERE filter_defective <> official_defective",
    "metric view FPY == gold FPY per month":
        f"""SELECT COUNT(*) FROM (
              SELECT `Inspection Month` AS m, MEASURE(`First-Pass Yield`) AS fpy FROM {s}.quality_metrics GROUP BY ALL) mv
            JOIN (SELECT date_trunc('MONTH', inspection_date) AS m, COUNT_IF(inline_defects = 0) / COUNT(*) AS fpy
                  FROM {s}.gold_vehicle_quality WHERE is_inspected GROUP BY 1) g USING (m)
            WHERE abs(mv.fpy - g.fpy) > 1e-9""",
}
failed = []
for name, sql in checks.items():
    bad = spark.sql(sql).first()[0]
    print(f"{'OK  ' if bad == 0 else 'FAIL'} {name} ({bad} mismatching rows)")
    if bad:
        failed.append(name)
if failed:
    raise AssertionError(f"KPI checks failed: {failed}")
