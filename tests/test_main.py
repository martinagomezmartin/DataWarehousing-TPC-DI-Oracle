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


class RunBenchmarkTests(unittest.TestCase):
    """The whole run: phase order, batches, --stop-after, early file checks."""

    def run_with_mocks(self, data_directory, stop_after="audit", visibility=True,
                       incremental=None):
        calls = self.calls = []  # kept on self: readable after a failing run

        class FakeScheduler:
            def start(self):
                calls.append("visibility start")

            def stop(self, raise_error=True):
                calls.append("visibility stop" if raise_error else "visibility stop (failing)")

        def run_incremental_load(batch_id, directory, connection):
            calls.append(("incremental", batch_id))
            if incremental:
                incremental(batch_id)

        patches = (
            mock.patch.object(main, "VisibilityScheduler", FakeScheduler),
            mock.patch.object(main, "initialize", lambda c: calls.append("init")),
            mock.patch.object(main, "stage_batch",
                              lambda d, c: calls.append(("stage", Path(d).name))),
            mock.patch.object(main, "run_historical_load",
                              lambda c, workers: calls.append("historical")),
            mock.patch.object(main, "run_incremental_load", run_incremental_load),
            mock.patch.object(main, "run_batch_validation",
                              lambda c: calls.append("validate")),
            mock.patch.object(main, "run_automated_audit",
                              lambda c, d: calls.append("audit") or [("t", None, "OK", "d")]),
        )
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            main.run_benchmark(data_directory, FakeConnection(), stop_after=stop_after,
                               visibility=visibility)
        return calls

    def make_staging_area(self, directory):
        """Every file of Batch1, Batch2 and Batch3 (empty files are enough)."""
        root = Path(directory)
        for batch_id in (1, 2, 3):
            batch = root / f"Batch{batch_id}"
            batch.mkdir()
            for name in main.missing_files(batch, incremental=batch_id > 1):
                if name == "FINWIREyyyyQq":
                    name = "FINWIRE2017Q1"
                (batch / name).write_text("")
        return root

    def test_full_run_runs_every_phase_in_order(self):
        with tempfile.TemporaryDirectory() as directory:
            root = self.make_staging_area(directory)

            calls = self.run_with_mocks(root)

        self.assertEqual(calls, [
            "init", "validate",                                         # PCR 0
            ("stage", "Batch1"), "historical", "validate",              # PCR 1
            "visibility start",                     # with Incremental Update 1
            ("stage", "Batch2"), ("incremental", 2), "validate",        # PCR 2
            ("stage", "Batch3"), ("incremental", 3), "validate",        # PCR 3
            "visibility stop",                      # after Incremental Update 2
            "audit",
        ])

    def test_no_visibility_queries_without_incremental_updates_or_when_disabled(self):
        with tempfile.TemporaryDirectory() as directory:
            root = self.make_staging_area(directory)

            historical = self.run_with_mocks(root, "historical")
            disabled = self.run_with_mocks(root, visibility=False)

        self.assertNotIn("visibility start", historical)
        self.assertNotIn("visibility start", disabled)
        self.assertIn(("incremental", 3), disabled)

    def test_a_failing_update_stops_the_visibility_queries_and_keeps_its_error(self):
        def fail(batch_id):
            if batch_id == 3:
                raise RuntimeError("ORA-01722: invalid number")

        with tempfile.TemporaryDirectory() as directory:
            root = self.make_staging_area(directory)
            with self.assertRaisesRegex(RuntimeError, "ORA-01722"):
                self.run_with_mocks(root, incremental=fail)

        self.assertEqual(self.calls[-2:], [("incremental", 3), "visibility stop (failing)"])

    def test_stop_after_ends_the_run_early(self):
        with tempfile.TemporaryDirectory() as directory:
            root = self.make_staging_area(directory)

            historical = self.run_with_mocks(root, "historical")
            first_update = self.run_with_mocks(root, "incremental1")

        self.assertEqual(historical[-1], "validate")
        self.assertNotIn(("stage", "Batch2"), historical)
        self.assertEqual(first_update[-4:], [
            ("stage", "Batch2"), ("incremental", 2), "validate", "visibility stop",
        ])
        self.assertNotIn(("stage", "Batch3"), first_update)

    def test_a_missing_incremental_file_stops_the_run_before_initialization(self):
        with tempfile.TemporaryDirectory() as directory:
            root = self.make_staging_area(directory)
            (root / "Batch3" / "Trade.txt").unlink()

            with self.assertRaisesRegex(FileNotFoundError, "Batch3: missing Trade.txt"):
                self.run_with_mocks(root)

    def test_a_missing_batch_folder_is_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            root = self.make_staging_area(directory)
            for path in sorted((root / "Batch2").iterdir()):
                path.unlink()
            (root / "Batch2").rmdir()

            with self.assertRaisesRegex(FileNotFoundError, "no folder .*Batch2"):
                self.run_with_mocks(root)
            # A Historical-Load-only run does not need Batch2.
            self.assertEqual(self.run_with_mocks(root, "historical")[0], "init")


if __name__ == "__main__":
    unittest.main()
