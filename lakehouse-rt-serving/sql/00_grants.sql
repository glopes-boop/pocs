-- Least-privilege setup for the application identity (a service principal), as the RT docs ask.
-- Run as a catalog owner / admin on a serverless SQL warehouse.
-- <sp_application_id> = application (client) ID of the service principal used by load_test.py.
-- Also give that principal "Can use" on BOTH warehouses (UI: Compute > SQL warehouses > Permissions).
GRANT USE CATALOG ON CATALOG `${CATALOG}` TO `<sp_application_id>`;
GRANT USE SCHEMA  ON SCHEMA  `${CATALOG}`.`${SCHEMA}` TO `<sp_application_id>`;
GRANT SELECT ON TABLE `${CATALOG}`.`${SCHEMA}`.dim_owner            TO `<sp_application_id>`;
GRANT SELECT ON TABLE `${CATALOG}`.`${SCHEMA}`.dim_account          TO `<sp_application_id>`;
GRANT SELECT ON TABLE `${CATALOG}`.`${SCHEMA}`.fact_metric_daily    TO `<sp_application_id>`;
GRANT SELECT ON TABLE `${CATALOG}`.`${SCHEMA}`.fact_signal_history  TO `<sp_application_id>`;
GRANT SELECT ON TABLE `${CATALOG}`.`${SCHEMA}`.account_rollup       TO `<sp_application_id>`;
-- The freshness test also writes to the probe table, through the writer warehouse:
GRANT SELECT, MODIFY ON TABLE `${CATALOG}`.`${SCHEMA}`.freshness_probe TO `<sp_application_id>`;
