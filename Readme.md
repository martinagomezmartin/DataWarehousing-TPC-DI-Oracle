# TPC-DI 

## Repo Structure

```
TPC_DI/
│
├── data/
│   ├── Batch1/
│   ├── Batch2/
│   └── Batch3/
│
├── python/
│   ├── staging/
│   │   ├── customer/
│   │   │   ├── parse_customer.py
│   │   │   └── load_customer.py
│   │   ├── transactions/
│   │   │   ├── parse_trade.py
│   │   │   └── load_trade.py
│   │   ├── finwire/
│   │   │   ├── parse_finwire.py
│   │   │   └── load_finwire.py
│   │   └── main_loader.py
│   │
│   └── utils/
│       ├── oracle_connection.py
│       └── file_utils.py
│
├── sql/
│   ├── staging/
│   │   ├── 01_create_staging.sql
│   │   └── drop_staging.sql
│   │
│   ├── warehouse/
│   │   ├── 01_create_dimensions.sql
│   │   ├── 02_create_facts.sql
│   │   └── 03_create_relationships.sql
│   │
│   ├── transformations/
│   │   ├── historical/
│   │   ├── incremental/
│   │   └── common/
│   │
│   └── validation/
│       ├── batch_validation.sql
│       └── audit.sql
│
├── results/
│
└── main.py

````

## Running the Historical Load

Create a `.env` file at the repository root. It is gitignored, and the same
file is used by Docker (`oracle-docker/setup.sh` links `oracle-docker/.env` to
it) and by Python:

```sh
ORACLE_USER=TPCDI                    # TPC-DI database user, created by setup.sh
ORACLE_PASSWORD=change-me            # its password
ORACLE_DSN=localhost:1521/FREEPDB1
ORACLE_SYS_PASSWORD=change-me        # SYSTEM password, used only by Docker
ORACLE_PORT=1521                     # keep it equal to the port in ORACLE_DSN
```

Install the dependency with `python3 -m pip install -r requirements.txt`, then
from the repository root:

```sh
set -a; source .env; set +a      # once per terminal
python3 main.py                  # drop and recreate all tables, stage data/Batch1, fill the warehouse
python3 main.py --skip-init      # keep the existing tables
python3 main.py --data-dir PATH  # Staging Area somewhere else than data/
```

`main.py` runs the Initialization (drop scripts, then the staging and warehouse
creation scripts; not timed) and the Historical Load (staging of Batch1, then
the transformations; timed and printed). Each phase ends with the TPC batch
validation query, which writes the phase complete record (PCR) to
`DImessages`. The Incremental Updates are not implemented yet.

## Validation and Automated Audit

The four TPC queries are kept unchanged in `sql/validation/`
(`tpcdi_audit.sql`, `tpcdi_validation.sql`, `tpcdi_visibility_1.sql`,
`tpcdi_visibility_2.sql`). `python/validation/tpc_queries.py` applies the
changes Oracle needs when it reads them (listed and justified there and in
`docs/implementation_notes.md`, section 4).

```sh
python3 -m python.validation.audit         # final visibility query, load "AUDIT", run the audit
python3 -m python.validation.audit --all   # print every test, not only failures
```

After the Historical Load alone, 164 of 194 audit tests are OK; the other 30
need Batch2 and Batch3. `docs/implementation_notes.md` documents every design
decision, change and deviation for the report.

## Staging loaders

One batch directory is loaded into the `STG_` tables with:

```sh
python3 -m python.staging.main data/Batch1
```

The batch number comes from the directory name: `Batch1` is the Historical Load,
`Batch2` and `Batch3` are the Incremental Updates. Every file the batch needs is
checked before anything is loaded.

- **TXT and CSV files:** one shared loader (`python/staging/load_delimited.py`).
  Each file is one entry in `python/staging/sources.py`: staging table,
  delimiter, columns in file order, the batches it appears in, and whether it
  starts with `CDC_FLAG` and `CDC_DSN` in the Incremental Update batches.
- **`CustomerMgmt.xml`:** its own parser, then the same loader. It is flattened
  into `STG_CUSTOMER_MGMT` with one row per Action and Account (one row when
  the Action has no Account). Because Oracle stores empty strings as NULL, the
  `PRESENT_FIELDS` column lists the customer/account fields present in the XML:
  an omitted field keeps its current value in updates, while an empty element
  means NULL (clauses 4.5.1.2 and 4.5.4.2).
- **FINWIRE files:** their own loader, which stages both the parsed fields and
  each original fixed-width record.

Empty fields are loaded as SQL `NULL`; non-empty values, including whitespace
and FINWIRE field padding, are kept. Staging only keeps the current batch: each
table is truncated before its file is loaded, then the rows sent are compared
with the rows counted in the table. Each file is committed on its own; if one
fails, its table is left empty and the batch must be loaded again.

Run the tests with:

```sh
python3 -m unittest python.staging.tests.test_load_delimited python.staging.tests.test_staging_main python.staging.tests.test_customer python.staging.tests.test_reference_finwire python.warehouse.tests.test_historical_load python.validation.tests.test_validation tests.test_main
```

### Customer parsing notes (checked on the sf3 data set)

No parsing errors were found in Batch1, Batch2 and Batch3: every line has the
expected number of fields and no value is longer than its staging column.

| Source | Rows (sf3) | Notes |
|---|---|---|
| CustomerMgmt.xml | 14,572 actions, 14,572 rows | Action counts match `CustomerMgmt_audit.csv` (NEW 4728, ADDACCT 4280, UPDACCT 2568, CLOSEACCT 1284, UPDCUST 1284, INACT 428). Element text is kept verbatim (e.g. leading spaces in `CA_NAME`). |
| HR.csv | 15,000 | The third column (EmployeeFirstName in Clause 2.2.2.10) seems to hold last names in the generated data; the Clause 2.2 order is kept. |
| Prospect.csv | 14,982 per batch | Full extract in every batch. Some `Employer` values are quoted CSV with escaped quotes (`"Toys ""R"" Us"`); the csv module unquotes them. |
| Customer.txt / Account.txt | 15 / 30 per incremental batch | Only in Batch2 and Batch3, with `CDC_FLAG` and `CDC_DSN`; Windows line endings (CRLF). |
| BatchDate.txt | 1 per batch | |

## Historical Load transformations

Once the warehouse tables exist and the Batch1 staging tables are loaded:

```sh
python -m python.warehouse.historical_load              # one step at a time
python -m python.warehouse.historical_load --workers 2  # independent steps in parallel
```

The script runs the files of `sql/transformations/historical/`, one
transaction per file, and prints the row count and duration of each table.
Each step declares the steps it depends on (`HISTORICAL_STEPS` in
`python/warehouse/historical_load.py`); with `--workers N`, a step starts as
soon as its dependencies are committed, each worker in its own session.

| Step | Table | Source |
|---|---|---|
| 00, 01 | (reset, sequences) | empties the tables below, recreates the SK sequences |
| 02 to 07 | DimDate, DimTime, Industry, StatusType, TaxRate, TradeType | reference files, types converted only |
| 08 | DimBroker | `STG_HR`, job code 314 |
| 09 | DimCompany | `STG_FINWIRE_CMP` (+ Alert "Invalid SPRating") |
| 10 | DimSecurity | `STG_FINWIRE_SEC`, linked to DimCompany |
| 11 | DimCustomer | `STG_CUSTOMER_MGMT`, `STG_PROSPECT`, TaxRate (+ Alerts tier and DOB) |
| 12 | DimAccount | `STG_CUSTOMER_MGMT`, linked to DimCustomer and DimBroker |
| 13 | DimTrade | `STG_TRADE`, `STG_TRADE_HISTORY` (+ Alerts commission and fee) |
| 14 | Financial | `STG_FINWIRE_FIN`, linked to DimCompany |
| 15 | Prospect | `STG_PROSPECT`, IsCustomer from DimCustomer (+ Status "Inserted rows") |
| 16 | FactCashBalances | `STG_CASH_TRANSACTION`, daily running balance per account |
| 17 | FactHoldings | `STG_HOLDING_HISTORY`, linked to DimTrade |
| 18 | FactWatches | `STG_WATCH_HISTORY`, ACTV and CNCL paired |
| 19 | FactMarketHistory | `STG_DAILY_MARKET`, DimSecurity, Financial (+ Alert "No earnings for company") |

What the scripts expect from the warehouse schema:

- table and column names exactly as in Clause 3.2;
- BOOLEAN columns as `BOOLEAN` (Oracle 23ai) or `NUMBER(1)`: the scripts write 1 or 0;
- `DimTime.TimeValue` as `VARCHAR2(8)` ('HH:MM:SS'), since Oracle has no TIME type;
- surrogate keys (`SK_...`) as plain `NUMBER` columns, not identity columns:
  they are filled by the sequences `SEQ_SK_BROKERID`, `SEQ_SK_COMPANYID`,
  `SEQ_SK_SECURITYID`, `SEQ_SK_CUSTOMERID` and `SEQ_SK_ACCOUNTID`;
- Oracle 23ai (Oracle Database Free) for `DROP SEQUENCE IF EXISTS`.

Checked on Oracle with the sf3 data set: row counts and Alert counts equal
the audit files, and every history-tracking dimension has one current record
per natural key and contiguous EffectiveDate/EndDate periods. Cash balances,
52-week highs and lows (with their dates) and P/E ratios were also recomputed
independently on samples, with no difference.

| Table | Rows | Audit |
|---|---|---|
| DimBroker | 4,293 | HR_BROKERS 4,293 |
| DimCompany | 1,500 | sum of FW_CMP 1,500 |
| DimSecurity | 3,147 (2,400 securities + 747 records for company changes, Clause 4.4.1.6.1) | sum of FW_SEC 2,400 (the audit requires at least this) |
| DimCustomer | 6,440 | C_NEW + C_UPDCUST + C_INACT = 6,440 |
| DimAccount | 16,110 | no direct audit value (CA_ID_HIST is -1) |
| DimTrade | 390,978 | T_Records 390,978 |
| Financial | 98,576 | sum of FW_FIN 98,576 |
| Prospect | 14,982 (IsCustomer 3,409) | P_RECORDS 14,982 (P_C_MATCHING 4,721: matches any customer record ever, see Clause 4.5.15.1) |
| FactCashBalances | 330,461 | no audit value; one row per account and day with transactions |
| FactHoldings | 362,342 | HH_RECORDS 362,342 |
| FactWatches | 720,710 (179,332 removed) | WH_ACTIVE 720,710 |
| FactMarketHistory | 1,282,768 | DM_RECORDS 1,282,768 |
| Alerts | tier 251, DOB 8, commission 38, fee 25 | C_TIER_INV 251, C_DOB_TO + C_DOB_TY 8, T_InvalidCommision 38, T_InvalidCharge 25 |

Run the tests with:

```sh
python -m unittest python.warehouse.tests.test_historical_load
```
