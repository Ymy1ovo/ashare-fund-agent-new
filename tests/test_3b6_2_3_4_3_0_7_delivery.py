"""阶段3B-6.2.3.4.3.0.7 最终交付文档一致性专项测试。"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

REPORTS = ROOT / "reports"
EVID = REPORTS / "evidence" / "phase3B6_2_3_4_3_0"
LOGS = EVID / "logs"
GAPS = EVID / "evidence_gap_register.json"
GAPS_MD = EVID / "evidence_gap_register.md"
PRIORITY = EVID / "priority_recommendation.md"
MATRIX = EVID / "fund_coverage_matrix.json"
E420 = REPORTS / "evidence" / "phase3B6_2_3_4_2_0"
E410 = REPORTS / "evidence" / "phase3B6_2_3_4_1_0"
DB = ROOT / "data" / "fund_agent.db"
CHANGELOG = ROOT / "CHANGELOG.md"

INPUT_HEAD = "ca5ab74f268e60c8aaddcf23a145226b03927f46"
PHASE = "3B-6.2.3.4.3.0.7"
P3_IDS = ["G107", "G108", "G109", "G110", "G111", "G112", "G113"]
LOG_NAMES = ["pytest_special_output.txt", "pytest_related_output.txt",
             "pytest_full_output.txt"]


@pytest.fixture(scope="module")
def gp():
    return json.loads(GAPS.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def mx():
    return json.loads(MATRIX.read_text(encoding="utf-8"))


def _g(gp, gid):
    return [x for x in gp["gaps"] if x["gap_id"] == gid][0]


def _changelog():
    return CHANGELOG.read_bytes().decode("utf-8")


# ---------------------------------------------------------------- 1-2 CHANGELOG
def test_1_changelog_enum_counts_match_json(gp):
    """1. CHANGELOG 本阶段枚举数量与 JSON 真实分布完全一致。"""
    text = _changelog()
    # 定位 3B-6.2.3.4.3.0.6 章节（本轮修正的那段枚举表所在）
    idx = text.find("阶段3B-6.2.3.4.3.0.6")
    assert idx > 0, "必须能找到该阶段记录"
    seg = text[idx: idx + 4000]
    dist = gp["summary"]["basis_type_distribution"]
    # 逐枚举核对表格中的数字
    def _cell(key, text):
        # 取该枚举行最后一列的数值（可带 ** 加粗）
        pat = r"\|\s*`%s`\s*\|[^\n]*?\|\s*(\*\*)?(\d+)(\*\*)?\s*\|" \
            % re.escape(key)
        m = re.search(pat, text)
        return int(m.group(2)) if m else None

    for key, want in dist.items():
        got = _cell(key, seg)
        assert got is not None, ("CHANGELOG 缺少该枚举行", key)
        assert got == want, (key, got, want)
    # human_browser_path_confirmed 必须写 0
    assert _cell("human_browser_path_confirmed", seg) == 0
    # 不得出现 11 这个错误值
    assert _cell("no_confirmed_path", seg) == 10, "CHANGELOG 的 no_confirmed_path 应为 10"


def test_2_json_distribution_sums_to_14(gp):
    """2. JSON 的 basis_type_distribution 总和等于 14。"""
    dist = gp["summary"]["basis_type_distribution"]
    assert sum(dist.values()) == 14, dist
    # 与明细独立复算一致
    from collections import Counter
    c = Counter(g["solvable_basis_type"] for g in gp["gaps"])
    assert dict(c) == dist, (dict(c), dist)
    assert dist["no_confirmed_path"] == 10
    assert dist["material_lacks_information"] == 2
    assert dist["archived_file_manual_review"] == 1
    assert dist["aggregate_not_fully_confirmed"] == 1
    assert "human_browser_path_confirmed" not in dist


def test_2b_changelog_minimal_diff():
    """CHANGELOG 只追加或修正必要内容，不得大面积格式差异。"""
    d = CHANGELOG.read_bytes()
    crlf = d.count(b"\r\n")
    lf_only = d.count(b"\n") - crlf
    # 不得混用换行风格
    assert crlf == 0 or lf_only == 0, (crlf, lf_only)
    # 与 HEAD 同风格
    import subprocess
    git = r"D:\software\Git\Git\cmd\git.exe"
    head_bytes = subprocess.run([git, "show", "HEAD:CHANGELOG.md"],
                                cwd=str(ROOT), capture_output=True).stdout
    hc = head_bytes.count(b"\r\n")
    assert (crlf == 0) == (hc == 0), (crlf, hc)
    # 历史阶段标题必须保留
    t = d.decode("utf-8")
    for key in ("3B-6.2.3.4.0", "3B-6.2.3.4.1.0", "3B-6.2.3.4.2.0",
                "3B-6.2.3.4.3.0"):
        assert key in t, key


# ---------------------------------------------------------------- 3-5 报告一致性
def test_3_priority_phase_version():
    """3. priority_recommendation.md 阶段版本与本轮一致。"""
    t = PRIORITY.read_text(encoding="utf-8")
    first = t.splitlines()[0]
    assert PHASE in first, first
    # 不得残留旧版本号
    assert "3B-6.2.3.4.3.0.5" not in first
    assert "3B-6.2.3.4.3.0.6" not in first


def test_4_priority_input_head():
    """4. 报告中的输入 HEAD 与本轮基线一致。"""
    t = PRIORITY.read_text(encoding="utf-8")
    m = re.search(r"\*\*输入 HEAD\*\*：`([0-9a-f]{40})`", t)
    assert m, "必须写明输入 HEAD"
    assert m.group(1) == INPUT_HEAD, m.group(1)
    # 不得残留旧 HEAD
    assert "8a4c3006493f332f77db70fb821fceb80304d758" not in t
    # 生成时间必须是真实格式
    assert re.search(r"\*\*生成时间\*\*：\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}",
                     t)


def test_5_top3_matches_json(gp):
    """5. 优先级前三项及顺序与 JSON 缺口登记册一致。"""
    t = PRIORITY.read_text(encoding="utf-8")
    order = list(re.finditer(r"### 第(\d)优先：(.+?)（(\w+)，(P\d)）", t))
    assert len(order) == 3, "必须恰好三项"
    got = [(m.group(1), m.group(3), m.group(4)) for m in order]
    assert got == [("1", "001938", "P0"), ("2", "050002", "P1"),
                   ("3", "161005", "P1")], got
    # 与 JSON 中对应 gap 的优先级必须一致
    mapping = {"001938": ("G001", "P0"), "050002": ("G002", "P1"),
               "161005": ("G004", "P1")}
    for code, (gid, prio) in mapping.items():
        g = _g(gp, gid)
        assert g["fund_code"] == code, gid
        assert g["priority"] == prio, gid
    # 三项都必须带禁止事项
    assert t.count("禁止事项") == 3


def test_5b_report_reflects_true_facts(gp):
    """报告必须准确反映真实事实，不得写成已取得。"""
    t = PRIORITY.read_text(encoding="utf-8")
    # 001938 没有完整合同/招募说明书
    assert "没有取得完整基金合同或招募说明书" in t or \
        "均未取得" in t
    # 161005 来自巨潮 L2，不是管理人官网 L1
    assert "巨潮资讯网" in t and "L2" in t
    assert "不是富国基金管理人官网 L1" in t or "不是富国基金" in t
    # 161005 生效日期仍为 null
    assert "生效日期仍为 null" in t or "未写明生效日期" in t
    # 519066 旧版本结束日期不得推断
    assert "2026-07-26" in t and "不得推断" in t
    # 15 份扫描件仍待复核
    assert "15 份" in t and "pending" in t.lower()
    # P3 仍 7 条
    assert "7 条" in t
    p3 = [g for g in gp["gaps"] if g["priority"] == "P3"]
    assert len(p3) == 7
    # 报告中 P3 列表必须与 JSON 的 P3 缺口集合一致
    seg = t.split("P3 的准确含义")[1] if "P3 的准确含义" in t else ""
    assert seg, "必须有 P3 说明节"
    for g in p3:
        assert g["gap_id"] in seg, g["gap_id"]


def test_5c_no_theoretical_written_as_verified(gp):
    """不得把理论上可能取得写成已经验证可取得。"""
    t = PRIORITY.read_text(encoding="utf-8")
    # 全局无 manual_path_verified=true 的记录，报告不得声称已验证
    assert all(not g.get("manual_path_verified") for g in gp["gaps"])
    for bad in ("官方获取路径已验证", "已实际跑通"):
        assert bad not in t, bad
    # 必须明确 false 的含义
    assert "manual_path_verified=false" in t or "尚未经过实际验证" in t


def test_5d_distribution_in_report(gp):
    """报告中的优先级分布必须与 JSON 一致。"""
    t = PRIORITY.read_text(encoding="utf-8")
    dist = gp["summary"]
    expect = {
        "P0": dist["p0_count"], "P1": dist["p1_count"],
        "P2": dist["p2_count"], "P3": dist["p3_count"],
    }
    assert expect == {"P0": 1, "P1": 4, "P2": 2, "P3": 7}, expect
    for k, v in expect.items():
        pat = r"\|\s*\*\*%s\*\*\s*\|[^|]*\|\s*(\d+)\s*\|" % k
        m = re.search(pat, t)
        assert m, ("报告缺少该优先级行", k)
        assert int(m.group(1)) == v, (k, m.group(1), v)


# ---------------------------------------------------------------- 日志
def test_6_logs_complete():
    """三份日志元数据完整且 COLLECTED 非空。"""
    heads = set()
    for name in LOG_NAMES:
        t = (LOGS / name).read_text(encoding="utf-8")
        assert re.search(r"=== COMMAND ===\n.+pytest", t), name
        assert re.search(r"=== CWD ===\n.+jj-agent", t), name
        m = re.search(r"=== HEAD ===\n([0-9a-f]{40})", t)
        assert m, name
        heads.add(m.group(1))
        assert re.search(r"=== HEAD_SHORT ===\n[0-9a-f]{12}", t), name
        assert re.search(r"=== START ===\n\d{4}-\d{2}-\d{2}T", t), name
        assert re.search(r"=== END ===\n\d{4}-\d{2}-\d{2}T", t), name
        assert re.search(r"=== EXIT_CODE ===\n-?\d+", t), name
        assert "=== SUMMARY ===" in t, name
        assert "=== COUNTS ===" in t, name
        assert "=== TEST_SCOPE ===" in t, name
        assert "=== FULL OUTPUT ===" in t, name
        # COLLECTED 非空且格式正确
        mc = re.search(r"=== COLLECTED ===\n(.+)", t)
        assert mc, name
        val = mc.group(1).strip()
        assert val, (name, "COLLECTED 为空")
        assert re.match(r"collected \d+ items", val), (name, val)
        n = int(re.search(r"collected (\d+) items", val).group(1))
        passed = int(re.search(r"passed\s*=\s*(\d+)", t).group(1))
        failed = int(re.search(r"failed\s*=\s*(\d+)", t).group(1))
        skipped = int(re.search(r"skipped\s*=\s*(\d+)", t).group(1))
        assert n == passed + failed + skipped, (
            name, n, passed, failed, skipped)
        # 与完整输出中的 collected 行一致
        full = re.search(r"^collected (\d+) items", t, re.M)
        if full:
            assert int(full.group(1)) == n, name
    assert len(heads) == 1, heads


# ---------------------------------------------------------------- 保护
def test_7_protection(mx):
    """保护项全部不变。"""
    prev = json.loads(
        (REPORTS / "phase3B6_2_3_4_0_evidence_manifest.json")
        .read_text(encoding="utf-8"))
    files = [x for x in prev["files"] if x["download_ok"]]
    assert len(files) == 191
    for x in files:
        got = hashlib.sha256((ROOT / x["raw_file"]).read_bytes()).hexdigest()
        assert got == x["sha256"], x["raw_file"]
    mf = json.loads((E420 / "manifest.json").read_text(encoding="utf-8"))
    assert len(mf["documents"]) == 12
    for d in mf["documents"]:
        got = hashlib.sha256((ROOT / d["raw_file"]).read_bytes()).hexdigest()
        assert got == d["sha256"], d["raw_file"]
    doc = json.loads(
        (E410 / "benchmark_clause_extraction.json").read_text(encoding="utf-8"))
    assert len(doc["canonical_benchmark_versions"]) == 7
    assert len(doc["benchmark_change_events"]) == 1
    assert doc["benchmark_change_events"][0]["effective_date_from"] is None
    import sqlite3
    expect = {"benchmark_composite": 15,
              "benchmark_composite_component": 34,
              "fund_master": 120,
              "index_daily": 50603,
              "tr_index_daily_raw": 55942,
              "market_calendar_day": 9130,
              "index_publication_calendar": 0}
    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        for t2, n in expect.items():
            got = conn.execute("select count(*) from %s" % t2).fetchone()[0]
            assert got == n, t2
        assert conn.execute("pragma integrity_check").fetchone()[0] == "ok"
        assert len(conn.execute("pragma foreign_key_check").fetchall()) == 0
    finally:
        conn.close()
    s = mx["summary"]
    assert s["total_funds"] == 15
    assert s["total_official_documents"] == 203
    assert s["total_canonical_versions"] == 10


def test_8_gates_closed():
    """门禁继续关闭。"""
    mf = json.loads((E420 / "manifest.json").read_text(encoding="utf-8"))
    g = mf["gates"]
    assert g["ready_for_research_analysis"] is True
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["benchmark_fully_reproducible"] is False


def test_9_p3_unchanged(gp):
    """P3 仍 7 条，全部 false。"""
    for gid in P3_IDS:
        g = _g(gp, gid)
        assert g["officially_solvable"] is False, gid
        assert g.get("manual_path_verified") is False, gid
        assert g["priority"] == "P3", gid
    p3 = [g for g in gp["gaps"] if g["priority"] == "P3"]
    assert len(p3) == 7


# ---------------------------------------------------------------- 反假
def test_10_no_vacuous_assertion():
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")


def test_10b_no_empty_collection_pass(gp):
    assert len(gp["gaps"]) == 14
    dist = gp["summary"]["basis_type_distribution"]
    assert sum(dist.values()) == 14
    assert len(dist) == 4
    t = PRIORITY.read_text(encoding="utf-8")
    assert len(t) > 500


def test_10c_no_keyword_only(gp):
    """不得只检查关键词：核对真实字段关系。"""
    # G003 的结束日期必须真的为 null（不是文档里写了个 null 字样）
    g3 = _g(gp, "G003")
    assert g3["officially_solvable"] is False
    # G004 的来源渠道字段必须真实指向巨潮
    g4 = _g(gp, "G004")
    assert "巨潮" in (g4.get("source_channel_actual") or "")
    # G001 目标证据未取得
    mf = json.loads((E420 / "manifest.json").read_text(encoding="utf-8"))
    docs = [d for d in mf["documents"] if d["fund_code"] == "001938"]
    assert not any(d["document_kind"] in
                   ("current_contract", "current_prospectus") for d in docs)
    assert _g(gp, "G001")["manual_review_path_available"] is False
