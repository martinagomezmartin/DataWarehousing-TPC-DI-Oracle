-- Indexes for the lookups made by the transformations (auxiliary data
-- structures, Clause 4.3.7). Run after 03_create_relationships.sql, while the
-- tables are empty: Oracle keeps them up to date during the loads.
-- Primary keys already have their own index.

-- History-tracking dimensions: "the record of this natural key valid on date d"
-- (EffectiveDate <= d < EndDate) and "the current record of this key".
CREATE INDEX IX_DimBroker_BrokerID     ON DimBroker   (BrokerID, EffectiveDate);
CREATE INDEX IX_DimCompany_CompanyID   ON DimCompany  (CompanyID, EffectiveDate);
CREATE INDEX IX_DimCompany_Name        ON DimCompany  (Name, EffectiveDate);
CREATE INDEX IX_DimSecurity_Symbol     ON DimSecurity (Symbol, EffectiveDate);
CREATE INDEX IX_DimCustomer_CustomerID ON DimCustomer (CustomerID, EffectiveDate);
CREATE INDEX IX_DimAccount_AccountID   ON DimAccount  (AccountID, EffectiveDate);

-- Incremental Updates (Clause 4.6.1.3): the accounts of a customer whose
-- record changes get a new record too.
CREATE INDEX IX_DimAccount_Customer    ON DimAccount  (SK_CustomerID);

-- Date and time of an event to their surrogate keys (DimTrade, facts).
CREATE UNIQUE INDEX UX_DimDate_DateValue ON DimDate (DateValue);
CREATE UNIQUE INDEX UX_DimTime_HMS       ON DimTime (HourID, MinuteID, SecondID);
