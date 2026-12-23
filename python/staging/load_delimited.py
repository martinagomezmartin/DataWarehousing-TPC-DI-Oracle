"""Load rows into a staging table, and parse the TXT and CSV source files.

Staging rules (Tasks.md): values stay text and are kept verbatim, an empty
field becomes NULL, and no business rule is applied.
"""

import csv
from pathlib import Path

from python.utils.statistics import gather_table_stats


INSERT_BATCH_SIZE = 10000


def parse_delimited_file(file_path, delimiter, expected_fields):
    """Yield the fields of each line, with empty fields as None.

    The csv module also unquotes CSV values such as "Toys ""R"" Us".
    """
    with open(file_path, "r", encoding="utf-8", newline="") as source_file:
        reader = csv.reader(source_file, delimiter=delimiter)
        for line_number, row in enumerate(reader, start=1):
            if len(row) != expected_fields:
                raise ValueError(
                    f"{file_path}:{line_number}: expected {expected_fields} "
                    f"fields, got {len(row)}"
                )
            yield tuple(None if value == "" else value for value in row)


def insert_sql(table, columns):
    placeholders = ", ".join(f":{index}" for index in range(1, len(columns) + 1))
    return f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})"


def stage_rows(connection, table, columns, rows, batch_size=INSERT_BATCH_SIZE):
    """Replace the content of a staging table with rows. Returns the row count.

    The table only keeps the batch being loaded, so it is truncated first.
    TRUNCATE is much faster than DELETE on the large tables, but Oracle commits
    it at once: if the load fails, the table is left empty and must be reloaded.
    The rows sent are compared with the rows counted in the table, then the
    table's optimizer statistics are gathered for the transformations.
    """
    if batch_size < 1:
        raise ValueError("batch_size must be greater than zero")
    statement = insert_sql(table, columns)
    cursor = connection.cursor()
    try:
        cursor.execute(f"TRUNCATE TABLE {table}")
        sent = 0
        pending = []
        for row in rows:
            pending.append(row)
            if len(pending) == batch_size:
                cursor.executemany(statement, pending)
                sent += len(pending)
                pending = []
        if pending:
            cursor.executemany(statement, pending)
            sent += len(pending)

        cursor.execute(f"SELECT COUNT(*) FROM {table}")
        (counted,) = cursor.fetchone()
        if counted != sent:
            raise RuntimeError(
                f"{table}: row-count check failed: sent {sent} rows, "
                f"{counted} in the table"
            )
        connection.commit()
        gather_table_stats(cursor, table)
        return sent
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()


def load_source(connection, batch_directory, source, incremental,
                batch_size=INSERT_BATCH_SIZE):
    """Load one delimited source file (see sources.py) into its staging table."""
    columns = source.columns_for(incremental)
    rows = parse_delimited_file(
        Path(batch_directory) / source.file_name, source.delimiter, len(columns)
    )
    return stage_rows(connection, source.table, columns, rows, batch_size)
