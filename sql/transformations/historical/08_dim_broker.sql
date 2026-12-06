-- DimBroker (Clause 4.5.2): the employees of HR.csv whose job code is 314.
-- HR.csv is a snapshot without history, so every broker gets one current
-- record, valid from the first date of DimDate.

INSERT INTO DimBroker (
    SK_BrokerID, BrokerID, ManagerID, FirstName, LastName, MiddleInitial,
    Branch, Office, Phone, IsCurrent, BatchID, EffectiveDate, EndDate
)
SELECT
    SEQ_SK_BROKERID.NEXTVAL,
    b.BrokerID, b.ManagerID, b.FirstName, b.LastName, b.MiddleInitial,
    b.Branch, b.Office, b.Phone, b.IsCurrent, b.BatchID, b.EffectiveDate, b.EndDate
FROM (
    SELECT
        CAST(h.EMPLOYEEID AS NUMBER(11)) AS BrokerID,
        CAST(h.MANAGERID AS NUMBER(11)) AS ManagerID,
        h.EMPLOYEEFIRSTNAME AS FirstName,
        h.EMPLOYEELASTNAME AS LastName,
        h.EMPLOYEEMI AS MiddleInitial,
        h.EMPLOYEEBRANCH AS Branch,
        h.EMPLOYEEOFFICE AS Office,
        h.EMPLOYEEPHONE AS Phone,
        1 AS IsCurrent,
        1 AS BatchID,
        (SELECT MIN(DateValue) FROM DimDate) AS EffectiveDate,
        DATE '9999-12-31' AS EndDate
    FROM STG_HR h
    WHERE h.EMPLOYEEJOBCODE = '314'
) b;
