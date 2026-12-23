# TPC-DI on Oracle: implementation notes for the report

This document records how the benchmark is implemented, every change made to
the repository, the reasons for each change (with the specification clause it
follows), the deviations from the specification that the report must
disclose, and the measured results. Clause numbers refer to TPC-DI v1.1.0
(`TPC-DI_v1.1.0.pdf`).

Status at the time of writing: Initialization and the Historical Load (Batch1)
are complete and validated; batch validation, phase complete records, the
visibility queries and the Automated Audit run on Oracle, and every audit test
that concerns Batch1 is OK (164 of 194; the other 30 need Batch2 and Batch3). The Incremental
Updates (Batch2, Batch3) are written and wired into `main.py`, which now runs
every phase in one command, with the visibility queries running beside the
updates, but they have not been run on Oracle yet.

---

## 1. System under test

| Item | Value |
|---|---|
| Database | Oracle AI Database 26ai Free, release 23.26.4.0.0, in Docker (container `oracle-tpcdi`, service `FREEPDB1`, user `TPCDI`) |
| Database limits (Free edition) | `cpu_count` = 2, `parallel_max_servers` = 1, PGA target 512 MB, 12 GB of user data |
| Client | Python 3 with `python-oracledb` 26.2.0 in thin mode (no Oracle client install) |
| Data | DIGen, scale factor 3 (`java -jar DIGen.jar -sf 3 -o output`); the warehouse uses 441 MB |
| Configuration | One `.env` file at the repository root (gitignored) read by Docker and Python |

## 2. Architecture

The implementation is **ELT in two layers inside one Oracle schema**:

1. **Staging (Python, `python/staging/`)** parses the source files and inserts
   them into `STG_*` tables. Every column is `VARCHAR2`, empty fields become
   NULL, and no business rule is applied, so the staging layer is a faithful
   copy of the files. Each table is truncated, loaded, row-counted and
   committed on its own.
2. **Warehouse (SQL, `sql/transformations/historical/`)** contains numbered,
   set-based SQL files that do all typing, lookups, history tracking and
   alerts. Each file runs in one transaction.

Reasons for this design:

- Set-based SQL lets Oracle join and aggregate millions of rows in one pass;
  row-by-row processing in Python would be much slower.
- All business rules live in SQL files that can be compared with the clauses
  of the specification one by one.
- The staging layer can be checked independently: its row counts must equal
  the file line counts.

The phases (Clause 7.2) are run by `main.py`, in one uninterrupted run
(Clause 7.2.2.2); `--stop-after historical|incremental1|incremental2|audit`
ends a development run early. Every batch's files are checked before
Initialization drops anything, so a missing file cannot stop the run halfway:

| Phase | What runs | Ends with |
|---|---|---|
| Initialization (not timed) | drop and recreate every staging and warehouse table | batch validation query + PCR, BatchID 0 |
| Historical Load (timed) | stage Batch1, transformations 00 to 19 | batch validation query + PCR, BatchID 1 |
| Incremental Update 1 (timed) | stage Batch2, the 8 incremental steps (`incremental_load.py`, batch 2) | batch validation query + PCR, BatchID 2 |
| Incremental Update 2 (timed) | the same code with Batch3 (Clause 7.2.5.2) | batch validation query + PCR, BatchID 3 |
| *during both updates* | visibility queries in a separate session (Clause 7.3, `python/validation/visibility.py`) | `Visibility_1` / `Visibility_2` rows |
| Automated Audit (not timed) | final visibility query 1, load the audit files, audit query (`audit.py`; also alone: `python -m python.validation.audit`) | audit report |

Phase times are the differences between the PCR timestamps in `DImessages`
(Clause 7.5).

### 2.1 Load order and how each table is loaded

```
 data/BatchN files ──► STAGING (Python)          ──► WAREHOUSE (SQL steps)              ──► validation + PCR
                       STG_* tables, VARCHAR2,        typing, lookups, surrogate keys,
                       loaded as is, 1 batch at       history tracking (SCD2), alerts
                       a time (truncate + load)
```

Warehouse load order (each level only reads tables of the levels above it):

```
Level 0  reset, surrogate-key sequences                       (Historical Load only)
Level 1  DimDate  DimTime  Industry  StatusType  TaxRate  TradeType     static reference
Level 2  DimBroker (HR)   DimCompany (FINWIRE CMP)   DimCustomer (CustomerMgmt / Customer.txt)
Level 3  DimSecurity (FINWIRE SEC, needs DimCompany)
         Financial   (FINWIRE FIN, needs DimCompany)
         DimAccount  (needs DimCustomer, DimBroker)
         Prospect    (needs DimCustomer for IsCustomer)
Level 4  DimTrade          (needs DimSecurity, DimAccount)
         FactCashBalances  (needs DimAccount)
         FactWatches       (needs DimCustomer, DimSecurity)
         FactMarketHistory (needs DimSecurity, Financial)
Level 5  FactHoldings      (needs DimTrade)
```

How each table is loaded, and the role of the CDC columns. In Batch2/3 the
CDC files start with `CDC_FLAG` (`I` = new row, `U` = change to an existing
row) and `CDC_DSN` (a sequence number); in Batch1 those columns are NULL.

| Table | Kind | Historical Load (Batch1) source | Incremental (Batch2/3) source | Incremental behaviour |
|---|---|---|---|---|
| DimDate, DimTime, Industry, StatusType, TaxRate, TradeType | static | `.txt` files | – | not changed |
| DimBroker | history-tracking columns, never changes | `HR.csv` (job code 314) | – | not changed |
| DimCompany, DimSecurity | history-tracking (SCD2) | FINWIRE CMP / SEC | – | not changed |
| Financial | plain | FINWIRE FIN | – | not changed |
| DimCustomer | SCD2 | `CustomerMgmt.xml` (NEW, UPDCUST, INACT) | `Customer.txt` (CDC) | `I` new customer; `U` new version (old one closed). Alerts for tier and DOB |
| DimAccount | SCD2 | `CustomerMgmt.xml` (ADDACCT, UPDACCT, CLOSEACCT and customer changes) | `Account.txt` (CDC) | `I` new account; `U` new version; a new version also when its customer changes |
| Prospect | one row per AgencyID | `Prospect.csv` | `Prospect.csv` (full file, no CDC) | AgencyID already known → update, else insert; IsCustomer recomputed |
| DimTrade | updated in place (not SCD2) | `Trade.txt` + `TradeHistory.txt` | `Trade.txt` (CDC) | `I` new trade; `U` update of the same TradeID (status, close date/time) |
| FactCashBalances | append | `CashTransaction.txt` | same (CDC, only `I`) | new balance = previous balance + the day's total |
| FactHoldings | append | `HoldingHistory.txt` | same (CDC, only `I`) | insert |
| FactWatches | insert, then update | `WatchHistory.txt` | same (CDC, only `I`) | `ACTV` inserts a watch; `CNCL` sets DateRemoved on the existing one |
| FactMarketHistory | append | `DailyMarket.txt` | same (CDC, only `I`) | insert; 52-week high/low look back into rows already loaded |

Flags found in the SF3 data: Customer 11 I / 4 U, Account 21 I / 9 U,
Trade 214 I / 356 U (Batch2) and 332 U (Batch3); the four fact files contain
only `I`.

---

## 3. Changes, by area

### 3.1 Configuration: one `.env`

There were two environment files: one for Docker (`oracle-docker/.env`) and
one for Python (`python/utils/oracle_connection.py` reads `ORACLE_USER`,
`ORACLE_PASSWORD`, `ORACLE_DSN`). They were merged into one gitignored `.env`
at the repository root:

- `ORACLE_USER`, `ORACLE_PASSWORD`, `ORACLE_DSN`: the TPC-DI database user,
  read by Python and by `setup.sh` (which creates that user).
- `ORACLE_SYS_PASSWORD`, `ORACLE_PORT`: used by Docker only.

`oracle-docker/.env` is now a symbolic link to the root file, because Docker
Compose only reads a `.env` placed beside `compose.yaml`. `oracle_connection.py`
was not changed. `.env` was added to `.gitignore`.

### 3.2 Staging: one shared loader for all delimited files

**Before:** four separate loaders (`load_reference.py`, `load_customer.py`,
`load_transactions.py`, `load_transactions_2.py`) with repeated parsing and
insert code, and no single entry point.

**After:**

- `python/staging/sources.py` declares the 17 TXT/CSV sources once
  (`DelimitedSource`: file, table, columns, delimiter, which batches use it,
  and whether it has CDC columns in incremental batches).
- `python/staging/load_delimited.py` loads any of them: `csv.reader` parsing,
  field-count check, empty field → NULL, `executemany` in batches of 10,000
  rows, then a `COUNT(*)` comparison between rows sent and rows stored.
- `python/staging/main.py` (`stage_batch`) stages one batch directory: checks
  that every required file exists before loading anything, loads the
  delimited sources, then (Batch1 only) `CustomerMgmt.xml` and the 203 FINWIRE
  files. The batch number is read from the folder name (`BatchN`).
- `load_finwire.py` now truncates its four tables before loading, so a
  rerun does not duplicate rows.
- `sql/staging/drop_staging_all.sql` drops the 22 staging tables and
  `STG_AUDIT` (replacing two partial drop scripts).
- `sql/create_all.sql` runs the same drop and create scripts as `main.py`
  (`DROP_SCRIPTS`, `CREATE_SCRIPTS`) from SQL*Plus or SQLcl, for a manual
  reset. `SET SQLBLANKLINES ON` keeps a blank line from ending a statement.
- `STG_AUDIT` (`01_create_staging_audit.sql`) is created and dropped with
  the other staging tables but not filled: the audit files are loaded
  straight into `"AUDIT"` (see the Automated Audit below).
- `sql/staging/01_create_staging.sql` creates the 22 staging tables in one
  file (replacing three create scripts and an empty constraints script),
  grouped by source, with a header table showing which batches deliver
  each file and which have CDC columns. The definitions are unchanged (22
  tables, 243 columns, compared column by column); ten leftover
  `SELECT * FROM STG_...` statements that ran at every initialization were
  removed.

**Verification:** the new parser was compared with the old ones on all
three batches (about 4.4 million rows): 0 differences. A dry run against a
fake database checked that every value fits its `VARCHAR2` column (243 columns).

### 3.3 Performance: optimizer statistics and lookup indexes

- **Statistics** (`python/utils/statistics.py`): `DBMS_STATS.GATHER_TABLE_STATS`
  runs right after each table is loaded (each staging table, the FINWIRE
  tables, and each transformation's target table). The following steps read
  that table, and without statistics the optimizer would plan them as if it
  were empty.
- **Indexes** (`sql/warehouse/04_create_indexes.sql`): one index for each
  lookup pattern used by the transformations: natural key + `EffectiveDate`
  on DimBroker, DimCompany (by ID and by Name), DimSecurity, DimCustomer and
  DimAccount; `DimAccount(SK_CustomerID)`; unique indexes on
  `DimDate(DateValue)` and `DimTime(HourID, MinuteID, SecondID)`.

Measured effect on the slowest dimension step: DimTrade went from 10.9 s to
7.8–9.0 s, with identical results.

### 3.4 Orchestration: a dependency-aware step list

`python/warehouse/historical_load.py` lists the transformation files in
`HISTORICAL_STEPS`. Each `Step` names its file, its target table and the
steps it reads from (`after=`), taken from Table 4.3 (Clause 4.3.3):

| Step | Table | Depends on |
|---|---|---|
| 00 | reset (empties the tables, so the load can be rerun) | – |
| 01 | surrogate-key sequences | 00 |
| 02–07 | DimDate, DimTime, Industry, StatusType, TaxRate, TradeType | 00 |
| 08 | DimBroker | 01, 02 |
| 09 | DimCompany | 01, 04, 05 |
| 10 | DimSecurity | 09, 05 |
| 11 | DimCustomer | 01, 06 |
| 12 | DimAccount | 08, 11 |
| 13 | DimTrade | 02, 03, 05, 07, 10, 12 |
| 14 | Financial | 09 |
| 15 | Prospect | 02, 11 |
| 16 | FactCashBalances | 02, 12 |
| 17 | FactHoldings | 13 |
| 18 | FactWatches | 02, 10, 11 |
| 19 | FactMarketHistory | 02, 10, 14 |

- `validate_steps` rejects duplicates and any dependency listed after the
  step that needs it, so the list order is always a valid sequential order.
- `--workers N` runs ready steps in parallel, one Oracle session per worker:
  a step starts as soon as all its dependencies have committed. After an
  error, no new step starts and the error is reported.
- A unit test checks the dependencies against Table 4.3 of the specification.

**Why plain Python and not Airflow or Dagster:** the dependency graph has 20
nodes and is fixed by the specification, so a hand-written list is small and
easy to check against Table 4.3. An orchestrator would add a server and a
scheduler, and would compute the same order. Both incremental batches must
run the same code (Clause 4.6), which is a function call with the batch as
parameter. Dagster remains possible later as a wrapper around the same
functions.

**Measured:** 1 worker 47.2 s in total; 2 workers 42.5 s (transformations
35.8 s → 30.4 s). The gain is limited because Oracle Free uses at most 2 CPUs.

### 3.5 New transformations (steps 14 to 19)

All are single SQL files in `sql/transformations/historical/`.

**14 Financial (Clause 4.5.17).** Source: FINWIRE `FIN` records. The company
is found by CIK when `CoNameOrCIK` has 10 characters, otherwise by name. The
DimCompany record used is the one valid at the record's `PTS` date. Values are
trimmed and converted to numbers.

**15 Prospect (Clause 4.5.15).** Source: `Prospect.csv`.
`SK_RecordDateID`/`SK_UpdateDateID` = the batch date from `BatchDate.txt`.
`IsCustomer` = 1 if the prospect matches a current, active DimCustomer
record on first name, last name, address lines and postal code (case
insensitive). `MarketingNameplate` is built from the tags in Clause
4.5.15.3 (HighValue, Expenses, Boomer, MoneyAlert, Spender, Inherited) joined
with `+`. A status message `'Inserted rows'` with the row count is written to
`DImessages`.

**16 FactCashBalances (Clause 4.5.19).** Source: `CashTransaction.txt`.
Transactions are summed per account and day, then a running sum per account
gives the balance at the end of each day. The account record is the one
valid on that day.

**17 FactHoldings (Clause 4.5.20).** Source: `HoldingHistory.txt`, joined to
DimTrade on the trade ID. Date, time and price are taken from the trade's
close date, close time and trade price.

**18 FactWatches (Clause 4.5.21).** Source: `WatchHistory.txt`. For each
customer and security, the `ACTV` record gives the date placed and the `CNCL`
record the date removed. Customer and security records are those valid on
the date placed.

**19 FactMarketHistory (Clause 4.5.22).** Source: `DailyMarket.txt`.

- 52-week high and low: a window of 365 days per symbol
  (`RANGE BETWEEN 9999 PRECEDING AND CURRENT ROW` over a `YYYYMMDD` number).
  The date of the high or low is the earliest day in the window with that
  value.
- `PERatio` = close price / sum of the basic EPS of the company's last four
  quarters, where the quarters are the four before the quarter of the trading
  day.
- `Yield` = dividend / close price × 100.
- When no EPS exists, `PERatio` is NULL and an alert
  `'No earnings for company'` with `'DM_S_SYMB = ' || Symbol` is written
  (Clause 4.5.22.5).

`00_reset.sql` was extended to empty these six tables first (they reference
the dimensions).

### 3.6 Status values of DimCustomer and DimAccount

Clauses 4.5.1 and 4.5.4 say Status is set to `'ACTIVE'` / `'INACTIVE'`, and
the first implementation followed that text. However:

- the incremental clauses copy Status from `StatusType.ST_NAME`, whose values
  are `'Active'` / `'Inactive'`;
- the audit query checks `Status in ('Active', 'Inactive')`, and the batch
  validation query counts `Status = 'Inactive'`.

With upper-case values, the audit's Status tests would fail, the validation
query would report 0 inactive customers, and after the incremental updates
the same dimension would contain both spellings. The historical
transformations (`11_dim_customer.sql`, `12_dim_account.sql`) now write
`'Active'` / `'Inactive'`, and `15_prospect.sql` matches on `'Active'`.
After the change, the validation query reports 428 inactive customers.

### 3.7 DimSecurity follows the changes of its company

Found by the audit (tests `DimSecurity SK_CompanyID`, `DimTrade SK_CompanyID`,
`FactMarketHistory SK_CompanyID`). Clause 4.4.1.6.1 says that when a
history-tracking dimension references another one and the referenced record
changes, the referencing dimension must be updated as well; it names
DimAccount → DimCustomer and **DimSecurity → DimCompany**. DimAccount already
did this; DimSecurity did not, so 653 security records kept pointing to a
company record that had ended, and 108,298 trades (which copy SK_CompanyID
from DimSecurity) inherited the error.

`10_dim_security.sql` now adds, for each DimCompany record that starts while
a security record is valid, a new security record with the same values, the
new `SK_CompanyID`, and the company record's `EffectiveDate`; `EndDate` and
`IsCurrent` are then computed over all records. DimSecurity grows from 2,400
to 3,147 records (747 company-change records). The audit requires at least
the number of FINWIRE SEC records (2,400), so the larger count is valid.
DimTrade and FactMarketHistory needed no change: they look up the security
record valid on their date and now get the right company.

### 3.8 Batch validation, PCR, visibility and audit

The four TPC-supplied queries are stored unchanged in `sql/validation/`
(`tpcdi_audit.sql` Appendix A, `tpcdi_validation.sql` Appendix B,
`tpcdi_visibility_1.sql` / `tpcdi_visibility_2.sql` Appendix C).
`python/validation/tpc_queries.py` reads them, applies the Oracle changes of
section 4, and runs them. `python/validation/audit.py` runs the audit phase.

- **Batch validation + PCR** runs at the end of Initialization and of the
  Historical Load (`main.py`). It writes 24 `Validation` rows (row counts of
  all 18 warehouse tables, joined row counts of the 4 fact tables, inactive
  customers, inactive watches) and one `PCR` row. The BatchID is the highest
  in `DImessages`, so before Batch1 it is 0, which lets the audit check that
  all tables were empty before the Historical Load.
- **Visibility queries** write `Visibility_1` / `Visibility_2` row counts.
  They must run at least every 5 minutes, from a separate session, during
  the incremental updates (Clause 7.3). `VisibilityScheduler`
  (`python/validation/visibility.py`) does this in a background thread with
  its own Oracle connection: `main.py` starts it right after the Historical
  Load's PCR (the start of Incremental Update 1), it runs query 1 then
  query 2 at once and query 2 every 4 minutes (a margin under the 5-minute
  limit for the query's own duration), and `main.py` stops it after
  Incremental Update 2's PCR. When stopped it reports the number of runs
  and the longest gap, with a warning if a gap exceeded 5 minutes; a failed
  visibility query fails the run. At SF3 the updates take seconds, so
  expect one query 1 and one query 2.
- **Automated Audit** (Clause 7.2.6): a final visibility 1 query, then every
  `*_audit.csv` file (238 files, 1,402 rows: `Generator_audit.csv` and
  `Batch<N>_audit.csv` beside the batch folders, and one per data file
  inside them) is loaded into `"AUDIT"` without its header row, then the
  audit query runs and the report lists each test with `OK` or the failure.
  The files are read and loaded by `python/validation/load_audit.py`: it
  reads the header-only first row case-insensitively and with or without a
  BOM, requires the rows of all three batches (an audit of an incomplete
  run is refused), and refuses to load into a non-empty `"AUDIT"`. The
  phase (`audit.py`) first empties `"AUDIT"` with `DELETE` in the same
  transaction, so it can be rerun; it commits before running the audit
  query, and a failed load is rolled back, restoring the previous rows.
- `00_reset.sql` now deletes every Batch1 message, so that a rerun of the
  Historical Load does not leave a second set of validation rows (the audit
  expects exactly 24 per batch).
- The SQL splitter used for all SQL files now removes `/* */` comments
  (the TPC files start with one) and keeps optimizer hints `/*+ */`.

### 3.9 Tests

There are 61 unit tests. They use a fake connection, so no database or data
is needed:

```sh
python3 -m unittest python.staging.tests.test_load_delimited python.staging.tests.test_staging_main python.staging.tests.test_customer python.staging.tests.test_reference_finwire python.warehouse.tests.test_historical_load python.validation.tests.test_validation tests.test_main
```

They cover parsing, staging counts, the step list against Table 4.3, the
reset order, parallel scheduling, the phase order in `main.py`, each Oracle
query modification, and the audit file loader.

---

### 3.10 Metric: `benchmark.py`

`python -m python.benchmark.benchmark 3 [6 15 30]` runs the root `main.py`
(every phase) for each scale factor, then reads the four PCR timestamps from
`DImessages` and the source row counts of each batch from `digen_report.txt`
and computes EH = CT1 - CT0, EI1, EI2 (rounded up to 0.1 s, Clause 7.1.1),
TH = RH / EH, TI = RI / max(EI, 1800) and TPC_DI_RPS = trunc(sqrt(TH x
min(TI1, TI2))) (Clauses 7.5, 7.6), appended to `results/benchmark.csv`.
`--only-metrics` computes them for the last run without running it. The
data of scale factor N is `data/sfN/` if it exists, otherwise `data/`; its
`digen_report.txt` must say `Scale Factor: N`, and every folder is checked
before the first run starts. At SF3 the incremental updates take far less
than 1800 s, so TI1 and TI2 are set by the floor (about 19,900 / 1800 = 11
rows/s) whatever their real speed.

## 4. Disclosure: changes to the TPC-supplied queries (OID 3-1, 3-2)

Clause 3.4.11 allows changes to the supplied SQL when the database cannot
run it as provided. Minor modifications (3.4.11.1.1) need no approval; major
modifications (3.4.11.2) must be shown to be equivalent. The changes are
applied by code (`MODIFICATIONS` in `python/validation/tpc_queries.py`), the
same way to all four queries. Only the audit query needed them; the
validation and visibility queries run unchanged.

| # | Change | Why | Clause |
|---|---|---|---|
| 1 | `FROM DUMMY TABLE` → `FROM dual` | Table-less queries; the query header itself lists `dual` for Oracle | 3.4.11.1.1 o (minor) |
| 2 | `Audit` → `"AUDIT"` | `AUDIT` is a reserved word in Oracle | 3.4.11.1.1 a, i (minor) |
| 3 | column `Date` → `"DATE"` | `DATE` is a reserved word in Oracle | 3.4.11.1.1 i (minor) |
| 4 | `Date-1 day` → `"DATE" - 1` | Oracle date arithmetic | 3.4.11.1.1 c (minor) |
| 5 | `year(x)`, `month(x)`, `day(x)` → `EXTRACT(YEAR/MONTH/DAY FROM x)` | Oracle has no such functions | 3.4.11.1.1 c (minor) |
| 6 | `CAST(... AS bigint)` → `CAST(... AS NUMBER(19))` | Oracle has no BIGINT; NUMBER(19) holds every 64-bit integer, so results are identical | 3.4.11.2 (major) |
| 7 | empty string `''` → `'~'` | See below | 3.4.11.2 (major) |

**Change 7 in detail.** Oracle stores the empty string as NULL. The audit
query uses `''` in three ways: `Phone1 <> ''`, `Country not in (..., '')`
and `COALESCE(x, '') = COALESCE(y, '')` / `COALESCE(x, '') not in ('', ...)`.
In Oracle each of these compares with NULL, which is never true, so the
checks that use them (phone formats, e-mail format, country values,
demographic fields, marketing nameplate) would always report OK whatever the
data. Replacing `''` with `'~'`, a non-NULL value that never appears in the
data, restores the intended meaning: `x <> '~'` is true for every real value,
and `COALESCE(x, '~')` maps a missing value to a value equal only to another
missing one. Text inside string literals (test names, descriptions) is never
changed.

Not a query change: comparisons of DATE columns with literals such as
`'9999-12-31'` rely on the session setting `NLS_DATE_FORMAT = 'YYYY-MM-DD'`.

## 5. Other deviations to disclose

| Item | Specification | Implementation | Reason |
|---|---|---|---|
| `Audit.DValue` type | SNUM(15,5), 10 integer digits | `NUMBER(20,5)` | `Generator_audit.csv` contains `ONE_YEAR_IN_MILLISECONDS = 31557600000` (11 digits), which does not fit; Clause 7.2.6.2 requires all audit data to be loaded |
| DimCustomer / DimAccount Status | text of Clauses 4.5.1, 4.5.4: `'ACTIVE'`/`'INACTIVE'` | `'Active'`/`'Inactive'` | Consistent with `StatusType`, the incremental clauses and the audit query (section 3.6) |
| DimSecurity row count | one record per security and day of change (Clause 4.4.1.5) | also one record per company change (747 more) | Required by Clause 4.4.1.6.1 (section 3.7) |
| `Prospect.IsCustomer` | Clause 4.5.15: match a current, active customer | as specified: 3,409 rows at SF3 | The audit attribute `P_C_MATCHING` (4,721) counts prospects generated from any customer; it is not checked by the audit query |

## 6. Results (scale factor 3, Historical Load)

### Row counts

| Table | Rows | Audit file value |
|---|---|---|
| DimBroker | 4,293 | HR_BROKERS 4,293 |
| DimCompany | 1,500 | |
| DimSecurity | 3,147 (2,400 securities + 747 company changes) | FW_SEC 2,400 (minimum) |
| DimCustomer | 6,440 | |
| DimAccount | 16,110 | |
| DimTrade | 390,978 | |
| Financial | 98,576 | FW_FIN 98,576 |
| Prospect | 14,982 | |
| FactCashBalances | 330,461 | (no audit data generated) |
| FactHoldings | 362,342 | HH_RECORDS 362,342 |
| FactWatches | 720,710 (179,332 removed) | WH_ACTIVE 720,710 |
| FactMarketHistory | 1,282,768 | DM_RECORDS 1,282,768 |
| DimDate / DimTime | 25,933 / 86,400 | |

In every fact table the "joined row count" (all dimension keys resolved)
equals the row count.

### Alerts written to DImessages (BatchID 1)

| Alert | Count |
|---|---|
| No earnings for company (FactMarketHistory) | 189,070 |
| Invalid customer tier | 251 |
| Invalid SPRating | 154 |
| Invalid trade commission | 38 |
| Invalid trade fee | 25 |
| DOB out of range | 8 |
| **Total** | **189,546** |

### Timing

| Phase | Time |
|---|---|
| Historical Load (PCR to PCR), 1 worker | 42.4–47.2 s over the last runs: staging 10.8–12.8 s, transformations 31.4–34.3 s, validation 0.1–0.2 s |
| Slowest steps | FactMarketHistory 16–17 s, DimTrade 7–7.5 s, FactWatches 2.7–3.1 s |
| With `--workers 2` | 42.5 s (measured before the DimSecurity change) |
| Automated Audit (load 1,402 audit rows + audit query) | 8.5 s |

### Independent checks run on Oracle

- SCD integrity of the five history-tracking dimensions: no overlapping
  records, one open record per key, `IsCurrent` consistent with `EndDate`.
- Samples recomputed with separate SQL: cash balances (5,308 rows, 0 wrong),
  52-week high/low values and dates (11,712 rows, 0 wrong), P/E ratios
  (12,970 rows, 0 wrong).

### Automated Audit

Run after the Historical Load only (Batch2 and Batch3 not loaded):
**164 of 194 tests OK.** The first run had 161 OK: 3 tests failed because of one real error (section 3.7),
which were fixed. All 30 remaining failures need data that only the
Incremental Updates produce:

| Group | Tests | Why they fail now |
|---|---|---|
| Number of batches | `DImessages batches`, `DImessages Phase complete records`, and `<table> batches` for DimAccount, DimCustomer, DimTrade, FactCashBalances, FactHoldings, FactMarketHistory, FactWatches, Prospect (10) | require BatchIDs 1, 2 and 3 and 4 PCR rows |
| Batch 2 and 3 checks | row counts of DimAccount, DimCompany, DimCustomer, DimTrade, FactHoldings, FactMarketHistory, FactWatches; inactive customers; active watches; customer tier alerts for batch 2 (19) | compare validation messages of batches 2 and 3, which do not exist yet |
| Totals over all batches | `DimTrade canceled trades` (1) | the audit sums all three batches; our Batch1 count (22,780) equals the Batch1 audit value (22,780) |

Every Batch1 test passes, including: all SCD checks (EndDate alignment,
no overlap, end of time, consolidation, IsCurrent) for the five
history-tracking dimensions; every surrogate-key date-range check; DOB,
tier, commission and fee alert counts; DimTrade, Financial,
FactMarketHistory, FactHoldings and FactWatches row counts for Batch1;
phone, e-mail, TaxID, tax-rate and demographic-field checks; Prospect
MarketingNameplate; Financial EPS and quarter dates; 52-week relations; the
joined row counts; and the initial condition (all tables empty at BatchID 0).

## 7. Open work

- Incremental Updates 1 and 2 (Batch2, Batch3), the same code for both, with
  the batch as a parameter, and without deleting committed warehouse data
  (Clause 4.6, 7.2.5).
  - Draft, not run yet: `sql/transformations/incremental/04_prospect.sql`
    (Clause 4.6.14). One `MERGE` on AgencyID: new prospects are inserted,
    known ones updated; `SK_RecordDateID` is always the batch date;
    `SK_UpdateDateID` and `BatchID` change only when the prospect is new or
    one of the 21 fields of 4.6.14.1 changed (NULL-safe `DECODE`); IsCustomer
    and MarketingNameplate are recomputed. The three Status messages (Source,
    Inserted, Updated rows) are written before the `MERGE`, which would hide
    which rows were new. `BatchID` on update is our reading (Clause 4.4.2
    does not say); it keeps BatchIDs 1, 2 and 3 in the table, as the audit
    check "Prospect batches" requires. The batch number is a bind variable
    `:batch_id` that the step runner does not pass yet. Expected per batch
    (comparing the files): 14,982 source rows, 18 inserted, 24 updated.
  - Draft, not run yet: `sql/transformations/incremental/05_fact_market_history.sql`
    (Clause 4.6.10). Same rules as historical step 19, except that the
    security, company and dividend come from the current DimSecurity record
    (`IsCurrent = 1`), and the 52-week high/low window also reads the
    previous year of DayHigh/DayLow from FactMarketHistory (matched by
    Symbol through DimSecurity), since earlier batches are no longer in
    staging. Batch2 and Batch3 each contain one trading day (2017-07-07,
    2017-07-08; 1,788 records, all inserts), following Batch1's last day
    (2017-07-06). Same `:batch_id` placeholder; not idempotent: rerunning
    it for the same batch would insert the day twice.
- Scheduling the visibility queries every 5 minutes or less in a separate
  session during the incremental updates (Clause 7.3).
- Computing the metric TPC_DI_RPS from the PCR timestamps (Clause 7.5).
- `00_reset.sql` uses DELETE: fast on empty tables (after Initialization),
  slow (minutes) when rerun on a loaded warehouse.
