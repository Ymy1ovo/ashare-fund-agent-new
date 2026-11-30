"""阶段3B-6.2.3.2.0.1 证据来源可追溯性与日历调查专项测试。

**真实读取矩阵/文件 + 真实核验 SHA256 + 真实比对审计数据**。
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

REPORTS = ROOT / "reports"
EVID = REPORTS / "evidence" / "phase3B6_2_3_2_0_1"
MATRIX = REPORTS / "phase3B6_2_3_2_0_1_candidate_evidence_matrix.json"
MATRIX_20 = REPORTS / "phase3B6_2_3_2_0_candidate_evidence_matrix.json"
AUDIT_13 = REPORTS / "phase3B6_2_3_1_3_candidate_matrix.json"

TASK_BASELINE = "88f0a021c2c50a6ef266d5c679459644225acb37"
REQ_FIELDS = ["source_type", "source_url", "source_title", "retrieved_at",
              "source_file", "source_sha256", "relevant_page_or_line",
              "applicability", "evidence_reason"]
EXPECTED_CODES = {
    "399997CNY02", "H00012", "H00016", "H00300", "H00905", "H00906",
    "H00922", "H00942", "H20184", "H20539", "H20930", "N00012",
}


@pytest.fixture(scope="module")
def matrix() -> dict:
    assert MATRIX.exists()
    return json.loads(MATRIX.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def m20() -> dict:
    return json.loads(MATRIX_20.read_text(encoding="utf-8"))


def _c(matrix, code) -> dict:
    return next(c for c in matrix["candidates"] if c["tr_code"] == code)


# ============================================================ 1. 来源完整
def test_all_non_d_have_source_fields(matrix):
    """1. 所有非 D 级证据必须有完整 9 个来源字段。"""
    bad = []
    for c in matrix["candidates"]:
        for k, v in c["evidence"].items():
            if v["level"] == "D":
                continue
            if v.get("requires_two_parts"):
                for part in ("part_1_rule", "part_2_identity"):
                    miss = [f for f in REQ_FIELDS
                            if not v.get(part, {}).get(f)]
                    if miss:
                        bad.append(f"{c['tr_code']}.{k}.{part}:{miss}")
                continue
            miss = [f for f in REQ_FIELDS if not v.get(f)]
            if miss:
                bad.append(f"{c['tr_code']}.{k}:{miss}")
    assert not bad, f"来源不完整：{bad[:5]}"


def test_incomplete_count_zero(matrix):
    """汇总中的来源不完整计数必须为 0。"""
    assert matrix["summary"]["incomplete_source_count"] == 0


def test_non_d_count_matches(matrix):
    """非 D 级证据数量与逐条统计一致。"""
    n = sum(1 for c in matrix["candidates"]
            for v in c["evidence"].values() if v["level"] != "D")
    assert matrix["summary"]["non_d_evidence_count"] == n == 28


# ============================================================ 2. 文件 SHA
def test_all_file_evidence_have_real_sha(matrix):
    """2. 所有文件型证据的 SHA256 必须与真实文件一致。"""
    checked = 0
    for c in matrix["candidates"]:
        for k, v in c["evidence"].items():
            targets = []
            if v.get("requires_two_parts"):
                targets = [v.get("part_1_rule", {}),
                           v.get("part_2_identity", {})]
            elif v.get("level") != "D":
                targets = [v]
            for t in targets:
                f = t.get("source_file")
                s = t.get("source_sha256")
                if not f:
                    continue
                p = ROOT / f
                assert p.exists(), f
                assert s, f"{f} 缺 SHA256"
                assert hashlib.sha256(p.read_bytes()).hexdigest() == s, f
                checked += 1
    assert checked >= 20, f"只校验了 {checked} 个文件"


def test_synthetic_has_experiment_sha(matrix):
    """合成行证据必须记录实验报告与控制响应 SHA256。"""
    for c in matrix["candidates"]:
        v = c["evidence"]["synthetic_row_mechanism"]
        assert v["experiment_report_sha256"]
        p = ROOT / v["experiment_report"]
        assert p.exists()
        assert hashlib.sha256(p.read_bytes()).hexdigest() == \
            v["experiment_report_sha256"]


# ============================================================ 3. A 级双支撑
def test_a_level_requires_two_parts(matrix):
    """3. A 级证据必须拆为规则 + 身份两部分。"""
    v = _c(matrix, "H00300")["evidence"]["return_basis_rule"]
    assert v["level"] == "A"
    assert v["requires_two_parts"] is True
    assert v["part_1_rule"]["applicability"] == "rule_definition"
    assert v["part_2_identity"]["applicability"] == "candidate_identity"


def test_a_level_identity_verified(matrix):
    """身份部分必须证明 H00300 与 000300 的对应关系。"""
    v = _c(matrix, "H00300")["evidence"]["return_basis_rule"]
    ident = v["part_2_identity"]
    assert ident["official_name"] == "沪深300全收益指数"
    assert ident["basic_date"] == "2004-12-31"
    assert ident["paired_price_index"] == "000300"
    assert ident["price_index_basic_date"] == "2004-12-31"
    assert ident["basic_date_match"] is True


def test_a_level_rule_has_formula_line(matrix):
    """规则部分必须给出具体行号。"""
    v = _c(matrix, "H00300")["evidence"]["return_basis_rule"]
    assert "116" in v["part_1_rule"]["relevant_page_or_line"]
    assert "税前" in v["part_1_rule"]["evidence_reason"]
    assert "税后" in v["part_1_rule"]["evidence_reason"]
    assert "10%" in v["part_1_rule"]["evidence_reason"]


def test_only_h00300_has_a(matrix):
    n = sum(1 for c in matrix["candidates"] if c["has_level_a"])
    assert n == 1
    assert _c(matrix, "H00300")["has_level_a"] is True
    for c in matrix["candidates"]:
        if c["tr_code"] != "H00300":
            assert c["has_level_a"] is False, c["tr_code"]


# ============================================================ 4. C 级不冒充
def test_c_level_marked_name_only(matrix):
    """4. C 级口径证据必须标为 name_only，不得冒充官方规则。"""
    codes = ["H00016", "H00905", "H00906", "H00922", "H00942",
             "H20184", "H20539", "399997CNY02"]
    for code in codes:
        v = _c(matrix, code)["evidence"]["return_basis_rule"]
        assert v["level"] == "C", code
        assert v["source_type"] == "official_api_name_only", code
        assert v["applicability"] == "name_only", code
        assert "名称 ≠ 计算公式" in v["limitation"], code


def test_c_level_not_upgraded(matrix):
    """C 级不得因补来源而升级。"""
    for c in matrix["candidates"]:
        v = c["evidence"]["return_basis_rule"]
        if c["tr_code"] == "H00300":
            continue
        if c["market_group"] == "stock":
            assert v["level"] == "C", c["tr_code"]
        else:
            assert v["level"] == "D", c["tr_code"]


def test_bond_hk_still_d(matrix):
    """债券/港股口径必须仍为 D。"""
    for code in ("H00012", "N00012", "H20930"):
        assert _c(matrix, code)["evidence"][
            "return_basis_rule"]["level"] == "D"


# ============================================================ 5. 合成可追溯
def test_synthetic_traceable_to_experiment(matrix):
    """5. 12 条合成记录必须可追溯到真实实验。"""
    for c in matrix["candidates"]:
        v = c["evidence"]["synthetic_row_mechanism"]
        assert v["source_type"] == "project_control_experiment"
        assert v["request_start_before"] == "20040101"
        assert v["request_start_after"] == "20040102"
        assert v["observed"] == "20040101 行消失"
        assert v["reproducible"] is True
        assert v["test_file"] == "tests/test_3b6_2_3_0_4_placeholder.py"


def test_synthetic_not_claimed_official(matrix):
    """不得声称官方确认了合成机制。"""
    for c in matrix["candidates"]:
        v = c["evidence"]["synthetic_row_mechanism"]
        assert v["official_confirmation"] is False
        assert "官方未确认机制" in v["evidence_reason"]


# ============================================================ 6. 日历调查
def test_calendar_audit_exists():
    """日历调查记录必须存在且完整。"""
    f = EVID / "calendar_browser_audit.json"
    assert f.exists()
    d = json.loads(f.read_text(encoding="utf-8"))
    assert len(d["attempts"]) == 4
    assert d["method"].startswith("Edge headless")


def test_calendar_files_sha_consistent():
    """日历调查保存的文件 SHA256 必须一致。"""
    d = json.loads((EVID / "calendar_browser_audit.json").read_text(
        encoding="utf-8"))
    # sse_closed_schedule.json 里记录了 dom 的 sha
    s = json.loads((EVID / "sse_closed_schedule.json").read_text(
        encoding="utf-8"))
    dom = ROOT / s["raw_dom_file"]
    assert dom.exists()
    assert hashlib.sha256(dom.read_bytes()).hexdigest() == \
        s["raw_dom_sha256"]
    assert s["row_count"] == 7


def test_official_calendar_zero(matrix):
    """6. 官方日历取得数必须为 0。"""
    assert matrix["calendar_investigation"][
        "official_calendar_obtained"] == 0
    assert matrix["calendar_investigation"]["partial_is_usable"] is False


def test_no_calendar_no_upgrade(matrix, m20):
    """7. 未取得日历不得升级连续性状态。"""
    a = {c["tr_code"]: c["current_continuity"]
         for c in m20["candidates"]}
    b = {c["tr_code"]: c["current_continuity"]
         for c in matrix["candidates"]}
    assert a == b
    for c in matrix["candidates"]:
        assert c["current_continuity"] != "verified_official_calendar"


# ============================================================ 7. 门槛不降
def test_tier_unchanged(matrix, m20):
    """8. T 层级必须与上一轮一致。"""
    a = {c["tr_code"]: c["previous_tier"] for c in m20["candidates"]}
    b = {c["tr_code"]: c["previous_tier"] for c in matrix["candidates"]}
    assert a == b


def test_no_t4_t5(matrix):
    for c in matrix["candidates"]:
        assert c["previous_tier"] not in (
            "T4_formal_research_series", "T5_backtest_admitted")


def test_grade_distribution_unchanged(matrix, m20):
    """等级分布必须与上一轮一致。"""
    assert matrix["summary"]["evidence_level_distribution"] == \
        m20["summary"]["evidence_level_distribution"]


def test_gates_closed(matrix):
    g = matrix["summary"]["gates"]
    assert g["ready_for_research_analysis"] is True
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["ready_for_3b6_2_3_1_series_build"] is False


# ============================================================ 8. 数据保护
def test_database_unchanged():
    """9. 原始数据库完整性必须保持不变。"""
    c = sqlite3.connect('file:D:/ymy/jj-agent/data/fund_agent.db?mode=ro',
                        uri=True)
    try:
        assert c.execute(
            "select count(*) from tr_index_daily_raw").fetchone()[0] == 55942
        assert c.execute(
            "select count(*) from index_daily").fetchone()[0] == 50603
        assert c.execute("pragma integrity_check").fetchone()[0] == "ok"
        assert len(c.execute("pragma foreign_key_check").fetchall()) == 0
        assert c.execute(
            "select close from tr_index_daily_raw "
            "where tr_code='H20184' and trade_date='20130628'"
        ).fetchone()[0] == 0.0
    finally:
        c.close()


def test_34_evidence_unchanged():
    """既有 34 份原始证据 SHA256 不变。"""
    with sqlite3.connect(
            'file:D:/ymy/jj-agent/data/fund_agent.db?mode=ro',
            uri=True) as c:
        rows = c.execute(
            "select relative_path, sha256 from tr_evidence_files").fetchall()
    assert len(rows) == 34
    for rel, sha in rows:
        f = ROOT / rel
        assert hashlib.sha256(f.read_bytes()).hexdigest() == sha


def test_7_pdfs_unchanged():
    """7 份原始 PDF SHA256 不变。"""
    d = json.loads((REPORTS / "evidence" / "phase3B6_2_3_2_0" /
                    "pdf_extraction.json").read_text(encoding="utf-8"))
    for code, info in d.items():
        f = REPORTS / "evidence" / "phase3B6_2_3_1_3" / \
            f"methodology_{code}.pdf"
        assert hashlib.sha256(f.read_bytes()).hexdigest() == \
            info["pdf_sha256"], code


# ============================================================ 9. 其他
def test_twelve_candidates(matrix):
    assert len(matrix["candidates"]) == 12
    assert {c["tr_code"] for c in matrix["candidates"]} == EXPECTED_CODES


def test_baseline_recorded(matrix):
    assert matrix["baseline_head"] == TASK_BASELINE


def test_self_check_all_pass(matrix):
    for k, v in matrix["_self_check"].items():
        assert v is True, f"自校验失败：{k}"


def test_old_matrix_preserved():
    """3B-6.2.3.2.0 的矩阵必须保留未被覆盖。"""
    assert MATRIX_20.exists()
    d = json.loads(MATRIX_20.read_text(encoding="utf-8"))
    assert d["phase"] == "3B-6.2.3.2.0"


def test_no_vacuous_assertion():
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
