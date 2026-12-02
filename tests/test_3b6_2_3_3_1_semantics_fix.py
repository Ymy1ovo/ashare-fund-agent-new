"""阶段3B-6.2.3.3.1 收益率前值污染、回溯数据边界与Q等级语义修复专项测试。

测试真实调用 compute_returns / audit_candidate / 分级函数，
检查实际返回的 returns 与 blocked_days，不做源码字符串匹配。
"""
from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund.research import tr_history_quality as q  # noqa: E402

REPORTS = ROOT / "reports"
EVID = REPORTS / "evidence" / "phase3B6_2_3_2_2_0"
MATRIX_JSON = REPORTS / "phase3B6_2_3_3_candidate_matrix.json"
DB = ROOT / "data" / "fund_agent.db"

BASELINE_HEAD = "6e97e5ef43ac9aae96f4f25c140851bc323d3e67"
EXPECTED_FINGERPRINT = (
    "dbbd07c1339e99f27b0aeadb43eb56848776dbbad97f3fb7b9748bbd2f1e61f6")

PH = "20180618"


def _rows(*pairs):
    return [{"tradeDate": d, "close": c} for d, c in pairs]


def _calc(rows, placeholders=(), padding=None, publish_date=None,
          exclude_backfilled=False, basis="gross_total_return"):
    return q.compute_returns(
        rows, "X", basis, padding_status=padding,
        placeholder_dates=list(placeholders),
        publish_date=publish_date, exclude_backfilled=exclude_backfilled)


def _returns_dates(r):
    return [x["date"] for x in r["returns"]]


def _blocked_map(r):
    return {b["date"]: b["reason"] for b in r["blocked_days"]}


# ============================================================ A. 正常占位值
def test_A_placeholder_does_not_pollute_next_day():
    """A. 占位行不得成为次日前值。"""
    rows = _rows(("20180615", 100.0), (PH, 101.0),
                 ("20180619", 102.0), ("20180620", 103.0))
    r = _calc(rows, placeholders=[PH])
    b = _blocked_map(r)
    assert PH not in _returns_dates(r), "占位日不得生成收益率"
    assert b[PH] == "excluded_placeholder"
    assert "20180619" not in _returns_dates(r), \
        "占位行次日不得用占位行作为前值"
    assert b["20180619"] == "anchor_reset_after_excluded_row"
    assert "20180620" in _returns_dates(r), "之后应恢复正常计算"
    got = next(x for x in r["returns"] if x["date"] == "20180620")
    assert got["prev_date"] == "20180619"
    assert got["prev_close"] == 102.0
    assert got["ret"] == pytest.approx(103.0 / 102.0 - 1.0)


def test_A_placeholder_close_never_used_as_prev():
    """占位行收盘价绝不出现在任何收益率的 prev_close 中。"""
    rows = _rows(("20180615", 100.0), (PH, 101.0),
                 ("20180619", 102.0), ("20180620", 103.0))
    r = _calc(rows, placeholders=[PH])
    for x in r["returns"]:
        assert x["prev_date"] != PH
        assert x["prev_close"] != 101.0


# ============================================================ B/C/D 非有限占位值
@pytest.mark.parametrize("bad", [None, float("nan"), float("inf"),
                                 float("-inf"), "inf", 10 ** 400])
def test_BCD_placeholder_with_bad_close_still_recognized(bad):
    """B/C/D. 占位行即使 close 非有限也必须先识别占位身份。"""
    rows = _rows(("20180615", 100.0), (PH, bad),
                 ("20180619", 102.0), ("20180620", 103.0))
    r = _calc(rows, placeholders=[PH])
    b = _blocked_map(r)
    assert b[PH] == "excluded_placeholder", \
        f"占位行必须先于数值校验被识别，实际 {b.get(PH)}"
    assert b["20180619"] == "anchor_reset_after_excluded_row"
    assert "20180620" in _returns_dates(r)


def test_placeholder_none_not_reported_as_invalid_value():
    """占位行 close=None 不得被报成 invalid_current_value。"""
    rows = _rows(("20180615", 100.0), (PH, None), ("20180619", 102.0))
    r = _calc(rows, placeholders=[PH])
    b = _blocked_map(r)
    assert b[PH] == "excluded_placeholder"
    assert b[PH] != "invalid_current_value"


# ============================================================ E. 长缺口
def test_E_long_gap_around_placeholder():
    """E. 占位行前后存在较长日期缺口时仍正确重置。"""
    rows = _rows(("20180601", 100.0), (PH, 101.0),
                 ("20180625", 102.0), ("20180626", 103.0))
    r = _calc(rows, placeholders=[PH])
    b = _blocked_map(r)
    assert b[PH] == "excluded_placeholder"
    assert "20180625" not in _returns_dates(r)
    assert b["20180625"] == "anchor_reset_after_excluded_row"
    assert "20180626" in _returns_dates(r)
    got = next(x for x in r["returns"] if x["date"] == "20180626")
    assert got["prev_date"] == "20180625"


# ============================================================ F. 连续占位行
def test_F_consecutive_placeholders():
    """F. 连续两个占位行：都不生成，之后首条也不得用占位值。"""
    rows = _rows(("20180615", 100.0), (PH, 101.0),
                 ("20180619", 102.0), ("20180620", 103.0))
    r = _calc(rows, placeholders=[PH, "20180619"])
    b = _blocked_map(r)
    assert b[PH] == "excluded_placeholder"
    assert b["20180619"] == "excluded_placeholder"
    assert "20180620" not in _returns_dates(r)
    assert b["20180620"] == "anchor_reset_after_excluded_row"


def test_F_consecutive_then_recover():
    rows = _rows(("20180615", 100.0), (PH, 101.0), ("20180619", 102.0),
                 ("20180620", 103.0), ("20180621", 104.0))
    r = _calc(rows, placeholders=[PH, "20180619"])
    assert _returns_dates(r) == ["20180621"]
    got = r["returns"][0]
    assert got["prev_date"] == "20180620"


# ============================================================ G. 占位后仅一条
def test_G_only_one_record_after_placeholder():
    """G. 占位行之后只有一条正常记录：不产生任何收益率。"""
    rows = _rows(("20180615", 100.0), (PH, 101.0), ("20180619", 102.0))
    r = _calc(rows, placeholders=[PH])
    assert r["returns"] == []
    assert _blocked_map(r)["20180619"] == "anchor_reset_after_excluded_row"


# ============================================================ 起点填充行前值
def test_start_padding_never_contributes_return():
    rows = _rows(("20040101", 1000.0), ("20041231", 1000.0),
                 ("20050104", 1010.0), ("20050105", 1020.0))
    r = _calc(rows, padding="confirmed_start_padding")
    b = _blocked_map(r)
    assert "20040101" in b
    assert b["20040101"] == "excluded_start_padding"
    for x in r["returns"]:
        assert x["prev_date"] != "20040101"
        assert x["date"] != "20040101"
    assert "20050104" in _returns_dates(r)
    assert "20050105" in _returns_dates(r)


def test_start_padding_row_never_used_as_prev():
    rows = _rows(("20040101", 1000.0), ("20041231", 1000.0),
                 ("20050104", 1010.0))
    r = _calc(rows, padding="confirmed_start_padding")
    for x in r["returns"]:
        assert x["prev_date"] != "20040101"
        assert x["prev_close"] != 1000.0 or x["prev_date"] == "20041231"


# ============================================================ 回溯历史排除
def test_backfilled_history_excluded_when_requested():
    rows = _rows(("20040102", 100.0), ("20040103", 101.0),
                 ("20050104", 105.0), ("20050105", 106.0))
    r = _calc(rows, publish_date="2005-01-04", exclude_backfilled=True)
    dates = _returns_dates(r)
    assert all(d >= "20050104" for d in dates), dates
    b = _blocked_map(r)
    assert b["20040102"] == "excluded_backfilled_history"
    assert b["20040103"] == "excluded_backfilled_history"
    assert r["backfilled_excluded_count"] == 2


def test_backfilled_not_excluded_when_not_requested():
    rows = _rows(("20040102", 100.0), ("20040103", 101.0))
    r = _calc(rows, publish_date="2005-01-04", exclude_backfilled=False)
    assert "20040103" in _returns_dates(r)


# ============================================================ Q1 语义
@pytest.fixture(scope="module")
def audited():
    return {c: q.audit_candidate(c) for c in q.CANDIDATES}


def test_H20184_Q1_no_real_return_calculation(audited):
    """6. H20184 为 Q1，不得对真实数据做任何收益率计算。"""
    a = audited["H20184"]
    assert a["quality_grade"]["grade"] == "Q1"
    rc = a["return_calculation"]
    assert rc["status"] == "blocked_by_quality_grade"
    assert rc["computable"] is False
    assert rc["return_count"] == 0
    assert rc["allowed_real_calculation"] is False


def test_Q1_no_cumulative_or_annualized(audited):
    """7. Q1 不计算累计收益与年化收益。"""
    rc = audited["H20184"]["return_calculation"]
    assert rc["cumulative_point_count"] == 0
    assert rc["cumulative_return"] is None
    assert rc["annualized_return"] is None


def test_Q1_zero_value_still_in_database():
    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        v = conn.execute(
            "select close from tr_index_daily_raw where tr_code='H20184' "
            "and trade_date='20130628'").fetchone()[0]
    finally:
        conn.close()
    assert v == 0.0, "零值必须保留原值，不得修复"


# ============================================================ Q2 语义
def test_Q2_no_real_return_calculation(audited):
    """Q2 也不得对真实数据算收益率。"""
    q2 = [c for c, a in audited.items()
          if a["quality_grade"]["grade"] == "Q2"]
    assert len(q2) == 8
    for code in q2:
        rc = audited[code]["return_calculation"]
        assert rc["status"] == "blocked_by_quality_grade", code
        assert rc["return_count"] == 0, code
        assert rc["allowed_real_calculation"] is False, code


def test_Q2_permissions_do_not_include_research_calc(audited):
    for code, a in audited.items():
        if a["quality_grade"]["grade"] != "Q2":
            continue
        perms = a["permissions"]["allowed_permissions"]
        assert "research_calculation_restricted" not in perms
        assert a["permissions"]["formal_return_series_allowed"] is False


# ============================================================ Q3 语义
def test_Q3_restricted_calculation_excludes_backfill(audited):
    """9. Q3 允许受限计算，但必须排除发布日之前回溯数据。"""
    q3 = [c for c, a in audited.items()
          if a["quality_grade"]["grade"] == "Q3"]
    assert len(q3) == 3
    for code in q3:
        a = audited[code]
        rc = a["return_calculation"]
        bf = a["backfilled_history"]
        assert rc["status"] == "computable_restricted", code
        assert rc["exclude_backfilled"] is True, code
        assert rc["range_applied"] is not None, code
        pub = bf["publish_date"].replace("-", "")
        assert rc["range_applied"]["range_start"] >= pub, code
        assert rc["range_applied"]["excludes_before_publish_date"] is True


def test_Q3_range_start_after_publish_date(audited):
    for code, a in audited.items():
        if a["quality_grade"]["grade"] != "Q3":
            continue
        rc = a["return_calculation"]
        pub = a["backfilled_history"]["publish_date"].replace("-", "")
        assert rc["range_applied"]["range_start"] >= pub, code


def test_no_formal_return_series_anywhere(audited):
    for code, a in audited.items():
        rc = a["return_calculation"]
        assert rc["is_formal_return_series"] is False, code
        assert a["permissions"]["formal_return_series_allowed"] is False, code
        assert a["permissions"]["formal_backtest_allowed"] is False, code


# ============================================================ 回溯历史字段
def test_backfilled_history_fields_present(audited):
    for code, a in audited.items():
        bf = a["backfilled_history"]
        for k in ("publish_date", "rows_before_publish_date",
                  "has_backfilled_history", "backfilled_history_usage",
                  "post_publish_history_usage"):
            assert k in bf, f"{code} 缺少 {k}"
        assert bf["has_backfilled_history"] is True, code
        assert bf["rows_before_publish_date"] > 0, code


def test_backfilled_total_is_11048(audited):
    total = sum(a["backfilled_history"]["rows_before_publish_date"]
                for a in audited.values())
    assert total == 11048


def test_backfilled_usage_forbids_research(audited):
    for a in audited.values():
        u = a["backfilled_history"]["backfilled_history_usage"]
        assert "禁止" in u
        assert "回测" in u or "收益率" in u


def test_post_publish_still_pit_unknown(audited):
    """10. 发布日之后的数据仍不能自动取得 point-in-time 资格。"""
    for code, a in audited.items():
        assert a["point_in_time"]["point_in_time_status"] == "unknown", code
        assert a["point_in_time"]["point_in_time_proven"] is False, code


# ============================================================ 矩阵一致性
@pytest.fixture(scope="module")
def matrix():
    return json.loads(MATRIX_JSON.read_text(encoding="utf-8"))


def test_matrix_status_matches_execution(matrix, audited):
    """11. 候选矩阵权限字段与实际执行行为一致。"""
    rec = {c["tr_code"]: c for c in matrix["candidates"]}
    for code in q.CANDIDATES:
        c, a = rec[code], audited[code]
        assert c["return_calculation_status"] == \
            a["return_calculation"]["status"], code
        assert c["real_data_calculation_allowed"] == \
            a["return_calculation"]["allowed_real_calculation"], code
        assert c["return_count"] == a["return_calculation"]["return_count"], code
        assert c["quality_grade"] == a["quality_grade"]["grade"], code


def test_matrix_h20184_blocked_not_computable(matrix):
    c = next(x for x in matrix["candidates"] if x["tr_code"] == "H20184")
    assert c["return_calculation_status"] == "blocked_by_quality_grade"
    assert c["return_calculation_status"] != "computable"
    assert c["return_count"] == 0


def test_matrix_summary_counts(matrix):
    s = matrix["summary"]
    assert s["blocked_by_quality_grade"] == 9
    assert s["computable_returns_restricted"] == 3
    assert s["real_data_calculation_allowed"] == 3
    assert s["formal_return_series_allowed"] == 0
    assert s["rows_before_publish_date_total"] == 11048


def test_matrix_semantics_declared(matrix):
    sem = matrix["semantics"]
    assert set(sem["calculation_scopes"]) == {
        "diagnostic_calculation", "research_calculation",
        "formal_return_series"}


# ============================================================ Q 等级正反向
def test_grade_q1_forbids_real_calc():
    perms = q.allowed_permissions("Q1")
    assert "research_calculation_restricted" not in perms
    assert "formal_return_series" not in perms
    usage = " ".join(q._forbidden_usage("Q1"))
    assert "对真实历史数据做任何数值计算" in usage


def test_grade_q2_forbids_formal_series():
    perms = q.allowed_permissions("Q2")
    assert "research_calculation_restricted" not in perms
    usage = " ".join(q._forbidden_usage("Q2"))
    assert "不得" not in usage  # 文案由 _forbidden_usage 用短语表述
    assert "正式收益率序列（formal_return_series）" in usage


def test_grade_q3_restricted_not_backtest():
    usage = " ".join(q._forbidden_usage("Q3"))
    assert "正式回测" in usage
    assert "正式排名" in usage
    allowed = " ".join(q._allowed_usage("Q3"))
    assert "发布日范围过滤" in allowed


def test_grade_q0_no_permissions():
    assert q.allowed_permissions("Q0") == []


def test_grade_all_forbid_backtest():
    for g in q.QUALITY_GRADES:
        assert "正式回测" in " ".join(q._forbidden_usage(g)), g


def test_grade_never_upgrades_from_test_pass(audited):
    for a in audited.values():
        assert a["quality_grade"]["grade"] in q.QUALITY_GRADES
        assert a["quality_grade"]["grade"] != "Q4"


# ============================================================ 语义门禁
def test_all_publication_unknown(matrix):
    assert {c["actual_publication_status"] for c in matrix["candidates"]} \
        == {"unknown"}


def test_all_pit_unknown(matrix):
    assert {c["point_in_time_availability"] for c in matrix["candidates"]} \
        == {"unknown"}


def test_t4_t5_zero(matrix):
    t = matrix["summary"]["tier_distribution"]
    assert t["T4"] == 0 and t["T5"] == 0


def test_gates_closed(matrix):
    g = matrix["summary"]["gates"]
    assert g["ready_for_research_analysis"] is True
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["ready_for_3b6_2_3_1_series_build"] is False


# ============================================================ 数据保护
def test_database_unchanged():
    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        assert conn.execute("select count(*) from tr_index_daily_raw"
                            ).fetchone()[0] == 55942
        assert conn.execute("select count(*) from index_daily"
                            ).fetchone()[0] == 50603
        assert conn.execute("select count(*) from market_calendar_day"
                            ).fetchone()[0] == 9130
        assert conn.execute("select count(*) from index_publication_calendar"
                            ).fetchone()[0] == 0
        assert conn.execute("pragma integrity_check").fetchone()[0] == "ok"
        assert len(conn.execute("pragma foreign_key_check").fetchall()) == 0
    finally:
        conn.close()


def test_index_daily_fingerprint():
    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        rows = conn.execute(
            "select index_code, trade_date, close, quality_status "
            "from index_daily order by index_code, trade_date").fetchall()
        h = hashlib.sha256()
        for r in rows:
            h.update(("%s|%s|%s|%s\n" % (r[0], r[1], r[2], r[3])).encode())
        assert h.hexdigest() == EXPECTED_FINGERPRINT
    finally:
        conn.close()


def test_evidence_sha_unchanged():
    man = q.load_manifest()
    assert len(man["requests"]) == 56
    bad = [rec["tag"] for rec in man["requests"]
           if hashlib.sha256((ROOT / rec["raw_file"]).read_bytes()
                             ).hexdigest() != rec["sha256"]]
    assert not bad


def test_self_check_all_pass():
    doc = json.loads(MATRIX_JSON.read_text(encoding="utf-8"))
    for k, v in doc["_self_check"].items():
        assert v is True, f"自校验失败：{k}"


def test_baseline_recorded(matrix):
    assert matrix["baseline_head"] == BASELINE_HEAD


def test_no_vacuous_assertion():
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")


# ============================================================ 剔除行锚点隔离
def test_anchor_isolation_all_clean(audited):
    """8 条占位行 + 12 条填充行的收盘价均未被用作任何前值。"""
    for code, a in audited.items():
        iso = a["anchor_isolation"]
        assert iso["isolated"] is True, code
        assert iso["violations"] == [], code
        assert iso["diagnostic_only"] is True, code
        assert iso["scope"] == "diagnostic_calculation", code


def test_anchor_isolation_counts_8_tagged_placeholders():
    """数据库登记的 8 条 20180618 占位行全部被识别为剔除行。"""
    total_ph = 0
    for code in q.CANDIDATES:
        rows, _ = q.load_rows(code)
        known = q.classify_known_anomalies(rows, code)
        ph = [p["date"] for p in known["placeholder_20180618"]]
        iso = q.verify_placeholder_anchor_isolation(
            rows, ph, known["start_padding_status"])
        total_ph += len(ph)
        if ph:
            assert ph[0] in iso["placeholder_dates"]
    assert total_ph == 8, "数据库登记占位行应为 8 条"


def test_h20930_untagged_record_disclosed():
    """H20930 在 20180618 有 vol=0 记录但未标占位，必须如实披露并同样剔除。"""
    rows, _ = q.load_rows("H20930")
    known = q.classify_known_anomalies(rows, "H20930")
    assert len(known["placeholder_20180618"]) == 0
    assert len(known["placeholder_like_20180618_untagged"]) == 1
    item = known["placeholder_like_20180618_untagged"][0]
    assert item["date"] == "20180618"
    assert item["tradingVol"] == 0.0
    assert known["has_placeholder_like_untagged"] is True
    # 保守处理：同样剔除，不作为前值
    a = q.audit_candidate("H20930")
    assert a["anchor_isolation"]["isolated"] is True


def test_20180618_total_records_is_9():
    """2018-06-18 共有 9 只指数有记录（8 条已标占位 + 1 条未标）。"""
    n = 0
    for code in q.CANDIDATES:
        rows, _ = q.load_rows(code)
        if any(r.get("tradeDate") == "20180618" for r in rows):
            n += 1
    assert n == 9


def test_anchor_isolation_counts_12_padding_rows():
    """12 条起点填充行全部被剔除。"""
    total = 0
    for code in q.CANDIDATES:
        rows, _ = q.load_rows(code)
        known = q.classify_known_anomalies(rows, code)
        iso = q.verify_placeholder_anchor_isolation(
            rows, [], known["start_padding_status"])
        if iso["padding_dates"]:
            assert iso["padding_dates"] == ["20040101"]
            total += 1
    assert total == 12


def test_anchor_isolation_is_diagnostic_not_research(audited):
    """锚点隔离核查属诊断语义，不得当作研究计算资格。"""
    for a in audited.values():
        assert a["anchor_isolation"]["scope"] == "diagnostic_calculation"
        assert a["anchor_isolation"]["diagnostic_only"] is True
        # Q1/Q2 仍不得真实计算
        if a["quality_grade"]["grade"] in ("Q1", "Q2"):
            assert a["return_calculation"]["return_count"] == 0


def test_anchor_isolation_no_violation_in_matrix(matrix):
    s = matrix["summary"]
    assert s["anchor_isolation_all_clean"] is True
    assert s["anchor_violations_total"] == 0
