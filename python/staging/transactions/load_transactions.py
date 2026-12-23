"""
Loads the six trading files of one batch folder into their staging tables:
    Trade.txt, TradeHistory.txt, CashTransaction.txt,
    HoldingHistory.txt, WatchHistory.txt, DailyMarket.txt

How CDC is handled:
    - Batch1 (historical load): the files have NO CDC fields.
      We only fill the normal columns, so CDC_FLAG and CDC_DSN stay NULL.
    - Batch2 and Batch3 (incremental updates): each line starts with
      CDC_FLAG and CDC_DSN, so we also fill these two columns.

Usage (from the repository root):
    python -m python.staging.transactions.load_transactions data/Batch1
"""

import sys
import time
from pathlib import Path

from python.utils.oracle_connection import get_connection


# Number of rows we send to Oracle at the same time.
# Sending rows in groups is much faster than sending them one by one.
BATCH_SIZE = 10000

# The two CDC columns that are added at the start of incremental files.
CDC_COLUMNS = ["CDC_FLAG", "CDC_DSN"]

# For every source file:
#   "table"   -> the staging table to fill
#   "columns" -> the columns of the file, in the same order as in the file
#                (without CDC_FLAG and CDC_DSN)
#   "has_cdc" -> True if the file has CDC fields in Batch2 and Batch3
TRANSACTION_FILES = {
    "Trade.txt": {
        "table": "STG_TRADE",
        "columns": [
            "T_ID", "T_DTS", "T_ST_ID", "T_TT_ID", "T_IS_CASH", "T_S_SYMB",
            "T_QTY", "T_BID_PRICE", "T_CA_ID", "T_EXEC_NAME",
            "T_TRADE_PRICE", "T_CHRG", "T_COMM", "T_TAX",
        ],
        "has_cdc": True,
    },
    "TradeHistory.txt": {
        "table": "STG_TRADE_HISTORY",
        "columns": ["TH_T_ID", "TH_DTS", "TH_ST_ID"],
        "has_cdc": False,
    },
    "CashTransaction.txt": {
        "table": "STG_CASH_TRANSACTION",
        "columns": ["CT_CA_ID", "CT_DTS", "CT_AMT", "CT_NAME"],
        "has_cdc": True,
    },
    "HoldingHistory.txt": {
        "table": "STG_HOLDING_HISTORY",
        "columns": ["HH_H_T_ID", "HH_T_ID", "HH_BEFORE_QTY", "HH_AFTER_QTY"],
        "has_cdc": True,
    },
    "WatchHistory.txt": {
        "table": "STG_WATCH_HISTORY",
        "columns": ["W_C_ID", "W_S_SYMB", "W_DTS", "W_ACTION"],
        "has_cdc": True,
    },
    "DailyMarket.txt": {
        "table": "STG_DAILY_MARKET",
        "columns": ["DM_DATE", "DM_S_SYMB", "DM_CLOSE", "DM_HIGH", "DM_LOW", "DM_VOL"],
        "has_cdc": True,
    },
}


def split_line(line):
    """Turn one line of a file into a list of values.

    Example: "0|2012-07-07 00:02:34|CMPT||"  ->  ["0", "2012-07-07 00:02:34", "CMPT", None, None]
    """
    # The files use Windows line endings (\r\n), so we remove both characters.
    line = line.rstrip("\r\n")

    # The fields are separated by a vertical bar.
    values = line.split("|")

    # An empty field means NULL, so we replace "" by None.
    clean_values = []
    for value in values:
        if value == "":
            clean_values.append(None)
        else:
            clean_values.append(value)
    return clean_values


def build_insert_sql(table, columns):
    """Build an INSERT statement like:
    INSERT INTO STG_TRADE (T_ID, T_DTS) VALUES (:1, :2)
    """
    column_list = ", ".join(columns)

    placeholders = []
    for number in range(1, len(columns) + 1):
        placeholders.append(":" + str(number))
    placeholder_list = ", ".join(placeholders)

    return "INSERT INTO " + table + " (" + column_list + ") VALUES (" + placeholder_list + ")"


def load_file(connection, file_path, file_info, is_historical):
    """Load one source file into its staging table. Returns the number of rows loaded."""
    table = file_info["table"]

    # Which columns are in this file?
    # Batch1 files never have CDC fields. Batch2/3 files have them if has_cdc is True.
    if file_info["has_cdc"] and not is_historical:
        columns = CDC_COLUMNS + file_info["columns"]
    else:
        columns = file_info["columns"]

    insert_sql = build_insert_sql(table, columns)
    with connection.cursor() as cursor:

        # The staging table only keeps the batch we are loading now,
        # so we empty it first.
        cursor.execute("DELETE FROM " + table)

        rows_to_send = []
        total_rows = 0
        line_number = 0

        with open(file_path, "r", encoding="utf-8") as source_file:
            for line in source_file:
                line_number = line_number + 1
                values = split_line(line)

                # Check that the line has the right number of fields.
                if len(values) != len(columns):
                    raise ValueError(
                        str(file_path) + " line " + str(line_number) + ": expected "
                        + str(len(columns)) + " fields, got " + str(len(values))
                    )

                rows_to_send.append(values)

                # When we have enough rows, we send them to Oracle.
                if len(rows_to_send) == BATCH_SIZE:
                    cursor.executemany(insert_sql, rows_to_send)
                    total_rows = total_rows + len(rows_to_send)
                    rows_to_send = []

        # Send the last rows (less than BATCH_SIZE).
        if len(rows_to_send) > 0:
            cursor.executemany(insert_sql, rows_to_send)
            total_rows = total_rows + len(rows_to_send)

    return total_rows


def count_rows_in_table(connection, table):
    """Return the number of rows in a table."""
    cursor = connection.cursor()
    cursor.execute("SELECT COUNT(*) FROM " + table)
    result = cursor.fetchone()
    cursor.close()
    return result[0]


def trading_files(batch_folder):
    folder = Path(batch_folder)
    if folder.name not in ("Batch1", "Batch2", "Batch3"):
        raise ValueError(f"Unknown batch: {folder}")
    files = [(folder / name, info) for name, info in TRANSACTION_FILES.items()
             if folder.name == "Batch1" or name != "TradeHistory.txt"]
    for path, _ in files:
        if not path.is_file():
            raise FileNotFoundError(path)
    return files


def load_transactions(batch_folder, connection=None):
    """Commit only when running standalone. The caller owns a supplied connection."""
    files = trading_files(batch_folder)
    historical = Path(batch_folder).name == "Batch1"
    owns = connection is None
    if owns:
        connection = get_connection()
    counts = {}
    try:
        for path, info in files:
            start = time.perf_counter()
            n = load_file(connection, path, info, historical)
            table = info["table"]
            actual = count_rows_in_table(connection, table)
            if actual != n:
                raise RuntimeError(f"{table}: expected {n}, found {actual}")
            counts[table] = n
            print(f"{table}: {n} rows in {time.perf_counter()-start:.1f}s OK")
        if owns:
            connection.commit()
        return counts
    except Exception:
        if owns:
            connection.rollback()
        raise
    finally:
        if owns:
            connection.close()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m python.staging.transactions.load_transactions data/Batch1")
    load_transactions(sys.argv[1])
