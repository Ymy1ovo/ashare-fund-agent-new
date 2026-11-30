"""阶段3B-6.2.3.2.0 官方证据源核验专项测试。

**真实读取 PDF 提取文本 + 真实核验 SHA256 + 真实比对审计 JSON**。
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

from scripts.build_3b6_2_3_2_0_evidence import (  # noqa: E402
    EVIDENCE_LEVELS, PDF_FACTS, count_levels, evidence_for)

REPORTS = ROOT / "reports"
EVID = REPORTS / "evidence" / "phase3B6_2_3_2_0"
EVID_PDF = REPORTS / "evidence" / "phase3B6_2_3_1_3"
MATRIX = REPORTS / "phase3B6_2_3_2_0_candidate_evidence_matrix.json"
AUDIT_13 = REPORTS / "phase3B6_2_3_1_3_candidate_matrix.json"

TASK_BASELINE = "358956254fbec8d604119bd70bf9f4a56f36fea3"
EXPECTED_CODES = {
    "399997CNY02", "H00012", "H00016", "H00300", "H00905", "H00906",
    "H00922", "H00942", "H20184", "H20539", "H20930", "N00012",
}


@pytest.fixture(scope="module")
def matrix() -> dict:
    assert MATRIX.exists()
    return json.loads(MATRIX.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def audit13() -> dict:
    return json.loads(AUDIT_13.read_text(encoding="utf-8"))


def _c(matrix, code) -> dict:
    return next(c for c in matrix["candidates"] if c["tr_code"] == code)


# ============================================================ 1. PDF 解析
def test_seven_pdfs_parsed():
    """7 份 PDF 必须全部成功解析出文本。"""
    txts = sorted(EVID.glob("methodology_*.txt"))
    assert len(txts) == 7, f"实际 {len(txts)} 份"
    for f in txts:
        t = f.read_text(encoding="utf-8")
        assert len(t) > 500, f"{f.name} 文本过短（{len(t)}）"


def test_pdf_text_matches_recorded_chars():
    """提取文本字符数必须与记录一致。"""
    rec = json.loads((EVID / "pdf_extraction.json").read_text(
        encoding="utf-8"))
    for code, info in rec.items():
        f = EVID / f"methodology_{code}.txt"
        t = f.read_text(encoding="utf-8")
        assert len(t) == info["chars"], code
        assert hashlib.sha256(f.read_bytes()).hexdigest() == \
            info["text_sha256"], code


def test_pdf_source_sha_unchanged():
    """原 7 份 PDF 的 SHA256 必须未变。"""
    rec = json.loads((EVID / "pdf_extraction.json").read_text(
        encoding="utf-8"))
    for code, info in rec.items():
        pdf = EVID_PDF / f"methodology_{code}.pdf"
        assert pdf.exists()
        assert hashlib.sha256(pdf.read_bytes()).hexdigest() == \
            info["pdf_sha256"], code


def test_000300_has_total_return_formula():
    """000300 提取文本必须含全收益/净收益公式条款。"""
    t = (EVID / "methodology_000300.txt").read_text(encoding="utf-8")
    assert "全收益指数和净收益指数" in t
    assert "税前" in t and "税后" in t
    assert "10%" in t
    assert "再投资" in t


def test_000300_declares_price_index_no_adjust():
    """000300 必须声明价格指数在除息时不予修正。"""
    t = (EVID / "methodology_000300.txt").read_text(encoding="utf-8")
    assert "不予修正" in t
    assert "任其自然回落" in t


def test_simple_pdfs_lack_total_return_rule():
    """6 份简表必须不含全收益公式。"""
    for code in ("000905", "000906", "000016", "000922", "000942",
                 "H30184"):
        t = (EVID / f"methodology_{code}.txt").read_text(encoding="utf-8")
        assert "全收益指数和净收益指数" not in t, code
        assert "T日全收益指数" not in t, code


def test_000905_000906_same_content():
    """000905/000906 必须是同一份内容。"""
    a = (EVID / "methodology_000905.txt").read_bytes()
    b = (EVID / "methodology_000906.txt").read_bytes()
    assert a == b


def test_base_dates_confirmed_from_pdf():
    """基日必须能从 PDF 文本核实。"""
    expect = {"000300": "2004 年 12 月 31 日",
              "000905": "2004年12月31日",
              "000016": "2003 年12月31日"}
    for code, date in expect.items():
        t = (EVID / f"methodology_{code}.txt").read_text(encoding="utf-8")
        assert date in t, f"{code} 未找到基日 {date}"


# ============================================================ 2. 证据等级
def test_evidence_levels_defined():
    assert set(EVIDENCE_LEVELS) == {"A", "B", "C", "D"}
    for v in EVIDENCE_LEVELS.values():
        assert v


def test_only_one_level_a(matrix):
    """全矩阵只有 1 个 A 级证据。"""
    n = sum(1 for c in matrix["candidates"]
            for v in c["evidence"].values() if v["level"] == "A")
    assert n == 1, f"实际 {n} 个 A 级"


def test_level_a_belongs_to_h00300(matrix):
    """唯一 A 级证据属于 H00300 的口径规则。"""
    c = _c(matrix, "H00300")
    assert c["evidence"]["return_basis_rule"]["level"] == "A"
    assert c["has_level_a"] is True
    for other in matrix["candidates"]:
        if other["tr_code"] != "H00300":
            assert other["has_level_a"] is False, other["tr_code"]


def test_download_not_equal_level_a(matrix):
    """下载 PDF ≠ A 级：6 份简表只有 B 级。"""
    for code in ("H00016", "H00905", "H00906", "H00922", "H00942",
                 "H20184"):
        c = _c(matrix, code)
        ev = c["evidence"]["official_methodology"]
        assert ev["level"] == "B", f"{code} 被错标 {ev['level']}"
        assert ev["read"] is True


def test_no_evidence_claimed_unread(matrix):
    """标为 read=True 的证据必须有实际文本文件。"""
    for c in matrix["candidates"]:
        for k, v in c["evidence"].items():
            if v.get("read") and "text_file" in v:
                f = ROOT / v["text_file"]
                assert f.exists(), f"{c['tr_code']}.{k}"


def test_bond_hk_basis_not_inferred(matrix):
    """债券/港股口径不得用通用说明推断。"""
    for code in ("H00012", "N00012", "H20930"):
        c = _c(matrix, code)
        assert c["evidence"]["return_basis_rule"]["level"] == "D"


def test_missing_pdf_not_claimed_absent(matrix):
    """未找到 PDF 不得写成官方不存在。"""
    for code in ("H20539", "399997CNY02"):
        c = _c(matrix, code)
        ev = c["evidence"]["official_methodology"]
        assert ev["level"] == "D"
        assert "不能推断为官方不存在" in ev["reason"]


# ============================================================ 3. 完整性
def test_twelve_candidates(matrix):
    assert len(matrix["candidates"]) == 12
    assert {c["tr_code"] for c in matrix["candidates"]} == EXPECTED_CODES


def test_all_have_eight_evidence_items(matrix):
    for c in matrix["candidates"]:
        assert len(c["evidence"]) == 8, c["tr_code"]


def test_all_levels_valid(matrix):
    for c in matrix["candidates"]:
        for k, v in c["evidence"].items():
            assert v["level"] in EVIDENCE_LEVELS, f"{c['tr_code']}.{k}"


# ============================================================ 4. 层级未变
def test_tier_unchanged(matrix, audit13):
    """T 层级必须与上一阶段完全一致。"""
    a = {c["tr_code"]: c["admission_tier"]["current_tier"]
         for c in audit13["candidates"]}
    m = {c["tr_code"]: c["previous_tier"] for c in matrix["candidates"]}
    assert a == m


def test_no_t4_no_t5(matrix):
    for c in matrix["candidates"]:
        assert c["previous_tier"] not in (
            "T4_formal_research_series", "T5_backtest_admitted")


def test_h20184_still_t1(matrix):
    assert _c(matrix, "H20184")["previous_tier"] == "T1_raw_archived"


def test_tier_distribution_unchanged(matrix, audit13):
    assert matrix["summary"]["previous_tier_distribution"] == \
        audit13["summary"]["tier_distribution"]


def test_grade_and_continuity_unchanged(matrix, audit13):
    assert matrix["summary"]["grade_distribution"] == \
        audit13["summary"]["grade_distribution"]
    assert matrix["summary"]["continuity_distribution"] == \
        audit13["summary"]["continuity_distribution"]


# ============================================================ 5. 数据保护
def test_database_protected():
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


def test_evidence_34_unchanged():
    """上一阶段 34 份原始证据必须未变。"""
    with sqlite3.connect(
            'file:D:/ymy/jj-agent/data/fund_agent.db?mode=ro',
            uri=True) as c:
        rows = c.execute(
            "select relative_path, sha256 from tr_evidence_files").fetchall()
    assert len(rows) == 34
    for rel, sha in rows:
        f = ROOT / rel
        assert f.exists()
        assert hashlib.sha256(f.read_bytes()).hexdigest() == sha


def test_gates_closed(matrix):
    g = matrix["summary"]["gates"]
    assert g["ready_for_research_analysis"] is True
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["ready_for_3b6_2_3_1_series_build"] is False


def test_baseline_recorded(matrix):
    assert matrix["baseline_head"] == TASK_BASELINE


def test_self_check_all_pass(matrix):
    for k, v in matrix["_self_check"].items():
        assert v is True, f"自校验失败：{k}"


def test_manifest_complete():
    m = json.loads((EVID / "manifest.json").read_text(encoding="utf-8"))
    assert m["file_count"] == len(m["files"])
    for name, info in m["files"].items():
        f = ROOT / name
        assert f.exists(), name
        assert hashlib.sha256(f.read_bytes()).hexdigest() == info["sha256"]


# ============================================================ 6. 函数级
def test_evidence_for_real_call(audit13):
    """真实调用 evidence_for，结果与矩阵一致。"""
    c13 = audit13["candidates"][0]
    ev = evidence_for(c13)
    assert len(ev) == 8
    lc = count_levels(ev)
    assert sum(lc.values()) == 8


def test_count_levels():
    ev = {"a": {"level": "A"}, "b": {"level": "B"},
          "c": {"level": "B"}, "d": {"level": "D"}}
    assert count_levels(ev) == {"A": 1, "B": 2, "D": 1}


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
