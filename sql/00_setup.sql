-- 00_setup.sql : database, schemas, file formats, stage, reference data (Snowflake)
CREATE DATABASE IF NOT EXISTS LOYALTY;

CREATE SCHEMA IF NOT EXISTS LOYALTY.RAW;    -- landing: data exactly as received
CREATE SCHEMA IF NOT EXISTS LOYALTY.STG;    -- typed + derived columns, row-level DQ flags
CREATE SCHEMA IF NOT EXISTS LOYALTY.CORE;   -- per-country member tables, redemptions, views
CREATE SCHEMA IF NOT EXISTS LOYALTY.DQ;     -- rejects and data-quality results

USE SCHEMA LOYALTY.RAW;

-- Pipe-delimited member flat file. Lines look like  |D|Elena|223457|...|A  (leading and trailing pipe),
-- so Snowflake sees an empty $1 and the record type in $2.
CREATE FILE FORMAT IF NOT EXISTS RAW.FF_MEMBER_PIPE
  TYPE = CSV FIELD_DELIMITER = '|' SKIP_BLANK_LINES = TRUE
  FIELD_OPTIONALLY_ENCLOSED_BY = '"' TRIM_SPACE = TRUE
  ERROR_ON_COLUMN_COUNT_MISMATCH = FALSE   -- ragged rows are caught by DQ, not by a failed COPY
  ENCODING = 'UTF8';

CREATE FILE FORMAT IF NOT EXISTS RAW.FF_MEMBER_CSV
  TYPE = CSV FIELD_DELIMITER = ',' SKIP_HEADER = 1 SKIP_BLANK_LINES = TRUE
  FIELD_OPTIONALLY_ENCLOSED_BY = '"' TRIM_SPACE = TRUE
  ERROR_ON_COLUMN_COUNT_MISMATCH = FALSE ENCODING = 'UTF8';

-- Redemption feed: one JSON document per member per line (NDJSON) or a JSON array.
CREATE FILE FORMAT IF NOT EXISTS RAW.FF_REDEMPTION_JSON
  TYPE = JSON STRIP_OUTER_ARRAY = TRUE;

-- Internal stage for the demo; use an external stage (S3/GCS/Azure) + Snowpipe in production.
CREATE STAGE IF NOT EXISTS RAW.INBOUND;

-- Country reference: maps every spelling seen in the feeds to one canonical code and its target table.
CREATE TABLE IF NOT EXISTS CORE.REF_COUNTRY (
  country_code  VARCHAR(3)   NOT NULL,   -- canonical (ISO 3166 alpha-3)
  country_name  VARCHAR(100) NOT NULL,
  target_table  VARCHAR(100) NOT NULL,
  is_active     BOOLEAN      NOT NULL DEFAULT TRUE,
  CONSTRAINT pk_ref_country PRIMARY KEY (country_code)
);

CREATE TABLE IF NOT EXISTS CORE.REF_COUNTRY_ALIAS (
  alias         VARCHAR(5) NOT NULL,     -- as received, upper-cased
  country_code  VARCHAR(3) NOT NULL,
  CONSTRAINT pk_ref_country_alias PRIMARY KEY (alias)
);

MERGE INTO CORE.REF_COUNTRY t USING (
  SELECT * FROM VALUES
    ('USA','United States','TABLE_USA'),
    ('IND','India','TABLE_INDIA'),
    ('AUS','Australia','TABLE_AUSTRALIA'),
    ('CAN','Canada','TABLE_CANADA'),
    ('PHL','Philippines','TABLE_PHILIPPINES')
  AS v(country_code, country_name, target_table)
) s ON t.country_code = s.country_code
WHEN NOT MATCHED THEN INSERT (country_code, country_name, target_table)
  VALUES (s.country_code, s.country_name, s.target_table);

MERGE INTO CORE.REF_COUNTRY_ALIAS t USING (
  SELECT * FROM VALUES
    ('USA','USA'),('US','USA'),
    ('IND','IND'),('IN','IND'),
    ('AUS','AUS'),('AU','AUS'),
    ('CAN','CAN'),('CA','CAN'),
    ('PHL','PHL'),('PHIL','PHL'),('PH','PHL')
  AS v(alias, country_code)
) s ON t.alias = s.alias
WHEN NOT MATCHED THEN INSERT (alias, country_code) VALUES (s.alias, s.country_code);

-- Tier / active-flag domains used by the validations.
CREATE TABLE IF NOT EXISTS CORE.REF_TIER (tier_code VARCHAR(5) PRIMARY KEY, tier_name VARCHAR(50));
MERGE INTO CORE.REF_TIER t USING (
  SELECT * FROM VALUES ('SLV','Silver'),('GLD','Gold'),('PLT','Platinum') AS v(tier_code, tier_name)
) s ON t.tier_code = s.tier_code
WHEN NOT MATCHED THEN INSERT (tier_code, tier_name) VALUES (s.tier_code, s.tier_name);
