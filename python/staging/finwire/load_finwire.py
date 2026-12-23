import argparse
from pathlib import Path

from python.staging.finwire.parse_finwire import (
    FINWIRE_LAYOUTS,
    parse_finwire_file,
)
from python.utils.oracle_connection import get_connection


INSERT_BATCH_SIZE = 1000
RAW_COLUMNS = ("SOURCE_FILE", "RECORD_TYPE", "RAW_RECORD")
FINWIRE_TABLES = ("STG_FINWIRE_RAW",) + tuple(
    f"STG_FINWIRE_{record_type}" for record_type in FINWIRE_LAYOUTS
)


def _insert_sql(table_name, columns):
    placeholders = ", ".join(f":{index}" for index in range(1, len(columns) + 1))
    return (
        f"INSERT INTO {table_name} ({', '.join(columns)}) "
        f"VALUES ({placeholders})"
    )


def load_finwire(file_path, connection=None, batch_size=INSERT_BATCH_SIZE):
    """Load one FINWIRE file into raw and record-specific staging tables."""
    if batch_size < 1:
        raise ValueError("batch_size must be greater than zero")

    file_path = Path(file_path)
    owns_connection = connection is None
    if owns_connection:
        connection = get_connection()
    cursor = connection.cursor()
    raw_sql = _insert_sql("STG_FINWIRE_RAW", RAW_COLUMNS)
    record_sql = {
        record_type: _insert_sql(
            f"STG_FINWIRE_{record_type}",
            tuple(field for field, _ in fields),
        )
        for record_type, (fields, _) in FINWIRE_LAYOUTS.items()
    }

    raw_records = []
    records_by_type = {record_type: [] for record_type in FINWIRE_LAYOUTS}
    loaded_counts = {record_type: 0 for record_type in FINWIRE_LAYOUTS}
    source_count = 0
    raw_loaded_count = 0

    def flush_batch():
        nonlocal raw_loaded_count
        if raw_records:
            batch_count = len(raw_records)
            cursor.executemany(raw_sql, raw_records)
            raw_loaded_count += batch_count
            raw_records.clear()
        for record_type, records in records_by_type.items():
            if records:
                cursor.executemany(record_sql[record_type], records)
                loaded_counts[record_type] += len(records)
                records.clear()

    try:
        for record_type, values, raw_record in parse_finwire_file(file_path):
            source_count += 1
            records_by_type[record_type].append(values)
            raw_records.append((file_path.name, record_type, raw_record))
            if len(raw_records) >= batch_size:
                flush_batch()

        flush_batch()
        total_loaded = sum(loaded_counts.values())
        if total_loaded != source_count or raw_loaded_count != source_count:
            raise RuntimeError(
                f"FINWIRE row-count validation failed for {file_path}: "
                f"parsed {source_count}, staged {total_loaded} parsed and "
                f"{raw_loaded_count} raw records"
            )
        connection.commit()
        print(
            f"Loaded {total_loaded} FINWIRE records from {file_path.name}: "
            + ", ".join(
                f"{record_type}={count}"
                for record_type, count in loaded_counts.items()
            )
        )
        return loaded_counts
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        if owns_connection:
            connection.close()


def finwire_files(batch_directory):
    """The quarterly FINWIRE files of a batch directory, in filename order."""
    return sorted(
        path
        for path in Path(batch_directory).glob("FINWIRE*")
        if path.is_file() and not path.name.endswith("_audit.csv")
    )


def load_finwire_directory(batch_directory, connection=None):
    """Replace the FINWIRE staging tables with all quarterly files of a batch.

    The tables are emptied first, so a rerun does not duplicate rows. The
    files are then loaded in filename order (year and quarter), each in its
    own transaction.
    """
    batch_directory = Path(batch_directory)
    files = finwire_files(batch_directory)
    if not files:
        raise FileNotFoundError(f"No FINWIRE quarterly files in {batch_directory}")

    owns_connection = connection is None
    if owns_connection:
        connection = get_connection()
    try:
        cursor = connection.cursor()
        try:
            for table_name in FINWIRE_TABLES:
                cursor.execute(f"TRUNCATE TABLE {table_name}")
        finally:
            cursor.close()
        return {
            file_path.name: load_finwire(file_path, connection=connection)
            for file_path in files
        }
    finally:
        if owns_connection:
            connection.close()


def main():
    parser = argparse.ArgumentParser(description="Load FINWIRE files into Oracle.")
    parser.add_argument("batch_directory", type=Path)
    args = parser.parse_args()
    load_finwire_directory(args.batch_directory)


if __name__ == "__main__":
    main()