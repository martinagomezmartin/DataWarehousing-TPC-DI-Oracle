# TPC-DI 
TPC-DI benchmark represents a **retail brokerage**

## Clause 1: Benchmark Overview

![TPC-DI model](Images/Model.png)

**TPC-DI**: measures all systems involved in moving and transforming data from the Staging Area to the Data Warehouse.

It does not attempt to benchmark the data extraction from wide range of data sources (intractable problem)

#### OLTP 
Information about securities market trading and the entities involved<br>customers, accounts, brokers, securities, trade details, account balances, market information...  represented as flat files 

- **Historical Load**: Files are full extracts containing all the rows in the table. 

- **Incremental updates**: Extracts are Changed Data Capture (CDC) which are extracts of changes to the tables since the last extract and contain additional attributes (“CDC_FLAG” ,“CDC_DSN”) at the beginning of each row. Rows that have not changed since the last extract will not appear
- Files are: 
    -  Account.txt  (Incremental Update) 
    - Customer.txt  (Incremental Update) 
    - Trade.txt  (Historical Load and Incremental Update) 
    - TradeHistory.txt  (Historical Load)
    - CashTransaction.txt  (Historical Load and Incremental Update) 
    - HoldingHistory.txt  (Historical Load and Incremental Update) 
    - DailyMarket.txt  (Historical Load and Incremental Update) 
    - WatchItem.txt  (Historical Load and Incremental Update)



####  HR 
- Employee data and employee reporting Hierarchy info
- **Full table extract** 
- Formatted: comma separated value (CSV) file
    -  HR.csv

####  Prospects List 

- Names, addresses and demographic data for prospective customers (external provider)
- Formatted: comma separated value (CSV) file
- Fully daily extract without indication in the data as to what has changed from the previous extract **To be indentified by the TPC-DI** 
    - Prospect.csv

####  Financial Newswire 

- Financial information about companies and securities
- FINWIRE file for each quarter of historical data
- Data comes in variable-format records: Three types of records; Within a record type the fields are fixed-width
- Only Historical Load: number of changes is too small to have a performance impact so they are not considered.
    - FINWIRE file

#### Customer Management 
-  Customer and account information from CMS
- data in the file is transactional in nature and uses a hierarchical structure to represent data relationships. This source provides the data for the DimAccount and DimCustomer tables in the Historical Load phase.
-  Formatted:: XML-formatted extract
    -  CustomerMgmt.xml

### Reference Data
- Only loaded during the Historical Load and not modified again 
    - Date.txt
    - Time.txt
    - Industry.txt
    - StatusType.txt
    - TaxRate.txt
    - TradeType.txt
* Assume: not change over the lifetime of a benchmark run

#### Banchmark Phases
1. **Data Generation** (not timed)
2. **Data Warehouse Creation**  (not timed)
3. **Data Integration Preparation** (not timed)
4. **Historical Load** (timed) <br> Validation Query collects certain information that will be used to check for correctness in the automated audit phase
5. **Incrmental Update** <br> Two phases are required each followed by Validation Query
6. **Automated Audit Phase** <br> Queries the Data Warehouse to perform extensive tests

## Clause 2: Source Data Files
- Account.txt: plain-text file with variable length fields separated by a vertical bar (“|”). Null values allowed.
    - Rows are ordered by the CDC_DSN field
- Batchate.txt: single row with a single field containing the date of extraction of the data files in theStaging Area
- CashTransaction.txt: variable length fields separated by a vertical bar (“|”).
    - CDC_FLAG and CDC_DSN fields are not present in the data set used by the Historical Load.
    - Incremental Updates this file is ordered by CDC_DSN
- Customer.txt: Variable length fields separated by a vertical bar (“|”), Null values, where allowed, are indicated by there being no characters between vertical bars.
    -  This file is not used by the Historical Load.
    - Incremental Updates this file is ordered by CDC_DSN
- CustomerMgmt.xml
    - Only used in the Historical Load to populate the DimAccount and DimCustomer 
    - Ordered in time sequence
- DailyMarket.txt: a plain-text file with variable length fields separated by a vertical bar (“|”).
    -  The CDC_FLAG and CDC_DSN fields are not present in the data set used by the Historical Load.
- Date.txt: plain-text file with variable length fields separated by a vertical bar (“|”).
- FINWIRE: file being created each quarter using names like FINWIRE2003Q1, FINWIRE2003Q2

- Batch1 contains all files used for the Historical Load. 
- Batch2 contains all files used for Incremental Update 1.
Batch3 contains all files used for Incremental Update 2.

## Clause 3: Data Warehouse

## Clause 4: Transformations
- Conversion of data from character representations to data types compatible with the Data Warehouse specification 
- Lookups of business keys to obtain surrogate keys for the Data Warehouse 
- Merging or formatting multiple fields into one, or splitting one field into multiple 
- Checking data for errors or for adherence to business rules 
- Detecting changes in dimension data, and applying appropriate tracking mechanisms (retaining history or overwriting) 
- Detecting changes in fact data, and journaling updates to reflect current state

## Clause 5: 

## Clause 6: DIGEN
```
arch -x86_64 \
  "/Library/Internet Plug-Ins/JavaAppletPlugin.plugin/Contents/Home/bin/java" \
  -jar DIGen.jar -sf 3 -o output
  ````

- Batch1 contains all files used for the Historical Load. 
- Batch2 contains all files used for Incremental Update 1.
- Batch3 contains all files used for Incremental Update 2.


