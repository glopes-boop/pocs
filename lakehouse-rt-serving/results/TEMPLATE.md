# Results (copy this file to results/RESULTS_<date>.md and fill it in)

Environment (fill in; do not paste workspace URLs or names that identify your company):
- Cloud / region: ...
- Lakehouse//RT: query size ..., autoscaling max ... DBU/h, auto stop ... min
- Baseline warehouse: type ..., size ..., min/max clusters ...
- Scale: s / m (accounts ..., metric rows ...)
- databricks-sql-connector version: ..., Python: ...
- Run ids (rt / baseline / cost-rt / cost-baseline): ... / ... / ... / ...

## A.1 Ramp (client-side latency, mixed workload)

| Concurrency | RT QPS | RT p50 ms | RT p95 ms | RT p99 ms | RT err % | Base QPS | Base p50 ms | Base p95 ms | Base p99 ms | Base err % |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | | | | | | | | | | |
| 5 | | | | | | | | | | |
| 10 | | | | | | | | | | |
| 25 | | | | | | | | | | |
| 50 | | | | | | | | | | |
| 100 | | | | | | | | | | |
| 200 | | | | | | | | | | |
| 300 | | | | | | | | | | |

## A.2 Per-query at concurrency 50 (RT)

| Query | p50 ms | p95 ms | p99 ms | err % |
|---|---:|---:|---:|---:|
| q01_point_account | | | | |
| q02_recent_metrics | | | | |
| q03_agg_window | | | | |
| q04_join_owner_metrics | | | | |
| q05_batch_lookup | | | | |
| q06_top_accounts | | | | |
| q07_as_of_signals | | | | |
| q08 / q09 (optional) | | | | |

## A.3 Server-side latency (sql/10_latency_from_history.sql)

| Warehouse | queries | p50 ms | p95 ms | p99 ms | avg wait for capacity ms |
|---|---:|---:|---:|---:|---:|
| RT | | | | | |
| Baseline | | | | | |

## A.4 Cost per 1,000 queries (sql/11_cost_per_1k.sql, same concurrency and duration on both)

| Arm | DBUs | USD (list) | finished queries | DBUs per 1k | USD per 1k |
|---|---:|---:|---:|---:|---:|
| RT | | | | | |
| Baseline | | | | | |
| Ratio RT / baseline | | | | | |

## A.5 Freshness (freshness_test.py)

| Mode | trials | RT p50 s | RT p95 s | RT max s | missed | control p50 s | control p95 s |
|---|---:|---:|---:|---:|---:|---:|---:|
| insert | | | | | | | |
| update | | | | | | | |

## A.6 Parity (load_test.py parity)

| Queries compared | samples each | mismatches |
|---:|---:|---:|
| | | |

## A.7 Governance on RT (optional)

| Check | Serverless | RT | Same? |
|---|---|---|---|
| Row filter (only LATAM visible) | | | |
| Column mask (account_name = ***) | | | |
| q01 p95 with policies on (ms) | | | |

## Track B: skills

| Check | Result | Notes |
|---|---|---|
| B1 publish + finalize, description visible | | |
| B2 prompts with correct SQL (x of 5) | | |
| B3 no-grant identity: 0 bytes of content, list empty/denied | | |
| B4 revoke takes effect within 5 min | | |
| B5 v2 reaches live-loaded consumer within 5 min; downloaded copy stays v1 | | |
| B6 audit events found (create / read / grant / revoke) | | |

## Verdict

- evaluate.py verdict: GO / PARTIAL / NO-GO
- Decision and next step:
- Things that surprised us:
