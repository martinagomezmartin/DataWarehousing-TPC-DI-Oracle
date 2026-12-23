-- DimCustomer, Incremental Update (Clause 4.6.4)
-- DimCustomer keeps its history: a changed customer gets a new record, and the
-- old record is closed (Clause 4.4.1.3). Two things can change a customer:
--   * a row in Customer.txt: CDC_FLAG 'I' = new customer, 'U' = update.
--     A 'U' row contains all the fields, so nothing is carried forward;
--   * new demographic data in Prospect.csv for a customer that is not in
--     Customer.txt (Clause 4.4.1.6.2).
-- Step 1 inserts the new records, step 2 closes the old ones. In this order,
-- step 1 can still read the current record of each customer.
-- Run first: DimAccount, Prospect and FactWatches read DimCustomer.

-- Step 1: the new records
INSERT INTO DimCustomer (
    SK_CustomerID, CustomerID, TaxID, Status, LastName, FirstName, MiddleInitial,
    Gender, Tier, DOB, AddressLine1, AddressLine2, PostalCode, City, StateProv,
    Country, Phone1, Phone2, Phone3, Email1, Email2,
    NationalTaxRateDesc, NationalTaxRate, LocalTaxRateDesc, LocalTaxRate,
    AgencyID, CreditRating, NetWorth, MarketingNameplate,
    IsCurrent, BatchID, EffectiveDate, EndDate
)
SELECT
    SEQ_SK_CUSTOMERID.NEXTVAL,
    n.CustomerID, n.TaxID, n.Status, n.LastName, n.FirstName, n.MiddleInitial,
    n.Gender, n.Tier, n.DOB, n.AddressLine1, n.AddressLine2, n.PostalCode, n.City,
    n.StateProv, n.Country, n.Phone1, n.Phone2, n.Phone3, n.Email1, n.Email2,
    n.NationalTaxRateDesc, n.NationalTaxRate, n.LocalTaxRateDesc, n.LocalTaxRate,
    n.AgencyID, n.CreditRating, n.NetWorth, n.MarketingNameplate,
    1, :batch_id, n.EffectiveDate, DATE '9999-12-31'
FROM (
    WITH batch_date AS (
        SELECT TO_DATE(BATCHDATE, 'YYYY-MM-DD') AS BatchDate FROM STG_BATCH_DATE
    ),
    last_rows AS (
        -- One row per customer: the last one of the day (Clause 4.4.1.5).
        -- CDC_DSN gives the order; it is text in staging, so convert it.
        SELECT
            s.*,
            ROW_NUMBER() OVER (
                PARTITION BY s.C_ID ORDER BY CAST(s.CDC_DSN AS NUMBER(12)) DESC
            ) AS row_num
        FROM STG_CUSTOMER s
    ),
    file_customers AS (
        -- The customers of Customer.txt, transformed (Clause 4.6.4.3).
        SELECT
            CAST(s.C_ID AS NUMBER(11)) AS CustomerID,
            s.C_TAX_ID AS TaxID,
            st.ST_NAME AS Status,
            s.C_L_NAME AS LastName,
            s.C_F_NAME AS FirstName,
            s.C_M_NAME AS MiddleInitial,
            CASE WHEN UPPER(s.C_GNDR) IN ('M', 'F')
                THEN UPPER(s.C_GNDR) ELSE 'U' END AS Gender,
            CAST(s.C_TIER AS NUMBER(1)) AS Tier,
            TO_DATE(s.C_DOB, 'YYYY-MM-DD') AS DOB,
            s.C_ADLINE1 AS AddressLine1,
            s.C_ADLINE2 AS AddressLine2,
            s.C_ZIPCODE AS PostalCode,
            s.C_CITY AS City,
            s.C_STATE_PROV AS StateProv,
            s.C_CTRY AS Country,
            -- Phone numbers: country, area and local parts, then the extension.
            -- Oracle reads NULL as '' in ||, so a missing extension adds nothing.
            CASE
                WHEN s.C_LOCAL_1 IS NULL THEN NULL
                WHEN s.C_AREA_1 IS NULL THEN s.C_LOCAL_1 || s.C_EXT_1
                WHEN s.C_CTRY_1 IS NULL
                    THEN '(' || s.C_AREA_1 || ') ' || s.C_LOCAL_1 || s.C_EXT_1
                ELSE '+' || s.C_CTRY_1 || ' (' || s.C_AREA_1 || ') ' || s.C_LOCAL_1 || s.C_EXT_1
            END AS Phone1,
            CASE
                WHEN s.C_LOCAL_2 IS NULL THEN NULL
                WHEN s.C_AREA_2 IS NULL THEN s.C_LOCAL_2 || s.C_EXT_2
                WHEN s.C_CTRY_2 IS NULL
                    THEN '(' || s.C_AREA_2 || ') ' || s.C_LOCAL_2 || s.C_EXT_2
                ELSE '+' || s.C_CTRY_2 || ' (' || s.C_AREA_2 || ') ' || s.C_LOCAL_2 || s.C_EXT_2
            END AS Phone2,
            CASE
                WHEN s.C_LOCAL_3 IS NULL THEN NULL
                WHEN s.C_AREA_3 IS NULL THEN s.C_LOCAL_3 || s.C_EXT_3
                WHEN s.C_CTRY_3 IS NULL
                    THEN '(' || s.C_AREA_3 || ') ' || s.C_LOCAL_3 || s.C_EXT_3
                ELSE '+' || s.C_CTRY_3 || ' (' || s.C_AREA_3 || ') ' || s.C_LOCAL_3 || s.C_EXT_3
            END AS Phone3,
            s.C_EMAIL_1 AS Email1,
            s.C_EMAIL_2 AS Email2,
            nat.TX_NAME AS NationalTaxRateDesc,
            nat.TX_RATE AS NationalTaxRate,
            lcl.TX_NAME AS LocalTaxRateDesc,
            lcl.TX_RATE AS LocalTaxRate
        FROM last_rows s
        JOIN StatusType st ON st.ST_ID = s.C_ST_ID
        LEFT JOIN TaxRate nat ON nat.TX_ID = s.C_NAT_TX_ID
        LEFT JOIN TaxRate lcl ON lcl.TX_ID = s.C_LCL_TX_ID
        WHERE s.row_num = 1
    ),
    candidates AS (
        -- The customers of the file, always written ...
        SELECT
            f.*,
            1 AS in_file,
            CAST(NULL AS VARCHAR2(30)) AS old_agency,
            CAST(NULL AS NUMBER(5)) AS old_credit,
            CAST(NULL AS NUMBER(10)) AS old_networth,
            CAST(NULL AS VARCHAR2(100)) AS old_nameplate
        FROM file_customers f
        UNION ALL
        -- ... and all the other customers, written only if their demographic
        -- data changed (see the last WHERE).
        SELECT
            c.CustomerID, c.TaxID, c.Status, c.LastName, c.FirstName, c.MiddleInitial,
            c.Gender, c.Tier, c.DOB, c.AddressLine1, c.AddressLine2, c.PostalCode,
            c.City, c.StateProv, c.Country, c.Phone1, c.Phone2, c.Phone3,
            c.Email1, c.Email2, c.NationalTaxRateDesc, c.NationalTaxRate,
            c.LocalTaxRateDesc, c.LocalTaxRate,
            0 AS in_file,
            c.AgencyID, c.CreditRating, c.NetWorth, c.MarketingNameplate
        FROM DimCustomer c
        WHERE c.IsCurrent = 1
          AND NOT EXISTS (
              SELECT 1 FROM file_customers f WHERE f.CustomerID = c.CustomerID
          )
    ),
    all_prospects AS (
        -- Prospect.csv of this batch. This script runs before the Prospect one,
        -- so the new values are only in the staging table.
        SELECT
            1 AS priority,
            p.AGENCYID AS AgencyID,
            CAST(p.CREDITRATING AS NUMBER(5)) AS CreditRating,
            CAST(p.NETWORTH AS NUMBER(12)) AS NetWorth,
            -- Same tags as in 04_prospect.sql.
            SUBSTR(
                CASE WHEN CAST(p.NETWORTH AS NUMBER(12)) > 1000000
                       OR CAST(p.INCOME AS NUMBER(9)) > 200000
                    THEN '+HighValue' END ||
                CASE WHEN CAST(p.NUMBERCHILDREN AS NUMBER(2)) > 3
                       OR CAST(p.NUMBERCREDITCARDS AS NUMBER(2)) > 5
                    THEN '+Expenses' END ||
                CASE WHEN CAST(p.AGE AS NUMBER(3)) > 45
                    THEN '+Boomer' END ||
                CASE WHEN CAST(p.INCOME AS NUMBER(9)) < 50000
                       OR CAST(p.CREDITRATING AS NUMBER(4)) < 600
                       OR CAST(p.NETWORTH AS NUMBER(12)) < 100000
                    THEN '+MoneyAlert' END ||
                CASE WHEN CAST(p.NUMBERCARS AS NUMBER(2)) > 3
                       OR CAST(p.NUMBERCREDITCARDS AS NUMBER(2)) > 7
                    THEN '+Spender' END ||
                CASE WHEN CAST(p.AGE AS NUMBER(3)) < 25
                       AND CAST(p.NETWORTH AS NUMBER(12)) > 1000000
                    THEN '+Inherited' END,
            2) AS MarketingNameplate,
            UPPER(p.LASTNAME) AS match_last_name,
            UPPER(p.FIRSTNAME) AS match_first_name,
            UPPER(p.ADDRESSLINE1) AS match_address1,
            NVL(UPPER(p.ADDRESSLINE2), '~') AS match_address2,
            UPPER(p.POSTALCODE) AS match_postal
        FROM STG_PROSPECT p
        UNION ALL
        -- The prospects of the earlier batches.
        SELECT
            2 AS priority,
            p.AgencyID,
            p.CreditRating,
            p.NetWorth,
            p.MarketingNameplate,
            UPPER(p.LastName),
            UPPER(p.FirstName),
            UPPER(p.AddressLine1),
            NVL(UPPER(p.AddressLine2), '~'),
            UPPER(p.PostalCode)
        FROM Prospect p
    ),
    ranked_prospects AS (
        -- The latest data of each person: this batch before the earlier ones.
        SELECT
            a.*,
            ROW_NUMBER() OVER (
                PARTITION BY match_last_name, match_first_name, match_address1,
                             match_address2, match_postal
                ORDER BY priority, AgencyID
            ) AS row_num
        FROM all_prospects a
    )
    SELECT
        c.CustomerID, c.TaxID, c.Status, c.LastName, c.FirstName, c.MiddleInitial,
        c.Gender, c.Tier, c.DOB, c.AddressLine1, c.AddressLine2, c.PostalCode,
        c.City, c.StateProv, c.Country, c.Phone1, c.Phone2, c.Phone3,
        c.Email1, c.Email2, c.NationalTaxRateDesc, c.NationalTaxRate,
        c.LocalTaxRateDesc, c.LocalTaxRate,
        pr.AgencyID, pr.CreditRating, pr.NetWorth, pr.MarketingNameplate,
        bd.BatchDate AS EffectiveDate
    FROM candidates c
    CROSS JOIN batch_date bd
    LEFT JOIN ranked_prospects pr
      ON pr.row_num = 1
     AND pr.match_last_name = UPPER(c.LastName)
     AND pr.match_first_name = UPPER(c.FirstName)
     AND pr.match_address1 = UPPER(c.AddressLine1)
     AND pr.match_address2 = NVL(UPPER(c.AddressLine2), '~')
     AND pr.match_postal = UPPER(c.PostalCode)
    -- DECODE(a, b, 0, 1) = 1 means "a and b are different"; unlike <>, it also
    -- works with NULL.
    WHERE c.in_file = 1
       OR (pr.AgencyID IS NOT NULL
           AND (DECODE(c.old_agency,    pr.AgencyID,           0, 1) = 1
             OR DECODE(c.old_credit,    pr.CreditRating,       0, 1) = 1
             OR DECODE(c.old_networth,  pr.NetWorth,           0, 1) = 1
             OR DECODE(c.old_nameplate, pr.MarketingNameplate, 0, 1) = 1))
) n;

-- Step 2: close the old record of each customer that got a new one.
-- Its EndDate is the EffectiveDate of the new record: the Batch Date.
UPDATE DimCustomer
SET IsCurrent = 0,
    EndDate = (SELECT TO_DATE(BATCHDATE, 'YYYY-MM-DD') FROM STG_BATCH_DATE)
WHERE IsCurrent = 1
  AND BatchID < :batch_id
  AND CustomerID IN (
      SELECT CustomerID FROM DimCustomer WHERE BatchID = :batch_id
  );

-- Clause 4.6.4.4: Alert for each customer of the file whose tier is missing or
-- not 1, 2 or 3. New and updated customers are both checked, unlike in the
-- Historical Load, where only the NEW actions match the audit file.
INSERT INTO DImessages (
    MessageDateAndTime, BatchID, MessageSource, MessageText, MessageType, MessageData
)
SELECT
    CURRENT_TIMESTAMP,
    :batch_id,
    'DimCustomer',
    'Invalid customer tier',
    'Alert',
    'C_ID = ' || s.C_ID || ', C_TIER = ' || s.C_TIER
FROM STG_CUSTOMER s
WHERE s.C_TIER IS NULL OR s.C_TIER NOT IN ('1', '2', '3');

-- Clause 4.6.4.5: Alert for each customer of the file born more than 100 years
-- before the Batch Date, or after it.
INSERT INTO DImessages (
    MessageDateAndTime, BatchID, MessageSource, MessageText, MessageType, MessageData
)
SELECT
    CURRENT_TIMESTAMP,
    :batch_id,
    'DimCustomer',
    'DOB out of range',
    'Alert',
    'C_ID = ' || s.C_ID || ', C_DOB = ' || s.C_DOB
FROM STG_CUSTOMER s
CROSS JOIN (
    SELECT TO_DATE(BATCHDATE, 'YYYY-MM-DD') AS BatchDate FROM STG_BATCH_DATE
) b
WHERE TO_DATE(s.C_DOB, 'YYYY-MM-DD') < ADD_MONTHS(b.BatchDate, -1200)
   OR TO_DATE(s.C_DOB, 'YYYY-MM-DD') > b.BatchDate;
