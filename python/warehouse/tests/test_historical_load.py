import contextlib
import io
import re
import tempfile
import threading
import time
import unittest
from pathlib import Path

from python.warehouse.historical_load import (
    HISTORICAL_STEPS,
    SESSION_SETTINGS,
    SQL_DIRECTORY,
    Step,
    run_historical_load,
    split_sql_statements,
    validate_steps,
)


STEP_FILES = [step.file_name for step in HISTORICAL_STEPS]
STEP_TABLES = [step.table for step in HISTORICAL_STEPS if step.table is not None]
STEPS_BY_FILE = {step.file_name: step for step in HISTORICAL_STEPS}


class FakeCursor:
    """Records statements; SELECT COUNT(*) returns a fixed count per table."""

    def __init__(self, fail_on=None):
        self.statements = []
        self.fail_on = fail_on
        self.last_count = None
        self.closed = False

    def execute(self, statement):
        if self.fail_on and self.fail_on in statement:
            raise RuntimeError("ORA-00942: table or view does not exist")
        self.statements.append(statement)
        count = re.match(r"SELECT COUNT\(\*\) FROM (\w+)", statement)
        if count:
            self.last_count = len(count.group(1))

    def fetchone(self):
        return (self.last_count,)

    def close(self):
        self.closed = True


class FakeConnection:
    def __init__(self, fail_on=None):
        self.fake_cursor = FakeCursor(fail_on)
        self.commits = 0
        self.rollbacks = 0
        self.closed = False

    def cursor(self):
        return self.fake_cursor

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed = True


def write_steps(directory):
    """One small SQL file per step: two statements and a comment."""
    for file_name in STEP_FILES:
        (directory / file_name).write_text(
            f"-- {file_name}; a comment with a semicolon\n"
            f"INSERT INTO T VALUES ('{file_name}');\n"
            f"DELETE FROM T WHERE X = 'a;b';\n",
            encoding="utf-8",
        )


def quietly(function, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return function(*args, **kwargs)


def all_dependencies(file_name):
    """The steps a step depends on, directly or through other steps."""
    found = set()
    to_visit = list(STEPS_BY_FILE[file_name].after)
    while to_visit:
        name = to_visit.pop()
        if name not in found:
            found.add(name)
            to_visit.extend(STEPS_BY_FILE[name].after)
    return found


class SplitSqlStatementsTests(unittest.TestCase):
    def test_drops_block_comments_but_keeps_hints(self):
        sql = (
            "/* header; it's ignored */\n"
            "SELECT /*+ PARALLEL(2) */ 1 FROM A /* x; */ ;\n"
            "SELECT 2 FROM B;"
        )
        self.assertEqual(
            split_sql_statements(sql),
            ["SELECT /*+ PARALLEL(2) */ 1 FROM A", "SELECT 2 FROM B"],
        )

    def test_unterminated_block_comment_is_rejected(self):
        with self.assertRaises(ValueError):
            split_sql_statements("SELECT 1 FROM A /* never closed")

    def test_splits_on_semicolons_and_drops_comments(self):
        sql = (
            "-- header; with a semicolon\n"
            "INSERT INTO A SELECT 1 FROM B; -- trailing comment\n"
            "\n"
            "DELETE FROM C;\n"
        )

        self.assertEqual(
            split_sql_statements(sql),
            ["INSERT INTO A SELECT 1 FROM B", "DELETE FROM C"],
        )

    def test_keeps_semicolons_and_dashes_inside_quoted_text(self):
        sql = "SELECT 'a;b' || '--not a comment' || 'it''s' FROM D;"

        self.assertEqual(
            split_sql_statements(sql),
            ["SELECT 'a;b' || '--not a comment' || 'it''s' FROM D"],
        )

    def test_last_statement_without_semicolon_is_kept(self):
        self.assertEqual(split_sql_statements("SELECT 1 FROM E"), ["SELECT 1 FROM E"])

    def test_unterminated_quote_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "unterminated"):
            split_sql_statements("SELECT 'oops FROM F;")


class StepListTests(unittest.TestCase):
    def test_the_repository_step_list_is_valid(self):
        validate_steps(HISTORICAL_STEPS)

    def test_dependency_on_a_later_or_unknown_step_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "b.sql depends on c.sql"):
            validate_steps((Step("a.sql"), Step("b.sql", after=("c.sql",)),
                            Step("c.sql")))

    def test_duplicate_step_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "listed twice"):
            validate_steps((Step("a.sql"), Step("a.sql")))

    def test_dependencies_cover_the_table_dependencies_of_the_specification(self):
        # Table 4.3 (Clause 4.3.3), plus the tables read by Financial,
        # Prospect, FactMarketHistory (EPS) and the reference lookups.
        must_run_after = {
            "DimBroker": ("DimDate",),
            "DimCompany": ("Industry", "StatusType"),
            "DimSecurity": ("DimCompany", "StatusType"),
            "DimCustomer": ("TaxRate",),
            "DimAccount": ("DimBroker", "DimCustomer"),
            "DimTrade": ("DimBroker", "DimDate", "DimTime", "DimSecurity",
                         "DimCompany", "DimCustomer", "DimAccount",
                         "StatusType", "TradeType"),
            "Financial": ("DimCompany",),
            "Prospect": ("DimDate", "DimCustomer"),
            "FactCashBalances": ("DimCustomer", "DimAccount", "DimDate"),
            "FactHoldings": ("DimTrade", "DimCustomer", "DimAccount",
                             "DimSecurity", "DimCompany", "DimDate", "DimTime"),
            "FactMarketHistory": ("DimSecurity", "DimCompany", "DimDate",
                                  "Financial"),
            "FactWatches": ("DimCustomer", "DimSecurity", "DimDate"),
        }
        file_of = {step.table: step.file_name for step in HISTORICAL_STEPS if step.table}
        for table, sources in must_run_after.items():
            dependencies = all_dependencies(file_of[table])
            for source in sources:
                with self.subTest(table=table, source=source):
                    self.assertIn(file_of[source], dependencies)

    def test_every_step_runs_after_the_reset(self):
        for step in HISTORICAL_STEPS[1:]:
            with self.subTest(step=step.file_name):
                self.assertIn("00_reset.sql", all_dependencies(step.file_name))

    def test_steps_using_surrogate_key_sequences_run_after_they_are_created(self):
        for step in HISTORICAL_STEPS:
            text = (SQL_DIRECTORY / step.file_name).read_text(encoding="utf-8")
            if "SEQ_SK_" in text and step.file_name != "01_sequences.sql":
                with self.subTest(step=step.file_name):
                    self.assertIn("01_sequences.sql", all_dependencies(step.file_name))


class RepositorySqlFilesTests(unittest.TestCase):
    def test_every_step_file_exists_and_contains_statements(self):
        for file_name in STEP_FILES:
            with self.subTest(file_name=file_name):
                path = SQL_DIRECTORY / file_name
                self.assertTrue(path.is_file())
                statements = split_sql_statements(path.read_text(encoding="utf-8"))
                self.assertGreater(len(statements), 0)
                for statement in statements:
                    self.assertFalse(statement.endswith(";"))

    def test_each_table_step_inserts_into_its_table(self):
        for step in HISTORICAL_STEPS:
            if step.table is None:
                continue
            with self.subTest(file_name=step.file_name):
                text = (SQL_DIRECTORY / step.file_name).read_text(encoding="utf-8")
                self.assertIn(f"INSERT INTO {step.table} (", text)

    def test_reset_empties_every_table_of_the_load(self):
        statements = split_sql_statements(
            (SQL_DIRECTORY / "00_reset.sql").read_text(encoding="utf-8")
        )
        emptied = [s.split()[2] for s in statements if s.startswith("DELETE FROM")]
        self.assertEqual(set(emptied) - {"DImessages"}, set(STEP_TABLES))
        # A table is emptied before the tables it depends on (foreign keys).
        file_of = {step.table: step.file_name for step in HISTORICAL_STEPS if step.table}
        position = {table: emptied.index(table) for table in STEP_TABLES}
        for table in STEP_TABLES:
            for dependency in all_dependencies(file_of[table]):
                source = STEPS_BY_FILE[dependency].table
                if source is not None:
                    with self.subTest(table=table, source=source):
                        self.assertLess(position[table], position[source])


class RunHistoricalLoadTests(unittest.TestCase):
    def test_runs_every_step_in_order_and_commits_each_one(self):
        with tempfile.TemporaryDirectory() as directory:
            sql_directory = Path(directory)
            write_steps(sql_directory)
            connection = FakeConnection()

            results = quietly(run_historical_load, connection, sql_directory)

            statements = connection.fake_cursor.statements
            self.assertEqual(statements[: len(SESSION_SETTINGS)], list(SESSION_SETTINGS))
            inserted = [
                re.search(r"'(.+)'", s).group(1)
                for s in statements if s.startswith("INSERT")
            ]
            self.assertEqual(inserted, STEP_FILES)
            self.assertIn("DELETE FROM T WHERE X = 'a;b'", statements)
            analyzed = [
                s.split("tabname => '")[1].split("'")[0]
                for s in statements if "GATHER_TABLE_STATS" in s
            ]
            self.assertEqual(analyzed, [table.upper() for table in STEP_TABLES])
            self.assertEqual(connection.commits, len(HISTORICAL_STEPS))
            self.assertEqual(connection.rollbacks, 0)
            self.assertFalse(connection.closed)

            self.assertEqual(list(results), STEP_TABLES)
            self.assertEqual(results["DimTrade"][0], len("DimTrade"))

    def test_failing_statement_rolls_back_and_names_the_file(self):
        with tempfile.TemporaryDirectory() as directory:
            sql_directory = Path(directory)
            write_steps(sql_directory)
            connection = FakeConnection(fail_on="11_dim_customer.sql")

            with self.assertRaisesRegex(
                RuntimeError, "11_dim_customer.sql: statement 1 failed"
            ):
                quietly(run_historical_load, connection, sql_directory)

            self.assertEqual(connection.rollbacks, 1)
            self.assertEqual(
                connection.commits, STEP_FILES.index("11_dim_customer.sql")
            )

    def test_missing_file_is_reported_before_running(self):
        with tempfile.TemporaryDirectory() as directory:
            sql_directory = Path(directory)
            write_steps(sql_directory)
            (sql_directory / "13_dim_trade.sql").unlink()
            connection = FakeConnection()

            with self.assertRaisesRegex(FileNotFoundError, "13_dim_trade.sql"):
                run_historical_load(connection, sql_directory)

            self.assertEqual(connection.fake_cursor.statements, [])


class ParallelLog:
    """Shared by the fake sessions of a parallel run (thread-safe)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.committed = set()
        self.started = []
        self.too_early = []
        self.running = 0
        self.most_running = 0
        self.connections = []


class ParallelFakeConnection:
    def __init__(self, log, fail_on=None):
        self.log = log
        self.fail_on = fail_on
        self.step = None
        self.closed = False

    def cursor(self):
        return ParallelFakeCursor(self)

    def _finish(self, committed):
        with self.log.lock:
            if self.step is not None:
                if committed:
                    self.log.committed.add(self.step)
                self.log.running -= 1
            self.step = None

    def commit(self):
        self._finish(committed=True)

    def rollback(self):
        self._finish(committed=False)

    def close(self):
        self.closed = True


class ParallelFakeCursor:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, statement):
        log = self.connection.log
        step = re.search(r"INSERT INTO T VALUES \('(.+?)'\)", statement)
        if step:
            file_name = step.group(1)
            with log.lock:
                missing = set(STEPS_BY_FILE[file_name].after) - log.committed
                if missing:
                    log.too_early.append((file_name, missing))
                log.started.append(file_name)
                log.running += 1
                log.most_running = max(log.most_running, log.running)
                self.connection.step = file_name
            time.sleep(0.005)  # let other steps overlap
            if self.connection.fail_on == file_name:
                raise RuntimeError("ORA-01438: value larger than specified precision")

    def fetchone(self):
        return (0,)

    def close(self):
        pass


class ParallelRunTests(unittest.TestCase):
    def run_parallel(self, workers, fail_on=None):
        log = ParallelLog()

        def connect():
            connection = ParallelFakeConnection(log, fail_on)
            log.connections.append(connection)
            return connection

        with tempfile.TemporaryDirectory() as directory:
            sql_directory = Path(directory)
            write_steps(sql_directory)
            result = quietly(
                run_historical_load, sql_directory=sql_directory,
                workers=workers, connect=connect,
            )
        return log, result

    def test_steps_start_only_after_their_dependencies_are_committed(self):
        log, results = self.run_parallel(workers=3)

        self.assertEqual(log.too_early, [])
        self.assertEqual(sorted(log.started), sorted(STEP_FILES))
        self.assertEqual(set(results), set(STEP_TABLES))
        self.assertGreater(log.most_running, 1)
        self.assertLessEqual(log.most_running, 3)
        self.assertEqual(len(log.connections), 3)
        self.assertTrue(all(c.closed for c in log.connections))

    def test_failure_stops_the_steps_that_depend_on_it(self):
        log = ParallelLog()

        def connect():
            connection = ParallelFakeConnection(log, "11_dim_customer.sql")
            log.connections.append(connection)
            return connection

        with tempfile.TemporaryDirectory() as directory:
            sql_directory = Path(directory)
            write_steps(sql_directory)
            with self.assertRaisesRegex(RuntimeError, "11_dim_customer.sql"):
                quietly(run_historical_load, sql_directory=sql_directory,
                        workers=2, connect=connect)

        dependents = [
            step.file_name for step in HISTORICAL_STEPS
            if "11_dim_customer.sql" in all_dependencies(step.file_name)
        ]
        self.assertTrue(dependents)
        for file_name in dependents:
            self.assertNotIn(file_name, log.started)
        self.assertTrue(all(c.closed for c in log.connections))


if __name__ == "__main__":
    unittest.main()
