import tempfile
import unittest
from pathlib import Path

from python.staging.load_delimited import load_source, stage_rows
from python.staging.sources import CDC_COLUMNS, DELIMITED_SOURCES
from python.staging.tests.fakes import FakeConnection


SOURCES = {source.file_name: source for source in DELIMITED_SOURCES}


class SourceDefinitionTests(unittest.TestCase):
    def test_cdc_columns_only_for_cdc_files_in_incremental_batches(self):
        trade = SOURCES["Trade.txt"]
        self.assertEqual(trade.columns_for(incremental=False)[0], "T_ID")
        self.assertEqual(trade.columns_for(incremental=True)[:3], CDC_COLUMNS + ("T_ID",))

        prospect = SOURCES["Prospect.csv"]
        self.assertEqual(
            prospect.columns_for(incremental=True),
            prospect.columns_for(incremental=False),
        )

    def test_files_of_each_phase(self):
        historical = {s.file_name for s in DELIMITED_SOURCES if s.used_in(False)}
        incremental = {s.file_name for s in DELIMITED_SOURCES if s.used_in(True)}

        self.assertIn("Date.txt", historical)
        self.assertIn("TradeHistory.txt", historical)
        self.assertNotIn("Customer.txt", historical)
        self.assertEqual(
            incremental,
            {
                "Customer.txt", "Account.txt", "Prospect.csv", "BatchDate.txt",
                "Trade.txt", "CashTransaction.txt", "HoldingHistory.txt",
                "WatchHistory.txt", "DailyMarket.txt",
            },
        )


class StageRowsTests(unittest.TestCase):
    def test_truncates_then_inserts_in_batches_and_commits(self):
        connection = FakeConnection()
        connection.table_counts["STG_X"] = 7  # rows of a previous batch
        rows = [(str(n), None) for n in range(5)]

        loaded = stage_rows(connection, "STG_X", ("A", "B"), iter(rows), batch_size=2)

        self.assertEqual(loaded, 5)
        self.assertEqual(connection.statements[0], "TRUNCATE TABLE STG_X")
        self.assertEqual(connection.batches_sent_to("STG_X"), [2, 2, 1])
        self.assertEqual(connection.rows_inserted_into("STG_X"), rows)
        self.assertEqual(connection.table_counts["STG_X"], 5)
        self.assertEqual((connection.commits, connection.rollbacks), (1, 0))
        self.assertIn("GATHER_TABLE_STATS", connection.statements[-1])
        self.assertIn("tabname => 'STG_X'", connection.statements[-1])

    def test_no_statistics_when_the_load_fails(self):
        connection = FakeConnection()
        connection.cursor = lambda: _CursorCountingZero(connection)

        with self.assertRaises(RuntimeError):
            stage_rows(connection, "STG_X", ("A",), [("1",)])

        self.assertFalse(any("DBMS_STATS" in s for s in connection.statements))

    def test_row_count_mismatch_rolls_back(self):
        connection = FakeConnection()
        connection.cursor = lambda: _CursorCountingZero(connection)

        with self.assertRaisesRegex(RuntimeError, "STG_X: row-count check failed"):
            stage_rows(connection, "STG_X", ("A",), [("1",)])

        self.assertEqual((connection.commits, connection.rollbacks), (0, 1))

    def test_parse_error_rolls_back(self):
        connection = FakeConnection()

        def rows():
            yield ("1",)
            raise ValueError("bad line")

        with self.assertRaisesRegex(ValueError, "bad line"):
            stage_rows(connection, "STG_X", ("A",), rows(), batch_size=1)

        self.assertEqual((connection.commits, connection.rollbacks), (0, 1))


class LoadSourceTests(unittest.TestCase):
    def test_incremental_file_is_loaded_with_its_cdc_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Account.txt"
            path.write_text("I|12860|9008|11473|4728||1|ACTV\r\n", encoding="utf-8")
            connection = FakeConnection()

            loaded = load_source(connection, directory, SOURCES["Account.txt"], True)

            self.assertEqual(loaded, 1)
            statement, _ = connection.inserted[0]
            self.assertTrue(statement.startswith(
                "INSERT INTO STG_ACCOUNT (CDC_FLAG, CDC_DSN, CA_ID,"
            ))
            self.assertEqual(
                connection.rows_inserted_into("STG_ACCOUNT"),
                [("I", "12860", "9008", "11473", "4728", None, "1", "ACTV")],
            )

    def test_historical_file_has_no_cdc_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Trade.txt"
            path.write_text("|".join(["x"] * 14) + "\n", encoding="utf-8")
            connection = FakeConnection()

            self.assertEqual(
                load_source(connection, directory, SOURCES["Trade.txt"], False), 1
            )
            statement, _ = connection.inserted[0]
            self.assertNotIn("CDC_FLAG", statement)

    def test_wrong_field_count_names_the_file_and_line(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Trade.txt"
            path.write_text("|".join(["x"] * 14) + "\n" + "x|y\n", encoding="utf-8")
            connection = FakeConnection()

            with self.assertRaisesRegex(ValueError, "Trade.txt:2: expected 14"):
                load_source(connection, directory, SOURCES["Trade.txt"], False)
            self.assertEqual(connection.rollbacks, 1)


class _CursorCountingZero:
    """A cursor whose SELECT COUNT(*) always returns 0."""

    def __init__(self, connection):
        from python.staging.tests.fakes import FakeCursor
        self._cursor = FakeCursor(connection)

    def __getattr__(self, name):
        return getattr(self._cursor, name)

    def fetchone(self):
        return (0,)


if __name__ == "__main__":
    unittest.main()
