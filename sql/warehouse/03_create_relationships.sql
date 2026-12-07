-- Primary keys and foreign keys of the data warehouse.
-- Run after 01_create_dimensions.sql and 02_create_facts.sql.

-- =========================
-- Primary keys
-- =========================

-- Reference tables
ALTER TABLE Industry   ADD CONSTRAINT PK_Industry   PRIMARY KEY (IN_ID);
ALTER TABLE StatusType ADD CONSTRAINT PK_StatusType PRIMARY KEY (ST_ID);
ALTER TABLE TaxRate    ADD CONSTRAINT PK_TaxRate    PRIMARY KEY (TX_ID);
ALTER TABLE TradeType  ADD CONSTRAINT PK_TradeType  PRIMARY KEY (TT_ID);

-- Dimensions (one surrogate key per row)
ALTER TABLE DimDate     ADD CONSTRAINT PK_DimDate     PRIMARY KEY (SK_DateID);
ALTER TABLE DimTime     ADD CONSTRAINT PK_DimTime     PRIMARY KEY (SK_TimeID);
ALTER TABLE DimBroker   ADD CONSTRAINT PK_DimBroker   PRIMARY KEY (SK_BrokerID);
ALTER TABLE DimCompany  ADD CONSTRAINT PK_DimCompany  PRIMARY KEY (SK_CompanyID);
ALTER TABLE DimSecurity ADD CONSTRAINT PK_DimSecurity PRIMARY KEY (SK_SecurityID);
ALTER TABLE DimCustomer ADD CONSTRAINT PK_DimCustomer PRIMARY KEY (SK_CustomerID);
ALTER TABLE DimAccount  ADD CONSTRAINT PK_DimAccount  PRIMARY KEY (SK_AccountID);
ALTER TABLE DimTrade    ADD CONSTRAINT PK_DimTrade    PRIMARY KEY (TradeID);

-- Prospect: one row per agency identifier
ALTER TABLE Prospect ADD CONSTRAINT PK_Prospect PRIMARY KEY (AgencyID);

-- =========================
-- Foreign keys between dimensions
-- =========================

ALTER TABLE DimSecurity ADD CONSTRAINT FK_DimSecurity_Company
    FOREIGN KEY (SK_CompanyID) REFERENCES DimCompany (SK_CompanyID);

ALTER TABLE DimAccount ADD CONSTRAINT FK_DimAccount_Broker
    FOREIGN KEY (SK_BrokerID) REFERENCES DimBroker (SK_BrokerID);
ALTER TABLE DimAccount ADD CONSTRAINT FK_DimAccount_Customer
    FOREIGN KEY (SK_CustomerID) REFERENCES DimCustomer (SK_CustomerID);

ALTER TABLE DimTrade ADD CONSTRAINT FK_DimTrade_Broker
    FOREIGN KEY (SK_BrokerID) REFERENCES DimBroker (SK_BrokerID);
ALTER TABLE DimTrade ADD CONSTRAINT FK_DimTrade_CreateDate
    FOREIGN KEY (SK_CreateDateID) REFERENCES DimDate (SK_DateID);
ALTER TABLE DimTrade ADD CONSTRAINT FK_DimTrade_CreateTime
    FOREIGN KEY (SK_CreateTimeID) REFERENCES DimTime (SK_TimeID);
ALTER TABLE DimTrade ADD CONSTRAINT FK_DimTrade_CloseDate
    FOREIGN KEY (SK_CloseDateID) REFERENCES DimDate (SK_DateID);
ALTER TABLE DimTrade ADD CONSTRAINT FK_DimTrade_CloseTime
    FOREIGN KEY (SK_CloseTimeID) REFERENCES DimTime (SK_TimeID);
ALTER TABLE DimTrade ADD CONSTRAINT FK_DimTrade_Security
    FOREIGN KEY (SK_SecurityID) REFERENCES DimSecurity (SK_SecurityID);
ALTER TABLE DimTrade ADD CONSTRAINT FK_DimTrade_Company
    FOREIGN KEY (SK_CompanyID) REFERENCES DimCompany (SK_CompanyID);
ALTER TABLE DimTrade ADD CONSTRAINT FK_DimTrade_Customer
    FOREIGN KEY (SK_CustomerID) REFERENCES DimCustomer (SK_CustomerID);
ALTER TABLE DimTrade ADD CONSTRAINT FK_DimTrade_Account
    FOREIGN KEY (SK_AccountID) REFERENCES DimAccount (SK_AccountID);

-- =========================
-- Foreign keys of Financial and Prospect
-- =========================

ALTER TABLE Financial ADD CONSTRAINT FK_Financial_Company
    FOREIGN KEY (SK_CompanyID) REFERENCES DimCompany (SK_CompanyID);

ALTER TABLE Prospect ADD CONSTRAINT FK_Prospect_RecordDate
    FOREIGN KEY (SK_RecordDateID) REFERENCES DimDate (SK_DateID);
ALTER TABLE Prospect ADD CONSTRAINT FK_Prospect_UpdateDate
    FOREIGN KEY (SK_UpdateDateID) REFERENCES DimDate (SK_DateID);

-- =========================
-- Foreign keys of the fact tables
-- =========================

ALTER TABLE FactCashBalances ADD CONSTRAINT FK_FactCash_Customer
    FOREIGN KEY (SK_CustomerID) REFERENCES DimCustomer (SK_CustomerID);
ALTER TABLE FactCashBalances ADD CONSTRAINT FK_FactCash_Account
    FOREIGN KEY (SK_AccountID) REFERENCES DimAccount (SK_AccountID);
ALTER TABLE FactCashBalances ADD CONSTRAINT FK_FactCash_Date
    FOREIGN KEY (SK_DateID) REFERENCES DimDate (SK_DateID);

ALTER TABLE FactHoldings ADD CONSTRAINT FK_FactHoldings_Trade
    FOREIGN KEY (TradeID) REFERENCES DimTrade (TradeID);
ALTER TABLE FactHoldings ADD CONSTRAINT FK_FactHoldings_CurrentTrade
    FOREIGN KEY (CurrentTradeID) REFERENCES DimTrade (TradeID);
ALTER TABLE FactHoldings ADD CONSTRAINT FK_FactHoldings_Customer
    FOREIGN KEY (SK_CustomerID) REFERENCES DimCustomer (SK_CustomerID);
ALTER TABLE FactHoldings ADD CONSTRAINT FK_FactHoldings_Account
    FOREIGN KEY (SK_AccountID) REFERENCES DimAccount (SK_AccountID);
ALTER TABLE FactHoldings ADD CONSTRAINT FK_FactHoldings_Security
    FOREIGN KEY (SK_SecurityID) REFERENCES DimSecurity (SK_SecurityID);
ALTER TABLE FactHoldings ADD CONSTRAINT FK_FactHoldings_Company
    FOREIGN KEY (SK_CompanyID) REFERENCES DimCompany (SK_CompanyID);
ALTER TABLE FactHoldings ADD CONSTRAINT FK_FactHoldings_Date
    FOREIGN KEY (SK_DateID) REFERENCES DimDate (SK_DateID);
ALTER TABLE FactHoldings ADD CONSTRAINT FK_FactHoldings_Time
    FOREIGN KEY (SK_TimeID) REFERENCES DimTime (SK_TimeID);

ALTER TABLE FactMarketHistory ADD CONSTRAINT FK_FactMarket_Security
    FOREIGN KEY (SK_SecurityID) REFERENCES DimSecurity (SK_SecurityID);
ALTER TABLE FactMarketHistory ADD CONSTRAINT FK_FactMarket_Company
    FOREIGN KEY (SK_CompanyID) REFERENCES DimCompany (SK_CompanyID);
ALTER TABLE FactMarketHistory ADD CONSTRAINT FK_FactMarket_Date
    FOREIGN KEY (SK_DateID) REFERENCES DimDate (SK_DateID);
ALTER TABLE FactMarketHistory ADD CONSTRAINT FK_FactMarket_HighDate
    FOREIGN KEY (SK_FiftyTwoWeekHighDate) REFERENCES DimDate (SK_DateID);
ALTER TABLE FactMarketHistory ADD CONSTRAINT FK_FactMarket_LowDate
    FOREIGN KEY (SK_FiftyTwoWeekLowDate) REFERENCES DimDate (SK_DateID);

ALTER TABLE FactWatches ADD CONSTRAINT FK_FactWatches_Customer
    FOREIGN KEY (SK_CustomerID) REFERENCES DimCustomer (SK_CustomerID);
ALTER TABLE FactWatches ADD CONSTRAINT FK_FactWatches_Security
    FOREIGN KEY (SK_SecurityID) REFERENCES DimSecurity (SK_SecurityID);
ALTER TABLE FactWatches ADD CONSTRAINT FK_FactWatches_DatePlaced
    FOREIGN KEY (SK_DateID_DatePlaced) REFERENCES DimDate (SK_DateID);
ALTER TABLE FactWatches ADD CONSTRAINT FK_FactWatches_DateRemoved
    FOREIGN KEY (SK_DateID_DateRemoved) REFERENCES DimDate (SK_DateID);