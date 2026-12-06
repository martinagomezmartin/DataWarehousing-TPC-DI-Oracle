import argparse
import time
from pathlib import Path

from python.utils.oracle_connection import get_connection


SQL_DIRECTORY = (
    Path(__file__).resolve().parents[2] / "sql" / "transformations" / "historical"
)

# Run order of the Historical Load (from the dependencies between tables):
# (SQL file, table whose row count is printed after the step, or None)
HISTORICAL_STEPS = (
    ("00_reset.sql", None),
    ("01_sequences.sql", None),
    ("02_dim_date.sql", "DimDate"),
    ("03_dim_time.sql", "DimTime"),
    ("04_industry.sql", "Industry"),
    ("05_status_type.sql", "StatusType"),
    ("06_tax_rate.sql", "TaxRate"),
    ("07_trade_type.sql", "TradeType"),
    ("08_dim_broker.sql", "DimBroker"),
    ("09_dim_company.sql", "DimCompany"),
    ("10_dim_security.sql", "DimSecurity"),
    ("11_dim_customer.sql", "DimCustomer"),
    ("12_dim_account.sql", "DimAccount"),
    ("13_dim_trade.sql", "DimTrade"),
)

# The staging area stores numbers as text with a '.' decimal point. The session
# must read them that way, whatever the language settings of the computer.
SESSION_SETTINGS = (
    "ALTER SESSION SET NLS_NUMERIC_CHARACTERS = '.,'",
    "ALTER SESSION SET NLS_DATE_FORMAT = 'YYYY-MM-DD'",
)


def split_sql_statements(sql_text):
    """Split a SQL script on ';', ignoring '--' comments and quoted text.

    Comments are removed, and the final ';' is not kept: the Oracle driver
    runs one statement at a time, without the ';'.
    """
    statements = []
    current = []
    in_string = False
    index = 0
    while index < len(sql_text):
        char = sql_text[index]
        if in_string:
            current.append(char)
            if char == "'":
                in_string = False
        elif char == "'":
            in_string = True
            current.append(char)
        elif sql_text.startswith("--", index):
            end_of_line = sql_text.find("\n", index)
            index = len(sql_text) if end_of_line == -1 else end_of_line
            continue
        elif char == ";":
            statements.append("".join(current))
            current = []
        else:
            current.append(char)
        index += 1
    statements.append("".join(current))

    if in_string:
        raise ValueError("unterminated quoted string in SQL script")
    return [statement.strip() for statement in statements if statement.strip()]


def run_sql_file(cursor, file_path):
    """Run every statement of one SQL file. Returns the number of statements."""
    file_path = Path(file_path)
    statements = split_sql_statements(file_path.read_text(encoding="utf-8"))
    for number, statement in enumerate(statements, start=1):
        try:
            cursor.execute(statement)
        except Exception as error:
            raise RuntimeError(
                f"{file_path.name}: statement {number} failed: {error}"
            ) from error
    return len(statements)


def count_rows(cursor, table_name):
    cursor.execute(f"SELECT COUNT(*) FROM {table_name}")
    (row_count,) = cursor.fetchone()
    return row_count


def run_historical_load(connection=None, sql_directory=SQL_DIRECTORY):
    """Fill the warehouse dimensions from the Batch1 staging tables.

    Each SQL file is one step and is committed on its own. Returns, for each
    table, its row count and the duration of its step in seconds.
    """
    sql_directory = Path(sql_directory)
    missing = [
        file_name for file_name, _ in HISTORICAL_STEPS
        if not (sql_directory / file_name).is_file()
    ]
    if missing:
        raise FileNotFoundError(
            f"Missing transformation file(s) in {sql_directory}: "
            + ", ".join(missing)
        )

    owns_connection = connection is None
    if owns_connection:
        connection = get_connection()
    cursor = connection.cursor()
    results = {}
    try:
        for setting in SESSION_SETTINGS:
            cursor.execute(setting)

        load_start = time.perf_counter()
        for file_name, table_name in HISTORICAL_STEPS:
            step_start = time.perf_counter()
            try:
                run_sql_file(cursor, sql_directory / file_name)
                connection.commit()
            except Exception:
                connection.rollback()
                raise
            seconds = time.perf_counter() - step_start

            if table_name is None:
                print(f"{file_name}: done in {seconds:.1f}s")
                continue
            row_count = count_rows(cursor, table_name)
            results[table_name] = (row_count, seconds)
            print(f"{file_name} -> {table_name}: {row_count} rows in {seconds:.1f}s")

        print(f"Historical Load finished in {time.perf_counter() - load_start:.1f}s")
        return results
    finally:
        cursor.close()
        if owns_connection:
            connection.close()


def main():
    parser = argparse.ArgumentParser(
        description="Fill the warehouse dimensions from the Batch1 staging tables."
    )
    parser.add_argument(
        "--sql-directory",
        type=Path,
        default=SQL_DIRECTORY,
        help="folder of the historical transformation files",
    )
    args = parser.parse_args()
    run_historical_load(sql_directory=args.sql_directory)


if __name__ == "__main__":
    main()
