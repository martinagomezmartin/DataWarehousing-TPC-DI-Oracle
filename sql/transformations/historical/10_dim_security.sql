-- DimSecurity (Clause 4.5.6): the SEC records of the FINWIRE files.
-- Symbol is the natural key. History tracking (Clause 4.4.1): at most one
-- record per security and per day (the latest PTS of the day), and EndDate is
-- the EffectiveDate of the next record, or 9999-12-31.
-- CoNameOrCIK points to the issuing company: a 10-character value is a CIK,
-- a 60-character value is a company name. The company record used is the one
-- valid on the PTS date, so DimCompany must be loaded first.
-- Clause 4.4.1.6.1: when the company gets a new DimCompany record, the
-- security must get a new record too, with the same values and the new
-- SK_CompanyID, effective on the company record's EffectiveDate. Otherwise
-- the security (and the trades and market history that copy its
-- SK_CompanyID) would point to a company record that is no longer valid.

INSERT INTO DimSecurity (
    SK_SecurityID, Symbol, Issue, Status, Name, ExchangeID, SK_CompanyID,
    SharesOutstanding, FirstTrade, FirstTradeOnExchange, Dividend,
    IsCurrent, BatchID, EffectiveDate, EndDate
)
SELECT
    SEQ_SK_SECURITYID.NEXTVAL,
    s.Symbol, s.Issue, s.Status, s.Name, s.ExchangeID, s.SK_CompanyID,
    s.SharesOutstanding, s.FirstTrade, s.FirstTradeOnExchange, s.Dividend,
    s.IsCurrent, s.BatchID, s.EffectiveDate, s.EndDate
FROM (
    WITH security_records AS (
        SELECT
            TRIM(f.SYMBOL) AS Symbol,
            f.PTS,
            TO_DATE(SUBSTR(f.PTS, 1, 8), 'YYYYMMDD') AS EffectiveDate,
            TRIM(f.ISSUETYPE) AS Issue,
            st.ST_NAME AS Status,
            TRIM(f.NAME) AS Name,
            TRIM(f.EXID) AS ExchangeID,
            CAST(TRIM(f.SHOUT) AS NUMBER(12)) AS SharesOutstanding,
            TO_DATE(f.FIRSTTRADEDATE, 'YYYYMMDD') AS FirstTrade,
            TO_DATE(f.FIRSTTRADEEXCHG, 'YYYYMMDD') AS FirstTradeOnExchange,
            CAST(TRIM(f.DIVIDEND) AS NUMBER(10, 2)) AS Dividend,
            CASE WHEN LENGTH(f.CONAMEORCIK) = 10
                THEN CAST(TRIM(f.CONAMEORCIK) AS NUMBER(11)) END AS CompanyCIK,
            CASE WHEN LENGTH(f.CONAMEORCIK) <> 10
                THEN TRIM(f.CONAMEORCIK) END AS CompanyName
        FROM STG_FINWIRE_SEC f
        JOIN StatusType st ON st.ST_ID = TRIM(f.STATUS)
    ),
    last_of_day AS (
        SELECT
            r.*,
            ROW_NUMBER() OVER (
                PARTITION BY r.Symbol, r.EffectiveDate ORDER BY r.PTS DESC
            ) AS rank_in_day
        FROM security_records r
    ),
    with_company AS (
        SELECT
            d.*,
            co.CompanyID,
            co.SK_CompanyID,
            -- End of this security record, before the company changes are added.
            LEAD(d.EffectiveDate, 1, DATE '9999-12-31') OVER (
                PARTITION BY d.Symbol ORDER BY d.EffectiveDate
            ) AS SecurityEndDate
        FROM last_of_day d
        JOIN DimCompany co
          ON (co.CompanyID = d.CompanyCIK OR co.Name = d.CompanyName)
         AND co.EffectiveDate <= d.EffectiveDate
         AND d.EffectiveDate < co.EndDate
        WHERE d.rank_in_day = 1
    ),
    all_records AS (
        SELECT
            Symbol, Issue, Status, Name, ExchangeID, SK_CompanyID,
            SharesOutstanding, FirstTrade, FirstTradeOnExchange, Dividend,
            EffectiveDate
        FROM with_company
        UNION ALL
        -- A company record starting after the security record began and
        -- before it ends (DimCompany has at most one record per company and
        -- day, so these never fall on the day of another security record).
        SELECT
            w.Symbol, w.Issue, w.Status, w.Name, w.ExchangeID, co.SK_CompanyID,
            w.SharesOutstanding, w.FirstTrade, w.FirstTradeOnExchange, w.Dividend,
            co.EffectiveDate
        FROM with_company w
        JOIN DimCompany co
          ON co.CompanyID = w.CompanyID
         AND co.EffectiveDate > w.EffectiveDate
         AND co.EffectiveDate < w.SecurityEndDate
    )
    SELECT
        Symbol,
        Issue,
        Status,
        Name,
        ExchangeID,
        SK_CompanyID,
        SharesOutstanding,
        FirstTrade,
        FirstTradeOnExchange,
        Dividend,
        CASE WHEN LEAD(EffectiveDate) OVER (
            PARTITION BY Symbol ORDER BY EffectiveDate
        ) IS NULL THEN 1 ELSE 0 END AS IsCurrent,
        1 AS BatchID,
        EffectiveDate,
        LEAD(EffectiveDate, 1, DATE '9999-12-31') OVER (
            PARTITION BY Symbol ORDER BY EffectiveDate
        ) AS EndDate
    FROM all_records
) s;
