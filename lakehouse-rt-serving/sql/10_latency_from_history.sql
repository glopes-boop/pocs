-- Server-side latency from the query history system table, for one load-test run.
-- The harness tags every statement with a comment "/* lrt_poc run=<run_id> ... */", so we can
-- isolate it. Parameters: :run_id (printed by load_test.py), and the two warehouse ids.
-- Needs SELECT on system.query.history. Rows can take a few minutes to appear.
-- Client-side p50 minus server-side p50 is roughly your network + driver overhead.
SELECT
  compute.warehouse_id                              AS warehouse_id,
  count(*)                                          AS queries,
  count_if(execution_status <> 'FINISHED')          AS not_finished,
  percentile(total_duration_ms, 0.50)               AS p50_ms,
  percentile(total_duration_ms, 0.95)               AS p95_ms,
  percentile(total_duration_ms, 0.99)               AS p99_ms,
  avg(execution_duration_ms)                        AS avg_exec_ms,
  avg(waiting_at_capacity_duration_ms)              AS avg_wait_capacity_ms,
  avg(waiting_for_compute_duration_ms)              AS avg_wait_compute_ms
FROM system.query.history
WHERE start_time >= current_timestamp() - INTERVAL 2 DAY
  AND compute.warehouse_id IN (:rt_warehouse_id, :baseline_warehouse_id)
  AND statement_text LIKE concat('%lrt_poc run=', :run_id, '%')
GROUP BY compute.warehouse_id;
-- confirmar no workspace: column names above follow the docs example (total_duration_ms,
-- compute.warehouse_id, execution_status) plus the usual duration columns of the same table;
-- run `DESCRIBE system.query.history` if one of them is missing.
