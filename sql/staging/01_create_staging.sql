-- Staging area: one table per source file (Clause 2.2), loaded as is.
--
-- Rules for every STG_ table:
--   * every column is VARCHAR2: no typing, no trimming, no business rule;
--     empty fields are stored as NULL;
--   * column names are the field names of Clause 2.2, in file order;
--   * a table holds one batch at a time: it is truncated before each load;
--   * no keys or constraints: the warehouse transformations check the data.
--
-- Which batch delivers each file, and whether its rows start with the CDC
-- columns (CDC_FLAG 'I' insert / 'U' update, CDC_DSN sequence number):
--
--   Table                  Source file            Batch1   Batch2/3   CDC in 2/3
--   ---------------------  ---------------------  -------  ---------  ----------
--   STG_DATE               Date.txt               yes      -          -
--   STG_TIME               Time.txt               yes      -          -
--   STG_INDUSTRY           Industry.txt           yes      -          -
--   STG_STATUS_TYPE        StatusType.txt         yes      -          -
--   STG_TAX_RATE           TaxRate.txt            yes      -          -
--   STG_TRADE_TYPE         TradeType.txt          yes      -          -
--   STG_HR                 HR.csv                 yes      -          -
--   STG_FINWIRE_*          FINWIRE<year>Q<n>      yes      -          -
--   STG_CUSTOMER_MGMT      CustomerMgmt.xml       yes      -          -
--   STG_TRADE_HISTORY      TradeHistory.txt       yes      -          -
--   STG_BATCH_DATE         BatchDate.txt          yes      yes        no
--   STG_PROSPECT           Prospect.csv           yes      yes        no (full file each batch)
--   STG_CUSTOMER           Customer.txt           -        yes        yes
--   STG_ACCOUNT            Account.txt            -        yes        yes
--   STG_TRADE              Trade.txt              yes      yes        yes
--   STG_CASH_TRANSACTION   CashTransaction.txt    yes      yes        yes
--   STG_HOLDING_HISTORY    HoldingHistory.txt     yes      yes        yes
--   STG_WATCH_HISTORY      WatchHistory.txt       yes      yes        yes
--   STG_DAILY_MARKET       DailyMarket.txt        yes      yes        yes
--
-- Tables with CDC columns keep them NULL when Batch1 is loaded.
-- The file definitions used by the loader are in python/staging/sources.py.


-- ===========================================================================
-- 1. Reference data (Batch1 only)
-- ===========================================================================

CREATE TABLE STG_DATE (
    SK_DATEID VARCHAR2(11),
    DATEVALUE VARCHAR2(20),
    DATEDESC VARCHAR2(30),
    CALENDARYEARID VARCHAR2(4),
    CALENDARYEARDESC VARCHAR2(20),
    CALENDARQTRID VARCHAR2(5),
    CALENDARQTRDESC VARCHAR2(20),
    CALENDARMONTHID VARCHAR2(6),
    CALENDARMONTHDESC VARCHAR2(20),
    CALENDARWEEKID VARCHAR2(6),
    CALENDARWEEKDESC VARCHAR2(20),
    DAYOFWEEKNUM VARCHAR2(1),
    DAYOFWEEKDESC VARCHAR2(10),
    FISCALYEARID VARCHAR2(4),
    FISCALYEARDESC VARCHAR2(20),
    FISCALQTRID VARCHAR2(5),
    FISCALQTRDESC VARCHAR2(20),
    HOLIDAYFLAG VARCHAR2(5)
);

CREATE TABLE STG_TIME (
    SK_TIMEID VARCHAR2(11),
    TIMEVALUE VARCHAR2(20),
    HOURID VARCHAR2(2),
    HOURDESC VARCHAR2(20),
    MINUTEID VARCHAR2(2),
    MINUTEDESC VARCHAR2(20),
    SECONDID VARCHAR2(2),
    SECONDDESC VARCHAR2(20),
    MARKETHOURSFLAG VARCHAR2(5),
    OFFICEHOURSFLAG VARCHAR2(5)
);

CREATE TABLE STG_INDUSTRY (
    IN_ID VARCHAR2(2),
    IN_NAME VARCHAR2(50),
    IN_SC_ID VARCHAR2(4)
);

CREATE TABLE STG_STATUS_TYPE (
    ST_ID VARCHAR2(4),
    ST_NAME VARCHAR2(10)
);

CREATE TABLE STG_TAX_RATE (
    TX_ID VARCHAR2(4),
    TX_NAME VARCHAR2(100),
    TX_RATE VARCHAR2(20)
);

CREATE TABLE STG_TRADE_TYPE (
    TT_ID VARCHAR2(3),
    TT_NAME VARCHAR2(50),
    TT_IS_SELL VARCHAR2(1),
    TT_IS_MRKT VARCHAR2(1)
);

-- HR.csv: the employees; brokers (job code 314) become DimBroker.
CREATE TABLE STG_HR (
    EMPLOYEEID VARCHAR2(11),
    MANAGERID VARCHAR2(11),
    EMPLOYEEFIRSTNAME VARCHAR2(30),
    EMPLOYEELASTNAME VARCHAR2(30),
    EMPLOYEEMI VARCHAR2(1),
    EMPLOYEEJOBCODE VARCHAR2(3),
    EMPLOYEEBRANCH VARCHAR2(30),
    EMPLOYEEOFFICE VARCHAR2(10),
    EMPLOYEEPHONE VARCHAR2(14)
);


-- ===========================================================================
-- 2. FINWIRE (Batch1 only): fixed-width records of three types.
--    The original record is kept in STG_FINWIRE_RAW; the parsed fields go to
--    one table per record type (CMP companies, SEC securities, FIN financials).
-- ===========================================================================

CREATE TABLE STG_FINWIRE_RAW (
    SOURCE_FILE VARCHAR2(50),
    RECORD_TYPE VARCHAR2(3),
    RAW_RECORD VARCHAR2(1000)
);

CREATE TABLE STG_FINWIRE_CMP (
    PTS VARCHAR2(15),
    RECTYPE VARCHAR2(3),
    COMPANYNAME VARCHAR2(60),
    CIK VARCHAR2(10),
    STATUS VARCHAR2(4),
    INDUSTRYID VARCHAR2(2),
    SPRATING VARCHAR2(4),
    FOUNDINGDATE VARCHAR2(8),
    ADDRLINE1 VARCHAR2(80),
    ADDRLINE2 VARCHAR2(80),
    POSTALCODE VARCHAR2(12),
    CITY VARCHAR2(25),
    STATEPROVINCE VARCHAR2(20),
    COUNTRY VARCHAR2(24),
    CEONAME VARCHAR2(46),
    DESCRIPTION VARCHAR2(150)
);

CREATE TABLE STG_FINWIRE_SEC (
    PTS VARCHAR2(15),
    RECTYPE VARCHAR2(3),
    SYMBOL VARCHAR2(15),
    ISSUETYPE VARCHAR2(6),
    STATUS VARCHAR2(4),
    NAME VARCHAR2(70),
    EXID VARCHAR2(6),
    SHOUT VARCHAR2(13),
    FIRSTTRADEDATE VARCHAR2(8),
    FIRSTTRADEEXCHG VARCHAR2(8),
    DIVIDEND VARCHAR2(12),
    CONAMEORCIK VARCHAR2(60)
);

CREATE TABLE STG_FINWIRE_FIN (
    PTS VARCHAR2(15),
    RECTYPE VARCHAR2(3),
    YEAR VARCHAR2(4),
    QUARTER VARCHAR2(1),
    QTRSTARTDATE VARCHAR2(8),
    POSTINGDATE VARCHAR2(8),
    REVENUE VARCHAR2(17),
    EARNINGS VARCHAR2(17),
    EPS VARCHAR2(12),
    DILUTEDEPS VARCHAR2(12),
    MARGIN VARCHAR2(12),
    INVENTORY VARCHAR2(17),
    ASSETS VARCHAR2(17),
    LIABILITIES VARCHAR2(17),
    SHOUT VARCHAR2(13),
    DILUTEDSHOUT VARCHAR2(13),
    CONAMEORCIK VARCHAR2(60)
);


-- ===========================================================================
-- 3. Customers, accounts and prospects
-- ===========================================================================

-- BatchDate.txt: the date of the batch (every batch).
CREATE TABLE STG_BATCH_DATE (
    BATCHDATE VARCHAR2(10)
);

-- CustomerMgmt.xml (Batch1 only): one row per Action and Account.
-- PRESENT_FIELDS lists the customer/account fields present in the XML, so an
-- omitted field (keep current value) differs from an empty element (NULL):
-- Oracle stores '' as NULL, so the two cannot be told apart otherwise.
CREATE TABLE STG_CUSTOMER_MGMT (
    ACTIONTYPE VARCHAR2(9),
    ACTIONTS VARCHAR2(19),
    C_ID VARCHAR2(11),
    C_TAX_ID VARCHAR2(20),
    C_GNDR VARCHAR2(1),
    C_TIER VARCHAR2(1),
    C_DOB VARCHAR2(10),
    C_L_NAME VARCHAR2(25),
    C_F_NAME VARCHAR2(20),
    C_M_NAME VARCHAR2(1),
    C_ADLINE1 VARCHAR2(80),
    C_ADLINE2 VARCHAR2(80),
    C_ZIPCODE VARCHAR2(12),
    C_CITY VARCHAR2(25),
    C_STATE_PROV VARCHAR2(20),
    C_CTRY VARCHAR2(24),
    C_PRIM_EMAIL VARCHAR2(50),
    C_ALT_EMAIL VARCHAR2(50),
    C_PHONE_1_CTRY_CODE VARCHAR2(3),
    C_PHONE_1_AREA_CODE VARCHAR2(3),
    C_PHONE_1_LOCAL VARCHAR2(10),
    C_PHONE_1_EXT VARCHAR2(5),
    C_PHONE_2_CTRY_CODE VARCHAR2(3),
    C_PHONE_2_AREA_CODE VARCHAR2(3),
    C_PHONE_2_LOCAL VARCHAR2(10),
    C_PHONE_2_EXT VARCHAR2(5),
    C_PHONE_3_CTRY_CODE VARCHAR2(3),
    C_PHONE_3_AREA_CODE VARCHAR2(3),
    C_PHONE_3_LOCAL VARCHAR2(10),
    C_PHONE_3_EXT VARCHAR2(5),
    C_LCL_TX_ID VARCHAR2(4),
    C_NAT_TX_ID VARCHAR2(4),
    CA_ID VARCHAR2(11),
    CA_TAX_ST VARCHAR2(1),
    CA_B_ID VARCHAR2(11),
    CA_NAME VARCHAR2(50),
    PRESENT_FIELDS VARCHAR2(1000)
);

-- Customer.txt (Batch2/3 only, CDC): replaces CustomerMgmt.xml.
CREATE TABLE STG_CUSTOMER (
    CDC_FLAG VARCHAR2(1),
    CDC_DSN VARCHAR2(12),
    C_ID VARCHAR2(11),
    C_TAX_ID VARCHAR2(20),
    C_ST_ID VARCHAR2(4),
    C_L_NAME VARCHAR2(25),
    C_F_NAME VARCHAR2(20),
    C_M_NAME VARCHAR2(1),
    C_GNDR VARCHAR2(1),
    C_TIER VARCHAR2(1),
    C_DOB VARCHAR2(10),
    C_ADLINE1 VARCHAR2(80),
    C_ADLINE2 VARCHAR2(80),
    C_ZIPCODE VARCHAR2(12),
    C_CITY VARCHAR2(25),
    C_STATE_PROV VARCHAR2(20),
    C_CTRY VARCHAR2(24),
    C_CTRY_1 VARCHAR2(3),
    C_AREA_1 VARCHAR2(3),
    C_LOCAL_1 VARCHAR2(10),
    C_EXT_1 VARCHAR2(5),
    C_CTRY_2 VARCHAR2(3),
    C_AREA_2 VARCHAR2(3),
    C_LOCAL_2 VARCHAR2(10),
    C_EXT_2 VARCHAR2(5),
    C_CTRY_3 VARCHAR2(3),
    C_AREA_3 VARCHAR2(3),
    C_LOCAL_3 VARCHAR2(10),
    C_EXT_3 VARCHAR2(5),
    C_EMAIL_1 VARCHAR2(50),
    C_EMAIL_2 VARCHAR2(50),
    C_LCL_TX_ID VARCHAR2(4),
    C_NAT_TX_ID VARCHAR2(4)
);

-- Account.txt (Batch2/3 only, CDC): replaces CustomerMgmt.xml.
CREATE TABLE STG_ACCOUNT (
    CDC_FLAG VARCHAR2(1),
    CDC_DSN VARCHAR2(12),
    CA_ID VARCHAR2(11),
    CA_B_ID VARCHAR2(11),
    CA_C_ID VARCHAR2(11),
    CA_NAME VARCHAR2(50),
    CA_TAX_ST VARCHAR2(1),
    CA_ST_ID VARCHAR2(4)
);

-- Prospect.csv (every batch, no CDC): the full list of prospects each time.
CREATE TABLE STG_PROSPECT (
    AGENCYID VARCHAR2(30),
    LASTNAME VARCHAR2(30),
    FIRSTNAME VARCHAR2(30),
    MIDDLEINITIAL VARCHAR2(1),
    GENDER VARCHAR2(1),
    ADDRESSLINE1 VARCHAR2(80),
    ADDRESSLINE2 VARCHAR2(80),
    POSTALCODE VARCHAR2(12),
    CITY VARCHAR2(25),
    STATE VARCHAR2(20),
    COUNTRY VARCHAR2(24),
    PHONE VARCHAR2(30),
    INCOME VARCHAR2(9),
    NUMBERCARS VARCHAR2(2),
    NUMBERCHILDREN VARCHAR2(2),
    MARITALSTATUS VARCHAR2(1),
    AGE VARCHAR2(3),
    CREDITRATING VARCHAR2(4),
    OWNORRENTFLAG VARCHAR2(1),
    EMPLOYER VARCHAR2(30),
    NUMBERCREDITCARDS VARCHAR2(2),
    NETWORTH VARCHAR2(12)
);


-- ===========================================================================
-- 4. Trading and market data (CDC columns in Batch2/3, NULL in Batch1)
-- ===========================================================================

CREATE TABLE STG_TRADE (
    CDC_FLAG VARCHAR2(1),
    CDC_DSN VARCHAR2(12),
    T_ID VARCHAR2(15),
    T_DTS VARCHAR2(19),
    T_ST_ID VARCHAR2(4),
    T_TT_ID VARCHAR2(3),
    T_IS_CASH VARCHAR2(1),
    T_S_SYMB VARCHAR2(15),
    T_QTY VARCHAR2(6),
    T_BID_PRICE VARCHAR2(10),
    T_CA_ID VARCHAR2(11),
    T_EXEC_NAME VARCHAR2(49),
    T_TRADE_PRICE VARCHAR2(10),
    T_CHRG VARCHAR2(12),
    T_COMM VARCHAR2(12),
    T_TAX VARCHAR2(12)
);

-- TradeHistory.txt (Batch1 only, no CDC): the status changes of each trade.
CREATE TABLE STG_TRADE_HISTORY (
    TH_T_ID VARCHAR2(15),
    TH_DTS VARCHAR2(19),
    TH_ST_ID VARCHAR2(4)
);

CREATE TABLE STG_CASH_TRANSACTION (
    CDC_FLAG VARCHAR2(1),
    CDC_DSN VARCHAR2(12),
    CT_CA_ID VARCHAR2(11),
    CT_DTS VARCHAR2(19),
    CT_AMT VARCHAR2(12),
    CT_NAME VARCHAR2(100)
);

CREATE TABLE STG_HOLDING_HISTORY (
    CDC_FLAG VARCHAR2(1),
    CDC_DSN VARCHAR2(12),
    HH_H_T_ID VARCHAR2(15),
    HH_T_ID VARCHAR2(15),
    HH_BEFORE_QTY VARCHAR2(6),
    HH_AFTER_QTY VARCHAR2(6)
);

CREATE TABLE STG_WATCH_HISTORY (
    CDC_FLAG VARCHAR2(1),
    CDC_DSN VARCHAR2(12),
    W_C_ID VARCHAR2(11),
    W_S_SYMB VARCHAR2(15),
    W_DTS VARCHAR2(19),
    W_ACTION VARCHAR2(4)
);

CREATE TABLE STG_DAILY_MARKET (
    CDC_FLAG VARCHAR2(1),
    CDC_DSN VARCHAR2(12),
    DM_DATE VARCHAR2(10),
    DM_S_SYMB VARCHAR2(15),
    DM_CLOSE VARCHAR2(10),
    DM_HIGH VARCHAR2(10),
    DM_LOW VARCHAR2(10),
    DM_VOL VARCHAR2(12)
);
