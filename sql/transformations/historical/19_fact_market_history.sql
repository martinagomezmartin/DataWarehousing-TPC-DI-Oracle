-- FactMarketHistory (Clause 4.5.11): one row per DailyMarket.txt record.
--   * SK_SecurityID, SK_CompanyID and the dividend: the DimSecurity record
--     valid on DM_DATE;
--   * FiftyTwoWeekHigh / Low: the highest DM_HIGH / lowest DM_LOW of the
--     symbol from DM_DATE back to, but not including, the same date one year
--     earlier; SK_FiftyTwoWeekHighDate / LowDate: the earliest date in that
--     range with that value. Computed per Symbol, not per SK_SecurityID,
--     because the security may get new surrogate keys during the year;
--   * PERatio: DM_CLOSE / sum of the company's EPS (Financial.FI_BASIC_EPS)
--     over the 4 quarters before the quarter of DM_DATE, NULL (with an Alert)
--     if there are no earnings. Quarters are matched on the company's
--     CompanyID, since the company may get new surrogate keys too;
--   * Yield: dividend / DM_CLOSE * 100.
-- DimSecurity and Financial must be loaded first.
--
-- The one-year window: DateKey is the date as the number YYYYMMDD, which
-- sorts like the date. The same date one year earlier is DateKey - 10000, so
-- "back to but not including it" is the window of DateKey values
-- [DateKey - 9999, DateKey]. Invalid numbers such as 20131299 match no row.

INSERT INTO FactMarketHistory (
    SK_SecurityID, SK_CompanyID, SK_DateID, PERatio, Yield,
    FiftyTwoWeekHigh, SK_FiftyTwoWeekHighDate,
    FiftyTwoWeekLow, SK_FiftyTwoWeekLowDate,
    ClosePrice, DayHigh, DayLow, Volume, BatchID
)
WITH market AS (
    SELECT
        DM_S_SYMB AS Symbol,
        TO_DATE(DM_DATE, 'YYYY-MM-DD') AS MarketDate,
        CAST(REPLACE(DM_DATE, '-') AS NUMBER(8)) AS DateKey,
        CAST(DM_CLOSE AS NUMBER(8, 2)) AS ClosePrice,
        CAST(DM_HIGH AS NUMBER(8, 2)) AS DayHigh,
        CAST(DM_LOW AS NUMBER(8, 2)) AS DayLow,
        CAST(DM_VOL AS NUMBER(12)) AS Volume
    FROM STG_DAILY_MARKET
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
high_dates AS (
    -- Earliest day of the window with the 52-week high: an equality join on
    -- (Symbol, value) finds the few days with that value, then the window
    -- range keeps the right ones.
    SELECT w.Symbol, w.DateKey, MIN(h.MarketDate) AS HighDate
    FROM windowed w
    JOIN market h
      ON h.Symbol = w.Symbol
     AND h.DayHigh = w.FiftyTwoWeekHigh
     AND h.DateKey BETWEEN w.DateKey - 9999 AND w.DateKey
    GROUP BY w.Symbol, w.DateKey
),
low_dates AS (
    SELECT w.Symbol, w.DateKey, MIN(l.MarketDate) AS LowDate
    FROM windowed w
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
    1
FROM windowed w
JOIN DimSecurity s
  ON s.Symbol = w.Symbol
 AND s.EffectiveDate <= w.MarketDate
 AND w.MarketDate < s.EndDate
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

-- Clause 4.5.11.3: one Alert per market record without earnings for its
-- company (PERatio left NULL above).
INSERT INTO DImessages (
    MessageDateAndTime, BatchID, MessageSource, MessageText, MessageType, MessageData
)
SELECT
    CURRENT_TIMESTAMP,
    1,
    'FactMarketHistory',
    'No earnings for company',
    'Alert',
    'DM_S_SYMB = ' || s.Symbol
FROM FactMarketHistory f
JOIN DimSecurity s ON s.SK_SecurityID = f.SK_SecurityID
WHERE f.BatchID = 1
  AND f.PERatio IS NULL;
