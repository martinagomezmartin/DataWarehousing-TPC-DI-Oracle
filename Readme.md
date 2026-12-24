# TPC-DI on Oracle

An implementation of the TPC-DI v1.1.0 benchmark (`TPC-DI_v1.1.0.pdf`) on Oracle
Database Free. Project for the course INFO-H419 Data Warehouses, Université Libre
de Bruxelles.

**Authors:** Thierno Diallo, Martina Gómez Martín, Amine Bâaj, Imad Sharof

The pipeline has two layers inside one Oracle schema:

1. **Staging** (`python/staging/`): Python reads the source files and inserts them,
   unchanged, into `STG_*` tables. Every column is a `VARCHAR2`.
2. **Warehouse** (`sql/transformations/`): SQL scripts do all the type conversions,
   key lookups, history tracking and alerts, and fill the warehouse tables.

The program `main.py` runs the whole benchmark: Initialization, Historical Load,
Incremental Update 1, Incremental Update 2 and the automated audit.

## Quick start

After the setup below, these two commands run the benchmark at scale factor 3 and
draw the charts:

```sh
python -m python.benchmark.benchmark 3
python -m python.benchmark.plot_benchmark
```

The run takes about one minute on an Apple M4 with 16 GB of memory. The end of the
output must show `Audit: 258 OK, 0 not OK, 258 tests`.

## Requirements

- Docker
- Python 3
- Java 8, only to generate the data
- Disk space for scale factor 30: about 3 GB for the source files and 17 GB for
  Oracle (data, undo and temporary files)

## Setup

All commands run from the root of the repository, unless stated otherwise.

### 1. Oracle Database

Start Oracle Database Free with Docker:

```sh
docker run -d --name oracle-tpcdi -p 1521:1521 -e ORACLE_PASSWORD=YOURADMINPASSWORD gvenzl/oracle-free:latest
```

Wait until this command shows `DATABASE IS READY TO USE!`:

```sh
docker logs oracle-tpcdi
```

Open SQL*Plus as administrator:

```sh
docker exec -it oracle-tpcdi sqlplus / as sysdba
```

Create the user of the project, then type `exit`:

```sql
ALTER SESSION SET CONTAINER = FREEPDB1;
CREATE TABLESPACE tpcdi_data DATAFILE 'tpcdi_data.dbf' SIZE 100M AUTOEXTEND ON NEXT 100M;
CREATE USER tpcdi IDENTIFIED BY "YOURPASSWORD" DEFAULT TABLESPACE tpcdi_data QUOTA UNLIMITED ON tpcdi_data;
GRANT DB_DEVELOPER_ROLE TO tpcdi;
```

The tables do not have to be created by hand: `main.py` creates them.

To stop and restart the database later:

```sh
docker stop oracle-tpcdi
docker start oracle-tpcdi
```

### 2. Python environment

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

The second command must be repeated in every new terminal. On Windows, use
`.venv\Scripts\activate` instead.

### 3. Connection settings

Create a file named `.env` at the root of the repository:

```sh
ORACLE_USER=tpcdi
ORACLE_PASSWORD=YOURPASSWORD
ORACLE_DSN=localhost:1521/FREEPDB1
```

The programs read this file automatically. If the same variables are already set in
the terminal, those values are used instead.

### 4. Source data

The data is created by DIGen, the generator of the TPC. It is not in this repository.
Download the TPC-DI tools from the [TPC website](https://www.tpc.org/tpcdi/) and put
their content in a folder named `Tools/`, so that `Tools/DIGen.jar` exists.

Check that `java -version` shows version 1.8, then generate one folder per scale
factor:

```sh
cd Tools
java -jar DIGen.jar -sf 3 -o "$PWD/../data/sf3"
java -jar DIGen.jar -sf 6 -o "$PWD/../data/sf6"
java -jar DIGen.jar -sf 15 -o "$PWD/../data/sf15"
java -jar DIGen.jar -sf 30 -o "$PWD/../data/sf30"
cd ..
```

DIGen does not accept a scale factor below 3. Each folder must contain:

```
data/sf3/
├── Batch1/                 Historical Load
├── Batch2/                 Incremental Update 1
├── Batch3/                 Incremental Update 2
├── Batch1_audit.csv, Batch2_audit.csv, Batch3_audit.csv, Generator_audit.csv
└── digen_report.txt        number of rows, used to compute the metric
```

**Important:** do not put `Batch1`, `Batch2` and `Batch3` directly in `data/` when
there are also `data/sfN/` folders. The audit reads every `*_audit.csv` file below the
data folder, so it would mix several scale factors and fail.

## Running the benchmark

### All scale factors

```sh
python -m python.benchmark.benchmark 3 6 15 30
```

For each scale factor, this command runs `main.py`, computes the metric TPC_DI_RPS
and adds one line to `results/benchmark.csv`. The four scale factors take about 20
minutes on our computer.

To compute the metric again from the last run, without running the pipeline:

```sh
python -m python.benchmark.benchmark 3 --only-metrics
```

### Charts

```sh
python -m python.benchmark.plot_benchmark
```

This creates `time.pdf`, `throughput.pdf` and `score.pdf` in `results/`. If a scale
factor has several lines in the CSV file, the last one is used.

### One run of the pipeline

```sh
python main.py --data-dir data/sf3
```

**Warning:** this drops and creates again all the tables of the project.

| Phase | What happens | Ends with |
|---|---|---|
| Initialization | drop and create all tables (not timed) | validation query and PCR |
| Historical Load | stage Batch1, run `sql/transformations/historical` | validation query and PCR |
| Incremental Update 1 | stage Batch2, run `sql/transformations/incremental` | validation query and PCR |
| Incremental Update 2 | stage Batch3, run the same scripts | validation query and PCR |
| Automated audit | load the audit files, run the audit query | audit report |

A PCR (phase complete record) is a row of `DImessages`. The time of a phase is the
difference between two PCR timestamps. During the Incremental Updates, a separate
session runs the visibility queries every 4 minutes (Clause 7.3).

Options of `main.py`:

| Option | Effect |
|---|---|
| `--data-dir data/sf3` | folder that contains Batch1, Batch2 and Batch3 (default: `data/`) |
| `--workers 2` | run independent steps of the Historical Load in parallel |
| `--stop-after historical` | stop after a phase: `historical`, `incremental1`, `incremental2` or `audit` |
| `--no-visibility` | do not run the visibility queries (development only) |
| `--skip-init` | keep the existing tables (development only) |

The Incremental Updates cannot be run twice on the same data. After an error, run
`main.py` again from the beginning.

### One part at a time

The tables must already exist, and the parts must be run in this order:

```sh
python -m python.staging.main data/sf3/Batch1       # load the staging tables
python -m python.warehouse.historical_load          # fill the warehouse from Batch1
python -m python.staging.main data/sf3/Batch2
python -m python.warehouse.incremental_load 2 --data-dir data/sf3
```

## Results

Results on an Apple M4 with 10 cores and 16 GB of memory, with one worker:

| Scale factor | Source rows | Historical Load (s) | Update 1 (s) | Update 2 (s) | TPC_DI_RPS | Audit tests passed |
|---|---|---|---|---|---|---|
| 3 | 4,579,717 | 42.0 | 4.5 | 4.1 | 1,091 | 258 / 258 |
| 6 | 9,523,749 | 90.5 | 9.1 | 8.0 | 1,528 | 250 / 258 |
| 15 | 24,361,618 | 283.9 | 26.2 | 21.5 | 2,192 | 257 / 258 |
| 30 | 48,782,058 | 623.7 | 43.8 | 43.3 | 2,958 | 249 / 258 |

The failed audit tests at scale factors 6, 15 and 30 are expected. The report explains
their causes.

## Tests

The unit tests do not need a database or data:

```sh
python -m unittest python.staging.tests.test_load_delimited python.staging.tests.test_staging_main python.staging.tests.test_customer python.staging.tests.test_reference_finwire python.warehouse.tests.test_historical_load python.warehouse.tests.test_incremental_load python.validation.tests.test_validation python.validation.tests.test_visibility python.benchmark.tests.test_benchmark tests.test_main
```

## Repository structure

```
├── main.py                     runs the whole benchmark
├── requirements.txt            Python packages
├── TPC-DI_v1.1.0.pdf           specification
├── ClauseSummary.md            summary of the specification
├── python/
│   ├── staging/                loads the source files into the STG_* tables
│   ├── warehouse/              runs the historical and incremental SQL scripts
│   ├── validation/             validation, visibility and audit queries
│   ├── benchmark/              metric and charts
│   └── utils/                  Oracle connection and optimizer statistics
├── sql/
│   ├── create_all.sql          creates all tables from SQL*Plus or SQLcl
│   ├── staging/                staging tables
│   ├── warehouse/              dimensions, facts, keys, indexes, support tables
│   ├── transformations/
│   │   ├── historical/         20 scripts for the Historical Load
│   │   └── incremental/        8 scripts for both Incremental Updates
│   └── validation/             official TPC queries, unchanged
├── tests/                      tests of main.py
└── results/                    benchmark results and charts
```

The folders `data/` and `Tools/` and the file `.env` are not in the repository.

## Common problems

| Problem | Solution |
|---|---|
| `Missing Oracle connection environment variable(s)` | Create the `.env` file (step 3). |
| `ModuleNotFoundError` | Activate the environment and install the packages (step 2). |
| Connection refused | Start the container and wait until the database is ready. |
| `ORA-01427` during the audit | Several scale factors are mixed in `data/`. Use one `data/sfN/` folder for each. |
| DIGen fails to start | Check that `java -version` shows version 1.8. |