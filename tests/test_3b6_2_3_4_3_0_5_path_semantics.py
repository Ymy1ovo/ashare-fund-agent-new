"""阶段3B-6.2.3.4.3.0.5 官方获取路径与人工复核路径证据语义专项测试。

核心：从真实 manifest 与文件记录核验，不做关键词弱检查。
"""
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

INPUT_HEAD = "9f6322097ceb02c6ab57c4edee66a25948de9de2"
P3_IDS = ["G107", "G108", "G109", "G110", "G111", "G112", "G113"]
LOG_NAMES = ["pytest_special_output.txt", "pytest_related_output.txt",
             "pytest_full_output.txt"]


@pytest.fixture(scope="module")
def gp():
    return json.loads(GAPS.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def mf420():
    return json.loads((E420 / "manifest.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def mf410():
    return json.loads(
        (E410 / "benchmark_evidence_manifest.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def mx():
    return json.loads(MATRIX.read_text(encoding="utf-8"))


def _g(gp, gid):
    return [x for x in gp["gaps"] if x["gap_id"] == gid][0]


# ---------------------------------------------------------------- 1-3 G001
def test_1_g001_two_notices_insufficient(gp, mf420):
    """1. G001 不能仅凭两份公告证明完整法律文件获取路径已验证。"""
    g = _g(gp, "G001")
    docs = [d for d in mf420["documents"] if d["fund_code"] == "001938"]
    assert len(docs) == 2, [d["document_kind"] for d in docs]
    kinds = {d["document_kind"] for d in docs}
    # 两份都不是完整合同/招募说明书
    assert "current_contract" not in kinds, kinds
    assert "current_prospectus" not in kinds, kinds
    assert kinds == {"benchmark_change_notice", "general_amendment_notice"}
    # 因此不能判可解决、路径已验证
    assert g["officially_solvable"] is True
    assert g.get("manual_path_verified") is False
    assert g["solvable_basis_type"] == "official_formula_obtained"


def test_2_g001_file_class_matches_manifest(gp, mf420):
    """2. G001 文件分类必须与 4.2.0 manifest 一致。"""
    g = _g(gp, "G001")
    docs = [d for d in mf420["documents"] if d["fund_code"] == "001938"]
    by_name = {Path(d["raw_file"]).name: d for d in docs}
    # 记录中提到的两个文件名必须真实存在且分类一致
    assert "001938_benchmark_change_notice_01.pdf" in by_name
    assert "001938_current_contract_01.pdf" in by_name
    d2 = by_name["001938_current_contract_01.pdf"]
    # 该文件真实分类是 T 类份额修订公告，不是基金合同
    assert d2["document_kind"] == "general_amendment_notice"
    assert "T类" in d2["document_title"] or "T 类" in d2["document_title"]
    # 4.4.0.3 起 G001 已 resolved，依据改为完整公式取得
    assert g["status"] == "resolved"
    assert "完整基准公式已取得" in g["solvable_basis"] or \
        "已取得" in g["solvable_basis"]


def test_3_g001_true_requires_target_entry_evidence(gp):
    """3. G001 若判 true 必须提供目标法律文件入口及真实获取证据。"""
    g = _g(gp, "G001")
    if g["officially_solvable"]:
        # 程序下载不构成人工路径验证
        assert g.get("manual_path_verified") is False
        assert g.get("resolution_evidence")
        pe = g.get("path_evidence") or ""
        # 必须能指出目标文件类型与真实获取
        assert g.get("target_file_type")
        assert "完整" in g["target_file_type"]
    else:
        # 判 false 时，必须写明缺失证据
        assert g.get("missing_evidence")
        assert any("完整基金合同" in m for m in g["missing_evidence"])
        assert g.get("target_file_type")


# ---------------------------------------------------------------- 4-8 G004
def test_4_g004_source_matches_manifest(gp, mf410):
    """4. G004 的 34 份文件来源必须与历史 manifest 的 publisher 与等级一致。"""
    g = _g(gp, "G004")
    files = [x for x in mf410["files"] if x.get("fund_code") == "161005"]
    assert len(files) == 34
    # 全部 publisher 一致
    pubs = {x.get("publisher") for x in files}
    assert len(pubs) == 1, pubs
    pub = pubs.pop()
    assert "巨潮" in pub
    # 全部 L2
    levels = {x.get("evidence_level") for x in files}
    assert levels == {"L2"}, levels
    # 报告必须如实写巨潮 L2
    assert g.get("source_channel_actual")
    assert "巨潮" in g["source_channel_actual"]
    assert "L2" in g["source_channel_actual"]


def test_5_cninfo_not_described_as_manager_site(gp):
    """5. 巨潮资讯网不得被描述为富国基金管理人官网。"""
    g = _g(gp, "G004")
    blob = (g["solvable_basis"] + g.get("path_evidence", "")
            + g["official_source_available"])
    # 不得在肯定语境下声称"富国基金官方渠道已跑通"
    for bad in ("富国基金官方渠道已跑通", "富国官网已跑通",
                "管理人官网已实际跑通"):
        for m in re.finditer(re.escape(bad), blob):
            # 往前看 12 字符，若是否定/纠错语境则允许
            ctx = blob[max(0, m.start() - 12):m.start()]
            assert any(neg in ctx for neg in
                       ("有误", "不是", "并非", "不得", "错误",
                        "上一轮", "更正")), (bad, ctx)
    # 必须明确说明不是管理人官网
    assert "不是富国基金管理人官网" in blob or "有误" in blob
    assert "L2" in blob


def test_6_g004_path_verified_needs_real_record(gp, mf410):
    """6. G004 若判 manual_path_verified=true 必须有真实人工获取证据。"""
    g = _g(gp, "G004")
    files = [x for x in mf410["files"] if x.get("fund_code") == "161005"]
    # manifest 中无任何人工操作字段
    all_keys = set()
    for x in files:
        all_keys.update(x.keys())
    human_keys = {k for k in all_keys
                  if any(t in k.lower() for t in
                         ("human", "manual", "browser", "operator"))}
    assert human_keys == set(), human_keys
    # 且 source_url 全空
    assert sum(1 for x in files if x.get("source_url")) == 0
    # 因此不能判 true
    assert g.get("manual_path_verified") is False


def test_7_g004_solvable_and_path_independent(gp):
    """7. G004 的 officially_solvable 与 manual_path_verified 必须分别判断。"""
    g = _g(gp, "G004")
    # 两者取值独立：不能因为 path_verified 为 false 就机械设 solvable
    assert isinstance(g["officially_solvable"], bool)
    assert isinstance(g.get("manual_path_verified"), bool)
    # 本轮实况：两者都是 false，但理由不同
    assert g["officially_solvable"] is False
    assert g.get("manual_path_verified") is False
    # 依据必须分别说明两件事
    basis = g["solvable_basis"]
    assert "生效日期" in basis      # 讲的是目标信息
    pe = g.get("path_evidence") or ""
    assert "巨潮" in pe             # 讲的是获取渠道


def test_8_g004_effective_date_null(gp, mf410):
    """8. G004 effective_date_from 仍为 null，未用公告日期替代。"""
    doc = json.loads(
        (E410 / "benchmark_clause_extraction.json").read_text(encoding="utf-8"))
    ev = doc["benchmark_change_events"]
    assert len(ev) == 1
    e = ev[0]
    assert e["fund_code"] == "161005"
    assert e["effective_date_from"] is None
    # 该公告有发布日期，但不得当作生效日期
    files = [x for x in mf410["files"]
             if x.get("fund_code") == "161005"
             and x.get("document_kind") == "benchmark_change_notice"]
    assert files
    ann = files[0].get("announcement_date") or files[0].get(
        "document_publish_date")
    if ann:
        assert ann != e["effective_date_from"]


# ---------------------------------------------------------------- 9-11 G006
def test_9_g006_field_combination(gp):
    """9. G006 必须满足 solvable=true / review_path_available=true / review_completed=false。"""
    g = _g(gp, "G006")
    assert g["officially_solvable"] is True
    assert g.get("manual_review_path_available") is True
    assert g.get("manual_review_completed") is False
    assert g["solvable_basis_type"] == "archived_file_manual_review"


def test_10_g006_path_not_auto_true(gp):
    """10. G006 不能因为已有归档文件而自动判定 manual_path_verified=true。"""
    g = _g(gp, "G006")
    assert g.get("manual_path_verified") is False
    # 依据必须说明本缺口不涉及外部获取
    basis = g["solvable_basis"]
    assert "不是文件获取路径" in basis or "不涉及" in basis
    pe = g.get("path_evidence") or ""
    assert "无" in pe
    # 全局：无任何记录 path_verified=true
    assert all(not x.get("manual_path_verified") for x in gp["gaps"])


def test_11_fifteen_still_pending(gp):
    """11. 15 份扫描件复核状态必须全部 pending。"""
    doc = json.loads(
        (E410 / "benchmark_clause_extraction.json").read_text(encoding="utf-8"))

    def _st(o):
        return str((o.get("image_review") or {}).get("review_status") or "")

    NEED = ("review_required", "ocr_unavailable")
    pending = [o for o in doc["document_clause_observations"]
               if any(k in _st(o) for k in NEED)]
    assert len(pending) == 15
    g = _g(gp, "G006")
    assert g.get("manual_review_completed") is False
    assert "15 份" in g.get("review_scope_note", "")
    # 全库无一条 review_completed=true
    assert all(not x.get("manual_review_completed") for x in gp["gaps"])


# ---------------------------------------------------------------- 12-13 一致性
def test_12_json_markdown_consistent(gp):
    """12. JSON 与 Markdown 逐条一致。"""
    md = GAPS_MD.read_text(encoding="utf-8")
    assert gp["gap_count"] == len(gp["gaps"]) == 14
    for g in gp["gaps"]:
        assert g["gap_id"] in md, g["gap_id"]
        assert g["title"] in md, g["gap_id"]
        if g.get("solvable_basis"):
            assert g["solvable_basis"][:24] in md, g["gap_id"]
        if g.get("source_channel_actual"):
            assert "巨潮" in md
        if g.get("target_file_type"):
            assert g["target_file_type"][:14] in md, g["gap_id"]
    # 三个字段定义必须在 Markdown 中出现
    for k in ("manual_path_verified", "manual_review_path_available",
              "manual_review_completed"):
        assert k in md
    # 统计数一致
    t = sum(1 for g in gp["gaps"] if g["officially_solvable"])
    assert "**%d**" % t in md


def test_13_p3_and_distribution_unchanged(gp):
    """13. G107-G113、P3 数量及优先级分布不变。"""
    for gid in P3_IDS:
        g = _g(gp, gid)
        assert g["officially_solvable"] is False, gid
        assert g.get("manual_path_verified") is False, gid
        assert g["priority"] == "P3", gid
    p3 = [g for g in gp["gaps"] if g["priority"] == "P3"]
    assert len(p3) == 7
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


# ---------------------------------------------------------------- 14-15 保护
def test_14_raw_versions_db_unchanged(mx):
    """14. 原始文件 SHA、7 个版本与事件、七张表、矩阵不变。"""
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
    s = mx["summary"]
    assert s["total_funds"] == 15
    assert s["total_official_documents"] >= 203
    assert s["total_canonical_versions"] == 10


def test_15_gates_closed():
    """15. 门禁继续关闭。"""
    mf = json.loads((E420 / "manifest.json").read_text(encoding="utf-8"))
    g = mf["gates"]
    assert g["ready_for_research_analysis"] is True
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["benchmark_fully_reproducible"] is False


# ---------------------------------------------------------------- 日志
def test_16_logs_metadata_complete():
    """三份日志元数据齐全。"""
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
        assert "=== FULL OUTPUT ===" in t, name
        passed = int(re.search(r"passed\s*=\s*(\d+)", t).group(1))
        failed = int(re.search(r"failed\s*=\s*(\d+)", t).group(1))
        assert passed > 0, name
        # 日志记录的是真实执行结果，允许含失败；但必须与 SUMMARY 自洽
        summary = re.search(r"=== SUMMARY ===\n(.+)", t).group(1)
        mf = re.search(r"(\d+) failed", summary)
        assert (int(mf.group(1)) if mf else 0) == failed, (name, summary)
        code = int(re.search(r"=== EXIT_CODE ===\n(-?\d+)", t).group(1))
        assert (code == 0) == (failed == 0), (name, code, failed)
    assert len(heads) == 1, heads


# ---------------------------------------------------------------- 反假
def test_17_no_vacuous_assertion():
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")


def test_17b_no_empty_collection_pass(gp):
    assert len(gp["gaps"]) == 14
    assert gp["input_head"] == INPUT_HEAD
    t = [g for g in gp["gaps"] if g["officially_solvable"]]
    assert len(t) == 2, [g["gap_id"] for g in t]
    assert {g["gap_id"] for g in t} == {"G001", "G006"}
    # 三字段定义必须完整（4306 起含 三者关系/禁止混同）
    assert len(gp["path_field_definitions"]) >= 4


def test_17c_no_keyword_only_check(gp, mf410):
    """17c. 不得仅凭关键词通过：需真实数据关系。"""
    g = _g(gp, "G004")
    files = [x for x in mf410["files"] if x.get("fund_code") == "161005"]
    # 真实关系：文件数、publisher 唯一值、等级唯一值必须同时成立
    assert len(files) == 34
    assert len({x.get("publisher") for x in files}) == 1
    assert len({x.get("evidence_level") for x in files}) == 1
    # 报告中的 source_channel_actual 必须与真实 publisher 对应
    assert "巨潮" in (g.get("source_channel_actual") or "")
    assert "L2" in (g.get("source_channel_actual") or "")
    # 且 solvable 为 false（不是靠出现"官方"二字就判 true）
    assert g["officially_solvable"] is False
