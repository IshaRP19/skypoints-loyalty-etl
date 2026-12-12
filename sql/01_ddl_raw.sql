-- 01_ddl_raw.sql : raw / landing tables. Everything is VARCHAR so that no bad value can fail the load.
USE SCHEMA LOYALTY.RAW;

-- One landing table for every member extract. The flat file and the country extracts (USA/IND/AUS)
-- have different layouts; 04_load_raw.sql maps each into this superset, keeping values as received.
CREATE TABLE IF NOT EXISTS RAW.MEMBER_LANDING (
  record_type       VARCHAR(1),            -- H / D for the flat file, NULL for CSV/XLSX extracts
  member_name       VARCHAR,
  member_id         VARCHAR,
  enrollment_date   VARCHAR,
  last_flight_date  VARCHAR,
  tier_code         VARCHAR,
  agent_name        VARCHAR,
  state             VARCHAR,
  country           VARCHAR,
  post_code         VARCHAR,
  dob               VARCHAR,
  is_active         VARCHAR,
  customer_type     VARCHAR,               -- IND extract: Individual or Corporate
  -- lineage
  source_system     VARCHAR NOT NULL,      -- FLAT | USA | IND | AUS  (decides the date formats, see STG.PARSE_DATE)
  file_name         VARCHAR NOT NULL,
  file_row_number   NUMBER  NOT NULL,
  batch_id          VARCHAR NOT NULL,
  batch_date        DATE    NOT NULL,
  loaded_at         TIMESTAMP_NTZ NOT NULL DEFAULT CURRENT_TIMESTAMP()
);

-- Redemption feed: keep the JSON untouched as VARIANT.
CREATE TABLE IF NOT EXISTS RAW.REDEMPTION_FEED_RAW (
  payload           VARIANT NOT NULL,
  file_name         VARCHAR NOT NULL,
  file_row_number   NUMBER  NOT NULL,
  batch_id          VARCHAR NOT NULL,
  loaded_at         TIMESTAMP_NTZ NOT NULL DEFAULT CURRENT_TIMESTAMP()
);
