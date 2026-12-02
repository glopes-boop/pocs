-- Representative query set for the brain / agent serving path.
--
-- File format (parsed by load_test.py):
--   -- name:     unique id
--   -- weight:   share of the default mix (integers; the harness normalises)
--   -- params:   ordered list of parameter generators, one per "?" (a generator that
--                yields several values, such as account_ids5, fills several "?")
--   -- optional: true  -> only runs with --include-optional
-- ${CATALOG} and ${SCHEMA} are replaced by the harness (--catalog / --schema).
-- {table_version} is replaced by --table-version (optional queries only).
--
-- Rules every query follows (they are also what Lakehouse//RT rewards): filter on the
-- clustering keys, select only the columns needed, aggregate or LIMIT, explicit ORDER BY
-- with a tie-break so results are comparable across warehouses, no non-ANSI casts.

-- name: q01_point_account
-- weight: 30
-- params: account_id
-- optional: false
SELECT account_id, account_name, segment, region, owner_id, is_active
FROM `${CATALOG}`.`${SCHEMA}`.dim_account
WHERE account_id = ?;

-- name: q02_recent_metrics
-- weight: 20
-- params: account_id, since_date
-- optional: false
SELECT metric_date, metric, value
FROM `${CATALOG}`.`${SCHEMA}`.fact_metric_daily
WHERE account_id = ? AND metric_date >= ?
ORDER BY metric_date DESC, metric
LIMIT 100;

-- name: q03_agg_window
-- weight: 15
-- params: account_id, date_from, date_to
-- optional: false
SELECT metric, count(*) AS days, sum(value) AS total, avg(value) AS avg_value
FROM `${CATALOG}`.`${SCHEMA}`.fact_metric_daily
WHERE account_id = ? AND metric_date BETWEEN ? AND ?
GROUP BY metric
ORDER BY metric;

-- name: q04_join_owner_metrics
-- weight: 10
-- params: account_id, since_date
-- optional: false
SELECT a.account_id, a.account_name, o.owner_name, o.team, m.metric, sum(m.value) AS total
FROM `${CATALOG}`.`${SCHEMA}`.dim_account a
JOIN `${CATALOG}`.`${SCHEMA}`.dim_owner o ON o.owner_id = a.owner_id
JOIN `${CATALOG}`.`${SCHEMA}`.fact_metric_daily m ON m.account_id = a.account_id
WHERE a.account_id = ? AND m.metric_date >= ?
GROUP BY a.account_id, a.account_name, o.owner_name, o.team, m.metric
ORDER BY m.metric;

-- name: q05_batch_lookup
-- weight: 10
-- params: account_ids5
-- optional: false
SELECT account_id, account_name, segment, region
FROM `${CATALOG}`.`${SCHEMA}`.dim_account
WHERE account_id IN (?, ?, ?, ?, ?)
ORDER BY account_id;

-- name: q06_top_accounts
-- weight: 5
-- params: region, segment
-- optional: false
SELECT account_id, revenue_30d, sessions_30d
FROM `${CATALOG}`.`${SCHEMA}`.account_rollup
WHERE region = ? AND segment = ?
ORDER BY revenue_30d DESC, account_id
LIMIT 20;

-- name: q07_as_of_signals
-- weight: 10
-- params: account_id, as_of_ts, as_of_ts
-- optional: false
SELECT attribute, value, valid_from, valid_to
FROM `${CATALOG}`.`${SCHEMA}`.fact_signal_history
WHERE entity_id = ? AND valid_from <= ? AND valid_to > ?
ORDER BY attribute;

-- name: q08_delta_time_travel
-- weight: 5
-- params: account_id
-- optional: true
-- Delta time travel on the RT warehouse is not listed as supported or unsupported in the
-- docs: confirmar no workspace. {table_version} must be an existing version of dim_account
-- (DESCRIBE HISTORY on a serverless warehouse).
SELECT account_id, segment, region
FROM `${CATALOG}`.`${SCHEMA}`.dim_account VERSION AS OF {table_version}
WHERE account_id = ?;

-- name: q09_heavy_scan
-- weight: 1
-- params:
-- optional: true
-- Deliberately NOT selective: shows how the RT guardrails behave on a scan, and why heavy
-- analytics stay on a serverless SQL warehouse.
SELECT metric, count(*) AS n, avg(value) AS avg_value
FROM `${CATALOG}`.`${SCHEMA}`.fact_metric_daily
GROUP BY metric
ORDER BY metric;
