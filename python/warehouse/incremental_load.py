"""Run the incremental SQL scripts for one batch.

Load the staging tables of the batch first, then run:

    python -m python.warehouse.incremental_load 2
"""

import sys
import time
from pathlib import Path

from python.utils.oracle_connection import get_connection
from python.warehouse.historical_load import SESSION_SETTINGS, split_sql_statements


SQL_FOLDER = Path("sql/transformations/incremental")


def run_script(connection, script_path, batch_id):
    """Run all the statements of one SQL file, then commit."""
    start = time.time()
    cursor = connection.cursor()
    for statement in split_sql_statements(script_path.read_text(encoding="utf-8")):
        if ":batch_id" in statement:
            cursor.execute(statement, {"batch_id": batch_id})
        else:
            cursor.execute(statement)
        print(f"  {script_path.name}: {cursor.rowcount} rows")
    connection.commit()
    cursor.close()
    print(f"  {script_path.name}: done in {time.time() - start:.1f}s")


def run_incremental_load(batch_id):
    """Run every script of the folder, in the order of the file names."""
    connection = get_connection()
    try:
        cursor = connection.cursor()
        for setting in SESSION_SETTINGS:
            cursor.execute(setting)
        cursor.close()

        for script_path in sorted(SQL_FOLDER.glob("*.sql")):
            run_script(connection, script_path, batch_id)
    except Exception:
        # Cancel the unfinished script, then show the error.
        connection.rollback()
        raise
    finally:
        connection.close()
    print(f"Incremental load of batch {batch_id} finished")


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("2", "3"):
        print("Usage: python -m python.warehouse.incremental_load 2")
        return
    run_incremental_load(int(sys.argv[1]))


if __name__ == "__main__":
    main()