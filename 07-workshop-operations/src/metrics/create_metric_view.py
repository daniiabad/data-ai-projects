# Databricks notebook source
"""Creates the governed metric view `service_center_metrics` on top of gold_appointments.

Run as a job task (serverless). Arguments: --catalog <c> --schema <s>
The same KPI definitions are reused by Genie and the AI/BI dashboard.
"""
import argparse

from pyspark.sql import SparkSession

YAML = """
version: 1.1
comment: Workshop KPIs for the Acme Motors service center (Plant A). Synthetic data.
source: {catalog}.{schema}.gold_appointments
dimensions:
  - name: Entry Date
    expr: entry_date
  - name: Entry Month
    expr: date_trunc('MONTH', entry_date)
  - name: Customer Type
    expr: customer_type
  - name: Brand
    expr: brand
  - name: Vehicle Model
    expr: vehicle_model
  - name: Segment
    expr: segment
  - name: Powertrain
    expr: powertrain
  - name: Dealer Region
    expr: dealer_region
  - name: Campaign Category
    expr: campaign_category
  - name: Severity
    expr: severity
  - name: Status
    expr: status
  - name: Arrival Type
    expr: arrival_type
  - name: Campaigns per Visit
    expr: campaigns_count
measures:
  - name: Appointments
    expr: COUNT(1)
  - name: Vehicles
    expr: COUNT(DISTINCT vin)
  - name: Invoiced Appointments
    expr: COUNT_IF(is_invoiced)
  - name: Open Appointments
    expr: COUNT_IF(is_open)
  - name: Cancellation Rate
    expr: COUNT_IF(is_cancelled) / COUNT(1)
  - name: Avg Turnaround Days
    expr: AVG(turnaround_days)
  - name: Avg Days to Invoice
    expr: AVG(days_to_invoice)
  - name: Operations Done
    expr: SUM(operations_done)
  - name: Labour Hours
    expr: SUM(actual_minutes) / 60.0
  - name: Labour Efficiency
    comment: Standard minutes / actual minutes. Above 1 means faster than the standard time.
    expr: SUM(est_minutes_done) / NULLIF(SUM(actual_minutes), 0)
  - name: Avg CSAT
    comment: Average customer satisfaction (1-5) from the post-invoice survey.
    expr: AVG(csat_score)
"""

def create(catalog, schema):
    spark = SparkSession.builder.getOrCreate()
    body = YAML.format(catalog=catalog, schema=schema)
    spark.sql(f"CREATE OR REPLACE VIEW `{catalog}`.`{schema}`.service_center_metrics "
              f"WITH METRICS LANGUAGE YAML AS $${body}$$")
    print("metric view created")


try:  # Databricks notebook task: parameters arrive as widgets
    dbutils.widgets.text("catalog", "")  # noqa: F821
    dbutils.widgets.text("schema", "")  # noqa: F821
    create(dbutils.widgets.get("catalog"), dbutils.widgets.get("schema"))  # noqa: F821
except NameError:
    if __name__ == "__main__":
        ap = argparse.ArgumentParser()
        ap.add_argument("--catalog", required=True)
        ap.add_argument("--schema", required=True)
        a = ap.parse_args()
        create(a.catalog, a.schema)
