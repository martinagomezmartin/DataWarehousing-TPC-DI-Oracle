"""Automated Audit phase (Clause 7.2.6).

    python3 -m python.validation.audit                 # data/ as Staging Area
    python3 -m python.validation.audit --data-dir PATH --all

The phase: a final run of data visibility query 1 (Clause 7.2.6.5), loading
every *_audit.csv file into "AUDIT" (Clause 7.2.6.2), then the audit query
(Appendix A). A valid run reports OK for every test (Clause 7.2.6.7).

The audit files are in the Staging Area: Generator_audit.csv and
Batch<N>_audit.csv beside the batch folders, and one per FINWIRE file and
per data file inside the batch folders.
"""

import argparse
import csv
import datetime
from decimal import Decimal
from pathlib import Path

from python.staging.load_delimited import stage_rows
from python.validation.tpc_queries import run_audit_query, run_visibility_query


DEFAULT_DATA_DIRECTORY = Path(__file__).resolve().parents[2] / "data"

AUDIT_TABLE = '"AUDIT"'
AUDIT_COLUMNS = ("DataSet", "BatchID", '"DATE"', "Attribute", "Value", "DValue")
AUDIT_HEADER = ["DataSet", "BatchID", "Date", "Attribute", "Value", "DValue"]


def audit_files(data_directory):
    data_directory = Path(data_directory)
    return sorted(data_directory.glob("*_audit.csv")) + sorted(
        data_directory.glob("Batch*/*_audit.csv")
    )


def _optional(text, convert):
    text = text.strip()
    return convert(text) if text else None


def parse_audit_file(path):
    """Typed rows of one audit file. The first row holds the field names (skipped)."""
    with open(path, newline="", encoding="utf-8") as handle:
        reader = csv.reader(handle)
        header = [name.strip() for name in next(reader, [])]
        if header != AUDIT_HEADER:
            raise ValueError(f"{path}: unexpected header {header}")
        rows = []
        for line_number, fields in enumerate(reader, start=2):
            if not fields:
                continue
            if len(fields) != len(AUDIT_HEADER):
                raise ValueError(
                    f"{path}:{line_number}: {len(fields)} fields, expected {len(AUDIT_HEADER)}"
                )
            data_set, batch_id, date, attribute, value, dvalue = fields
            rows.append((
                data_set.strip(),
                _optional(batch_id, int),
                _optional(date, datetime.date.fromisoformat),
                attribute.strip(),
                _optional(value, int),
                _optional(dvalue, Decimal),
            ))
        return rows


def load_audit_table(connection, data_directory):
    """Replace the content of "AUDIT" with every audit file. Returns the row count."""
    files = audit_files(data_directory)
    if not files:
        raise FileNotFoundError(f"No *_audit.csv files in {data_directory}")
    rows = [row for path in files for row in parse_audit_file(path)]
    return stage_rows(connection, AUDIT_TABLE, AUDIT_COLUMNS, rows)


def run_automated_audit(connection, data_directory, visibility=True):
    """The Automated Audit phase. Returns the audit query's rows."""
    if visibility:
        run_visibility_query(connection, 1)
    load_audit_table(connection, data_directory)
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
