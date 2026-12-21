-- FactWatches (Clause 4.5.12): one row per watch, i.e. per customer and
-- security put on a watch list (W_ACTION = 'ACTV').
--   * SK_CustomerID and SK_SecurityID: the DimCustomer and DimSecurity
--     records valid when the watch was placed;
--   * SK_DateID_DatePlaced: the date of the ACTV record;
--   * SK_DateID_DateRemoved: the date of the CNCL record, NULL if none.
-- Within one load, all records of a watch are known, so the ACTV and CNCL
-- records are paired here (natural keys W_C_ID, W_S_SYMB) instead of
-- inserting then updating. The Batch1 data has at most one ACTV and one CNCL
-- per customer and security.

INSERT INTO FactWatches (
    SK_CustomerID, SK_SecurityID, SK_DateID_DatePlaced, SK_DateID_DateRemoved, BatchID
)
WITH actions AS (
    SELECT
        CAST(W_C_ID AS NUMBER(11)) AS CustomerID,
        W_S_SYMB AS Symbol,
        W_ACTION,
        TO_DATE(SUBSTR(W_DTS, 1, 10), 'YYYY-MM-DD') AS ActionDate
    FROM STG_WATCH_HISTORY
),
watches AS (
    SELECT
        CustomerID,
        Symbol,
        MIN(CASE WHEN W_ACTION = 'ACTV' THEN ActionDate END) AS PlacedDate,
        MIN(CASE WHEN W_ACTION = 'CNCL' THEN ActionDate END) AS RemovedDate
    FROM actions
    GROUP BY CustomerID, Symbol
)
SELECT c.SK_CustomerID, s.SK_SecurityID, dp.SK_DateID, dr.SK_DateID, 1
FROM watches w
JOIN DimCustomer c
  ON c.CustomerID = w.CustomerID
 AND c.EffectiveDate <= w.PlacedDate
 AND w.PlacedDate < c.EndDate
JOIN DimSecurity s
  ON s.Symbol = w.Symbol
 AND s.EffectiveDate <= w.PlacedDate
 AND w.PlacedDate < s.EndDate
JOIN DimDate dp ON dp.DateValue = w.PlacedDate
LEFT JOIN DimDate dr ON dr.DateValue = w.RemovedDate
WHERE w.PlacedDate IS NOT NULL;
