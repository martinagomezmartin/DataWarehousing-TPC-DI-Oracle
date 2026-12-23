-- Drop and recreate every staging and warehouse table, from SQL*Plus or SQLcl:
--     sql user/password@localhost:1521/FREEPDB1 @sql/create_all.sql
-- The same scripts as DROP_SCRIPTS and CREATE_SCRIPTS in
-- main.py (keep the two lists in step).

WHENEVER SQLERROR EXIT FAILURE ROLLBACK
WHENEVER OSERROR EXIT FAILURE ROLLBACK
-- Do not end a statement at a blank line inside it.
SET SQLBLANKLINES ON

-- 1. Drop existing tables

PROMPT Dropping warehouse tables...

@@warehouse/drop_warehouse.sql

PROMPT Dropping staging tables...

@@staging/drop_staging_all.sql


-- 2. Create staging tables

PROMPT Creating staging tables...

@@staging/01_create_staging.sql
@@staging/01_create_staging_audit.sql


-- 3. Create warehouse tables

PROMPT Creating warehouse tables...

@@warehouse/01_create_dimensions.sql
@@warehouse/02_create_facts.sql


-- 4. Create relationships

PROMPT Creating relationships...

@@warehouse/03_create_relationships.sql


-- 5. Indexes and support tables (DImessages, AUDIT)

PROMPT Creating indexes and support tables...

@@warehouse/04_create_indexes.sql
@@warehouse/05_support_tables.sql

PROMPT Database initialization completed.