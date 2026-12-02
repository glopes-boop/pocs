-- Small pre-aggregated table (the "materialized view" pattern the RT docs recommend instead of
-- joining large tables at query time). Run on a SERVERLESS SQL warehouse (RT only does SELECT + CTAS).
-- Replace ${CATALOG} / ${SCHEMA} (or run through run_sql.py, which does it for you).
CREATE OR REPLACE TABLE `${CATALOG}`.`${SCHEMA}`.account_rollup
CLUSTER BY (region, segment)
AS
SELECT a.account_id,
       a.region,
       a.segment,
       sum(CASE WHEN m.metric = 'revenue'  THEN m.value END) AS revenue_30d,
       sum(CASE WHEN m.metric = 'sessions' THEN m.value END) AS sessions_30d
FROM `${CATALOG}`.`${SCHEMA}`.dim_account a
JOIN `${CATALOG}`.`${SCHEMA}`.fact_metric_daily m ON m.account_id = a.account_id
WHERE m.metric_date >= date_sub(current_date(), 30)
GROUP BY a.account_id, a.region, a.segment;

-- Layout maintenance (RT cannot run these; run them on serverless / notebook compute):
OPTIMIZE `${CATALOG}`.`${SCHEMA}`.dim_account;
OPTIMIZE `${CATALOG}`.`${SCHEMA}`.fact_metric_daily;
OPTIMIZE `${CATALOG}`.`${SCHEMA}`.fact_signal_history;
OPTIMIZE `${CATALOG}`.`${SCHEMA}`.account_rollup;
