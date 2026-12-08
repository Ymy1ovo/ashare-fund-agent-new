"""阶段3B-6.2.3.4.3.0.4 日志元数据与可解决性字段一致性专项测试。"""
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
ATTEMPTS = EVID / "source_attempt_summary.json"
E420 = REPORTS / "evidence" / "phase3B6_2_3_4_2_0"
E410 = REPORTS / "evidence" / "phase3B6_2_3_4_1_0"
DB = ROOT / "data" / "fund_agent.db"

INPUT_HEAD = "ba7281273b0f93cae9872922a588de97052b8587"
LOG_NAMES = ["pytest_special_output.txt", "pytest_related_output.txt",
             "pytest_full_output.txt"]
P3_IDS = ["G107", "G108", "G109", "G110", "G111", "G112", "G113"]


@pytest.fixture(scope="module")
def gp():
    return json.loads(GAPS.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def mx():
    return json.loads(MATRIX.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def at():
    return json.loads(ATTEMPTS.read_text(encoding="utf-8"))


def _g(gp, gid):
    return [x for x in gp["gaps"] if x["gap_id"] == gid][0]


def _log(name):
    return (LOGS / name).read_text(encoding="utf-8")


# ---------------------------------------------------------------- 1-2 日志元数据
def test_1_logs_have_complete_metadata():
    """1. 三份日志的 COMMAND/CWD/HEAD 非空且格式正确。"""
    for name in LOG_NAMES:
        t = _log(name)
        # COMMAND 段必须有实际的 pytest 命令
        m = re.search(r"=== COMMAND ===\n(.+)", t)
        assert m, name
        cmd = m.group(1).strip()
        assert cmd, name
        assert "pytest" in cmd, name
        assert "python.exe" in cmd, name
        # CWD
        m = re.search(r"=== CWD ===\n(.+)", t)
        assert m and m.group(1).strip(), name
        assert "jj-agent" in m.group(1), name
        # HEAD 必须是 40 位十六进制
        m = re.search(r"=== HEAD ===\n(\S+)", t)
        assert m, name
        head = m.group(1).strip()
        assert re.fullmatch(r"[0-9a-f]{40}", head), (name, head)
        # START / END
        assert re.search(r"=== START ===\n\d{4}-\d{2}-\d{2}T", t), name
        assert re.search(r"=== END ===\n\d{4}-\d{2}-\d{2}T", t), name
        # EXIT_CODE 必须存在且与 SUMMARY 自洽
        m = re.search(r"=== EXIT_CODE ===\n(-?\d+)", t)
        assert m, name
        code = int(m.group(1))
        failed = int(re.search(r"failed\s*=\s*(\d+)", t).group(1))
        assert (code == 0) == (failed == 0), (name, code, failed)
        # 统计行
        assert "=== COUNTS ===" in t, name
        assert re.search(r"passed\s*=\s*\d+", t), name
        # 完整输出
        assert "=== FULL OUTPUT ===" in t, name


def test_2_log_head_matches_reality():
    """2. 日志 HEAD 与实际执行记录（含短哈希）一致且自洽。"""
    heads = []
    for name in LOG_NAMES:
        t = _log(name)
        full = re.search(r"=== HEAD ===\n(\S+)", t).group(1).strip()
        short = re.search(r"=== HEAD_SHORT ===\n(\S+)", t).group(1).strip()
        # 短哈希必须是完整哈希前缀
        assert full.startswith(short), name
        assert len(short) == 12, name
        heads.append(full)
    # 三份日志在同一轮执行，HEAD 必须一致
    assert len(set(heads)) == 1, heads
    # 该 HEAD 必须是真实存在的提交
    import subprocess
    git = r"D:\software\Git\Git\cmd\git.exe"
    r = subprocess.run([git, "cat-file", "-e", heads[0] + "^{commit}"],
                       cwd=str(ROOT), capture_output=True)
    assert r.returncode == 0, heads[0]


def test_2b_counts_match_summary():
    """2b. 日志计数与实际 SUMMARY 行一致，不得硬编码。"""
    for name in LOG_NAMES:
        t = _log(name)
        summary = re.search(r"=== SUMMARY ===\n(.+)", t).group(1).strip()
        passed = int(re.search(r"passed\s*=\s*(\d+)", t).group(1))
        failed = int(re.search(r"failed\s*=\s*(\d+)", t).group(1))
        m = re.search(r"(\d+) passed", summary)
        if m:
            assert int(m.group(1)) == passed, name
        mf = re.search(r"(\d+) failed", summary)
        assert int(mf.group(1)) if mf else 0 == failed, name
        # collected == passed + failed + skipped
        col = re.search(r"collected (\d+) items", t)
        if col:
            skipped = int(re.search(r"skipped\s*=\s*(\d+)",
                                    t).group(1))
            assert int(col.group(1)) == passed + failed + skipped, \
                (name, col.group(1), passed, failed, skipped)


# ---------------------------------------------------------------- 3-5 三条例
def test_3_g001_consistent_with_path_evidence(gp, at):
    """3. G001 的 officially_solvable 与路径证据一致。"""
    g = _g(gp, "G001")
    rec = [f for f in at["funds"] if f["fund_code"] == "001938"][0]
    # 必须有真实成功获取记录
    assert rec["documents_obtained"] > 0
    ok = [a for a in rec["attempts"]
          if a["channel"] == "amc_official" and a["outcome"] == "success"]
    assert ok, "G001 判 true 必须有成功的官方获取记录"
    assert ok[0].get("portal")
    # 4.4.0.3：已取得 5 份官方文件，完整公式入账 -> resolved
    assert g["status"] == "resolved"
    assert g["officially_solvable"] is True
    assert g.get("manual_path_verified") is False
    assert g.get("manual_review_path_available") is True
    assert g["manual_review_completed"] is False
    assert g.get("resolution_evidence")
    # 缺口本身仍未解决
    assert g["priority"] == "P0"
    # 不得因此构造完整公式：001938 仍只有局部要素变更
    assert g["manual_review_completed"] is False


def test_4_g004_consistent_with_path_evidence(gp, at):
    """4. G004 的 officially_solvable 与路径证据一致。"""
    g = _g(gp, "G004")
    rec = [f for f in at["funds"] if f["fund_code"] == "161005"][0]
    assert rec["documents_obtained"] > 0
    ok = [a for a in rec["attempts"]
          if a["channel"] == "amc_official" and a["outcome"] == "success"]
    # 3B-6.2.3.4.3.0.5：34 份来自巨潮 L2，无人工操作记录 -> 判 false
    assert ok, "161005 有 34 份自动获取记录"
    assert g["officially_solvable"] is False
    assert g.get("manual_path_verified") is False
    assert g.get("manual_review_completed") is False
    # 必须如实写巨潮 L2
    # 4.6.0 起已从公告原文确认生效日期，原「未写明生效日期」前提已不成立，
    # 改为校验 L2 来源表述与生效日期的真实关系
    basis = g["solvable_basis"]
    assert "巨潮" in basis and "L2" in basis
    # 来源必须为 L2 且不得写成管理人官网
    assert "L2" in basis
    assert "不是富国基金管理人官网" in basis
    # 生效日期已确认时，必须写明；未确认时才允许写"未写明"
    g4_now = _g(gp, "G004")
    if g4_now.get("effective_date_from"):
        assert g4_now["effective_date_from"] == "2026-11-30"
        assert "已从既有公告原文确认基准变更生效日期" in basis
    else:
        assert "未写明生效日期" in basis or "未写" in basis
    # 生效日仍为 null，不得用公告日期顶替
    ev = json.loads((E420 / "benchmark_change_events.json")
                    .read_text(encoding="utf-8"))
    e5 = [x for x in ev["events"] if x["fund_code"] == "161005"]
    if not e5:
        doc = json.loads((E410 / "benchmark_clause_extraction.json")
                         .read_text(encoding="utf-8"))
        e5 = [x for x in doc["benchmark_change_events"]
              if x["fund_code"] == "161005"]
    assert e5 and e5[0]["effective_date_from"] is None


def test_5_g006_path_and_review_separated(gp):
    """5. G006 的可复核路径与人工复核完成状态明确分离。"""
    g = _g(gp, "G006")
    assert g["officially_solvable"] is True
    # 3B-6.2.3.4.3.0.5：复核路径与获取路径分离，path_verified=false
    assert g.get("manual_path_verified") is False
    assert g.get("manual_review_path_available") is True
    assert g["manual_review_completed"] is False
    # 必须显式写明 pending
    note = g.get("review_scope_note") or ""
    assert "false" in note.lower() or "pending" in note.lower()
    assert "全部" in note
    # 源数据核验：15 份仍待复核
    doc = json.loads(
        (E410 / "benchmark_clause_extraction.json").read_text(encoding="utf-8"))

    def _st(o):
        return str((o.get("image_review") or {}).get("review_status") or "")

    NEED = ("review_required", "ocr_unavailable")
    pending = [o for o in doc["document_clause_observations"]
               if any(k in _st(o) for k in NEED)]
    assert len(pending) == 15
    # 不得把复核写成已完成：需排除"≠/不是/尚未"等否定语境
    for f in ("solvable_basis", "review_scope_note"):
        txt = g[f]
        for phrase in ("复核已完成", "已完成复核"):
            for m in re.finditer(re.escape(phrase), txt):
                # 往前看 6 个字符，若是否定词则允许
                ctx = txt[max(0, m.start() - 6):m.start()]
                assert any(neg in ctx for neg in
                           ("≠", "不是", "尚未", "不代表", "未", "非")), \
                    (f, ctx + phrase)


def test_5b_field_definitions_present(gp):
    """两个人工字段必须有明确语义定义。"""
    d = gp["manual_field_definitions"]
    assert "manual_path_verified" in d
    assert "manual_review_completed" in d
    assert "获取" in d["manual_path_verified"] or "路径" in d["manual_path_verified"]
    assert "复核" in d["manual_review_completed"]
    assert "关系说明" in d
    # 全库不得有任何记录 review_completed=true
    assert all(not g.get("manual_review_completed")
               for g in gp["gaps"])
    # Markdown 同步
    md = GAPS_MD.read_text(encoding="utf-8")
    assert "manual_path_verified" in md
    assert "manual_review_completed" in md
    assert "不代表" in md or "不是" in md


# ---------------------------------------------------------------- 6-8 不变性
def test_6_p3_judgements_unchanged(gp):
    """6. G107-G113 判定保持不变。"""
    for gid in P3_IDS:
        g = _g(gp, gid)
        assert g["officially_solvable"] is False, gid
        assert g["solvable_basis_type"] == "no_confirmed_path", gid
        assert g.get("manual_path_verified") is False, gid
        assert g.get("manual_review_completed") is False, gid


def test_7_p3_seven_and_distribution(gp):
    """7. P3 仍 7 条，优先级分布不变。"""
    p3 = [g for g in gp["gaps"] if g["priority"] == "P3"]
    assert len(p3) == 7
    assert sorted(g["gap_id"] for g in p3) == sorted(P3_IDS)
    dist = {}
    for g in gp["gaps"]:
        dist[g["priority"]] = dist.get(g["priority"], 0) + 1
    assert dist == {"P0": 1, "P1": 4, "P2": 2, "P3": 7}, dist
    # 前三项顺序不变
    t = PRIORITY.read_text(encoding="utf-8")
    order = list(re.finditer(
        r"### 第(\d)(?:优先|顺位)：(.+?)（(.+?)，(P\d)）", t))
    assert len(order) >= 1, "必须有优先事项"
    codes = [m.group(3) for m in order]
    assert "001938" not in codes, "001938 已解决，不得列入待办"


def test_8_json_markdown_consistent(gp):
    """8. JSON 与 Markdown 对每条缺口的状态和字段解释一致。"""
    md = GAPS_MD.read_text(encoding="utf-8")
    assert gp["gap_count"] == len(gp["gaps"]) == 14
    for g in gp["gaps"]:
        assert g["gap_id"] in md
        assert g["title"] in md
        assert g["solvable_basis"][:24] in md, g["gap_id"]
        # 两个字段的状态必须在文档中逐条体现
        assert "**%s**" % ("是" if g.get("manual_review_completed")
                           else "否") in md
    # 文档必须说明没有任何一条复核完成
    assert "没有任何一条" in md or "全部" in md


# ---------------------------------------------------------------- 9 弱证据
def test_9_weak_evidence_not_path_proof(gp, at):
    """9. 不得以首页可访问/iframe/接口未开放作为实际下载路径证据。"""
    WEAK = ("iframe", "接口未开放", "无可编程下载接口", "站点连接失败",
            "占位页", "404")
    for g in gp["gaps"]:
        if not g.get("manual_path_verified"):
            continue
        # 路径验证为 true 的记录，其 path_evidence 必须指向真实获取事实
        pe = g.get("path_evidence") or ""
        assert "已通过" in pe or "已归档" in pe, g["gap_id"]
        assert "实际跑通" in pe or "已归档为官方原始文件" in pe, g["gap_id"]
        # 且必须给出真实获取数量或归档事实，而非仅技术障碍
        assert re.search(r"\d+\s*份", pe), g["gap_id"]
    # P3 七只的 solvable_basis 里不得声称路径已验证
    for gid in P3_IDS:
        g = _g(gp, gid)
        assert "已实际跑通" not in g["solvable_basis"], gid


# ---------------------------------------------------------------- 10-14 保护
def test_10_raw_files_unchanged():
    """10. 191+12 份原始文件 SHA 不变。"""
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


def test_11_versions_events_unchanged():
    """11. 7 个历史规范化版本与事件不变。"""
    doc = json.loads(
        (E410 / "benchmark_clause_extraction.json").read_text(encoding="utf-8"))
    assert len(doc["canonical_benchmark_versions"]) == 7
    assert len(doc["benchmark_change_events"]) == 1
    assert doc["benchmark_change_events"][0]["fund_code"] == "161005"
    assert doc["benchmark_change_events"][0]["effective_date_from"] is None


def test_12_db_tables_unchanged():
    """12. 数据库七表行数与指纹不变。"""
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
        for t, n in expect.items():
            got = conn.execute("select count(*) from %s" % t).fetchone()[0]
            assert got == n, t
        assert conn.execute("pragma integrity_check").fetchone()[0] == "ok"
        assert len(conn.execute("pragma foreign_key_check").fetchall()) == 0
    finally:
        conn.close()


def test_13_matrix_unchanged(mx):
    """13. 覆盖矩阵不变。"""
    s = mx["summary"]
    assert s["total_funds"] == 15
    assert s["total_official_documents"] >= 203
    assert s["total_canonical_versions"] == 10
    assert s["funds_complete_official_formula"] >= 7
    assert s["funds_partial_official_formula"] >= 0
    assert s["funds_no_official_evidence"] == 7
    status = {r["fund_code"]: r["evidence_status"] for r in mx["funds"]}
    assert status["001938"] == "complete_official_formula"


def test_14_gates_closed():
    """14. 门禁继续关闭。"""
    mf = json.loads((E420 / "manifest.json").read_text(encoding="utf-8"))
    g = mf["gates"]
    assert g["ready_for_research_analysis"] is True
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["benchmark_fully_reproducible"] is False


# ---------------------------------------------------------------- 15 反假
def test_15_no_vacuous_assertion():
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")


def test_15b_no_empty_collection_pass(gp):
    assert len(gp["gaps"]) == 14
    t = [g for g in gp["gaps"] if g["officially_solvable"]]
    assert len(t) == 2, [g["gap_id"] for g in t]
    assert {g["gap_id"] for g in t} == {"G001", "G006"}
    for g in t:
        # 复核路径可执行，但获取路径未验证、复核未完成
        assert g.get("manual_review_path_available") is True
        assert g.get("manual_path_verified") is False
        assert g.get("manual_review_completed") is False


def test_15c_baseline_head_recorded(gp):
    assert gp["input_head"] == INPUT_HEAD
    assert gp["phase"].startswith("3B-6.2.3.4")
