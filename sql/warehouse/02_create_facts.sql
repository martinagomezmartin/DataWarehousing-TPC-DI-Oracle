-- Data warehouse: Financial, Prospect, fact tables and operational tables (Clause 3.2).
-- Same type rules as 01_create_dimensions.sql.

-- =========================
-- Financial and Prospect
-- =========================

CREATE TABLE Financial (
    SK_CompanyID       NUMBER(11)    NOT NULL,
    FI_YEAR            NUMBER(4)     NOT NULL,
    FI_QTR             NUMBER(1)     NOT NULL,
    FI_QTR_START_DATE  DATE          NOT NULL,
    FI_REVENUE         NUMBER(15,2)  NOT NULL,
    FI_NET_EARN        NUMBER(15,2)  NOT NULL,
    FI_BASIC_EPS       NUMBER(10,2)  NOT NULL,
    FI_DILUT_EPS       NUMBER(10,2)  NOT NULL,
    FI_MARGIN          NUMBER(10,2)  NOT NULL,
    FI_INVENTORY       NUMBER(15,2)  NOT NULL,
    FI_ASSETS          NUMBER(15,2)  NOT NULL,
    FI_LIABILITY       NUMBER(15,2)  NOT NULL,
    FI_OUT_BASIC       NUMBER(12)    NOT NULL,
    FI_OUT_DILUT       NUMBER(12)    NOT NULL
);

CREATE TABLE Prospect (
    AgencyID            VARCHAR2(30)  NOT NULL,
    SK_RecordDateID     NUMBER(11)    NOT NULL,
    SK_UpdateDateID     NUMBER(11)    NOT NULL,
    BatchID             NUMBER(5)     NOT NULL,
    IsCustomer          NUMBER(1)     NOT NULL,
    LastName            VARCHAR2(30)  NOT NULL,
    FirstName           VARCHAR2(30)  NOT NULL,
    MiddleInitial       VARCHAR2(1),
    Gender              VARCHAR2(1),
    AddressLine1        VARCHAR2(80),
    AddressLine2        VARCHAR2(80),
    PostalCode          VARCHAR2(12),
    City                VARCHAR2(25)  NOT NULL,
    State               VARCHAR2(20)  NOT NULL,
    Country             VARCHAR2(24),
    Phone               VARCHAR2(30),
    Income              NUMBER(9),
    NumberCars          NUMBER(2),
    NumberChildren      NUMBER(2),
    MaritalStatus       VARCHAR2(1),
    Age                 NUMBER(3),
    CreditRating        NUMBER(4),
    OwnOrRentFlag       VARCHAR2(1),
    Employer            VARCHAR2(30),
    NumberCreditCards   NUMBER(2),
    NetWorth            NUMBER(12),
    MarketingNameplate  VARCHAR2(100)
);

-- =========================
-- Fact tables
-- =========================

CREATE TABLE FactCashBalances (
    SK_CustomerID  NUMBER(11)    NOT NULL,
    SK_AccountID   NUMBER(11)    NOT NULL,
    SK_DateID      NUMBER(11)    NOT NULL,
    Cash           NUMBER(15,2)  NOT NULL,
    BatchID        NUMBER(5)     NOT NULL
);

CREATE TABLE FactHoldings (
    TradeID         NUMBER(11)   NOT NULL,
    CurrentTradeID  NUMBER(11)   NOT NULL,
    SK_CustomerID   NUMBER(11)   NOT NULL,
    SK_AccountID    NUMBER(11)   NOT NULL,
    SK_SecurityID   NUMBER(11)   NOT NULL,
    SK_CompanyID    NUMBER(11)   NOT NULL,
    SK_DateID       NUMBER(11)   NOT NULL,
    SK_TimeID       NUMBER(11)   NOT NULL,
    CurrentPrice    NUMBER(8,2),
    CurrentHolding  NUMBER(6)    NOT NULL,
    BatchID         NUMBER(5)    NOT NULL
);

CREATE TABLE FactMarketHistory (
    SK_SecurityID            NUMBER(11)    NOT NULL,
    SK_CompanyID             NUMBER(11)    NOT NULL,
    SK_DateID                NUMBER(11)    NOT NULL,
    PERatio                  NUMBER(10,2),
    Yield                    NUMBER(5,2)   NOT NULL,
    FiftyTwoWeekHigh         NUMBER(8,2)   NOT NULL,
    SK_FiftyTwoWeekHighDate  NUMBER(11)    NOT NULL,
    FiftyTwoWeekLow          NUMBER(8,2)   NOT NULL,
    SK_FiftyTwoWeekLowDate   NUMBER(11)    NOT NULL,
    ClosePrice               NUMBER(8,2)   NOT NULL,
    DayHigh                  NUMBER(8,2)   NOT NULL,
    DayLow                   NUMBER(8,2)   NOT NULL,
    Volume                   NUMBER(12)    NOT NULL,
    BatchID                  NUMBER(5)     NOT NULL
);

CREATE TABLE FactWatches (
    SK_CustomerID          NUMBER(11)  NOT NULL,
    SK_SecurityID          NUMBER(11)  NOT NULL,
    SK_DateID_DatePlaced   NUMBER(11)  NOT NULL,
    SK_DateID_DateRemoved  NUMBER(11),
    BatchID                NUMBER(5)   NOT NULL
);

-- =========================
-- Operational tables
-- =========================

-- Messages written by the ETL: Status, Alert, PCR, Validation, Visibility_1/2.
CREATE TABLE DImessages (
    MessageDateAndTime  TIMESTAMP(3)   NOT NULL,
    BatchID             NUMBER(5)      NOT NULL,
    MessageSource       VARCHAR2(30),
    MessageText         VARCHAR2(50)   NOT NULL,
    MessageType         VARCHAR2(12)   NOT NULL,
    MessageData         VARCHAR2(100)
);

-- AUDIT and DATE are reserved words in Oracle, so they are written in double quotes.
-- Queries must use them the same way:  SELECT "DATE" FROM "AUDIT";
CREATE TABLE "AUDIT" (
    DataSet    VARCHAR2(20)  NOT NULL,
    BatchID    NUMBER(5),
    "DATE"     DATE,
    Attribute  VARCHAR2(50)  NOT NULL,
    Value      NUMBER(15),
    -- SNUM(15,5) in Table 3.2.23 leaves 10 integer digits, but the generator
    -- writes ONE_YEAR_IN_MILLISECONDS = 31557600000 (11 digits): widened.
    DValue     NUMBER(20,5)
);