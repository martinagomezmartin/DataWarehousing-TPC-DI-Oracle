import contextlib
import datetime
import io
import re
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

from python.staging.tests.fakes import FakeConnection
from python.validation import audit
from python.validation.load_audit import load_audit, read_audit
from python.validation.tpc_queries import (
    AUDIT_QUERY,
    QUERY_DIRECTORY,
    VALIDATION_QUERY,
    VISIBILITY_QUERIES,
    oracle_statements,
    to_oracle,
)


class OracleModificationTests(unittest.TestCase):
    def test_dummy_table_reserved_words_and_bigint(self):
        sql = (
            "select 'x', case when (select Value from Audit where DataSet = 'Batch') = "
            "cast((select Date from Audit a) as bigint) then 'OK' end FROM DUMMY TABLE"
        )
        self.assertEqual(
            to_oracle(sql),
            "select 'x', case when (select Value from \"AUDIT\" where DataSet = 'Batch') = "
            "cast((select \"DATE\" from \"AUDIT\" a) as NUMBER(19)) then 'OK' end FROM dual",
        )

    def test_text_inside_literals_is_not_changed(self):
        sql = "select 'rows from Audit table, Close Date', 'year(x)' from T"
        self.assertEqual(to_oracle(sql), sql)

    def test_date_parts_and_date_arithmetic(self):
        self.assertEqual(
            to_oracle("where year((select Date from Audit where A = 'b(')) > month(D)"),
            "where EXTRACT(YEAR FROM (select \"DATE\" from \"AUDIT\" where A = 'b(')) "
            "> EXTRACT(MONTH FROM D)",
        )
        self.assertEqual(
            to_oracle("(select Date-1 day from Audit)"),
            '(select "DATE" - 1 from "AUDIT")',
        )

    def test_empty_strings_get_a_non_null_standin(self):
        self.assertEqual(
            to_oracle("where P <> '' and C not in ('Canada', '') and COALESCE(M, '') = 'it''s'"),
            "where P <> '~' and C not in ('Canada', '~') and COALESCE(M, '~') = 'it''s'",
        )

    def test_tpc_files_translate_completely(self):
        leftovers = {
            "DUMMY": r"DUMMY",
            "bigint": r"\bbigint\b",
            "bare Audit": r"\b(from|join)\s+Audit\b",
            "date part call": r"\b(year|month|day)\s*\(",
            "day interval": r"\b1\s+day\b",
        }
        for file_name in (AUDIT_QUERY, VALIDATION_QUERY, *VISIBILITY_QUERIES.values()):
            with self.subTest(file=file_name):
                text = " ".join(oracle_statements(file_name))
                for name, pattern in leftovers.items():
                    self.assertIsNone(re.search(pattern, text, re.IGNORECASE), name)
                self.assertNotIn("''", re.sub(r"'[^']*'", "L", text))

    def test_statement_counts(self):
        self.assertEqual(len(oracle_statements(AUDIT_QUERY)), 1)
        # Validation messages, then the phase complete record.
        self.assertEqual(len(oracle_statements(VALIDATION_QUERY)), 2)
        for file_name in VISIBILITY_QUERIES.values():
            self.assertEqual(len(oracle_statements(file_name)), 1)
        self.assertTrue(QUERY_DIRECTORY.is_dir())


HEADER = "DataSet, BatchID ,Date , Attribute , Value, DValue\n"


def write(path, text, encoding="utf-8"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding=encoding)


def write_run(root):
    """A minimal Staging Area with audit files for the three batches."""
    write(root / "Generator_audit.csv",
          HEADER + "Generator,1,,ONE_YEAR_IN_MILLISECONDS,,31557600000\n",
          encoding="utf-8-sig")  # a BOM, as a file saved by Excel would have
    for batch in (1, 2, 3):
        write(root / f"Batch{batch}_audit.csv",
              HEADER + f"Batch,{batch},2017-07-0{6 + batch},FirstDay,,\n")
        write(root / f"Batch{batch}" / "Prospect_audit.csv",
              HEADER + f"Prospect,{batch},,P_NEW,18,\n")
    write(root / "Batch1" / "Prospect.csv", "not an audit file\n")


def quietly(function, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return function(*args, **kwargs)


class LoadAuditTests(unittest.TestCase):
    """python/validation/load_audit.py (the audit loader)."""

    def test_reads_every_audit_file_typed_and_without_headers(self):
        with tempfile.TemporaryDirectory() as directory:
            write_run(Path(directory))

            rows = quietly(read_audit, directory)

        self.assertEqual(len(rows), 7)
        self.assertIn(
            ("Generator", 1, None, "ONE_YEAR_IN_MILLISECONDS", None, Decimal("31557600000")),
            rows,
        )
        self.assertIn(("Batch", 2, datetime.datetime(2017, 7, 8), "FirstDay", None, None), rows)
        self.assertIn(("Prospect", 3, None, "P_NEW", 18, None), rows)

    def test_a_run_without_all_three_batches_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_run(root)
            for path in root.rglob("*_audit.csv"):
                if "Batch3" in path.as_posix():
                    path.unlink()
            with self.assertRaisesRegex(ValueError, "all three batches"):
                quietly(read_audit, root)

    def test_wrong_header_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            write(Path(directory) / "x_audit.csv", "a,b\n1,2\n")
            with self.assertRaisesRegex(ValueError, "header"):
                quietly(read_audit, directory)

    def test_no_audit_files(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(FileNotFoundError):
                read_audit(directory)

    def test_loads_into_an_empty_audit_table_without_committing(self):
        with tempfile.TemporaryDirectory() as directory:
            write_run(Path(directory))
            connection = FakeConnection()

            rows = quietly(load_audit, directory, connection)

        self.assertEqual(connection.table_counts['"AUDIT"'], len(rows))
        self.assertEqual(connection.commits, 0)

    def test_a_non_empty_audit_table_is_not_loaded(self):
        with tempfile.TemporaryDirectory() as directory:
            write_run(Path(directory))
            connection = FakeConnection()
            connection.table_counts['"AUDIT"'] = 5

            with self.assertRaisesRegex(RuntimeError, "already contains data"):
                quietly(load_audit, directory, connection)

        self.assertEqual(connection.inserted, [])


class AutomatedAuditPhaseTests(unittest.TestCase):
    """python/validation/audit.py: visibility 1, load, commit, audit query."""

    def run_phase(self, connection, directory):
        calls = []
        with mock.patch.object(audit, "run_visibility_query",
                               lambda c, n: calls.append(f"visibility {n}")), \
             mock.patch.object(audit, "run_audit_query",
                               lambda c: calls.append(("audit", c.commits)) or [("t", None, "OK", "d")]):
            rows = quietly(audit.run_automated_audit, connection, directory)
        return calls, rows

    def test_phase_order_and_the_load_is_committed_before_the_query(self):
        with tempfile.TemporaryDirectory() as directory:
            write_run(Path(directory))
            connection = FakeConnection()

            calls, rows = self.run_phase(connection, directory)

        self.assertEqual(calls, ["visibility 1", ("audit", 1)])
        self.assertEqual(connection.table_counts['"AUDIT"'], 7)
        self.assertEqual(rows, [("t", None, "OK", "d")])

    def test_the_phase_can_run_again_and_replaces_the_audit_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            write_run(Path(directory))
            connection = FakeConnection()

            self.run_phase(connection, directory)
            calls, _ = self.run_phase(connection, directory)

        self.assertEqual(connection.table_counts['"AUDIT"'], 7)
        self.assertEqual(connection.statements.count('DELETE FROM "AUDIT"'), 2)
        self.assertEqual(calls, ["visibility 1", ("audit", 2)])

    def test_a_failed_load_is_rolled_back_and_the_query_not_run(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_run(root)
            for path in root.rglob("*_audit.csv"):
                if "Batch3" in path.as_posix():
                    path.unlink()
            connection = FakeConnection()

            with self.assertRaisesRegex(ValueError, "all three batches"):
                self.run_phase(connection, directory)

        self.assertEqual(connection.rollbacks, 1)
        self.assertEqual(connection.commits, 0)


if __name__ == "__main__":
    unittest.main()
