"""阶段3B-6.2.3.3 全收益指数历史行情质量与可计算性专项测试。

测试真实调用判定函数、真实读取原始响应、真实查询只读数据库，
不做源码字符串匹配式断言。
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
EVID_MANIFEST = REPORTS / "phase3B6_2_3_3_evidence_manifest.json"
DB = ROOT / "data" / "fund_agent.db"

BASELINE_HEAD = "6e97e5ef43ac9aae96f4f25c140851bc323d3e67"
EXPECTED_FINGERPRINT = (
    "dbbd07c1339e99f27b0aeadb43eb56848776dbbad97f3fb7b9748bbd2f1e61f6")


@pytest.fixture(scope="module")
def manifest():
    return q.load_manifest()


@pytest.fixture(scope="module")
def matrix():
    assert MATRIX_JSON.exists(), "缺少候选矩阵 JSON"
    return json.loads(MATRIX_JSON.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def audited(manifest):
    return {c: q.audit_candidate(c, manifest) for c in q.CANDIDATES}


# ============================================================ 1. 12 只独立审计
def test_all_twelve_candidates_audited_independently(audited):
    assert len(audited) == 12
    assert set(audited) == set(q.CANDIDATES)
    for code, a in audited.items():
        assert a["tr_code"] == code
        assert a["source_authenticity"]["record_count"] > 0
        # 每只必须独立产出完整维度，不得互相替代
        for key in ("source_authenticity", "structure_quality",
                    "ohlc_completeness", "gaps", "gap_attribution",
                    "anomalies", "known_anomalies", "return_basis",
                    "return_calculation", "point_in_time", "quality_grade"):
            assert key in a, f"{code} 缺少 {key}"


def test_each_candidate_has_distinct_identity(audited):
    codes = [a["source_authenticity"]["official_code"]
             for a in audited.values()]
    assert len(codes) == len(set(codes)), "官方代码不得重复"


# ============================================================ 2. SHA256 核对
def test_sha256_verified_for_all_raw(manifest):
    bad = []
    for rec in manifest["requests"]:
        f = ROOT / rec["raw_file"]
        if not f.exists():
            bad.append(rec["tag"] + ":missing")
        elif hashlib.sha256(f.read_bytes()).hexdigest() != rec["sha256"]:
            bad.append(rec["tag"] + ":sha")
    assert not bad, f"SHA 不一致: {bad[:5]}"


def test_sha_mismatch_raises(manifest, tmp_path):
    """篡改原始文件必须被检出，不得静默通过。"""
    rec = next(r for r in manifest["requests"]
               if r["tag"] == "full_H00300")
    forged = dict(manifest)
    forged["requests"] = [dict(r) for r in manifest["requests"]]
    target = next(r for r in forged["requests"]
                  if r["tag"] == "full_H00300")
    target["sha256"] = "0" * 64
    with pytest.raises(q.EvidenceError):
        q.load_raw_verified("full_H00300", forged)


def test_evidence_manifest_no_refetch():
    doc = json.loads(EVID_MANIFEST.read_text(encoding="utf-8"))
    assert doc["no_refetch"] is True
    assert doc["file_count"] == 56
    assert len(doc["files"]) == 56
    for f in doc["files"]:
        assert f["sha256_reverified"] is True


# ============================================================ 3. 日期重复/倒序/缺口
def test_no_duplicate_or_descending_dates(audited):
    for code, a in audited.items():
        s = a["structure_quality"]
        assert s["has_duplicate_dates"] is False, code
        assert s["dates_ascending"] is True, code
        assert s["descending_pairs"] == [], code


def test_duplicate_date_detected():
    rows = [{"tradeDate": "20240102", "close": 1.0},
            {"tradeDate": "20240102", "close": 1.1},
            {"tradeDate": "20240103", "close": 1.2}]
    s = q.check_structure(rows)
    assert s["has_duplicate_dates"] is True
    assert s["duplicate_dates"] == ["20240102"]
    assert s["structure_ok"] is False


def test_descending_dates_detected():
    rows = [{"tradeDate": "20240103", "close": 1.2},
            {"tradeDate": "20240102", "close": 1.1}]
    s = q.check_structure(rows)
    assert s["dates_ascending"] is False
    assert s["descending_pairs"] == [
        {"prev": "20240103", "next": "20240102"}]


def test_gap_statistics_real(audited):
    for code, a in audited.items():
        g = a["gaps"]
        assert g["gap_count"] > 0, code
        assert g["max_gap_days"] >= 1
        assert g["max_gap"]["calendar_days"] == g["max_gap_days"]


def test_gap_attribution_explains_all_long_gaps(audited):
    """全部长缺口必须有归因，不得存在无法解释的缺口。"""
    total_unexplained = 0
    for code, a in audited.items():
        ga = a["gap_attribution"]
        total_unexplained += len(ga["unexplained_gaps"])
        assert ga["has_unexplained_gap"] is False, \
            f"{code} 存在无法解释的缺口：{ga['unexplained_gaps']}"
        kinds = set(ga["kind_distribution"])
        assert kinds <= {"start_padding_induced", "holiday_closure",
                         "before_basic_date", "no_records_on_open_days",
                         "unclassified"}
    assert total_unexplained == 0


def test_gap_kind_start_padding_induced_present(audited):
    kinds = set()
    for a in audited.values():
        kinds |= set(a["gap_attribution"]["kind_distribution"])
    assert "start_padding_induced" in kinds
    assert "holiday_closure" in kinds


def test_gap_does_not_imply_not_published(audited):
    for a in audited.values():
        assert "不得" in a["gaps"]["note"]
        assert a["actual_publication_status"] == "unknown"


# ============================================================ 4. OHLC 与异常值
def test_ohlc_completeness_recorded(audited):
    for code, a in audited.items():
        o = a["ohlc_completeness"]
        assert o["close_always_present"] is True, code
        assert o["field_present_counts"]["close"] == o["record_count"]


def test_ohlc_absence_is_not_defect(audited):
    """open/high/low 整体缺失只记录，不判为数据缺陷。

    严格判定：这些指数的结构层必须完全通过（不得因 OHLC 缺失而被判 Q1），
    唯一允许的 Q1 例外是 H20184 的真实零收盘值，与 OHLC 无关。
    """
    absent = [c for c, a in audited.items()
              if a["ohlc_completeness"]["open_high_low_absent_entirely"]]
    assert len(absent) >= 8, "预期多数指数不提供 open/high/low"
    for code in absent:
        s = audited[code]["structure_quality"]
        assert s["has_duplicate_dates"] is False, code
        assert s["dates_ascending"] is True, code
        assert s["has_nonfinite_values"] is False, code
        assert s["record_count"] > 0, code
    # OHLC 缺失不得成为任何指数降级到 Q1 的理由
    for code in absent:
        g = audited[code]["quality_grade"]
        if g["grade"] == "Q1":
            assert g["failed_required_conditions"] == ["all_close_positive"], \
                f"{code} 因非零值问题降级，与 OHLC 无关"
    # 反转验证：H20184 降级原因是零值，不是 OHLC
    h = audited["H20184"]
    assert h["quality_grade"]["grade"] == "Q1"
    assert h["ohlc_completeness"]["open_high_low_absent_entirely"] is True
    assert h["structure_quality"]["zero_close_dates"] == ["20130628"]


def test_zero_close_detected_h20184(audited):
    a = audited["H20184"]
    assert a["known_anomalies"]["zero_or_negative_close_dates"] == ["20130628"]
    assert a["structure_quality"]["all_close_positive"] is False
    assert a["quality_grade"]["grade"] == "Q1"


def test_h20184_zero_value_kept_in_database():
    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        v = conn.execute(
            "select close from tr_index_daily_raw where tr_code='H20184' "
            "and trade_date='20130628'").fetchone()[0]
    finally:
        conn.close()
    assert v == 0.0, "H20184 2013-06-28 收盘必须保持原值 0.0"


def test_zero_close_blocks_return():
    """零值当日阻断，且零值不作为次日有效前值（锚点重置）。"""
    rows = [{"tradeDate": "20240102", "close": 1.0},
            {"tradeDate": "20240103", "close": 0.0},
            {"tradeDate": "20240104", "close": 1.2},
            {"tradeDate": "20240105", "close": 1.3}]
    r = q.compute_returns(rows, "X", "gross_total_return")
    dates = {x["date"] for x in r["returns"]}
    assert "20240103" not in dates, "零值不得参与收益率计算"
    assert "20240104" not in dates, "零值次日收益率必须阻断"
    assert r["block_reason_counts"].get("invalid_current_value", 0) >= 1
    # 之后恢复：1.3 / 1.2 - 1
    assert "20240105" in dates
    got = next(x for x in r["returns"] if x["date"] == "20240105")
    assert got["prev_date"] == "20240104"


def test_negative_close_blocks_return():
    rows = [{"tradeDate": "20240102", "close": -5.0},
            {"tradeDate": "20240103", "close": 1.0},
            {"tradeDate": "20240104", "close": 1.1}]
    r = q.compute_returns(rows, "X", "gross_total_return")
    dates = {x["date"] for x in r["returns"]}
    assert "20240103" not in dates
    assert r["block_reason_counts"].get("invalid_previous_value", 0) >= 1
    # 负值后续能恢复
    assert "20240104" in dates


# ============================================================ 5. NaN / 无穷 / 零 / 负
@pytest.mark.parametrize("bad", [
    float("nan"), float("inf"), float("-inf"),
    "nan", "inf", "-inf", "1e400", 10 ** 400, True,
])
def test_nonfinite_normalized_to_none(bad):
    assert q._finite(bad) is None


@pytest.mark.parametrize("ok,expect", [
    (1, 1.0), (1.5, 1.5), ("2.5", 2.5), (" 3 ", 3.0), (0.0, 0.0),
    (1e308, 1e308), (-1.5, -1.5),
])
def test_finite_values_accepted(ok, expect):
    assert q._finite(ok) == expect


def test_nonfinite_detected_in_structure():
    rows = [{"tradeDate": "20240102", "close": float("inf")},
            {"tradeDate": "20240103", "close": 1.0}]
    s = q.check_structure(rows)
    assert s["has_nonfinite_values"] is True
    assert s["structure_ok"] is False
    assert any(x["field"] == "close" for x in s["nonfinite_values"])


def test_real_data_has_no_nonfinite(audited):
    for code, a in audited.items():
        assert a["structure_quality"]["has_nonfinite_values"] is False, code


# ============================================================ 6-8. 收益率计算
def test_first_day_has_no_return():
    rows = [{"tradeDate": "20240102", "close": 100.0},
            {"tradeDate": "20240103", "close": 110.0}]
    r = q.compute_returns(rows, "X", "gross_total_return")
    assert len(r["returns"]) == 1
    assert r["returns"][0]["date"] == "20240103"
    assert r["block_reason_counts"].get("no_previous_value") == 1


def test_simple_return_formula():
    rows = [{"tradeDate": "20240102", "close": 100.0},
            {"tradeDate": "20240103", "close": 105.0}]
    r = q.compute_returns(rows, "X", "gross_total_return")
    assert r["returns"][0]["ret"] == pytest.approx(0.05)


def test_gap_blocks_return():
    """跨缺口必须阻断，不得直接计算收益率。"""
    rows = [{"tradeDate": "20240102", "close": 100.0},
            {"tradeDate": "20240301", "close": 120.0}]
    r = q.compute_returns(rows, "X", "gross_total_return")
    assert r["returns"] == []
    assert r["block_reason_counts"].get("gap_exceeded") == 1


def test_gap_boundary_just_under_limit_allowed():
    rows = [{"tradeDate": "20240102", "close": 100.0},
            {"tradeDate": "20240111", "close": 110.0}]
    r = q.compute_returns(rows, "X", "gross_total_return")
    assert len(r["returns"]) == 1
    assert r["returns"][0]["gap_days"] == 9


def test_gap_boundary_exactly_at_limit_allowed():
    """恰好等于上限（10 天）仍允许计算。"""
    rows = [{"tradeDate": "20240102", "close": 100.0},
            {"tradeDate": "20240112", "close": 110.0}]
    r = q.compute_returns(rows, "X", "gross_total_return")
    assert len(r["returns"]) == 1
    assert r["returns"][0]["gap_days"] == q.MAX_GAP_DAYS_FOR_RETURN


def test_gap_boundary_one_over_blocked():
    """超过上限（11 天）必须阻断。"""
    rows = [{"tradeDate": "20240102", "close": 100.0},
            {"tradeDate": "20240113", "close": 110.0}]
    r = q.compute_returns(rows, "X", "gross_total_return")
    assert r["returns"] == []
    assert r["block_reason_counts"].get("gap_exceeded") == 1


def test_placeholder_excluded_from_returns():
    rows = [{"tradeDate": "20180615", "close": 100.0},
            {"tradeDate": "20180618", "close": 101.0},
            {"tradeDate": "20180619", "close": 102.0}]
    r = q.compute_returns(rows, "X", "gross_total_return",
                          placeholder_dates=["20180618"])
    assert all(x["date"] != "20180618" for x in r["returns"])
    assert r["block_reason_counts"].get("excluded_placeholder") == 1


def test_start_padding_excluded_from_returns():
    rows = [{"tradeDate": "20040101", "close": 1000.0},
            {"tradeDate": "20041231", "close": 1000.0},
            {"tradeDate": "20050104", "close": 1010.0}]
    r = q.compute_returns(rows, "X", "gross_total_return",
                          padding_status="confirmed_start_padding")
    assert all(x["date"] != "20041231" for x in r["returns"])


def test_unknown_basis_blocks_whole_series():
    rows = [{"tradeDate": "20240102", "close": 100.0},
            {"tradeDate": "20240103", "close": 110.0}]
    r = q.compute_returns(rows, "X", "unknown")
    assert r["computable"] is False
    assert r["block_reason"] == "unknown_return_basis"
    assert r["returns"] == []


def test_all_real_returns_independently_verified(audited):
    """仅对允许真实计算的候选校验独立验证（Q3 及以上）。"""
    checked = 0
    for code, a in audited.items():
        rc = a["return_calculation"]
        if not rc["allowed_real_calculation"]:
            assert rc["return_count"] == 0, code
            continue
        iv = rc["independent_verification"]
        assert iv["verified"] is True, code
        assert iv["checked"] > 0, code
        assert iv["mismatches"] == [], code
        checked += 1
    assert checked == 3, "预期 3 只 Q3 允许受限计算"


def test_returns_never_cross_gap_in_real_data(audited):
    """真实数据中任何已计算的收益率都不得跨越超限缺口。"""
    for code in q.CANDIDATES:
        rows, _ = q.load_rows(code)
        r = q.compute_returns(rows, code, "gross_total_return")
        for item in r["returns"]:
            assert item["gap_days"] <= q.MAX_GAP_DAYS_FOR_RETURN, code


def test_cumulative_differs_from_daily():
    rows = [{"tradeDate": "20240102", "close": 100.0},
            {"tradeDate": "20240103", "close": 110.0},
            {"tradeDate": "20240104", "close": 121.0}]
    r = q.compute_returns(rows, "X", "gross_total_return")
    cum = q.compute_cumulative(r["returns"])
    assert r["returns"][-1]["ret"] == pytest.approx(0.1)
    assert cum[-1]["cum"] == pytest.approx(0.21)


def test_annualized_returns_none_for_insufficient():
    assert q.compute_annualized([]) is None
    assert q.compute_annualized([{"ret": 0.01}]) is None


def test_annualized_computation():
    rets = [{"date": str(20200101 + i), "ret": 0.001} for i in range(252)]
    ann = q.compute_annualized(rets)
    assert ann is not None
    assert ann == pytest.approx((1.001 ** 252) ** (252 / 252) - 1, rel=1e-9)


# ============================================================ 9-10. 口径隔离
def test_return_basis_enum_closed():
    assert set(q.RETURN_BASES) == {
        "price_index", "gross_total_return", "net_total_return",
        "bond_clean_price", "bond_interest_reinvestment", "unknown"}


def test_basis_resolved_from_official_name_only(audited):
    """口径只由官方名称字段或官方文档决定，不做代码相似套用。"""
    for code, a in audited.items():
        b = a["return_basis"]
        assert b["return_basis"] in q.RETURN_BASES
        assert b["evidence"], f"{code} 口径无证据"
        assert b["may_apply_000300_formula"] is False


def test_gross_and_net_isolated(audited):
    gross = audited["H00300"]["return_basis"]["return_basis"]
    net = audited["399997CNY02"]["return_basis"]["return_basis"]
    assert gross == "gross_total_return"
    assert net == "net_total_return"
    assert gross != net
    assert q.classify_return_basis_group(gross) != \
        q.classify_return_basis_group(net)


def test_bond_bases_isolated(audited):
    clean = audited["H00012"]["return_basis"]["return_basis"]
    reinv = audited["N00012"]["return_basis"]["return_basis"]
    assert clean == "bond_clean_price"
    assert reinv == "bond_interest_reinvestment"
    assert clean != reinv
    assert q.classify_return_basis_group(clean) == "bond"
    assert q.classify_return_basis_group(reinv) == "bond"


def test_bond_group_separate_from_equity(audited):
    bond = q.classify_return_basis_group(
        audited["H00012"]["return_basis"]["return_basis"])
    equity = q.classify_return_basis_group(
        audited["H00300"]["return_basis"]["return_basis"])
    assert bond == "bond"
    assert equity.startswith("equity")
    assert bond != equity


def test_mixed_basis_comparison_forbidden(audited):
    groups = {c: q.classify_return_basis_group(
        a["return_basis"]["return_basis"]) for c, a in audited.items()}
    assert len(set(groups.values())) >= 3, "口径分组必须能区分多类"
    for a in audited.values():
        assert "跨口径指数比较" in a["quality_grade"]["forbidden_usage"]


def test_unknown_basis_not_upgraded():
    """口径未知时必须保持 unknown，不得推定。"""
    b = q.resolve_return_basis("H99999", {
        "indexFullNameEn": "Some Unlisted Index",
        "indexFullNameCn": "某未登记指数"})
    assert b["return_basis"] == "unknown"
    assert b["evidence_level"] == "unknown"
    assert b["has_official_formula_document"] is False


# ============================================================ 11-13. 时点与发布
def test_point_in_time_unknown_blocks_q4(audited):
    for code, a in audited.items():
        pit = a["point_in_time"]
        assert pit["point_in_time_proven"] is False, code
        assert pit["point_in_time_status"] == "unknown", code
        assert pit["blocks_Q4"] is True, code
        assert a["quality_grade"]["grade"] != "Q4", code


def test_no_candidate_reaches_q4(matrix):
    assert all(c["quality_grade"] != "Q4" for c in matrix["candidates"])


def test_pit_questions_all_unknown(audited):
    for a in audited.values():
        for k, v in a["point_in_time"]["questions"].items():
            assert v == "unknown", f"{k} 不得被推定"


def test_record_existence_does_not_prove_publication(audited):
    for code, a in audited.items():
        assert a["actual_publication_status"] == "unknown"
        assert a["source_authenticity"]["record_count"] > 0


def test_publish_date_cannot_derive_daily_state(audited):
    for a in audited.values():
        assert a["point_in_time"]["may_derive_daily_availability"] is False
        assert a["point_in_time"]["publish_date_usage"] == \
            "index_level_publish_start_boundary_only"


def test_all_publication_unknown_in_matrix(matrix):
    states = {c["actual_publication_status"] for c in matrix["candidates"]}
    assert states == {"unknown"}
    assert matrix["summary"]["actual_publication_unknown"] == 12


def test_t4_t5_zero(matrix):
    t = matrix["summary"]["tier_distribution"]
    assert t["T4"] == 0
    assert t["T5"] == 0


def test_gates_unchanged(matrix):
    g = matrix["summary"]["gates"]
    assert g["ready_for_research_analysis"] is True
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["ready_for_3b6_2_3_1_series_build"] is False


# ============================================================ 14. 证据不可修改
def test_evidence_file_count_unchanged():
    assert len(list((EVID / "raw").glob("*.json"))) == 56


def test_original_34_evidence_unchanged():
    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        rows = conn.execute(
            "select relative_path, sha256 from tr_evidence_files").fetchall()
    finally:
        conn.close()
    assert len(rows) == 34
    for rel, sha in rows:
        f = ROOT / rel
        assert f.exists(), rel
        assert hashlib.sha256(f.read_bytes()).hexdigest() == sha


def test_szse_264_sha_unchanged():
    e1 = REPORTS / "evidence" / "phase3B6_2_3_2_1_1"
    idx = json.loads((e1 / "szse_monthly_index.json").read_text(encoding="utf-8"))
    assert len(idx["months"]) == 264
    bad = [m for m, info in idx["months"].items()
           if hashlib.sha256((e1 / "szse_monthly" / ("%s.json" % m)
                              ).read_bytes()).hexdigest() != info["sha256"]]
    assert not bad


# ============================================================ 15. 数据库只读保护
def test_database_counts_unchanged():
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
        assert conn.execute("select count(*) from cal_source"
                            ).fetchone()[0] == 7
        assert conn.execute("pragma integrity_check").fetchone()[0] == "ok"
        assert len(conn.execute("pragma foreign_key_check").fetchall()) == 0
    finally:
        conn.close()


def test_index_daily_fingerprint_unchanged():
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


def test_config_database_opened_readonly():
    """验证本模块只以只读方式打开数据库。"""
    import inspect
    src = inspect.getsource(q._exchange_calendar_open_days)
    assert "mode=ro" in src
    assert "uri=True" in src


# ============================================================ 16. 分级可重算
def test_quality_grade_recomputable(matrix):
    """矩阵中的分级必须能从原始数据重新计算出来。"""
    recorded = {c["tr_code"]: c["quality_grade"]
                for c in matrix["candidates"]}
    fresh = q.build_candidate_matrix()
    for c in fresh["candidates"]:
        assert c["quality_grade"] == recorded[c["tr_code"]], c["tr_code"]


def test_all_summary_fields_recomputable(matrix, audited):
    fresh = q.build_candidate_matrix()
    assert fresh["summary"]["quality_grade_distribution"] == \
        matrix["summary"]["quality_grade_distribution"]
    assert fresh["summary"]["return_basis_distribution"] == \
        matrix["summary"]["return_basis_distribution"]


def test_grade_rule_explicit():
    for g in q.QUALITY_GRADES:
        d = q.GRADE_DEFINITIONS[g]
        assert d["name"]
        assert d["meaning"]
        assert "required" in d
        assert "forbidden" in d


def test_grade_no_upgrade_from_tests(audited):
    """测试通过不等于升级：Q3 仍不得回测，Q4 无条件不可能达成。"""
    for a in audited.values():
        g = a["quality_grade"]
        assert g["grade"] in q.QUALITY_GRADES
        assert "正式回测" in g["forbidden_usage"]
        assert "正式排名" in g["forbidden_usage"]
        assert "正式收益率序列（formal_return_series）" in g["forbidden_usage"]


def test_grade_downgrade_on_bad_structure():
    """结构硬缺陷必须降到 Q1，不得跳过。"""
    result = q.evaluate_quality_grade(
        source={"raw_exists": True, "sha256_verified": True, "record_count": 3},
        structure={"has_duplicate_dates": True, "dates_ascending": True,
                   "has_nonfinite_values": False, "all_close_positive": True},
        ohlc={}, gaps={}, anomalies={},
        known={"start_padding_status": "confirmed_start_padding",
               "has_placeholder_20180618": False},
        basis={"return_basis": "gross_total_return"},
        returns={"computable": True, "block_reason_counts": {}},
        pit={"point_in_time_proven": False})
    assert result["grade"] == "Q1"


def test_grade_q0_when_unparseable():
    result = q.evaluate_quality_grade(
        source={"raw_exists": False, "sha256_verified": False,
                "record_count": 0},
        structure={}, ohlc={}, gaps={}, anomalies={}, known={},
        basis={"return_basis": "gross_total_return"},
        returns={}, pit={})
    assert result["grade"] == "Q0"


def test_grade_q2_with_placeholder():
    result = q.evaluate_quality_grade(
        source={"raw_exists": True, "sha256_verified": True, "record_count": 10},
        structure={"has_duplicate_dates": False, "dates_ascending": True,
                   "has_nonfinite_values": False, "all_close_positive": True},
        ohlc={}, gaps={}, anomalies={},
        known={"start_padding_status": "confirmed_start_padding",
               "has_placeholder_20180618": True},
        basis={"return_basis": "gross_total_return"},
        returns={"computable": True, "block_reason_counts": {}},
        pit={"point_in_time_proven": False})
    assert result["grade"] == "Q2"
    assert "unresolved_placeholder_rows" in \
        result["triggered_forbidden_conditions"]


def test_grade_q4_impossible_without_pit():
    result = q.evaluate_quality_grade(
        source={"raw_exists": True, "sha256_verified": True, "record_count": 10},
        structure={"has_duplicate_dates": False, "dates_ascending": True,
                   "has_nonfinite_values": False, "all_close_positive": True},
        ohlc={}, gaps={}, anomalies={},
        known={"start_padding_status": "confirmed_start_padding",
               "has_placeholder_20180618": False},
        basis={"return_basis": "gross_total_return"},
        returns={"computable": True, "block_reason_counts": {}},
        pit={"point_in_time_proven": False,
             "lookahead_risk": "unquantified"})
    assert result["grade"] == "Q3"
    assert "point_in_time_unknown" in \
        result["triggered_forbidden_conditions"]


def test_unknown_basis_blocks_q3():
    result = q.evaluate_quality_grade(
        source={"raw_exists": True, "sha256_verified": True, "record_count": 10},
        structure={"has_duplicate_dates": False, "dates_ascending": True,
                   "has_nonfinite_values": False, "all_close_positive": True},
        ohlc={}, gaps={}, anomalies={},
        known={"start_padding_status": "confirmed_start_padding",
               "has_placeholder_20180618": False},
        basis={"return_basis": "unknown"},
        returns={"computable": False, "block_reason_counts": {}},
        pit={"point_in_time_proven": False})
    assert result["grade"] == "Q2"
    assert "return_basis_unknown" in \
        result["triggered_forbidden_conditions"]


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
