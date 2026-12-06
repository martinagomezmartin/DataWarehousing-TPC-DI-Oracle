-- DimCompany (Clause 4.5.3): the CMP records of the FINWIRE files.
-- CIK is the natural key. History tracking (Clause 4.4.1):
--   * at most one record per company and per day: the latest PTS of the day;
--   * a record identical to the previous one (only PTS changed) is skipped;
--   * EndDate is the EffectiveDate of the next record, or 9999-12-31.
-- FINWIRE fields keep their fixed-width padding in staging, so values are trimmed.

INSERT INTO DimCompany (
    SK_CompanyID, CompanyID, Status, Name, Industry, SPrating, isLowGrade, CEO,
    AddressLine1, AddressLine2, PostalCode, City, StateProv, Country,
    Description, FoundingDate, IsCurrent, BatchID, EffectiveDate, EndDate
)
SELECT
    SEQ_SK_COMPANYID.NEXTVAL,
    c.CompanyID, c.Status, c.Name, c.Industry, c.SPrating, c.isLowGrade, c.CEO,
    c.AddressLine1, c.AddressLine2, c.PostalCode, c.City, c.StateProv, c.Country,
    c.Description, c.FoundingDate, c.IsCurrent, c.BatchID, c.EffectiveDate, c.EndDate
FROM (
    WITH company_records AS (
        -- One row per CMP record, with the reference tables already joined.
        SELECT
            CAST(TRIM(f.CIK) AS NUMBER(11)) AS CompanyID,
            f.PTS,
            TO_DATE(SUBSTR(f.PTS, 1, 8), 'YYYYMMDD') AS EffectiveDate,
            st.ST_NAME AS Status,
            TRIM(f.COMPANYNAME) AS Name,
            ind.IN_NAME AS Industry,
            TRIM(f.SPRATING) AS SourceSPRating,
            TRIM(f.CEONAME) AS CEO,
            TRIM(f.ADDRLINE1) AS AddressLine1,
            TRIM(f.ADDRLINE2) AS AddressLine2,
            TRIM(f.POSTALCODE) AS PostalCode,
            TRIM(f.CITY) AS City,
            TRIM(f.STATEPROVINCE) AS StateProv,
            TRIM(f.COUNTRY) AS Country,
            TRIM(f.DESCRIPTION) AS Description,
            TO_DATE(f.FOUNDINGDATE, 'YYYYMMDD') AS FoundingDate
        FROM STG_FINWIRE_CMP f
        JOIN StatusType st ON st.ST_ID = TRIM(f.STATUS)
        JOIN Industry ind ON ind.IN_ID = TRIM(f.INDUSTRYID)
    ),
    last_of_day AS (
        -- Daily granularity: keep the latest record of each company and day.
        SELECT
            r.*,
            ROW_NUMBER() OVER (
                PARTITION BY r.CompanyID, r.EffectiveDate ORDER BY r.PTS DESC
            ) AS rank_in_day,
            -- All business columns in one text, to compare two records at once.
            NVL(r.Status, '~') || '|' || NVL(r.Name, '~') || '|' ||
            NVL(r.Industry, '~') || '|' || NVL(r.SourceSPRating, '~') || '|' ||
            NVL(r.CEO, '~') || '|' || NVL(r.AddressLine1, '~') || '|' ||
            NVL(r.AddressLine2, '~') || '|' || NVL(r.PostalCode, '~') || '|' ||
            NVL(r.City, '~') || '|' || NVL(r.StateProv, '~') || '|' ||
            NVL(r.Country, '~') || '|' || NVL(r.Description, '~') || '|' ||
            NVL(TO_CHAR(r.FoundingDate, 'YYYYMMDD'), '~') AS signature
        FROM company_records r
    ),
    compared AS (
        SELECT
            d.*,
            LAG(d.signature) OVER (
                PARTITION BY d.CompanyID ORDER BY d.EffectiveDate
            ) AS previous_signature
        FROM last_of_day d
        WHERE d.rank_in_day = 1
    ),
    changes AS (
        -- Unchanged records (same content, only a new PTS) are not recorded.
        SELECT *
        FROM compared
        WHERE previous_signature IS NULL OR previous_signature <> signature
    ),
    rated AS (
        SELECT
            ch.*,
            CASE WHEN ch.SourceSPRating IN (
                'AAA', 'AA+', 'AA', 'AA-', 'A+', 'A', 'A-',
                'BBB+', 'BBB', 'BBB-', 'BB+', 'BB', 'BB-', 'B+', 'B', 'B-',
                'CCC+', 'CCC', 'CCC-', 'CC', 'C', 'D'
            ) THEN 1 ELSE 0 END AS valid_rating
        FROM changes ch
    )
    SELECT
        CompanyID,
        Status,
        Name,
        Industry,
        -- An invalid rating is stored as NULL (an Alert is written below).
        CASE WHEN valid_rating = 1 THEN SourceSPRating END AS SPrating,
        CASE
            WHEN valid_rating = 0 THEN NULL
            WHEN SourceSPRating LIKE 'A%' OR SourceSPRating LIKE 'BBB%' THEN 0
            ELSE 1
        END AS isLowGrade,
        CEO,
        AddressLine1,
        AddressLine2,
        PostalCode,
        City,
        StateProv,
        Country,
        Description,
        FoundingDate,
        CASE WHEN LEAD(EffectiveDate) OVER (
            PARTITION BY CompanyID ORDER BY EffectiveDate
        ) IS NULL THEN 1 ELSE 0 END AS IsCurrent,
        1 AS BatchID,
        EffectiveDate,
        LEAD(EffectiveDate, 1, DATE '9999-12-31') OVER (
            PARTITION BY CompanyID ORDER BY EffectiveDate
        ) AS EndDate
    FROM rated
) c;

-- Clause 4.5.3.3: one Alert per CMP record whose SPRating is not a valid
-- Standard & Poor rating.
INSERT INTO DImessages (
    MessageDateAndTime, BatchID, MessageSource, MessageText, MessageType, MessageData
)
SELECT
    CURRENT_TIMESTAMP,
    1,
    'DimCompany',
    'Invalid SPRating',
    'Alert',
    'CO_ID = ' || TRIM(f.CIK) || ', CO_SP_RATE = ' || TRIM(f.SPRATING)
FROM STG_FINWIRE_CMP f
WHERE TRIM(f.SPRATING) NOT IN (
    'AAA', 'AA+', 'AA', 'AA-', 'A+', 'A', 'A-',
    'BBB+', 'BBB', 'BBB-', 'BB+', 'BB', 'BB-', 'B+', 'B', 'B-',
    'CCC+', 'CCC', 'CCC-', 'CC', 'C', 'D'
);
