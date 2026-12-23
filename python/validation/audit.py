"""Automated Audit phase (Clause 7.2.6).

    python3 -m python.validation.audit                 # data/ as Staging Area
    python3 -m python.validation.audit --data-dir PATH --all

The phase: a final run of data visibility query 1 (Clause 7.2.6.5), loading
every *_audit.csv file into "AUDIT" (Clause 7.2.6.2), then the audit query
(Appendix A). A valid run reports OK for every test (Clause 7.2.6.7).

The audit files are in the Staging Area: Generator_audit.csv and
Batch<N>_audit.csv beside the batch folders, and one per FINWIRE file and
per data file inside the batch folders. They are read and loaded by
python/validation/load_audit.py, which checks that the folder holds one run
with all three batches and refuses to load into a non-empty "AUDIT" table.
The phase first empties "AUDIT" in the same transaction, so it can be run
again (a failed load is rolled back and leaves the previous rows).
"""

import argparse
from pathlib import Path

from python.validation.load_audit import load_audit
from python.validation.tpc_queries import run_audit_query, run_visibility_query


DEFAULT_DATA_DIRECTORY = Path(__file__).resolve().parents[2] / "data"


def run_automated_audit(connection, data_directory, visibility=True):
    """The Automated Audit phase. Returns the audit query's rows."""
    if visibility:
        run_visibility_query(connection, 1)
    try:
        # DELETE, not TRUNCATE (which commits at once): if the load fails,
        # the rollback restores the previous audit rows.
        with connection.cursor() as cursor:
            cursor.execute('DELETE FROM "AUDIT"')
        load_audit(data_directory, connection)
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    return run_audit_query(connection)


def print_report(rows, show_all=False):
    failed = [row for row in rows if row[2] != "OK"]
    for test, batch, result, description in rows if show_all else failed:
        batch_text = "" if batch is None else f" [batch {batch}]"
        print(f"  {result:<12} {test}{batch_text}: {description}")
    print(f"Audit: {len(rows) - len(failed)} OK, {len(failed)} not OK, {len(rows)} tests")


def main():
    parser = argparse.ArgumentParser(description="Run the TPC-DI Automated Audit.")
    parser.add_argument(
        "--data-dir", type=Path, default=DEFAULT_DATA_DIRECTORY,
        help="Staging Area with the *_audit.csv files (default: data/)",
    )
    parser.add_argument(
        "--all", action="store_true", help="print every test, not only those not OK",
    )
    parser.add_argument(
        "--no-visibility", action="store_true",
        help="skip the final data visibility 1 query",
    )
    args = parser.parse_args()

    from python.utils.oracle_connection import get_connection

    connection = get_connection()
    try:
        rows = run_automated_audit(
            connection, args.data_dir, visibility=not args.no_visibility
        )
    finally:
        connection.close()
    print_report(rows, args.all)


if __name__ == "__main__":
    main()
