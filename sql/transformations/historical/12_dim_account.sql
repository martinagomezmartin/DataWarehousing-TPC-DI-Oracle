-- DimAccount (Clause 4.5.1): the accounts of CustomerMgmt.xml.
-- CA_ID is the natural key. Two kinds of events change an account:
--   * account actions, with an <Account> element:
--       NEW / ADDACCT  open the account (Status 'Active'),
--       UPDACCT        changes the fields present in the XML,
--       CLOSEACCT      closes the account (Status 'Inactive');
--                  (the StatusType names, as in DimCustomer and the audit)
--   * customer actions, without an <Account> element (Clause 4.4.1.6.1):
--       UPDCUST  gives every account of the customer a new record, linked
--                to the new customer record,
--       INACT    does the same and makes the accounts 'Inactive'.
-- The history is then rebuilt like DimCustomer: values carried forward,
-- one record per account and day, EndDate = next EffectiveDate.
-- SK_CustomerID is the DimCustomer record valid on the EffectiveDate, so
-- DimCustomer must be loaded first.

INSERT INTO DimAccount (
    SK_AccountID, AccountID, SK_BrokerID, SK_CustomerID, Status, AccountDesc,
    TaxStatus, IsCurrent, BatchID, EffectiveDate, EndDate
)
SELECT
    SEQ_SK_ACCOUNTID.NEXTVAL,
    a.AccountID, a.SK_BrokerID, a.SK_CustomerID, a.Status, a.AccountDesc,
    a.TaxStatus, a.IsCurrent, a.BatchID, a.EffectiveDate, a.EndDate
FROM (
    WITH account_actions AS (
        -- Actions with an <Account> element, one row per account.
        SELECT
            CAST(m.CA_ID AS NUMBER(11)) AS AccountID,
            CAST(m.C_ID AS NUMBER(11)) AS CustomerID,
            m.ACTIONTS,
            m.ACTIONTYPE,
            ',' || m.PRESENT_FIELDS || ',' AS present,
            m.CA_NAME AS AccountDesc,
            CAST(m.CA_TAX_ST AS NUMBER(1)) AS TaxStatus,
            CAST(m.CA_B_ID AS NUMBER(11)) AS BrokerID
        FROM STG_CUSTOMER_MGMT m
        WHERE m.CA_ID IS NOT NULL
    ),
    account_life AS (
        -- Owner and opening time of each account.
        SELECT
            AccountID,
            MIN(CustomerID) AS CustomerID,
            MIN(CASE WHEN ACTIONTYPE IN ('NEW', 'ADDACCT') THEN ACTIONTS END) AS opened_ts
        FROM account_actions
        GROUP BY AccountID
    ),
    customer_actions AS (
        SELECT DISTINCT
            CAST(m.C_ID AS NUMBER(11)) AS CustomerID,
            m.ACTIONTS,
            m.ACTIONTYPE
        FROM STG_CUSTOMER_MGMT m
        WHERE m.ACTIONTYPE IN ('UPDCUST', 'INACT')
    ),
    events AS (
        -- Account actions: the fields are present only if they are in the XML.
        SELECT
            aa.AccountID,
            aa.CustomerID,
            aa.ACTIONTS,
            CASE WHEN INSTR(aa.present, ',CA_NAME,') > 0 THEN 1 ELSE 0 END AS has_desc,
            aa.AccountDesc,
            CASE WHEN INSTR(aa.present, ',CA_TAX_ST,') > 0 THEN 1 ELSE 0 END AS has_tax,
            aa.TaxStatus,
            CASE WHEN INSTR(aa.present, ',CA_B_ID,') > 0 THEN 1 ELSE 0 END AS has_broker,
            aa.BrokerID,
            CASE WHEN aa.ACTIONTYPE IN ('NEW', 'ADDACCT', 'CLOSEACCT') THEN 1 ELSE 0 END AS has_status,
            CASE WHEN aa.ACTIONTYPE = 'CLOSEACCT' THEN 'Inactive' ELSE 'Active' END AS Status
        FROM account_actions aa
        UNION ALL
        -- Customer actions: one event for each account the customer already has
        -- (closed accounts too: they also point to the customer record).
        -- UPDCUST changes no account field, INACT sets the status to Inactive.
        SELECT
            al.AccountID,
            al.CustomerID,
            ca.ACTIONTS,
            0 AS has_desc,
            CAST(NULL AS VARCHAR2(50)) AS AccountDesc,
            0 AS has_tax,
            CAST(NULL AS NUMBER(1)) AS TaxStatus,
            0 AS has_broker,
            CAST(NULL AS NUMBER(11)) AS BrokerID,
            CASE WHEN ca.ACTIONTYPE = 'INACT' THEN 1 ELSE 0 END AS has_status,
            'Inactive' AS Status
        FROM customer_actions ca
        JOIN account_life al
          ON al.CustomerID = ca.CustomerID
         AND al.opened_ts < ca.ACTIONTS
    ),
    grouped AS (
        SELECT
            e.*,
            TO_DATE(SUBSTR(e.ACTIONTS, 1, 10), 'YYYY-MM-DD') AS ActionDate,
            SUM(has_desc) OVER (PARTITION BY AccountID ORDER BY ACTIONTS
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS g_desc,
            SUM(has_tax) OVER (PARTITION BY AccountID ORDER BY ACTIONTS
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS g_tax,
            SUM(has_broker) OVER (PARTITION BY AccountID ORDER BY ACTIONTS
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS g_broker,
            SUM(has_status) OVER (PARTITION BY AccountID ORDER BY ACTIONTS
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS g_status
        FROM events e
    ),
    carried AS (
        SELECT
            g.AccountID,
            g.CustomerID,
            g.ACTIONTS,
            g.ActionDate,
            MAX(CASE WHEN has_desc = 1 THEN AccountDesc END)
                OVER (PARTITION BY AccountID, g_desc) AS AccountDesc,
            MAX(CASE WHEN has_tax = 1 THEN TaxStatus END)
                OVER (PARTITION BY AccountID, g_tax) AS TaxStatus,
            MAX(CASE WHEN has_broker = 1 THEN BrokerID END)
                OVER (PARTITION BY AccountID, g_broker) AS BrokerID,
            MAX(CASE WHEN has_status = 1 THEN Status END)
                OVER (PARTITION BY AccountID, g_status) AS Status
        FROM grouped g
    ),
    last_of_day AS (
        SELECT
            c.*,
            ROW_NUMBER() OVER (
                PARTITION BY c.AccountID, c.ActionDate ORDER BY c.ACTIONTS DESC
            ) AS rank_in_day
        FROM carried c
    ),
    account_versions AS (
        SELECT
            d.*,
            LEAD(d.ActionDate, 1, DATE '9999-12-31') OVER (
                PARTITION BY d.AccountID ORDER BY d.ActionDate
            ) AS EndDate,
            CASE WHEN LEAD(d.ActionDate) OVER (
                PARTITION BY d.AccountID ORDER BY d.ActionDate
            ) IS NULL THEN 1 ELSE 0 END AS IsCurrent
        FROM last_of_day d
        WHERE d.rank_in_day = 1
    )
    SELECT
        v.AccountID,
        br.SK_BrokerID,
        cu.SK_CustomerID,
        v.Status,
        v.AccountDesc,
        v.TaxStatus,
        v.IsCurrent,
        1 AS BatchID,
        v.ActionDate AS EffectiveDate,
        v.EndDate
    FROM account_versions v
    JOIN DimBroker br
      ON br.BrokerID = v.BrokerID
     AND br.EffectiveDate <= v.ActionDate
     AND v.ActionDate < br.EndDate
    JOIN DimCustomer cu
      ON cu.CustomerID = v.CustomerID
     AND cu.EffectiveDate <= v.ActionDate
     AND v.ActionDate < cu.EndDate
) a;
