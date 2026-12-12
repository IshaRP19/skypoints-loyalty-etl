# Assessment brief (summary)

SkyPoints is a global airline loyalty program. All members sit in one database; members must be split by
country into per-country tables (`Table_India`, `Table_USA`, ...). The source system sends two feeds daily:

1. a pipe-delimited **flat file** of member profiles (header record `H`, detail records `D`), and
2. a semi-structured **JSON feed** of partner-airline redemption transactions.

The process must be designed for **billions of records per day** across both feeds.

## Flat-file layout

| Pos | Column          | Length | Type    | Mandatory | Key |
|----:|-----------------|-------:|---------|-----------|-----|
| 1   | Member Name     | 255    | VARCHAR | Y         | Y   |
| 2   | Member ID       | 18     | VARCHAR | Y         | N   |
| 3   | Enrollment Date | 8      | DATE    | Y         | N   |
| 4   | Last Flight Date| 8      | DATE    | N         | N   |
| 5   | Tier Code       | 5      | CHAR    | N         | N   |
| 6   | Agent Name      | 255    | CHAR    | N         | N   |
| 7   | State           | 5      | CHAR    | N         | N   |
| 8   | Country         | 5      | CHAR    | N         | N   |
| 9   | Post Code       | 5      | INT     | N         | N   |
| 10  | Date of Birth   | 8      | DATE    | N         | N   |
| 11  | Active Member   | 1      | CHAR    | N         | N   |

Sample (as given in the brief):

```
|H|Member_Name|Member_Id|Enrollment_Date|Last_Flight_Date|Tier_Code|Agent_Name|State|Country|DOB|Is_Active
|D|Elena|223457|20101012|20121013|GLD|Sam|CA|USA|03051985|A
|D|Ravi|223458|20101012|20121013|SLV|Sam|TN|IND|03051985|A
|D|Mateo|223459|20101012|20121013|GLD|Sam|NCR|PHIL|03051985|A
|D|Nora|22345|20101012|20121013|PLT|Sam|ONT|CAN|03051985|A
|D|Jacob|2256|20101012|20121013|SLV|Sam|VIC|AU|03051985|A
```

JSON redemption feed sample: see `data/sample/redemptions_20240115.json`.

## Deliverables

1. DDL for the raw/landing, staging and country-specific target tables (Snowflake).
2. Load staging with derived `Age` (from DOB) and `Stale_Member` (days since Flight_Date > 90).
3. Transformation logic (SQL and/or Python) to split members into per-country tables; **latest record wins**
   when a member has moved countries.
4. Parse the JSON redemption feed into a flattened, queryable table; describe the join back to member profiles.
5. Data validations: mandatory fields, key uniqueness, and checks for the data issues visible in the samples.
6. Public repository, incremental commits, live-demo ready.

## Additional sample files referenced by the brief

`USA.csv`, `IND.csv`, `AUS.xlsx` (country-specific extracts with different column names and date formats).
They are reproduced in `data/sample/`. They were transcribed by hand from the shared files' viewer, so
IND dates are stored as displayed (`M/D/YYYY`) and AUS dates as real Excel dates / one text value.
