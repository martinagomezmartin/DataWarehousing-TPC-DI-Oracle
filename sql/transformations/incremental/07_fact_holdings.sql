-- FactHoldings, Incremental Update (Clause 4.6.9)
-- One new row per record of HoldingHistory.txt.
-- The keys, the price, the date and the time come from DimTrade.
-- Run after the DimTrade incremental script: it fills in the close date
-- and the close time of the trades that finished in this batch.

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
    :batch_id
FROM STG_HOLDING_HISTORY h
JOIN DimTrade t ON t.TradeID = CAST(h.HH_T_ID AS NUMBER(11));