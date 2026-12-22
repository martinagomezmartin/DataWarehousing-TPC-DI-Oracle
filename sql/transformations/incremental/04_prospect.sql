-- Prospect, Incremental Update (Clause 4.6.14)


MERGE INTO Prospect t
USING (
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
        p.*,
        bd.SK_DateID AS batch_sk,
        CASE WHEN c.first_name IS NOT NULL THEN 1 ELSE 0 END AS is_customer,
        CASE WHEN old.AgencyID IS NULL
               OR DECODE(old.LastName,          p.LASTNAME,          0, 1) = 1
               OR DECODE(old.FirstName,         p.FIRSTNAME,         0, 1) = 1
               OR DECODE(old.MiddleInitial,     p.MIDDLEINITIAL,     0, 1) = 1
               OR DECODE(old.Gender,            p.GENDER,            0, 1) = 1
               OR DECODE(old.AddressLine1,      p.ADDRESSLINE1,      0, 1) = 1
               OR DECODE(old.AddressLine2,      p.ADDRESSLINE2,      0, 1) = 1
               OR DECODE(old.PostalCode,        p.POSTALCODE,        0, 1) = 1
               OR DECODE(old.City,              p.CITY,              0, 1) = 1
               OR DECODE(old.State,             p.STATE,             0, 1) = 1
               OR DECODE(old.Country,           p.COUNTRY,           0, 1) = 1
               OR DECODE(old.Phone,             p.PHONE,             0, 1) = 1
               OR DECODE(old.Income,            p.income_n,          0, 1) = 1
               OR DECODE(old.NumberCars,        p.cars_n,            0, 1) = 1
               OR DECODE(old.NumberChildren,    p.children_n,        0, 1) = 1
               OR DECODE(old.MaritalStatus,     p.MARITALSTATUS,     0, 1) = 1
               OR DECODE(old.Age,               p.age_n,             0, 1) = 1
               OR DECODE(old.CreditRating,      p.credit_n,          0, 1) = 1
               OR DECODE(old.OwnOrRentFlag,     p.OWNORRENTFLAG,     0, 1) = 1
               OR DECODE(old.Employer,          p.EMPLOYER,          0, 1) = 1
               OR DECODE(old.NumberCreditCards, p.cards_n,           0, 1) = 1
               OR DECODE(old.NetWorth,          p.networth_n,        0, 1) = 1
            THEN 1 ELSE 0 END AS is_changed,
        -- 0 if the AgencyID exists and 21 fields are unchanged. 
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
        2) AS nameplate
    FROM prospects p
    CROSS JOIN batch_date bd
    LEFT JOIN Prospect old ON old.AgencyID = p.AGENCYID
    LEFT JOIN customers c
      ON c.first_name = UPPER(p.FIRSTNAME)
     AND c.last_name = UPPER(p.LASTNAME)
     AND c.address1 = UPPER(p.ADDRESSLINE1)
     AND c.address2 = NVL(UPPER(p.ADDRESSLINE2), '~')
     AND c.postal = UPPER(p.POSTALCODE)
) s
ON (t.AgencyID = s.AGENCYID)
WHEN MATCHED THEN UPDATE SET
    t.SK_RecordDateID    = s.batch_sk,
    t.SK_UpdateDateID    = CASE WHEN s.is_changed = 1 THEN s.batch_sk ELSE t.SK_UpdateDateID END,
    t.BatchID            = CASE WHEN s.is_changed = 1 THEN :batch_id ELSE t.BatchID END,
    t.IsCustomer         = s.is_customer,
    t.LastName           = s.LASTNAME,
    t.FirstName          = s.FIRSTNAME,
    t.MiddleInitial      = s.MIDDLEINITIAL,
    t.Gender             = s.GENDER,
    t.AddressLine1       = s.ADDRESSLINE1,
    t.AddressLine2       = s.ADDRESSLINE2,
    t.PostalCode         = s.POSTALCODE,
    t.City               = s.CITY,
    t.State              = s.STATE,
    t.Country            = s.COUNTRY,
    t.Phone              = s.PHONE,
    t.Income             = s.income_n,
    t.NumberCars         = s.cars_n,
    t.NumberChildren     = s.children_n,
    t.MaritalStatus      = s.MARITALSTATUS,
    t.Age                = s.age_n,
    t.CreditRating       = s.credit_n,
    t.OwnOrRentFlag      = s.OWNORRENTFLAG,
    t.Employer           = s.EMPLOYER,
    t.NumberCreditCards  = s.cards_n,
    t.NetWorth           = s.networth_n,
    t.MarketingNameplate = s.nameplate
WHEN NOT MATCHED THEN INSERT (
    AgencyID, SK_RecordDateID, SK_UpdateDateID, BatchID, IsCustomer,
    LastName, FirstName, MiddleInitial, Gender, AddressLine1, AddressLine2,
    PostalCode, City, State, Country, Phone, Income, NumberCars,
    NumberChildren, MaritalStatus, Age, CreditRating, OwnOrRentFlag, Employer,
    NumberCreditCards, NetWorth, MarketingNameplate
) VALUES (
    s.AGENCYID, s.batch_sk, s.batch_sk, :batch_id, s.is_customer,
    s.LASTNAME, s.FIRSTNAME, s.MIDDLEINITIAL, s.GENDER, s.ADDRESSLINE1, s.ADDRESSLINE2,
    s.POSTALCODE, s.CITY, s.STATE, s.COUNTRY, s.PHONE, s.income_n, s.cars_n,
    s.children_n, s.MARITALSTATUS, s.age_n, s.credit_n, s.OWNORRENTFLAG, s.EMPLOYER,
    s.cards_n, s.networth_n, s.nameplate
);



-- DIMESSAGES: three Status messages. They are written before the MERGE because afterwards inserted and updated rows can no longer be told apart from unchanged ones. Both statements run in the same transaction.

INSERT INTO DImessages (
    MessageDateAndTime, BatchID, MessageSource, MessageText, MessageType, MessageData
)
WITH compared AS (
    SELECT
        CASE WHEN t.AgencyID IS NULL THEN 1 ELSE 0 END AS is_new,
        CASE WHEN t.AgencyID IS NOT NULL AND (
               DECODE(t.LastName,          p.LASTNAME,          0, 1) = 1
            OR DECODE(t.FirstName,         p.FIRSTNAME,         0, 1) = 1
            OR DECODE(t.MiddleInitial,     p.MIDDLEINITIAL,     0, 1) = 1
            OR DECODE(t.Gender,            p.GENDER,            0, 1) = 1
            OR DECODE(t.AddressLine1,      p.ADDRESSLINE1,      0, 1) = 1
            OR DECODE(t.AddressLine2,      p.ADDRESSLINE2,      0, 1) = 1
            OR DECODE(t.PostalCode,        p.POSTALCODE,        0, 1) = 1
            OR DECODE(t.City,              p.CITY,              0, 1) = 1
            OR DECODE(t.State,             p.STATE,             0, 1) = 1
            OR DECODE(t.Country,           p.COUNTRY,           0, 1) = 1
            OR DECODE(t.Phone,             p.PHONE,             0, 1) = 1
            OR DECODE(t.Income,            CAST(p.INCOME AS NUMBER(9)),            0, 1) = 1
            OR DECODE(t.NumberCars,        CAST(p.NUMBERCARS AS NUMBER(2)),        0, 1) = 1
            OR DECODE(t.NumberChildren,    CAST(p.NUMBERCHILDREN AS NUMBER(2)),    0, 1) = 1
            OR DECODE(t.MaritalStatus,     p.MARITALSTATUS,     0, 1) = 1
            OR DECODE(t.Age,               CAST(p.AGE AS NUMBER(3)),               0, 1) = 1
            OR DECODE(t.CreditRating,      CAST(p.CREDITRATING AS NUMBER(4)),      0, 1) = 1
            OR DECODE(t.OwnOrRentFlag,     p.OWNORRENTFLAG,     0, 1) = 1
            OR DECODE(t.Employer,          p.EMPLOYER,          0, 1) = 1
            OR DECODE(t.NumberCreditCards, CAST(p.NUMBERCREDITCARDS AS NUMBER(2)), 0, 1) = 1
            OR DECODE(t.NetWorth,          CAST(p.NETWORTH AS NUMBER(12)),         0, 1) = 1
        ) THEN 1 ELSE 0 END AS is_updated
    FROM STG_PROSPECT p
    LEFT JOIN Prospect t ON t.AgencyID = p.AGENCYID
)
SELECT CURRENT_TIMESTAMP, :batch_id, 'Prospect', 'Source rows', 'Status', TO_CHAR(COUNT(*))
FROM compared
UNION ALL
SELECT CURRENT_TIMESTAMP, :batch_id, 'Prospect', 'Inserted rows', 'Status', TO_CHAR(SUM(is_new))
FROM compared
UNION ALL
SELECT CURRENT_TIMESTAMP, :batch_id, 'Prospect', 'Updated rows', 'Status', TO_CHAR(SUM(is_updated))
FROM compared;
