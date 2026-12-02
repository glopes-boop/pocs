# Databricks notebook source
"""Synthetic dataset for the Lakehouse//RT serving POC.

Nothing proprietary: every value is derived from a deterministic hash of the row id, so two runs
with the same --scale and --seed produce the same values (dates and timestamps are relative to the
day you run it, so "the last 30 days" always has data).

Tables created in <catalog>.<schema> (Unity Catalog managed Delta, liquid clustering):

  dim_owner            small dimension (owners / account managers)
  dim_account          one row per account (point lookups, small joins)
  fact_metric_daily    accounts x days x 5 metrics (filtered aggregations)
  fact_signal_history  versioned attributes with valid_from / valid_to (as_of reads)
  freshness_probe      empty table used by freshness_test.py

How to run (pick one):
  1. Databricks notebook / job on serverless or any cluster: import this file as a notebook,
     set the env vars POC_CATALOG / POC_SCHEMA in the first cell, run all.
  2. Locally with databricks-connect (DATABRICKS_HOST + auth from env):
       pip install databricks-connect
       python gen_data.py --catalog <catalog> --schema <schema> --scale s
  3. Smoke test with no Databricks at all (needs local pyspark + Java):
       python gen_data.py --scale xs --local-out /tmp/poc_out

Run it on a serverless SQL warehouse? No: it needs Spark. Use serverless notebook compute,
a job cluster, or databricks-connect. The Lakehouse//RT warehouse cannot write (read-only + CTAS).
"""
import argparse
import os
import sys

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

# Keep in sync with load_test.py (REGIONS / SEGMENTS) and sql/queries.sql.
REGIONS = ["LATAM", "NA", "EMEA", "APAC"]
SEGMENTS = ["smb", "mid", "ent"]
METRICS = ["revenue", "sessions", "tickets", "latency_ms", "nps"]
ATTRIBUTES = ["stage", "health_score", "tier", "last_channel", "risk_flag"]

# accounts, days of daily metrics (x 5 metrics per day per account)
SCALES = {
    "xs": {"accounts": 2_000, "days": 30},       # ~300 k metric rows: smoke test
    "s": {"accounts": 100_000, "days": 90},      # ~45 M metric rows: default
    "m": {"accounts": 1_000_000, "days": 90},    # ~450 M metric rows
}
N_OWNERS = 500
SIGNAL_VERSIONS = 4          # versions per (entity, attribute)
SIGNAL_STEP_DAYS = 30
OPEN_ENDED = "9999-12-31 00:00:00"


def get_spark(local: bool) -> SparkSession:
    existing = globals().get("spark")
    if existing is not None:  # Databricks notebook global
        return existing
    if local:
        return (SparkSession.builder.master("local[2]").appName("poc-gen")
                .config("spark.sql.shuffle.partitions", "4").getOrCreate())
    from databricks.connect import DatabricksSession  # type: ignore
    return DatabricksSession.builder.serverless(True).getOrCreate()


def h(col, seed: int):
    """Deterministic non-negative pseudo-random bigint derived from a column."""
    return F.abs(F.xxhash64(col, F.lit(seed)))


def pick(col, seed: int, values):
    arr = F.array(*[F.lit(v) for v in values])
    return F.element_at(arr, (h(col, seed) % len(values)).cast("int") + 1)


def build_dim_owner(spark: SparkSession, seed: int) -> DataFrame:
    r = spark.range(1, N_OWNERS + 1).withColumnRenamed("id", "owner_id")
    return r.select(
        F.col("owner_id").cast("int"),
        F.format_string("owner_%04d", F.col("owner_id")).alias("owner_name"),
        F.format_string("team_%02d", (h(F.col("owner_id"), seed + 1) % 20).cast("int")).alias("team"),
        pick(F.col("owner_id"), seed + 2, REGIONS).alias("region"),
    )


def build_dim_account(spark: SparkSession, n_accounts: int, seed: int) -> DataFrame:
    r = spark.range(1, n_accounts + 1).withColumnRenamed("id", "account_id")
    a = F.col("account_id")
    return r.select(
        a,
        F.format_string("account_%08d", a).alias("account_name"),
        pick(a, seed + 3, SEGMENTS).alias("segment"),
        pick(a, seed + 4, REGIONS).alias("region"),
        ((h(a, seed + 5) % N_OWNERS) + 1).cast("int").alias("owner_id"),
        F.expr("timestampadd(DAY, -CAST(abs(xxhash64(account_id, 6)) % 1500 AS INT), current_timestamp())").alias("created_at"),
        ((h(a, seed + 7) % 10) < 9).alias("is_active"),
    )


def build_fact_metric_daily(spark: SparkSession, n_accounts: int, days: int, seed: int) -> DataFrame:
    accounts = spark.range(1, n_accounts + 1).withColumnRenamed("id", "account_id")
    day_offsets = spark.range(0, days).withColumnRenamed("id", "day_offset")
    metrics = spark.createDataFrame([(m,) for m in METRICS], "metric string")
    df = accounts.crossJoin(day_offsets).crossJoin(metrics)
    key = F.hash(F.col("account_id"), F.col("day_offset"), F.col("metric"))
    return df.select(
        F.col("account_id"),
        F.date_sub(F.current_date(), F.col("day_offset").cast("int")).alias("metric_date"),
        F.col("metric"),
        (F.lit(50.0) + (h(key, seed + 8) % 100000) / F.lit(100.0)).alias("value"),
    )


def build_fact_signal_history(spark: SparkSession, n_accounts: int, seed: int) -> DataFrame:
    accounts = spark.range(1, n_accounts + 1).withColumnRenamed("id", "entity_id")
    attrs = spark.createDataFrame([(a,) for a in ATTRIBUTES], "attribute string")
    versions = spark.range(0, SIGNAL_VERSIONS).withColumnRenamed("id", "v")
    df = accounts.crossJoin(attrs).crossJoin(versions)
    # version v starts (SIGNAL_VERSIONS - v) * STEP days ago and ends where v+1 starts
    start = F.expr(f"timestampadd(DAY, -CAST(({SIGNAL_VERSIONS} - v) * {SIGNAL_STEP_DAYS} AS INT), current_timestamp())")
    end = F.when(
        F.col("v") == SIGNAL_VERSIONS - 1, F.lit(OPEN_ENDED).cast("timestamp")
    ).otherwise(F.expr(f"timestampadd(DAY, -CAST(({SIGNAL_VERSIONS} - v - 1) * {SIGNAL_STEP_DAYS} AS INT), current_timestamp())"))
    key = F.hash(F.col("entity_id"), F.col("attribute"), F.col("v"))
    return df.select(
        F.col("entity_id"),
        F.col("attribute"),
        F.concat(F.lit("val_"), (h(key, seed + 9) % 1000).cast("string")).alias("value"),
        start.alias("valid_from"),
        end.alias("valid_to"),
    )


def ddl(fq: str):
    """DDL for the managed Delta tables (liquid clustering on the lookup keys)."""
    return {
        "dim_owner": f"""CREATE TABLE IF NOT EXISTS {fq}.dim_owner (
            owner_id INT, owner_name STRING, team STRING, region STRING)""",
        "dim_account": f"""CREATE TABLE IF NOT EXISTS {fq}.dim_account (
            account_id BIGINT, account_name STRING, segment STRING, region STRING,
            owner_id INT, created_at TIMESTAMP, is_active BOOLEAN)
            CLUSTER BY (account_id)""",
        "fact_metric_daily": f"""CREATE TABLE IF NOT EXISTS {fq}.fact_metric_daily (
            account_id BIGINT, metric_date DATE, metric STRING, value DOUBLE)
            CLUSTER BY (account_id, metric_date)""",
        "fact_signal_history": f"""CREATE TABLE IF NOT EXISTS {fq}.fact_signal_history (
            entity_id BIGINT, attribute STRING, value STRING,
            valid_from TIMESTAMP, valid_to TIMESTAMP)
            CLUSTER BY (entity_id)""",
        "freshness_probe": f"""CREATE TABLE IF NOT EXISTS {fq}.freshness_probe (
            probe_id STRING, version INT, written_at TIMESTAMP)""",
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--catalog", default=os.getenv("POC_CATALOG", "<catalog>"))
    ap.add_argument("--schema", default=os.getenv("POC_SCHEMA", "lakehouse_rt_poc"))
    ap.add_argument("--scale", choices=list(SCALES), default=os.getenv("POC_SCALE", "s"))
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--mode", choices=["overwrite", "append"], default="overwrite",
                    help="overwrite (default) makes the run idempotent")
    ap.add_argument("--local-out", help="write parquet here instead of Unity Catalog (smoke test)")
    args, _ = ap.parse_known_args(argv if argv is not None else sys.argv[1:])

    if "<" in args.catalog and not args.local_out:
        sys.exit("Set --catalog (or POC_CATALOG) to a catalog you own; the placeholder is not valid.")

    spark = get_spark(local=bool(args.local_out))
    sc = SCALES[args.scale]
    n, days = sc["accounts"], sc["days"]
    fq = f"`{args.catalog}`.`{args.schema}`"
    print(f"scale={args.scale} accounts={n:,} days={days} -> metric rows ~ {n * days * len(METRICS):,}")

    frames = {
        "dim_owner": build_dim_owner(spark, args.seed),
        "dim_account": build_dim_account(spark, n, args.seed),
        "fact_metric_daily": build_fact_metric_daily(spark, n, days, args.seed),
        "fact_signal_history": build_fact_signal_history(spark, n, args.seed),
    }

    if args.local_out:
        for name, df in frames.items():
            df.write.mode("overwrite").parquet(os.path.join(args.local_out, name))
            print(f"{name}: {df.count():,} rows (local parquet)")
        return

    spark.sql(f"CREATE SCHEMA IF NOT EXISTS {fq}")
    for name, stmt in ddl(fq).items():
        spark.sql(stmt)
    for name, df in frames.items():
        target = f"{fq}.{name}"
        # a few big files per table keeps OPTIMIZE cheap; adjust for larger scales
        parts = max(1, min(200, (n * days * len(METRICS)) // 4_000_000)) if name == "fact_metric_daily" else 8
        w = df.repartition(parts).write.mode(args.mode)
        w.insertInto(target, overwrite=(args.mode == "overwrite"))
        print(f"{target}: loaded")

    print("Next: run sql/02_rollup.sql, then OPTIMIZE (serverless warehouse or notebook) on the 4 data tables.")


if __name__ == "__main__":
    main()
