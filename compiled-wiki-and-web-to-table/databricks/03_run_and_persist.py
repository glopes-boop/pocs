# Databricks notebook source
# MAGIC %md
# MAGIC Runs the SAME scripts as the local POC against a Databricks serving endpoint and the AI Search index,
# MAGIC then writes the results to Delta. Run on a cluster or serverless notebook with outbound access to your workspace.
# MAGIC The LLM and judge are Foundation Model / external-model endpoints exposed through the OpenAI-compatible route.

# COMMAND ----------
import os, sys, subprocess, json, uuid, datetime as dt
CATALOG, SCHEMA = "<CATALOG>", "<SCHEMA>"
ROOT = "/Volumes/<CATALOG>/<SCHEMA>/cwt_files"
REPO = os.getcwd().rsplit("/databricks", 1)[0]
RUN_ID = dt.datetime.utcnow().strftime("%Y%m%d-%H%M") + "-" + uuid.uuid4().hex[:4]
OUT = f"/Volumes/<CATALOG>/<SCHEMA>/cwt_files/runs/{RUN_ID}"

host = spark.conf.get("spark.databricks.workspaceUrl")
token = dbutils.notebook.entry_point.getDbutils().notebook().getContext().apiToken().get()   # or a secret scope
env = dict(os.environ,
    LLM_BASE_URL=f"https://{host}/serving-endpoints", LLM_API_KEY=token, LLM_MODEL="<CHAT_ENDPOINT>",
    JUDGE_MODEL="<JUDGE_ENDPOINT>",                      # ideally a different model family than LLM_MODEL
    EMBED_BASE_URL=f"https://{host}/serving-endpoints", EMBED_API_KEY=token, EMBED_MODEL="<EMBEDDING_ENDPOINT>",
    CWT_VS_INDEX="<VS_ENDPOINT>::<CATALOG>.<SCHEMA>.cwt_chunks_idx",   # remove to use the local index instead
    CWT_CACHE_DIR=f"{OUT}/cache")

def sh(*args):
    r = subprocess.run(["python3", *args], cwd=REPO, env=env, capture_output=True, text=True)
    print(r.stdout[-3000:], r.stderr[-1500:])
    r.check_returncode()

# COMMAND ----------
# Track A: compile the wiki, answer under 6 conditions with the same budget, score, report
sh("track_a/compile_wiki.py", "--corpus", f"{ROOT}/corpus_a", "--out", f"{OUT}/wiki")
sh("track_a/run_eval.py", "--corpus", f"{ROOT}/corpus_a", "--wiki", f"{OUT}/wiki", "--questions", f"{ROOT}/questions_a.jsonl",
   "--conditions", "closed,vector,bm25,hybrid,wiki_nav,wiki_raw", "--budget-tokens", "700", "--out", f"{OUT}/run_a")
sh("track_a/score_report.py", "--run", f"{OUT}/run_a", "--wiki", f"{OUT}/wiki")

# COMMAND ----------
# Track B: three pipelines on the table-filling sample (search = AI Search hybrid with the same filters)
sh("track_b/fill_table.py", "--corpus", f"{ROOT}/corpus_b", "--schema", f"{ROOT}/schema_b.json", "--out", f"{OUT}/run_b", "--match", "llm")
sh("track_b/score_table.py", "--run", f"{OUT}/run_b", "--truth", f"{ROOT}/truth_b.csv", "--schema", f"{ROOT}/schema_b.json", "--corpus", f"{ROOT}/corpus_b")

# COMMAND ----------
# Persist to Delta (cells keep their sources array; see 10_analysis.sql for accuracy, review queue and staleness)
spark.sql(f"USE CATALOG {CATALOG}"); spark.sql(f"USE SCHEMA {SCHEMA}")
from pyspark.sql import functions as F
for p in ("p1", "p2", "p3"):
    cells = (spark.read.option("header", True).csv(f"{OUT}/run_b/{p}/table.csv")
             .withColumn("run_id", F.lit(RUN_ID)).withColumn("pipeline", F.lit(p))
             .withColumn("sources", F.split("sources", r"\|")).withColumn("derived", F.col("derived") == "1")
             .withColumn("filled_at", F.current_timestamp())
             .select("run_id", "pipeline", "entity", "attribute", "value", "confidence", "sources", "derived", "filled_at"))
    cells.write.mode("append").saveAsTable("cwt_table_cells")
    st = json.load(open(f"{OUT}/run_b/{p}/stats.json"))
    spark.createDataFrame([(RUN_ID, p, st["entities"], st["cells"], st["searches"], st["llm_calls"], st["prompt_tokens"],
                            st["completion_tokens"], st["seconds"])],
                          "run_id string, pipeline string, entities int, cells int, searches int, llm_calls int, prompt_tokens long, completion_tokens long, seconds double"
                          ).write.mode("append").saveAsTable("cwt_table_run_stats")

rows = [json.loads(l) for l in open(f"{OUT}/run_a/results.jsonl")]
for r in rows:
    r["run_id"] = RUN_ID
    r["class_"] = r.pop("class")
df = spark.createDataFrame(rows).selectExpr(
    "run_id", "qid", "class_ as class", "cond", "cast(score as int) score", "fact_in_answer", "fact_in_ctx", "gold_in_ctx",
    "grounded", "flagged", "refusal", "cite_precision", "cite_recall", "cast(ctx_tokens as int) ctx_tokens",
    "cast(llm_calls as int) llm_calls", "cast(billed_tokens as int) billed_tokens", "answer", "ctx_units")
df.write.mode("append").saveAsTable("cwt_eval_results")

pages = json.load(open(f"{OUT}/wiki/pages.json"))
spark.createDataFrame([(p["slug"], p["topic"], open(f"{OUT}/wiki/{p['slug']}.md").read(), p["cited_docs"], p["tokens"],
                        dt.datetime.utcnow(), env["LLM_MODEL"]) for p in pages],
                      "slug string, topic string, markdown string, cited_docs array<string>, tokens int, compiled_at timestamp, model string"
                      ).write.mode("overwrite").saveAsTable("cwt_wiki_pages")
print("run id:", RUN_ID, "| reports:", f"{OUT}/run_a/report.md", f"{OUT}/run_b/report.md")
