"""阶段3B-6.2.3.4.4.0.4.1 G001 标题与 CHANGELOG 测试补齐专项测试。"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EVID = ROOT / "reports/evidence" / "phase3B6_2_3_4_3_0"
SRC = ROOT / "reports/evidence" / "phase3B6_2_3_4_4_0"
DB = ROOT / "data" / "fund_agent.db"
CHANGELOG = ROOT / "CHANGELOG.md"

INPUT_HEAD = "d8581640b51caea69a09e02fdb92553911119eb8"
PHASE = "3B-6.2.3.4.4.0.4.1"

NEW_TITLE = "完整新旧基准公式已取得（已解决）"
OLD_TITLE = "完整新旧基准公式缺失"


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


# ---------------------------------------------------------------- 1-3 标题
def test_1_title_shows_resolved(g1):
    """1. G001 title 必须明确显示已解决。"""
    t = g1["title"]
    assert t == NEW_TITLE
    assert "已取得" in t and "已解决" in t
    # 不得仍是纯"缺失"表述
    assert t != OLD_TITLE
    assert not t.endswith("缺失")
    # 旧标题必须保留在历史字段
    assert g1.get("title_before_resolved") == OLD_TITLE


def test_2_detail_distinguishes_history_and_resolved(g1):
    """2. detail 必须区分历史缺口与当前已解决。"""
    d = g1["detail"]
    assert "历史缺口" in d
    # 必须用"曾缺失"表示历史，而非现在仍缺失
    assert "曾缺失" in d
    # 必须说明已取得与已补齐
    assert "已" in d and ("已补齐" in d or "已取得" in d)
    # 不得出现"本缺口为...缺失"这种现在时表述
    assert "本缺口为" not in d
    # 旧 detail 保留留痕
    assert g1.get("detail_before_resolved")


def test_3_status_and_priority_kept(g1):
    """3. status 仍 resolved，priority 仍 P0。"""
    assert g1["status"] == "resolved"
    assert g1["priority"] == "P0"
    assert g1["gap_id"] == "G001"
    assert g1["fund_code"] == "001938"


# ---------------------------------------------------------------- 4 证据不变
def test_4_evidence_unchanged(g1):
    """4. 解决证据、5 份 SHA、unknown/null 边界不变。"""
    re_ = g1["resolution_evidence"]
    assert re_["documents_count"] == 5
    files = {d["file"] for d in re_["documents"]}
    assert files == {
        "001938_contract_20261130.pdf",
        "001938_contract_20261030.pdf",
        "001938_prospectus_20261130.pdf",
        "001938_annual_report_2025.pdf",
        "001938_interim_report_2026.pdf",
    }
    # 5 份 SHA 必须与已验收 manifest 一致
    man = json.loads((SRC / "file_manifest.json").read_text(encoding="utf-8"))
    by = {d["key"]: d for d in man["documents"]}
    for d in re_["documents"]:
        key = d["file"].replace("001938_", "").replace(".pdf", "")
        assert key in by, key
        assert d["sha256"] == by[key]["sha256"], key
        p = ROOT / by[key]["raw_file"]
        assert hashlib.sha256(p.read_bytes()).hexdigest() == d["sha256"]

    # 边界不变
    assert g1["manual_path_verified"] is False
    assert g1["manual_review_path_available"] is True
    assert g1["manual_review_completed"] is False
    # 收益口径 unknown
    comps = re_["index_identity"]["components"]
    for c in comps:
        assert c["return_type"] == "unknown", c["name"]
    # 现金基准 null 语义
    assert any("现金" in x for x in [g1.get("unresolved_scope", "")])
    # 旧公式结束日期 null、10-30 合同 unknown 仍在 missing_evidence
    joined = "".join(g1["missing_evidence"])
    assert "结束日期" in joined
    assert "法律适用状态" in joined
    assert "收益口径" in joined
    # 生效日期仍 2026-11-30
    assert re_["effective_date"]["value"] == "2026-11-30"


# ---------------------------------------------------------------- 5-6 CHANGELOG
def _latest_block():
    """定位 CHANGELOG 中最新阶段区块（按标题切分，取第一个匹配块）。"""
    text = CHANGELOG.read_text(encoding="utf-8")
    m = re.search(r"^## .*?%s.*$" % re.escape(PHASE), text, re.M)
    assert m, "CHANGELOG 必须存在本阶段区块"
    start = m.start()
    # 下一个 ## 开头为区块结束
    nxt = re.search(r"^## ", text[m.end():], re.M)
    end = m.end() + nxt.start() if nxt else len(text)
    return text[start:end]


def test_5_g007_changelog_matches_json(gp):
    """5. G007 在 CHANGELOG 最新阶段区块的第4顺位优先级与 JSON 一致。"""
    g7 = [x for x in gp["gaps"] if x["gap_id"] == "G007"][0]
    real = g7["priority"]
    block = _latest_block()
    # 在区块内解析"第4顺位"表格行
    rows = re.findall(
        r"\|\s*(\d)\s*\|\s*`(G\d+)`\s*\|\s*(.+?)\s*\|\s*\*\*(P\d)\*\*\s*\|",
        block)
    assert rows, "最新阶段区块必须包含顺位表格"
    by = {gid: prio for _, gid, _, prio in rows}
    assert "G007" in by, ("区块内缺少 G007 行", rows)
    assert by["G007"] == real, (by["G007"], real)
    # 第4顺位就是 G007
    fourth = [gid for idx, gid, _, _ in rows if idx == "4"]
    assert fourth == ["G007"], fourth


def test_5b_priority_report_matches(gp):
    """5b. 优先级报告第4顺位与 JSON 一致。"""
    g7 = [x for x in gp["gaps"] if x["gap_id"] == "G007"][0]
    t = (EVID / "priority_recommendation.md").read_text(encoding="utf-8")
    m = re.search(
        r"\|\s*4\s*\|\s*`G007`\s*\|\s*多基金汇总\s*\|\s*\*\*(\w+)\*\*\s*\|", t)
    assert m, "优先级报告必须有第4顺位 G007"
    assert m.group(1) == g7["priority"], (m.group(1), g7["priority"])


def test_6_history_not_tampered():
    """6. 历史 CHANGELOG 旧阶段允许保留，不得篡改。"""
    text = CHANGELOG.read_text(encoding="utf-8")
    # 早期阶段记录必须仍在
    for k in ("3B-6.2.3.4.0", "3B-6.2.3.4.1.0", "3B-6.2.3.4.2.0",
              "3B-6.2.3.4.3.0"):
        assert k in text, k
    # 3B-6.2.3.4.4.0.3 阶段区块存在（历史保留）
    assert "3B-6.2.3.4.4.0.3" in text
    # 不得为消除历史 P2 而删改：旧阶段区块仍可含 P2 字样
    # 只要求最新区块与本阶段一致，历史内容不强制修改
    assert text.count(PHASE) >= 1


# ---------------------------------------------------------------- 7-10 一致性
def test_7_json_markdown_consistent(g1):
    """7. JSON/Markdown 一致（标题同步）。"""
    md = (EVID / "evidence_gap_register.md").read_text(encoding="utf-8")
    assert g1["title"] in md, g1["title"]
    assert "历史缺口" in md
    assert "曾缺失" in md
    # 旧标题不得作为当前标题出现在 MD 的 G001 小节标题里
    assert "### G001 " + OLD_TITLE not in md


def test_8_other_funds_untouched(mx):
    """8. 其他基金未修改。"""
    expect = {"110020": 53, "161725": 30, "110022": 61, "161005": 34,
              "012346": 13, "050002": 6, "519066": 4, "001938": 7}
    assert len(mx["funds"]) == 15
    for f in mx["funds"]:
        if f["fund_code"] in expect:
            assert f["official_documents_count"] == expect[f["fund_code"]], \
                f["fund_code"]
        else:
            assert f["official_documents_count"] == 0, f["fund_code"]
    # 矩阵统计不变
    s = mx["summary"]
    assert s["total_official_documents"] == 208
    assert s["total_canonical_versions"] == 10
    assert s["funds_complete_official_formula"] == 8


def test_9_no_database_write():
    """9. 数据库写入 0。"""
    import sqlite3
    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        assert conn.execute("pragma integrity_check").fetchone()[0] == "ok"
        assert conn.execute(
            "select count(*) from fund_master").fetchone()[0] == 120
        assert conn.execute(
            "select count(*) from benchmark_composite").fetchone()[0] == 15
        assert len(conn.execute("pragma foreign_key_check").fetchall()) == 0
    finally:
        conn.close()


def test_10_gates_closed():
    """10. 门禁继续关闭。"""
    mf = json.loads((ROOT / "reports/evidence/phase3B6_2_3_4_2_0"
                     / "manifest.json").read_text(encoding="utf-8"))
    g = mf["gates"]
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["benchmark_fully_reproducible"] is False


# ---------------------------------------------------------------- 保护
def test_10b_protected_files_sha():
    """5 份 + 191 份 + 12 份 SHA 不变。"""
    man = json.loads((SRC / "file_manifest.json").read_text(encoding="utf-8"))
    for d in man["documents"]:
        p = ROOT / d["raw_file"]
        assert hashlib.sha256(p.read_bytes()).hexdigest() == d["sha256"], \
            d["key"]
    prev = json.loads(
        (ROOT / "reports/phase3B6_2_3_4_0_evidence_manifest.json")
        .read_text(encoding="utf-8"))
    files = [x for x in prev["files"] if x["download_ok"]]
    assert len(files) == 191
    for x in files:
        got = hashlib.sha256((ROOT / x["raw_file"]).read_bytes()).hexdigest()
        assert got == x["sha256"], x["raw_file"]
    mf = json.loads((ROOT / "reports/evidence/phase3B6_2_3_4_2_0"
                     / "manifest.json").read_text(encoding="utf-8"))
    assert len(mf["documents"]) == 12
    for d in mf["documents"]:
        got = hashlib.sha256((ROOT / d["raw_file"]).read_bytes()).hexdigest()
        assert got == d["sha256"], d["raw_file"]
    ext = json.loads(
        (ROOT / "reports/evidence/phase3B6_2_3_4_1_0"
         / "benchmark_clause_extraction.json").read_text(encoding="utf-8"))
    assert len(ext["canonical_benchmark_versions"]) == 7
    assert len(ext["benchmark_change_events"]) == 1


# ---------------------------------------------------------------- 反假
def test_11_no_vacuous_assertion():
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")


def test_11b_no_empty_collection_pass(gp, g1):
    assert len(gp["gaps"]) == 14
    assert g1["title"]
    assert g1["detail"]
    block = _latest_block()
    assert len(block) > 200


def test_11c_no_keyword_only(gp):
    """11c. 不靠关键词：核验真实字段关系与区块定位。"""
    # 区块定位必须是真实切片，且不含其它阶段的标题行
    block = _latest_block()
    assert PHASE in block
    # 区块内不应包含更早阶段标题
    assert "阶段3B-6.2.3.4.4.0.3 " not in block
    # JSON 中 G007 优先级必须与活动分布自洽
    g7 = [x for x in gp["gaps"] if x["gap_id"] == "G007"][0]
    act = [g for g in gp["gaps"] if g.get("status") != "resolved"]
    assert g7 in act
    assert gp["summary"]["active_priority_distribution"]["P1"] == sum(
        1 for g in act if g["priority"] == "P1")
    # 标题与 status 的真实对应关系
    g1 = [x for x in gp["gaps"] if x["gap_id"] == "G001"][0]
    assert ("已解决" in g1["title"]) == (g1["status"] == "resolved")
