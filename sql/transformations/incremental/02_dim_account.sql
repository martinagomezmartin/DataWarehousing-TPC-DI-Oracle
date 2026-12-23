-- DimAccount, Incremental Update (Clause 4.6.1)
-- DimAccount keeps its history, like DimCustomer. Two things change an account:
--   * a row in Account.txt: CDC_FLAG 'I' = new account, 'U' = update;
--   * a new record of its customer in this batch: the account must point to the
--     new SK_CustomerID, even if it is not in Account.txt (Clause 4.6.1.3).
-- An account in both cases gets only one new record (Clause 4.4.1.6.3).
-- Step 1 inserts the new records, step 2 closes the old ones.
-- Run after the DimCustomer incremental script.

-- Step 1: the new records
INSERT INTO DimAccount (
    SK_AccountID, AccountID, SK_BrokerID, SK_CustomerID, Status, AccountDesc,
    TaxStatus, IsCurrent, BatchID, EffectiveDate, EndDate
)
SELECT
    SEQ_SK_ACCOUNTID.NEXTVAL,
    n.AccountID, n.SK_BrokerID, n.SK_CustomerID, n.Status, n.AccountDesc,
    n.TaxStatus, 1, :batch_id, n.EffectiveDate, DATE '9999-12-31'
FROM (
    WITH batch_date AS (
        SELECT TO_DATE(BATCHDATE, 'YYYY-MM-DD') AS BatchDate FROM STG_BATCH_DATE
    ),
    last_rows AS (
        -- One row per account: the last one of the day (Clause 4.4.1.5).
        SELECT
            s.*,
            ROW_NUMBER() OVER (
                PARTITION BY s.CA_ID ORDER BY CAST(s.CDC_DSN AS NUMBER(12)) DESC
            ) AS row_num
        FROM STG_ACCOUNT s
    ),
    new_customers AS (
        -- The customers that got a new record in this batch.
        SELECT CustomerID, SK_CustomerID, Status
        FROM DimCustomer
        WHERE IsCurrent = 1 AND BatchID = :batch_id
    ),
    changed_accounts AS (
        -- Case 1: the accounts of Account.txt.
        SELECT
            CAST(s.CA_ID AS NUMBER(11)) AS AccountID,
            b.SK_BrokerID,
            c.SK_CustomerID,
            -- If the customer became inactive, so do all its accounts.
            CASE WHEN nc.Status = 'Inactive' THEN 'Inactive' ELSE st.ST_NAME END AS Status,
            s.CA_NAME AS AccountDesc,
            CAST(s.CA_TAX_ST AS NUMBER(1)) AS TaxStatus
        FROM last_rows s
        JOIN StatusType st ON st.ST_ID = s.CA_ST_ID
        JOIN DimBroker b
          ON b.BrokerID = CAST(s.CA_B_ID AS NUMBER(11))
         AND b.IsCurrent = 1
        JOIN DimCustomer c
          ON c.CustomerID = CAST(s.CA_C_ID AS NUMBER(11))
         AND c.IsCurrent = 1
        LEFT JOIN new_customers nc ON nc.CustomerID = c.CustomerID
        WHERE s.row_num = 1
        UNION ALL
        -- Case 2: the other accounts of the customers that got a new record.
        -- The old SK_CustomerID gives the CustomerID, and the CustomerID gives
        -- the new SK_CustomerID. The other fields do not change.
        SELECT
            a.AccountID,
            a.SK_BrokerID,
            nc.SK_CustomerID,
            CASE WHEN nc.Status = 'Inactive' THEN 'Inactive' ELSE a.Status END AS Status,
            a.AccountDesc,
            a.TaxStatus
        FROM DimAccount a
        JOIN DimCustomer old ON old.SK_CustomerID = a.SK_CustomerID
        JOIN new_customers nc ON nc.CustomerID = old.CustomerID
        WHERE a.IsCurrent = 1
          AND NOT EXISTS (
              SELECT 1 FROM STG_ACCOUNT s
              WHERE CAST(s.CA_ID AS NUMBER(11)) = a.AccountID
          )
    )
    SELECT ca.*, bd.BatchDate AS EffectiveDate
    FROM changed_accounts ca
    CROSS JOIN batch_date bd
) n;

-- Step 2: close the old record of each account that got a new one.
UPDATE DimAccount
SET IsCurrent = 0,
    EndDate = (SELECT TO_DATE(BATCHDATE, 'YYYY-MM-DD') FROM STG_BATCH_DATE)
WHERE IsCurrent = 1
  AND BatchID < :batch_id
  AND AccountID IN (
      SELECT AccountID FROM DimAccount WHERE BatchID = :batch_id
  );
