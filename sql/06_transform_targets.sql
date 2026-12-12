-- 06_transform_targets.sql : split members into their country table. "Latest record wins" when a member moved.
-- Ordering, identical to loyalty_etl.transform.recency_key:
--   last_flight_date (NULL loses) > batch_date > enrollment_date > row position in the file.
-- Candidates = this batch's valid staging rows + the rows already in the target tables for the same members,
-- so (a) a late-arriving OLDER record can never overwrite a newer one, and (b) a member whose newest record is in
-- another country is removed from the old country table. MERGE + DELETE run in one transaction.
SET batch_id = '20240115_01';

CREATE OR REPLACE TEMPORARY TABLE STG.MEMBER_LATEST AS
WITH incoming AS (
  SELECT * FROM STG.MEMBER_STG WHERE batch_id = $batch_id AND ARRAY_SIZE(dq_errors) = 0
),
candidates AS (
  SELECT member_key, member_name, member_id, enrollment_date, last_flight_date, tier_code, agent_name, state,
         country_code, post_code, dob, is_active, customer_type, age, stale_member,
         source_system, source_file, batch_id, batch_date, source_row_number AS row_no
  FROM incoming
  UNION ALL
  -- only the existing rows of members present in this batch (keeps the scan small at billions of rows)
  SELECT member_key, member_name, member_id, enrollment_date, last_flight_date, tier_code, agent_name, state,
         country_code, post_code, dob, is_active, customer_type, age, stale_member,
         source_system, source_file, batch_id, batch_date, 0 AS row_no
  FROM CORE.V_MEMBER_ALL
  WHERE member_key IN (SELECT member_key FROM incoming)
)
SELECT c.*,
       SHA2(CONCAT_WS('|', member_name, member_id, enrollment_date, last_flight_date, tier_code, agent_name, state,
                      country_code, post_code, dob, is_active, customer_type)) AS row_hash
FROM candidates c
QUALIFY ROW_NUMBER() OVER (
          PARTITION BY member_key
          ORDER BY last_flight_date DESC NULLS LAST, batch_date DESC, enrollment_date DESC, row_no DESC) = 1;

BEGIN;

-- TABLE_USA ------------------------------------------------------------------
MERGE INTO CORE.TABLE_USA t
USING (SELECT * FROM STG.MEMBER_LATEST WHERE country_code = 'USA') s
  ON t.member_key = s.member_key
WHEN MATCHED AND t.row_hash <> s.row_hash THEN UPDATE SET
  member_name = s.member_name, member_id = s.member_id, enrollment_date = s.enrollment_date,
  last_flight_date = s.last_flight_date, tier_code = s.tier_code, agent_name = s.agent_name, state = s.state,
  post_code = s.post_code, dob = s.dob, is_active = s.is_active, customer_type = s.customer_type,
  age = s.age, stale_member = s.stale_member, source_system = s.source_system, source_file = s.source_file,
  batch_id = s.batch_id, batch_date = s.batch_date, row_hash = s.row_hash, loaded_at = CURRENT_TIMESTAMP()
WHEN NOT MATCHED THEN INSERT (
  member_key, member_name, member_id, enrollment_date, last_flight_date, tier_code, agent_name, state, country_code,
  post_code, dob, is_active, customer_type, age, stale_member, source_system, source_file, batch_id, batch_date, row_hash)
VALUES (
  s.member_key, s.member_name, s.member_id, s.enrollment_date, s.last_flight_date, s.tier_code, s.agent_name, s.state,
  s.country_code, s.post_code, s.dob, s.is_active, s.customer_type, s.age, s.stale_member, s.source_system,
  s.source_file, s.batch_id, s.batch_date, s.row_hash);

-- members whose newest record is in another country leave this table
DELETE FROM CORE.TABLE_USA t
USING STG.MEMBER_LATEST s
WHERE t.member_key = s.member_key AND s.country_code <> 'USA';

-- TABLE_INDIA ------------------------------------------------------------------
MERGE INTO CORE.TABLE_INDIA t
USING (SELECT * FROM STG.MEMBER_LATEST WHERE country_code = 'IND') s
  ON t.member_key = s.member_key
WHEN MATCHED AND t.row_hash <> s.row_hash THEN UPDATE SET
  member_name = s.member_name, member_id = s.member_id, enrollment_date = s.enrollment_date,
  last_flight_date = s.last_flight_date, tier_code = s.tier_code, agent_name = s.agent_name, state = s.state,
  post_code = s.post_code, dob = s.dob, is_active = s.is_active, customer_type = s.customer_type,
  age = s.age, stale_member = s.stale_member, source_system = s.source_system, source_file = s.source_file,
  batch_id = s.batch_id, batch_date = s.batch_date, row_hash = s.row_hash, loaded_at = CURRENT_TIMESTAMP()
WHEN NOT MATCHED THEN INSERT (
  member_key, member_name, member_id, enrollment_date, last_flight_date, tier_code, agent_name, state, country_code,
  post_code, dob, is_active, customer_type, age, stale_member, source_system, source_file, batch_id, batch_date, row_hash)
VALUES (
  s.member_key, s.member_name, s.member_id, s.enrollment_date, s.last_flight_date, s.tier_code, s.agent_name, s.state,
  s.country_code, s.post_code, s.dob, s.is_active, s.customer_type, s.age, s.stale_member, s.source_system,
  s.source_file, s.batch_id, s.batch_date, s.row_hash);

-- members whose newest record is in another country leave this table
DELETE FROM CORE.TABLE_INDIA t
USING STG.MEMBER_LATEST s
WHERE t.member_key = s.member_key AND s.country_code <> 'IND';

-- TABLE_AUSTRALIA ------------------------------------------------------------------
MERGE INTO CORE.TABLE_AUSTRALIA t
USING (SELECT * FROM STG.MEMBER_LATEST WHERE country_code = 'AUS') s
  ON t.member_key = s.member_key
WHEN MATCHED AND t.row_hash <> s.row_hash THEN UPDATE SET
  member_name = s.member_name, member_id = s.member_id, enrollment_date = s.enrollment_date,
  last_flight_date = s.last_flight_date, tier_code = s.tier_code, agent_name = s.agent_name, state = s.state,
  post_code = s.post_code, dob = s.dob, is_active = s.is_active, customer_type = s.customer_type,
  age = s.age, stale_member = s.stale_member, source_system = s.source_system, source_file = s.source_file,
  batch_id = s.batch_id, batch_date = s.batch_date, row_hash = s.row_hash, loaded_at = CURRENT_TIMESTAMP()
WHEN NOT MATCHED THEN INSERT (
  member_key, member_name, member_id, enrollment_date, last_flight_date, tier_code, agent_name, state, country_code,
  post_code, dob, is_active, customer_type, age, stale_member, source_system, source_file, batch_id, batch_date, row_hash)
VALUES (
  s.member_key, s.member_name, s.member_id, s.enrollment_date, s.last_flight_date, s.tier_code, s.agent_name, s.state,
  s.country_code, s.post_code, s.dob, s.is_active, s.customer_type, s.age, s.stale_member, s.source_system,
  s.source_file, s.batch_id, s.batch_date, s.row_hash);

-- members whose newest record is in another country leave this table
DELETE FROM CORE.TABLE_AUSTRALIA t
USING STG.MEMBER_LATEST s
WHERE t.member_key = s.member_key AND s.country_code <> 'AUS';

-- TABLE_CANADA ------------------------------------------------------------------
MERGE INTO CORE.TABLE_CANADA t
USING (SELECT * FROM STG.MEMBER_LATEST WHERE country_code = 'CAN') s
  ON t.member_key = s.member_key
WHEN MATCHED AND t.row_hash <> s.row_hash THEN UPDATE SET
  member_name = s.member_name, member_id = s.member_id, enrollment_date = s.enrollment_date,
  last_flight_date = s.last_flight_date, tier_code = s.tier_code, agent_name = s.agent_name, state = s.state,
  post_code = s.post_code, dob = s.dob, is_active = s.is_active, customer_type = s.customer_type,
  age = s.age, stale_member = s.stale_member, source_system = s.source_system, source_file = s.source_file,
  batch_id = s.batch_id, batch_date = s.batch_date, row_hash = s.row_hash, loaded_at = CURRENT_TIMESTAMP()
WHEN NOT MATCHED THEN INSERT (
  member_key, member_name, member_id, enrollment_date, last_flight_date, tier_code, agent_name, state, country_code,
  post_code, dob, is_active, customer_type, age, stale_member, source_system, source_file, batch_id, batch_date, row_hash)
VALUES (
  s.member_key, s.member_name, s.member_id, s.enrollment_date, s.last_flight_date, s.tier_code, s.agent_name, s.state,
  s.country_code, s.post_code, s.dob, s.is_active, s.customer_type, s.age, s.stale_member, s.source_system,
  s.source_file, s.batch_id, s.batch_date, s.row_hash);

-- members whose newest record is in another country leave this table
DELETE FROM CORE.TABLE_CANADA t
USING STG.MEMBER_LATEST s
WHERE t.member_key = s.member_key AND s.country_code <> 'CAN';

-- TABLE_PHILIPPINES ------------------------------------------------------------------
MERGE INTO CORE.TABLE_PHILIPPINES t
USING (SELECT * FROM STG.MEMBER_LATEST WHERE country_code = 'PHL') s
  ON t.member_key = s.member_key
WHEN MATCHED AND t.row_hash <> s.row_hash THEN UPDATE SET
  member_name = s.member_name, member_id = s.member_id, enrollment_date = s.enrollment_date,
  last_flight_date = s.last_flight_date, tier_code = s.tier_code, agent_name = s.agent_name, state = s.state,
  post_code = s.post_code, dob = s.dob, is_active = s.is_active, customer_type = s.customer_type,
  age = s.age, stale_member = s.stale_member, source_system = s.source_system, source_file = s.source_file,
  batch_id = s.batch_id, batch_date = s.batch_date, row_hash = s.row_hash, loaded_at = CURRENT_TIMESTAMP()
WHEN NOT MATCHED THEN INSERT (
  member_key, member_name, member_id, enrollment_date, last_flight_date, tier_code, agent_name, state, country_code,
  post_code, dob, is_active, customer_type, age, stale_member, source_system, source_file, batch_id, batch_date, row_hash)
VALUES (
  s.member_key, s.member_name, s.member_id, s.enrollment_date, s.last_flight_date, s.tier_code, s.agent_name, s.state,
  s.country_code, s.post_code, s.dob, s.is_active, s.customer_type, s.age, s.stale_member, s.source_system,
  s.source_file, s.batch_id, s.batch_date, s.row_hash);

-- members whose newest record is in another country leave this table
DELETE FROM CORE.TABLE_PHILIPPINES t
USING STG.MEMBER_LATEST s
WHERE t.member_key = s.member_key AND s.country_code <> 'PHL';

COMMIT;

-- Age and Stale_Member are stored as of the load date. For "as of today" values without rewriting billions of rows,
-- read through this view instead.
CREATE OR REPLACE VIEW CORE.V_MEMBER_ALL_CURRENT AS
SELECT * EXCLUDE (age, stale_member),
       IFF(dob IS NULL OR dob > CURRENT_DATE(), NULL,
           DATEDIFF('year', dob, CURRENT_DATE()) - IFF(TO_CHAR(CURRENT_DATE(), 'MMDD') < TO_CHAR(dob, 'MMDD'), 1, 0)) AS age,
       IFF(last_flight_date IS NULL, NULL, DATEDIFF('day', last_flight_date, CURRENT_DATE()) > 90) AS stale_member
FROM CORE.V_MEMBER_ALL;
