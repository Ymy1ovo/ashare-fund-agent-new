"""阶段3B-6.2.3.2.2.0.2 发布状态修正报告版本标识与起点填充检测收口专项测试。"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import audit_3b6_2_3_2_2_0_publication as au  # noqa: E402

REPORTS = ROOT / "reports"
EV = REPORTS / "evidence" / "phase3B6_2_3_2_2_0"
OLD_MD = REPORTS / "phase3B6_2_3_2_2_0_publication_calendar_audit.md"
OLD_JSON = REPORTS / "phase3B6_2_3_2_2_0_publication_calendar_audit.json"
NEW_MD = REPORTS / "phase3B6_2_3_2_2_0_1_publication_semantics_fix.md"
NEW_JSON = REPORTS / "phase3B6_2_3_2_2_0_1_publication_semantics_audit.json"
DB = Path("D:/ymy/jj-agent/data/fund_agent.db")

TASK_BASELINE = "51695559382ffd0edc21fdc9fdc8879f8ec799f0"
NEW_REPORT_REL = "reports/phase3B6_2_3_2_2_0_1_publication_semantics_fix.md"


def _row(**kw) -> dict:
    base = {"tradeDate": "20240101", "open": 1.0, "high": 2.0, "low": 0.5,
            "close": 1.5, "change": 0.1, "changePct": 1.0,
            "tradingVol": 100.0}
    base.update(kw)
    return base


# ============================================================ 1-2. 旧报告版本标识
def test_old_report_marked_superseded():
    """1. 旧报告存在明确的 superseded 标记。"""
    md = OLD_MD.read_text(encoding="utf-8")
    assert "SUPERSEDED" in md
    assert "已被后续修正报告取代" in md
    # 标记必须在最顶部，不得埋在正文里
    head = "\n".join(md.splitlines()[:20])
    assert "SUPERSEDED" in head


def test_old_report_references_new_report():
    """2. 旧报告正确引用新报告路径。"""
    md = OLD_MD.read_text(encoding="utf-8")
    assert NEW_REPORT_REL in md
    assert (ROOT / NEW_REPORT_REL).exists()
    # 引用的新报告确实是语义修正报告
    assert "unknown" in NEW_MD.read_text(encoding="utf-8")


def test_old_report_keeps_invalidated_conclusions_visible():
    """旧报告不得删除，且失效结论必须被明确点名。"""
    md = OLD_MD.read_text(encoding="utf-8")
    assert "阶段3B-6.2.3.2.2.0 中证指数实际发布日历官方数据源可行性审计" in md
    assert "B 级" in md
    assert "失效" in md
    # 旧报告的原始章节仍在，没有被伪装成从未存在
    assert "startDate" in md
    assert "重大发现一" in md


def test_old_json_marked_superseded():
    doc = json.loads(OLD_JSON.read_text(encoding="utf-8"))
    assert doc["report_status"]["status"] == "superseded"
    assert doc["report_status"]["superseded_by"] == NEW_REPORT_REL
    assert doc["report_status"]["superseded_by_phase"] == "3B-6.2.3.2.2.0.1"
    invalid = " ".join(doc["report_status"]["invalidated_conclusions"])
    assert "published" in invalid
    assert "B 级" in invalid or "B级" in invalid


def test_changelog_records_report_version_fix():
    cl = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "3B-6.2.3.2.2.0.2" in cl
    assert "SUPERSEDED" in cl


# ============================================================ 3-5. 七字段严格判定
def test_seven_fields_all_equal_confirms_padding():
    """3. 七个关键字段全部相同才判定 confirmed_start_padding。"""
    rows = [_row(), _row(tradeDate="20240102")]
    info = au.detect_start_padding(rows)
    assert info["status"] == "confirmed_start_padding"
    assert info["detected"] is True
    assert set(info["equal_fields"]) == set(au.KEY_PADDING_FIELDS)
    assert info["different_fields"] == []
    assert info["padding_date"] == "20240101"
    assert info["copied_from"] == "20240102"
    assert info["evidence"]


def test_key_fields_are_exactly_seven():
    assert set(au.KEY_PADDING_FIELDS) == {
        "open", "high", "low", "close", "change", "changePct", "tradingVol"}


@pytest.mark.parametrize("field,value", [
    ("open", 9.9), ("high", 9.9), ("low", 9.9),
    ("changePct", 9.9),
])
def test_any_different_field_is_not_confirmed(field, value):
    """4. 反向测试：close/change/tradingVol 相同但其它字段不同 → not_confirmed。"""
    rows = [_row(), _row(tradeDate="20240102", **{field: value})]
    info = au.detect_start_padding(rows)
    assert info["status"] == "not_confirmed"
    assert info["detected"] is False
    assert info["padding_date"] is None
    assert field in info["different_fields"]
    # 三字段仍相同，证明只比三字段会误判
    assert rows[0]["close"] == rows[1]["close"]
    assert rows[0]["change"] == rows[1]["change"]
    assert rows[0]["tradingVol"] == rows[1]["tradingVol"]


def test_null_vs_value_is_not_equal():
    """一侧 null 另一侧有值，不得算一致。"""
    rows = [_row(open=None), _row(tradeDate="20240102")]
    info = au.detect_start_padding(rows)
    assert info["status"] == "not_confirmed"
    assert "open" in info["different_fields"]


@pytest.mark.parametrize("field", list(au.KEY_PADDING_FIELDS))
def test_missing_field_is_insufficient(field):
    """5. 任一关键字段缺失 → insufficient_fields。"""
    first = _row()
    second = _row(tradeDate="20240102")
    first.pop(field)
    info = au.detect_start_padding([first, second])
    assert info["status"] == "insufficient_fields"
    assert info["detected"] is False
    assert field in info["missing_fields"]


@pytest.mark.parametrize("bad", ["abc", "", True, [], {}])
def test_unparseable_field_is_insufficient(bad):
    """类型异常/无法解析 → insufficient_fields，不得降低门槛判 confirmed。"""
    rows = [_row(), _row(tradeDate="20240102", close=bad)]
    info = au.detect_start_padding(rows)
    assert info["status"] == "insufficient_fields"
    assert info["detected"] is False
    assert "close" in info["unparseable_fields"]


def test_all_null_fields_is_insufficient():
    """7 个字段全为 null 时没有实值一致证据，不得判 confirmed。"""
    nulls = {f: None for f in au.KEY_PADDING_FIELDS}
    rows = [_row(**nulls), _row(tradeDate="20240102", **nulls)]
    info = au.detect_start_padding(rows)
    assert info["status"] == "insufficient_fields"
    assert info["detected"] is False


def test_single_row_is_insufficient():
    info = au.detect_start_padding([_row()])
    assert info["status"] == "insufficient_fields"
    assert info["detected"] is False


def test_numeric_string_and_number_are_equal():
    rows = [_row(close=1.5), _row(tradeDate="20240102", close="1.5")]
    info = au.detect_start_padding(rows)
    assert info["status"] == "confirmed_start_padding"


def test_status_enum_has_three_values():
    assert set(au.PADDING_STATUSES) == {
        "confirmed_start_padding", "not_confirmed", "insufficient_fields"}
    assert au.detect_start_padding([_row()])["status"] in au.PADDING_STATUSES


# ============================================================ 6. strip_padding
def test_strip_padding_removes_only_confirmed():
    """6. strip_padding 只删除已确认填充记录。"""
    rows = [_row(), _row(tradeDate="20240102"), _row(tradeDate="20240103")]
    info = au.detect_start_padding(rows)
    assert info["status"] == "confirmed_start_padding"
    assert len(au.strip_padding(rows)) == 2


def test_strip_padding_keeps_not_confirmed():
    rows = [_row(), _row(tradeDate="20240102", open=9.9),
            _row(tradeDate="20240103")]
    info = au.detect_start_padding(rows)
    assert info["status"] == "not_confirmed"
    kept = au.strip_padding(rows, info)
    assert len(kept) == 3
    assert kept[0]["tradeDate"] == "20240101"


def test_strip_padding_keeps_insufficient():
    first = _row()
    first.pop("open")
    rows = [first, _row(tradeDate="20240102"), _row(tradeDate="20240103")]
    info = au.detect_start_padding(rows)
    assert info["status"] == "insufficient_fields"
    kept = au.strip_padding(rows, info)
    assert len(kept) == 3


def test_strip_padding_default_detects_by_itself():
    rows = [_row(), _row(tradeDate="20240102", low=9.9)]
    assert len(au.strip_padding(rows)) == 2


# ============================================================ 7-8. 真实证据回归
@pytest.mark.parametrize("tag,pad_date,copied_from", [
    ("fill_start_holiday", "20050101", "20050104"),
    ("fill_2024_newyear", "20240101", "20240102"),
    ("fill_weekend_sat", "20240302", "20240304"),
])
def test_verified_padding_cases_still_pass(tag, pad_date, copied_from):
    """7. 原有三组已验证填充案例继续通过。"""
    rows = au.load_raw(tag)["data"]
    info = au.detect_start_padding(rows)
    assert info["status"] == "confirmed_start_padding"
    assert info["detected"] is True
    assert info["padding_date"] == pad_date
    assert info["copied_from"] == copied_from


def test_real_trading_day_start_not_padding():
    """8. 真实交易日起点 20240102 不得误判为填充。"""
    rows = au.load_raw("fill_2024_workday")["data"]
    assert rows[0]["tradeDate"] == "20240102"
    info = au.detect_start_padding(rows)
    assert info["status"] == "not_confirmed"
    assert info["detected"] is False
    assert len(au.strip_padding(rows, info)) == len(rows)


# ============================================================ 9. 12 只候选重新审计
def test_twelve_candidates_reaudited():
    """9. 12 只候选审计结果重新生成并与报告一致。"""
    old = json.loads(OLD_JSON.read_text(encoding="utf-8"))
    new = json.loads(NEW_JSON.read_text(encoding="utf-8"))
    for doc in (old, new):
        recheck = doc["start_padding_recheck"]
        assert len(recheck["candidates"]) == 12
        codes = {c["tr_code"] for c in recheck["candidates"]}
        assert codes == set(au.CANDIDATES)
        assert recheck["fields_compared"] == list(au.KEY_PADDING_FIELDS)
        assert recheck["no_refetch"] is True
        for c in recheck["candidates"]:
            assert c["status"] in au.PADDING_STATUSES
            assert c["evidence"]
            assert c["stripped_rows"] == (1 if c["detected"] else 0)


def test_reaudit_matches_live_function():
    """JSON 中的重新审计结果必须与实时调用一致，不得写死。"""
    doc = json.loads(NEW_JSON.read_text(encoding="utf-8"))
    recorded = {c["tr_code"]: c for c in doc["start_padding_recheck"]["candidates"]}
    for code in au.CANDIDATES:
        rows = au.load_raw(f"full_{code}")["data"]
        info = au.detect_start_padding(rows)
        assert recorded[code]["status"] == info["status"]
        assert recorded[code]["detected"] == info["detected"]
        assert recorded[code]["padding_date"] == info["padding_date"]
        assert recorded[code]["copied_from"] == info["copied_from"]
        assert recorded[code]["stripped_rows"] == len(rows) - len(
            au.strip_padding(rows, info))


def test_stripped_count_unchanged_vs_previous_round():
    """剔除数量与上一轮一致：12 只各剔除 1 条，共 12 条。"""
    doc = json.loads(NEW_JSON.read_text(encoding="utf-8"))
    summary = doc["start_padding_recheck"]["summary"]
    assert summary["confirmed"] == 12
    assert summary["total_stripped_rows"] == 12
    for c in doc["candidates"]:
        assert c["record_observation"]["start_padding_rows"] == 1
        assert c["record_observation"]["start_padding_status"] == \
            "confirmed_start_padding"


def test_all_candidates_confirmed_still():
    for code in au.CANDIDATES:
        info = au.detect_start_padding(au.load_raw(f"full_{code}")["data"])
        assert info["status"] == "confirmed_start_padding"
        assert info["padding_date"] == "20040101"


# ============================================================ 10. 语义门禁不变
def test_semantic_gates_unchanged():
    new = json.loads(NEW_JSON.read_text(encoding="utf-8"))
    for c in new["candidates"]:
        assert c["actual_publication_status"]["state"] == "unknown"
        assert c["actual_publication_status"][
            "daily_state_determinable"] is False
        assert c["record_observation"]["state"] == \
            "official_historical_record_observed"
        assert c["evidence_level_by_dimension"]["source_authenticity"] == "A"
        assert c["evidence_level_by_dimension"]["record_observation"] == "A"
        assert c["evidence_level_by_dimension"][
            "actual_publication_status"] == "D"


def test_no_published_anywhere():
    for path in (OLD_JSON, NEW_JSON):
        doc = json.loads(path.read_text(encoding="utf-8"))
        states = {c["actual_publication_status"]["state"]
                  for c in doc["candidates"]}
        assert states == {"unknown"}
        assert "published" not in states
        assert "confirmed_not_published" not in states


def test_t4_t5_zero():
    m = json.loads((REPORTS / "phase3B6_2_3_1_3_candidate_matrix.json")
                   .read_text(encoding="utf-8"))
    t = m["summary"]["tier_distribution"]
    assert t.get("T4_formal_candidate", 0) == 0
    assert t.get("T5_formal_admitted", 0) == 0
    assert m["summary"]["formal_admitted"] == 0
    assert m["summary"]["backtest_admitted"] == 0
    assert sum(v for k, v in t.items() if k.startswith("T4")) == 0
    assert sum(v for k, v in t.items() if k.startswith("T5")) == 0


def test_gates_closed():
    m = json.loads((REPORTS / "phase3B6_2_3_1_3_candidate_matrix.json")
                   .read_text(encoding="utf-8"))
    g = m["summary"]["gates"]
    assert g["ready_for_research_analysis"] is True
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["ready_for_3b6_2_3_1_series_build"] is False


# ============================================================ 11. 数据与原始证据保护
def test_evidence_count_and_sha_unchanged():
    """10. 原始 56 份响应未重新抓取且 SHA 全部不变。"""
    man = json.loads((EV / "request_manifest.json").read_text(encoding="utf-8"))
    assert len(man["requests"]) == 56
    assert len(list((EV / "raw").glob("*.json"))) == 56
    bad = []
    for rec in man["requests"]:
        f = ROOT / rec["raw_file"]
        if not f.exists():
            bad.append(f"{rec['tag']}: missing")
        elif hashlib.sha256(f.read_bytes()).hexdigest() != rec["sha256"]:
            bad.append(f"{rec['tag']}: sha mismatch")
    assert not bad, f"SHA 不一致: {bad[:5]}"


def test_database_protection():
    c = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    try:
        assert c.execute("select count(*) from market_calendar_day"
                         ).fetchone()[0] == 9130
        assert c.execute("select count(*) from market_calendar_day "
                         "where exchange='SSE'").fetchone()[0] == 1096
        assert c.execute("select count(*) from market_calendar_day "
                         "where exchange='SZSE'").fetchone()[0] == 8034
        assert c.execute("select count(*) from cal_source"
                         ).fetchone()[0] == 7
        assert c.execute("select count(*) from index_publication_calendar"
                         ).fetchone()[0] == 0
        assert c.execute("select count(*) from tr_index_daily_raw"
                         ).fetchone()[0] == 55942
        assert c.execute("select count(*) from index_daily"
                         ).fetchone()[0] == 50603
        assert c.execute("pragma integrity_check").fetchone()[0] == "ok"
        assert len(c.execute("pragma foreign_key_check").fetchall()) == 0
        assert c.execute("select close from tr_index_daily_raw "
                         "where tr_code='H20184' and trade_date='20130628'"
                         ).fetchone()[0] == 0.0
        basis = dict(c.execute(
            "select evidence_basis, count(*) from market_calendar_day "
            "group by 1").fetchall())
        assert basis == {"officially_announced_closed": 102,
                         "derived_weekend": 267,
                         "derived_open": 727,
                         "official_daily_verified": 8034}
    finally:
        c.close()


def test_index_daily_fingerprint():
    c = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    try:
        rows = c.execute(
            "select index_code, trade_date, close, quality_status "
            "from index_daily order by index_code, trade_date").fetchall()
        h = hashlib.sha256()
        for r in rows:
            h.update(f"{r[0]}|{r[1]}|{r[2]}|{r[3]}\n".encode())
        assert h.hexdigest() == \
            "dbbd07c1339e99f27b0aeadb43eb56848776dbbad97f3fb7b9748bbd2f1e61f6"
    finally:
        c.close()


def test_szse_and_original_evidence_sha_unchanged():
    e1 = REPORTS / "evidence" / "phase3B6_2_3_2_1_1"
    idx = json.loads((e1 / "szse_monthly_index.json").read_text(encoding="utf-8"))
    assert len(idx["months"]) == 264
    bad = []
    for m, info in idx["months"].items():
        f = e1 / "szse_monthly" / f"{m}.json"
        if hashlib.sha256(f.read_bytes()).hexdigest() != info["sha256"]:
            bad.append(m)
    assert not bad


def test_baseline_recorded_in_old_json():
    doc = json.loads(OLD_JSON.read_text(encoding="utf-8"))
    assert doc["baseline_head"] == "0af11d7bd92bee866f5960ee093b20b1d202c9ea"
    assert doc["report_status"]["supersede_reason"]
