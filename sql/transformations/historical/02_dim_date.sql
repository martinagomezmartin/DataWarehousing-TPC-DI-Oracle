-- DimDate (Clause 4.5.5): every row and column of Date.txt, no modification.
-- Only the types change: text from staging becomes NUMBER, DATE or a 0/1 flag.

INSERT INTO DimDate (
    SK_DateID, DateValue, DateDesc,
    CalendarYearID, CalendarYearDesc, CalendarQtrID, CalendarQtrDesc,
    CalendarMonthID, CalendarMonthDesc, CalendarWeekID, CalendarWeekDesc,
    DayOfWeekNum, DayOfWeekDesc,
    FiscalYearID, FiscalYearDesc, FiscalQtrID, FiscalQtrDesc,
    HolidayFlag
)
SELECT
    CAST(SK_DATEID AS NUMBER(11)),
    TO_DATE(DATEVALUE, 'YYYY-MM-DD'),
    DATEDESC,
    CAST(CALENDARYEARID AS NUMBER(4)),
    CALENDARYEARDESC,
    CAST(CALENDARQTRID AS NUMBER(5)),
    CALENDARQTRDESC,
    CAST(CALENDARMONTHID AS NUMBER(6)),
    CALENDARMONTHDESC,
    CAST(CALENDARWEEKID AS NUMBER(6)),
    CALENDARWEEKDESC,
    CAST(DAYOFWEEKNUM AS NUMBER(1)),
    DAYOFWEEKDESC,
    CAST(FISCALYEARID AS NUMBER(4)),
    FISCALYEARDESC,
    CAST(FISCALQTRID AS NUMBER(5)),
    FISCALQTRDESC,
    CASE WHEN UPPER(HOLIDAYFLAG) = 'TRUE' THEN 1 ELSE 0 END
FROM STG_DATE;
