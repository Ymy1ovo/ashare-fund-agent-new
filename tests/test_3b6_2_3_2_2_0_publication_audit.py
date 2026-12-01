"""阶段3B-6.2.3.2.2.0 中证指数发布日历数据源可行性审计专项测试。"""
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
AUDIT = REPORTS / "phase3B6_2_3_2_2_0_publication_calendar_audit.json"
DB = Path("D:/ymy/jj-agent/data/fund_agent.db")

TASK_BASELINE = "0af11d7bd92bee866f5960ee093b20b1d202c9ea"


@pytest.fixture(scope="module")
def audit() -> dict:
    assert AUDIT.exists()
    return json.loads(AUDIT.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def manifest() -> dict:
    return json.loads((EV / "request_manifest.json").read_text(encoding="utf-8"))


# ============================================================ 1. 日期解析
def test_parse_trade_date_valid():
    assert au.validate_trade_date("20240102") == "20240102"
    assert au.validate_trade_date("20041231") == "20041231"


@pytest.mark.parametrize("bad", [
    "2024-01-02", "2024012", "202401021", "20240100",
    "20240230", "20241301", "", None, 20240102, "abcdefgh"])
def test_parse_trade_date_invalid(bad):
    with pytest.raises(ValueError):
        au.validate_trade_date(bad)


def test_parse_history_real_file():
    h = au.parse_history("full_H00300")
    assert h["record_count"] > 5000
    assert h["first"] == "20040101"
    assert h["codes"] == ["H00300"]
    assert h["names"] == ["沪深300全收益指数"]


def test_parse_history_rejects_missing_file():
    with pytest.raises(au.EvidenceError):
        au.load_raw("full_NOT_EXIST")


# ============================================================ 2. 日期去重/有序
def test_history_dates_unique():
    h = au.parse_history("full_H00300")
    assert len(h["dates"]) == len(set(h["dates"]))


def test_history_dates_sorted():
    h = au.parse_history("full_H00016")
    assert h["dates"] == sorted(h["dates"])


def test_history_dates_all_valid():
    for code in au.CANDIDATES:
        h = au.parse_history(f"full_{code}")
        for d in h["dates"][:50]:
            au.validate_trade_date(d)


# ============================================================ 3. 起点填充
def test_start_padding_detected_full():
    h = au.parse_history("full_H00300")
    pad = au.detect_start_padding(h["rows"])
    assert pad["detected"] is True
    assert pad["padding_date"] == "20040101"
    assert pad["copied_from"] == "20041231"


def test_start_padding_all_candidates():
    for code in au.CANDIDATES:
        h = au.parse_history(f"full_{code}")
        assert au.detect_start_padding(h["rows"])["detected"] is True


def test_padding_only_at_startdate():
    """同一日期作为区间内部时不出现，证明填充只作用于 startDate。"""
    inner = au.parse_history("fill_inner_holiday")
    assert "20050101" not in inner["dates"]
    as_start = au.parse_history("fill_start_holiday")
    assert "20050101" in as_start["dates"]


def test_padding_row_identical_to_next():
    for tag in ("fill_start_holiday", "fill_2024_newyear",
                "fill_weekend_sat"):
        rows = au.load_raw(tag)["data"]
        assert rows[0]["close"] == rows[1]["close"]
        assert rows[0].get("change") == rows[1].get("change")
        assert rows[0].get("tradingVol") == rows[1].get("tradingVol")


def test_real_workday_start_no_padding():
    """真实交易日起点不应出现数值重复。"""
    rows = au.load_raw("fill_2024_workday")["data"]
    assert au.detect_start_padding(rows)["detected"] is False


def test_strip_padding_removes_one():
    h = au.parse_history("full_H00300")
    stripped = au.strip_padding(h["rows"])
    assert len(stripped) == len(h["rows"]) - 1


# ============================================================ 4. 分页完整性
def test_pagination_report_not_identical():
    full = au.parse_history("full_H00300")["dates"]
    seg = []
    for y in range(2004, 2027):
        seg.extend(au.parse_history(f"year_H00300_{y}")["dates"])
    rep = au.pagination_report(full, seg)
    assert rep["identical"] is False
    assert rep["only_in_single"]
    assert rep["only_in_segment"]


def test_pagination_page_param_ignored():
    """pageNum 参数被忽略，三次返回完全相同。"""
    a = au.load_raw("page_1")["data"]
    b = au.load_raw("page_2")["data"]
    c = au.load_raw("page_3")["data"]
    da = [x["tradeDate"] for x in a]
    assert da == [x["tradeDate"] for x in b]
    assert da == [x["tradeDate"] for x in c]


def test_no_true_pagination():
    full = au.parse_history("full_H00300")["dates"]
    seg = []
    for y in range(2004, 2027):
        seg.extend(au.parse_history(f"year_H00300_{y}")["dates"])
    assert au.pagination_report(full, seg)["has_true_pagination"] is False


# ============================================================ 5. 缺失语义
def test_gap_cannot_be_absence_proof():
    """核心断言：接口缺失不能作为未发布证据。"""
    assert au.gap_is_absence_proof(
        api_supports_pagination=False,
        api_defines_gap_semantics=False,
        response_complete=False) is False


def test_gap_needs_all_three():
    assert au.gap_is_absence_proof(True, True, True) is True
    assert au.gap_is_absence_proof(True, True, False) is False
    assert au.gap_is_absence_proof(True, False, True) is False
    assert au.gap_is_absence_proof(False, True, True) is False


def test_missing_date_defaults_to_unknown():
    # 3B-6.2.3.2.2.0.1：判定只接受直接证据，记录缺失不是参数
    r = au.judge_publication_state(actual_publication_evidence=False,
                                   official_absence_evidence=False)
    assert r["state"] == "unknown"
    assert r["state"] != "confirmed_not_published"


def test_unknown_never_upgrades():
    """无论 reason 怎么写，无直接证据都不升级为终态。"""
    for reason in (None, "接口无数据", "可能是节假日", "未知"):
        r = au.judge_publication_state(actual_publication_evidence=False,
                                       official_absence_evidence=False,
                                       reason=reason)
        assert r["state"] == "unknown"


def test_published_requires_record():
    """3B-6.2.3.2.2.0.1 起：仅有历史行情记录 **不足以** 判 published。"""
    # 记录存在（独立维度）
    obs = au.judge_record_observation(record_in_response=True)
    assert obs["observation"] == "official_historical_record_observed"
    # 但实际发布状态仍为 unknown
    r = au.judge_publication_state(actual_publication_evidence=False,
                                   official_absence_evidence=False)
    assert r["state"] == "unknown"
    # 只有直接发布证据才 published
    assert au.judge_publication_state(
        actual_publication_evidence=True)["state"] == "published"


def test_confirmed_requires_absence_proof():
    r = au.judge_publication_state(actual_publication_evidence=False,
                                   official_absence_evidence=True)
    assert r["state"] == "confirmed_not_published"
    # 两个直接证据都为真时 published 优先
    r2 = au.judge_publication_state(actual_publication_evidence=True,
                                    official_absence_evidence=True)
    assert r2["state"] == "published"


def test_publication_states_enum():
    assert au.PUBLICATION_STATES == (
        "published", "confirmed_not_published", "unknown")


# ============================================================ 6. 无独立日历
def test_no_independent_calendar_endpoint(audit):
    s = audit["summary"]["official_independent_calendar"]
    assert s["exists"] is False
    assert any("404" in e for e in s["evidence"])


def test_gap_semantics_negative(audit):
    assert audit["summary"]["gap_semantics"][
        "can_prove_not_published"] is False


# ============================================================ 7. 发布边界
def test_publish_boundary_backfilled():
    for code in au.CANDIDATES:
        b = au.parse_basic(f"basic_{code}")
        h = au.parse_history(f"full_{code}")
        pb = au.publish_boundary(h, b)
        assert pb["has_backfilled_history"] is True, f"{code} 无回溯数据"
        assert pb["rows_before_publish"] >= 1


def test_publish_boundary_h20184_largest():
    b = au.parse_basic("basic_H20184")
    h = au.parse_history("full_H20184")
    pb = au.publish_boundary(h, b)
    assert pb["publish_date"] == "2013-07-15"
    assert pb["rows_before_publish"] > 2000


def test_publish_boundary_requires_field():
    with pytest.raises(ValueError):
        au.publish_boundary({"dates": ["20240102"]}, {})


# ============================================================ 8. SHA 核验
def test_raw_sha_matches_manifest(manifest):
    bad = []
    for rec in manifest["requests"]:
        f = ROOT / rec["raw_file"]
        if not f.exists():
            bad.append(f"{rec['tag']}: missing")
            continue
        if hashlib.sha256(f.read_bytes()).hexdigest() != rec["sha256"]:
            bad.append(f"{rec['tag']}: sha mismatch")
    assert not bad, f"SHA 不一致: {bad[:5]}"


def test_all_requests_succeeded(manifest):
    assert len(manifest["failures"]) == 0
    assert all(r.get("ok") for r in manifest["requests"])


def test_manifest_has_required_fields(manifest):
    for r in manifest["requests"]:
        for k in ("tag", "url", "request_time", "http_status", "sha256",
                  "bytes", "record_count"):
            assert k in r, f"{r['tag']} 缺 {k}"


def test_evidence_files_exist():
    assert (EV / "request_manifest.json").exists()
    n = len(list((EV / "raw").glob("*.json")))
    assert n >= 56, f"原始证据仅 {n} 份"


# ============================================================ 9. 12 候选完整性
def test_twelve_candidates(audit):
    assert len(audit["candidates"]) == 12
    codes = {c["tr_code"] for c in audit["candidates"]}
    assert codes == set(au.CANDIDATES)


def test_candidate_coverage_complete():
    r = au.candidate_coverage_check()
    assert r["complete"] is True
    assert r["missing"] == []
    assert r["checked"] == 12


def test_all_candidates_have_identity(audit):
    for c in audit["candidates"]:
        assert c["official_code"]
        assert c["official_full_name"]
        assert c["identity"]["source"]
        assert c["identity"]["evidence_sha256"]


def test_audit_all_runs_on_every_candidate():
    res = au.audit_all()
    assert len(res) == 12
    for r in res:
        assert r["record_count"] > 0
        # 3B-6.2.3.2.2.0.1：单一综合等级已废弃，改为三维度
        dims = r["evidence_level_by_dimension"]
        assert dims["source_authenticity"] == "A"
        assert dims["actual_publication_status"] == "D"


# ============================================================ 10. 数据层隔离
def test_no_publication_rows_written():
    c = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    try:
        assert c.execute(
            "select count(*) from index_publication_calendar"
        ).fetchone()[0] == 0
    finally:
        c.close()


def test_market_calendar_untouched():
    c = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    try:
        assert c.execute(
            "select count(*) from market_calendar_day").fetchone()[0] == 9130
        assert c.execute(
            "select count(*) from market_calendar_day where exchange='SSE'"
        ).fetchone()[0] == 1096
        assert c.execute(
            "select count(*) from market_calendar_day where exchange='SZSE'"
        ).fetchone()[0] == 8034
        assert c.execute("select count(*) from cal_source").fetchone()[0] == 7
    finally:
        c.close()


def test_raw_and_index_daily_untouched():
    c = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    try:
        assert c.execute(
            "select count(*) from tr_index_daily_raw").fetchone()[0] == 55942
        assert c.execute(
            "select count(*) from index_daily").fetchone()[0] == 50603
        assert c.execute("pragma integrity_check").fetchone()[0] == "ok"
        assert len(c.execute("pragma foreign_key_check").fetchall()) == 0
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


def test_h20184_zero_preserved():
    c = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    try:
        assert c.execute(
            "select close from tr_index_daily_raw where tr_code='H20184' "
            "and trade_date='20130628'").fetchone()[0] == 0.0
    finally:
        c.close()


# ============================================================ 11. 门禁与自检
def test_gates_closed():
    m = json.loads((REPORTS / "phase3B6_2_3_1_3_candidate_matrix.json")
                   .read_text(encoding="utf-8"))
    g = m["summary"]["gates"]
    assert g["ready_for_research_analysis"] is True
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["ready_for_3b6_2_3_1_series_build"] is False


def test_audit_self_check(audit):
    for k, v in audit["_self_check"].items():
        assert v is True, f"自校验失败：{k}"


def test_baseline_recorded(audit):
    assert audit["baseline_head"] == TASK_BASELINE


def test_no_vacuous_assertion():
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")
