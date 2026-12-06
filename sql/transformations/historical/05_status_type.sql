-- StatusType (Clause 4.5.16): every row and column of StatusType.txt, no modification.

INSERT INTO StatusType (ST_ID, ST_NAME)
SELECT ST_ID, ST_NAME
FROM STG_STATUS_TYPE;
