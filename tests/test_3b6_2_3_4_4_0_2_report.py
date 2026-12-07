"""阶段3B-6.2.3.4.4.0.2 REPORT.md 最终一致性专项测试。"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EVID = ROOT / "reports/evidence/phase3B6_2_3_4_4_0"
REPORT = EVID / "REPORT.md"
RAW = EVID / "raw"

INPUT_HEAD = "795ddc31cd05368dc395625f5534ca89963a419f"


@pytest.fixture(scope="module")
def txt():
    return REPORT.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def diff():
    return json.loads(
        (EVID / "contract_diff_report.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def fml():
    return json.loads(
        (EVID / "benchmark_formula_evidence.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def man():
    return json.loads((EVID / "file_manifest.json")
                      .read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 1-4 差异结论
def test_1_report_uses_11_pages(txt):
    """1. 报告必须使用 11 页差异结论。"""
    assert "11 页" in txt
    assert "全文差异页数" in txt


def test_2_no_stale_9_pages(txt):
    """2. 不得保留 9 页旧结论。"""
    assert "9 页" not in txt
    assert "9页" not in txt
    # 不得出现 p75–p80 这种旧清单
    assert "p75–p80" not in txt and "p75-p80" not in txt


def test_3_no_headline_tclass_attribution(txt):
    """3. 不得将差异肯定归因于 T 类份额。"""
    # 禁止旧的肯定性表述
    assert "集中在 **T 类基金份额** 相关条款" not in txt
    assert "差异性质 | 集中在" not in txt
    # 允许出现在否定语境中
    for m in re.finditer(r"集中在\s*\*{0,2}T 类", txt):
        ctx = txt[max(0, m.start() - 40):m.start()]
        assert any(neg in ctx for neg in
                   ("不作出", "不将", "不声称", "不得", "已删除", "故不")), ctx
    # 必须明确写入 confirmed=false
    assert "difference_nature_confirmed" in txt
    assert "false" in txt


def test_4_page_list_matches_json(txt, diff):
    """4. 报告中的差异页清单必须与 contract_diff_report.json 一致。"""
    assert diff["total_differing_pages"] == 11
    assert diff["differing_pages"] == [1, 2, 24, 75, 76, 77, 78, 79, 80, 81, 82]
    # 报告中的清单表述
    assert "p1、p2、p24、p75–p82" in txt
    # 页数与 JSON 一致
    m = re.search(r"全文差异页数 \| \*\*(\d+) 页\*\*", txt)
    assert m and int(m.group(1)) == diff["total_differing_pages"]
    # T 类关键词页
    assert diff["pages_with_tclass_change"] == [2, 75, 76]
    assert "仅 p2、p75、p76" in txt
    # 其余 8 页
    assert len(diff["pages_without_tclass_keyword"]) == 8
    assert "8 页" in txt
    # 公式页一致
    assert diff["formula_page_identical"] is True
    assert "完全一致" in txt


def test_4b_no_contradictory_blocks(txt):
    """4b. 报告内不得存在互相矛盾的差异结论（同一数字出现两种说法）。"""
    # 统计"全文差异页数"表格行出现的值
    vals = re.findall(r"全文差异页数[^|\n]*\|\s*\*{0,2}(\d+) 页", txt)
    assert vals, "必须给出差异页数"
    assert set(vals) == {"11"}, vals
    # 不得同时出现 9 和 11 作为差异页数
    assert "9" not in set(vals)


# ---------------------------------------------------------------- 5 同步检查
def test_5_version_identity(txt, fml):
    """5. 版本身份与 10-30 合同 unknown 适用状态。"""
    assert "contract_revision" in txt
    ident = fml["contract_20261030_identity"]
    assert ident["classified_as_old_formula_contract"] is False
    assert ident["legal_applicability_before_20261130"] == "unknown"
    assert "法律适用状态尚未独立确认" in txt
    assert "unknown" in txt


def test_6_five_date_semantics(txt, fml):
    """6. 五类日期语义必须齐全，旧公式结束日期为 null。"""
    for k in ("文件发布日期", "文件修订日期", "公告日期",
              "基准变更生效日", "合同实际适用日期"):
        assert k in txt, k
    ds = fml["date_semantics"]
    assert ds["old_formula_end_date"] is None
    assert "旧公式结束日期" in txt and "null" in txt
    # 不得把 2026-11-29 认定为最后适用日
    assert "未把 2026-11-29 认定为最后适用日" in txt


def test_7_old_formula_sources(txt, fml):
    """7. 两份定期报告作为旧公式来源。"""
    assert "年度报告" in txt and "中期报告" in txt
    srcs = fml["previous_formula_sources"]
    assert len(srcs) == 2
    kinds = {s["doc_kind"] for s in srcs}
    assert kinds == {"annual_report", "interim_report"}
    assert "原始PDF已归档" in txt or "逐字核验" in txt


def test_8_formula_and_unknowns(txt, fml):
    """8. 新公式、权重、收益口径 unknown、现金基准 null。"""
    assert "中证800指数收益率" in txt
    assert "90%" in txt and "10%" in txt
    for c in fml["components"]:
        assert c["return_type"] == "unknown"
    assert "unknown" in txt
    assert fml["cash_rate"] is None
    assert "null" in txt
    assert fml["effective_date"] == "2026-11-30"


def test_9_g001_unchanged(txt):
    """9. G001 尚未改判。"""
    gp = json.loads(
        (ROOT / "reports/evidence/phase3B6_2_3_4_3_0"
         / "evidence_gap_register.json").read_text(encoding="utf-8"))
    g1 = [x for x in gp["gaps"] if x["gap_id"] == "G001"][0]
    assert g1["officially_solvable"] is False
    assert g1["manual_path_verified"] is False
    # 报告以表格形式记录，值用反引号包裹
    assert "`officially_solvable`" in txt
    assert "`manual_path_verified`" in txt
    assert "不修改 G001" in txt or "等待验收" in txt


def test_10_gates_closed(txt):
    """10. 回测与正式排名门禁关闭。"""
    mf = json.loads((ROOT / "reports/evidence/phase3B6_2_3_4_2_0"
                     / "manifest.json").read_text(encoding="utf-8"))
    g = mf["gates"]
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["benchmark_fully_reproducible"] is False
    assert "backtest" in txt
    assert "继续关闭" in txt


# ---------------------------------------------------------------- 保护
def test_11_manifest_and_sha_unchanged(man):
    """11. manifest 与 SHA 不得变化。"""
    assert len(man["documents"]) == 5
    for d in man["documents"]:
        p = ROOT / d["raw_file"]
        assert p.exists(), d["raw_file"]
        got = hashlib.sha256(p.read_bytes()).hexdigest()
        assert got == d["sha256"], d["key"]
        assert p.read_bytes()[:4] == b"%PDF", d["key"]


def test_12_historical_untouched():
    """12. 历史原始文件与版本事件不变。"""
    prev = json.loads(
        (ROOT / "reports/phase3B6_2_3_4_0_evidence_manifest.json")
        .read_text(encoding="utf-8"))
    files = [x for x in prev["files"] if x["download_ok"]]
    assert len(files) == 191
    for x in files:
        got = hashlib.sha256((ROOT / x["raw_file"]).read_bytes()).hexdigest()
        assert got == x["sha256"], x["raw_file"]
    ext = json.loads(
        (ROOT / "reports/evidence/phase3B6_2_3_4_1_0"
         / "benchmark_clause_extraction.json").read_text(encoding="utf-8"))
    assert len(ext["canonical_benchmark_versions"]) == 7
    assert len(ext["benchmark_change_events"]) == 1


def test_13_no_database_write():
    """13. 数据库不得写入（只读校验完整性）。"""
    import sqlite3
    db = ROOT / "data" / "fund_agent.db"
    conn = sqlite3.connect("file:%s?mode=ro" % db.as_posix(), uri=True)
    try:
        assert conn.execute("pragma integrity_check").fetchone()[0] == "ok"
        n = conn.execute("select count(*) from fund_master").fetchone()[0]
        assert n == 120
    finally:
        conn.close()


# ---------------------------------------------------------------- 反假
def test_14_no_vacuous_assertion():
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")


def test_14b_no_empty_collection_pass(txt, diff, fml):
    assert len(txt) > 3000
    assert diff["total_differing_pages"] == 11
    assert fml["current_formula"]
    assert len(fml["version_timeline"]) == 4


def test_14c_no_keyword_only(txt, diff):
    """14c. 不靠关键词：核验报告数字与 JSON 的真实对应关系。"""
    # 报告里的差异页数必须等于 JSON 中清单长度
    m = re.search(r"全文差异页数 \| \*\*(\d+) 页\*\*", txt)
    assert int(m.group(1)) == len(diff["differing_pages"])
    # 报告里点名的 T 类页必须与 JSON 完全一致
    m2 = re.search(r"仅 p(\d+)、p(\d+)、p(\d+)", txt)
    assert m2, "必须点名 T 类关键词页"
    got = [int(m2.group(i)) for i in (1, 2, 3)]
    assert got == diff["pages_with_tclass_change"], got
    # 页数差：总差异页 - T类页 = 其余页
    assert diff["total_differing_pages"] - len(got) == 8
