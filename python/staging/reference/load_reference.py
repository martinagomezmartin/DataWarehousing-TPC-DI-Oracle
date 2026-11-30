import argparse
import csv
from pathlib import Path

from python.utils.oracle_connection import get_connection


REFERENCE_TABLES = {
    "Date": (
        "STG_DATE",
        (
            "SK_DATEID", "DATEVALUE", "DATEDESC", "CALENDARYEARID",
            "CALENDARYEARDESC", "CALENDARQTRID", "CALENDARQTRDESC",
            "CALENDARMONTHID", "CALENDARMONTHDESC", "CALENDARWEEKID",
            "CALENDARWEEKDESC", "DAYOFWEEKNUM", "DAYOFWEEKDESC",
            "FISCALYEARID", "FISCALYEARDESC", "FISCALQTRID",
            "FISCALQTRDESC", "HOLIDAYFLAG",
        ),
    ),
    "Time": (
        "STG_TIME",
        (
            "SK_TIMEID", "TIMEVALUE", "HOURID", "HOURDESC", "MINUTEID",
            "MINUTEDESC", "SECONDID", "SECONDDESC", "MARKETHOURSFLAG",
            "OFFICEHOURSFLAG",
        ),
    ),
    "Industry": ("STG_INDUSTRY", ("IN_ID", "IN_NAME", "IN_SC_ID")),
    "StatusType": ("STG_STATUS_TYPE", ("ST_ID", "ST_NAME")),
    "TaxRate": ("STG_TAX_RATE", ("TX_ID", "TX_NAME", "TX_RATE")),
    "TradeType": (
        "STG_TRADE_TYPE",
        ("TT_ID", "TT_NAME", "TT_IS_SELL", "TT_IS_MRKT"),
    ),
}


def parse_reference_file(file_path, expected_fields):
    """Yield pipe-delimited source fields, preserving non-empty values verbatim."""
    with open(file_path, "r", encoding="utf-8", newline="") as source_file:
        reader = csv.reader(source_file, delimiter="|")
        for line_number, row in enumerate(reader, start=1):
            if len(row) != expected_fields:
                raise ValueError(
                    f"{file_path}:{line_number}: expected {expected_fields} "
                    f"fields, got {len(row)}"
                )
            yield tuple(None if value == "" else value for value in row)


def load_reference_file(file_path, reference_name, connection=None):
    if reference_name not in REFERENCE_TABLES:
        raise ValueError(f"Unknown reference dataset: {reference_name}")

    table_name, source_columns = REFERENCE_TABLES[reference_name]
    insert_columns = source_columns
    placeholders = ", ".join(f":{index}" for index in range(1, len(insert_columns) + 1))
    insert_sql = (
        f"INSERT INTO {table_name} ({', '.join(insert_columns)}) "
        f"VALUES ({placeholders})"
    )
    expected_fields = len(source_columns)
    records = list(parse_reference_file(file_path, expected_fields))

    owns_connection = connection is None
    if owns_connection:
        connection = get_connection()
    cursor = connection.cursor()
    try:
        if records:
            cursor.executemany(insert_sql, records)
        connection.commit()
        print(f"Successfully loaded {len(records)} {reference_name} records.")
        return len(records)
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        if owns_connection:
            connection.close()


def load_reference_data(batch_directory, connection=None):
    """Load all reference files from a batch directory in one transaction."""
    batch_directory = Path(batch_directory)
    owns_connection = connection is None
    if owns_connection:
        connection = get_connection()
    cursor = connection.cursor()
    loaded_counts = {}
    try:
        for reference_name, (table_name, source_columns) in REFERENCE_TABLES.items():
            file_path = batch_directory / f"{reference_name}.txt"
            insert_columns = source_columns
            placeholders = ", ".join(
                f":{index}" for index in range(1, len(insert_columns) + 1)
            )
            insert_sql = (
                f"INSERT INTO {table_name} ({', '.join(insert_columns)}) "
                f"VALUES ({placeholders})"
            )
            records = list(
                parse_reference_file(file_path, len(source_columns))
            )
            if records:
                cursor.executemany(insert_sql, records)
            loaded_counts[reference_name] = len(records)

        connection.commit()
        return loaded_counts
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        if owns_connection:
            connection.close()


def load_date(file_path, connection=None):
    """Retain the original Date-specific entry point."""
    return load_reference_file(file_path, "Date", connection)


def main():
    parser = argparse.ArgumentParser(description="Load reference data into Oracle.")
    parser.add_argument("batch_directory", type=Path)
    args = parser.parse_args()
    print(load_reference_data(args.batch_directory))


if __name__ == "__main__":
    main()