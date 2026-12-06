# Databricks notebook source
from pyspark.sql import functions as F

CATALOG = "lumenbank"
TYPES = {
    "customers":    {"date_of_birth": "date", "created_at": "date"},
    "accounts":     {"open_date": "date", "opening_balance": "decimal(18,2)", "balance": "decimal(18,2)"},
    "transactions": {"txn_ts": "timestamp", "amount": "decimal(18,2)"},
    "products":     {"monthly_fee": "decimal(10,2)"},
    "branches":     {"opened_date": "date"},
    "fx_rates":     {"rate_date": "date", "rate": "decimal(10,4)"},
}

for t, casts in TYPES.items():
    df = spark.table(f"{CATALOG}.bronze.{t}")
    for col, typ in casts.items():
        df = df.withColumn(col, F.expr(f"try_cast({col} as {typ})"))
    df = df.withColumn("_silver_loaded_at", F.current_timestamp())
    (df.write.mode("overwrite").option("overwriteSchema", "true")
       .saveAsTable(f"{CATALOG}.silver.{t}"))
    failed = {c: df.filter(F.col(c).isNull()).count() for c in casts}
    print(t, df.count(), "cast failures:", failed)