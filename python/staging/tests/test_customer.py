"""Parsing tests for the customer sources: CustomerMgmt.xml and the CSV files.

The loading itself is tested in test_load_delimited.py and test_staging_main.py.
"""

import tempfile
import unittest
from pathlib import Path

from python.staging.customer.parse_customer_mgmt import (
    CUSTOMER_MGMT_COLUMNS,
    parse_customer_mgmt_file,
)
from python.staging.load_delimited import parse_delimited_file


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


if __name__ == "__main__":
    unittest.main()
