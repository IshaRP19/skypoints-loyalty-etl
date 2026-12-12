-- 07_redemptions.sql : flatten the JSON redemption feed into CORE.REDEMPTION and join it to member profiles.
--
-- Feed shape (one document per member per day):
--   { "member_id": "223457", "feed_date": "20240115",
--     "redemptions": [ { "txn_id": "RX10091", "txn_date": "20240110", "partner": "AeroLink",
--                        "miles_redeemed": 12000, "status": "COMPLETED" }, ... ] }
-- RAW keeps the VARIANT untouched; LATERAL FLATTEN turns the redemptions array into one row per transaction.
SET batch_id = '20240115_01';

CREATE TABLE IF NOT EXISTS CORE.REDEMPTION (
  txn_id          VARCHAR(50)  NOT NULL,     -- business key; a txn re-sent later (PENDING -> COMPLETED) updates the row
  member_id       VARCHAR(18)  NOT NULL,     -- join key to member profiles
  feed_date       DATE,
  txn_date        DATE         NOT NULL,
  partner         VARCHAR(100),
  miles_redeemed  NUMBER(12,0) NOT NULL,
  status          VARCHAR(20),
  source_file     VARCHAR,
  batch_id        VARCHAR,
  loaded_at       TIMESTAMP_NTZ NOT NULL DEFAULT CURRENT_TIMESTAMP(),
  CONSTRAINT pk_redemption PRIMARY KEY (txn_id)
)
CLUSTER BY (txn_date);

CREATE TABLE IF NOT EXISTS DQ.REDEMPTION_REJECT (
  batch_id VARCHAR, source_file VARCHAR, source_row_number NUMBER, member_id VARCHAR,
  raw_txn VARIANT, dq_errors ARRAY, rejected_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);

-- 1) flatten ---------------------------------------------------------------------------------------------
CREATE OR REPLACE TEMPORARY TABLE STG.REDEMPTION_FLAT AS
SELECT
  r.batch_id, r.file_name AS source_file, r.file_row_number,
  STG.CLEAN(r.payload:member_id::STRING)                       AS member_id,
  STG.PARSE_DATE(r.payload:feed_date::STRING, 'YYYYMMDD')      AS feed_date,
  STG.CLEAN(t.value:txn_id::STRING)                            AS txn_id,
  STG.PARSE_DATE(t.value:txn_date::STRING, 'YYYYMMDD')         AS txn_date,
  t.value:partner::STRING                                      AS partner,
  TRY_TO_NUMBER(t.value:miles_redeemed::STRING)                AS miles_redeemed,   -- tolerates "700" as text
  UPPER(STG.CLEAN(t.value:status::STRING))                     AS status,
  t.value                                                      AS raw_txn,
  (t.value IS NULL)                                            AS is_empty_doc,
  ARRAY_CONSTRUCT_COMPACT(
    IFF(STG.CLEAN(r.payload:member_id::STRING) IS NULL, 'REDEMPTION_MISSING_MEMBER_ID', NULL),
    IFF(t.value IS NOT NULL AND STG.CLEAN(t.value:txn_id::STRING) IS NULL, 'REDEMPTION_MISSING_TXN_ID', NULL),
    IFF(t.value IS NOT NULL AND STG.PARSE_DATE(t.value:txn_date::STRING, 'YYYYMMDD') IS NULL, 'REDEMPTION_BAD_TXN_DATE', NULL),
    IFF(t.value IS NOT NULL AND (TRY_TO_NUMBER(t.value:miles_redeemed::STRING) IS NULL
                                 OR TRY_TO_NUMBER(t.value:miles_redeemed::STRING) < 0), 'REDEMPTION_BAD_MILES', NULL)
  )                                                            AS dq_errors
FROM RAW.REDEMPTION_FEED_RAW r,
     LATERAL FLATTEN(INPUT => r.payload:redemptions, OUTER => TRUE) t     -- OUTER keeps members with an empty array visible
WHERE r.batch_id = $batch_id;

-- 2) rejects + issues ------------------------------------------------------------------------------------
INSERT INTO DQ.REDEMPTION_REJECT (batch_id, source_file, source_row_number, member_id, raw_txn, dq_errors)
SELECT batch_id, source_file, file_row_number, member_id, raw_txn, dq_errors
FROM STG.REDEMPTION_FLAT WHERE NOT is_empty_doc AND ARRAY_SIZE(dq_errors) > 0;

INSERT INTO DQ.DQ_ISSUE (batch_id, rule_code, severity, source_file, detail, row_count)
SELECT $batch_id, 'REDEMPTION_EMPTY', 'WARN', source_file, 'documents with no redemptions', COUNT(*)
FROM STG.REDEMPTION_FLAT WHERE is_empty_doc GROUP BY source_file;

-- 3) upsert by txn_id: newest feed wins; an older feed re-delivered later cannot overwrite a newer row ---------
MERGE INTO CORE.REDEMPTION t
USING (
  SELECT * FROM STG.REDEMPTION_FLAT
  WHERE NOT is_empty_doc AND ARRAY_SIZE(dq_errors) = 0
  QUALIFY ROW_NUMBER() OVER (PARTITION BY txn_id ORDER BY feed_date DESC NULLS LAST, file_row_number DESC) = 1
) s ON t.txn_id = s.txn_id
WHEN MATCHED AND COALESCE(s.feed_date, '1900-01-01'::DATE) >= COALESCE(t.feed_date, '1900-01-01'::DATE) THEN UPDATE SET
  member_id = s.member_id, feed_date = s.feed_date, txn_date = s.txn_date, partner = s.partner,
  miles_redeemed = s.miles_redeemed, status = s.status, source_file = s.source_file, batch_id = s.batch_id,
  loaded_at = CURRENT_TIMESTAMP()
WHEN NOT MATCHED THEN INSERT (txn_id, member_id, feed_date, txn_date, partner, miles_redeemed, status, source_file, batch_id)
VALUES (s.txn_id, s.member_id, s.feed_date, s.txn_date, s.partner, s.miles_redeemed, s.status, s.source_file, s.batch_id);

-- 4) join back to member profiles ----------------------------------------------------------------------------
-- Redemptions carry member_id only. Each member lives in exactly ONE country table (latest record wins), so a
-- LEFT JOIN from CORE.REDEMPTION to the union of the country tables on member_id is 1:1 and cannot fan out.
-- Orphans (no profile yet) stay visible with member_found = FALSE instead of silently dropping out.
-- Precondition (checked in 08_validations.sql): member_id is unique across all country tables.
CREATE OR REPLACE VIEW CORE.V_REDEMPTION_MEMBER AS
SELECT r.txn_id, r.member_id, r.txn_date, r.feed_date, r.partner, r.miles_redeemed, r.status,
       m.member_key IS NOT NULL AS member_found,
       m.member_name, m.country_code, m.tier_code, m.stale_member
FROM CORE.REDEMPTION r
LEFT JOIN CORE.V_MEMBER_ALL m ON m.member_id = r.member_id;

-- Example: miles redeemed by country and tier, completed transactions only
--   SELECT country_code, tier_code, SUM(miles_redeemed) AS miles
--   FROM CORE.V_REDEMPTION_MEMBER WHERE status = 'COMPLETED' AND member_found GROUP BY ALL;
-- Example: redemptions by stale members
--   SELECT * FROM CORE.V_REDEMPTION_MEMBER WHERE stale_member;
-- Example: orphan redemptions
--   SELECT * FROM CORE.V_REDEMPTION_MEMBER WHERE NOT member_found;
