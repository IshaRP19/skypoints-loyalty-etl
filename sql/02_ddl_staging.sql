-- 02_ddl_staging.sql : staging table (typed columns + derived columns + row-level DQ result)
USE SCHEMA LOYALTY.STG;

CREATE TABLE IF NOT EXISTS STG.MEMBER_STG (
  member_key        VARCHAR(255) NOT NULL,   -- UPPER(TRIM(member_name)): the business key (Key Column = Y in the brief)
  member_name       VARCHAR(255),
  member_id         VARCHAR(18),
  enrollment_date   DATE,
  last_flight_date  DATE,
  tier_code         VARCHAR(5),
  agent_name        VARCHAR(255),
  state             VARCHAR(5),
  country_raw       VARCHAR(5),              -- as received (USA, IND, PHIL, AU, ...)
  country_code      VARCHAR(3),              -- canonical, from CORE.REF_COUNTRY_ALIAS; NULL = unknown
  post_code         VARCHAR(10),             -- VARCHAR on purpose: the brief says INT, which drops leading zeros
  dob               DATE,
  is_active         VARCHAR(1),
  customer_type     VARCHAR(1),
  -- derived columns required by the brief
  age               NUMBER(3,0),             -- whole years between DOB and the load date
  stale_member      BOOLEAN,                 -- TRUE when days since last_flight_date > 90; NULL if no flight date
  -- row-level data quality
  dq_errors         ARRAY,                   -- non-empty => row is rejected (see DQ.MEMBER_REJECT)
  dq_warnings       ARRAY,                   -- loaded, but flagged
  -- lineage
  source_system     VARCHAR(10)  NOT NULL,
  source_file       VARCHAR      NOT NULL,
  source_row_number NUMBER       NOT NULL,
  batch_id          VARCHAR      NOT NULL,
  batch_date        DATE         NOT NULL,
  loaded_at         TIMESTAMP_NTZ NOT NULL DEFAULT CURRENT_TIMESTAMP()
)
CLUSTER BY (batch_date);

-- Rejected rows keep the raw values so they can be fixed and replayed.
CREATE TABLE IF NOT EXISTS DQ.MEMBER_REJECT (
  batch_id          VARCHAR NOT NULL,
  source_system     VARCHAR,
  source_file       VARCHAR,
  source_row_number NUMBER,
  member_name       VARCHAR,
  member_id         VARCHAR,
  raw_record        OBJECT,                  -- the whole landing row as JSON
  dq_errors         ARRAY,
  rejected_at       TIMESTAMP_NTZ NOT NULL DEFAULT CURRENT_TIMESTAMP()
);

CREATE TABLE IF NOT EXISTS DQ.DQ_ISSUE (
  batch_id     VARCHAR NOT NULL,
  rule_code    VARCHAR NOT NULL,
  severity     VARCHAR NOT NULL,             -- ERROR | WARN | INFO
  source_file  VARCHAR,
  detail       VARCHAR,
  row_count    NUMBER,
  detected_at  TIMESTAMP_NTZ NOT NULL DEFAULT CURRENT_TIMESTAMP()
);

-- Date parsing helpers: the same logical column arrives in different formats per source system.
--   YYYYMMDD         flat file                          20121013
--   MMDDYYYY_NOPAD   USA extract (integer, zero lost)    6152022, 12282021
--   DDMMYYYY_NOPAD   flat-file DOB (integer, zero lost)  03051985 / 3051985
--   M/D/YYYY         IND extract, text of Excel dates    8/13/1982
--   YYYY-MM-DD       AUS extract                         2022-05-11
-- Invalid dates (month 13, 31 Feb, text such as NULL) come back as NULL; the caller records the error.
CREATE OR REPLACE FUNCTION STG.CLEAN(raw VARCHAR)
RETURNS VARCHAR
AS $$ IFF(UPPER(TRIM(raw)) IN ('', 'NULL', 'N/A', 'NA', 'NONE'), NULL, TRIM(raw)) $$;

CREATE OR REPLACE FUNCTION STG.PARSE_DATE(raw VARCHAR, fmt VARCHAR)
RETURNS DATE
AS $$
  CASE fmt
    WHEN 'YYYYMMDD'       THEN TRY_TO_DATE(IFF(REGEXP_LIKE(STG.CLEAN(raw), '\\d{8}'), STG.CLEAN(raw), NULL), 'YYYYMMDD')
    WHEN 'MMDDYYYY_NOPAD' THEN TRY_TO_DATE(IFF(REGEXP_LIKE(STG.CLEAN(raw), '\\d{7,8}'), LPAD(STG.CLEAN(raw), 8, '0'), NULL), 'MMDDYYYY')
    WHEN 'DDMMYYYY_NOPAD' THEN TRY_TO_DATE(IFF(REGEXP_LIKE(STG.CLEAN(raw), '\\d{7,8}'), LPAD(STG.CLEAN(raw), 8, '0'), NULL), 'DDMMYYYY')
    WHEN 'M/D/YYYY'       THEN TRY_TO_DATE(
                                 IFF(REGEXP_LIKE(STG.CLEAN(raw), '\\d{1,2}/\\d{1,2}/\\d{4}'),
                                     LPAD(SPLIT_PART(STG.CLEAN(raw), '/', 1), 2, '0') ||
                                     LPAD(SPLIT_PART(STG.CLEAN(raw), '/', 2), 2, '0') ||
                                     SPLIT_PART(STG.CLEAN(raw), '/', 3), NULL), 'MMDDYYYY')
    WHEN 'YYYY-MM-DD'     THEN TRY_TO_DATE(IFF(REGEXP_LIKE(STG.CLEAN(raw), '\\d{4}-\\d{2}-\\d{2}'), STG.CLEAN(raw), NULL), 'YYYY-MM-DD')
  END
$$;
