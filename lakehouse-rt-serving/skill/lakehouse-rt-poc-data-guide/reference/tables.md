# Column reference

## dim_account
| column | type | notes |
|---|---|---|
| account_id | BIGINT | 1..N, clustering key |
| account_name | STRING | `account_00000042` style; may be masked (`***`) for users outside the admin group |
| segment | STRING | smb, mid, ent |
| region | STRING | LATAM, NA, EMEA, APAC; may be restricted by a row filter |
| owner_id | INT | join to dim_owner |
| created_at | TIMESTAMP | |
| is_active | BOOLEAN | |

## dim_owner
owner_id INT, owner_name STRING, team STRING, region STRING

## fact_metric_daily
account_id BIGINT, metric_date DATE, metric STRING, value DOUBLE  (clustered by account_id, metric_date)

## fact_signal_history
entity_id BIGINT, attribute STRING (stage, health_score, tier, last_channel, risk_flag),
value STRING, valid_from TIMESTAMP, valid_to TIMESTAMP (clustered by entity_id)

## account_rollup
account_id BIGINT, region STRING, segment STRING, revenue_30d DOUBLE, sessions_30d DOUBLE
