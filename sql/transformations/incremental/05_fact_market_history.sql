-- FactMarketHistory, Incremental Update (Clause 4.6.10)

INSERT INTO FactMarketHistory (
    SK_SecurityID, SK_CompanyID, SK_DateID, PERatio, Yield,
    FiftyTwoWeekHigh, SK_FiftyTwoWeekHighDate,
    FiftyTwoWeekLow, SK_FiftyTwoWeekLowDate,
    ClosePrice, DayHigh, DayLow, Volume, BatchID
)
WITH new_market AS (
    -- The records of this batch.
    SELECT
        DM_S_SYMB AS Symbol,
        TO_DATE(DM_DATE, 'YYYY-MM-DD') AS MarketDate,
        CAST(REPLACE(DM_DATE, '-') AS NUMBER(8)) AS DateKey,
        CAST(DM_CLOSE AS NUMBER(8, 2)) AS ClosePrice,
        CAST(DM_HIGH AS NUMBER(8, 2)) AS DayHigh,
        CAST(DM_LOW AS NUMBER(8, 2)) AS DayLow,
        CAST(DM_VOL AS NUMBER(12)) AS Volume,
        1 AS IsNew
    FROM STG_DAILY_MARKET
),
history AS (
    -- Earlier batches, from one year before the first new date on (a little
    -- more than the window needs; the window range below is exact).
    SELECT
        s.Symbol,
        d.DateValue AS MarketDate,
        TO_NUMBER(TO_CHAR(d.DateValue, 'YYYYMMDD')) AS DateKey,
        f.ClosePrice,
        f.DayHigh,
        f.DayLow,
        f.Volume,
        0 AS IsNew
    FROM FactMarketHistory f
    JOIN DimSecurity s ON s.SK_SecurityID = f.SK_SecurityID
    JOIN DimDate d ON d.SK_DateID = f.SK_DateID
    WHERE d.DateValue >= (SELECT ADD_MONTHS(MIN(MarketDate), -12) FROM new_market)
),
market AS (
    SELECT Symbol, MarketDate, DateKey, ClosePrice, DayHigh, DayLow, Volume, IsNew
    FROM new_market
    UNION ALL
    SELECT Symbol, MarketDate, DateKey, ClosePrice, DayHigh, DayLow, Volume, IsNew
    FROM history
),
windowed AS (
    SELECT
        m.*,
        MAX(m.DayHigh) OVER (
            PARTITION BY m.Symbol ORDER BY m.DateKey
            RANGE BETWEEN 9999 PRECEDING AND CURRENT ROW
        ) AS FiftyTwoWeekHigh,
        MIN(m.DayLow) OVER (
            PARTITION BY m.Symbol ORDER BY m.DateKey
            RANGE BETWEEN 9999 PRECEDING AND CURRENT ROW
        ) AS FiftyTwoWeekLow
    FROM market m
),
new_rows AS (
    -- The window is computed over history + new rows; only new rows are kept.
    SELECT * FROM windowed WHERE IsNew = 1
),
high_dates AS (
    -- Earliest day of the window with the 52-week high.
    SELECT w.Symbol, w.DateKey, MIN(h.MarketDate) AS HighDate
    FROM new_rows w
    JOIN market h
      ON h.Symbol = w.Symbol
     AND h.DayHigh = w.FiftyTwoWeekHigh
     AND h.DateKey BETWEEN w.DateKey - 9999 AND w.DateKey
    GROUP BY w.Symbol, w.DateKey
),
low_dates AS (
    SELECT w.Symbol, w.DateKey, MIN(l.MarketDate) AS LowDate
    FROM new_rows w
    JOIN market l
      ON l.Symbol = w.Symbol
     AND l.DayLow = w.FiftyTwoWeekLow
     AND l.DateKey BETWEEN w.DateKey - 9999 AND w.DateKey
    GROUP BY w.Symbol, w.DateKey
),
quarterly_eps AS (
    -- Each FIN quarter counts for the 4 following quarters: the sum for
    -- quarter q is the EPS of quarters q-4 to q-1.
    -- Quarter number = year * 4 + quarter - 1.
    SELECT
        co.CompanyID,
        f.FI_YEAR * 4 + f.FI_QTR - 1 + n.k AS QuarterNumber,
        SUM(f.FI_BASIC_EPS) AS Earnings
    FROM Financial f
    JOIN DimCompany co ON co.SK_CompanyID = f.SK_CompanyID
    CROSS JOIN (SELECT LEVEL AS k FROM dual CONNECT BY LEVEL <= 4) n
    GROUP BY co.CompanyID, f.FI_YEAR * 4 + f.FI_QTR - 1 + n.k
)
SELECT
    s.SK_SecurityID,
    s.SK_CompanyID,
    dd.SK_DateID,
    ROUND(w.ClosePrice / NULLIF(e.Earnings, 0), 2) AS PERatio,
    ROUND(s.Dividend / w.ClosePrice * 100, 2) AS Yield,
    w.FiftyTwoWeekHigh,
    dh.SK_DateID,
    w.FiftyTwoWeekLow,
    dl.SK_DateID,
    w.ClosePrice,
    w.DayHigh,
    w.DayLow,
    w.Volume,
    :batch_id
FROM new_rows w
JOIN DimSecurity s
  ON s.Symbol = w.Symbol
 AND s.IsCurrent = 1
JOIN DimCompany co ON co.SK_CompanyID = s.SK_CompanyID
JOIN DimDate dd ON dd.DateValue = w.MarketDate
JOIN high_dates hd ON hd.Symbol = w.Symbol AND hd.DateKey = w.DateKey
JOIN DimDate dh ON dh.DateValue = hd.HighDate
JOIN low_dates ld ON ld.Symbol = w.Symbol AND ld.DateKey = w.DateKey
JOIN DimDate dl ON dl.DateValue = ld.LowDate
LEFT JOIN quarterly_eps e
  ON e.CompanyID = co.CompanyID
 AND e.QuarterNumber = EXTRACT(YEAR FROM w.MarketDate) * 4
                       + FLOOR((EXTRACT(MONTH FROM w.MarketDate) - 1) / 3);

-- Clause 4.6.10.2: one Alert per market record without earnings for its
-- company (PERatio left NULL above).
INSERT INTO DImessages (
    MessageDateAndTime, BatchID, MessageSource, MessageText, MessageType, MessageData
)
SELECT
    CURRENT_TIMESTAMP,
    :batch_id,
    'FactMarketHistory',
    'No earnings for company',
    'Alert',
    'DM_S_SYMB = ' || s.Symbol
FROM FactMarketHistory f
JOIN DimSecurity s ON s.SK_SecurityID = f.SK_SecurityID
WHERE f.BatchID = :batch_id
  AND f.PERatio IS NULL;
