import argparse
import csv
from pathlib import Path

from python.staging.customer.parse_customer_mgmt import (
    CUSTOMER_MGMT_COLUMNS,
    parse_customer_mgmt_file,
)
from python.utils.oracle_connection import get_connection


INSERT_BATCH_SIZE = 1000

CUSTOMER_PHONE_COLUMNS = tuple(
    f"C_{part}_{number}"
    for number in (1, 2, 3)
    for part in ("CTRY", "AREA", "LOCAL", "EXT")
)

# Source name: (staging table, file name, delimiter, source columns)
CUSTOMER_TABLES = {
    "Customer": (
        "STG_CUSTOMER",
        "Customer.txt",
        "|",
        (
            "CDC_FLAG", "CDC_DSN", "C_ID", "C_TAX_ID", "C_ST_ID",
            "C_L_NAME", "C_F_NAME", "C_M_NAME", "C_GNDR", "C_TIER",
            "C_DOB", "C_ADLINE1", "C_ADLINE2", "C_ZIPCODE", "C_CITY",
            "C_STATE_PROV", "C_CTRY", *CUSTOMER_PHONE_COLUMNS,
            "C_EMAIL_1", "C_EMAIL_2", "C_LCL_TX_ID", "C_NAT_TX_ID",
        ),
    ),
    "Account": (
        "STG_ACCOUNT",
        "Account.txt",
        "|",
        (
            "CDC_FLAG", "CDC_DSN", "CA_ID", "CA_B_ID", "CA_C_ID",
            "CA_NAME", "CA_TAX_ST", "CA_ST_ID",
        ),
    ),
    "HR": (
        "STG_HR",
        "HR.csv",
        ",",
        (
            "EMPLOYEEID", "MANAGERID", "EMPLOYEEFIRSTNAME",
            "EMPLOYEELASTNAME", "EMPLOYEEMI", "EMPLOYEEJOBCODE",
            "EMPLOYEEBRANCH", "EMPLOYEEOFFICE", "EMPLOYEEPHONE",
        ),
    ),
    "Prospect": (
        "STG_PROSPECT",
        "Prospect.csv",
        ",",
        (
            "AGENCYID", "LASTNAME", "FIRSTNAME", "MIDDLEINITIAL", "GENDER",
            "ADDRESSLINE1", "ADDRESSLINE2", "POSTALCODE", "CITY", "STATE",
            "COUNTRY", "PHONE", "INCOME", "NUMBERCARS", "NUMBERCHILDREN",
            "MARITALSTATUS", "AGE", "CREDITRATING", "OWNORRENTFLAG",
            "EMPLOYER", "NUMBERCREDITCARDS", "NETWORTH",
        ),
    ),
    "BatchDate": ("STG_BATCH_DATE", "BatchDate.txt", "|", ("BATCHDATE",)),
}

CUSTOMER_MGMT_TABLE = "STG_CUSTOMER_MGMT"
CUSTOMER_MGMT_FILE = "CustomerMgmt.xml"

# Batch1 is the Historical Load (CustomerMgmt.xml); Batch2+ are incremental.
HISTORICAL_SOURCES = ("CustomerMgmt", "HR", "Prospect", "BatchDate")
INCREMENTAL_SOURCES = ("Customer", "Account", "Prospect", "BatchDate")


def _insert_sql(table_name, columns):
    placeholders = ", ".join(f":{index}" for index in range(1, len(columns) + 1))
    return (
        f"INSERT INTO {table_name} ({', '.join(columns)}) "
        f"VALUES ({placeholders})"
    )


def parse_delimited_file(file_path, delimiter, expected_fields):
    """Yield delimited source fields, preserving non-empty values verbatim."""
    with open(file_path, "r", encoding="utf-8", newline="") as source_file:
        reader = csv.reader(source_file, delimiter=delimiter)
        for line_number, row in enumerate(reader, start=1):
            if len(row) != expected_fields:
                raise ValueError(
                    f"{file_path}:{line_number}: expected {expected_fields} "
                    f"fields, got {len(row)}"
                )
            yield tuple(None if value == "" else value for value in row)


def _source_definition(source_name):
    if source_name == "CustomerMgmt":
        return CUSTOMER_MGMT_TABLE, CUSTOMER_MGMT_FILE, CUSTOMER_MGMT_COLUMNS
    if source_name not in CUSTOMER_TABLES:
        raise ValueError(f"Unknown customer dataset: {source_name}")
    table_name, file_name, _, columns = CUSTOMER_TABLES[source_name]
    return table_name, file_name, columns


def _parse_source(file_path, source_name):
    if source_name == "CustomerMgmt":
        return parse_customer_mgmt_file(file_path)
    _, _, delimiter, columns = CUSTOMER_TABLES[source_name]
    return parse_delimited_file(file_path, delimiter, len(columns))


def _stage_source(cursor, file_path, source_name, batch_size):
    """Insert one source file in batches and check the staged row count."""
    table_name, _, columns = _source_definition(source_name)
    insert_sql = _insert_sql(table_name, columns)

    # The staging table only keeps the batch being loaded. DELETE (not
    # TRUNCATE, which commits immediately in Oracle) keeps the whole batch
    # in one transaction, so a failure restores the previous content.
    cursor.execute(f"DELETE FROM {table_name}")

    records = []
    source_count = 0
    loaded_count = 0

    for record in _parse_source(file_path, source_name):
        source_count += 1
        records.append(record)
        if len(records) >= batch_size:
            cursor.executemany(insert_sql, records)
            loaded_count += len(records)
            records.clear()
    if records:
        cursor.executemany(insert_sql, records)
        loaded_count += len(records)

    cursor.execute(f"SELECT COUNT(*) FROM {table_name}")
    (table_count,) = cursor.fetchone()
    if not source_count == loaded_count == table_count:
        raise RuntimeError(
            f"{source_name} row-count validation failed for {file_path}: "
            f"parsed {source_count}, sent {loaded_count}, "
            f"{table_count} rows in {table_name}"
        )
    return loaded_count


def load_customer_file(
    file_path, source_name, connection=None, batch_size=INSERT_BATCH_SIZE
):
    """Load one customer/account source file in its own transaction."""
    if batch_size < 1:
        raise ValueError("batch_size must be greater than zero")
    _source_definition(source_name)

    owns_connection = connection is None
    if owns_connection:
        connection = get_connection()
    cursor = connection.cursor()
    try:
        loaded_count = _stage_source(cursor, file_path, source_name, batch_size)
        connection.commit()
        print(f"Successfully loaded {loaded_count} {source_name} records.")
        return loaded_count
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        if owns_connection:
            connection.close()


def load_customer_data(
    batch_directory, connection=None, batch_size=INSERT_BATCH_SIZE
):
    """Load all customer/account files of a batch directory in one transaction."""
    if batch_size < 1:
        raise ValueError("batch_size must be greater than zero")
    batch_directory = Path(batch_directory)
    is_historical = (batch_directory / CUSTOMER_MGMT_FILE).is_file()
    source_names = HISTORICAL_SOURCES if is_historical else INCREMENTAL_SOURCES

    missing = [
        _source_definition(name)[1]
        for name in source_names
        if not (batch_directory / _source_definition(name)[1]).is_file()
    ]
    if missing:
        raise FileNotFoundError(
            f"Missing customer source file(s) in {batch_directory}: "
            + ", ".join(missing)
        )

    owns_connection = connection is None
    if owns_connection:
        connection = get_connection()
    cursor = connection.cursor()
    loaded_counts = {}
    try:
        for source_name in source_names:
            file_path = batch_directory / _source_definition(source_name)[1]
            loaded_counts[source_name] = _stage_source(
                cursor, file_path, source_name, batch_size
            )

        connection.commit()
        return loaded_counts
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        if owns_connection:
            connection.close()


def main():
    parser = argparse.ArgumentParser(
        description="Load customer and account data into Oracle."
    )
    parser.add_argument("batch_directory", type=Path)
    args = parser.parse_args()
    print(load_customer_data(args.batch_directory))


if __name__ == "__main__":
    main()
