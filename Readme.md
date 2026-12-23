# TPC-DI on Oracle

An implementation of the TPC-DI v1.1.0 benchmark (`TPC-DI_v1.1.0.pdf`) on
Oracle Database Free. It is an ELT pipeline in two layers
inside one Oracle schema:

1. **Staging** (`python/staging/`): Python reads the generated files and
   inserts them, unchanged, into `STG_*` tables (every column `VARCHAR2`).
2. **Warehouse** (`sql/transformations/`): set-based SQL does all typing,
   lookups, history tracking and alerts, into the tables of the Data Warehouse

The root `main.py` runs the whole benchmark: Initialization, Historical Load,
Incremental Update 1, Incremental Update 2 and the automated audit.
Design decisions, changes and deviations from the specification are recorded
in `docs/implementation_notes.md`.

## Repository structure

```
DataWarehousing-TPC-DI-Oracle/
├── main.py                         whole benchmark: all phases, in order
├── requirements.txt                oracledb, python-dotenv
├── .env                            database settings (gitignored, see Setup)
├── ClauseSummary.md, Tasks.md, TPC-DI_v1.1.0.pdf
│
├── data/                           generated data (gitignored)
│   ├── Batch1/  Batch2/  Batch3/   Historical Load, Incremental Updates 1 and 2
│   └── digen_report.txt            row counts and scale factor, read by the benchmark
│
├── python/
│   ├── staging/
│   │   ├── main.py                 stages one batch folder, then checks it
│   │   ├── sources.py              the 17 TXT/CSV sources: table, delimiter, columns
│   │   ├── load_delimited.py       one loader for all TXT/CSV files
│   │   ├── customer/parse_customer_mgmt.py   CustomerMgmt.xml
│   │   ├── finwire/                FINWIRE parser and loader
│   │   └── tests/
│   ├── warehouse/
│   │   ├── historical_load.py      runs sql/transformations/historical (HISTORICAL_STEPS)
│   │   ├── incremental_load.py     runs sql/transformations/incremental for batch 2 or 3
│   │   └── tests/
│   ├── validation/
│   │   ├── tpc_queries.py          reads the TPC queries, with the Oracle changes
│   │   ├── visibility.py           visibility queries during the Incremental Updates
│   │   ├── load_audit.py           loads the *_audit.csv files into "AUDIT"
│   │   ├── audit.py                automated audit phase
│   │   └── tests/
│   ├── benchmark/
│   │   ├── benchmark.py            runs main.py, computes TPC_DI_RPS
│   │   └── tests/
│   └── utils/
│       ├── oracle_connection.py    connection from ORACLE_* (or .env)
│       └── statistics.py           optimizer statistics after each load
│
├── sql/
│   ├── create_all.sql              same DDL as main.py, for SQL*Plus / SQLcl
│   ├── staging/                    STG_* tables (create, drop)
│   ├── warehouse/                  dimensions, facts, keys, indexes,
│   │                               DImessages and "AUDIT", drop script
│   ├── transformations/
│   │   ├── historical/             00_reset.sql … 19_fact_market_history.sql
│   │   └── incremental/            01_dim_customer.sql … 08_fact_watches.sql
│   └── validation/                 official TPC queries (tpcdi_*.sql, unchanged)
│
├── tests/test_main.py              tests of the root main.py
├── results/benchmark.csv           one line per benchmark run
```

## Setup

### 1. Oracle Database

Start Oracle Database Free.

Any Oracle 23ai database works: only the connection settings below matter.

### 2. The `.env` file

Create `.env` at the repository root.

```sh
ORACLE_USER=YOURUSER              
ORACLE_PASSWORD=YOURPASSWORD         
ORACLE_DSN=localhost:1521/FREEPDB1
ORACLE_PORT=PORT                    
```

### 3. Python environment
Create and activate the virtual environment

```sh
python3 -m venv .venv                # once
source .venv/bin/activate            # in every new terminal
python -m pip install -r requirements.txt
set -a; source .env; set +a          # optional: oracle_connection.py also reads .env
```

### 4. Data

Generate the data with DIGen from `Tools/` and  move `Batch1`, `Batch2`, `Batch3` and
the files beside them (`digen_report.txt`, `*_audit.csv`) into `data/`:

```sh
cd Tools && java -jar DIGen.jar -sf 3 -o output
```
Where 3 is the scale factor

For several scale factors, put each one in `data/sfN/` (for example
`data/sf3/Batch1`).

## Running

All commands run from the repository root, with the virtual environment active.

### The whole benchmark

```sh
python main.py
```

It runs, without interruption:

| Phase | What happens | Ends with |
|---|---|---|
| Initialization | drop and recreate all tables (not timed) | validation query + PCR |
| Historical Load | stage `data/Batch1`, run `sql/transformations/historical` | validation query + PCR |
| Incremental Update 1 | stage `data/Batch2`, run `sql/transformations/incremental` with batch 2 | validation query + PCR |
| Incremental Update 2 | the same code with `data/Batch3` and batch 3 | validation query + PCR |
| Automated audit | final visibility query, load `"AUDIT"`, run the audit query | audit report |

Every needed file of every batch is checked before Initialization starts.
During both Incremental Updates, a separate session runs the visibility
queries every 4 minutes (Clause 7.3) and prints the longest gap at the end.
The phase complete records (PCR) are rows in `DImessages`; phase times are the
differences between their timestamps.

Options:

```sh
python main.py --stop-after historical    # stop after a phase: historical, incremental1, incremental2, audit
python main.py --workers 2                # run independent historical steps in parallel
python main.py --data-dir data/sf3        # data somewhere else than data/
python main.py --no-visibility            # skip the visibility queries (development only)
python main.py --skip-init                # keep the existing tables (development only, slow reset)
```

The incremental steps are not independent: after a failure, run again from
Initialization (`python main.py`).

### The benchmark metric

```sh
python -m python.benchmark.benchmark 3                  # run main.py on scale factor 3, then compute the metric
python -m python.benchmark.benchmark 3 --only-metrics   # only compute it, from the last run in DImessages
python -m python.benchmark.benchmark 3 6                # several scale factors, from data/sf3 and data/sf6
```

It computes TH, TI1, TI2 and TPC_DI_RPS (Clause 7.6) from the PCR timestamps
and the row counts in `digen_report.txt`, and appends them to
`results/benchmark.csv`.

### Performance experiments

```sh
python -m python.benchmark.experiments                    # 4 configurations x 2 runs
python -m python.benchmark.experiments --repetitions 3 --configurations baseline no_indexes
```

It times the Historical Load (staging and each transformation step) with and
without optimizer statistics and the lookup indexes of
`04_create_indexes.sql`, taking turns between configurations, and checks that
every run gives the same row counts. Results: `results/experiments.csv` and
`results/experiments_summary.csv`. It drops and recreates the tables: run
`python main.py` afterwards.

### One part at a time

```sh
python -m python.staging.main data/Batch2               # stage one batch (and check it)
python -m python.staging.main data/Batch2 --check-only  # only check what is staged
python -m python.warehouse.historical_load              # historical transformations on a staged Batch1
python -m python.warehouse.incremental_load 2           # incremental transformations on a staged Batch2
python -m python.validation.audit                       # automated audit (can be rerun)
python -m python.validation.audit --all                 # print every audit test, not only failures
```

`sql/create_all.sql` creates the same tables as `main.py`'s Initialization,
from SQL*Plus or SQLcl (`@sql/create_all.sql`).

### Tests

The unit tests use fake connections: no database or data is needed. Test
modules must be named (there are no `__init__.py` files):

```sh
python -m unittest python.staging.tests.test_load_delimited python.staging.tests.test_staging_main python.staging.tests.test_customer python.staging.tests.test_reference_finwire python.warehouse.tests.test_historical_load python.warehouse.tests.test_incremental_load python.validation.tests.test_validation python.validation.tests.test_visibility python.benchmark.tests.test_benchmark python.benchmark.tests.test_experiments tests.test_main
```

## Validation and automated audit

The four TPC queries are kept unchanged in `sql/validation/`
(`tpcdi_audit.sql`, `tpcdi_validation.sql`, `tpcdi_visibility_1.sql`,
`tpcdi_visibility_2.sql`). `python/validation/tpc_queries.py` applies the
changes Oracle needs when it reads them (listed and justified there and in
`docs/implementation_notes.md`, section 4).

The audit phase empties `"AUDIT"`, loads every `*_audit.csv` file of the data
folder into it and runs the audit query, so it can be rerun. After the
Historical Load alone, 164 of 194 audit tests are OK; the other 30 need
Batch2 and Batch3.

## Staging loaders

One batch directory is loaded into the `STG_` tables with:

```sh
python -m python.staging.main data/Batch1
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


