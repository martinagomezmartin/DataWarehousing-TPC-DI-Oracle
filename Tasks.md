# Tasks for 30/11

Main task for this week is to have the stagging area
ready + the Datawarehouse structure <br> 
For parsing files take the generated files and make their contents accessible to Oracle --> do as little transformation as possible at this stage.

## Parsing and Staging Agreements

- Keep the original DIGen files unchanged.
- Use `VARCHAR2` for all staging table columns initially.
- Preserve source field names wherever practical.
- Convert empty fields and empty XML elements to Python `None` (SQL NULL).
- Preserve whitespace and do not replace NULLs with `"NULL"`, `"None"` or default values.
- Parse file formats (TXT, CSV, XML, FINWIRE) only as needed to extract their fields.
- Include `CDC_FLAG` and `CDC_DSN` only for staging tables sourced from files that use CDC for incremental updates; allow them to be NULL when absent from historical extracts.
- Preserve `CDC_FLAG` and `CDC_DSN` whenever present.
- Do not apply business rules, generate surrogate keys or perform data transformations during parsing.
- Use consistent staging table names, e.g. `STG_CashTransaction`, `STG_Date`.
- Validate loaded row counts and document parsing errors.

### Member 1 (Amine) — Customer and account data
- Customer.txt
- Account.txt
- CustomerMgmt.xml
- HR.csv
- Prospect.csv
- BatchDate.txt
Customer and account records, customer-management XML parsing, HR and prospect CSV parsing. This is a relatively complex group because of the XML file.

**Files to edit:**
```
python/staging/customer/
sql/staging/01_create_staging_tables.sql
```


### Member 2 (Imad)— Trading and transaction data
- Trade.txt
- TradeHistory.txt
- CashTransaction.txt
- HoldingHistory.txt
- WatchHistory.txt
- DailyMarket.txt
Trading and transaction records, CDC fields, trade history and market-related data. These files have important relationships and incremental-update requirements.

**Files to edit:**
```
python/staging/transactions/
sql/staging/01_create_staging_tables.sql 
```


### Member 3 (Martina)— Reference data and external feeds
- Date.txt
- Time.txt
- Industry.txt
- StatusType.txt
- TaxRate.txt
- TradeType.txt
- FINWIRE files
Static/reference data and FINWIRE parsing. FINWIRE is a special fixed-width format and should receive extra time.

**Files to edit:**
```
python/staging/reference/
python/staging/finwire/
sql/staging/01_create_staging_tables.sql
```

### Member 4 (Thierno) — Data Warehouse schema
Database design
- Study the destination schema in Section 3 of the specification.
- Create the Oracle Data Warehouse tables.
- Define primary and foreign keys.
- Define column types and constraints.
- Prepare the schema creation scripts.
- Document table dependencies and loading order.
- Start understanding dependencies between tables (so that we can organize the pipline and order of the tables/ what tasks can be paralelilized and which need to be sequential)
<br>Complete initial DW schema, relationship/constraint scripts and an ER diagram.

**Files to edit:**
```
sql/warehouse/
```
