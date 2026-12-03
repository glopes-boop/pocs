-- Run in a SQL warehouse or notebook. Replace <CATALOG> and <SCHEMA> (sed -i 's/<CATALOG>/main/; s/<SCHEMA>/cwt_poc/' *.sql).
-- Needs: USE CATALOG, USE SCHEMA, CREATE TABLE (and CREATE VOLUME for the corpus files).
USE CATALOG <CATALOG>;
CREATE SCHEMA IF NOT EXISTS <SCHEMA>;
USE SCHEMA <SCHEMA>;

CREATE VOLUME IF NOT EXISTS cwt_files;   -- upload sample/ here: /Volumes/<CATALOG>/<SCHEMA>/cwt_files/

-- ---------- corpus, chunks (change data feed on: the AI Search Delta Sync index reads it)
CREATE TABLE IF NOT EXISTS cwt_docs (
  doc_id STRING NOT NULL, title STRING, topic STRING, doc_date DATE, authority DOUBLE, kind STRING,
  body STRING, updated_at TIMESTAMP
) USING DELTA TBLPROPERTIES (delta.enableChangeDataFeed = true);

CREATE TABLE IF NOT EXISTS cwt_chunks (
  chunk_id STRING NOT NULL, doc_id STRING NOT NULL, topic STRING, doc_date DATE, authority DOUBLE, chunk_text STRING
) USING DELTA TBLPROPERTIES (delta.enableChangeDataFeed = true);

-- ---------- Track A: compiled wiki (structure made at ingestion) and evaluation
CREATE TABLE IF NOT EXISTS cwt_wiki_pages (
  slug STRING NOT NULL, topic STRING, markdown STRING, cited_docs ARRAY<STRING>, tokens INT,
  compiled_at TIMESTAMP, model STRING
) USING DELTA;
CREATE TABLE IF NOT EXISTS cwt_wiki_links (from_slug STRING, to_slug STRING) USING DELTA;

CREATE TABLE IF NOT EXISTS cwt_eval_results (
  run_id STRING, qid STRING, class STRING, cond STRING, score INT, fact_in_answer DOUBLE, fact_in_ctx DOUBLE,
  gold_in_ctx DOUBLE, grounded BOOLEAN, flagged BOOLEAN, refusal BOOLEAN, cite_precision DOUBLE, cite_recall DOUBLE,
  ctx_tokens INT, llm_calls INT, billed_tokens INT, answer STRING, ctx_units ARRAY<STRING>
) USING DELTA;

-- ---------- Track B: table filling with provenance per cell
CREATE TABLE IF NOT EXISTS cwt_table_truth (entity STRING, attribute STRING, value STRING, alternatives STRING) USING DELTA;
CREATE TABLE IF NOT EXISTS cwt_table_cells (
  run_id STRING, pipeline STRING, entity STRING, attribute STRING, value STRING, confidence STRING,
  sources ARRAY<STRING>, derived BOOLEAN, filled_at TIMESTAMP
) USING DELTA;
CREATE TABLE IF NOT EXISTS cwt_table_run_stats (
  run_id STRING, pipeline STRING, entities INT, cells INT, searches INT, llm_calls INT,
  prompt_tokens BIGINT, completion_tokens BIGINT, seconds DOUBLE
) USING DELTA;

COMMENT ON TABLE cwt_table_cells IS 'POC: values filled from documents; every filled value keeps the ids of the supporting documents';
