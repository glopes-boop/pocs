---
name: lakehouse-rt-poc-data-guide
description: How to query the synthetic lakehouse_rt_poc tables (dim_account, dim_owner, fact_metric_daily, fact_signal_history, account_rollup) correctly and fast from an agent - use for any question about an account's profile, daily metrics, owner, current or historical (as_of) attributes, or top accounts by region and segment.
---

# lakehouse_rt_poc data guide (version: v1)

Use this skill whenever a question is about an **account**: who it is, who owns it, how its daily
metrics look, what an attribute was on a given date, or which accounts lead a region/segment.
All tables live in `<catalog>.<schema>` (the person who installed the skill tells you the real
names; never guess a catalog).

## Where to run the SQL

- Run **selective** reads (one account, a short date window, a top-N from a rollup) on the
  **Lakehouse//RT warehouse**, with a service identity that only has SELECT.
- Run **heavy** analytics (full scans, big joins, anything that has no `account_id` or date filter)
  on a normal **serverless SQL warehouse**. Do not send them to the RT warehouse: it enforces
  per-query limits and fails instead of running slowly.
- Never write. The RT warehouse is read-only.

## Tables (details in `reference/tables.md`)

| Table | Grain | Key / filter columns |
|---|---|---|
| `dim_account` | one row per account | `account_id` (BIGINT) |
| `dim_owner` | one row per owner | `owner_id` (INT), join from `dim_account.owner_id` |
| `fact_metric_daily` | account x day x metric | `account_id`, `metric_date`, `metric` |
| `fact_signal_history` | account x attribute x validity interval | `entity_id` (= `account_id`), `valid_from`, `valid_to` |
| `account_rollup` | one row per account, last 30 days | `region`, `segment` |

## Query rules

1. Always filter `fact_metric_daily` by `account_id` **and** a date range (`metric_date >= ...`).
2. List columns explicitly. Never `SELECT *`.
3. Add `ORDER BY` with a deterministic tie-break and a `LIMIT` for anything that can return many rows.
4. Use bound parameters (`?`), never string concatenation of user input.
5. Use explicit `CAST` when mixing types (the RT warehouse runs ANSI mode only).
6. Allowed metrics: `revenue`, `sessions`, `tickets`, `latency_ms`, `nps`.
   Allowed regions: `LATAM`, `NA`, `EMEA`, `APAC`. Allowed segments: `smb`, `mid`, `ent`.

## "As of" questions (what was true on date D)

`fact_signal_history` keeps every version of an attribute with a validity interval. The value at
instant `T` is the row where `valid_from <= T AND valid_to > T`. The current value has
`valid_to = TIMESTAMP '9999-12-31'`.

```sql
SELECT attribute, value, valid_from, valid_to
FROM <catalog>.<schema>.fact_signal_history
WHERE entity_id = ? AND valid_from <= ? AND valid_to > ?
ORDER BY attribute;
```

## Answer format

State the account, the metric or attribute, the numbers, and the time window used.
If you did not run a query, say so instead of estimating.
