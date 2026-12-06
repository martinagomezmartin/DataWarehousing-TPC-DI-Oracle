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
│   │   ├── 01_create_staging_tables.sql
│   │   └── 02_staging_constraints.sql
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

## Staging loaders

Create the staging tables with `sql/staging/01_create_staging_tables.sql`
(reference and FINWIRE) and `sql/staging/01_create_staging_customer.sql`
(customer and account data), then
configure `ORACLE_USER`, `ORACLE_PASSWORD`, and `ORACLE_DSN` in the environment.
Install the Python dependency with `python3 -m pip install -r requirements.txt`.
The loaders can then be run from the repository root:

```sh
python -m python.staging.reference.load_reference data/Batch1
python -m python.staging.finwire.load_finwire data/Batch1
python -m python.staging.customer.load_customer data/Batch1
```

The reference loader loads the six historical reference files from the selected
batch. The FINWIRE loader finds the quarterly files in the selected batch and
stages both parsed fields and each original fixed-width record. Empty fields are
loaded as SQL `NULL`; non-empty source values, including FINWIRE field padding,
are retained.

The customer loader detects the batch type. A Historical Load batch (with
`CustomerMgmt.xml`) stages CustomerMgmt, HR, Prospect and BatchDate; an
Incremental Update batch stages Customer, Account (with `CDC_FLAG` and
`CDC_DSN`), Prospect and BatchDate. `CustomerMgmt.xml` is flattened into
`STG_CUSTOMER_MGMT` with one row per Action and Account (one row when the Action
has no Account). Because Oracle stores empty strings as NULL, the
`PRESENT_FIELDS` column lists the customer/account fields present in the XML:
an omitted field keeps its current value in updates, while an empty element
means NULL (clauses 4.5.1.2 and 4.5.4.2).

Each customer staging table is emptied before its file is loaded (staging only
keeps the current batch), and the loader checks that the rows read from the file,
the rows sent and the rows counted in the table are equal.

Run the staging tests with:

```sh
python -m unittest python.staging.tests.test_reference_finwire python.staging.tests.test_customer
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
