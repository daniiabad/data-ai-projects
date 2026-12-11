"""Replays the migration from a legacy warehouse export to a new platform whose staging layer is a
ROLLING WINDOW: it only holds vehicles still in the plant, and rows disappear once a vehicle leaves.

  1. legacy export   - one-off snapshot of everything detected before the cutover, old column names,
                       dates as text, severity as one-letter codes.
  2. platform window - for every day since the cutover, what the new platform exposes that day:
                       the last 14 days of vehicles, prefixed ids, UTC timestamps, status as of that day.
  3. accumulate      - MERGE each day's window into `migrated_defects` (insert new, update changed,
                       never delete). The same days are also loaded with INSERT OVERWRITE for contrast.
  4. validate        - against the source of truth: key coverage, field-by-field differences, daily
                       counts compared on the same date and on a different one (the "false 99%").

Column mapping comes from equivalences.csv. Every step is re-runnable: tables are rebuilt from scratch.
"""
import argparse
import csv
import datetime as dt

ap = argparse.ArgumentParser()
ap.add_argument("--catalog", required=True)
ap.add_argument("--schema", required=True)
ap.add_argument("--equivalences", required=True)
ap.add_argument("--cutover", default="2025-06-01")
ap.add_argument("--window-days", type=int, default=14)
a = ap.parse_args()
S = f"`{a.catalog}`.`{a.schema}`"
TZ = "Europe/Berlin"
with open(a.equivalences, encoding="utf-8") as f:
    EQ = list(csv.DictReader(f))
COLS = [e["target_column"] for e in EQ]
select = lambda kind: ", ".join(f"{e[kind]} AS {e['target_column']}" for e in EQ)
q = lambda sql: spark.sql(sql)

# Source of truth = the full history (what the old platform knew), with each defect's repair end.
q(f"""CREATE OR REPLACE TEMP VIEW truth AS
      SELECT d.defect_id, d.vin, d.detected_at AS checkpoint, d.detected_ts, d.severity, d.origin, d.status,
             r.end_ts AS repaired_ts, MAX(p.pass_ts) OVER (PARTITION BY d.vin) AS last_pass_ts
      FROM {S}.silver_defects d
      JOIN {S}.silver_checkpoint_passes p USING (vin)
      LEFT JOIN {S}.silver_repairs r USING (defect_id)
      QUALIFY ROW_NUMBER() OVER (PARTITION BY d.defect_id ORDER BY p.pass_ts DESC) = 1""")
status_asof = lambda t: f"CASE WHEN status = 'Repaired' AND repaired_ts > TIMESTAMP'{t} 23:59:59' THEN 'Open' ELSE status END"

# 1. legacy export (snapshot taken the day before the cutover)
cut = dt.date.fromisoformat(a.cutover)
eve = cut - dt.timedelta(days=1)
q(f"""CREATE OR REPLACE TABLE {S}.legacy_defect_export COMMENT 'Simulated legacy warehouse export (old naming)' AS
      SELECT defect_id AS DEF_NO, vin AS VEH_ID, checkpoint AS CHKPT, date_format(detected_ts, 'dd/MM/yyyy HH:mm:ss') AS DET_DATE,
             CASE severity WHEN 'Minor' THEN 'M' WHEN 'Major' THEN 'J' ELSE 'C' END AS SEV, origin AS ORIG,
             {status_asof(eve)} AS STAT
      FROM truth WHERE detected_ts < DATE'{a.cutover}'""")

# 2-3. accumulate day by day
q(f"CREATE OR REPLACE TABLE {S}.migrated_defects COMMENT 'Defects migrated: legacy backfill + accumulated platform windows' AS "
  f"SELECT {select('legacy_export_expr')} FROM {S}.legacy_defect_export")
q(f"CREATE OR REPLACE TABLE {S}.overwrite_defects AS SELECT * FROM {S}.migrated_defects WHERE false")
last = q("SELECT MAX(CAST(detected_ts AS DATE)) FROM truth").first()[0]


def window(t):
    q(f"""CREATE OR REPLACE TEMP VIEW platform_window AS
          SELECT 'DF-' || defect_id AS defect_ref, vin AS vehicle_vin,
                 CASE checkpoint WHEN 'END_OF_LINE' THEN 'EOL' WHEN 'FINAL_INSPECTION' THEN 'FIN' WHEN 'ROAD_TEST' THEN 'RDT' ELSE 'AUD' END AS gate_code,
                 date_format(to_utc_timestamp(detected_ts, '{TZ}'), "yyyy-MM-dd'T'HH:mm:ss'Z'") AS detected_utc,
                 lower(severity) AS severity_level, origin, {status_asof(t)} AS status
          FROM truth
          WHERE detected_ts <= TIMESTAMP'{t} 23:59:59'
            AND last_pass_ts > TIMESTAMP'{t} 23:59:59' - INTERVAL {a.window_days} DAYS""")
    q(f"CREATE OR REPLACE TEMP VIEW src AS SELECT {select('platform_window_expr')} FROM platform_window")


def merge():
    changed = " OR ".join(f"NOT (t.{c} <=> s.{c})" for c in COLS if c != "defect_id")
    r = q(f"""MERGE INTO {S}.migrated_defects t USING src s ON t.defect_id = s.defect_id
              WHEN MATCHED AND ({changed}) THEN UPDATE SET *
              WHEN NOT MATCHED THEN INSERT *""").first().asDict()
    return r["num_inserted_rows"], r["num_updated_rows"]


runs, day = [], cut
while day <= last:
    window(day)
    ins, upd = merge()
    q(f"INSERT OVERWRITE {S}.overwrite_defects SELECT * FROM src")
    runs.append((day, q("SELECT COUNT(*) FROM src").first()[0], ins, upd,
                 q(f"SELECT COUNT(*) FROM {S}.migrated_defects").first()[0],
                 q(f"SELECT COUNT(*) FROM (SELECT defect_id FROM {S}.overwrite_defects UNION SELECT DEF_NO FROM {S}.legacy_defect_export)").first()[0]))
    print(runs[-1])
    day += dt.timedelta(days=1)
again = merge()  # idempotency: the same window a second time must change nothing
spark.createDataFrame(runs, "as_of date, window_rows long, inserted long, updated long, accumulated_rows long, overwrite_plus_legacy_rows long") \
     .write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"{S}.migration_runs")

# 4. validation against the source of truth
v = lambda sql: q(sql).first()[0]
total = v("SELECT COUNT(*) FROM truth")
results = [
    ("rows in source of truth", total, None),
    ("keys missing after MERGE accumulation", v(f"SELECT COUNT(*) FROM truth t LEFT ANTI JOIN {S}.migrated_defects m USING (defect_id)"), 0),
    ("unexpected keys after MERGE accumulation", v(f"SELECT COUNT(*) FROM {S}.migrated_defects m LEFT ANTI JOIN truth t USING (defect_id)"), 0),
    ("duplicate keys after MERGE accumulation", v(f"SELECT COUNT(*) - COUNT(DISTINCT defect_id) FROM {S}.migrated_defects"), 0),
    ("keys missing with INSERT OVERWRITE + legacy", v(f"""SELECT COUNT(*) FROM truth t LEFT ANTI JOIN
        (SELECT defect_id FROM {S}.overwrite_defects UNION SELECT defect_id FROM {S}.migrated_defects WHERE detected_ts < DATE'{a.cutover}') o USING (defect_id)"""), None),
    ("second MERGE of the same window: rows inserted + updated", again[0] + again[1], 0),
]
for c in COLS[1:]:
    results.append((f"field differences: {c}", v(f"SELECT COUNT_IF(NOT (t.{c} <=> m.{c})) FROM truth t JOIN {S}.migrated_defects m USING (defect_id)"), 0))
daily = lambda key_m: v(f"""WITH t AS (SELECT CAST(detected_ts AS DATE) d, COUNT(*) n FROM truth GROUP BY 1),
      m AS (SELECT {key_m} d, COUNT(*) n FROM {S}.migrated_defects x JOIN {S}.gold_vehicle_quality g USING (vin) GROUP BY 1)
      SELECT ROUND(100 * (1 - SUM(abs(coalesce(t.n, 0) - coalesce(m.n, 0))) / SUM(coalesce(t.n, 0))), 2) FROM t FULL JOIN m USING (d)""")
results += [("daily counts match % (both by detection date)", daily("CAST(x.detected_ts AS DATE)"), 100.0),
            ("daily counts match % (migrated grouped by inspection date)", daily("g.inspection_date"), None)]
rows = [(n, float(val), None if exp is None else float(exp), exp is None or float(val) == float(exp)) for n, val, exp in results]
spark.createDataFrame(rows, "check string, value double, expected double, passed boolean").write.mode("overwrite") \
     .saveAsTable(f"{S}.migration_validation")
for r in rows:
    print(("OK  " if r[3] else "FAIL"), r[0], "=", r[1])
failed = [r[0] for r in rows if not r[3]]
if failed:
    raise AssertionError(f"migration validation failed: {failed}")
