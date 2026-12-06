# Databricks notebook source
from pyspark.sql import functions as F

CATALOG = "lumenbank"
BASE = f"/Volumes/{CATALOG}/bronze/raw_files"
TABLES = ["customers", "accounts", "transactions", "products",
          "branches", "fx_rates", "pipeline_run_log"]

for t in TABLES:
    df = (spark.read
          .option("header", True)
          .option("inferSchema", False)       # keep everything as string in bronze
          .csv(f"{BASE}/{t}/")
          .withColumn("_source_file", F.col("_metadata.file_path"))
          .withColumn("_ingested_at", F.current_timestamp()))
    (df.write.mode("overwrite")
       .option("overwriteSchema", "true")
       .saveAsTable(f"{CATALOG}.bronze.{t}"))
    print(t, spark.table(f"{CATALOG}.bronze.{t}").count())