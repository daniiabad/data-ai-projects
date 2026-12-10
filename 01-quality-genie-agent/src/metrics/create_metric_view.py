"""Creates the governed metric view `quality_metrics` on top of gold_vehicle_quality.

Run as a job task (serverless). Arguments: --catalog <c> --schema <s>
Genie reuses these KPI definitions, so natural-language answers match the official numbers.
"""
import argparse

from pyspark.sql import SparkSession

YAML = """
version: 1.1
comment: End-of-line quality KPIs for the Acme Motors assembly plant (Plant A). Synthetic data. One row per vehicle.
source: {catalog}.{schema}.gold_vehicle_quality
dimensions:
  - name: Inspection Date
    expr: inspection_date
    comment: Day the vehicle passed final inspection. Default date for quality KPIs.
  - name: Inspection Week
    expr: date_trunc('WEEK', inspection_date)
  - name: Inspection Month
    expr: date_trunc('MONTH', inspection_date)
  - name: Build Date
    expr: build_date
  - name: Model
    expr: model
  - name: Body Style
    expr: body_style
  - name: Shift
    expr: shift
  - name: Pilot Build
    expr: is_pilot_build
    comment: Pre-production pilot vehicles. Usually excluded from official KPIs.
measures:
  - name: Vehicles Built
    expr: COUNT(1)
  - name: Vehicles Inspected
    expr: COUNT_IF(is_inspected)
  - name: Defects per Unit
    comment: In-line defects (end of line + final inspection) per vehicle inspected. Lower is better.
    expr: SUM(CASE WHEN is_inspected THEN inline_defects END) / NULLIF(COUNT_IF(is_inspected), 0)
  - name: First-Pass Yield
    comment: Share of inspected vehicles with no in-line defect. Higher is better.
    expr: COUNT_IF(is_inspected AND inline_defects = 0) / NULLIF(COUNT_IF(is_inspected), 0)
  - name: Critical Defects per 100 Units
    expr: 100.0 * SUM(CASE WHEN is_inspected THEN critical_defects END) / NULLIF(COUNT_IF(is_inspected), 0)
  - name: Road Test Defects per Unit
    expr: SUM(road_test_defects) / NULLIF(COUNT_IF(is_road_tested), 0)
  - name: Vehicles Audited
    expr: COUNT_IF(is_audited)
  - name: Audit Defects per Unit
    comment: Defects found by the customer-view audit (a ~6% sample) per audited vehicle. Measures what escapes the line.
    expr: SUM(audit_defects) / NULLIF(COUNT_IF(is_audited), 0)
  - name: Repair Rate
    comment: Share of detected defects that were repaired (the rest are accepted or still open).
    expr: SUM(repaired_defects) / NULLIF(SUM(total_defects), 0)
  - name: Avg Repair Minutes
    expr: SUM(repair_minutes) / NULLIF(SUM(repaired_defects), 0)
  - name: Open Defects
    expr: SUM(open_defects)
"""

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--catalog", required=True)
    ap.add_argument("--schema", required=True)
    a = ap.parse_args()
    spark = SparkSession.builder.getOrCreate()
    body = YAML.format(catalog=a.catalog, schema=a.schema)
    spark.sql(f"CREATE OR REPLACE VIEW `{a.catalog}`.`{a.schema}`.quality_metrics "
              f"WITH METRICS LANGUAGE YAML AS $${body}$$")
    print("metric view created")
