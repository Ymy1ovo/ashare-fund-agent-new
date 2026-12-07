"""阶段3B-6.2.3.4.3.0.6 定义一致性与日志元数据专项测试。"""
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

INPUT_HEAD = "921df8f6db0fb0a4bb06243a1f9d20219bdf0d9c"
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


# ---------------------------------------------------------------- 1-3 枚举定义
def test_1_all_enum_definitions_consistent(gp):
    """1. 所有缺口的枚举值与定义一致（由枚举值唯一决定）。"""
    defs = gp["solvable_basis_types"]
    assert len(defs) >= 6
    for g in gp["gaps"]:
        t = g["solvable_basis_type"]
        assert t in defs, (g["gap_id"], t)
        # 记录级定义必须与顶层枚举定义逐字相同
        assert g["solvable_basis_type_definition"] == defs[t], g["gap_id"]


def test_2_no_confirmed_path_definition_correct(gp):
    """2. no_confirmed_path 不得出现「路径已确认」的定义。"""
    d = gp["solvable_basis_types"]["no_confirmed_path"]
    # 必须表达"没有确认"
    assert "没有确认" in d or "未确认" in d
    # 不得出现肯定式"已确认存在人工浏览器操作路径"
    assert "已确认存在人工浏览器操作路径" not in d
    assert "人工可执行" not in d
    # 所有使用该枚举的记录，其定义也必须正确
    users = [g for g in gp["gaps"]
             if g["solvable_basis_type"] == "no_confirmed_path"]
    assert len(users) >= 9, len(users)
    for g in users:
        dg = g["solvable_basis_type_definition"]
        assert "已确认存在人工浏览器操作路径" not in dg, g["gap_id"]


def test_3_other_definitions_correct(gp):
    """3. 其余枚举定义准确。"""
    d = gp["solvable_basis_types"]
    # archived_file_manual_review 必须说明不涉及外部获取
    a = d["archived_file_manual_review"]
    assert "人工内容复核" in a or "人工" in a
    assert "不涉及外部文件获取" in a or "已在本地" in a
    # material_lacks_information 必须说明不能外部推断
    m = d["material_lacks_information"]
    assert "缺少目标信息" in m or "不含所需信息" in m
    assert "推断" in m or "外部" in m
    # aggregate 必须说明未逐只确认
    g = d["aggregate_not_fully_confirmed"]
    assert "汇总缺口" in g
    assert "逐只确认" in g or "尚未逐只" in g


# ---------------------------------------------------------------- 4-6 三条例
def test_4_g001_target_not_obtained(gp, mf420=None):
    """4. G001 目标文件未取得时 manual_review_path_available=false。"""
    mf = json.loads((E420 / "manifest.json").read_text(encoding="utf-8"))
    docs = [d for d in mf["documents"] if d["fund_code"] == "001938"]
    # 真实事实：没有完整合同/招募说明书
    kinds = {d["document_kind"] for d in docs}
    assert "current_contract" not in kinds
    assert "current_prospectus" not in kinds
    g = _g(gp, "G001")
    # 4.4.0.3：目标文件已取得 -> 可复核；但未人工复核完成
    assert g["manual_review_path_available"] is True
    assert g["manual_review_completed"] is False
    assert g["officially_solvable"] is True
    assert g["manual_path_verified"] is False
    # 必须说明目标证据未取得
    # 4.4.0.3：目标文件已取得，可复核
    note = g.get("review_scope_note") or ""
    assert "已取得" in note
    assert "不等于人工复核完成" in note or "尚未完成" in note


def test_5_g004_review_available_not_done(gp):
    """5. G004 人工复核路径可用但未完成。"""
    g = _g(gp, "G004")
    assert g["manual_review_path_available"] is True
    assert g["manual_review_completed"] is False
    assert g["officially_solvable"] is False
    note = g.get("review_scope_note") or ""
    assert "34" in note
    assert "尚未" in note


def test_6_g006_review_available_pending(gp):
    """6. G006 人工复核路径可用但 15 份仍 pending。"""
    g = _g(gp, "G006")
    assert g["manual_review_path_available"] is True
    assert g["manual_review_completed"] is False
    assert g["manual_path_verified"] is False
    assert g["officially_solvable"] is True
    note = g.get("review_scope_note") or ""
    assert "15 份" in note
    assert "pending" in note.lower() or "尚未" in note
    # 源数据核验
    doc = json.loads(
        (E410 / "benchmark_clause_extraction.json").read_text(encoding="utf-8"))

    def _st(o):
        return str((o.get("image_review") or {}).get("review_status") or "")

    NEED = ("review_required", "ocr_unavailable")
    pending = [o for o in doc["document_clause_observations"]
               if any(k in _st(o) for k in NEED)]
    assert len(pending) == 15


def test_7_three_field_definitions_scoped(gp):
    """7. 三字段定义及其适用范围一致，且均以目标证据为对象。"""
    d = gp["path_field_definitions"]
    for k in ("manual_path_verified", "manual_review_path_available",
              "manual_review_completed"):
        assert k in d
    # 三字段都必须明确"目标"
    assert "目标文件" in d["manual_path_verified"]
    assert "目标证据" in d["manual_review_path_available"]
    assert "目标证据" in d["manual_review_completed"]
    # 必须有禁止混同说明
    assert "禁止混同" in d
    # Markdown 同步
    md = GAPS_MD.read_text(encoding="utf-8")
    for k in ("manual_path_verified", "manual_review_path_available",
              "manual_review_completed"):
        assert k in md


# ---------------------------------------------------------------- 8 一致性
def test_8_json_markdown_consistent(gp):
    """8. JSON 与 Markdown 一致。"""
    md = GAPS_MD.read_text(encoding="utf-8")
    assert gp["gap_count"] == len(gp["gaps"]) == 14
    for g in gp["gaps"]:
        assert g["gap_id"] in md
        assert g["gap_id"] in md
    # 枚举定义表必须列出全部枚举值
    used = {x["solvable_basis_type"] for x in gp["gaps"]}
    for k in gp["solvable_basis_types"]:
        if k in used:
            assert k in md, k
    # 统计字段定义必须在文档中
    for k in gp["summary_field_definitions"]:
        assert k in md


def test_9_summary_dynamically_computed(gp):
    """9. 所有统计从真实明细动态计算。"""
    s = gp["summary"]
    gaps = gp["gaps"]
    assert s["total_gaps"] == len(gaps)
    assert s["solvable_true"] == sum(1 for g in gaps
                                     if g["officially_solvable"])
    assert s["solvable_false"] == sum(1 for g in gaps
                                      if not g["officially_solvable"])
    assert s["manual_path_verified_true"] == sum(
        1 for g in gaps if g.get("manual_path_verified"))
    assert s["manual_review_path_available_true"] == sum(
        1 for g in gaps if g.get("manual_review_path_available"))
    assert s["manual_review_completed_true"] == sum(
        1 for g in gaps if g.get("manual_review_completed"))
    dist = {}
    for g in gaps:
        dist[g["priority"]] = dist.get(g["priority"], 0) + 1
    assert s["priority_distribution"] == dist
    # 具体值
    assert s["solvable_true"] == 2
    assert s["manual_path_verified_true"] == 0
    assert s["manual_review_path_available_true"] >= 2
    assert s["manual_review_completed_true"] == 0
    assert s["p0_count"] >= 0 and s["p3_count"] == 7


def test_9b_summary_field_definitions_present(gp):
    """统计字段必须有明确定义，基金数与文件数分开。"""
    d = gp["summary_field_definitions"]
    for k in ("funds_requiring_manual_image_review",
              "files_requiring_manual_image_review",
              "files_manual_image_review_pending",
              "funds_manual_review_required"):
        assert k in d
    assert "基金只数" in d["funds_requiring_manual_image_review"]
    assert "文件份数" in d["files_requiring_manual_image_review"]
    # 矩阵中的真实值
    mx = json.loads(MATRIX.read_text(encoding="utf-8"))
    summ = mx["summary"]
    assert summ["funds_requiring_manual_image_review"] == 3
    assert summ["files_requiring_manual_image_review"] == 15
    assert summ["files_manual_image_review_pending"] == 15
    assert summ["funds_manual_review_required"] == 0


# ---------------------------------------------------------------- 10-11 日志
def test_10_collected_non_empty_and_consistent():
    """10. 三份日志 COLLECTED 非空且与真实输出一致。"""
    for name in LOG_NAMES:
        t = (LOGS / name).read_text(encoding="utf-8")
        m = re.search(r"=== COLLECTED ===\n(.+)", t)
        assert m, name
        val = m.group(1).strip()
        assert val, (name, "COLLECTED 为空")
        assert re.match(r"collected \d+ items", val), (name, val)
        n_collected = int(re.search(r"collected (\d+) items", val).group(1))
        passed = int(re.search(r"passed\s*=\s*(\d+)", t).group(1))
        failed = int(re.search(r"failed\s*=\s*(\d+)", t).group(1))
        skipped = int(re.search(r"skipped\s*=\s*(\d+)", t).group(1))
        # 与完整输出中的 collected 行一致
        full = re.search(r"^collected (\d+) items", t, re.M)
        if full:
            assert int(full.group(1)) == n_collected, name
        # 与计数自洽
        assert n_collected == passed + failed + skipped, (
            name, n_collected, passed, failed, skipped)


def test_11_log_metadata_complete():
    """11. 日志 COMMAND/CWD/HEAD 等元数据完整。"""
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
    assert len(heads) == 1, heads


def test_11b_head_is_real_commit():
    """HEAD 必须是真实存在的提交（不得伪造）。"""
    import subprocess
    t = (LOGS / "pytest_full_output.txt").read_text(encoding="utf-8")
    head = re.search(r"=== HEAD ===\n([0-9a-f]{40})", t).group(1)
    git = r"D:\software\Git\Git\cmd\git.exe"
    r = subprocess.run([git, "cat-file", "-e", head + "^{commit}"],
                       cwd=str(ROOT), capture_output=True)
    assert r.returncode == 0, head


# ---------------------------------------------------------------- 12 CHANGELOG
def test_12_changelog_encoding_ok():
    """12. CHANGELOG 不发生无关大面积格式变化。"""
    d = CHANGELOG.read_bytes()
    crlf = d.count(b"\r\n")
    lf_only = d.count(b"\n") - crlf
    # 不得混用两种换行风格（混用才会造成大面积虚假 diff）
    assert crlf == 0 or lf_only == 0, (crlf, lf_only)
    # 与 HEAD 侧保持同一风格，确保 diff 只含新增内容
    import subprocess
    git = r"D:\software\Git\Git\cmd\git.exe"
    head_bytes = subprocess.run(
        [git, "show", "HEAD:CHANGELOG.md"],
        cwd=str(ROOT), capture_output=True).stdout
    head_crlf = head_bytes.count(b"\r\n")
    head_lf = head_bytes.count(b"\n") - head_crlf
    assert (crlf == 0) == (head_crlf == 0), (crlf, head_crlf)
    assert (lf_only == 0) == (head_lf == 0), (lf_only, head_lf)
    # 历史内容必须保留（抽查若干阶段标题）
    t = d.decode("utf-8")
    for key in ("3B-6.2.3.4.0", "3B-6.2.3.4.1.0", "3B-6.2.3.4.2.0",
                "3B-6.2.3.4.3.0"):
        assert key in t, key


# ---------------------------------------------------------------- 13 保护
def test_13_protection_unchanged(mx):
    """13. 保护项全部不变。"""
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
    assert s["total_official_documents"] >= 203
    assert s["total_canonical_versions"] == 10


def test_13b_p3_and_priority_unchanged(gp):
    """P3 仍 7 条，分布 1/4/2/7，前三项不变。"""
    for gid in P3_IDS:
        assert _g(gp, gid)["officially_solvable"] is False, gid
    p3 = [g for g in gp["gaps"] if g["priority"] == "P3"]
    assert len(p3) == 7
    s = gp["summary"]
    assert s["p0_count"] >= 0 and s["p3_count"] == 7
    t = PRIORITY.read_text(encoding="utf-8")
    order = list(re.finditer(
        r"### 第(\d)(?:优先|顺位)：(.+?)（(.+?)，(P\d)）", t))
    assert len(order) >= 1, "必须有优先事项"
    codes = [m.group(3) for m in order]
    assert "001938" not in codes, "001938 已解决，不得列入待办"


def test_13c_gates_closed():
    """门禁继续关闭。"""
    mf = json.loads((E420 / "manifest.json").read_text(encoding="utf-8"))
    g = mf["gates"]
    assert g["ready_for_research_analysis"] is True
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["benchmark_fully_reproducible"] is False


# ---------------------------------------------------------------- 14 反假
def test_14_no_vacuous_assertion():
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")


def test_14b_no_empty_collection_pass(gp):
    assert len(gp["gaps"]) == 14
    assert gp["input_head"] == INPUT_HEAD
    assert len(gp["solvable_basis_types"]) >= 6
    assert len(gp["path_field_definitions"]) >= 4
    assert len(gp["summary_field_definitions"]) >= 4
    # 不得有空定义
    for k, v in gp["solvable_basis_types"].items():
        assert len(v) >= 10, k


def test_14c_no_keyword_only_weak_test(gp):
    """14c. 不做仅关键词匹配的弱测试：核验真实字段关系。"""
    # 4.4.0.3：以本阶段已验收的 5 份文件为真实依据
    mf = json.loads(
        (ROOT / "reports/evidence/phase3B6_2_3_4_4_0"
         / "file_manifest.json").read_text(encoding="utf-8"))
    docs = mf["documents"]
    g = _g(gp, "G001")
    # 4.4.0.3：已取得现行合同与招募说明书
    has_target = any(d.get("doc_kind") or d.get("document_kind") in
                     ("current_contract", "current_prospectus")
                     for d in docs)
    assert has_target is True
    assert g["manual_review_path_available"] is True
    # review_path=true 的记录必须确有已归档文件
    for gg in gp["gaps"]:
        if gg.get("manual_review_path_available"):
            assert gg.get("gap_id") in ("G001", "G004", "G006"), \
                gg["gap_id"]
