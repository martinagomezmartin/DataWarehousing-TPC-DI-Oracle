-- DimTrade (Clause 4.5.8): Trade.txt joined with TradeHistory.txt on the trade ID.
-- DimTrade is not a history-tracking dimension: one record per trade.
--   * created: the PNDG step, or the SBMT step of a market order (TMB, TMS);
--   * closed:  the CMPT or CNCL step;
--   * security, account, customer and broker keys: the dimension records
--     valid when the trade first appears in TradeHistory.
-- Date and time keys come from DimDate and DimTime (time truncated to the second).

INSERT INTO DimTrade (
    TradeID, SK_BrokerID, SK_CreateDateID, SK_CreateTimeID, SK_CloseDateID,
    SK_CloseTimeID, Status, Type, CashFlag, SK_SecurityID, SK_CompanyID,
    Quantity, BidPrice, SK_CustomerID, SK_AccountID, ExecutedBy, TradePrice,
    Fee, Commission, Tax, BatchID
)
WITH trade_steps AS (
    -- When each trade was created, closed and first seen.
    SELECT
        t.T_ID,
        MIN(CASE
                WHEN h.TH_ST_ID = 'PNDG'
                  OR (h.TH_ST_ID = 'SBMT' AND t.T_TT_ID IN ('TMB', 'TMS'))
                THEN h.TH_DTS
            END) AS created_dts,
        MAX(CASE WHEN h.TH_ST_ID IN ('CMPT', 'CNCL') THEN h.TH_DTS END) AS closed_dts,
        MIN(h.TH_DTS) AS first_dts
    FROM STG_TRADE t
    JOIN STG_TRADE_HISTORY h ON h.TH_T_ID = t.T_ID
    GROUP BY t.T_ID
),
trades AS (
    SELECT
        t.*,
        s.created_dts,
        s.closed_dts,
        TO_DATE(SUBSTR(s.first_dts, 1, 10), 'YYYY-MM-DD') AS first_date
    FROM STG_TRADE t
    JOIN trade_steps s ON s.T_ID = t.T_ID
)
SELECT
    CAST(t.T_ID AS NUMBER(15)) AS TradeID,
    acc.SK_BrokerID,
    cd.SK_DateID AS SK_CreateDateID,
    ct.SK_TimeID AS SK_CreateTimeID,
    xd.SK_DateID AS SK_CloseDateID,
    xt.SK_TimeID AS SK_CloseTimeID,
    st.ST_NAME AS Status,
    tt.TT_NAME AS Type,
    CAST(t.T_IS_CASH AS NUMBER(1)) AS CashFlag,
    sec.SK_SecurityID,
    sec.SK_CompanyID,
    CAST(t.T_QTY AS NUMBER(6)) AS Quantity,
    CAST(t.T_BID_PRICE AS NUMBER(8, 2)) AS BidPrice,
    acc.SK_CustomerID,
    acc.SK_AccountID,
    t.T_EXEC_NAME AS ExecutedBy,
    CAST(t.T_TRADE_PRICE AS NUMBER(8, 2)) AS TradePrice,
    CAST(t.T_CHRG AS NUMBER(10, 2)) AS Fee,
    CAST(t.T_COMM AS NUMBER(10, 2)) AS Commission,
    CAST(t.T_TAX AS NUMBER(10, 2)) AS Tax,
    1 AS BatchID
FROM trades t
JOIN StatusType st ON st.ST_ID = t.T_ST_ID
JOIN TradeType tt ON tt.TT_ID = t.T_TT_ID
JOIN DimSecurity sec
  ON sec.Symbol = t.T_S_SYMB
 AND sec.EffectiveDate <= t.first_date
 AND t.first_date < sec.EndDate
JOIN DimAccount acc
  ON acc.AccountID = CAST(t.T_CA_ID AS NUMBER(11))
 AND acc.EffectiveDate <= t.first_date
 AND t.first_date < acc.EndDate
LEFT JOIN DimDate cd
  ON cd.DateValue = TO_DATE(SUBSTR(t.created_dts, 1, 10), 'YYYY-MM-DD')
LEFT JOIN DimTime ct
  ON ct.HourID = CAST(SUBSTR(t.created_dts, 12, 2) AS NUMBER(2))
 AND ct.MinuteID = CAST(SUBSTR(t.created_dts, 15, 2) AS NUMBER(2))
 AND ct.SecondID = CAST(SUBSTR(t.created_dts, 18, 2) AS NUMBER(2))
LEFT JOIN DimDate xd
  ON xd.DateValue = TO_DATE(SUBSTR(t.closed_dts, 1, 10), 'YYYY-MM-DD')
LEFT JOIN DimTime xt
  ON xt.HourID = CAST(SUBSTR(t.closed_dts, 12, 2) AS NUMBER(2))
 AND xt.MinuteID = CAST(SUBSTR(t.closed_dts, 15, 2) AS NUMBER(2))
 AND xt.SecondID = CAST(SUBSTR(t.closed_dts, 18, 2) AS NUMBER(2));

-- Clause 4.5.8.3: Alert when the commission is higher than the trade value.
INSERT INTO DImessages (
    MessageDateAndTime, BatchID, MessageSource, MessageText, MessageType, MessageData
)
SELECT
    CURRENT_TIMESTAMP,
    1,
    'DimTrade',
    'Invalid trade commission',
    'Alert',
    'T_ID = ' || TradeID || ', T_COMM = ' || Commission
FROM DimTrade
WHERE BatchID = 1
  AND Commission IS NOT NULL
  AND Commission > TradePrice * Quantity;

-- Clause 4.5.8.4: Alert when the fee is higher than the trade value.
INSERT INTO DImessages (
    MessageDateAndTime, BatchID, MessageSource, MessageText, MessageType, MessageData
)
SELECT
    CURRENT_TIMESTAMP,
    1,
    'DimTrade',
    'Invalid trade fee',
    'Alert',
    'T_ID = ' || TradeID || ', T_CHRG = ' || Fee
FROM DimTrade
WHERE BatchID = 1
  AND Fee IS NOT NULL
  AND Fee > TradePrice * Quantity;
