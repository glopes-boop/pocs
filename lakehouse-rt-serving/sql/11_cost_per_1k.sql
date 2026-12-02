-- Cost per 1,000 finished queries for ONE warehouse and ONE time window (use it for each arm).
-- Run on a serverless SQL warehouse (NOT the RT one). Needs SELECT on system.billing.usage,
-- system.billing.list_prices and system.query.history.
--
-- How to use: give each arm its own warehouse, run the 30-minute "cost run" of load_test.py
-- (same concurrency and mix on both arms, nothing else running), let the warehouse auto-stop, wait
-- for billing rows (they can lag by hours), then fill :warehouse_id and the window. Make the window
-- start before the run and end after auto-stop, in UTC.
--   :warehouse_id  e.g. the id in the HTTP path (/sql/1.0/warehouses/<id>)
--   :start_ts / :end_ts  e.g. '2026-12-03 12:00:00' / '2026-12-03 16:00:00' (UTC)
-- List prices are used. For a fair comparison of the ratio that is enough; for your real bill, apply
-- your negotiated discount.
WITH win AS (
  SELECT CAST(:start_ts AS TIMESTAMP) AS st, CAST(:end_ts AS TIMESTAMP) AS en
),
cost AS (
  SELECT
    u.billing_origin_product,
    u.sku_name,
    sum(u.usage_quantity)                                              AS dbus,
    sum(u.usage_quantity * p.pricing.default)                          AS usd_list
  FROM system.billing.usage u
  JOIN system.billing.list_prices p
    ON  p.sku_name = u.sku_name
    AND u.usage_end_time >  p.price_start_time
    AND (p.price_end_time IS NULL OR u.usage_end_time <= p.price_end_time)
  CROSS JOIN win
  WHERE u.usage_metadata.warehouse_id = :warehouse_id
    AND u.usage_start_time >= win.st
    AND u.usage_end_time   <= win.en
  GROUP BY u.billing_origin_product, u.sku_name
),
q AS (
  SELECT count(*) AS finished_queries
  FROM system.query.history h
  CROSS JOIN win
  WHERE h.compute.warehouse_id = :warehouse_id
    AND h.start_time >= win.st AND h.start_time < win.en
    AND h.execution_status = 'FINISHED'
    AND h.statement_text LIKE '%lrt_poc run=%'
)
SELECT
  c.billing_origin_product,
  c.sku_name,
  c.dbus,
  c.usd_list,
  q.finished_queries,
  c.dbus     / (q.finished_queries / 1000.0) AS dbus_per_1k_queries,
  c.usd_list / (q.finished_queries / 1000.0) AS usd_list_per_1k_queries
FROM cost c CROSS JOIN q;
-- Expected billing_origin_product: LAKEHOUSE_REAL_TIME for the RT warehouse (documented);
-- 'SQL' for a serverless SQL warehouse (confirmar no workspace).
-- confirmar no workspace: usage_metadata.warehouse_id and pricing.default are the usual column
-- paths of these system tables; if the join returns no rows, run
--   SELECT * FROM system.billing.usage WHERE usage_metadata.warehouse_id = :warehouse_id LIMIT 5
-- and DESCRIBE system.billing.list_prices to adjust. Sanity check: SUM(dbus) must be close to what the
-- warehouse "Monitoring" page and the Usage dashboard show for the same window.
