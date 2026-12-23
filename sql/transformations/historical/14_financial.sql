-- Financial (Clause 4.5.14): the FIN records of the FINWIRE files, one row
-- per company and quarter (the data has no restated quarters).
-- The company is the DimCompany record valid on the PTS date. CoNameOrCIK is
-- a CIK when it is 10 characters long, otherwise a company name (60
-- characters), as in DimSecurity. The two cases are two separate joins
-- (UNION ALL) instead of one join with OR, so each can use an index or a hash.
-- FINWIRE fields keep their fixed-width padding in staging, so values are trimmed.

-- depends on DimCompany, STG_FINWIRE_FIN

INSERT INTO Financial (
    SK_CompanyID, FI_YEAR, FI_QTR, FI_QTR_START_DATE, FI_REVENUE, FI_NET_EARN,
    FI_BASIC_EPS, FI_DILUT_EPS, FI_MARGIN, FI_INVENTORY, FI_ASSETS,
    FI_LIABILITY, FI_OUT_BASIC, FI_OUT_DILUT
)
WITH fin AS (
    SELECT
        f.*,
        TO_DATE(SUBSTR(f.PTS, 1, 8), 'YYYYMMDD') AS PostedDate,
        CASE WHEN LENGTH(f.CONAMEORCIK) = 10
            THEN CAST(TRIM(f.CONAMEORCIK) AS NUMBER(11)) END AS CompanyCIK,
        CASE WHEN LENGTH(f.CONAMEORCIK) <> 10
            THEN TRIM(f.CONAMEORCIK) END AS CompanyName
    FROM STG_FINWIRE_FIN f
),
--which company each quarterly financial record belongs to 
--CoNameOrCIK can be either a CIK or a company CompanyName
with_company AS (
    SELECT fin.*, co.SK_CompanyID
    FROM fin
    JOIN DimCompany co
      ON co.CompanyID = fin.CompanyCIK
     AND co.EffectiveDate <= fin.PostedDate 
     AND fin.PostedDate < co.EndDate
    --a company can have several versions
    UNION ALL --using union instead of or to be able to use indexes and hash joins
    SELECT fin.*, co.SK_CompanyID
    FROM fin
    JOIN DimCompany co
      ON co.Name = fin.CompanyName
     AND co.EffectiveDate <= fin.PostedDate 
     AND fin.PostedDate < co.EndDate
)--TO BE aware: If two different companies ever shared a name on the same date, the record would be inserted twice.
SELECT
    SK_CompanyID,
    CAST(YEAR AS NUMBER(4)),
    CAST(QUARTER AS NUMBER(1)),
    TO_DATE(QTRSTARTDATE, 'YYYYMMDD'),
    CAST(TRIM(REVENUE) AS NUMBER(15, 2)),
    CAST(TRIM(EARNINGS) AS NUMBER(15, 2)),
    CAST(TRIM(EPS) AS NUMBER(10, 2)),
    CAST(TRIM(DILUTEDEPS) AS NUMBER(10, 2)),
    CAST(TRIM(MARGIN) AS NUMBER(10, 2)),
    CAST(TRIM(INVENTORY) AS NUMBER(15, 2)),
    CAST(TRIM(ASSETS) AS NUMBER(15, 2)),
    CAST(TRIM(LIABILITIES) AS NUMBER(15, 2)),
    CAST(TRIM(SHOUT) AS NUMBER(12)),
    CAST(TRIM(DILUTEDSHOUT) AS NUMBER(12))
FROM with_company;
