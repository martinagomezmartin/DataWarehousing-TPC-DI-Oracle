-- Data warehouse: reference tables and dimension tables (Clause 3.2).
-- Types: CHAR(n) -> VARCHAR2(n), SK_T / IDENT_T -> NUMBER(11),
-- BOOLEAN -> NUMBER(1) (0 = false, 1 = true), TIME -> VARCHAR2(8) 'HH:MM:SS'.
-- Primary keys and foreign keys are added in 03_create_relationships.sql.

-- =========================
-- Reference tables
-- =========================

CREATE TABLE Industry (
    IN_ID     VARCHAR2(2)  NOT NULL,
    IN_NAME   VARCHAR2(50) NOT NULL,
    IN_SC_ID  VARCHAR2(4)  NOT NULL
);

CREATE TABLE StatusType (
    ST_ID    VARCHAR2(4)  NOT NULL,
    ST_NAME  VARCHAR2(10) NOT NULL
);

CREATE TABLE TaxRate (
    TX_ID    VARCHAR2(4)  NOT NULL,
    TX_NAME  VARCHAR2(50) NOT NULL,
    TX_RATE  NUMBER(6,5)  NOT NULL
);

CREATE TABLE TradeType (
    TT_ID       VARCHAR2(3)  NOT NULL,
    TT_NAME     VARCHAR2(12) NOT NULL,
    TT_IS_SELL  NUMBER(1)    NOT NULL,
    TT_IS_MRKT  NUMBER(1)    NOT NULL
);

-- =========================
-- Dimension tables
-- =========================

CREATE TABLE DimDate (
    SK_DateID          NUMBER(11)   NOT NULL,
    DateValue          DATE         NOT NULL,
    DateDesc           VARCHAR2(20) NOT NULL,
    CalendarYearID     NUMBER(4)    NOT NULL,
    CalendarYearDesc   VARCHAR2(20) NOT NULL,
    CalendarQtrID      NUMBER(5)    NOT NULL,
    CalendarQtrDesc    VARCHAR2(20) NOT NULL,
    CalendarMonthID    NUMBER(6)    NOT NULL,
    CalendarMonthDesc  VARCHAR2(20) NOT NULL,
    CalendarWeekID     NUMBER(6)    NOT NULL,
    CalendarWeekDesc   VARCHAR2(20) NOT NULL,
    DayOfWeekNum       NUMBER(1)    NOT NULL,
    DayOfWeekDesc      VARCHAR2(10) NOT NULL,
    FiscalYearID       NUMBER(4)    NOT NULL,
    FiscalYearDesc     VARCHAR2(20) NOT NULL,
    FiscalQtrID        NUMBER(5)    NOT NULL,
    FiscalQtrDesc      VARCHAR2(20) NOT NULL,
    HolidayFlag        NUMBER(1)
);

CREATE TABLE DimTime (
    SK_TimeID        NUMBER(11)   NOT NULL,
    TimeValue        VARCHAR2(8)  NOT NULL,
    HourID           NUMBER(2)    NOT NULL,
    HourDesc         VARCHAR2(20) NOT NULL,
    MinuteID         NUMBER(2)    NOT NULL,
    MinuteDesc       VARCHAR2(20) NOT NULL,
    SecondID         NUMBER(2)    NOT NULL,
    SecondDesc       VARCHAR2(20) NOT NULL,
    MarketHoursFlag  NUMBER(1),
    OfficeHoursFlag  NUMBER(1)
);

CREATE TABLE DimBroker (
    SK_BrokerID    NUMBER(11)   NOT NULL,
    BrokerID       NUMBER(11)   NOT NULL,
    ManagerID      NUMBER(11),
    FirstName      VARCHAR2(50) NOT NULL,
    LastName       VARCHAR2(50) NOT NULL,
    MiddleInitial  VARCHAR2(1),
    Branch         VARCHAR2(50),
    Office         VARCHAR2(50),
    Phone          VARCHAR2(14),
    IsCurrent      NUMBER(1)    NOT NULL,
    BatchID        NUMBER(5)    NOT NULL,
    EffectiveDate  DATE         NOT NULL,
    EndDate        DATE         NOT NULL
);

CREATE TABLE DimCompany (
    SK_CompanyID   NUMBER(11)    NOT NULL,
    CompanyID      NUMBER(11)    NOT NULL,
    Status         VARCHAR2(10)  NOT NULL,
    Name           VARCHAR2(60)  NOT NULL,
    Industry       VARCHAR2(50)  NOT NULL,
    SPrating       VARCHAR2(4),
    isLowGrade     NUMBER(1),
    CEO            VARCHAR2(100) NOT NULL,
    AddressLine1   VARCHAR2(80),
    AddressLine2   VARCHAR2(80),
    PostalCode     VARCHAR2(12)  NOT NULL,
    City           VARCHAR2(25)  NOT NULL,
    StateProv      VARCHAR2(20)  NOT NULL,
    Country        VARCHAR2(24),
    Description    VARCHAR2(150) NOT NULL,
    FoundingDate   DATE,
    IsCurrent      NUMBER(1)     NOT NULL,
    BatchID        NUMBER(5)     NOT NULL,
    EffectiveDate  DATE          NOT NULL,
    EndDate        DATE          NOT NULL
);

CREATE TABLE DimSecurity (
    SK_SecurityID         NUMBER(11)    NOT NULL,
    Symbol                VARCHAR2(15)  NOT NULL,
    Issue                 VARCHAR2(6)   NOT NULL,
    Status                VARCHAR2(10)  NOT NULL,
    Name                  VARCHAR2(70)  NOT NULL,
    ExchangeID            VARCHAR2(6)   NOT NULL,
    SK_CompanyID          NUMBER(11)    NOT NULL,
    SharesOutstanding     NUMBER(12)    NOT NULL,
    FirstTrade            DATE          NOT NULL,
    FirstTradeOnExchange  DATE          NOT NULL,
    Dividend              NUMBER(10,2)  NOT NULL,
    IsCurrent             NUMBER(1)     NOT NULL,
    BatchID               NUMBER(5)     NOT NULL,
    EffectiveDate         DATE          NOT NULL,
    EndDate               DATE          NOT NULL
);

CREATE TABLE DimCustomer (
    SK_CustomerID        NUMBER(11)    NOT NULL,
    CustomerID           NUMBER(11)    NOT NULL,
    TaxID                VARCHAR2(20)  NOT NULL,
    Status               VARCHAR2(10)  NOT NULL,
    LastName             VARCHAR2(30)  NOT NULL,
    FirstName            VARCHAR2(30)  NOT NULL,
    MiddleInitial        VARCHAR2(1),
    Gender               VARCHAR2(1),
    Tier                 NUMBER(1),
    DOB                  DATE          NOT NULL,
    AddressLine1         VARCHAR2(80)  NOT NULL,
    AddressLine2         VARCHAR2(80),
    PostalCode           VARCHAR2(12)  NOT NULL,
    City                 VARCHAR2(25)  NOT NULL,
    StateProv            VARCHAR2(20)  NOT NULL,
    Country              VARCHAR2(24),
    Phone1               VARCHAR2(30),
    Phone2               VARCHAR2(30),
    Phone3               VARCHAR2(30),
    Email1               VARCHAR2(50),
    Email2               VARCHAR2(50),
    NationalTaxRateDesc  VARCHAR2(50),
    NationalTaxRate      NUMBER(6,5),
    LocalTaxRateDesc     VARCHAR2(50),
    LocalTaxRate         NUMBER(6,5),
    AgencyID             VARCHAR2(30),
    CreditRating         NUMBER(5),
    NetWorth             NUMBER(10),
    MarketingNameplate   VARCHAR2(100),
    IsCurrent            NUMBER(1)     NOT NULL,
    BatchID              NUMBER(5)     NOT NULL,
    EffectiveDate        DATE          NOT NULL,
    EndDate              DATE          NOT NULL
);

CREATE TABLE DimAccount (
    SK_AccountID   NUMBER(11)   NOT NULL,
    AccountID      NUMBER(11)   NOT NULL,
    SK_BrokerID    NUMBER(11)   NOT NULL,
    SK_CustomerID  NUMBER(11)   NOT NULL,
    Status         VARCHAR2(10) NOT NULL,
    AccountDesc    VARCHAR2(50),
    TaxStatus      NUMBER(1),
    IsCurrent      NUMBER(1)    NOT NULL,
    BatchID        NUMBER(5)    NOT NULL,
    EffectiveDate  DATE         NOT NULL,
    EndDate        DATE         NOT NULL
);

-- DimTrade is not a history-tracking dimension (no IsCurrent / EffectiveDate / EndDate).
CREATE TABLE DimTrade (
    TradeID          NUMBER(11)   NOT NULL,
    SK_BrokerID      NUMBER(11),
    SK_CreateDateID  NUMBER(11)   NOT NULL,
    SK_CreateTimeID  NUMBER(11)   NOT NULL,
    SK_CloseDateID   NUMBER(11),
    SK_CloseTimeID   NUMBER(11),
    Status           VARCHAR2(10) NOT NULL,
    Type             VARCHAR2(12) NOT NULL,
    CashFlag         NUMBER(1)    NOT NULL,
    SK_SecurityID    NUMBER(11)   NOT NULL,
    SK_CompanyID     NUMBER(11)   NOT NULL,
    Quantity         NUMBER(6,0)  NOT NULL,
    BidPrice         NUMBER(8,2)  NOT NULL,
    SK_CustomerID    NUMBER(11)   NOT NULL,
    SK_AccountID     NUMBER(11)   NOT NULL,
    ExecutedBy       VARCHAR2(64) NOT NULL,
    TradePrice       NUMBER(8,2),
    Fee              NUMBER(10,2),
    Commission       NUMBER(10,2),
    Tax              NUMBER(10,2),
    BatchID          NUMBER(5)    NOT NULL
);