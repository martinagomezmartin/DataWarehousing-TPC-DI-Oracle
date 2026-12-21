-- Historical Load, step 0: empty the tables filled by this load, so that the
-- load can be run again. Deleted in reverse dependency order: the facts and
-- the tables that reference dimensions first, because of the foreign keys.

-- Every Batch1 message: alerts and status rows of the transformations, and
-- the validation and PCR rows written after the previous run.
DELETE FROM DImessages WHERE BatchID = 1;

DELETE FROM FactMarketHistory;
DELETE FROM FactWatches;
DELETE FROM FactHoldings;
DELETE FROM FactCashBalances;
DELETE FROM Prospect;
DELETE FROM Financial;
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
