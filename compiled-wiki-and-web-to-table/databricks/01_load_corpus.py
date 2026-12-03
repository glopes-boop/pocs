# Databricks notebook source
# MAGIC %md
# MAGIC Loads the corpus folder (markdown with front matter) into cwt_docs / cwt_chunks and the truth table.
# MAGIC Run after 00_setup.sql. Set CATALOG / SCHEMA below. Needs the repo folder as a Git folder or workspace files.

# COMMAND ----------
import os, sys
CATALOG, SCHEMA = "<CATALOG>", "<SCHEMA>"            # placeholders
ROOT = "/Volumes/<CATALOG>/<SCHEMA>/cwt_files"      # where you uploaded sample/ (corpus_a, corpus_b, truth_b.csv, ...)
REPO = os.getcwd().rsplit("/databricks", 1)[0]       # the folder that holds cwt/ (Git folder checkout)
sys.path.insert(0, REPO)
from cwt.text import load_docs, chunk_doc

spark.sql(f"USE CATALOG {CATALOG}")
spark.sql(f"USE SCHEMA {SCHEMA}")
CORPUS = "corpus_a"   # run once with "corpus_a" and once with "corpus_b"
CHUNK_TOKENS = 100 if CORPUS == "corpus_a" else 250   # same values as the local scripts

# COMMAND ----------
from pyspark.sql import Row
import datetime as dt
docs = load_docs(f"{ROOT}/{CORPUS}")
now = dt.datetime.utcnow()
def d(v):
    try:
        return dt.date.fromisoformat(v)
    except Exception:
        return None
rows = [Row(doc_id=x.id, title=x.title, topic=x.meta.get("topic"), doc_date=d(x.meta.get("date", "")),
            authority=float(x.meta.get("authority", 0.5)), kind=x.meta.get("kind"), body=x.text, updated_at=now) for x in docs]
spark.createDataFrame(rows, "doc_id string, title string, topic string, doc_date date, authority double, kind string, body string, updated_at timestamp") \
     .createOrReplaceTempView("new_docs")
spark.sql("""MERGE INTO cwt_docs t USING new_docs s ON t.doc_id = s.doc_id
             WHEN MATCHED THEN UPDATE SET * WHEN NOT MATCHED THEN INSERT *""")

chunks = [c for x in docs for c in chunk_doc(x, CHUNK_TOKENS)]
crow = [Row(chunk_id=c.id, doc_id=c.doc_id, topic=c.meta.get("topic"), doc_date=d(c.meta.get("date", "")),
            authority=float(c.meta.get("authority", 0.5)), chunk_text=c.text) for c in chunks]
spark.createDataFrame(crow, "chunk_id string, doc_id string, topic string, doc_date date, authority double, chunk_text string") \
     .createOrReplaceTempView("new_chunks")
spark.sql("""MERGE INTO cwt_chunks t USING new_chunks s ON t.chunk_id = s.chunk_id
             WHEN MATCHED THEN UPDATE SET * WHEN NOT MATCHED THEN INSERT *""")

# COMMAND ----------
# Track B ground truth (only for the synthetic sample; for real tables load a reviewed sample of cells instead)
if CORPUS == "corpus_b":
    t = spark.read.option("header", True).csv(f"{ROOT}/truth_b.csv")
    t.write.mode("overwrite").saveAsTable("cwt_table_truth")
display(spark.sql("SELECT count(*) AS docs FROM cwt_docs")); display(spark.sql("SELECT count(*) AS chunks FROM cwt_chunks"))
