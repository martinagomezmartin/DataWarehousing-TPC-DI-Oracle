-- TradeType (Clause 4.5.18): every row and column of TradeType.txt, no modification.

INSERT INTO TradeType (TT_ID, TT_NAME, TT_IS_SELL, TT_IS_MRKT)
SELECT TT_ID, TT_NAME, CAST(TT_IS_SELL AS NUMBER(1)), CAST(TT_IS_MRKT AS NUMBER(1))
FROM STG_TRADE_TYPE;
