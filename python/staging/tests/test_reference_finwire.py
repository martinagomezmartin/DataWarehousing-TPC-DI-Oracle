import tempfile
import unittest
from pathlib import Path

from python.staging.finwire.load_finwire import load_finwire
from python.staging.finwire.parse_finwire import (
    FINWIRE_LAYOUTS,
    parse_finwire_record,
)
from python.staging.reference.load_reference import (
    REFERENCE_TABLES,
    load_reference_file,
    load_reference_data,
    parse_reference_file,
)


class FakeCursor:
    def __init__(self):
        self.calls = []
        self.closed = False

    def executemany(self, statement, records):
        self.calls.append((statement, list(records)))

    def close(self):
        self.closed = True


class FakeConnection:
    def __init__(self):
        self.fake_cursor = FakeCursor()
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
                list(parse_reference_file(path, expected_fields=3)),
                [("AA", "  Miscellaneous ", "FN")],
            )

            path.write_text("AA||FN\n", encoding="utf-8")
            self.assertEqual(
                list(parse_reference_file(path, expected_fields=3)),
                [("AA", None, "FN")],
            )

    def test_reference_loader_inserts_only_source_columns(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "TradeType.txt"
            path.write_text("TMB|Market Buy|0|1\n", encoding="utf-8")
            connection = FakeConnection()

            self.assertEqual(load_reference_file(path, "TradeType", connection), 1)

            statement, rows = connection.fake_cursor.calls[0]
            self.assertNotIn("CDC_FLAG", statement)
            self.assertNotIn("CDC_DSN", statement)
            self.assertEqual(rows, [("TMB", "Market Buy", "0", "1")])
            self.assertEqual(connection.commits, 1)
            self.assertEqual(connection.rollbacks, 0)
            self.assertFalse(connection.closed)

    def test_batch_loader_loads_all_reference_sources_in_one_transaction(self):
        with tempfile.TemporaryDirectory() as directory:
            batch_directory = Path(directory)
            for name, (_, columns) in REFERENCE_TABLES.items():
                fields = ["x"] * len(columns)
                (batch_directory / f"{name}.txt").write_text(
                    "|".join(fields) + "\n", encoding="utf-8"
                )
            connection = FakeConnection()

            counts = load_reference_data(batch_directory, connection)

            self.assertEqual(counts, {name: 1 for name in REFERENCE_TABLES})
            self.assertEqual(len(connection.fake_cursor.calls), 6)
            self.assertEqual(connection.commits, 1)
            self.assertEqual(connection.rollbacks, 0)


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
            self.assertEqual(len(connection.fake_cursor.calls), 2)
            self.assertIn("STG_FINWIRE_RAW", connection.fake_cursor.calls[0][0])
            self.assertIn("STG_FINWIRE_CMP", connection.fake_cursor.calls[1][0])
            self.assertNotIn("CDC_FLAG", connection.fake_cursor.calls[0][0])
            self.assertNotIn("CDC_DSN", connection.fake_cursor.calls[0][0])
            self.assertNotIn("CDC_FLAG", connection.fake_cursor.calls[1][0])
            self.assertNotIn("CDC_DSN", connection.fake_cursor.calls[1][0])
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


if __name__ == "__main__":
    unittest.main()
