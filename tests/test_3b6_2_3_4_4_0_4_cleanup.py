"""阶段3B-6.2.3.4.4.0.4 G001 字段清理与一致性专项测试。"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EVID = ROOT / "reports/evidence/phase3B6_2_3_4_3_0"
SRC = ROOT / "reports/evidence/phase3B6_2_3_4_4_0"
DB = ROOT / "data" / "fund_agent.db"
CHANGELOG = ROOT / "CHANGELOG.md"
GIT = r"D:\software\Git\Git\cmd\git.exe"

INPUT_HEAD = "63f6d21e2afb0055e39f3422f64c70af38d3d11a"
BASE_HEAD = "d6471aaf0bd0f81362f1eedd7be3c94d6013202e"


@pytest.fixture(scope="module")
def gp():
    return json.loads((EVID / "evidence_gap_register.json")
                      .read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def mx():
    return json.loads((EVID / "fund_coverage_matrix.json")
                      .read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def g1(gp):
    return [x for x in gp["gaps"] if x["gap_id"] == "G001"][0]


@pytest.fixture(scope="module")
def f938(mx):
    return [x for x in mx["funds"] if x["fund_code"] == "001938"][0]


# ---------------------------------------------------------------- 1-3 G001 清理
def test_1_no_stale_path_evidence(g1):
    """1. 当前 path_evidence 不得再出现旧结论。"""
    pe = g1["path_evidence"]
    for bad in ("已取得 2 份文件", "两份都不是目标文件类型",
                "未给出变更前后的完整基准公式"):
        assert bad not in pe, bad
    # 必须体现 5 份 / 7 份 / 已取得
    assert "5 份" in pe
    assert "7 份" in pe
    assert "目标文件已取得" in pe


def test_2_detail_and_source_consistent(g1):
    """2. detail 与 official_source_available 必须与 resolved 一致。"""
    assert g1["status"] == "resolved"
    detail = g1["detail"]
    assert "已补齐" in detail or "已取得" in detail
    # 不得再写"未给出公式"
    assert "未给出变更前后的完整基准公式" not in detail
    src = g1["official_source_available"]
    assert "5 份" in src and "7 份" in src
    assert "www.zofund.com" in src
    # 目标文件类型必须标注已取得
    assert "已取得" in g1["target_file_type"]


def test_3_demoted_reason_only_in_history(g1):
    """3. 旧 demoted_reason 只允许存在于历史留痕字段。"""
    assert "demoted_reason" not in g1, "当前字段不应再有 demoted_reason"
    prev = g1.get("previous_evidence_state")
    assert prev, "必须有历史留痕字段"
    assert "demoted_reason" in prev
    assert "2 份公告" in prev["demoted_reason"]
    # 历史快照必须带明确说明
    assert "不代表当前状态" in prev["note"]


def test_4_file_count_and_kinds(f938):
    """4. 5 份新证据 + 2 份旧文件 = 7 份，类型分布加总正确。"""
    assert f938["official_documents_count"] == 7
    assert f938["source_file_count"] == 7
    assert len(f938["source_file_ids"]) == 7
    kinds = f938["document_kinds"]
    assert sum(kinds.values()) == 7, kinds
    # 必须含 5 类新文件
    for k in ("current_contract", "current_prospectus",
              "annual_report", "interim_report"):
        assert kinds.get(k, 0) >= 1, k
    # 两份旧公告
    assert kinds.get("benchmark_change_notice") == 1
    assert kinds.get("general_amendment_notice") == 1


def test_5_missing_evidence_no_solved_items(g1):
    """5. missing_evidence 不得包含已解决的完整公式。"""
    me = g1["missing_evidence"]
    for bad in ("完整基准公式", "完整基金合同的实际获取记录",
                "招募说明书的实际获取记录", "现金"):
        for x in me:
            assert bad not in x or "历史完整合同" in x, (bad, x)
    # 必须保留真实未解决项
    joined = "".join(me)
    assert "收益口径" in joined
    assert "结束日期" in joined
    assert "法律适用状态" in joined


def test_6_to_8_manual_flags(g1):
    """6-8. 人工三字段状态正确。"""
    assert g1["manual_path_verified"] is False
    assert g1["manual_review_path_available"] is True
    assert g1["manual_review_completed"] is False
    note = g1["review_scope_note"]
    assert "尚未完成人工逐页复核" in note
    assert "不等于人工复核完成" in note


# ---------------------------------------------------------------- 9-10 G007
def test_9_g007_p1_consistent(gp):
    """9. G007 在 JSON / MD / 优先级报告 / CHANGELOG 中优先级一致。

    4.4.0.4.1 起补齐 CHANGELOG 真实断言：定位最新阶段区块后解析第4顺位。
    """
    g7 = [x for x in gp["gaps"] if x["gap_id"] == "G007"][0]
    real = g7["priority"]
    assert real == "P1"

    # --- Markdown：从 JSON 取值后比对，不写死字符串 ---
    md = (EVID / "evidence_gap_register.md").read_text(encoding="utf-8")
    row = re.search(r"\|\s*`G007`\s*\|[^\n]*?\|\s*(P\d)\s*\|", md)
    assert row, "Markdown 状态表必须含 G007 行"
    assert row.group(1) == real, (row.group(1), real)

    # --- 优先级报告：第4顺位 ---
    t = (EVID / "priority_recommendation.md").read_text(encoding="utf-8")
    m = re.search(
        r"\|\s*4\s*\|\s*`G007`\s*\|[^|]*\|\s*\*\*(\w+)\*\*\s*\|", t)
    assert m, "优先级报告必须列出第4顺位 G007"
    assert m.group(1) == real, (m.group(1), real)

    # --- CHANGELOG：定位最新阶段区块，不全文搜索 ---
    text = CHANGELOG.read_text(encoding="utf-8")
    ph = re.search(r"^## .*?(3B-6\.2\.3\.4\.4\.0\.4\.\d).*$", text, re.M)
    assert ph, "CHANGELOG 必须有 4.4.0.4.x 阶段区块"
    start = ph.start()
    nxt = re.search(r"^## ", text[ph.end():], re.M)
    end = ph.end() + nxt.start() if nxt else len(text)
    block = text[start:end]
    rows = re.findall(
        r"\|\s*(\d)\s*\|\s*`(G\d+)`\s*\|[^|]*\|\s*\*\*(P\d)\*\*\s*\|",
        block)
    assert rows, "最新阶段区块必须含顺位表"
    by = {gid: prio for _, gid, prio in rows}
    assert "G007" in by, rows
    assert by["G007"] == real, (by["G007"], real)
    fourth = [gid for idx, gid, _ in rows if idx == "4"]
    assert fourth == ["G007"], fourth

    # --- 不得写成 P2（当前阶段）---
    assert re.search(r"`G007`\s*\|[^|]*\|\s*\*\*P2\*\*", t) is None


def test_10_priority_order_matches_json(gp):
    """10. 优先级统计与推荐顺位一致（全部 P1）。"""
    s = gp["summary"]
    assert s["active_priority_distribution"]["P1"] == 4
    t = (EVID / "priority_recommendation.md").read_text(encoding="utf-8")
    rows = re.findall(
        r"\|\s*(\d)\s*\|\s*`(G\d+)`\s*\|\s*(.+?)\s*\|\s*\*\*(P\d)\*\*\s*\|", t)
    assert len(rows) == 4, rows
    by = {g["gap_id"]: g for g in gp["gaps"]}
    for _, gid, _, prio in rows:
        assert by[gid]["priority"] == prio, (gid, prio)
    # 四项都是 P1
    assert all(r[3] == "P1" for r in rows), rows
    # 顺位说明必须写明不代表降级
    assert "不代表优先级等级变化" in t or "不代表 P1 下降到 P2" in t


# ---------------------------------------------------------------- 11-13 现金项
def test_11_cash_semantics(f938, g1):
    """11. 现金项不存在与现金基准 null 的语义一致。"""
    # 合同公式确实不含现金项
    import pdfplumber
    p = SRC / "raw" / "001938_contract_20261130.pdf"
    with pdfplumber.open(str(p)) as pdf:
        txt = re.sub(r"\s+", "", pdf.pages[50].extract_text() or "")
    assert "中证800指数收益率*90%" in txt
    assert "中证综合债指数收益率*10%" in txt
    # 公式只有两项，无现金
    assert txt.count("*90%") == 1 and txt.count("*10%") == 1

    assert f938["cash_component_semantics_known"] is True
    assert f938.get("cash_rate_benchmark") is None
    assert "不含现金" in (f938.get("cash_semantics_note") or "")
    # 不再有矛盾表述
    assert not any("现金项语义未知" in u
                   for u in f938["unresolved_items"])
    assert not any("现金" in x for x in g1["missing_evidence"])
    assert "现金项已确认不存在" in g1["unresolved_scope"] or \
        "现金基准不适用" in g1["unresolved_scope"]


def test_12_cash_field_definition(mx):
    """12. cash 字段定义必须存在且与取值一致。"""
    d = mx["summary"].get("cash_field_definition")
    assert d, "必须有现金字段定义"
    assert "是否存在" in d
    assert "null" in d
    # 字段值必须符合定义：已知不存在 -> true
    f = [x for x in mx["funds"] if x["fund_code"] == "001938"][0]
    assert f["cash_component_semantics_known"] is True


def test_13_other_funds_cash_unchanged(mx):
    """13. 其他基金现金项状态不得意外变化。"""
    f = {x["fund_code"]: x for x in mx["funds"]}
    # 基线中为 true 的基金保持 true
    for code in ("110020", "161725", "050002", "161005", "519066"):
        assert f[code]["cash_component_semantics_known"] is True, code
    # 基线中为 null 的基金保持 null
    for code in ("000051", "007300", "000478", "000961", "001052",
                 "001548", "110022", "012346", "012344"):
        assert f[code]["cash_component_semantics_known"] is None, code


# ---------------------------------------------------------------- 14-15 快照
def test_14_previous_fields_matches_real_baseline(f938):
    """14. previous_fields_4403 必须与基线 HEAD 真实字段逐项一致。"""
    r = subprocess.run(
        [GIT, "show",
         "%s:reports/evidence/phase3B6_2_3_4_3_0/fund_coverage_matrix.json"
         % BASE_HEAD],
        cwd=str(ROOT), capture_output=True)
    assert r.returncode == 0
    base = json.loads(r.stdout.decode("utf-8"))
    b = [x for x in base["funds"] if x["fund_code"] == "001938"][0]
    prev = f938["previous_fields_4403"]
    for k, v in prev.items():
        assert b.get(k) == v, (k, v, b.get(k))
    # 关键基线值
    assert prev["official_documents_count"] == 2
    assert prev["current_contract_available"] is False
    assert prev["current_prospectus_available"] is False
    assert prev["benchmark_formula_complete"] is False
    assert prev["benchmark_index_identity_known"] is None
    assert prev["cash_component_semantics_known"] is None
    assert prev["evidence_status"] == "partial_official_formula"
    assert prev["source_file_count"] == 2
    assert prev["element_change_only"] is True
    assert prev["historical_versions_count"] == 0
    assert prev["canonical_version_count"] == 0
    assert prev["historical_end_date_known"] is False
    # source_file_ids 必须与 HEAD 真实一致
    assert prev["source_file_ids"] == b["source_file_ids"]
    assert prev["unresolved_items"] == b["unresolved_items"]
    # 错误快照另存，不覆盖
    assert f938.get("previous_fields_4403_wrong_4403")


def test_15_current_fields_updated(f938):
    """15. 当前矩阵字段与更新后事实一致。"""
    assert f938["official_documents_count"] == 7
    assert f938["current_contract_available"] is True
    assert f938["current_prospectus_available"] is True
    assert f938["benchmark_formula_complete"] is True
    assert f938["component_weights_complete"] is True
    assert f938["benchmark_index_identity_known"] is True
    assert f938["benchmark_return_type_known"] is False
    assert f938["evidence_status"] == "complete_official_formula"
    assert f938["element_change_only"] is False
    assert f938["historical_prospectus_available"] is False
    assert f938["historical_versions_count"] == 0
    assert f938["canonical_version_count"] == 0


# ---------------------------------------------------------------- 16-19 统计
def test_16_json_markdown_consistent(gp, mx):
    """16. JSON/Markdown 一致。"""
    md = (EVID / "evidence_gap_register.md").read_text(encoding="utf-8")
    assert "3B-6.2.3.4.4.0.4" in md
    assert INPUT_HEAD in md
    for g in gp["gaps"]:
        assert g["gap_id"] in md
    s = gp["summary"]
    assert "**%d**" % s["total_gaps"] in md
    assert "**%d**" % s["active_gaps"] in md
    # 矩阵 MD
    mmd = (EVID / "fund_coverage_matrix.md").read_text(encoding="utf-8")
    assert "3B-6.2.3.4.4.0.4" in mmd
    assert "**%d**" % mx["summary"]["total_official_documents"] in mmd
    assert "previous_fields_4403" in mmd or "基线" in mmd


def test_17_g001_priority_kept(g1):
    """17. G001 历史优先级保留 P0。"""
    assert g1["priority"] == "P0"
    assert g1["status"] == "resolved"


def test_18_active_p0_zero(gp):
    """18. 活动 P0 为 0。"""
    s = gp["summary"]
    assert s["total_gaps"] == 14
    assert s["resolved_gaps"] == 1
    assert s["active_gaps"] == 13
    assert s["active_p0_count"] == 0
    # 历史分布仍含 P0
    assert s["priority_distribution"]["P0"] == 1
    assert s["active_priority_distribution"] == \
        {"P0": 0, "P1": 4, "P2": 2, "P3": 7}


def test_19_other_funds_untouched(mx):
    """19. 其他 14 只基金原始证据不变。"""
    expect = {"110020": 53, "161725": 30, "110022": 61, "161005": 34,
              "012346": 13, "050002": 6, "519066": 4, "001938": 7}
    for f in mx["funds"]:
        if f["fund_code"] == "001938":
            continue
        if f["fund_code"] in expect:
            assert f["official_documents_count"] == expect[f["fund_code"]], \
                f["fund_code"]
        else:
            assert f["official_documents_count"] == 0, f["fund_code"]
        assert "previous_fields_4403" not in f, f["fund_code"]


# ---------------------------------------------------------------- 20-22 保护
def test_20_191_files_sha():
    """20. 191 份历史原始文件 SHA 不变。"""
    prev = json.loads(
        (ROOT / "reports/phase3B6_2_3_4_0_evidence_manifest.json")
        .read_text(encoding="utf-8"))
    files = [x for x in prev["files"] if x["download_ok"]]
    assert len(files) == 191
    for x in files:
        got = hashlib.sha256((ROOT / x["raw_file"]).read_bytes()).hexdigest()
        assert got == x["sha256"], x["raw_file"]


def test_21_12_archives_sha():
    """21. 12 份新增历史归档 SHA 不变。"""
    mf = json.loads((ROOT / "reports/evidence/phase3B6_2_3_4_2_0"
                     / "manifest.json").read_text(encoding="utf-8"))
    assert len(mf["documents"]) == 12
    for d in mf["documents"]:
        got = hashlib.sha256((ROOT / d["raw_file"]).read_bytes()).hexdigest()
        assert got == d["sha256"], d["raw_file"]


def test_22_five_pdfs_sha():
    """22. 5 份 001938 已验收 PDF SHA 不变。"""
    man = json.loads((SRC / "file_manifest.json").read_text(encoding="utf-8"))
    assert len(man["documents"]) == 5
    for d in man["documents"]:
        p = ROOT / d["raw_file"]
        got = hashlib.sha256(p.read_bytes()).hexdigest()
        assert got == d["sha256"], d["key"]
        assert p.read_bytes()[:4] == b"%PDF"


def test_23_versions_events_unchanged():
    """23. 7 个规范化版本和 1 个变更事件不变。"""
    ext = json.loads(
        (ROOT / "reports/evidence/phase3B6_2_3_4_1_0"
         / "benchmark_clause_extraction.json").read_text(encoding="utf-8"))
    assert len(ext["canonical_benchmark_versions"]) == 7
    assert len(ext["benchmark_change_events"]) == 1
    assert ext["benchmark_change_events"][0]["fund_code"] == "161005"
    assert ext["benchmark_change_events"][0]["effective_date_from"] is None


def test_24_no_database_write():
    """24. 数据库写入 0。"""
    import sqlite3
    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        assert conn.execute("pragma integrity_check").fetchone()[0] == "ok"
        assert conn.execute(
            "select count(*) from fund_master").fetchone()[0] == 120
        assert len(conn.execute("pragma foreign_key_check").fetchall()) == 0
        assert conn.execute(
            "select count(*) from benchmark_composite").fetchone()[0] == 15
    finally:
        conn.close()


def test_25_gates_closed():
    """25. 门禁继续关闭。"""
    mf = json.loads((ROOT / "reports/evidence/phase3B6_2_3_4_2_0"
                     / "manifest.json").read_text(encoding="utf-8"))
    g = mf["gates"]
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["benchmark_fully_reproducible"] is False


# ---------------------------------------------------------------- 26 反假
def test_26_no_vacuous_assertion():
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")


def test_26b_no_empty_collection_pass(gp, mx, g1):
    assert len(gp["gaps"]) == 14
    assert len(mx["funds"]) == 15
    assert len(g1["missing_evidence"]) >= 4
    assert len(g1["previous_evidence_state"]) >= 5
    assert g1["path_evidence"]


def test_26c_no_keyword_only(gp, mx, f938):
    """26c. 不靠关键词：核验真实字段关系。"""
    # G007 优先级从 JSON 读，再与文档比对（非固定字符串）
    g7 = [x for x in gp["gaps"] if x["gap_id"] == "G007"][0]
    s = gp["summary"]
    # 活动 P1 数必须等于明细中 P1 的活动缺口数
    act = [g for g in gp["gaps"] if g.get("status") != "resolved"]
    assert s["active_priority_distribution"]["P1"] == sum(
        1 for g in act if g["priority"] == "P1")
    assert g7 in act
    # 快照与当前必须确实不同
    prev = f938["previous_fields_4403"]
    assert prev["official_documents_count"] != \
        f938["official_documents_count"]
    assert prev["evidence_status"] != f938["evidence_status"]
    # 文件类型分布加总 == 文件数
    assert sum(f938["document_kinds"].values()) == \
        f938["official_documents_count"]
