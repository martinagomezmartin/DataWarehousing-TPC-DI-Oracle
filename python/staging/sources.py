"""The delimited (TXT and CSV) source files and their staging tables.

Every TXT and CSV file of the Staging Area is described here and loaded by
python/staging/load_delimited.py. CustomerMgmt.xml and the FINWIRE files have
their own parsers (customer/ and finwire/).

Columns are listed in file order (Clause 2.2), without CDC_FLAG and CDC_DSN.
Files with cdc=True start with these two fields in the Incremental Update
batches (Batch2, Batch3) only; in Batch1 their CDC columns stay NULL.
"""

from dataclasses import dataclass


CDC_COLUMNS = ("CDC_FLAG", "CDC_DSN")


@dataclass(frozen=True)
class DelimitedSource:
    file_name: str
    table: str
    columns: tuple
    delimiter: str = "|"
    historical: bool = True   # present in Batch1
    incremental: bool = True  # present in Batch2 and Batch3
    cdc: bool = False         # starts with CDC_FLAG, CDC_DSN in Batch2 and Batch3

    def used_in(self, incremental):
        return self.incremental if incremental else self.historical

    def columns_for(self, incremental):
        """The columns of the file, in order, for a historical or incremental batch."""
        if incremental and self.cdc:
            return CDC_COLUMNS + self.columns
        return self.columns


def _reference(file_name, table, columns):
    """Reference files are only in Batch1 (Clause 4.6: not altered afterwards)."""
    return DelimitedSource(file_name, table, columns, incremental=False)


CUSTOMER_PHONE_COLUMNS = tuple(
    f"C_{part}_{number}"
    for number in (1, 2, 3)
    for part in ("CTRY", "AREA", "LOCAL", "EXT")
)

DELIMITED_SOURCES = (
    # Reference data (Batch1 only)
    _reference("Date.txt", "STG_DATE", (
        "SK_DATEID", "DATEVALUE", "DATEDESC", "CALENDARYEARID",
        "CALENDARYEARDESC", "CALENDARQTRID", "CALENDARQTRDESC",
        "CALENDARMONTHID", "CALENDARMONTHDESC", "CALENDARWEEKID",
        "CALENDARWEEKDESC", "DAYOFWEEKNUM", "DAYOFWEEKDESC",
        "FISCALYEARID", "FISCALYEARDESC", "FISCALQTRID",
        "FISCALQTRDESC", "HOLIDAYFLAG",
    )),
    _reference("Time.txt", "STG_TIME", (
        "SK_TIMEID", "TIMEVALUE", "HOURID", "HOURDESC", "MINUTEID",
        "MINUTEDESC", "SECONDID", "SECONDDESC", "MARKETHOURSFLAG",
        "OFFICEHOURSFLAG",
    )),
    _reference("Industry.txt", "STG_INDUSTRY", ("IN_ID", "IN_NAME", "IN_SC_ID")),
    _reference("StatusType.txt", "STG_STATUS_TYPE", ("ST_ID", "ST_NAME")),
    _reference("TaxRate.txt", "STG_TAX_RATE", ("TX_ID", "TX_NAME", "TX_RATE")),
    _reference("TradeType.txt", "STG_TRADE_TYPE", (
        "TT_ID", "TT_NAME", "TT_IS_SELL", "TT_IS_MRKT",
    )),

    # Customer and account data
    DelimitedSource("HR.csv", "STG_HR", (
        "EMPLOYEEID", "MANAGERID", "EMPLOYEEFIRSTNAME", "EMPLOYEELASTNAME",
        "EMPLOYEEMI", "EMPLOYEEJOBCODE", "EMPLOYEEBRANCH", "EMPLOYEEOFFICE",
        "EMPLOYEEPHONE",
    ), delimiter=",", incremental=False),
    DelimitedSource("Prospect.csv", "STG_PROSPECT", (
        "AGENCYID", "LASTNAME", "FIRSTNAME", "MIDDLEINITIAL", "GENDER",
        "ADDRESSLINE1", "ADDRESSLINE2", "POSTALCODE", "CITY", "STATE",
        "COUNTRY", "PHONE", "INCOME", "NUMBERCARS", "NUMBERCHILDREN",
        "MARITALSTATUS", "AGE", "CREDITRATING", "OWNORRENTFLAG",
        "EMPLOYER", "NUMBERCREDITCARDS", "NETWORTH",
    ), delimiter=","),
    DelimitedSource("BatchDate.txt", "STG_BATCH_DATE", ("BATCHDATE",)),
    DelimitedSource("Customer.txt", "STG_CUSTOMER", (
        "C_ID", "C_TAX_ID", "C_ST_ID", "C_L_NAME", "C_F_NAME", "C_M_NAME",
        "C_GNDR", "C_TIER", "C_DOB", "C_ADLINE1", "C_ADLINE2", "C_ZIPCODE",
        "C_CITY", "C_STATE_PROV", "C_CTRY", *CUSTOMER_PHONE_COLUMNS,
        "C_EMAIL_1", "C_EMAIL_2", "C_LCL_TX_ID", "C_NAT_TX_ID",
    ), historical=False, cdc=True),
    DelimitedSource("Account.txt", "STG_ACCOUNT", (
        "CA_ID", "CA_B_ID", "CA_C_ID", "CA_NAME", "CA_TAX_ST", "CA_ST_ID",
    ), historical=False, cdc=True),

    # Trading and transaction data
    DelimitedSource("Trade.txt", "STG_TRADE", (
        "T_ID", "T_DTS", "T_ST_ID", "T_TT_ID", "T_IS_CASH", "T_S_SYMB",
        "T_QTY", "T_BID_PRICE", "T_CA_ID", "T_EXEC_NAME",
        "T_TRADE_PRICE", "T_CHRG", "T_COMM", "T_TAX",
    ), cdc=True),
    DelimitedSource("TradeHistory.txt", "STG_TRADE_HISTORY", (
        "TH_T_ID", "TH_DTS", "TH_ST_ID",
    ), incremental=False),
    DelimitedSource("CashTransaction.txt", "STG_CASH_TRANSACTION", (
        "CT_CA_ID", "CT_DTS", "CT_AMT", "CT_NAME",
    ), cdc=True),
    DelimitedSource("HoldingHistory.txt", "STG_HOLDING_HISTORY", (
        "HH_H_T_ID", "HH_T_ID", "HH_BEFORE_QTY", "HH_AFTER_QTY",
    ), cdc=True),
    DelimitedSource("WatchHistory.txt", "STG_WATCH_HISTORY", (
        "W_C_ID", "W_S_SYMB", "W_DTS", "W_ACTION",
    ), cdc=True),
    DelimitedSource("DailyMarket.txt", "STG_DAILY_MARKET", (
        "DM_DATE", "DM_S_SYMB", "DM_CLOSE", "DM_HIGH", "DM_LOW", "DM_VOL",
    ), cdc=True),
)
