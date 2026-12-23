import re
import tempfile
import unittest
from pathlib import Path

from python.warehouse.historical_load import (
    HISTORICAL_STEPS,
    SESSION_SETTINGS,
    SQL_DIRECTORY,
    run_historical_load,
    split_sql_statements,
)


class FakeCursor:
    """Records statements; SELECT COUNT(*) returns a fixed count per table."""

    def __init__(self, fail_on=None):
        self.statements = []
        self.fail_on = fail_on
        self.last_count = None
        self.closed = False

    def execute(self, statement, parameters=None):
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
    for step in HISTORICAL_STEPS:
        file_name = step.file_name
        (directory / file_name).write_text(
            f"-- {file_name}; a comment with a semicolon\n"
            f"INSERT INTO T VALUES ('{file_name}');\n"
            f"DELETE FROM T WHERE X = 'a;b';\n",
            encoding="utf-8",
        )


class SplitSqlStatementsTests(unittest.TestCase):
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


class RepositorySqlFilesTests(unittest.TestCase):
    def test_every_step_file_exists_and_contains_statements(self):
        for step in HISTORICAL_STEPS:
            with self.subTest(file_name=step.file_name):
                path = SQL_DIRECTORY / step.file_name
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


class RunHistoricalLoadTests(unittest.TestCase):
    def test_runs_every_step_in_order_and_commits_each_one(self):
        with tempfile.TemporaryDirectory() as directory:
            sql_directory = Path(directory)
            write_steps(sql_directory)
            connection = FakeConnection()

            results = run_historical_load(connection, sql_directory)

            statements = connection.fake_cursor.statements
            self.assertEqual(statements[: len(SESSION_SETTINGS)], list(SESSION_SETTINGS))
            inserted = [
                re.search(r"'(.+)'", s).group(1)
                for s in statements if s.startswith("INSERT")
            ]
            self.assertEqual(inserted, [step.file_name for step in HISTORICAL_STEPS])
            self.assertIn("DELETE FROM T WHERE X = 'a;b'", statements)
            self.assertEqual(connection.commits, len(HISTORICAL_STEPS))
            self.assertEqual(connection.rollbacks, 0)
            self.assertFalse(connection.closed)

            tables = [step.table for step in HISTORICAL_STEPS if step.table is not None]
            self.assertEqual(list(results), tables)
            self.assertEqual(results["DimTrade"][0], len("DimTrade"))

    def test_failing_statement_rolls_back_and_names_the_file(self):
        with tempfile.TemporaryDirectory() as directory:
            sql_directory = Path(directory)
            write_steps(sql_directory)
            connection = FakeConnection(fail_on="11_dim_customer.sql")

            with self.assertRaisesRegex(
                RuntimeError, "11_dim_customer.sql: statement 1 failed"
            ):
                run_historical_load(connection, sql_directory)

            self.assertEqual(connection.rollbacks, 1)
            committed_steps = [step.file_name for step in HISTORICAL_STEPS].index(
                "11_dim_customer.sql"
            )
            self.assertEqual(connection.commits, committed_steps)

    def test_missing_file_is_reported_before_running(self):
        with tempfile.TemporaryDirectory() as directory:
            sql_directory = Path(directory)
            write_steps(sql_directory)
            (sql_directory / "13_dim_trade.sql").unlink()
            connection = FakeConnection()

            with self.assertRaisesRegex(FileNotFoundError, "13_dim_trade.sql"):
                run_historical_load(connection, sql_directory)

            self.assertEqual(connection.fake_cursor.statements, [])


if __name__ == "__main__":
    unittest.main()
