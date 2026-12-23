"""Parsing and loading tests for the reference files and the FINWIRE files."""

import tempfile
import unittest
from pathlib import Path

from python.staging.finwire.load_finwire import (
    FINWIRE_TABLES,
    load_finwire,
    load_finwire_directory,
)
from python.staging.finwire.parse_finwire import (
    FINWIRE_LAYOUTS,
    parse_finwire_record,
)
from python.staging.load_delimited import parse_delimited_file
from python.staging.tests.fakes import FakeConnection


def make_finwire_record(record_type, company_width=None):
    fields, variable_widths = FINWIRE_LAYOUTS[record_type]
    widths = (
        [width or company_width for _, width in fields]
        if variable_widths
        else [width for _, width in fields]
    )
    values = [" " * width for width in widths]
    values[0] = "20200101-000000"
    values[1] = record_type
    if record_type == "CMP":
        values[2] = "Example".ljust(60)
    if variable_widths:
        values[-1] = "1234567890" if company_width == 10 else "Example Company".ljust(60)
    return "".join(values)


class ReferenceParsingTests(unittest.TestCase):
    def test_empty_fields_become_none_and_whitespace_is_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Industry.txt"
            path.write_text("AA|  Miscellaneous |FN\n", encoding="utf-8")

            self.assertEqual(
                list(parse_delimited_file(path, "|", expected_fields=3)),
                [("AA", "  Miscellaneous ", "FN")],
            )

            path.write_text("AA||FN\n", encoding="utf-8")
            self.assertEqual(
                list(parse_delimited_file(path, "|", expected_fields=3)),
                [("AA", None, "FN")],
            )


class FinwireParsingTests(unittest.TestCase):
    def test_record_types_and_variable_company_widths(self):
        for record_type in FINWIRE_LAYOUTS:
            widths = (10, 60) if record_type in {"SEC", "FIN"} else (None,)
            for company_width in widths:
                with self.subTest(record_type=record_type, width=company_width):
                    record = make_finwire_record(record_type, company_width)
                    parsed_type, fields = parse_finwire_record(record)
                    self.assertEqual(parsed_type, record_type)
                    self.assertEqual(fields[0], "20200101-000000")
                    self.assertEqual(fields[1], record_type)
                    if company_width is None:
                        self.assertEqual(len(record), 543)
                        self.assertEqual(fields[2], "Example".ljust(60))
                        self.assertIsNone(fields[-1])
                    else:
                        expected_length = (
                            160 + company_width
                            if record_type == "SEC"
                            else 186 + company_width
                        )
                        self.assertEqual(len(record), expected_length)
                        expected_company = (
                            "1234567890"
                            if company_width == 10
                            else "Example Company".ljust(60)
                        )
                        self.assertEqual(fields[-1], expected_company)

    def test_blank_finwire_field_becomes_none(self):
        record = make_finwire_record("CMP")
        parsed_type, fields = parse_finwire_record(record)

        self.assertEqual(parsed_type, "CMP")
        self.assertIsNone(fields[3])

    def test_malformed_record_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "expected"):
            parse_finwire_record(make_finwire_record("SEC", 10)[:-1])

    def test_loader_stages_raw_and_typed_rows_and_checks_counts(self):
        record = make_finwire_record("CMP")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "FINWIRE2020Q1"
            path.write_text(record + "\n", encoding="utf-8")
            connection = FakeConnection()

            counts = load_finwire(path, connection=connection, batch_size=1)

            self.assertEqual(counts, {"CMP": 1, "SEC": 0, "FIN": 0})
            statements = [statement for statement, _ in connection.inserted]
            self.assertEqual(len(statements), 2)
            self.assertIn("STG_FINWIRE_RAW", statements[0])
            self.assertIn("STG_FINWIRE_CMP", statements[1])
            for statement in statements:
                self.assertNotIn("CDC_FLAG", statement)
                self.assertNotIn("CDC_DSN", statement)
            self.assertEqual(connection.commits, 1)
            self.assertEqual(connection.rollbacks, 0)

    def test_loader_rolls_back_malformed_source_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "FINWIRE2020Q1"
            path.write_text("invalid\n", encoding="utf-8")
            connection = FakeConnection()

            with self.assertRaisesRegex(ValueError, "FINWIRE2020Q1:1"):
                load_finwire(path, connection=connection)

            self.assertEqual(connection.commits, 0)
            self.assertEqual(connection.rollbacks, 1)

    def test_directory_load_empties_the_tables_first(self):
        with tempfile.TemporaryDirectory() as directory:
            batch_directory = Path(directory)
            for name in ("FINWIRE2020Q2", "FINWIRE2020Q1"):
                (batch_directory / name).write_text(
                    make_finwire_record("CMP") + "\n", encoding="utf-8"
                )
            (batch_directory / "FINWIRE2020Q1_audit.csv").write_text("x\n")
            connection = FakeConnection()
            connection.table_counts["STG_FINWIRE_CMP"] = 5  # a previous run

            counts = load_finwire_directory(batch_directory, connection)

            self.assertEqual(list(counts), ["FINWIRE2020Q1", "FINWIRE2020Q2"])
            self.assertEqual(
                connection.statements[:4],
                [f"TRUNCATE TABLE {table}" for table in FINWIRE_TABLES],
            )
            self.assertEqual(connection.table_counts["STG_FINWIRE_CMP"], 2)
            self.assertEqual(connection.table_counts["STG_FINWIRE_RAW"], 2)



if __name__ == "__main__":
    unittest.main()
