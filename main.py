"""Run the TPC-DI Historical Load with one command, from the repository root.

    python3 main.py                    # recreate the tables, then load data/Batch1
    python3 main.py --skip-init        # keep the existing tables
    python3 main.py --data-dir PATH    # Staging Area with Batch1, Batch2, Batch3
    python3 main.py --workers 2        # run independent transformation steps in parallel

Phases (Clause 7.2), each ended by the batch validation query (Appendix B),
which also writes the phase complete record (PCR) to DImessages:
  1. Initialization, not timed: drop and recreate the staging and warehouse
     tables. It must not read the source files (Clause 7.2.3.4). Its
     validation messages have BatchID 0 and show that the tables are empty.
  2. Historical Load, timed: stage Batch1, run the historical
     transformations (python/warehouse/historical_load.py), then validate.

The Automated Audit runs separately: python3 -m python.validation.audit.
Not implemented yet: the Incremental Updates.
"""

import argparse
import time
from pathlib import Path

from python.staging.main import stage_batch
from python.utils.oracle_connection import get_connection
from python.validation.tpc_queries import run_batch_validation
from python.warehouse.historical_load import run_historical_load, run_sql_file


ROOT = Path(__file__).resolve().parent

DROP_SCRIPTS = (
    ROOT / "sql/staging/drop_staging_all.sql",  # every STG_ table, STG_AUDIT included
    ROOT / "sql/warehouse/drop_warehouse.sql",
)
CREATE_SCRIPTS = (
    ROOT / "sql/staging/01_create_staging.sql",
    ROOT / "sql/staging/01_create_staging_audit.sql",
    ROOT / "sql/warehouse/01_create_dimensions.sql",
    ROOT / "sql/warehouse/02_create_facts.sql",
    ROOT / "sql/warehouse/03_create_relationships.sql",
    ROOT / "sql/warehouse/04_create_indexes.sql",
    # DImessages (validation, PCR, alerts) and "AUDIT" (audit phase).
    ROOT / "sql/warehouse/05_support_tables.sql",
)


def initialize(connection):
    """Drop every staging and warehouse table, then create them again."""
    cursor = connection.cursor()
    try:
        for script in DROP_SCRIPTS + CREATE_SCRIPTS:
            statements = run_sql_file(cursor, script)
            print(f"  {script.relative_to(ROOT)}: {statements} statements")
    finally:
        cursor.close()


def run_historical(data_directory, connection, initialize_tables=True, workers=1):
    """Initialization (optional), then the timed Historical Load of Batch1."""
    batch_directory = Path(data_directory) / "Batch1"
    if not batch_directory.is_dir():
        raise FileNotFoundError(f"No Historical Load batch: {batch_directory}")

    if initialize_tables:
        print("Initialization")
        initialize(connection)
        run_batch_validation(connection)

    print(f"Historical Load: staging {batch_directory}")
    start = time.perf_counter()
    stage_batch(batch_directory, connection)
    staged = time.perf_counter()

    print("Historical Load: transformations")
    run_historical_load(connection, workers=workers)
    transformed = time.perf_counter()

    print("Historical Load: batch validation")
    run_batch_validation(connection)
    end = time.perf_counter()

    print(
        f"Historical Load done in {end - start:.1f}s "
        f"(staging {staged - start:.1f}s, transformations {transformed - staged:.1f}s, "
        f"validation {end - transformed:.1f}s)"
    )


def main():
    parser = argparse.ArgumentParser(description="Run the TPC-DI Historical Load.")
    parser.add_argument(
        "--data-dir", type=Path, default=ROOT / "data",
        help="Staging Area folder containing Batch1 (default: data/)",
    )
    parser.add_argument(
        "--skip-init", action="store_true",
        help="keep the existing tables instead of dropping and recreating them",
    )
    parser.add_argument(
        "--workers", type=int, default=1,
        help="transformation steps run at the same time, each in its own "
             "database session (default 1; Oracle Free uses at most 2 CPUs)",
    )
    args = parser.parse_args()

    connection = get_connection()
    try:
        run_historical(args.data_dir, connection, not args.skip_init, args.workers)
    finally:
        connection.close()


if __name__ == "__main__":
    main()
