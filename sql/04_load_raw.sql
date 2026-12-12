-- 04_load_raw.sql : land the files as received. Nothing is converted or rejected at this step.
-- The orchestrator (Airflow / Snowflake Task / dbt) supplies the batch id and date; literals shown as examples.
-- Files are PUT to (or arrive in) @RAW.INBOUND; in production an external stage + Snowpipe replaces PUT.
USE SCHEMA LOYALTY.RAW;

-- Flat file. Lines are |D|Elena|223457|...|A, so $1 is empty and the record type is $2.
-- The sample file has no Post_Code field (the brief lists one): if the source starts sending it, add the position here.
COPY INTO RAW.MEMBER_LANDING
  (record_type, member_name, member_id, enrollment_date, last_flight_date, tier_code, agent_name, state, country,
   dob, is_active, source_system, file_name, file_row_number, batch_id, batch_date)
FROM (
  SELECT $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12,
         'FLAT', METADATA$FILENAME, METADATA$FILE_ROW_NUMBER, '20240115_01', '2024-01-15'::DATE
  FROM @RAW.INBOUND/members/
)
PATTERN = '.*members_[0-9]{8}[.]txt'
FILE_FORMAT = (FORMAT_NAME = 'RAW.FF_MEMBER_PIPE')
ON_ERROR = 'CONTINUE';       -- COPY keeps load history, so a file is never loaded twice

-- USA extract: ID, Name, TierCode, EnrollmentDate, FlightDate   (dates like 6152022)
COPY INTO RAW.MEMBER_LANDING
  (member_id, member_name, tier_code, enrollment_date, last_flight_date, country,
   source_system, file_name, file_row_number, batch_id, batch_date)
FROM (
  SELECT $1, $2, $3, $4, $5, 'USA', 'USA', METADATA$FILENAME, METADATA$FILE_ROW_NUMBER, '20240115_01', '2024-01-15'::DATE
  FROM @RAW.INBOUND/usa/
)
FILE_FORMAT = (FORMAT_NAME = 'RAW.FF_MEMBER_CSV') ON_ERROR = 'CONTINUE';

-- IND extract: ID, Name, DOB, TierCode, EnrollmentDate, Individual or Corporate, Flight Date   (dates like 8/13/1982)
COPY INTO RAW.MEMBER_LANDING
  (member_id, member_name, dob, tier_code, enrollment_date, customer_type, last_flight_date, country,
   source_system, file_name, file_row_number, batch_id, batch_date)
FROM (
  SELECT $1, $2, $3, $4, $5, $6, $7, 'IND', 'IND', METADATA$FILENAME, METADATA$FILE_ROW_NUMBER, '20240115_01', '2024-01-15'::DATE
  FROM @RAW.INBOUND/ind/
)
FILE_FORMAT = (FORMAT_NAME = 'RAW.FF_MEMBER_CSV') ON_ERROR = 'CONTINUE';

-- AUS extract: Unique ID, Member Name, Tier Type, Date of Birth, Date of Enrollment, Date of Flight
-- Snowflake cannot COPY .xlsx: export the sheet to CSV first (ISO dates) or read it with Snowpark / pandas.
COPY INTO RAW.MEMBER_LANDING
  (member_id, member_name, tier_code, dob, enrollment_date, last_flight_date, country,
   source_system, file_name, file_row_number, batch_id, batch_date)
FROM (
  SELECT $1, $2, $3, $4, $5, $6, 'AUS', 'AUS', METADATA$FILENAME, METADATA$FILE_ROW_NUMBER, '20240115_01', '2024-01-15'::DATE
  FROM @RAW.INBOUND/aus/
)
FILE_FORMAT = (FORMAT_NAME = 'RAW.FF_MEMBER_CSV') ON_ERROR = 'CONTINUE';

-- Redemption JSON: whole document kept as VARIANT.
COPY INTO RAW.REDEMPTION_FEED_RAW (payload, file_name, file_row_number, batch_id)
FROM (
  SELECT $1, METADATA$FILENAME, METADATA$FILE_ROW_NUMBER, '20240115_01'
  FROM @RAW.INBOUND/redemptions/
)
FILE_FORMAT = (FORMAT_NAME = 'RAW.FF_REDEMPTION_JSON') ON_ERROR = 'CONTINUE';
