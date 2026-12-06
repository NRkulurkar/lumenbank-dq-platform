# Databricks notebook source
from pyspark.sql import functions as F

CATALOG = "lumenbank"
RAW = f"/Volumes/{CATALOG}/bronze/raw_files"

# 1) dim_account: snapshot from the existing warehouse, typed but not repaired
dim = (spark.read.option("header", True).csv(f"{RAW}/dim_account/")
       .withColumn("account_sk", F.expr("try_cast(account_sk as int)"))
       .withColumn("balance", F.expr("try_cast(balance as decimal(18,2))"))
       .withColumn("load_ts", F.expr("try_cast(load_ts as timestamp)")))
(dim.write.mode("overwrite").option("overwriteSchema", "true")
    .saveAsTable(f"{CATALOG}.gold.dim_account"))

# 2) fact_transaction: silver transactions + surrogate key + INR amount
txn = spark.table(f"{CATALOG}.silver.transactions").withColumn("txn_date", F.to_date("txn_ts"))
acct = spark.table(f"{CATALOG}.gold.dim_account").select("account_id", "account_sk")
fx = (spark.table(f"{CATALOG}.silver.fx_rates")
      .select(F.col("rate_date").alias("txn_date"), F.col("from_ccy").alias("currency"), "rate"))

fact = (txn.join(acct, "account_id", "left")
           .join(fx, ["txn_date", "currency"], "left")
           .withColumn("amount_inr",
                       F.when(F.col("currency") == "INR", F.col("amount"))
                        .otherwise(F.round(F.col("amount") * F.col("rate"), 2)))
           .select("txn_id", "account_id", "account_sk", "txn_ts", "txn_date",
                   "txn_type", "amount", "currency", "amount_inr",
                   "channel", "merchant_category"))
(fact.write.mode("overwrite").option("overwriteSchema", "true")
     .saveAsTable(f"{CATALOG}.gold.fact_transaction"))

print("dim_account", spark.table(f"{CATALOG}.gold.dim_account").count())
print("fact_transaction", spark.table(f"{CATALOG}.gold.fact_transaction").count())