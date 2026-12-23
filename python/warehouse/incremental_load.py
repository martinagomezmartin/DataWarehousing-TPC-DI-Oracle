"""Run the incremental SQL scripts for one batch.

Load the staging tables of the batch first, then run:

    python -m python.staging.main data/Batch2
    python -m python.warehouse.incremental_load 2
    python -m python.warehouse.incremental_load 2 --data-dir PATH   # Batch2 is not under data/

Before anything runs, the batch date in staging is compared with the
BatchDate.txt of the batch given, so that BatchN's data is never written with
another batch number.
"""

import argparse
import time
from pathlib import Path

from python.utils.oracle_connection import get_connection
from python.utils.statistics import gather_table_stats
from python.warehouse.historical_load import SESSION_SETTINGS, split_sql_statements


ROOT = Path(__file__).resolve().parents[2]
SQL_FOLDER = ROOT / "sql" / "transformations" / "incremental"
DATA_FOLDER = ROOT / "data"

# The table each script loads. Its statistics are gathered after the script,
# because the next scripts read it. A new script must be added here.
INCREMENTAL_TABLES = {
    "01_dim_customer.sql": "DimCustomer",
    "02_dim_account.sql": "DimAccount",
    "03_dim_trade.sql": "DimTrade",
    "04_prospect.sql": "Prospect",
    "05_fact_market_history.sql": "FactMarketHistory",
    "06_fact_cash_balances.sql": "FactCashBalances",
    "07_fact_holdings.sql": "FactHoldings",
    "08_fact_watches.sql": "FactWatches",
}


def check_staged_batch(cursor, batch_id, data_folder=DATA_FOLDER):
    """Stop unless staging holds BatchN: its batch date must be BatchN's.

    Staging keeps one batch at a time and does not record its number, so the
    one-row STG_BATCH_DATE is compared with BatchN/BatchDate.txt.
    """
    batch_date_file = Path(data_folder) / f"Batch{batch_id}" / "BatchDate.txt"
    expected = batch_date_file.read_text(encoding="utf-8").strip()
    cursor.execute("SELECT BATCHDATE FROM STG_BATCH_DATE")
    staged = [row[0].strip() for row in cursor.fetchall() if row[0] is not None]
    if staged != [expected]:
        raise RuntimeError(
            f"Staging holds batch date {', '.join(staged) or 'none'}, but "
            f"Batch{batch_id} is {expected}: run "
            f"python -m python.staging.main {batch_date_file.parent} first"
        )


def run_script(connection, script_path, batch_id):
    """Run all the statements of one SQL file, commit, then gather statistics."""
    start = time.time()
    cursor = connection.cursor()
    try:
        for statement in split_sql_statements(script_path.read_text(encoding="utf-8")):
            if ":batch_id" in statement:
                cursor.execute(statement, {"batch_id": batch_id})
            else:
                cursor.execute(statement)
            print(f"  {script_path.name}: {cursor.rowcount} rows")
        connection.commit()
        # The next scripts read this table: give the optimizer its new size.
        gather_table_stats(cursor, INCREMENTAL_TABLES[script_path.name])
    finally:
        cursor.close()
    print(f"  {script_path.name}: done in {time.time() - start:.1f}s")


def incremental_scripts(sql_folder=SQL_FOLDER):
    """The scripts in file-name order; every one must be in INCREMENTAL_TABLES."""
    scripts = sorted(Path(sql_folder).glob("*.sql"))
    unknown = [script.name for script in scripts if script.name not in INCREMENTAL_TABLES]
    if unknown:
        raise RuntimeError(
            "No table in INCREMENTAL_TABLES for: " + ", ".join(unknown)
        )
    return scripts


def run_incremental_load(batch_id, data_folder=DATA_FOLDER, connection=None):
    """Check the staged batch, then run every script of the folder in order.

    Uses `connection` if given (and leaves it open), otherwise opens one.
    """
    scripts = incremental_scripts()
    owns_connection = connection is None
    if owns_connection:
        connection = get_connection()
    try:
        cursor = connection.cursor()
        try:
            check_staged_batch(cursor, batch_id, data_folder)
            for setting in SESSION_SETTINGS:
                cursor.execute(setting)
        finally:
            cursor.close()

        for script_path in scripts:
            run_script(connection, script_path, batch_id)
    except Exception:
        # Cancel the unfinished script, then show the error.
        connection.rollback()
        raise
    finally:
        if owns_connection:
            connection.close()
    print(f"Incremental load of batch {batch_id} finished")


def main():
    parser = argparse.ArgumentParser(
        description="Run the incremental transformations of one staged batch."
    )
    parser.add_argument("batch_id", type=int, choices=(2, 3))
    parser.add_argument("--data-dir", type=Path, default=DATA_FOLDER,
                        help="folder with Batch1, Batch2, Batch3 (default: data/)")
    args = parser.parse_args()
    run_incremental_load(args.batch_id, args.data_dir)


if __name__ == "__main__":
    main()
