"""Load one batch directory of the Staging Area into the STG_ tables.

    python3 -m python.staging.main data/Batch1

The batch number comes from the directory name (Clause 4.3.5.4): Batch1 is
the Historical Load, Batch2 and Batch3 are the Incremental Updates. Every file
the batch needs is checked before anything is loaded. Each file is then
loaded and committed on its own (see stage_rows), and finally the staged
batch is checked (inspect_staging). Only the checks, reading nothing but the
staging tables:

    python3 -m python.staging.main data/Batch2 --check-only
"""

import argparse
import re
import time
from pathlib import Path

from python.staging.customer.parse_customer_mgmt import (
    CUSTOMER_MGMT_COLUMNS,
    parse_customer_mgmt_file,
)
from python.staging.finwire.load_finwire import (
    FINWIRE_TABLES,
    finwire_files,
    load_finwire_directory,
)
from python.staging.load_delimited import INSERT_BATCH_SIZE, load_source, stage_rows
from python.staging.sources import DELIMITED_SOURCES
from python.utils.oracle_connection import get_connection
from python.utils.statistics import gather_table_stats


CUSTOMER_MGMT_FILE = "CustomerMgmt.xml"
CUSTOMER_MGMT_TABLE = "STG_CUSTOMER_MGMT"

# Key columns that must never be NULL once a batch is staged.
KEY_COLUMNS = (
    ("STG_TRADE", "T_ID"),
    ("STG_TRADE_HISTORY", "TH_T_ID"),
    ("STG_BATCH_DATE", "BATCHDATE"),
)


def batch_id_of(batch_directory):
    """1 for .../Batch1, 2 for .../Batch2, and so on."""
    match = re.fullmatch(r"Batch(\d+)", Path(batch_directory).name)
    if not match:
        raise ValueError(
            f"{batch_directory}: the batch directory must be named Batch1, Batch2, ..."
        )
    return int(match.group(1))


def missing_files(batch_directory, incremental):
    batch_directory = Path(batch_directory)
    missing = [
        source.file_name
        for source in DELIMITED_SOURCES
        if source.used_in(incremental)
        and not (batch_directory / source.file_name).is_file()
    ]
    if not incremental:
        if not (batch_directory / CUSTOMER_MGMT_FILE).is_file():
            missing.append(CUSTOMER_MGMT_FILE)
        if not finwire_files(batch_directory):
            missing.append("FINWIREyyyyQq")
    return missing


def stage_batch(batch_directory, connection=None, batch_size=INSERT_BATCH_SIZE,
                check=True):
    """Load every source file of one batch, then check the staged tables.

    Returns the row count per file.
    """
    batch_directory = Path(batch_directory)
    incremental = batch_id_of(batch_directory) > 1
    missing = missing_files(batch_directory, incremental)
    if missing:
        raise FileNotFoundError(
            f"Missing source file(s) in {batch_directory}: " + ", ".join(missing)
        )

    owns_connection = connection is None
    if owns_connection:
        connection = get_connection()
    counts = {}
    try:
        for source in DELIMITED_SOURCES:
            if not source.used_in(incremental):
                continue
            start = time.perf_counter()
            counts[source.file_name] = load_source(
                connection, batch_directory, source, incremental, batch_size
            )
            _report(source.file_name, source.table, counts[source.file_name], start)

        if not incremental:
            start = time.perf_counter()
            counts[CUSTOMER_MGMT_FILE] = stage_rows(
                connection,
                CUSTOMER_MGMT_TABLE,
                CUSTOMER_MGMT_COLUMNS,
                parse_customer_mgmt_file(batch_directory / CUSTOMER_MGMT_FILE),
                batch_size,
            )
            _report(CUSTOMER_MGMT_FILE, CUSTOMER_MGMT_TABLE,
                    counts[CUSTOMER_MGMT_FILE], start)

            start = time.perf_counter()
            per_file = load_finwire_directory(batch_directory, connection)
            cursor = connection.cursor()
            try:
                for table_name in FINWIRE_TABLES:
                    gather_table_stats(cursor, table_name)
            finally:
                cursor.close()
            counts["FINWIRE"] = sum(
                sum(by_type.values()) for by_type in per_file.values()
            )
            _report(f"FINWIRE ({len(per_file)} files)", "STG_FINWIRE_*",
                    counts["FINWIRE"], start)

        if check:
            inspect_staging(connection, incremental)
        return counts
    finally:
        if owns_connection:
            connection.close()


def staged_tables(incremental):
    """The staging tables a historical or incremental batch fills."""
    tables = [s.table for s in DELIMITED_SOURCES if s.used_in(incremental)]
    if not incremental:
        tables += [CUSTOMER_MGMT_TABLE, *FINWIRE_TABLES]
    return tables


def inspect_staging(connection, incremental):
    """Read-only checks of the staged batch. Returns the row count per table.

    Each table's count was already compared with the rows read from its file
    (stage_rows). These checks look at the batch as a whole:
      * Batch1 files have no CDC fields, so their CDC columns must be NULL;
      * the FINWIRE raw records are all parsed: RAW = CMP + SEC + FIN;
      * no NULL key in KEY_COLUMNS, and exactly one batch date.
    All problems are reported together.
    """
    counts = {}
    errors = []
    cursor = connection.cursor()
    try:
        def count(table, where=""):
            cursor.execute(f"SELECT COUNT(*) FROM {table}{where}")
            return cursor.fetchone()[0]

        for table in staged_tables(incremental):
            counts[table] = count(table)
            print(f"  {table:26} {counts[table]:12,d}")

        if not incremental:
            for source in DELIMITED_SOURCES:
                if source.cdc and source.historical and count(
                    source.table, " WHERE CDC_FLAG IS NOT NULL OR CDC_DSN IS NOT NULL"
                ):
                    errors.append(f"{source.table}: CDC values in a Batch1 table")
            raw_table, *parsed_tables = FINWIRE_TABLES
            parsed = sum(counts[table] for table in parsed_tables)
            if counts[raw_table] != parsed:
                errors.append(
                    f"{raw_table}: {counts[raw_table]} raw records, "
                    f"{parsed} parsed (CMP + SEC + FIN)"
                )

        for table, column in KEY_COLUMNS:
            if table in counts and count(table, f" WHERE {column} IS NULL"):
                errors.append(f"{table}: NULL {column}")
        if counts.get("STG_BATCH_DATE") != 1:
            errors.append(
                f"STG_BATCH_DATE: expected 1 row, found {counts.get('STG_BATCH_DATE')}"
            )
    finally:
        cursor.close()

    if errors:
        raise RuntimeError("Staging checks failed:\n  " + "\n  ".join(errors))
    print("  Staging checks OK")
    return counts


def _report(file_name, table, rows, start):
    print(f"  {file_name} -> {table}: {rows} rows in "
          f"{time.perf_counter() - start:.1f}s")


def main():
    parser = argparse.ArgumentParser(
        description="Load one batch directory into the staging tables."
    )
    parser.add_argument("batch_directory", type=Path)
    parser.add_argument(
        "--check-only", action="store_true",
        help="only check the staged tables (read-only), without loading",
    )
    args = parser.parse_args()
    if args.check_only:
        incremental = batch_id_of(args.batch_directory) > 1
        connection = get_connection()
        try:
            inspect_staging(connection, incremental)
        finally:
            connection.close()
        return
    stage_batch(args.batch_directory)


if __name__ == "__main__":
    main()
