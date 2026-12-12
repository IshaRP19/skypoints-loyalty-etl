-- 08_validations.sql : data-quality checks. Results go to DQ.DQ_ISSUE (rule_code, severity, row_count) per batch.
-- Row-level rules are already evaluated in 05_load_staging.sql (dq_errors / dq_warnings); this file summarises them and
-- adds the cross-row, cross-source and post-load checks. The orchestrator fails the run when any ERROR row_count exceeds
-- its threshold (e.g. SELECT COUNT(*) FROM DQ.DQ_ISSUE WHERE batch_id = $batch_id AND severity = 'ERROR').
SET batch_id = '20240115_01';

DELETE FROM DQ.DQ_ISSUE WHERE batch_id = $batch_id;

-- A. row-level results, summarised by rule ---------------------------------------------------------------------
INSERT INTO DQ.DQ_ISSUE (batch_id, rule_code, severity, source_file, detail, row_count)
SELECT batch_id, e.value::STRING, 'ERROR', source_file, 'row rejected', COUNT(*)
FROM STG.MEMBER_STG s, LATERAL FLATTEN(INPUT => s.dq_errors) e
WHERE batch_id = $batch_id GROUP BY batch_id, e.value::STRING, source_file;

INSERT INTO DQ.DQ_ISSUE (batch_id, rule_code, severity, source_file, detail, row_count)
SELECT batch_id, w.value::STRING, 'WARN', source_file, 'row loaded, flagged', COUNT(*)
FROM STG.MEMBER_STG s, LATERAL FLATTEN(INPUT => s.dq_warnings) w
WHERE batch_id = $batch_id GROUP BY batch_id, w.value::STRING, source_file;

-- B. mandatory fields on the RAW layer (Member Name, Member ID, Enrollment Date are Mandatory = Y) ---------------
INSERT INTO DQ.DQ_ISSUE (batch_id, rule_code, severity, source_file, detail, row_count)
SELECT $batch_id, 'MANDATORY_MISSING', 'ERROR', file_name,
       'member_name / member_id / enrollment_date null or blank (incl. the text NULL)', COUNT(*)
FROM RAW.MEMBER_LANDING
WHERE batch_id = $batch_id AND COALESCE(record_type, 'D') = 'D'
  AND (STG.CLEAN(member_name) IS NULL OR STG.CLEAN(member_id) IS NULL OR STG.CLEAN(enrollment_date) IS NULL)
GROUP BY file_name;

-- C. key uniqueness ---------------------------------------------------------------------------------------------
-- C1. the key column (Member Name) must be unique inside a file; duplicates are resolved by latest-wins but are a source defect
INSERT INTO DQ.DQ_ISSUE (batch_id, rule_code, severity, source_file, detail, row_count)
SELECT $batch_id, 'KEY_DUPLICATE', 'ERROR', source_file, 'member_key ' || member_key || ' appears ' || COUNT(*) || 'x', COUNT(*)
FROM STG.MEMBER_STG WHERE batch_id = $batch_id AND member_key <> ''
GROUP BY source_file, member_key HAVING COUNT(*) > 1;

-- C2. one member_id must not belong to two different members inside a file
INSERT INTO DQ.DQ_ISSUE (batch_id, rule_code, severity, source_file, detail, row_count)
SELECT $batch_id, 'MEMBER_ID_DUPLICATE', 'ERROR', source_file, 'member_id ' || member_id || ' used by ' || COUNT(DISTINCT member_key) || ' members', COUNT(*)
FROM STG.MEMBER_STG WHERE batch_id = $batch_id AND member_id IS NOT NULL
GROUP BY source_file, member_id HAVING COUNT(DISTINCT member_key) > 1;

-- C3. same member_id, different members, across source systems (the USA/IND/AUS samples all use ids 1,2,3)
INSERT INTO DQ.DQ_ISSUE (batch_id, rule_code, severity, source_file, detail, row_count)
SELECT $batch_id, 'MEMBER_ID_REUSED_ACROSS_SOURCES', 'WARN', NULL,
       'member_id ' || member_id || ' used by ' || COUNT(DISTINCT member_key) || ' members across sources', COUNT(*)
FROM STG.MEMBER_STG WHERE batch_id = $batch_id AND member_id IS NOT NULL
GROUP BY member_id HAVING COUNT(DISTINCT member_key) > 1;

-- C4. the same member in more than one country = a move; latest record wins (informational)
INSERT INTO DQ.DQ_ISSUE (batch_id, rule_code, severity, source_file, detail, row_count)
SELECT $batch_id, 'MEMBER_IN_MULTIPLE_COUNTRIES', 'INFO', NULL,
       'member_key ' || member_key || ' in ' || LISTAGG(DISTINCT country_code, ',') WITHIN GROUP (ORDER BY country_code), COUNT(*)
FROM STG.MEMBER_STG WHERE batch_id = $batch_id AND ARRAY_SIZE(dq_errors) = 0
GROUP BY member_key HAVING COUNT(DISTINCT country_code) > 1;

-- D. placeholder values: one DOB shared by >= 80% of a file's rows (all 5 sample rows are 03051985) ----------------
INSERT INTO DQ.DQ_ISSUE (batch_id, rule_code, severity, source_file, detail, row_count)
WITH dob_counts AS (
  SELECT file_name, dob, COUNT(*) AS n, SUM(COUNT(*)) OVER (PARTITION BY file_name) AS total
  FROM RAW.MEMBER_LANDING
  WHERE batch_id = $batch_id AND COALESCE(record_type, 'D') = 'D' AND STG.CLEAN(dob) IS NOT NULL
  GROUP BY file_name, dob
)
SELECT $batch_id, 'DOB_PLACEHOLDER_SUSPECTED', 'WARN', file_name, 'DOB ' || dob || ' on ' || n || ' of ' || total || ' rows', n
FROM dob_counts WHERE total >= 3 AND n / total >= 0.8;

-- E. source -> staging reconciliation: nothing may be silently lost --------------------------------------------
-- Row counts (H records and rejected rows are still in staging, so the counts must match exactly) ...
INSERT INTO DQ.DQ_ISSUE (batch_id, rule_code, severity, source_file, detail, row_count)
WITH src AS (SELECT file_name, COUNT(*) AS n FROM RAW.MEMBER_LANDING
             WHERE batch_id = $batch_id AND COALESCE(record_type, 'D') = 'D' GROUP BY file_name),
     stg AS (SELECT source_file, COUNT(*) AS n FROM STG.MEMBER_STG WHERE batch_id = $batch_id GROUP BY source_file)
SELECT $batch_id, 'RECONCILE_ROW_COUNT', 'ERROR', src.file_name, 'source ' || src.n || ' vs staging ' || COALESCE(stg.n, 0), ABS(src.n - COALESCE(stg.n, 0))
FROM src LEFT JOIN stg ON stg.source_file = src.file_name WHERE src.n <> COALESCE(stg.n, 0);

-- ... and per column: every non-null source value must still be non-null in staging.
-- (The brief's staging table shows Agent_Name = Sam in the file for all 5 rows but NULL in staging for 4 of them: this catches it.)
INSERT INTO DQ.DQ_ISSUE (batch_id, rule_code, severity, source_file, detail, row_count)
WITH src AS (
  SELECT file_name,
         COUNT_IF(STG.CLEAN(agent_name) IS NOT NULL) AS agent_name, COUNT_IF(STG.CLEAN(state)   IS NOT NULL) AS state,
         COUNT_IF(STG.CLEAN(country)    IS NOT NULL) AS country,    COUNT_IF(STG.CLEAN(tier_code) IS NOT NULL) AS tier_code,
         COUNT_IF(STG.CLEAN(is_active)  IS NOT NULL) AS is_active
  FROM RAW.MEMBER_LANDING WHERE batch_id = $batch_id AND COALESCE(record_type, 'D') = 'D' GROUP BY file_name),
stg AS (
  SELECT source_file,
         COUNT_IF(agent_name IS NOT NULL) AS agent_name, COUNT_IF(state IS NOT NULL) AS state,
         COUNT_IF(country_raw IS NOT NULL) AS country,   COUNT_IF(tier_code IS NOT NULL) AS tier_code,
         COUNT_IF(is_active IS NOT NULL) AS is_active
  FROM STG.MEMBER_STG WHERE batch_id = $batch_id GROUP BY source_file),
unpivoted AS (
  SELECT s.file_name, 'agent_name' AS col, s.agent_name AS src_n, t.agent_name AS stg_n FROM src s JOIN stg t ON t.source_file = s.file_name
  UNION ALL SELECT s.file_name, 'state',     s.state,     t.state     FROM src s JOIN stg t ON t.source_file = s.file_name
  UNION ALL SELECT s.file_name, 'country',   s.country,   t.country   FROM src s JOIN stg t ON t.source_file = s.file_name
  UNION ALL SELECT s.file_name, 'tier_code', s.tier_code, t.tier_code FROM src s JOIN stg t ON t.source_file = s.file_name
  UNION ALL SELECT s.file_name, 'is_active', s.is_active, t.is_active FROM src s JOIN stg t ON t.source_file = s.file_name
)
SELECT $batch_id, 'RECONCILE_COLUMN_LOSS', 'ERROR', file_name, col || ': ' || src_n || ' non-null in source, ' || stg_n || ' in staging', src_n - stg_n
FROM unpivoted WHERE stg_n < src_n;

-- F. post-load integrity of the country tables (run after 06) --------------------------------------------------
-- F1. a member must be in exactly ONE country table
INSERT INTO DQ.DQ_ISSUE (batch_id, rule_code, severity, source_file, detail, row_count)
SELECT $batch_id, 'TARGET_KEY_IN_MULTIPLE_TABLES', 'ERROR', NULL, 'member_key ' || member_key || ' in ' || COUNT(*) || ' rows', COUNT(*)
FROM CORE.V_MEMBER_ALL GROUP BY member_key HAVING COUNT(*) > 1;

-- F2. member_id must be unique across all country tables, otherwise redemptions cannot be joined 1:1
INSERT INTO DQ.DQ_ISSUE (batch_id, rule_code, severity, source_file, detail, row_count)
SELECT $batch_id, 'TARGET_MEMBER_ID_NOT_UNIQUE', 'ERROR', NULL, 'member_id ' || member_id || ' in ' || COUNT(*) || ' rows', COUNT(*)
FROM CORE.V_MEMBER_ALL GROUP BY member_id HAVING COUNT(*) > 1;

-- F3. every row sits in the table of its country (country_code carries the table's default)
INSERT INTO DQ.DQ_ISSUE (batch_id, rule_code, severity, source_file, detail, row_count)
SELECT $batch_id, 'TARGET_WRONG_TABLE', 'ERROR', NULL, 'country_code ' || m.country_code || ' not mapped to its table', COUNT(*)
FROM CORE.V_MEMBER_ALL m LEFT JOIN CORE.REF_COUNTRY c ON c.country_code = m.country_code WHERE c.country_code IS NULL GROUP BY m.country_code;

-- G. redemptions ---------------------------------------------------------------------------------------------
INSERT INTO DQ.DQ_ISSUE (batch_id, rule_code, severity, source_file, detail, row_count)
SELECT $batch_id, 'REDEMPTION_ORPHAN_MEMBER', 'WARN', NULL, 'redemptions whose member_id has no profile', COUNT(*)
FROM CORE.REDEMPTION r LEFT JOIN CORE.V_MEMBER_ALL m ON m.member_id = r.member_id
WHERE r.batch_id = $batch_id AND m.member_key IS NULL
HAVING COUNT(*) > 0;

INSERT INTO DQ.DQ_ISSUE (batch_id, rule_code, severity, source_file, detail, row_count)
SELECT $batch_id, 'REDEMPTION_DUPLICATE_TXN_IN_FEED', 'WARN', source_file, 'txn_id ' || txn_id || ' sent ' || COUNT(*) || 'x; latest feed kept', COUNT(*)
FROM STG.REDEMPTION_FLAT WHERE NOT is_empty_doc AND ARRAY_SIZE(dq_errors) = 0 GROUP BY source_file, txn_id HAVING COUNT(*) > 1;

INSERT INTO DQ.DQ_ISSUE (batch_id, rule_code, severity, source_file, detail, row_count)
SELECT $batch_id, 'REDEMPTION_UNKNOWN_STATUS', 'WARN', source_file, 'status ' || COALESCE(status, 'NULL'), COUNT(*)
FROM STG.REDEMPTION_FLAT
WHERE NOT is_empty_doc AND (status IS NULL OR status NOT IN ('COMPLETED', 'PENDING', 'FAILED', 'CANCELLED', 'REVERSED'))
GROUP BY source_file, status;

-- Review
SELECT severity, rule_code, source_file, SUM(row_count) AS rows_affected, ANY_VALUE(detail) AS example
FROM DQ.DQ_ISSUE WHERE batch_id = $batch_id GROUP BY ALL ORDER BY severity, rule_code;
