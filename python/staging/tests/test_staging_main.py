import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from python.staging.main import batch_id_of, inspect_staging, stage_batch
from python.staging.sources import DELIMITED_SOURCES
from python.staging.tests.fakes import FakeConnection
from python.staging.tests.test_customer import CUSTOMER_MGMT_XML
from python.staging.tests.test_reference_finwire import make_finwire_record


def write_batch(batch_directory, incremental):
    """One line in every file the batch needs, with the right field count."""
    batch_directory.mkdir()
    for source in DELIMITED_SOURCES:
        if source.used_in(incremental):
            fields = ["x"] * len(source.columns_for(incremental))
            (batch_directory / source.file_name).write_text(
                source.delimiter.join(fields) + "\n", encoding="utf-8"
            )
    if not incremental:
        (batch_directory / "CustomerMgmt.xml").write_text(
            CUSTOMER_MGMT_XML, encoding="utf-8"
        )
        (batch_directory / "FINWIRE2020Q1").write_text(
            make_finwire_record("CMP") + "\n", encoding="utf-8"
        )


def quietly(function, *args):
    with contextlib.redirect_stdout(io.StringIO()):
        return function(*args)


class BatchIdTests(unittest.TestCase):
    def test_batch_id_comes_from_the_directory_name(self):
        self.assertEqual(batch_id_of(Path("data/Batch1")), 1)
        self.assertEqual(batch_id_of("data/Batch3"), 3)
        with self.assertRaisesRegex(ValueError, "must be named Batch1"):
            batch_id_of("data/output")


class StageBatchTests(unittest.TestCase):
    def test_historical_batch_loads_every_historical_source(self):
        with tempfile.TemporaryDirectory() as directory:
            batch_directory = Path(directory) / "Batch1"
            write_batch(batch_directory, incremental=False)
            connection = FakeConnection()

            counts = quietly(stage_batch, batch_directory, connection)

            self.assertIn("Date.txt", counts)
            self.assertIn("TradeHistory.txt", counts)
            self.assertNotIn("Customer.txt", counts)
            self.assertEqual(counts["CustomerMgmt.xml"], 4)
            self.assertEqual(counts["FINWIRE"], 1)
            self.assertEqual(connection.table_counts["STG_CUSTOMER_MGMT"], 4)
            trade_insert = next(
                statement for statement, _ in connection.inserted
                if statement.startswith("INSERT INTO STG_TRADE ")
            )
            self.assertNotIn("CDC_FLAG", trade_insert)
            self.assertEqual(connection.rollbacks, 0)
            self.assertFalse(connection.closed)
            analyzed = [
                s.split("tabname => '")[1].split("'")[0]
                for s in connection.statements if "GATHER_TABLE_STATS" in s
            ]
            for table in ("STG_TRADE", "STG_CUSTOMER_MGMT", "STG_FINWIRE_RAW",
                          "STG_FINWIRE_CMP", "STG_FINWIRE_SEC", "STG_FINWIRE_FIN"):
                self.assertIn(table, analyzed)

    def test_incremental_batch_loads_cdc_files_and_skips_historical_ones(self):
        with tempfile.TemporaryDirectory() as directory:
            batch_directory = Path(directory) / "Batch2"
            write_batch(batch_directory, incremental=True)
            connection = FakeConnection()

            counts = quietly(stage_batch, batch_directory, connection)

            self.assertEqual(
                set(counts),
                {s.file_name for s in DELIMITED_SOURCES if s.used_in(True)},
            )
            trade_insert = next(
                statement for statement, _ in connection.inserted
                if statement.startswith("INSERT INTO STG_TRADE ")
            )
            self.assertIn("CDC_FLAG", trade_insert)
            self.assertNotIn("STG_TRADE_HISTORY", " ".join(connection.statements))

    def test_missing_files_are_reported_before_loading_anything(self):
        with tempfile.TemporaryDirectory() as directory:
            batch_directory = Path(directory) / "Batch1"
            write_batch(batch_directory, incremental=False)
            (batch_directory / "Trade.txt").unlink()
            (batch_directory / "FINWIRE2020Q1").unlink()
            connection = FakeConnection()

            with self.assertRaisesRegex(
                FileNotFoundError, "Trade.txt, FINWIREyyyyQq"
            ):
                stage_batch(batch_directory, connection)

            self.assertEqual(connection.statements, [])


class InspectStagingTests(unittest.TestCase):
    def staged(self, incremental):
        """A fake connection after staging a one-line batch."""
        connection = FakeConnection()
        name = "Batch2" if incremental else "Batch1"
        with tempfile.TemporaryDirectory() as directory:
            batch_directory = Path(directory) / name
            write_batch(batch_directory, incremental)
            quietly(stage_batch, batch_directory, connection, 10000, False)
        return connection

    def test_staging_runs_the_checks_unless_asked_not_to(self):
        for check in (True, False):
            with self.subTest(check=check), tempfile.TemporaryDirectory() as directory:
                batch_directory = Path(directory) / "Batch2"
                write_batch(batch_directory, incremental=True)
                connection = FakeConnection()
                quietly(stage_batch, batch_directory, connection, 10000, check)
                checked = any("IS NULL" in s for s in connection.statements)
                self.assertEqual(checked, check)

    def test_a_correct_batch_passes_and_returns_the_counts(self):
        connection = self.staged(incremental=False)

        counts = quietly(inspect_staging, connection, False)

        self.assertEqual(counts["STG_BATCH_DATE"], 1)
        self.assertEqual(counts["STG_FINWIRE_RAW"], 1)
        cdc_checked = {
            s.split()[3] for s in connection.statements if "CDC_FLAG IS NOT NULL" in s
        }
        self.assertEqual(
            cdc_checked,
            {s.table for s in DELIMITED_SOURCES if s.cdc and s.historical},
        )

    def test_incremental_batch_skips_historical_only_checks(self):
        connection = self.staged(incremental=True)

        counts = quietly(inspect_staging, connection, True)

        self.assertNotIn("STG_FINWIRE_RAW", counts)
        self.assertNotIn("STG_TRADE_HISTORY", counts)
        self.assertFalse(any("CDC_FLAG IS NOT NULL" in s for s in connection.statements))

    def test_every_problem_is_reported_together(self):
        connection = self.staged(incremental=False)
        connection.problem_counts[
            ("STG_TRADE", "WHERE CDC_FLAG IS NOT NULL OR CDC_DSN IS NOT NULL")
        ] = 3
        connection.problem_counts[("STG_TRADE", "WHERE T_ID IS NULL")] = 1
        connection.table_counts["STG_FINWIRE_RAW"] = 2
        connection.table_counts["STG_BATCH_DATE"] = 2

        with self.assertRaises(RuntimeError) as raised:
            quietly(inspect_staging, connection, False)

        message = str(raised.exception)
        self.assertIn("STG_TRADE: CDC values in a Batch1 table", message)
        self.assertIn("STG_TRADE: NULL T_ID", message)
        self.assertIn("STG_FINWIRE_RAW: 2 raw records, 1 parsed", message)
        self.assertIn("STG_BATCH_DATE: expected 1 row, found 2", message)


if __name__ == "__main__":
    unittest.main()
