-- 05_load_staging.sql : typed staging load with derived columns Age and Stale_Member and row-level DQ flags.
-- Re-runnable: the batch is deleted and rebuilt.
SET batch_id = '20240115_01';
SET as_of    = '2024-01-15'::DATE;      -- in production: CURRENT_DATE() (or the business date of the batch)

CREATE TABLE IF NOT EXISTS STG.SOURCE_DATE_FORMAT (
  source_system VARCHAR(10) PRIMARY KEY, enrollment_fmt VARCHAR, flight_fmt VARCHAR, dob_fmt VARCHAR
);
MERGE INTO STG.SOURCE_DATE_FORMAT t USING (
  SELECT * FROM VALUES
    ('FLAT','YYYYMMDD','YYYYMMDD','DDMMYYYY_NOPAD'),
    ('USA','MMDDYYYY_NOPAD','MMDDYYYY_NOPAD','MMDDYYYY_NOPAD'),
    ('IND','M/D/YYYY','M/D/YYYY','M/D/YYYY'),
    ('AUS','YYYY-MM-DD','YYYY-MM-DD','YYYY-MM-DD')
  AS v(source_system, enrollment_fmt, flight_fmt, dob_fmt)
) s ON t.source_system = s.source_system
WHEN NOT MATCHED THEN INSERT VALUES (s.source_system, s.enrollment_fmt, s.flight_fmt, s.dob_fmt);

BEGIN;

DELETE FROM STG.MEMBER_STG   WHERE batch_id = $batch_id;
DELETE FROM DQ.MEMBER_REJECT WHERE batch_id = $batch_id;

INSERT INTO STG.MEMBER_STG (
  member_key, member_name, member_id, enrollment_date, last_flight_date, tier_code, agent_name, state,
  country_raw, country_code, post_code, dob, is_active, customer_type, age, stale_member, dq_errors, dq_warnings,
  source_system, source_file, source_row_number, batch_id, batch_date)
WITH typed AS (
  SELECT
    l.*,
    f.enrollment_fmt, f.flight_fmt, f.dob_fmt,
    STG.PARSE_DATE(l.enrollment_date,  f.enrollment_fmt) AS enrollment_dt,
    STG.PARSE_DATE(l.last_flight_date, f.flight_fmt)     AS flight_dt,
    STG.PARSE_DATE(l.dob,              f.dob_fmt)        AS dob_dt,
    a.country_code                                       AS country_cd,
    UPPER(STG.CLEAN(l.tier_code))                        AS tier_cd
  FROM RAW.MEMBER_LANDING l
  JOIN STG.SOURCE_DATE_FORMAT f           ON f.source_system = l.source_system
  LEFT JOIN CORE.REF_COUNTRY_ALIAS a      ON a.alias = UPPER(STG.CLEAN(l.country))
  WHERE l.batch_id = $batch_id
    AND COALESCE(l.record_type, 'D') = 'D'                 -- drop the flat file's H (header) record
),
derived AS (
  SELECT
    t.*,
    -- Age: whole years between DOB and the load date (NULL if DOB unknown or in the future)
    IFF(dob_dt IS NULL OR dob_dt > $as_of, NULL,
        DATEDIFF('year', dob_dt, $as_of) - IFF(TO_CHAR($as_of, 'MMDD') < TO_CHAR(dob_dt, 'MMDD'), 1, 0)) AS age_yrs,
    -- Stale_Member: more than 90 days since the last flight; NULL when there is no flight date to judge
    IFF(flight_dt IS NULL, NULL, DATEDIFF('day', flight_dt, $as_of) > 90)                                 AS is_stale
  FROM typed t
)
SELECT
  COALESCE(UPPER(STG.CLEAN(member_name)), ''),
  STG.CLEAN(member_name),
  STG.CLEAN(member_id),
  enrollment_dt, flight_dt,
  tier_cd,
  STG.CLEAN(agent_name),
  STG.CLEAN(state),
  STG.CLEAN(country),
  country_cd,
  STG.CLEAN(post_code),
  dob_dt,
  UPPER(STG.CLEAN(is_active)),
  UPPER(STG.CLEAN(customer_type)),
  age_yrs,
  is_stale,
  -- ERRORS: the row cannot be loaded into a country table
  ARRAY_CONSTRUCT_COMPACT(
    IFF(STG.CLEAN(member_name)     IS NULL, 'MANDATORY_MISSING', NULL),
    IFF(STG.CLEAN(member_id)       IS NULL, 'MANDATORY_MISSING', NULL),
    IFF(STG.CLEAN(enrollment_date) IS NULL, 'MANDATORY_MISSING', NULL),
    IFF(STG.CLEAN(enrollment_date) IS NOT NULL AND enrollment_dt IS NULL, 'DATE_INVALID', NULL),
    IFF(enrollment_dt > $as_of, 'ENROLLMENT_IN_FUTURE', NULL),
    IFF(LENGTH(STG.CLEAN(member_name)) > 255 OR LENGTH(STG.CLEAN(member_id)) > 18, 'LENGTH_EXCEEDED', NULL),
    IFF(country_cd IS NULL, 'COUNTRY_UNKNOWN', NULL)
  ),
  -- WARNINGS: loaded, but reported
  ARRAY_CONSTRUCT_COMPACT(
    IFF(STG.CLEAN(last_flight_date) IS NOT NULL AND flight_dt IS NULL, 'DATE_INVALID', NULL),
    IFF(STG.CLEAN(dob) IS NOT NULL AND dob_dt IS NULL, 'DATE_INVALID', NULL),
    IFF(dob_fmt LIKE '%NOPAD' AND REGEXP_LIKE(STG.CLEAN(dob), '\\d{7}'), 'DATE_LEADING_ZERO_LOST', NULL),
    IFF(enrollment_fmt LIKE '%NOPAD' AND REGEXP_LIKE(STG.CLEAN(enrollment_date), '\\d{7}'), 'DATE_LEADING_ZERO_LOST', NULL),
    IFF(flight_dt > $as_of, 'FLIGHT_IN_FUTURE', NULL),
    IFF(flight_dt < enrollment_dt, 'FLIGHT_BEFORE_ENROLLMENT', NULL),
    IFF(dob_dt > $as_of, 'DOB_IN_FUTURE', NULL),
    IFF(age_yrs > 120, 'AGE_IMPLAUSIBLE', NULL),
    IFF(dob_dt > enrollment_dt, 'ENROLLED_BEFORE_BIRTH', NULL),
    IFF(country_cd IS NOT NULL AND UPPER(STG.CLEAN(country)) <> country_cd, 'COUNTRY_NONSTANDARD', NULL),
    IFF(tier_cd IS NOT NULL AND tier_cd NOT IN (SELECT tier_code FROM CORE.REF_TIER), 'TIER_UNKNOWN', NULL),
    IFF(UPPER(STG.CLEAN(is_active)) NOT IN ('A', 'I'), 'ACTIVE_FLAG_UNKNOWN', NULL),
    IFF(NOT REGEXP_LIKE(STG.CLEAN(member_id), '\\d+'), 'MEMBER_ID_FORMAT', NULL)
  ),
  source_system, file_name, file_row_number, batch_id, batch_date
FROM derived;

-- Rejected rows go to a quarantine table with the raw record so they can be corrected and replayed.
INSERT INTO DQ.MEMBER_REJECT (batch_id, source_system, source_file, source_row_number, member_name, member_id, raw_record, dq_errors)
SELECT s.batch_id, s.source_system, s.source_file, s.source_row_number, s.member_name, s.member_id,
       OBJECT_CONSTRUCT(l.*), s.dq_errors
FROM STG.MEMBER_STG s
JOIN RAW.MEMBER_LANDING l
  ON l.batch_id = s.batch_id AND l.file_name = s.source_file AND l.file_row_number = s.source_row_number
WHERE s.batch_id = $batch_id AND ARRAY_SIZE(s.dq_errors) > 0;

COMMIT;
