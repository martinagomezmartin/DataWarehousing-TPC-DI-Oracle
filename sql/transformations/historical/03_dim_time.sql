-- DimTime (Clause 4.5.7): every row and column of Time.txt, no modification.
-- Oracle has no TIME type: TimeValue is kept as its 'HH:MM:SS' text, which
-- sorts and compares correctly. Other tables find a time through
-- HourID, MinuteID and SecondID.

INSERT INTO DimTime (
    SK_TimeID, TimeValue,
    HourID, HourDesc, MinuteID, MinuteDesc, SecondID, SecondDesc,
    MarketHoursFlag, OfficeHoursFlag
)
SELECT
    CAST(SK_TIMEID AS NUMBER(11)),
    TIMEVALUE,
    CAST(HOURID AS NUMBER(2)),
    HOURDESC,
    CAST(MINUTEID AS NUMBER(2)),
    MINUTEDESC,
    CAST(SECONDID AS NUMBER(2)),
    SECONDDESC,
    CASE WHEN UPPER(MARKETHOURSFLAG) = 'TRUE' THEN 1 ELSE 0 END,
    CASE WHEN UPPER(OFFICEHOURSFLAG) = 'TRUE' THEN 1 ELSE 0 END
FROM STG_TIME;
