-- Optional track A.7: does a row filter / column mask behave the same on RT as on serverless?
-- Docs: RT supports reads on tables protected by row filters and column masks (including ABAC);
-- policies are CREATED/CHANGED on a serverless warehouse. Run this on a SERVERLESS SQL warehouse,
-- AFTER the performance and parity runs (it changes what the test identity sees).
-- <admin_group> = a group that should keep full access (you / your admins).

CREATE OR REPLACE FUNCTION `${CATALOG}`.`${SCHEMA}`.poc_region_filter(region STRING)
RETURN is_account_group_member('<admin_group>') OR region = 'LATAM';

CREATE OR REPLACE FUNCTION `${CATALOG}`.`${SCHEMA}`.poc_name_mask(account_name STRING)
RETURN CASE WHEN is_account_group_member('<admin_group>') THEN account_name ELSE '***' END;

ALTER TABLE `${CATALOG}`.`${SCHEMA}`.dim_account
  SET ROW FILTER `${CATALOG}`.`${SCHEMA}`.poc_region_filter ON (region);
ALTER TABLE `${CATALOG}`.`${SCHEMA}`.dim_account
  ALTER COLUMN account_name SET MASK `${CATALOG}`.`${SCHEMA}`.poc_name_mask;

-- Expected for the service principal (not in <admin_group>), on BOTH warehouses:
--   SELECT region, account_name FROM dim_account WHERE account_id BETWEEN 1 AND 50
--   -> only region = 'LATAM' rows, account_name = '***'
-- The mask returns STRING for a STRING column on purpose (docs: RT casts the mask result back to
-- the column type with ANSI rules, so a mismatched type can fail the query).

-- Undo (also part of 99_cleanup.sql):
-- ALTER TABLE `${CATALOG}`.`${SCHEMA}`.dim_account DROP ROW FILTER;
-- ALTER TABLE `${CATALOG}`.`${SCHEMA}`.dim_account ALTER COLUMN account_name DROP MASK;
