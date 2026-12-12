from datetime import date

from conftest import SAMPLE
from loyalty_etl.redemptions import dedupe_latest, flatten_feed, join_to_members, load_feed_documents


def doc(member="223457", feed="20240115", txns=None):
    return {"member_id": member, "feed_date": feed, "redemptions": txns if txns is not None else [
        {"txn_id": "T1", "txn_date": "20240110", "partner": "AeroLink", "miles_redeemed": 12000, "status": "COMPLETED"}]}


def test_sample_feed_is_flattened_to_one_row_per_transaction():
    rows, issues = flatten_feed(load_feed_documents(SAMPLE / "redemptions_20240115.json"), "r.json")
    assert issues == []
    assert [(r.txn_id, r.member_id, r.miles_redeemed, r.status) for r in rows] == [
        ("RX10091", "223457", 12000, "COMPLETED"), ("RX10092", "223457", 5000, "PENDING")]
    assert rows[0].txn_date == date(2024, 1, 10) and rows[0].feed_date == date(2024, 1, 15)


def test_feed_accepts_array_and_ndjson(tmp_path):
    arr, nd = tmp_path / "a.json", tmp_path / "b.json"
    import json
    arr.write_text(json.dumps([doc("1"), doc("2")]))
    nd.write_text(json.dumps(doc("1")) + "\n" + json.dumps(doc("2")) + "\n")
    assert len(load_feed_documents(arr)) == len(load_feed_documents(nd)) == 2


def test_bad_transactions_are_rejected_with_reasons():
    bad = [{"txn_id": None, "txn_date": "20240110", "miles_redeemed": 1, "status": "COMPLETED"},
           {"txn_id": "T2", "txn_date": "20241310", "miles_redeemed": 1, "status": "COMPLETED"},
           {"txn_id": "T3", "txn_date": "20240110", "miles_redeemed": -5, "status": "COMPLETED"},
           {"txn_id": "T4", "txn_date": "20240110", "miles_redeemed": "abc", "status": "COMPLETED"},
           {"txn_id": "T5", "txn_date": "20240110", "miles_redeemed": "700", "status": "weird"}]
    rows, issues = flatten_feed([doc(txns=bad)], "r.json")
    assert [r.txn_id for r in rows] == ["T5"] and rows[0].miles_redeemed == 700      # numeric string tolerated
    assert {i.rule for i in issues} == {"REDEMPTION_MISSING_TXN_ID", "REDEMPTION_BAD_TXN_DATE", "REDEMPTION_BAD_MILES", "REDEMPTION_UNKNOWN_STATUS"}


def test_document_level_problems():
    rows, issues = flatten_feed([{"feed_date": "20240115", "redemptions": []}, doc(txns=[]), doc(feed="2024-01-15")], "r.json")
    assert rows == [] or all(r.txn_id for r in rows)
    assert {"REDEMPTION_MISSING_MEMBER_ID", "REDEMPTION_EMPTY", "REDEMPTION_BAD_FEED_DATE"} <= {i.rule for i in issues}


def test_resent_transaction_keeps_latest_feed():
    first, _ = flatten_feed([doc(feed="20240115", txns=[{"txn_id": "T1", "txn_date": "20240110", "miles_redeemed": 5, "status": "PENDING"}])], "a.json")
    second, _ = flatten_feed([doc(feed="20240116", txns=[{"txn_id": "T1", "txn_date": "20240110", "miles_redeemed": 5, "status": "COMPLETED"}])], "b.json")
    for order in (first + second, second + first):
        (r,), issues = dedupe_latest(order)
        assert r.status == "COMPLETED" and issues[0].rule == "REDEMPTION_DUPLICATE_TXN"


def test_join_keeps_orphans_and_flags_them():
    from test_transform import rec
    m = rec("Elena", "USA", date(2012, 10, 13)); m.member_id = "223457"
    rows, _ = flatten_feed([doc("223457"), doc("999")], "r.json")
    joined, issues = join_to_members(rows, [m])
    assert [(j["member_found"], j["country_code"]) for j in joined] == [(True, "USA"), (False, "")]
    assert [i.rule for i in issues] == ["REDEMPTION_ORPHAN_MEMBER"]


def test_join_refuses_ambiguous_member_ids():
    from test_transform import rec
    a, b = rec("A", "USA", None), rec("B", "IND", None)   # both member_id "1"
    rows, _ = flatten_feed([doc("1")], "r.json")
    _, issues = join_to_members(rows, [a, b])
    assert [i.rule for i in issues] == ["REDEMPTION_AMBIGUOUS_MEMBER"]
