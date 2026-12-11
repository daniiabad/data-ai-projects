"""Bronze: raw, append-only copies of every landed table (Auto Loader over the
daily CSV folders written by the generator). One streaming table per source table."""
from pyspark import pipelines as dp
from pyspark.sql import functions as F

LANDING = spark.conf.get("landing_path")  # e.g. /Volumes/<catalog>/<schema>/landing

TABLES = ["defect_catalog", "vehicles", "checkpoint_passes", "defects", "repairs"]


def make_bronze(table: str):
    @dp.table(name=f"bronze_{table}", comment=f"Raw '{table}' rows as landed in the volume")
    def _bronze():
        return (
            spark.readStream.format("cloudFiles")
            .option("cloudFiles.format", "csv")
            .option("header", "true")
            .option("cloudFiles.inferColumnTypes", "false")  # keep raw strings; typing happens in silver
            .load(f"{LANDING}/{table}/")
            .withColumn("_source_file", F.col("_metadata.file_path"))
            .withColumn("_ingested_at", F.current_timestamp())
        )


for t in TABLES:
    make_bronze(t)
