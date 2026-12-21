-- DimCustomer (Clause 4.5.4): the customer actions of CustomerMgmt.xml
-- (NEW, UPDCUST and INACT), staged in STG_CUSTOMER_MGMT.
-- C_ID is the natural key. How the history is rebuilt:
--   1. one row per customer action (a NEW action with 2 accounts has 2 staging rows);
--   2. carry values forward: a field present in the action (see PRESENT_FIELDS,
--      even if empty) takes its new value, an absent field keeps the previous
--      value of the same customer (Clause 4.5.4.2);
--   3. daily granularity: the last action of each customer and day is kept
--      (it already contains the earlier changes of that day, Clause 4.4.1.5);
--   4. EndDate is the EffectiveDate of the next record, or 9999-12-31;
--   5. tax rates come from TaxRate, demographic data from the Prospect file.
--
-- Carrying a value forward, for one field:
--   group_x = number of actions of this customer, up to this one, that contain x
--   x       = the value of x in the only action of its group that contains it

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
    c.CustomerID, c.TaxID, c.Status, c.LastName, c.FirstName, c.MiddleInitial,
    c.Gender, c.Tier, c.DOB, c.AddressLine1, c.AddressLine2, c.PostalCode, c.City,
    c.StateProv, c.Country, c.Phone1, c.Phone2, c.Phone3, c.Email1, c.Email2,
    c.NationalTaxRateDesc, c.NationalTaxRate, c.LocalTaxRateDesc, c.LocalTaxRate,
    c.AgencyID, c.CreditRating, c.NetWorth, c.MarketingNameplate,
    c.IsCurrent, c.BatchID, c.EffectiveDate, c.EndDate
FROM (
    WITH customer_actions AS (
        -- Step 1: one row per action (account columns are not used here).
        SELECT m.*
        FROM (
            SELECT
                s.*,
                ROW_NUMBER() OVER (
                    PARTITION BY s.C_ID, s.ACTIONTS, s.ACTIONTYPE ORDER BY s.CA_ID
                ) AS rank_in_action
            FROM STG_CUSTOMER_MGMT s
            WHERE s.ACTIONTYPE IN ('NEW', 'UPDCUST', 'INACT')
        ) m
        WHERE m.rank_in_action = 1
    ),
    action_values AS (
        -- Typed values of each action, and whether each field is in the XML.
        SELECT
            CAST(a.C_ID AS NUMBER(11)) AS CustomerID,
            a.ACTIONTS,
            a.ACTIONTYPE,
            TO_DATE(SUBSTR(a.ACTIONTS, 1, 10), 'YYYY-MM-DD') AS ActionDate,
            ',' || a.PRESENT_FIELDS || ',' AS present,
            a.C_TAX_ID AS TaxID,
            a.C_L_NAME AS LastName,
            a.C_F_NAME AS FirstName,
            a.C_M_NAME AS MiddleInitial,
            a.C_GNDR AS SourceGender,
            CAST(a.C_TIER AS NUMBER(1)) AS Tier,
            TO_DATE(a.C_DOB, 'YYYY-MM-DD') AS DOB,
            a.C_ADLINE1 AS AddressLine1,
            a.C_ADLINE2 AS AddressLine2,
            a.C_ZIPCODE AS PostalCode,
            a.C_CITY AS City,
            a.C_STATE_PROV AS StateProv,
            a.C_CTRY AS Country,
            a.C_PRIM_EMAIL AS Email1,
            a.C_ALT_EMAIL AS Email2,
            a.C_NAT_TX_ID AS NationalTaxID,
            a.C_LCL_TX_ID AS LocalTaxID,
            -- Status changes only with NEW and INACT; UPDCUST keeps it.
            -- Clause 4.5.4 writes 'ACTIVE'/'INACTIVE', but the incremental
            -- updates copy StatusType.ST_NAME and the audit checks for
            -- 'Active'/'Inactive', so the StatusType names are used.
            CASE a.ACTIONTYPE
                WHEN 'NEW' THEN 'Active'
                WHEN 'INACT' THEN 'Inactive'
            END AS Status,
            -- Phone numbers (Clause 4.5.4.3): country, area and local parts,
            -- then the extension if there is one.
            CASE
                WHEN a.C_PHONE_1_CTRY_CODE IS NOT NULL AND a.C_PHONE_1_AREA_CODE IS NOT NULL
                     AND a.C_PHONE_1_LOCAL IS NOT NULL
                    THEN '+' || a.C_PHONE_1_CTRY_CODE || ' (' || a.C_PHONE_1_AREA_CODE || ') '
                         || a.C_PHONE_1_LOCAL
                WHEN a.C_PHONE_1_AREA_CODE IS NOT NULL AND a.C_PHONE_1_LOCAL IS NOT NULL
                    THEN '(' || a.C_PHONE_1_AREA_CODE || ') ' || a.C_PHONE_1_LOCAL
                WHEN a.C_PHONE_1_LOCAL IS NOT NULL
                    THEN a.C_PHONE_1_LOCAL
            END AS Phone1Base,
            a.C_PHONE_1_EXT AS Phone1Ext,
            CASE
                WHEN a.C_PHONE_2_CTRY_CODE IS NOT NULL AND a.C_PHONE_2_AREA_CODE IS NOT NULL
                     AND a.C_PHONE_2_LOCAL IS NOT NULL
                    THEN '+' || a.C_PHONE_2_CTRY_CODE || ' (' || a.C_PHONE_2_AREA_CODE || ') '
                         || a.C_PHONE_2_LOCAL
                WHEN a.C_PHONE_2_AREA_CODE IS NOT NULL AND a.C_PHONE_2_LOCAL IS NOT NULL
                    THEN '(' || a.C_PHONE_2_AREA_CODE || ') ' || a.C_PHONE_2_LOCAL
                WHEN a.C_PHONE_2_LOCAL IS NOT NULL
                    THEN a.C_PHONE_2_LOCAL
            END AS Phone2Base,
            a.C_PHONE_2_EXT AS Phone2Ext,
            CASE
                WHEN a.C_PHONE_3_CTRY_CODE IS NOT NULL AND a.C_PHONE_3_AREA_CODE IS NOT NULL
                     AND a.C_PHONE_3_LOCAL IS NOT NULL
                    THEN '+' || a.C_PHONE_3_CTRY_CODE || ' (' || a.C_PHONE_3_AREA_CODE || ') '
                         || a.C_PHONE_3_LOCAL
                WHEN a.C_PHONE_3_AREA_CODE IS NOT NULL AND a.C_PHONE_3_LOCAL IS NOT NULL
                    THEN '(' || a.C_PHONE_3_AREA_CODE || ') ' || a.C_PHONE_3_LOCAL
                WHEN a.C_PHONE_3_LOCAL IS NOT NULL
                    THEN a.C_PHONE_3_LOCAL
            END AS Phone3Base,
            a.C_PHONE_3_EXT AS Phone3Ext
        FROM customer_actions a
    ),
    action_fields AS (
        -- Finish the phone numbers and turn PRESENT_FIELDS into one 0/1 flag per field.
        SELECT
            v.*,
            CASE WHEN v.Phone1Base IS NOT NULL AND v.Phone1Ext IS NOT NULL
                THEN v.Phone1Base || v.Phone1Ext ELSE v.Phone1Base END AS Phone1,
            CASE WHEN v.Phone2Base IS NOT NULL AND v.Phone2Ext IS NOT NULL
                THEN v.Phone2Base || v.Phone2Ext ELSE v.Phone2Base END AS Phone2,
            CASE WHEN v.Phone3Base IS NOT NULL AND v.Phone3Ext IS NOT NULL
                THEN v.Phone3Base || v.Phone3Ext ELSE v.Phone3Base END AS Phone3,
            CASE WHEN INSTR(v.present, ',C_TAX_ID,') > 0 THEN 1 ELSE 0 END AS has_tax_id,
            CASE WHEN INSTR(v.present, ',C_L_NAME,') > 0 THEN 1 ELSE 0 END AS has_last_name,
            CASE WHEN INSTR(v.present, ',C_F_NAME,') > 0 THEN 1 ELSE 0 END AS has_first_name,
            CASE WHEN INSTR(v.present, ',C_M_NAME,') > 0 THEN 1 ELSE 0 END AS has_middle,
            CASE WHEN INSTR(v.present, ',C_GNDR,') > 0 THEN 1 ELSE 0 END AS has_gender,
            CASE WHEN INSTR(v.present, ',C_TIER,') > 0 THEN 1 ELSE 0 END AS has_tier,
            CASE WHEN INSTR(v.present, ',C_DOB,') > 0 THEN 1 ELSE 0 END AS has_dob,
            CASE WHEN INSTR(v.present, ',C_ADLINE1,') > 0 THEN 1 ELSE 0 END AS has_address1,
            CASE WHEN INSTR(v.present, ',C_ADLINE2,') > 0 THEN 1 ELSE 0 END AS has_address2,
            CASE WHEN INSTR(v.present, ',C_ZIPCODE,') > 0 THEN 1 ELSE 0 END AS has_postal,
            CASE WHEN INSTR(v.present, ',C_CITY,') > 0 THEN 1 ELSE 0 END AS has_city,
            CASE WHEN INSTR(v.present, ',C_STATE_PROV,') > 0 THEN 1 ELSE 0 END AS has_state,
            CASE WHEN INSTR(v.present, ',C_CTRY,') > 0 THEN 1 ELSE 0 END AS has_country,
            CASE WHEN INSTR(v.present, ',C_PRIM_EMAIL,') > 0 THEN 1 ELSE 0 END AS has_email1,
            CASE WHEN INSTR(v.present, ',C_ALT_EMAIL,') > 0 THEN 1 ELSE 0 END AS has_email2,
            CASE WHEN INSTR(v.present, ',C_NAT_TX_ID,') > 0 THEN 1 ELSE 0 END AS has_nat_tax,
            CASE WHEN INSTR(v.present, ',C_LCL_TX_ID,') > 0 THEN 1 ELSE 0 END AS has_lcl_tax,
            CASE WHEN INSTR(v.present, ',C_PHONE_1_') > 0 THEN 1 ELSE 0 END AS has_phone1,
            CASE WHEN INSTR(v.present, ',C_PHONE_2_') > 0 THEN 1 ELSE 0 END AS has_phone2,
            CASE WHEN INSTR(v.present, ',C_PHONE_3_') > 0 THEN 1 ELSE 0 END AS has_phone3,
            CASE WHEN v.Status IS NOT NULL THEN 1 ELSE 0 END AS has_status
        FROM action_values v
    ),
    grouped AS (
        -- Step 2a: running count of the actions that contain each field.
        SELECT
            f.*,
            SUM(has_tax_id) OVER (PARTITION BY CustomerID ORDER BY ACTIONTS
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS g_tax_id,
            SUM(has_last_name) OVER (PARTITION BY CustomerID ORDER BY ACTIONTS
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS g_last_name,
            SUM(has_first_name) OVER (PARTITION BY CustomerID ORDER BY ACTIONTS
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS g_first_name,
            SUM(has_middle) OVER (PARTITION BY CustomerID ORDER BY ACTIONTS
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS g_middle,
            SUM(has_gender) OVER (PARTITION BY CustomerID ORDER BY ACTIONTS
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS g_gender,
            SUM(has_tier) OVER (PARTITION BY CustomerID ORDER BY ACTIONTS
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS g_tier,
            SUM(has_dob) OVER (PARTITION BY CustomerID ORDER BY ACTIONTS
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS g_dob,
            SUM(has_address1) OVER (PARTITION BY CustomerID ORDER BY ACTIONTS
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS g_address1,
            SUM(has_address2) OVER (PARTITION BY CustomerID ORDER BY ACTIONTS
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS g_address2,
            SUM(has_postal) OVER (PARTITION BY CustomerID ORDER BY ACTIONTS
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS g_postal,
            SUM(has_city) OVER (PARTITION BY CustomerID ORDER BY ACTIONTS
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS g_city,
            SUM(has_state) OVER (PARTITION BY CustomerID ORDER BY ACTIONTS
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS g_state,
            SUM(has_country) OVER (PARTITION BY CustomerID ORDER BY ACTIONTS
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS g_country,
            SUM(has_email1) OVER (PARTITION BY CustomerID ORDER BY ACTIONTS
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS g_email1,
            SUM(has_email2) OVER (PARTITION BY CustomerID ORDER BY ACTIONTS
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS g_email2,
            SUM(has_nat_tax) OVER (PARTITION BY CustomerID ORDER BY ACTIONTS
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS g_nat_tax,
            SUM(has_lcl_tax) OVER (PARTITION BY CustomerID ORDER BY ACTIONTS
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS g_lcl_tax,
            SUM(has_phone1) OVER (PARTITION BY CustomerID ORDER BY ACTIONTS
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS g_phone1,
            SUM(has_phone2) OVER (PARTITION BY CustomerID ORDER BY ACTIONTS
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS g_phone2,
            SUM(has_phone3) OVER (PARTITION BY CustomerID ORDER BY ACTIONTS
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS g_phone3,
            SUM(has_status) OVER (PARTITION BY CustomerID ORDER BY ACTIONTS
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS g_status
        FROM action_fields f
    ),
    carried AS (
        -- Step 2b: each field takes the value of the action that last contained it.
        SELECT
            g.CustomerID,
            g.ACTIONTS,
            g.ACTIONTYPE,
            g.ActionDate,
            MAX(CASE WHEN has_tax_id = 1 THEN TaxID END)
                OVER (PARTITION BY CustomerID, g_tax_id) AS TaxID,
            MAX(CASE WHEN has_last_name = 1 THEN LastName END)
                OVER (PARTITION BY CustomerID, g_last_name) AS LastName,
            MAX(CASE WHEN has_first_name = 1 THEN FirstName END)
                OVER (PARTITION BY CustomerID, g_first_name) AS FirstName,
            MAX(CASE WHEN has_middle = 1 THEN MiddleInitial END)
                OVER (PARTITION BY CustomerID, g_middle) AS MiddleInitial,
            MAX(CASE WHEN has_gender = 1 THEN SourceGender END)
                OVER (PARTITION BY CustomerID, g_gender) AS SourceGender,
            MAX(CASE WHEN has_tier = 1 THEN Tier END)
                OVER (PARTITION BY CustomerID, g_tier) AS Tier,
            MAX(CASE WHEN has_dob = 1 THEN DOB END)
                OVER (PARTITION BY CustomerID, g_dob) AS DOB,
            MAX(CASE WHEN has_address1 = 1 THEN AddressLine1 END)
                OVER (PARTITION BY CustomerID, g_address1) AS AddressLine1,
            MAX(CASE WHEN has_address2 = 1 THEN AddressLine2 END)
                OVER (PARTITION BY CustomerID, g_address2) AS AddressLine2,
            MAX(CASE WHEN has_postal = 1 THEN PostalCode END)
                OVER (PARTITION BY CustomerID, g_postal) AS PostalCode,
            MAX(CASE WHEN has_city = 1 THEN City END)
                OVER (PARTITION BY CustomerID, g_city) AS City,
            MAX(CASE WHEN has_state = 1 THEN StateProv END)
                OVER (PARTITION BY CustomerID, g_state) AS StateProv,
            MAX(CASE WHEN has_country = 1 THEN Country END)
                OVER (PARTITION BY CustomerID, g_country) AS Country,
            MAX(CASE WHEN has_email1 = 1 THEN Email1 END)
                OVER (PARTITION BY CustomerID, g_email1) AS Email1,
            MAX(CASE WHEN has_email2 = 1 THEN Email2 END)
                OVER (PARTITION BY CustomerID, g_email2) AS Email2,
            MAX(CASE WHEN has_nat_tax = 1 THEN NationalTaxID END)
                OVER (PARTITION BY CustomerID, g_nat_tax) AS NationalTaxID,
            MAX(CASE WHEN has_lcl_tax = 1 THEN LocalTaxID END)
                OVER (PARTITION BY CustomerID, g_lcl_tax) AS LocalTaxID,
            MAX(CASE WHEN has_phone1 = 1 THEN Phone1 END)
                OVER (PARTITION BY CustomerID, g_phone1) AS Phone1,
            MAX(CASE WHEN has_phone2 = 1 THEN Phone2 END)
                OVER (PARTITION BY CustomerID, g_phone2) AS Phone2,
            MAX(CASE WHEN has_phone3 = 1 THEN Phone3 END)
                OVER (PARTITION BY CustomerID, g_phone3) AS Phone3,
            MAX(CASE WHEN has_status = 1 THEN Status END)
                OVER (PARTITION BY CustomerID, g_status) AS Status
        FROM grouped g
    ),
    last_of_day AS (
        -- Step 3: keep the last action of each customer and day.
        SELECT
            c.*,
            ROW_NUMBER() OVER (
                PARTITION BY c.CustomerID, c.ActionDate ORDER BY c.ACTIONTS DESC
            ) AS rank_in_day
        FROM carried c
    ),
    customer_versions AS (
        -- Step 4: validity period of each record.
        SELECT
            d.*,
            d.ActionDate AS EffectiveDate,
            LEAD(d.ActionDate, 1, DATE '9999-12-31') OVER (
                PARTITION BY d.CustomerID ORDER BY d.ActionDate
            ) AS EndDate,
            CASE WHEN LEAD(d.ActionDate) OVER (
                PARTITION BY d.CustomerID ORDER BY d.ActionDate
            ) IS NULL THEN 1 ELSE 0 END AS IsCurrent
        FROM last_of_day d
        WHERE d.rank_in_day = 1
    ),
    prospects AS (
        -- Demographic data and marketing nameplate (Clause 4.5.15) of each prospect.
        SELECT
            p.AGENCYID AS AgencyID,
            CAST(p.CREDITRATING AS NUMBER(5)) AS CreditRating,
            CAST(p.NETWORTH AS NUMBER(10)) AS NetWorth,
            UPPER(p.LASTNAME) AS match_last_name,
            UPPER(p.FIRSTNAME) AS match_first_name,
            UPPER(p.ADDRESSLINE1) AS match_address1,
            UPPER(p.ADDRESSLINE2) AS match_address2,
            UPPER(p.POSTALCODE) AS match_postal,
            NULLIF(SUBSTR(
                CASE WHEN CAST(p.NETWORTH AS NUMBER(12)) > 1000000
                       OR CAST(p.INCOME AS NUMBER(9)) > 200000
                    THEN '+HighValue' ELSE '' END ||
                CASE WHEN CAST(p.NUMBERCHILDREN AS NUMBER(2)) > 3
                       OR CAST(p.NUMBERCREDITCARDS AS NUMBER(2)) > 5
                    THEN '+Expenses' ELSE '' END ||
                CASE WHEN CAST(p.AGE AS NUMBER(3)) > 45
                    THEN '+Boomer' ELSE '' END ||
                CASE WHEN CAST(p.INCOME AS NUMBER(9)) < 50000
                       OR CAST(p.CREDITRATING AS NUMBER(4)) < 600
                       OR CAST(p.NETWORTH AS NUMBER(12)) < 100000
                    THEN '+MoneyAlert' ELSE '' END ||
                CASE WHEN CAST(p.NUMBERCARS AS NUMBER(2)) > 3
                       OR CAST(p.NUMBERCREDITCARDS AS NUMBER(2)) > 7
                    THEN '+Spender' ELSE '' END ||
                CASE WHEN CAST(p.AGE AS NUMBER(3)) < 25
                       AND CAST(p.NETWORTH AS NUMBER(12)) > 1000000
                    THEN '+Inherited' ELSE '' END,
            2), '') AS MarketingNameplate
        FROM STG_PROSPECT p
    )
    SELECT
        v.CustomerID,
        v.TaxID,
        v.Status,
        v.LastName,
        v.FirstName,
        v.MiddleInitial,
        CASE WHEN UPPER(v.SourceGender) IN ('M', 'F')
            THEN UPPER(v.SourceGender) ELSE 'U' END AS Gender,
        v.Tier,
        v.DOB,
        v.AddressLine1,
        v.AddressLine2,
        v.PostalCode,
        v.City,
        v.StateProv,
        v.Country,
        v.Phone1,
        v.Phone2,
        v.Phone3,
        v.Email1,
        v.Email2,
        nat.TX_NAME AS NationalTaxRateDesc,
        nat.TX_RATE AS NationalTaxRate,
        lcl.TX_NAME AS LocalTaxRateDesc,
        lcl.TX_RATE AS LocalTaxRate,
        pr.AgencyID,
        pr.CreditRating,
        pr.NetWorth,
        pr.MarketingNameplate,
        v.IsCurrent,
        1 AS BatchID,
        v.EffectiveDate,
        v.EndDate
    FROM customer_versions v
    LEFT JOIN TaxRate nat ON nat.TX_ID = v.NationalTaxID
    LEFT JOIN TaxRate lcl ON lcl.TX_ID = v.LocalTaxID
    -- Step 5: the Prospect file describes the customer at the Batch Date, so it
    -- is only applied to the latest record (and to INACT records, Clause 4.5.4.3).
    LEFT JOIN prospects pr
      ON (v.IsCurrent = 1 OR v.ACTIONTYPE = 'INACT')
     AND pr.match_last_name = UPPER(v.LastName)
     AND pr.match_first_name = UPPER(v.FirstName)
     AND pr.match_address1 = UPPER(v.AddressLine1)
     AND NVL(pr.match_address2, '~') = NVL(UPPER(v.AddressLine2), '~')
     AND pr.match_postal = UPPER(v.PostalCode)
) c;

-- Clauses 4.5.4.4 and 4.5.4.5: the tier and the date of birth are checked
-- when a customer is created (NEW action). This gives exactly the counts of
-- the audit file (C_TIER_INV, C_DOB_TO and C_DOB_TY).

-- Alert for each new customer whose tier is missing or not 1, 2 or 3.
INSERT INTO DImessages (
    MessageDateAndTime, BatchID, MessageSource, MessageText, MessageType, MessageData
)
SELECT
    CURRENT_TIMESTAMP,
    1,
    'DimCustomer',
    'Invalid customer tier',
    'Alert',
    'C_ID = ' || n.C_ID || ', C_TIER = ' || n.C_TIER
FROM (
    SELECT DISTINCT C_ID, C_TIER
    FROM STG_CUSTOMER_MGMT
    WHERE ACTIONTYPE = 'NEW'
) n
WHERE n.C_TIER IS NULL OR n.C_TIER NOT IN ('1', '2', '3');

-- Alert for each new customer born more than 100 years before the Batch Date,
-- or after it.
INSERT INTO DImessages (
    MessageDateAndTime, BatchID, MessageSource, MessageText, MessageType, MessageData
)
SELECT
    CURRENT_TIMESTAMP,
    1,
    'DimCustomer',
    'DOB out of range',
    'Alert',
    'C_ID = ' || n.C_ID || ', C_DOB = ' || n.C_DOB
FROM (
    SELECT DISTINCT C_ID, C_DOB
    FROM STG_CUSTOMER_MGMT
    WHERE ACTIONTYPE = 'NEW'
) n
CROSS JOIN (
    SELECT TO_DATE(BATCHDATE, 'YYYY-MM-DD') AS BatchDate FROM STG_BATCH_DATE
) b
WHERE TO_DATE(n.C_DOB, 'YYYY-MM-DD') < ADD_MONTHS(b.BatchDate, -1200)
   OR TO_DATE(n.C_DOB, 'YYYY-MM-DD') > b.BatchDate;
