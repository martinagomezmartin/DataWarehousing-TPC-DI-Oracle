-- TaxRate (Clause 4.5.17): every row and column of TaxRate.txt, no modification.

INSERT INTO TaxRate (TX_ID, TX_NAME, TX_RATE)
SELECT TX_ID, TX_NAME, CAST(TX_RATE AS NUMBER(6, 5))
FROM STG_TAX_RATE;
