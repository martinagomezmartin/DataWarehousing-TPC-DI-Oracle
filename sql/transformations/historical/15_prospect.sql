-- Prospect (Clause 4.5.15): every row of Prospect.csv.
--   * SK_RecordDateID and SK_UpdateDateID: the DimDate key of the Batch Date;
--   * IsCustomer: 1 if the prospect matches a current, Active DimCustomer
--     record on FirstName, LastName, AddressLine1, AddressLine2 and
--     PostalCode, upper-cased (AddressLine2 may be NULL on both sides);
--   * MarketingNameplate: the tags of Clause 4.5.15.1, in order, joined by
--     '+', NULL if none applies (same rule as in 11_dim_customer.sql).
-- DimCustomer must be loaded first.

INSERT INTO Prospect (
    AgencyID, SK_RecordDateID, SK_UpdateDateID, BatchID, IsCustomer,
    LastName, FirstName, MiddleInitial, Gender, AddressLine1, AddressLine2,
    PostalCode, City, State, Country, Phone, Income, NumberCars,
    NumberChildren, MaritalStatus, Age, CreditRating, OwnOrRentFlag, Employer,
    NumberCreditCards, NetWorth, MarketingNameplate
)
WITH batch_date AS (
    SELECT d.SK_DateID
    FROM STG_BATCH_DATE b
    JOIN DimDate d ON d.DateValue = TO_DATE(b.BATCHDATE, 'YYYY-MM-DD')
),
customers AS (
    -- Current, active customers, in the form used for matching.
    SELECT DISTINCT
        UPPER(FirstName) AS first_name,
        UPPER(LastName) AS last_name,
        UPPER(AddressLine1) AS address1,
        NVL(UPPER(AddressLine2), '~') AS address2,
        UPPER(PostalCode) AS postal
    FROM DimCustomer
    WHERE IsCurrent = 1 AND Status = 'Active'
),
prospects AS (
    SELECT
        p.*,
        CAST(p.INCOME AS NUMBER(9)) AS income_n,
        CAST(p.NUMBERCARS AS NUMBER(2)) AS cars_n,
        CAST(p.NUMBERCHILDREN AS NUMBER(2)) AS children_n,
        CAST(p.AGE AS NUMBER(3)) AS age_n,
        CAST(p.CREDITRATING AS NUMBER(4)) AS credit_n,
        CAST(p.NUMBERCREDITCARDS AS NUMBER(2)) AS cards_n,
        CAST(p.NETWORTH AS NUMBER(12)) AS networth_n
    FROM STG_PROSPECT p
)
SELECT
    p.AGENCYID,
    bd.SK_DateID,
    bd.SK_DateID,
    1,
    CASE WHEN c.first_name IS NOT NULL THEN 1 ELSE 0 END,
    p.LASTNAME,
    p.FIRSTNAME,
    p.MIDDLEINITIAL,
    p.GENDER,
    p.ADDRESSLINE1,
    p.ADDRESSLINE2,
    p.POSTALCODE,
    p.CITY,
    p.STATE,
    p.COUNTRY,
    p.PHONE,
    p.income_n,
    p.cars_n,
    p.children_n,
    p.MARITALSTATUS,
    p.age_n,
    p.credit_n,
    p.OWNORRENTFLAG,
    p.EMPLOYER,
    p.cards_n,
    p.networth_n,
    -- Oracle stores '' as NULL, so no tag at all gives NULL.
    SUBSTR(
        CASE WHEN p.networth_n > 1000000 OR p.income_n > 200000
            THEN '+HighValue' END ||
        CASE WHEN p.children_n > 3 OR p.cards_n > 5
            THEN '+Expenses' END ||
        CASE WHEN p.age_n > 45
            THEN '+Boomer' END ||
        CASE WHEN p.income_n < 50000 OR p.credit_n < 600 OR p.networth_n < 100000
            THEN '+MoneyAlert' END ||
        CASE WHEN p.cars_n > 3 OR p.cards_n > 7
            THEN '+Spender' END ||
        CASE WHEN p.age_n < 25 AND p.networth_n > 1000000
            THEN '+Inherited' END,
    2)
FROM prospects p
CROSS JOIN batch_date bd
LEFT JOIN customers c
  ON c.first_name = UPPER(p.FIRSTNAME)
 AND c.last_name = UPPER(p.LASTNAME)
 AND c.address1 = UPPER(p.ADDRESSLINE1)
 AND c.address2 = NVL(UPPER(p.ADDRESSLINE2), '~')
 AND c.postal = UPPER(p.POSTALCODE);

-- Clause 4.5.15.2: one Status message with the number of rows inserted.
INSERT INTO DImessages (
    MessageDateAndTime, BatchID, MessageSource, MessageText, MessageType, MessageData
)
SELECT CURRENT_TIMESTAMP, 1, 'Prospect', 'Inserted rows', 'Status', TO_CHAR(COUNT(*))
FROM Prospect
WHERE BatchID = 1;
