-- FactCashBalances (Clause 4.5.9): one row per account and per day with cash
-- transactions. Cash is the running balance: the previous balance of the
-- account plus the sum of CT_AMT of the day (0 before the first transaction).
-- The running total is computed per AccountID, not per SK_AccountID, because
-- the account may get new surrogate keys over time (note of Clause 4.5.9.2).
-- SK_AccountID and SK_CustomerID come from the DimAccount record valid on the
-- day (EffectiveDate and EndDate are dates, so comparing days is exact).

INSERT INTO FactCashBalances (SK_CustomerID, SK_AccountID, SK_DateID, Cash, BatchID)
WITH transactions AS (
    SELECT
        CAST(CT_CA_ID AS NUMBER(11)) AS AccountID,
        TO_DATE(SUBSTR(CT_DTS, 1, 10), 'YYYY-MM-DD') AS TransactionDate,
        CAST(CT_AMT AS NUMBER(15, 2)) AS Amount
    FROM STG_CASH_TRANSACTION
),
daily AS (
    SELECT AccountID, TransactionDate, SUM(Amount) AS DayAmount
    FROM transactions
    GROUP BY AccountID, TransactionDate
),
balances AS (
    SELECT
        d.*,
        SUM(d.DayAmount) OVER (
            PARTITION BY d.AccountID ORDER BY d.TransactionDate
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        ) AS Cash
    FROM daily d
)
SELECT a.SK_CustomerID, a.SK_AccountID, dd.SK_DateID, b.Cash, 1
FROM balances b
JOIN DimAccount a
  ON a.AccountID = b.AccountID
 AND a.EffectiveDate <= b.TransactionDate
 AND b.TransactionDate < a.EndDate
JOIN DimDate dd ON dd.DateValue = b.TransactionDate;
