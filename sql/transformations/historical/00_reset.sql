-- Historical Load, step 0: empty the tables filled by this load, so that the
-- load can be run again. Deleted in reverse dependency order.
-- Tables of other loads that reference these dimensions (facts, Financial)
-- must be emptied before rerunning this script.

DELETE FROM DImessages
WHERE BatchID = 1
  AND MessageSource IN ('DimCompany', 'DimCustomer', 'DimTrade');

DELETE FROM DimTrade;
DELETE FROM DimAccount;
DELETE FROM DimCustomer;
DELETE FROM DimSecurity;
DELETE FROM DimCompany;
DELETE FROM DimBroker;
DELETE FROM TradeType;
DELETE FROM TaxRate;
DELETE FROM StatusType;
DELETE FROM Industry;
DELETE FROM DimTime;
DELETE FROM DimDate;
