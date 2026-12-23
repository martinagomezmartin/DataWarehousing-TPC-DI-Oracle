import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import main
from python.staging.tests.fakes import FakeConnection
from python.warehouse.historical_load import split_sql_statements


class InitializeTests(unittest.TestCase):
    def test_every_script_exists_and_drops_come_before_creates(self):
        for script in main.DROP_SCRIPTS + main.CREATE_SCRIPTS:
            with self.subTest(script=script.name):
                self.assertTrue(script.is_file())

        connection = FakeConnection()
        with contextlib.redirect_stdout(io.StringIO()):
            main.initialize(connection)

        statements = connection.statements
        last_drop = max(i for i, s in enumerate(statements) if s.startswith("DROP"))
        first_create = min(i for i, s in enumerate(statements) if s.startswith("CREATE"))
        self.assertLess(last_drop, first_create)

    def test_every_staging_table_created_is_also_dropped(self):
        def tables(prefix, scripts):
            names = set()
            for script in scripts:
                for statement in split_sql_statements(script.read_text()):
                    if statement.startswith(prefix):
                        names.add(statement.split()[len(prefix.split())])
            return {name for name in names if name.startswith("STG_")}

        created = tables("CREATE TABLE", main.CREATE_SCRIPTS)
        dropped = tables("DROP TABLE IF EXISTS", main.DROP_SCRIPTS)
        self.assertEqual(len(created), 23)  # 22 source tables + STG_AUDIT
        self.assertEqual(created, dropped)

    def test_support_tables_are_created_and_dropped(self):
        # The batch validation query writes to DImessages right after
        # Initialization, and the audit phase loads "AUDIT".
        def names(prefix, scripts):
            return {
                statement.split()[len(prefix.split())]
                for script in scripts
                for statement in split_sql_statements(script.read_text())
                if statement.startswith(prefix)
            }

        created = names("CREATE TABLE", main.CREATE_SCRIPTS)
        dropped = names("DROP TABLE IF EXISTS", main.DROP_SCRIPTS)
        for table in ("DImessages", '"AUDIT"'):
            with self.subTest(table=table):
                self.assertIn(table, created)
                self.assertIn(table, dropped)


class RunHistoricalTests(unittest.TestCase):
    def run_with_mocks(self, data_directory, initialize_tables):
        calls = []
        with mock.patch.object(main, "initialize", lambda c: calls.append("init")), \
             mock.patch.object(main, "stage_batch", lambda d, c: calls.append(("stage", d))), \
             mock.patch.object(main, "run_historical_load", lambda c, workers: calls.append(("transform", workers))), \
             mock.patch.object(main, "run_batch_validation", lambda c: calls.append("validate")), \
             contextlib.redirect_stdout(io.StringIO()):
            main.run_historical(data_directory, FakeConnection(), initialize_tables)
        return calls

    def test_initializes_then_stages_batch1_then_transforms(self):
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "Batch1").mkdir()

            calls = self.run_with_mocks(directory, initialize_tables=True)

            self.assertEqual(
                calls,
                [
                    "init", "validate",  # Initialization ends with its validation and PCR
                    ("stage", Path(directory) / "Batch1"), ("transform", 1), "validate",
                ],
            )

    def test_skip_init_keeps_the_tables(self):
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "Batch1").mkdir()

            calls = self.run_with_mocks(directory, initialize_tables=False)

            self.assertNotIn("init", calls)
            self.assertEqual(calls.count("validate"), 1)

    def test_missing_batch1_fails_before_dropping_anything(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(FileNotFoundError, "Batch1"):
                self.run_with_mocks(directory, initialize_tables=True)


if __name__ == "__main__":
    unittest.main()
