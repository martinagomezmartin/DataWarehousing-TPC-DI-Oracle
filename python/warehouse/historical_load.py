"""Historical Load transformations: SQL files run as steps with dependencies.

Each step is one SQL file of sql/transformations/historical/, run and
committed on its own. A step declares the steps it must run after (Clause
4.3.3: a table is loaded after the tables it reads). With one worker the
steps run in list order; with more, independent steps run at the same time,
each worker in its own database session.

    python3 -m python.warehouse.historical_load              # one at a time
    python3 -m python.warehouse.historical_load --workers 2  # in parallel
"""

import argparse
import queue
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass
from pathlib import Path

from python.utils.oracle_connection import get_connection
from python.utils.statistics import gather_table_stats


SQL_DIRECTORY = (
    Path(__file__).resolve().parents[2] / "sql" / "transformations" / "historical"
)


@dataclass(frozen=True)
class Step:
    file_name: str
    table: str = None  # table whose row count is reported, or None
    after: tuple = ()  # file names of the steps that must be done first


RESET = "00_reset.sql"
SEQUENCES = "01_sequences.sql"

HISTORICAL_STEPS = (
    Step(RESET),
    Step(SEQUENCES, after=(RESET,)),
    # Reference tables: no dependencies.
    Step("02_dim_date.sql", "DimDate", after=(RESET,)),
    Step("03_dim_time.sql", "DimTime", after=(RESET,)),
    Step("04_industry.sql", "Industry", after=(RESET,)),
    Step("05_status_type.sql", "StatusType", after=(RESET,)),
    Step("06_tax_rate.sql", "TaxRate", after=(RESET,)),
    Step("07_trade_type.sql", "TradeType", after=(RESET,)),
    # Dimensions.
    Step("08_dim_broker.sql", "DimBroker",
         after=(SEQUENCES, "02_dim_date.sql")),
    Step("09_dim_company.sql", "DimCompany",
         after=(SEQUENCES, "04_industry.sql", "05_status_type.sql")),
    Step("10_dim_security.sql", "DimSecurity",
         after=("09_dim_company.sql", "05_status_type.sql")),
    Step("11_dim_customer.sql", "DimCustomer",
         after=(SEQUENCES, "06_tax_rate.sql")),
    Step("12_dim_account.sql", "DimAccount",
         after=("08_dim_broker.sql", "11_dim_customer.sql")),
    Step("13_dim_trade.sql", "DimTrade",
         after=("02_dim_date.sql", "03_dim_time.sql", "05_status_type.sql",
                "07_trade_type.sql", "10_dim_security.sql", "12_dim_account.sql")),
    # Financial and Prospect.
    Step("14_financial.sql", "Financial", after=("09_dim_company.sql",)),
    Step("15_prospect.sql", "Prospect",
         after=("02_dim_date.sql", "11_dim_customer.sql")),
    # Facts.
    Step("16_fact_cash_balances.sql", "FactCashBalances",
         after=("02_dim_date.sql", "12_dim_account.sql")),
    Step("17_fact_holdings.sql", "FactHoldings", after=("13_dim_trade.sql",)),
    Step("18_fact_watches.sql", "FactWatches",
         after=("02_dim_date.sql", "10_dim_security.sql", "11_dim_customer.sql")),
    Step("19_fact_market_history.sql", "FactMarketHistory",
         after=("02_dim_date.sql", "10_dim_security.sql", "14_financial.sql")),
)


def validate_steps(steps):
    """Each step name is unique and only depends on steps listed before it.

    The list order is then a valid order to run the steps one at a time, and
    the dependencies cannot form a cycle.
    """
    seen = set()
    for step in steps:
        if step.file_name in seen:
            raise ValueError(f"Step {step.file_name} is listed twice")
        unknown = [name for name in step.after if name not in seen]
        if unknown:
            raise ValueError(
                f"Step {step.file_name} depends on {', '.join(unknown)}, "
                "which is not listed before it"
            )
        seen.add(step.file_name)


# The staging area stores numbers as text with a '.' decimal point. The session
# must read them that way, whatever the language settings of the computer.
SESSION_SETTINGS = (
    "ALTER SESSION SET NLS_NUMERIC_CHARACTERS = '.,'",
    "ALTER SESSION SET NLS_DATE_FORMAT = 'YYYY-MM-DD'",
)


def split_sql_statements(sql_text):
    """Split a SQL script on ';', ignoring comments and quoted text.

    '--' and '/* */' comments are removed (optimizer hints '/*+ */' are
    kept), and the final ';' is not kept: the Oracle driver runs one
    statement at a time, without the ';'. PL/SQL blocks are not supported.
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
        elif sql_text.startswith("/*", index):
            end_of_comment = sql_text.find("*/", index + 2)
            if end_of_comment == -1:
                raise ValueError("unterminated /* comment in SQL script")
            if sql_text.startswith("/*+", index):
                current.append(sql_text[index:end_of_comment + 2])
            else:
                current.append(" ")
            index = end_of_comment + 2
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


def _check_files(steps, sql_directory):
    missing = [
        step.file_name for step in steps
        if not (sql_directory / step.file_name).is_file()
    ]
    if missing:
        raise FileNotFoundError(
            f"Missing transformation file(s) in {sql_directory}: "
            + ", ".join(missing)
        )


def _apply_session_settings(connection):
    cursor = connection.cursor()
    try:
        for setting in SESSION_SETTINGS:
            cursor.execute(setting)
    finally:
        cursor.close()


def run_step(connection, sql_directory, step):
    """Run one step in its own transaction, then gather its table's statistics.

    Returns (row count, seconds), with a row count of None for steps without a
    table.
    """
    start = time.perf_counter()
    cursor = connection.cursor()
    try:
        try:
            run_sql_file(cursor, sql_directory / step.file_name)
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        row_count = None
        if step.table is not None:
            # The next steps read this table: give the optimizer its size.
            gather_table_stats(cursor, step.table)
            row_count = count_rows(cursor, step.table)
    finally:
        cursor.close()

    seconds = time.perf_counter() - start
    if step.table is None:
        print(f"{step.file_name}: done in {seconds:.1f}s")
    else:
        print(f"{step.file_name} -> {step.table}: {row_count} rows in {seconds:.1f}s")
    return row_count, seconds


def _run_in_order(connection, sql_directory, steps):
    _apply_session_settings(connection)
    results = {}
    for step in steps:
        row_count, seconds = run_step(connection, sql_directory, step)
        if step.table is not None:
            results[step.table] = (row_count, seconds)
    return results


def _run_in_parallel(connect, sql_directory, steps, workers):
    """Start each step as soon as the steps it depends on are committed.

    Each worker has its own connection (an Oracle session runs one statement
    at a time). After a failure no new step is started; the steps already
    running finish, then the first error is raised.
    """
    sessions = queue.Queue()
    connections = []
    results = {}
    try:
        for _ in range(workers):
            connection = connect()
            connections.append(connection)
            _apply_session_settings(connection)
            sessions.put(connection)

        def run(step):
            connection = sessions.get()
            try:
                return run_step(connection, sql_directory, step)
            finally:
                sessions.put(connection)

        pending = list(steps)
        done = set()
        running = {}
        error = None
        with ThreadPoolExecutor(max_workers=workers) as executor:
            while pending or running:
                if error is None:
                    ready = [s for s in pending if all(d in done for d in s.after)]
                    for step in ready:
                        pending.remove(step)
                        running[executor.submit(run, step)] = step
                if not running:
                    break
                finished, _ = wait(running, return_when=FIRST_COMPLETED)
                for future in finished:
                    step = running.pop(future)
                    try:
                        row_count, seconds = future.result()
                    except Exception as step_error:
                        error = error or step_error
                        continue
                    done.add(step.file_name)
                    if step.table is not None:
                        results[step.table] = (row_count, seconds)
        if error is not None:
            raise error
        return results
    finally:
        for connection in connections:
            connection.close()


def run_historical_load(connection=None, sql_directory=SQL_DIRECTORY,
                        workers=1, connect=get_connection,
                        steps=HISTORICAL_STEPS):
    """Fill the warehouse from the Batch1 staging tables.

    With workers=1 the steps run in list order on `connection` (or on a new
    one). With more workers, `connect` opens one connection per worker and
    `connection` is not used. Returns, for each table, its row count and the
    duration of its step in seconds.
    """
    validate_steps(steps)
    sql_directory = Path(sql_directory)
    _check_files(steps, sql_directory)
    if workers < 1:
        raise ValueError("workers must be at least 1")

    load_start = time.perf_counter()
    if workers > 1:
        results = _run_in_parallel(connect, sql_directory, steps, workers)
    else:
        owns_connection = connection is None
        if owns_connection:
            connection = connect()
        try:
            results = _run_in_order(connection, sql_directory, steps)
        finally:
            if owns_connection:
                connection.close()
    print(f"Historical Load finished in {time.perf_counter() - load_start:.1f}s")
    return results


def main():
    parser = argparse.ArgumentParser(
        description="Fill the warehouse from the Batch1 staging tables."
    )
    parser.add_argument(
        "--sql-directory",
        type=Path,
        default=SQL_DIRECTORY,
        help="folder of the historical transformation files",
    )
    parser.add_argument(
        "--workers", type=int, default=1,
        help="steps run at the same time, each in its own session (default 1)",
    )
    args = parser.parse_args()
    run_historical_load(sql_directory=args.sql_directory, workers=args.workers)


if __name__ == "__main__":
    main()
