-- FactCashBalances, Incremental Update (Clause 4.6.8)
-- One new row per account that has cash transactions in this batch.
-- Cash = last known balance of the account + sum of the new transactions.
-- Run after the DimAccount incremental script.

INSERT INTO FactCashBalances (SK_CustomerID, SK_AccountID, SK_DateID, Cash, BatchID)
WITH batch_date AS (
    -- The day of this batch.
    SELECT d.SK_DateID
    FROM STG_BATCH_DATE b
    JOIN DimDate d ON d.DateValue = TO_DATE(b.BATCHDATE, 'YYYY-MM-DD')
),
new_amounts AS (
    -- Total of the new transactions, per account.
    SELECT
        CAST(CT_CA_ID AS NUMBER(11)) AS AccountID,
        SUM(CAST(CT_AMT AS NUMBER(15, 2))) AS DayAmount
    FROM STG_CASH_TRANSACTION
    GROUP BY CAST(CT_CA_ID AS NUMBER(11))
),
old_balances AS (
    -- All the earlier balances, numbered from the newest (1) to the oldest.
    -- We use AccountID and not SK_AccountID, because an account gets a new
    -- SK_AccountID each time it changes.
    SELECT
        a.AccountID,
        f.Cash,
        ROW_NUMBER() OVER (
            PARTITION BY a.AccountID ORDER BY d.DateValue DESC
        ) AS row_num
    FROM FactCashBalances f
    JOIN DimAccount a ON a.SK_AccountID = f.SK_AccountID
    JOIN DimDate d ON d.SK_DateID = f.SK_DateID
)
SELECT
    a.SK_CustomerID,
    a.SK_AccountID,
    bd.SK_DateID,
    NVL(o.Cash, 0) + n.DayAmount,
    :batch_id
FROM new_amounts n
CROSS JOIN batch_date bd
JOIN DimAccount a
  ON a.AccountID = n.AccountID
 AND a.IsCurrent = 1
LEFT JOIN old_balances o
  ON o.AccountID = n.AccountID
 AND o.row_num = 1;