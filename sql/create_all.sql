WHENEVER SQLERROR EXIT FAILURE ROLLBACK
WHENEVER OSERROR EXIT FAILURE ROLLBACK

-- 1. Drop existing tables

PROMPT Dropping warehouse tables...

@@warehouse/drop_warehouse.sql

PROMPT Dropping staging tables...

@@staging/drop_staging_all.sql


-- 2. Create staging tables

PROMPT Creating staging tables...

@@staging/01_create_staging_tables.sql
@@staging/01_create_staging_customer.sql
@@staging/01_create_staging_transactions.sql
@@staging/01_create_staging_audit.sql


-- 3. Create warehouse tables

PROMPT Creating warehouse tables...

@@warehouse/01_create_dimensions.sql
@@warehouse/02_create_facts.sql


-- 4. Create relationships

PROMPT Creating relationships...

@@warehouse/03_create_relationships.sql

PROMPT Database initialization completed.