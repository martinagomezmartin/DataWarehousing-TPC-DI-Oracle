
-- Messages written by the ETL: Status, Alert, PCR, Validation, Visibility_1/2.
CREATE TABLE DImessages (
    MessageDateAndTime  TIMESTAMP(3)   NOT NULL,
    BatchID             NUMBER(5)      NOT NULL,
    MessageSource       VARCHAR2(30),
    MessageText         VARCHAR2(50)   NOT NULL,
    MessageType         VARCHAR2(12)   NOT NULL,
    MessageData         VARCHAR2(100)
);

-- AUDIT and DATE are reserved words in Oracle, so they are written in double quotes.
-- Queries must use them the same way:  SELECT "DATE" FROM "AUDIT";
CREATE TABLE "AUDIT" (
    DataSet    VARCHAR2(20)  NOT NULL,
    BatchID    NUMBER(5),
    "DATE"     DATE,
    Attribute  VARCHAR2(50)  NOT NULL,
    Value      NUMBER(15),
    -- SNUM(15,5) in Table 3.2.23 leaves 10 integer digits, but the generator
    -- writes ONE_YEAR_IN_MILLISECONDS = 31557600000 (11 digits): widened.
    DValue     NUMBER(20,5)
);