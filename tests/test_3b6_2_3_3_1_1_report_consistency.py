"""阶段3B-6.2.3.3.1.1 收益率报告独立验证统计口径一致性测试。

本轮只修正文档事实，不改业务代码。测试校验：
报告中的独立验证统计与 JSON/实际计算权限完全一致。
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund.research import tr_history_quality as q  # noqa: E402

REPORTS = ROOT / "reports"
MATRIX_JSON = REPORTS / "phase3B6_2_3_3_candidate_matrix.json"
RETURN_MD = REPORTS / "phase3B6_2_3_3_return_calculation_report.md"
DESIGN_MD = REPORTS / "phase3B6_2_3_3_design.md"
MATRIX_MD = REPORTS / "phase3B6_2_3_3_candidate_matrix.md"
CHANGELOG = ROOT / "CHANGELOG.md"
DB = ROOT / "data" / "fund_agent.db"

BASELINE_HEAD = "2f57889deebef1a06166a0a8cffd80abd3c282d9"
EXPECTED_FINGERPRINT = (
    "dbbd07c1339e99f27b0aeadb43eb56848776dbbad97f3fb7b9748bbd2f1e61f6")

Q3_CODES = ("399997CNY02", "H00012", "N00012")
BLOCKED_CODES = ("H20184", "H00016", "H00300", "H00905", "H00906",
                 "H00922", "H00942", "H20539", "H20930")


@pytest.fixture(scope="module")
def matrix():
    return json.loads(MATRIX_JSON.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def detail(matrix):
    return matrix["detail"]


@pytest.fixture(scope="module")
def ret_md():
    return RETURN_MD.read_text(encoding="utf-8")


# ============================================================ 1. 只有 3 只参与验证
def test_only_three_q3_participate_in_verification(matrix, detail):
    """只有 3 只 Q3 真实数据计算结果参与独立数值验证统计。"""
    verified = [c["tr_code"] for c in matrix["candidates"]
                if detail[c["tr_code"]]["return_calculation"]
                ["independent_verification"]["checked"] > 0]
    assert len(verified) == 3
    assert set(verified) == set(Q3_CODES)
    for code in verified:
        assert detail[code]["quality_grade"]["grade"] == "Q3"
        assert detail[code]["return_calculation"][
            "allowed_real_calculation"] is True


def test_q3_all_verified_mismatch_zero(detail):
    """3 只 Q3 全部通过独立互校，mismatch = 0。"""
    total_checked = 0
    for code in Q3_CODES:
        iv = detail[code]["return_calculation"]["independent_verification"]
        assert iv["verified"] is True, code
        assert iv["mismatches"] == [], code
        assert iv["checked"] > 0, code
        total_checked += iv["checked"]
    assert total_checked == 7188, f"预期 7,188 条互校，实际 {total_checked}"


# ============================================================ 2. 9 只不计入
def test_nine_blocked_not_counted_as_verified(detail):
    """9 只阻断对象不被计入验证通过数量。"""
    blocked = [c for c in detail if c not in Q3_CODES]
    assert len(blocked) == 9
    assert set(blocked) == set(BLOCKED_CODES)
    for code in blocked:
        rc = detail[code]["return_calculation"]
        iv = rc["independent_verification"]
        assert rc["status"] == "blocked_by_quality_grade", code
        assert rc["allowed_real_calculation"] is False, code
        assert rc["return_count"] == 0, code
        assert iv["checked"] == 0, code
        assert iv["mismatches"] == [], code


def test_blocked_reason_is_permission_not_failure(detail):
    """阻断是权限问题，不是验证失败——不得表述成 mismatch。"""
    for code in BLOCKED_CODES:
        iv = detail[code]["return_calculation"]["independent_verification"]
        assert iv["verified"] is False
        assert iv["checked"] == 0
        assert "禁止" in iv["reason"] or "等级" in iv["reason"]


# ============================================================ 3. 报告不再声称 12 只
def test_report_no_longer_claims_twelve_verified(ret_md):
    """报告不再声称 12 只全部完成真实数据数值验证。"""
    # 允许在"上一版错误"说明里出现引号包裹的旧表述
    bad = re.findall(r"(?<![\"“])12\s*只全部\s*`?verified\s*=\s*True", ret_md)
    assert not bad, f"仍存在 12 只全部 verified 的断言：{bad[:3]}"


def test_report_states_three_participated(ret_md):
    assert "**3**" in ret_md or "3 只 Q3" in ret_md
    assert "7,188" in ret_md
    assert "mismatch = 0" in ret_md


def test_report_states_nine_not_verified(ret_md):
    assert "9 只" in ret_md
    assert "checked = 0" in ret_md
    assert "权限" in ret_md


def test_report_separates_synthetic_from_real(ret_md):
    """合成测试与真实数据验证必须分开表述。"""
    assert "合成" in ret_md
    idx = ret_md.find("2.4.2 合成数据验证的边界")
    assert idx > 0, "缺少合成数据边界小节"
    section = ret_md[idx:idx + 800]
    assert "不证明" in section
    assert "真实" in section


def test_design_doc_uses_new_scope():
    s = DESIGN_MD.read_text(encoding="utf-8")
    assert "3 只 Q3" in s
    assert "7,188" in s
    assert "不得冒充真实指数数据验证" in s


def test_changelog_no_bare_twelve_claim():
    """CHANGELOG 中任何 "12 只全部 verified" 都必须处在
    「已被划掉」或「正在描述该错误」的语境中，不得作为有效断言出现。"""
    s = CHANGELOG.read_text(encoding="utf-8")
    allowed_markers = ("~~", "失效", "旧结论", "自相矛盾", "发现的问题")
    for m in re.finditer(r"12\s*只全部\s*`?verified", s):
        start = max(0, m.start() - 80)
        ctx = s[start:m.end() + 220]
        assert any(k in ctx for k in allowed_markers), \
            f"存在未标注失效的裸断言：{ctx[:160]}"


def test_changelog_stale_claim_is_struck_through():
    """3B-6.2.3.3 段落的旧统计必须加了删除线。"""
    s = CHANGELOG.read_text(encoding="utf-8")
    idx = s.find("段阶段")
    hit = re.search(
        r"~~\*\*12 只全部 `verified = True`，mismatch = 0。\*\*~~", s)
    assert hit is not None, "旧统计未加删除线"
    after = s[hit.end():hit.end() + 400]
    assert "3 只 Q3" in after and "9 只 Q1/Q2" in after


# ============================================================ 4. Q 等级与权限一致
def test_grade_and_permission_stats_consistent(matrix, detail):
    """Q 等级统计与计算权限统计一致。"""
    s = matrix["summary"]
    grades = s["quality_grade_distribution"]
    assert grades == {"Q1": 1, "Q2": 8, "Q3": 3}, grades
    assert s["computable_returns_restricted"] == 3
    assert s["blocked_by_quality_grade"] == 9
    assert s["real_data_calculation_allowed"] == 3
    assert s["formal_return_series_allowed"] == 0
    assert s["computable_returns_restricted"] == grades["Q3"]
    assert s["blocked_by_quality_grade"] == grades["Q1"] + grades["Q2"]


def test_no_q4(matrix):
    assert matrix["summary"]["quality_grade_distribution"].get("Q4", 0) == 0
    assert all(c["quality_grade"] != "Q4" for c in matrix["candidates"])


def test_matrix_md_consistent(matrix):
    """候选人读版报告与 JSON 一致。"""
    md = MATRIX_MD.read_text(encoding="utf-8")
    assert "`computable_restricted`" in md
    assert "`blocked_by_quality_grade`" in md
    # 9 只显示 0 条
    assert md.count("| **0** |") >= 9


def test_no_formal_series_anywhere(detail):
    for code, d in detail.items():
        assert d["return_calculation"]["is_formal_return_series"] is False, code


# ============================================================ 5. 门禁与结论
def test_publication_status_unknown(matrix):
    assert {c["actual_publication_status"] for c in matrix["candidates"]} \
        == {"unknown"}


def test_point_in_time_unknown(matrix):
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


# ============================================================ 6. 数据保护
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
        v = conn.execute(
            "select close from tr_index_daily_raw where tr_code='H20184' "
            "and trade_date='20130628'").fetchone()[0]
        assert v == 0.0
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


def test_354_evidence_unchanged():
    """56 + 264 + 34 = 354 份证据 SHA 不变。"""
    man = q.load_manifest()
    assert len(man["requests"]) == 56
    bad = [rec["tag"] for rec in man["requests"]
           if hashlib.sha256((ROOT / rec["raw_file"]).read_bytes()
                             ).hexdigest() != rec["sha256"]]
    assert not bad, f"56 份不合规：{bad[:3]}"

    e1 = REPORTS / "evidence" / "phase3B6_2_3_2_1_1"
    idx = json.loads((e1 / "szse_monthly_index.json").read_text(encoding="utf-8"))
    assert len(idx["months"]) == 264
    bad2 = [m for m, info in idx["months"].items()
            if hashlib.sha256((e1 / "szse_monthly" / ("%s.json" % m)
                               ).read_bytes()).hexdigest() != info["sha256"]]
    assert not bad2, f"264 份不合规：{bad2[:3]}"

    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        rows = conn.execute(
            "select relative_path, sha256 from tr_evidence_files").fetchall()
    finally:
        conn.close()
    assert len(rows) == 34
    bad3 = [rel for rel, sha in rows
            if hashlib.sha256((ROOT / rel).read_bytes()).hexdigest() != sha]
    assert not bad3, f"34 份不合规：{bad3[:3]}"


def test_baseline_recorded(matrix):
    # 矩阵基线仍是上一阶段 HEAD；本轮为文档修复，不改矩阵基线
    assert matrix["baseline_head"] == "6e97e5ef43ac9aae96f4f25c140851bc323d3e67"


def test_no_vacuous_assertion():
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")


# ============================================================ 阻断统计一致性
BLOCK_REASONS = ("excluded_backfilled_history", "excluded_start_padding",
                 "anchor_reset_after_excluded_row", "gap_exceeded")

# 逐只期望值（由矩阵 detail 实测得出，测试会与 JSON 实际值对账）
EXPECTED_PER_CODE = {
    "399997CNY02": {"excluded_backfilled_history": 1469,
                    "excluded_start_padding": 1,
                    "anchor_reset_after_excluded_row": 1,
                    "gap_exceeded": 4},
    "H00012": {"excluded_backfilled_history": 1216,
               "excluded_start_padding": 1,
               "anchor_reset_after_excluded_row": 1,
               "gap_exceeded": 4},
    "N00012": {"excluded_backfilled_history": 1216,
               "excluded_start_padding": 1,
               "anchor_reset_after_excluded_row": 1,
               "gap_exceeded": 4},
}
EXPECTED_TOTAL = {"excluded_backfilled_history": 3901,
                  "excluded_start_padding": 3,
                  "anchor_reset_after_excluded_row": 3,
                  "gap_exceeded": 12}
EXPECTED_BLOCK_TOTAL = 3919


def _block_counts(detail: dict, code: str) -> dict:
    return detail[code]["return_calculation"]["block_reason_counts"]


def test_block_counts_read_from_real_json(detail):
    """阻断统计必须从 JSON 真实字段读取，且 3 只都有非空计数。"""
    for code in Q3_CODES:
        bc = _block_counts(detail, code)
        assert bc, f"{code} 的 block_reason_counts 为空"
        for r in BLOCK_REASONS:
            assert r in bc, f"{code} 缺少阻断原因 {r}"


def test_block_counts_per_code_match(detail):
    """逐只核验四种阻断原因的数值。"""
    for code in Q3_CODES:
        bc = _block_counts(detail, code)
        for r in BLOCK_REASONS:
            assert bc[r] == EXPECTED_PER_CODE[code][r], (
                f"{code}.{r} 期望 {EXPECTED_PER_CODE[code][r]}，"
                f"实际 {bc[r]}")


def test_block_counts_sum_match(detail):
    """汇总核验 3,901 / 3 / 3 / 12。"""
    total = {r: 0 for r in BLOCK_REASONS}
    for code in Q3_CODES:
        bc = _block_counts(detail, code)
        for r in BLOCK_REASONS:
            total[r] += bc[r]
    for r in BLOCK_REASONS:
        assert total[r] == EXPECTED_TOTAL[r], (
            f"{r} 汇总期望 {EXPECTED_TOTAL[r]}，实际 {total[r]}")


def test_block_total_is_3919(detail):
    """阻断总计必须为 3,919。"""
    total = 0
    for code in Q3_CODES:
        total += sum(_block_counts(detail, code).values())
    assert total == EXPECTED_BLOCK_TOTAL, f"阻断总计 {total} ≠ 3,919"


def test_blocked_nine_have_empty_counts(detail):
    """9 只 Q1/Q2 不得有阻断计数（它们根本没进入计算）。"""
    for code in BLOCKED_CODES:
        bc = _block_counts(detail, code)
        assert bc == {}, f"{code} 不应有阻断计数，实际 {bc}"


def test_report_4_3_matches_json(ret_md, detail):
    """报告第 4.3 节的数字必须与 JSON 真实统计一致。"""
    # 定位 4.3 节
    i = ret_md.index("### 4.3 阻断明细")
    j = ret_md.index("### 4.4", i)
    sec = ret_md[i:j]

    # 4.3 必须出现正确的汇总数字
    for r, v in EXPECTED_TOTAL.items():
        assert f"{v:,}" in sec or str(v) in sec, (
            f"4.3 节缺少 {r} 的正确值 {v:,}")
    assert "3,919" in sec, "4.3 节缺少阻断总计 3,919"

    # 必须不得出现错误的 3,902
    assert "3,902" not in sec, "4.3 节仍含错误数字 3,902"

    # 逐只明细也要在 4.3 中出现
    for code in Q3_CODES:
        assert code in sec, f"4.3 节缺少逐只明细 {code}"
        bc = _block_counts(detail, code)
        for r in BLOCK_REASONS:
            assert f"{bc[r]:,}" in sec or str(bc[r]) in sec, (
                f"4.3 节缺少 {code}.{r} = {bc[r]}")


def test_report_4_3_declares_scope(ret_md):
    """4.3 节必须声明统计范围仅为 3 只 Q3。"""
    i = ret_md.index("### 4.3 阻断明细")
    j = ret_md.index("### 4.4", i)
    sec = ret_md[i:j]
    assert "3 只" in sec or "三只" in sec
    assert "Q3" in sec
    for code in Q3_CODES:
        assert code in sec


def test_report_4_3_explains_padding_distinction(ret_md):
    """4.3 节必须说明起点填充与回溯历史的分类区别（防重复计数）。"""
    i = ret_md.index("### 4.3 阻断明细")
    j = ret_md.index("### 4.4", i)
    sec = ret_md[i:j]
    assert "3,904" in sec, "4.3 应说明 4.4 的 3,904 来源"
    assert "起点填充行" in sec
    assert "不重复计入" in sec or "单独归入" in sec


def test_backfilled_equals_total_minus_padding(detail):
    """excluded_backfilled_history = 发布日前排除总数 − 起点填充行数。"""
    # 发布日前排除总数（4.4 节口径）：从 candidates 的 rows_before_publish 取
    rows_before = 0
    for code in Q3_CODES:
        br = detail[code].get("backfilled_history") or {}
        n = br.get("rows_before_publish_date")
        if n is None:
            n = br.get("rows_before_publish_date_excluded")
        assert n is not None, f"{code} 缺少发布日前排除数"
        rows_before += n
    assert rows_before == 3904, f"发布日前排除总数 {rows_before} ≠ 3,904"

    padding = sum(_block_counts(detail, c)["excluded_start_padding"]
                  for c in Q3_CODES)
    assert padding == 3

    backfilled = sum(_block_counts(detail, c)["excluded_backfilled_history"]
                     for c in Q3_CODES)
    assert backfilled == rows_before - padding, (
        f"{backfilled} ≠ {rows_before} − {padding}")


def test_changelog_block_stats_consistent(matrix):
    """CHANGELOG 中的阻断统计必须与 JSON 一致。"""
    t = CHANGELOG.read_text(encoding="utf-8")
    assert "3,919" in t
    assert "3,901" in t
    # 3,902 只允许出现在「修正说明」里（说明改了哪个错误），
    # 不允许作为生效统计值出现
    for line in t.splitlines():
        if "3,902" in line:
            ok = any(k in line for k in ("修正", "错误", "→", "已修复",
                                          "不得", "残留", "原写", "导致"))
            assert ok, f"CHANGELOG 出现未加说明的 3,902：{line.strip()}"


def test_no_stale_3902_in_reports(matrix):
    """三份报告文件中不得残留错误的 3,902（含修正说明也不允许）。"""
    for f in (RETURN_MD, DESIGN_MD, MATRIX_MD):
        t = f.read_text(encoding="utf-8")
        assert "3,902" not in t, f"{f.name} 仍含错误数字 3,902"


def test_report_4_3_value_is_3901(ret_md):
    """报告 4.3 的 excluded_backfilled_history 生效值必须是 3,901。"""
    i = ret_md.index("### 4.3 阻断明细")
    j = ret_md.index("### 4.4", i)
    sec = ret_md[i:j]
    # 汇总行必须是 3,901
    assert "| `excluded_backfilled_history` | **3,901** |" in sec
    # 合计行必须是 3,919
    assert "| **合计** | **3,919** |" in sec


def test_matrix_json_unchanged_by_this_round():
    """本轮不得修改 JSON 矩阵的真实计算结果。"""
    m = json.loads(MATRIX_JSON.read_text(encoding="utf-8"))
    total = 0
    for code in Q3_CODES:
        bc = m["detail"][code]["return_calculation"]["block_reason_counts"]
        assert bc == EXPECTED_PER_CODE[code]
        total += sum(bc.values())
    assert total == EXPECTED_BLOCK_TOTAL
