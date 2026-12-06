-- Industry (Clause 4.5.13): every row and column of Industry.txt, no modification.

INSERT INTO Industry (IN_ID, IN_NAME, IN_SC_ID)
SELECT IN_ID, IN_NAME, IN_SC_ID
FROM STG_INDUSTRY;
