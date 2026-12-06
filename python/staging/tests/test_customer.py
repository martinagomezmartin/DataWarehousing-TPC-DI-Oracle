import re
import tempfile
import unittest
from pathlib import Path

from python.staging.customer.load_customer import (
    CUSTOMER_TABLES,
    load_customer_data,
    load_customer_file,
    parse_delimited_file,
)
from python.staging.customer.parse_customer_mgmt import (
    CUSTOMER_MGMT_COLUMNS,
    parse_customer_mgmt_file,
)


class FakeCursor:
    """Records statements and keeps a row count per table, like Oracle would."""

    def __init__(self, table_counts):
        self.table_counts = table_counts
        self.calls = []
        self.last_count = None
        self.closed = False

    def execute(self, statement):
        self.calls.append((statement, None))
        delete = re.match(r"DELETE FROM (\w+)", statement)
        if delete:
            self.table_counts[delete.group(1)] = 0
            return
        count = re.match(r"SELECT COUNT\(\*\) FROM (\w+)", statement)
        if count:
            self.last_count = self.table_counts.get(count.group(1), 0)

    def fetchone(self):
        return (self.last_count,)

    def executemany(self, statement, records):
        records = list(records)
        self.calls.append((statement, records))
        table = re.match(r"INSERT INTO (\w+)", statement).group(1)
        self.table_counts[table] = self.table_counts.get(table, 0) + len(records)

    def close(self):
        self.closed = True


class FakeConnection:
    def __init__(self):
        self.table_counts = {}
        self.fake_cursor = FakeCursor(self.table_counts)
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

    def inserts(self, table_name):
        return [
            records for statement, records in self.fake_cursor.calls
            if statement.startswith(f"INSERT INTO {table_name} ")
        ]


CUSTOMER_MGMT_XML = """<?xml version="1.0" encoding="UTF-8"?>
<TPCDI:Actions xmlns:TPCDI="http://www.tpc.org/tpc-di">
  <TPCDI:Action ActionType="NEW" ActionTS="2007-07-07T16:07:49">
    <Customer C_ID="0" C_TAX_ID="923-54-6498" C_GNDR="F" C_TIER="3" C_DOB="1940-12-02">
      <Name>
        <C_L_NAME>Joannis</C_L_NAME>
        <C_F_NAME>Adara</C_F_NAME>
        <C_M_NAME/>
      </Name>
      <ContactInfo>
        <C_PHONE_1>
          <C_CTRY_CODE>1</C_CTRY_CODE>
          <C_AREA_CODE>872</C_AREA_CODE>
          <C_LOCAL>523-8928</C_LOCAL>
          <C_EXT/>
        </C_PHONE_1>
      </ContactInfo>
      <Account CA_ID="0" CA_TAX_ST="1">
        <CA_B_ID>10180</CA_B_ID>
        <CA_NAME> Padded name</CA_NAME>
      </Account>
      <Account CA_ID="1" CA_TAX_ST="2">
        <CA_B_ID>10181</CA_B_ID>
        <CA_NAME/>
      </Account>
    </Customer>
  </TPCDI:Action>
  <TPCDI:Action ActionType="UPDCUST" ActionTS="2007-07-17T03:58:34">
    <Customer C_ID="0">
      <Address>
        <C_ADLINE2/>
        <C_CITY>Augusta</C_CITY>
      </Address>
    </Customer>
  </TPCDI:Action>
  <TPCDI:Action ActionType="INACT" ActionTS="2007-07-18T22:54:01">
    <Customer C_ID="11">
    </Customer>
  </TPCDI:Action>
</TPCDI:Actions>
"""


def row_as_dict(row):
    return dict(zip(CUSTOMER_MGMT_COLUMNS, row))


def write_delimited_source(directory, source_name, rows=1):
    _, file_name, delimiter, columns = CUSTOMER_TABLES[source_name]
    line = delimiter.join(["x"] * len(columns)) + "\n"
    (directory / file_name).write_text(line * rows, encoding="utf-8")


class DelimitedParsingTests(unittest.TestCase):
    def test_csv_quoting_empty_fields_and_whitespace(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "HR.csv"
            path.write_text(
                '0,211, Ozkan ,Douglas,,647,"Toys ""R"" Us",,(726) 088-3331\r\n',
                encoding="utf-8",
            )

            self.assertEqual(
                list(parse_delimited_file(path, ",", expected_fields=9)),
                [(
                    "0", "211", " Ozkan ", "Douglas", None, "647",
                    'Toys "R" Us', None, "(726) 088-3331",
                )],
            )

    def test_wrong_field_count_is_rejected_with_line_number(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Account.txt"
            path.write_text("I|1|2\n", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "Account.txt:1: expected 8"):
                list(parse_delimited_file(path, "|", expected_fields=8))

    def test_cdc_fields_are_kept_for_incremental_files(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Account.txt"
            path.write_text("I|12860|9008|11473|4728||1|ACTV\n", encoding="utf-8")
            connection = FakeConnection()

            self.assertEqual(load_customer_file(path, "Account", connection), 1)

            (rows,) = connection.inserts("STG_ACCOUNT")
            statement = connection.fake_cursor.calls[1][0]
            self.assertIn("CDC_FLAG", statement)
            self.assertIn("CDC_DSN", statement)
            self.assertEqual(
                rows, [("I", "12860", "9008", "11473", "4728", None, "1", "ACTV")]
            )
            self.assertEqual(connection.commits, 1)
            self.assertFalse(connection.closed)


class CustomerMgmtParsingTests(unittest.TestCase):
    def parse(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "CustomerMgmt.xml"
            path.write_text(CUSTOMER_MGMT_XML, encoding="utf-8")
            return [row_as_dict(row) for row in parse_customer_mgmt_file(path)]

    def test_one_row_per_account_and_per_action_without_account(self):
        rows = self.parse()

        self.assertEqual(
            [(row["ACTIONTYPE"], row["CA_ID"]) for row in rows],
            [("NEW", "0"), ("NEW", "1"), ("UPDCUST", None), ("INACT", None)],
        )
        self.assertEqual(rows[0]["C_L_NAME"], "Joannis")
        self.assertEqual(rows[1]["C_L_NAME"], "Joannis")
        self.assertEqual(rows[0]["C_PHONE_1_AREA_CODE"], "872")

    def test_empty_elements_become_none_and_whitespace_is_preserved(self):
        new_account, empty_name_account = self.parse()[:2]

        self.assertIsNone(new_account["C_M_NAME"])
        self.assertIsNone(new_account["C_PHONE_1_EXT"])
        self.assertEqual(new_account["CA_NAME"], " Padded name")
        self.assertIsNone(empty_name_account["CA_NAME"])

    def test_present_fields_separate_omitted_and_empty_values(self):
        update = self.parse()[2]
        present = update["PRESENT_FIELDS"].split(",")

        self.assertIsNone(update["C_ADLINE2"])
        self.assertIn("C_ADLINE2", present)
        self.assertIsNone(update["C_ADLINE1"])
        self.assertNotIn("C_ADLINE1", present)
        self.assertEqual(update["C_CITY"], "Augusta")

    def test_action_without_customer_id_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "CustomerMgmt.xml"
            path.write_text(
                CUSTOMER_MGMT_XML.replace('C_ID="11"', ""), encoding="utf-8"
            )

            with self.assertRaisesRegex(ValueError, "action 3: Customer is missing C_ID"):
                list(parse_customer_mgmt_file(path))


class CustomerBatchLoaderTests(unittest.TestCase):
    def test_historical_batch_loads_xml_hr_prospect_and_batch_date(self):
        with tempfile.TemporaryDirectory() as directory:
            batch_directory = Path(directory)
            (batch_directory / "CustomerMgmt.xml").write_text(
                CUSTOMER_MGMT_XML, encoding="utf-8"
            )
            for source_name in ("HR", "Prospect", "BatchDate"):
                write_delimited_source(batch_directory, source_name)
            connection = FakeConnection()

            counts = load_customer_data(batch_directory, connection, batch_size=2)

            self.assertEqual(
                counts,
                {"CustomerMgmt": 4, "HR": 1, "Prospect": 1, "BatchDate": 1},
            )
            self.assertEqual(
                [len(rows) for rows in connection.inserts("STG_CUSTOMER_MGMT")],
                [2, 2],
            )
            self.assertEqual(connection.commits, 1)
            self.assertEqual(connection.rollbacks, 0)

    def test_incremental_batch_loads_customer_and_account(self):
        with tempfile.TemporaryDirectory() as directory:
            batch_directory = Path(directory)
            for source_name in ("Customer", "Account", "Prospect", "BatchDate"):
                write_delimited_source(batch_directory, source_name)
            connection = FakeConnection()

            counts = load_customer_data(batch_directory, connection)

            self.assertEqual(
                counts,
                {"Customer": 1, "Account": 1, "Prospect": 1, "BatchDate": 1},
            )
            self.assertEqual(connection.commits, 1)

    def test_reloading_a_batch_replaces_previous_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            batch_directory = Path(directory)
            for source_name in ("Customer", "Account", "BatchDate"):
                write_delimited_source(batch_directory, source_name)
            write_delimited_source(batch_directory, "Prospect", rows=3)
            connection = FakeConnection()

            load_customer_data(batch_directory, connection)
            load_customer_data(batch_directory, connection)

            self.assertEqual(connection.table_counts["STG_PROSPECT"], 3)
            first_statement = connection.fake_cursor.calls[0][0]
            self.assertEqual(first_statement, "DELETE FROM STG_CUSTOMER")

    def test_row_count_mismatch_in_table_rolls_back(self):
        with tempfile.TemporaryDirectory() as directory:
            batch_directory = Path(directory)
            for source_name in ("Customer", "Account", "Prospect", "BatchDate"):
                write_delimited_source(batch_directory, source_name)
            connection = FakeConnection()
            connection.fake_cursor.fetchone = lambda: (0,)

            with self.assertRaisesRegex(RuntimeError, "row-count validation failed"):
                load_customer_data(batch_directory, connection)

            self.assertEqual(connection.commits, 0)
            self.assertEqual(connection.rollbacks, 1)

    def test_missing_file_is_reported_before_loading(self):
        with tempfile.TemporaryDirectory() as directory:
            batch_directory = Path(directory)
            write_delimited_source(batch_directory, "Customer")
            connection = FakeConnection()

            with self.assertRaisesRegex(FileNotFoundError, "Account.txt"):
                load_customer_data(batch_directory, connection)

            self.assertEqual(connection.fake_cursor.calls, [])

    def test_malformed_file_rolls_back_the_whole_batch(self):
        with tempfile.TemporaryDirectory() as directory:
            batch_directory = Path(directory)
            for source_name in ("Customer", "Prospect", "BatchDate"):
                write_delimited_source(batch_directory, source_name)
            (batch_directory / "Account.txt").write_text("I|1\n", encoding="utf-8")
            connection = FakeConnection()

            with self.assertRaisesRegex(ValueError, "Account.txt:1"):
                load_customer_data(batch_directory, connection)

            self.assertEqual(connection.commits, 0)
            self.assertEqual(connection.rollbacks, 1)


if __name__ == "__main__":
    unittest.main()
