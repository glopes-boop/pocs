-- Analysis on Delta after 03_run_and_persist.py. Replace <CATALOG>, <SCHEMA>, <RUN_ID>.
USE CATALOG <CATALOG>;
USE SCHEMA <SCHEMA>;

-- 1) Track B accuracy per pipeline (attribute-averaged, empty = wrong, 1% tolerance on numbers), same rule as score_table.py
WITH j AS (
  SELECT c.pipeline, c.attribute,
         regexp_replace(lower(trim(c.value)), ' team$', '') AS g,
         regexp_replace(lower(trim(t.value)), ' team$', '') AS w
  FROM cwt_table_cells c JOIN cwt_table_truth t ON c.entity = t.entity AND c.attribute = t.attribute
  WHERE c.run_id = '<RUN_ID>'),
per_attr AS (
  SELECT pipeline, attribute,
         avg(CASE WHEN g <> '' AND (g = w OR abs(try_cast(g AS DOUBLE) - try_cast(w AS DOUBLE)) <= 0.01 * greatest(1.0, abs(try_cast(w AS DOUBLE))))
                  THEN 1.0 ELSE 0.0 END) AS acc
  FROM j WHERE w <> '' GROUP BY pipeline, attribute)
SELECT pipeline, round(avg(acc), 3) AS cell_accuracy FROM per_attr GROUP BY pipeline ORDER BY pipeline;

-- 2) Searches and cost proxy per pipeline
SELECT pipeline, searches, llm_calls, prompt_tokens + completion_tokens AS tokens, seconds
FROM cwt_table_run_stats WHERE run_id = '<RUN_ID>' ORDER BY pipeline;

-- 3) Review queue: cells a person should look at before they enter a governed table
CREATE OR REPLACE VIEW cwt_cells_review AS
SELECT run_id, pipeline, entity, attribute, value, confidence, sources, derived,
       CASE WHEN confidence = 'low' THEN 'low confidence'
            WHEN derived THEN 'derived value (check both facts)'
            WHEN size(sources) = 0 THEN 'no source' END AS reason
FROM cwt_table_cells
WHERE value <> '' AND (confidence = 'low' OR derived OR size(sources) = 0);

-- 4) Promote accepted cells to a typed, governed table with provenance (example for the sample schema)
CREATE TABLE IF NOT EXISTS cwt_datasets_filled (
  entity STRING, owner_team STRING, refresh_hours DOUBLE, contains_pii BOOLEAN, retention_days INT,
  schema_version STRING, upstream_dataset STRING, slower_than_upstream BOOLEAN, deprecation_date DATE,
  provenance MAP<STRING, ARRAY<STRING>>, run_id STRING) USING DELTA;
INSERT INTO cwt_datasets_filled
SELECT entity,
  max(CASE WHEN attribute = 'owner_team' THEN value END),
  max(CASE WHEN attribute = 'refresh_hours' THEN try_cast(value AS DOUBLE) END),
  max(CASE WHEN attribute = 'contains_pii' THEN try_cast(value AS BOOLEAN) END),
  max(CASE WHEN attribute = 'retention_days' THEN try_cast(value AS INT) END),
  max(CASE WHEN attribute = 'schema_version' THEN value END),
  max(CASE WHEN attribute = 'upstream_dataset' THEN nullif(value, '') END),
  max(CASE WHEN attribute = 'slower_than_upstream' THEN try_cast(nullif(value, '') AS BOOLEAN) END),
  max(CASE WHEN attribute = 'deprecation_date' THEN try_cast(nullif(value, '') AS DATE) END),
  map_from_entries(collect_list(struct(attribute, sources))),
  '<RUN_ID>'
FROM cwt_table_cells WHERE run_id = '<RUN_ID>' AND pipeline = 'p3' GROUP BY entity;

-- 5) Track A: results per condition and class (same columns as the local report)
SELECT cond, class, count(*) AS n, round(avg(score), 2) AS score, round(avg(fact_in_ctx), 3) AS fact_in_ctx,
       round(avg(gold_in_ctx), 3) AS gold_in_ctx, round(avg(CASE WHEN grounded THEN 1 ELSE 0 END), 3) AS grounded,
       round(avg(cite_precision), 3) AS cite_precision, round(avg(ctx_tokens), 0) AS ctx_tokens, round(avg(billed_tokens), 0) AS billed_tokens
FROM cwt_eval_results WHERE run_id = '<RUN_ID>' GROUP BY cond, class ORDER BY class, cond;

-- 6) Staleness of the compiled wiki (knowledge shift): pages whose cited documents changed after compilation
CREATE OR REPLACE VIEW cwt_wiki_stale AS
SELECT p.slug, p.compiled_at, max(d.updated_at) AS newest_source_change, collect_set(d.doc_id) AS changed_docs
FROM cwt_wiki_pages p
JOIN cwt_docs d ON array_contains(p.cited_docs, d.doc_id) AND d.updated_at > p.compiled_at
GROUP BY p.slug, p.compiled_at;

-- 7) Governance: who can read the provenance-bearing tables (adapt group names)
-- GRANT SELECT ON TABLE cwt_table_cells TO `<reviewers_group>`;
-- GRANT SELECT ON TABLE cwt_wiki_pages TO `<brains_service_principal>`;
