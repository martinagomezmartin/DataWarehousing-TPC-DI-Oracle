-- DimTrade, Incremental Update (Clause 4.6.7)
-- DimTrade has no history: one record per trade. CDC_FLAG 'I' = new trade,
-- inserted; 'U' = known trade, its record is updated.
-- Trade.txt can contain several rows for one trade (for example SBMT, then
-- CMPT), and MERGE accepts only one source row per trade. So the rows are first
-- reduced to one per trade:
--   * the values come from the last row (highest CDC_DSN);
--   * the creation time comes from the 'I' row;
--   * the closing time comes from the CMPT or CNCL row.
-- Run after the DimAccount incremental script.

MERGE INTO DimTrade t
USING (
    WITH numbered AS (
        SELECT
            s.*,
            ROW_NUMBER() OVER (
                PARTITION BY s.T_ID ORDER BY CAST(s.CDC_DSN AS NUMBER(12)) DESC
            ) AS row_num,
            MAX(CASE WHEN s.CDC_FLAG = 'I' THEN s.T_DTS END)
                OVER (PARTITION BY s.T_ID) AS created_dts,
            MAX(CASE WHEN s.T_ST_ID IN ('CMPT', 'CNCL') THEN s.T_DTS END)
                OVER (PARTITION BY s.T_ID) AS closed_dts
        FROM STG_TRADE s
    )
    SELECT
        CAST(n.T_ID AS NUMBER(11)) AS TradeID,
        acc.SK_BrokerID,
        acc.SK_CustomerID,
        acc.SK_AccountID,
        sec.SK_SecurityID,
        sec.SK_CompanyID,
        cd.SK_DateID AS SK_CreateDateID,
        ct.SK_TimeID AS SK_CreateTimeID,
        xd.SK_DateID AS SK_CloseDateID,
        xt.SK_TimeID AS SK_CloseTimeID,
        st.ST_NAME AS Status,
        tt.TT_NAME AS Type,
        CAST(n.T_IS_CASH AS NUMBER(1)) AS CashFlag,
        CAST(n.T_QTY AS NUMBER(6)) AS Quantity,
        CAST(n.T_BID_PRICE AS NUMBER(8, 2)) AS BidPrice,
        n.T_EXEC_NAME AS ExecutedBy,
        CAST(n.T_TRADE_PRICE AS NUMBER(8, 2)) AS TradePrice,
        CAST(n.T_CHRG AS NUMBER(10, 2)) AS Fee,
        CAST(n.T_COMM AS NUMBER(10, 2)) AS Commission,
        CAST(n.T_TAX AS NUMBER(10, 2)) AS Tax
    FROM numbered n
    JOIN StatusType st ON st.ST_ID = n.T_ST_ID
    JOIN TradeType tt ON tt.TT_ID = n.T_TT_ID
    JOIN DimSecurity sec
      ON sec.Symbol = n.T_S_SYMB
     AND sec.IsCurrent = 1
    JOIN DimAccount acc
      ON acc.AccountID = CAST(n.T_CA_ID AS NUMBER(11))
     AND acc.IsCurrent = 1
    LEFT JOIN DimDate cd
      ON cd.DateValue = TO_DATE(SUBSTR(n.created_dts, 1, 10), 'YYYY-MM-DD')
    LEFT JOIN DimTime ct
      ON ct.HourID = CAST(SUBSTR(n.created_dts, 12, 2) AS NUMBER(2))
     AND ct.MinuteID = CAST(SUBSTR(n.created_dts, 15, 2) AS NUMBER(2))
     AND ct.SecondID = CAST(SUBSTR(n.created_dts, 18, 2) AS NUMBER(2))
    LEFT JOIN DimDate xd
      ON xd.DateValue = TO_DATE(SUBSTR(n.closed_dts, 1, 10), 'YYYY-MM-DD')
    LEFT JOIN DimTime xt
      ON xt.HourID = CAST(SUBSTR(n.closed_dts, 12, 2) AS NUMBER(2))
     AND xt.MinuteID = CAST(SUBSTR(n.closed_dts, 15, 2) AS NUMBER(2))
     AND xt.SecondID = CAST(SUBSTR(n.closed_dts, 18, 2) AS NUMBER(2))
    WHERE n.row_num = 1
) s
ON (t.TradeID = s.TradeID)
-- Known trade. Not updated: the creation date and time, and the SK of the
-- account, customer, broker, security and company, which must stay those of the
-- first time the trade was seen (Clause 4.6.7.2).
-- BatchID: Clause 4.6.7.2 keeps the batch of the creation, but the official
-- audit ('DimTrade date check') only accepts a trade closed in the date range
-- of its BatchID. We follow the audit, so an updated trade takes this batch.
WHEN MATCHED THEN UPDATE SET
    t.SK_CloseDateID = s.SK_CloseDateID,
    t.SK_CloseTimeID = s.SK_CloseTimeID,
    t.Status         = s.Status,
    t.Type           = s.Type,
    t.CashFlag       = s.CashFlag,
    t.Quantity       = s.Quantity,
    t.BidPrice       = s.BidPrice,
    t.ExecutedBy     = s.ExecutedBy,
    t.TradePrice     = s.TradePrice,
    t.Fee            = s.Fee,
    t.Commission     = s.Commission,
    t.Tax            = s.Tax,
    t.BatchID        = :batch_id
-- New trade.
WHEN NOT MATCHED THEN INSERT (
    TradeID, SK_BrokerID, SK_CreateDateID, SK_CreateTimeID, SK_CloseDateID,
    SK_CloseTimeID, Status, Type, CashFlag, SK_SecurityID, SK_CompanyID,
    Quantity, BidPrice, SK_CustomerID, SK_AccountID, ExecutedBy, TradePrice,
    Fee, Commission, Tax, BatchID
) VALUES (
    s.TradeID, s.SK_BrokerID, s.SK_CreateDateID, s.SK_CreateTimeID, s.SK_CloseDateID,
    s.SK_CloseTimeID, s.Status, s.Type, s.CashFlag, s.SK_SecurityID, s.SK_CompanyID,
    s.Quantity, s.BidPrice, s.SK_CustomerID, s.SK_AccountID, s.ExecutedBy, s.TradePrice,
    s.Fee, s.Commission, s.Tax, :batch_id
);

-- Clause 4.6.7.3: Alert when the commission is higher than the trade value.
INSERT INTO DImessages (
    MessageDateAndTime, BatchID, MessageSource, MessageText, MessageType, MessageData
)
SELECT
    CURRENT_TIMESTAMP,
    :batch_id,
    'DimTrade',
    'Invalid trade commission',
    'Alert',
    'T_ID = ' || TradeID || ', T_COMM = ' || Commission
FROM DimTrade
WHERE BatchID = :batch_id
  AND Commission IS NOT NULL
  AND Commission > TradePrice * Quantity;

-- Clause 4.6.7.4: Alert when the fee is higher than the trade value.
INSERT INTO DImessages (
    MessageDateAndTime, BatchID, MessageSource, MessageText, MessageType, MessageData
)
SELECT
    CURRENT_TIMESTAMP,
    :batch_id,
    'DimTrade',
    'Invalid trade fee',
    'Alert',
    'T_ID = ' || TradeID || ', T_CHRG = ' || Fee
FROM DimTrade
WHERE BatchID = :batch_id
  AND Fee IS NOT NULL
  AND Fee > TradePrice * Quantity;
