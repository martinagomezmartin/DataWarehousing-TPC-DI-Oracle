-- FactWatches, Incremental Update (Clause 4.6.11)
-- Step 1: ACTV = the customer adds a security to the watch list -> new row.
-- Step 2: CNCL = the customer removes it -> update the row of that watch,
--         which can come from an earlier batch.
-- Run after the DimCustomer incremental script.

-- Step 1: new watches
INSERT INTO FactWatches (
    SK_CustomerID, SK_SecurityID, SK_DateID_DatePlaced, SK_DateID_DateRemoved, BatchID
)
SELECT
    c.SK_CustomerID,
    s.SK_SecurityID,
    d.SK_DateID,
    NULL,
    :batch_id
FROM STG_WATCH_HISTORY w
JOIN DimCustomer c
  ON c.CustomerID = CAST(w.W_C_ID AS NUMBER(11))
 AND c.IsCurrent = 1
JOIN DimSecurity s
  ON s.Symbol = w.W_S_SYMB
 AND s.IsCurrent = 1
JOIN DimDate d
  ON d.DateValue = TO_DATE(SUBSTR(w.W_DTS, 1, 10), 'YYYY-MM-DD')
WHERE w.W_ACTION = 'ACTV';

-- Step 2: removed watches
-- The customer or the security may have a new SK since the watch was placed,
-- so we compare CustomerID and Symbol, not the SK values.
MERGE INTO FactWatches f
USING (
    SELECT
        fw.ROWID AS watch_row,
        MIN(d.SK_DateID) AS SK_RemovedDateID
    FROM STG_WATCH_HISTORY w
    JOIN DimCustomer c ON c.CustomerID = CAST(w.W_C_ID AS NUMBER(11))
    JOIN DimSecurity s ON s.Symbol = w.W_S_SYMB
    JOIN FactWatches fw
      ON fw.SK_CustomerID = c.SK_CustomerID
     AND fw.SK_SecurityID = s.SK_SecurityID
     AND fw.SK_DateID_DateRemoved IS NULL
    JOIN DimDate d
      ON d.DateValue = TO_DATE(SUBSTR(w.W_DTS, 1, 10), 'YYYY-MM-DD')
    WHERE w.W_ACTION = 'CNCL'
    GROUP BY fw.ROWID
) r
ON (f.ROWID = r.watch_row)
WHEN MATCHED THEN UPDATE SET
    f.SK_DateID_DateRemoved = r.SK_RemovedDateID,
    f.BatchID = :batch_id;