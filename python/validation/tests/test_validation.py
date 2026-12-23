import datetime
import re
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from python.staging.tests.fakes import FakeConnection
from python.validation.audit import audit_files, load_audit_table, parse_audit_file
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


class AuditFileTests(unittest.TestCase):
    def write(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def test_parses_typed_rows_and_skips_the_header(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Batch1_audit.csv"
            self.write(
                path,
                "DataSet, BatchID ,Date , Attribute , Value, DValue\n"
                "Batch,1,1950-01-01,FirstDay,,\n"
                "Generator,1,,ONE_YEAR_IN_MILLISECONDS,,31557600000\n"
                "DimBroker,1,,HR_BROKERS,4293,\n",
            )
            self.assertEqual(parse_audit_file(path), [
                ("Batch", 1, datetime.date(1950, 1, 1), "FirstDay", None, None),
                ("Generator", 1, None, "ONE_YEAR_IN_MILLISECONDS", None, Decimal("31557600000")),
                ("DimBroker", 1, None, "HR_BROKERS", 4293, None),
            ])

    def test_wrong_header_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "x_audit.csv"
            self.write(path, "a,b\n1,2\n")
            with self.assertRaisesRegex(ValueError, "header"):
                parse_audit_file(path)

    def test_finds_files_beside_and_inside_the_batches_and_loads_them(self):
        header = "DataSet,BatchID,Date,Attribute,Value,DValue\n"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write(root / "Generator_audit.csv", header + "Generator,1,,SF,,3.0\n")
            self.write(root / "Batch1_audit.csv", header + "Batch,1,1950-01-01,FirstDay,,\n")
            self.write(root / "Batch1" / "Prospect_audit.csv", header + "Prospect,1,,P_NEW,5,\n")
            self.write(root / "Batch1" / "Prospect.csv", "not an audit file\n")

            self.assertEqual(
                [path.relative_to(root).as_posix() for path in audit_files(root)],
                ["Batch1_audit.csv", "Generator_audit.csv", "Batch1/Prospect_audit.csv"],
            )
            connection = FakeConnection()
            self.assertEqual(load_audit_table(connection, root), 3)
            self.assertIn('TRUNCATE TABLE "AUDIT"', connection.statements)

    def test_no_audit_files(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(FileNotFoundError):
                load_audit_table(FakeConnection(), directory)


if __name__ == "__main__":
    unittest.main()
