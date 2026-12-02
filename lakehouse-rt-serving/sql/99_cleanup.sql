-- Cleanup of the synthetic data. Run on a serverless SQL warehouse as the schema owner.
-- (Warehouses, service principal, skill: see the Cleanup section of the README.)
ALTER TABLE `${CATALOG}`.`${SCHEMA}`.dim_account DROP ROW FILTER;                           -- ignore errors if never set
ALTER TABLE `${CATALOG}`.`${SCHEMA}`.dim_account ALTER COLUMN account_name DROP MASK;       -- ignore errors if never set
DROP FUNCTION IF EXISTS `${CATALOG}`.`${SCHEMA}`.poc_region_filter;
DROP FUNCTION IF EXISTS `${CATALOG}`.`${SCHEMA}`.poc_name_mask;
DROP SCHEMA IF EXISTS `${CATALOG}`.`${SCHEMA}` CASCADE;   -- drops all tables created by this POC
