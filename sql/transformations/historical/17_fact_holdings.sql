-- FactHoldings (Clause 4.5.10): one row per HoldingHistory.txt record.
-- The keys, the price and the date and time come from the DimTrade record of
-- the current trade (HH_T_ID): its close date and time, since the holding
-- changes when the trade completes. DimTrade must be loaded first.

INSERT INTO FactHoldings (
    TradeID, CurrentTradeID, SK_CustomerID, SK_AccountID, SK_SecurityID,
    SK_CompanyID, SK_DateID, SK_TimeID, CurrentPrice, CurrentHolding, BatchID
)
SELECT
    CAST(h.HH_H_T_ID AS NUMBER(11)),
    t.TradeID,
    t.SK_CustomerID,
    t.SK_AccountID,
    t.SK_SecurityID,
    t.SK_CompanyID,
    t.SK_CloseDateID,
    t.SK_CloseTimeID,
    t.TradePrice,
    CAST(h.HH_AFTER_QTY AS NUMBER(6)),
    1
FROM STG_HOLDING_HISTORY h
JOIN DimTrade t ON t.TradeID = CAST(h.HH_T_ID AS NUMBER(11));
