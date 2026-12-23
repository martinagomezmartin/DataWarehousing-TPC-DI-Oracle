import tempfile
import unittest
from pathlib import Path

from python.warehouse.historical_load import split_sql_statements
from python.warehouse.incremental_load import (
    SQL_FOLDER,
    INCREMENTAL_TABLES,
    check_staged_batch,
    incremental_scripts,
)


class FakeCursor:
    """Returns the given STG_BATCH_DATE rows for any query."""

    def __init__(self, rows):
        self.rows = rows
        self.statements = []

    def execute(self, statement, parameters=None):
        self.statements.append(statement)

    def fetchall(self):
        return self.rows


def data_folder_with(batch_id, batch_date_text):
    folder = Path(tempfile.mkdtemp())
    (folder / f"Batch{batch_id}").mkdir()
    (folder / f"Batch{batch_id}" / "BatchDate.txt").write_text(batch_date_text)
    return folder


class CheckStagedBatchTests(unittest.TestCase):
    def test_matching_date_passes_despite_crlf(self):
        folder = data_folder_with(2, "2017-07-08\r\n")
        check_staged_batch(FakeCursor([("2017-07-08",)]), 2, folder)

    def test_other_batch_staged_is_rejected(self):
        folder = data_folder_with(2, "2017-07-08\r\n")
        with self.assertRaisesRegex(RuntimeError, "2017-07-09.*Batch2 is 2017-07-08"):
            check_staged_batch(FakeCursor([("2017-07-09",)]), 2, folder)

    def test_empty_staging_is_rejected(self):
        folder = data_folder_with(3, "2017-07-09")
        with self.assertRaisesRegex(RuntimeError, "none"):
            check_staged_batch(FakeCursor([]), 3, folder)

    def test_missing_batch_folder_is_reported(self):
        folder = Path(tempfile.mkdtemp())
        with self.assertRaises(FileNotFoundError):
            check_staged_batch(FakeCursor([("2017-07-08",)]), 2, folder)


class IncrementalScriptsTests(unittest.TestCase):
    def test_every_script_in_the_folder_has_a_table(self):
        scripts = incremental_scripts()
        self.assertEqual([s.name for s in scripts], sorted(INCREMENTAL_TABLES))

    def test_prospect_counts_are_written_before_the_merge(self):
        # After the MERGE every AgencyID of the file is in Prospect with its
        # new values, so "Inserted rows" and "Updated rows" would both be 0.
        statements = split_sql_statements(
            (SQL_FOLDER / "04_prospect.sql").read_text(encoding="utf-8")
        )
        kinds = [" ".join(s.split()[:3:2]) for s in statements]
        self.assertEqual(kinds, ["INSERT DImessages", "MERGE Prospect"])

    def test_script_without_table_is_rejected(self):
        folder = Path(tempfile.mkdtemp())
        (folder / "09_new_step.sql").write_text("SELECT 1 FROM dual;")
        with self.assertRaisesRegex(RuntimeError, "09_new_step.sql"):
            incremental_scripts(folder)


if __name__ == "__main__":
    unittest.main()
