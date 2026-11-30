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

Create the staging tables with `sql/staging/01_create_staging_tables.sql`, then
configure `ORACLE_USER`, `ORACLE_PASSWORD`, and `ORACLE_DSN` in the environment.
Install the Python dependency with `python3 -m pip install -r requirements.txt`.
The loaders can then be run from the repository root:

```sh
python -m python.staging.reference.load_reference data/Batch1
python -m python.staging.finwire.load_finwire data/Batch1
```

The reference loader loads the six historical reference files from the selected
batch. The FINWIRE loader finds the quarterly files in the selected batch and
stages both parsed fields and each original fixed-width record. Empty fields are
loaded as SQL `NULL`; non-empty source values, including FINWIRE field padding,
are retained.