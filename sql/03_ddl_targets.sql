-- 03_ddl_targets.sql : one target table per country (generated from the template below, kept explicit on purpose).
-- Every table has the same shape. A member lives in exactly one of them: the one for the member's latest record.
USE SCHEMA LOYALTY.CORE;

-- United States
CREATE TABLE IF NOT EXISTS CORE.TABLE_USA (
  member_key        VARCHAR(255) NOT NULL,
  member_name       VARCHAR(255) NOT NULL,
  member_id         VARCHAR(18)  NOT NULL,
  enrollment_date   DATE         NOT NULL,
  last_flight_date  DATE,
  tier_code         VARCHAR(5),
  agent_name        VARCHAR(255),
  state             VARCHAR(5),
  country_code      VARCHAR(3)   NOT NULL DEFAULT 'USA',
  post_code         VARCHAR(10),
  dob               DATE,
  is_active         VARCHAR(1),
  customer_type     VARCHAR(1),
  age               NUMBER(3,0),
  stale_member      BOOLEAN,
  source_system     VARCHAR(10),
  source_file       VARCHAR,
  batch_id          VARCHAR,
  batch_date        DATE,
  row_hash          VARCHAR(64),             -- SHA2 of the business columns, lets MERGE skip unchanged rows
  loaded_at         TIMESTAMP_NTZ NOT NULL DEFAULT CURRENT_TIMESTAMP(),
  CONSTRAINT pk_table_usa PRIMARY KEY (member_key)   -- informational in Snowflake; enforced by the MERGE + DQ check
)
CLUSTER BY (member_key);

-- India
CREATE TABLE IF NOT EXISTS CORE.TABLE_INDIA (
  member_key        VARCHAR(255) NOT NULL,
  member_name       VARCHAR(255) NOT NULL,
  member_id         VARCHAR(18)  NOT NULL,
  enrollment_date   DATE         NOT NULL,
  last_flight_date  DATE,
  tier_code         VARCHAR(5),
  agent_name        VARCHAR(255),
  state             VARCHAR(5),
  country_code      VARCHAR(3)   NOT NULL DEFAULT 'IND',
  post_code         VARCHAR(10),
  dob               DATE,
  is_active         VARCHAR(1),
  customer_type     VARCHAR(1),
  age               NUMBER(3,0),
  stale_member      BOOLEAN,
  source_system     VARCHAR(10),
  source_file       VARCHAR,
  batch_id          VARCHAR,
  batch_date        DATE,
  row_hash          VARCHAR(64),             -- SHA2 of the business columns, lets MERGE skip unchanged rows
  loaded_at         TIMESTAMP_NTZ NOT NULL DEFAULT CURRENT_TIMESTAMP(),
  CONSTRAINT pk_table_india PRIMARY KEY (member_key)   -- informational in Snowflake; enforced by the MERGE + DQ check
)
CLUSTER BY (member_key);

-- Australia
CREATE TABLE IF NOT EXISTS CORE.TABLE_AUSTRALIA (
  member_key        VARCHAR(255) NOT NULL,
  member_name       VARCHAR(255) NOT NULL,
  member_id         VARCHAR(18)  NOT NULL,
  enrollment_date   DATE         NOT NULL,
  last_flight_date  DATE,
  tier_code         VARCHAR(5),
  agent_name        VARCHAR(255),
  state             VARCHAR(5),
  country_code      VARCHAR(3)   NOT NULL DEFAULT 'AUS',
  post_code         VARCHAR(10),
  dob               DATE,
  is_active         VARCHAR(1),
  customer_type     VARCHAR(1),
  age               NUMBER(3,0),
  stale_member      BOOLEAN,
  source_system     VARCHAR(10),
  source_file       VARCHAR,
  batch_id          VARCHAR,
  batch_date        DATE,
  row_hash          VARCHAR(64),             -- SHA2 of the business columns, lets MERGE skip unchanged rows
  loaded_at         TIMESTAMP_NTZ NOT NULL DEFAULT CURRENT_TIMESTAMP(),
  CONSTRAINT pk_table_australia PRIMARY KEY (member_key)   -- informational in Snowflake; enforced by the MERGE + DQ check
)
CLUSTER BY (member_key);

-- Canada
CREATE TABLE IF NOT EXISTS CORE.TABLE_CANADA (
  member_key        VARCHAR(255) NOT NULL,
  member_name       VARCHAR(255) NOT NULL,
  member_id         VARCHAR(18)  NOT NULL,
  enrollment_date   DATE         NOT NULL,
  last_flight_date  DATE,
  tier_code         VARCHAR(5),
  agent_name        VARCHAR(255),
  state             VARCHAR(5),
  country_code      VARCHAR(3)   NOT NULL DEFAULT 'CAN',
  post_code         VARCHAR(10),
  dob               DATE,
  is_active         VARCHAR(1),
  customer_type     VARCHAR(1),
  age               NUMBER(3,0),
  stale_member      BOOLEAN,
  source_system     VARCHAR(10),
  source_file       VARCHAR,
  batch_id          VARCHAR,
  batch_date        DATE,
  row_hash          VARCHAR(64),             -- SHA2 of the business columns, lets MERGE skip unchanged rows
  loaded_at         TIMESTAMP_NTZ NOT NULL DEFAULT CURRENT_TIMESTAMP(),
  CONSTRAINT pk_table_canada PRIMARY KEY (member_key)   -- informational in Snowflake; enforced by the MERGE + DQ check
)
CLUSTER BY (member_key);

-- Philippines
CREATE TABLE IF NOT EXISTS CORE.TABLE_PHILIPPINES (
  member_key        VARCHAR(255) NOT NULL,
  member_name       VARCHAR(255) NOT NULL,
  member_id         VARCHAR(18)  NOT NULL,
  enrollment_date   DATE         NOT NULL,
  last_flight_date  DATE,
  tier_code         VARCHAR(5),
  agent_name        VARCHAR(255),
  state             VARCHAR(5),
  country_code      VARCHAR(3)   NOT NULL DEFAULT 'PHL',
  post_code         VARCHAR(10),
  dob               DATE,
  is_active         VARCHAR(1),
  customer_type     VARCHAR(1),
  age               NUMBER(3,0),
  stale_member      BOOLEAN,
  source_system     VARCHAR(10),
  source_file       VARCHAR,
  batch_id          VARCHAR,
  batch_date        DATE,
  row_hash          VARCHAR(64),             -- SHA2 of the business columns, lets MERGE skip unchanged rows
  loaded_at         TIMESTAMP_NTZ NOT NULL DEFAULT CURRENT_TIMESTAMP(),
  CONSTRAINT pk_table_philippines PRIMARY KEY (member_key)   -- informational in Snowflake; enforced by the MERGE + DQ check
)
CLUSTER BY (member_key);

-- Single read model over all countries. Also the 'existing state' that 06_transform_targets.sql compares against.
CREATE OR REPLACE VIEW CORE.V_MEMBER_ALL AS
SELECT * FROM CORE.TABLE_USA
UNION ALL SELECT * FROM CORE.TABLE_INDIA
UNION ALL SELECT * FROM CORE.TABLE_AUSTRALIA
UNION ALL SELECT * FROM CORE.TABLE_CANADA
UNION ALL SELECT * FROM CORE.TABLE_PHILIPPINES;
