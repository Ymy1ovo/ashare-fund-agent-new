"""阶段3B-6.2.3.1.3 准入决策体系与证据缺口闭环专项测试。

**真实调用矩阵构建函数 + 真实读取 JSON + 真实数据库核验**。
"""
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

from scripts.build_3b6_2_3_1_3_matrix import (  # noqa: E402
    ADMISSION_TIERS, EVIDENCE_ITEMS, EVIDENCE_STATUS, compute_tier,
    evidence_status_for, load_audit, load_methodology)

REPORTS = ROOT / "reports"
EVID = REPORTS / "evidence" / "phase3B6_2_3_1_3"
MATRIX = REPORTS / "phase3B6_2_3_1_3_candidate_matrix.json"
AUDIT_12 = REPORTS / "phase3B6_2_3_1_2_audit.json"

EXPECTED_CODES = {
    "399997CNY02", "H00012", "H00016", "H00300", "H00905", "H00906",
    "H00922", "H00942", "H20184", "H20539", "H20930", "N00012",
}
TASK_BASELINE = "40462a37a29cf4d3c6fcb2fd1a10a09f96fa32e1"
EXPECTED_FP = (
    "dbbd07c1339e99f27b0aeadb43eb56848776dbbad97f3fb7b9748bbd2f1e61f6")


@pytest.fixture(scope="module")
def matrix() -> dict:
    assert MATRIX.exists()
    return json.loads(MATRIX.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def audit12() -> dict:
    return json.loads(AUDIT_12.read_text(encoding="utf-8"))


def _c(matrix, code) -> dict:
    return next(c for c in matrix["candidates"] if c["tr_code"] == code)


# ============================================================ 1. 完整性
def test_twelve_candidates_complete(matrix):
    """1. 12 个候选均有独立完整决策记录。"""
    assert len(matrix["candidates"]) == 12
    assert {c["tr_code"] for c in matrix["candidates"]} == EXPECTED_CODES


def test_every_candidate_has_all_fields(matrix):
    required = [
        "tr_code", "official_full_name", "market_group", "return_basis",
        "current_grade", "current_continuity", "historical_start_status",
        "point_in_time_status", "data_quality_status",
        "suspected_synthetic_count", "suspected_market_closed_count",
        "allowed_uses", "forbidden_uses", "admission_tier",
        "evidence", "evidence_gap_plan", "formal_admission_blockers",
    ]
    for c in matrix["candidates"]:
        for f in required:
            assert f in c, f"{c['tr_code']} 缺字段 {f}"


def test_every_candidate_has_10_evidence_items(matrix):
    """每候选必须覆盖全部 10 项证据。"""
    for c in matrix["candidates"]:
        assert set(c["evidence"]) == set(EVIDENCE_ITEMS), c["tr_code"]
        for k, v in c["evidence"].items():
            assert v["status"] in EVIDENCE_STATUS, f"{c['tr_code']}.{k}"


def test_every_candidate_has_gap_plan(matrix):
    """每个缺口都有渠道、难度、可执行性。"""
    for c in matrix["candidates"]:
        assert c["evidence_gap_plan"], c["tr_code"]
        for p in c["evidence_gap_plan"]:
            assert p["evidence_item"] in EVIDENCE_ITEMS
            assert p["current_status"] in EVIDENCE_STATUS
            assert p["channel"], f"{c['tr_code']}.{p['evidence_item']} 缺渠道"
            assert p["difficulty"]
            assert isinstance(p["actionable"], bool)


# ============================================================ 2. 层级规则
def test_five_tiers_defined():
    """准入体系必须完整定义（T0 阻断 + T1–T5 五级）。"""
    assert set(ADMISSION_TIERS) == {
        "T0_unqualified", "T1_raw_archived", "T2_quality_verified",
        "T3_proxy_research", "T4_formal_research_series",
        "T5_backtest_admitted"}
    for k, v in ADMISSION_TIERS.items():
        assert v["name"] and v["requires"] is not None
        assert v["allows"] is not None and v["forbids"] is not None


def test_no_t4_no_t5(matrix):
    """当前无候选达到 T4 或 T5。"""
    tiers = matrix["summary"]["tier_distribution"]
    assert tiers.get("T4_formal_research_series", 0) == 0
    assert tiers.get("T5_backtest_admitted", 0) == 0
    for c in matrix["candidates"]:
        assert c["admission_tier"]["current_tier"] not in (
            "T4_formal_research_series", "T5_backtest_admitted")


def test_h20184_stuck_at_t1(matrix):
    """H20184 因致命质量止步 T1。"""
    c = _c(matrix, "H20184")
    assert c["data_quality_status"] == "has_fatal"
    assert c["fatal_issue_count"] >= 1
    assert c["admission_tier"]["current_tier"] == "T1_raw_archived"


def test_h20184_not_any_revenue_source(matrix):
    """H20184 不得作为任何收益来源。"""
    c = _c(matrix, "H20184")
    assert any("收益" in f for f in c["forbidden_uses"])


def test_t1_tier_forbids_returns():
    """T1 明确禁止任何收益计算与回测。"""
    t1 = ADMISSION_TIERS["T1_raw_archived"]
    assert any("收益" in x for x in t1["forbids"])
    assert any("回测" in x for x in t1["forbids"])


# ============================================================ 3. 关键条件
def test_all_historical_start_unknown(matrix):
    """真实历史起点 12/12 unknown，不得升级。"""
    for c in matrix["candidates"]:
        assert c["historical_start_status"] == "unknown", c["tr_code"]


def test_all_point_in_time_unknown(matrix):
    """历史时点可用性 12/12 unknown。"""
    for c in matrix["candidates"]:
        assert c["point_in_time_status"] == "unknown", c["tr_code"]


def test_no_official_calendar(matrix):
    """官方交易日历 0/12。"""
    for c in matrix["candidates"]:
        assert c["calendar_is_official"] is False


def test_proxy_not_upgraded_to_official(matrix):
    """代理日历不得升级为官方。"""
    for c in matrix["candidates"]:
        if c["current_continuity"] == "verified_against_proxy_calendar":
            assert c["calendar_is_official"] is False
            assert c["admission_tier"]["current_tier"] != \
                "T4_formal_research_series"


def test_t4_requires_all_three():
    """T4 必须三项关键条件全满足（真实调用 compute_tier）。"""
    base = {
        "tr_code": "TEST", "official_full_name": "测试指数",
        "row_count": 100, "return_basis": "gross_total_return",
        "price_index_code": "000300", "market_group": "stock",
        "row_quality_distribution": {},
        "grading": {"final_grade": "B"},
        "calendar": {"continuity_status":
                     "verified_against_proxy_calendar",
                     "calendar_is_official": False},
        "historical_start": {"historical_start_status": "unknown"},
        "point_in_time": {"historical_point_in_time_status": "unknown"},
        "row_quality": {"fatal_issue_count": 0,
                        "data_quality_status": "pass"},
    }
    t = compute_tier(base, {})
    assert t["current_tier"] == "T3_proxy_research", \
        f"实际 {t['current_tier']}，checks={t['tier_checks']}"

    # 补齐三项 → T4
    full = {
        **base,
        "calendar": {"continuity_status": "verified_official_calendar",
                     "calendar_is_official": True},
        "historical_start": {"historical_start_status": "confirmed"},
        "point_in_time": {"historical_point_in_time_status": "verified"},
    }
    assert compute_tier(full, {})["current_tier"] == \
        "T4_formal_research_series"

    # 缺任一项 → 不得 T4
    for k, v in (("calendar", {"continuity_status":
                               "verified_against_proxy_calendar",
                               "calendar_is_official": False}),
                 ("historical_start", {"historical_start_status": "unknown"}),
                 ("point_in_time",
                  {"historical_point_in_time_status": "unknown"})):
        broken = {**full, k: v}
        assert compute_tier(broken, {})["current_tier"] != \
            "T4_formal_research_series", k


def test_fatal_quality_blocks_t2():
    """致命质量 → 不得进入 T2 以上。"""
    base = {
        "tr_code": "T", "official_full_name": "x", "row_count": 10,
        "return_basis": "gross_total_return", "price_index_code": "000300",
        "market_group": "stock", "row_quality_distribution": {},
        "grading": {"final_grade": "D"},
        "calendar": {"continuity_status": "unknown",
                     "calendar_is_official": False},
        "historical_start": {"historical_start_status": "unknown"},
        "point_in_time": {"historical_point_in_time_status": "unknown"},
        "row_quality": {"fatal_issue_count": 1,
                        "data_quality_status": "has_fatal"},
    }
    assert compute_tier(base, {})["current_tier"] == "T1_raw_archived"


# ============================================================ 4. 市场隔离
def test_market_groups_separated(matrix):
    """A股/债券/港股必须分开处理。"""
    groups = {}
    for c in matrix["candidates"]:
        groups.setdefault(c["market_group"], []).append(c["tr_code"])
    assert set(groups) == {"stock", "bond", "hk"}
    assert len(groups["stock"]) == 9
    assert set(groups["bond"]) == {"H00012", "N00012"}
    assert groups["hk"] == ["H20930"]


def test_bond_hk_calendar_unknown(matrix):
    """债券/港股日历必须 unknown。"""
    for c in matrix["candidates"]:
        if c["market_group"] in ("bond", "hk"):
            assert c["current_continuity"] == "unknown", c["tr_code"]


def test_bond_hk_calendar_gap_actionable(matrix):
    """债券/港股日历缺口应标记为可执行（需浏览器自动化）。"""
    for code in ("H00012", "N00012", "H20930"):
        c = _c(matrix, code)
        plan = [p for p in c["evidence_gap_plan"]
                if p["evidence_item"] == "official_trading_calendar"]
        assert plan
        assert plan[0]["actionable"] is True
        assert "不得用 A 股日历替代" in plan[0]["note"]


def test_bond_basis_not_stock_total_return(matrix):
    """债券口径不得混为股票全收益。"""
    for code in ("H00012", "N00012"):
        c = _c(matrix, code)
        assert c["return_basis"] in ("bond_clean_price",
                                     "bond_interest_reinvestment")


# ============================================================ 5. 缺口分类
def test_gap_classification(matrix):
    """缺口必须区分可执行与阻断。"""
    for c in matrix["candidates"]:
        total = len(c["evidence_gap_plan"])
        assert c["actionable_gap_count"] + c["blocking_gap_count"] == total


def test_persistent_gaps_marked_blocking(matrix):
    """长期阻断缺口必须标为不可执行。"""
    for c in matrix["candidates"]:
        for p in c["evidence_gap_plan"]:
            if p["evidence_item"] in ("point_in_time_publication",
                                      "official_history_start_date"):
                assert p["actionable"] is False, \
                    f"{c['tr_code']}.{p['evidence_item']} 不应标可执行"


def test_engineering_gaps_actionable(matrix):
    """工程可解决缺口应标为可执行。"""
    for c in matrix["candidates"]:
        for p in c["evidence_gap_plan"]:
            if p["evidence_item"] == "source_stability_reproducible":
                assert p["actionable"] is True


# ============================================================ 6. 证据状态
def test_no_evidence_fully_verified(matrix):
    """10 项证据中没有任何一项达到 verified。"""
    for c in matrix["candidates"]:
        for k, v in c["evidence"].items():
            assert v["status"] != "verified", \
                f"{c['tr_code']}.{k} 不应为 verified"


def test_methodology_evidence_recorded(matrix):
    """已取得的 7 份 PDF 必须记录 URL 与 SHA256。"""
    n = 0
    for c in matrix["candidates"]:
        ev = c["evidence"]["official_methodology"]
        if ev["status"] == "partially_verified":
            assert ev["file"] and ev["source"] and ev["sha256"]
            assert len(ev["sha256"]) == 64
            n += 1
    assert n == 7, f"应为 7 份，实际 {n}"


def test_methodology_pdf_files_exist(matrix):
    """PDF 文件必须真实存在且 SHA256 一致。"""
    for c in matrix["candidates"]:
        ev = c["evidence"]["official_methodology"]
        if ev["status"] != "partially_verified":
            continue
        f = ROOT / ev["file"]
        assert f.exists(), ev["file"]
        assert hashlib.sha256(f.read_bytes()).hexdigest() == ev["sha256"]


def test_unavailable_not_claimed_absent(matrix):
    """未找到不得写成官方不存在。"""
    for c in matrix["candidates"]:
        ev = c["evidence"]["official_methodology"]
        if ev["status"] == "unavailable":
            assert "不能推断为官方不存在" in ev["note"]


# ============================================================ 7. 数据保护
def test_audit12_unchanged(audit12):
    """上一阶段审计结论必须不变。"""
    assert audit12["summary"]["grade_distribution"] == \
        {"B": 1, "C": 10, "D": 1}
    assert audit12["summary"]["continuity_distribution"] == {
        "verified_against_proxy_calendar": 1,
        "has_unresolved_suspicion": 8, "unknown": 3}


def test_matrix_matches_audit12(matrix, audit12):
    """矩阵等级/连续性与审计 JSON 完全一致。"""
    a = {c["tr_code"]: (c["grading"]["final_grade"],
                        c["calendar"]["continuity_status"])
         for c in audit12["candidates"]}
    m = {c["tr_code"]: (c["current_grade"], c["current_continuity"])
         for c in matrix["candidates"]}
    assert a == m


def test_gates_unchanged(matrix):
    """门禁必须保持不变。"""
    g = matrix["summary"]["gates"]
    assert g["ready_for_research_analysis"] is True
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["ready_for_3b6_2_3_1_series_build"] is False
    assert matrix["summary"]["formal_admitted"] == 0
    assert matrix["summary"]["backtest_admitted"] == 0


def test_database_protected():
    """原始数据必须未变。"""
    c = sqlite3.connect('file:D:/ymy/jj-agent/data/fund_agent.db?mode=ro',
                        uri=True)
    try:
        assert c.execute(
            "select count(*) from tr_index_daily_raw").fetchone()[0] == 55942
        assert c.execute(
            "select count(*) from index_daily").fetchone()[0] == 50603
        assert c.execute("pragma integrity_check").fetchone()[0] == "ok"
        assert len(c.execute("pragma foreign_key_check").fetchall()) == 0
        r = c.execute("select close from tr_index_daily_raw "
                      "where tr_code='H20184' and trade_date='20130628'"
                      ).fetchone()
        assert r[0] == 0.0
    finally:
        c.close()


def test_baseline_recorded(matrix):
    assert matrix["baseline_head"] == TASK_BASELINE


def test_self_check_all_pass(matrix):
    for k, v in matrix["_self_check"].items():
        assert v is True, f"自校验失败：{k}"


def test_manifest_complete():
    """manifest 必须覆盖除自身外的全部证据文件。"""
    m = json.loads((EVID / "manifest.json").read_text(encoding="utf-8"))
    assert m["file_count"] == len(m["files"])
    assert "manifest.json" not in m["files"], "manifest 不应包含自身"
    for name, info in m["files"].items():
        f = EVID / name
        assert f.exists(), name
        assert hashlib.sha256(f.read_bytes()).hexdigest() == info["sha256"]


# ============================================================ 8. T0/T1 判定
def _mk(**over):
    """构造 compute_tier 所需最小候选。"""
    base = {
        "tr_code": "T", "official_full_name": "测试指数", "row_count": 100,
        "return_basis": "gross_total_return", "price_index_code": "000300",
        "market_group": "stock", "row_quality_distribution": {},
        "grading": {"final_grade": "C"},
        "calendar": {"continuity_status": "unknown",
                     "calendar_is_official": False},
        "historical_start": {"historical_start_status": "unknown"},
        "point_in_time": {"historical_point_in_time_status": "unknown"},
        "row_quality": {"fatal_issue_count": 0,
                        "data_quality_status": "pass"},
    }
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            base[k] = {**base[k], **v}
        else:
            base[k] = v
    return base


def test_t0_when_no_official_identity():
    """13. 缺官方身份 → T0，不得默认 T1。"""
    r = compute_tier(_mk(official_full_name=""), {})
    assert r["current_tier"] == "T0_unqualified", r["current_tier"]
    assert any("官方身份" in b for b in r["tier_blockers"])


def test_t0_when_no_raw_rows():
    """14. 原始行数为 0 → T0。"""
    r = compute_tier(_mk(row_count=0), {})
    assert r["current_tier"] == "T0_unqualified"
    assert any("原始归档行" in b for b in r["tier_blockers"])


def test_t0_when_both_missing():
    """15. 两项同时缺失 → T0。"""
    r = compute_tier(_mk(official_full_name="", row_count=0), {})
    assert r["current_tier"] == "T0_unqualified"
    assert len(r["tier_blockers"]) >= 2


def test_t1_when_minimal_conditions_met():
    """16. 身份 + 原始行 → T1（正向）。"""
    r = compute_tier(_mk(return_basis="unknown",
                         row_quality={"fatal_issue_count": 1,
                                      "data_quality_status": "has_fatal"}),
                     {})
    assert r["current_tier"] == "T1_raw_archived", r["current_tier"]


def test_t2_above_t1_forward():
    """17. 满足 T2 条件时正常向上（正向）。

    `_mk()` 默认日历状态为 `unknown`（属显式状态），
    因此会继续升到 T3；这里验证**至少达到 T2**。
    """
    r = compute_tier(_mk(), {})
    assert r["current_tier"] in ("T2_quality_verified",
                                 "T3_proxy_research"), r["current_tier"]
    assert r["tier_checks"]["official_identity"] is True
    assert r["tier_checks"]["return_basis"] is True
    assert r["tier_checks"]["data_quality_pass"] is True


def test_t0_in_matrix_is_zero(matrix):
    """18. 当前 12 候选 T0 = 0。"""
    assert matrix["summary"]["tier_distribution"].get(
        "T0_unqualified", 0) == 0
    for c in matrix["candidates"]:
        assert c["admission_tier"]["tier_checks"]["official_identity"] is True
        assert c["admission_tier"]["tier_checks"]["raw_rows_archived"] is True


# ============================================================ 9. T5 判定
def _t4_cand(**t5over):
    """构造已达 T4 的候选，用于 T5 正向路径。"""
    base = _mk(
        calendar={"continuity_status": "verified_official_calendar",
                  "calendar_is_official": True},
        historical_start={"historical_start_status": "confirmed"},
        point_in_time={"historical_point_in_time_status": "verified"},
        t5_evidence={
            "no_lookahead_bias_verified": True,
            "point_in_time_data_available": True,
            "trading_day_alignment_evidenced": True,
            "anomaly_handling_rule_traceable": True,
            "processing_traceable_replayable": True,
        },
    )
    base["t5_evidence"].update(t5over)
    return base


def test_t5_full_path_forward():
    """19. 全部条件满足 → T5（正向，真实调用）。"""
    r = compute_tier(_t4_cand(), {})
    assert r["current_tier"] == "T5_backtest_admitted", \
        f"实际 {r['current_tier']}，t5_blockers={r['t5_blockers']}"
    assert all(r["t5_checks"].values())


def test_t5_requires_t4():
    """20. T4 未通过 → 不得 T5。"""
    c = _mk(t5_evidence={
        "no_lookahead_bias_verified": True,
        "point_in_time_data_available": True,
        "trading_day_alignment_evidenced": True,
        "anomaly_handling_rule_traceable": True,
        "processing_traceable_replayable": True,
    })
    r = compute_tier(c, {})
    assert r["current_tier"] != "T5_backtest_admitted"
    assert r["t5_checks"]["t4_passed"] is False


def test_t5_blocks_without_lookahead_evidence():
    """21. 无未来偏差证据 → 不得 T5。"""
    r = compute_tier(_t4_cand(no_lookahead_bias_verified=False), {})
    assert r["current_tier"] != "T5_backtest_admitted"
    assert "no_lookahead_bias_verified" in r["t5_blockers"]


def test_t5_blocks_without_pit_data():
    """22. 历史时点数据不可用 → 不得 T5。"""
    r = compute_tier(_t4_cand(point_in_time_data_available=False), {})
    assert r["current_tier"] != "T5_backtest_admitted"
    assert "point_in_time_data_available" in r["t5_blockers"]


def test_t5_blocks_without_alignment_evidence():
    """23. 交易日对齐证据缺失 → 不得 T5。"""
    r = compute_tier(_t4_cand(trading_day_alignment_evidenced=False), {})
    assert r["current_tier"] != "T5_backtest_admitted"
    assert "trading_day_alignment_evidenced" in r["t5_blockers"]


def test_t5_blocks_without_anomaly_handling():
    """24. 异常处理证据缺失 → 不得 T5。"""
    r = compute_tier(_t4_cand(anomaly_handling_rule_traceable=False), {})
    assert r["current_tier"] != "T5_backtest_admitted"
    assert "anomaly_handling_rule_traceable" in r["t5_blockers"]


def test_t5_blocks_with_unresolved_continuity():
    """25. 连续性问题未解决 → 不得 T5。"""
    c = _t4_cand()
    c["calendar"] = {"continuity_status": "verified_against_proxy_calendar",
                     "calendar_is_official": True}
    r = compute_tier(c, {})
    assert r["current_tier"] != "T5_backtest_admitted"
    assert "no_unresolved_continuity_issue" in r["t5_blockers"]


def test_t5_blocks_without_replayable():
    """26. 不可追溯/不可重放 → 不得 T5。"""
    r = compute_tier(_t4_cand(processing_traceable_replayable=False), {})
    assert r["current_tier"] != "T5_backtest_admitted"
    assert "processing_traceable_replayable" in r["t5_blockers"]


def test_t5_has_seven_independent_conditions():
    """27. T5 必须是 7 项独立条件，不得用单一布尔替代。"""
    r = compute_tier(_mk(), {})
    assert len(r["t5_checks"]) == 7
    assert set(r["t5_checks"]) == {
        "t4_passed", "no_lookahead_bias_verified",
        "point_in_time_data_available", "trading_day_alignment_evidenced",
        "anomaly_handling_rule_traceable",
        "no_unresolved_continuity_issue", "processing_traceable_replayable"}


def test_t5_zero_in_real_matrix(matrix):
    """28. 当前 12 候选 T5 = 0。"""
    assert matrix["summary"]["tier_distribution"].get(
        "T5_backtest_admitted", 0) == 0
    for c in matrix["candidates"]:
        assert c["admission_tier"]["current_tier"] != "T5_backtest_admitted"
        assert not all(c["admission_tier"]["t5_checks"].values())


def test_t4_t5_strictly_distinct():
    """29. T4 与 T5 严格区分：T4 通过不等于 T5。"""
    t4 = compute_tier(_mk(
        calendar={"continuity_status": "verified_official_calendar",
                  "calendar_is_official": True},
        historical_start={"historical_start_status": "confirmed"},
        point_in_time={"historical_point_in_time_status": "verified"}), {})
    assert t4["current_tier"] == "T4_formal_research_series"
    assert not all(t4["t5_checks"].values())


def test_no_vacuous_assertion():
    """本文件不得出现恒真断言（AST 检查）。"""
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")
        if isinstance(e, ast.BoolOp) and isinstance(e.op, ast.Or):
            if any(isinstance(v, ast.Constant) and v.value is True
                   for v in e.values):
                raise AssertionError(f"含 or True 于第 {node.lineno} 行")
