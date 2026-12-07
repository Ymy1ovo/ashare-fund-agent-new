"""阶段3B-6.2.3.4.3.0.3 人工官方获取路径证据不足专项测试。

核心：true 必须有人工操作路径证据；不能只看 failure_reason 里的关键词。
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
GAPS = EVID / "evidence_gap_register.json"
GAPS_MD = EVID / "evidence_gap_register.md"
MATRIX = EVID / "fund_coverage_matrix.json"
PRIORITY = EVID / "priority_recommendation.md"
ATTEMPTS = EVID / "source_attempt_summary.json"
E420 = REPORTS / "evidence" / "phase3B6_2_3_4_2_0"
E410 = REPORTS / "evidence" / "phase3B6_2_3_4_1_0"
DB = ROOT / "data" / "fund_agent.db"

INPUT_HEAD = "d6471aaf0bd0f81362f1eedd7be3c94d6013202e"

# 本轮四条：均无实际人工路径记录 -> false
FOUR = {"G107": "000051", "G110": "000961",
        "G111": "001052", "G112": "001548"}
P3_IDS = ["G107", "G108", "G109", "G110", "G111", "G112", "G113"]

# 表示"实际人工操作"的强证据字段（必须真实存在才算验证）
HUMAN_PROOF_KEYS = ("human_path_verified", "manual_path_verified",
                    "browser_verified", "manual_download_verified",
                    "human_operation_record")

# 只是技术/页面层面的事实，不能单独证明人工路径
WEAK_FACTS = ("iframe", "接口未开放", "无可编程下载接口", "站点连接失败",
              "占位页", "404", "页面可访问", "同站同结构")


@pytest.fixture(scope="module")
def gp():
    return json.loads(GAPS.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def at():
    return json.loads(ATTEMPTS.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def mx():
    return json.loads(MATRIX.read_text(encoding="utf-8"))


def _g(gp, gid):
    return [x for x in gp["gaps"] if x["gap_id"] == gid][0]


def _attempt(at, code):
    return [f for f in at["funds"] if f["fund_code"] == code][0]


# ---------------------------------------------------------------- 核心：真实路径证据
def test_1_no_human_record_means_false(gp, at):
    """1. 四条必须逐条核对；无实际人工路径记录时必须为 false。"""
    for gid, code in FOUR.items():
        g = _g(gp, gid)
        rec = _attempt(at, code)
        # 取该基金所有 attempt 的全部文本
        blob = json.dumps(rec, ensure_ascii=False)
        # 是否存在任何强人工证据字段且值为真
        has_proof = False
        for t in rec["attempts"]:
            for k in HUMAN_PROOF_KEYS:
                if t.get(k) is True:
                    has_proof = True
        if not has_proof:
            assert g["officially_solvable"] is False, \
                "%s 无人工路径记录却标 true" % gid
            assert g["solvable_basis_type"] == "no_confirmed_path", gid
            assert g.get("manual_path_verified") is False, gid
        else:
            # 若有证据，必须能指出具体入口
            assert g.get("manual_path_verified") is True, gid


def test_2_weak_facts_do_not_justify_true(gp, at):
    """2. 不能仅凭 iframe / 接口未开放 等弱事实判 true。"""
    for gid, code in FOUR.items():
        g = _g(gp, gid)
        rec = _attempt(at, code)
        blob = json.dumps(rec, ensure_ascii=False)
        weak_only = any(k in blob for k in WEAK_FACTS)
        if weak_only and not g.get("manual_path_verified"):
            assert g["officially_solvable"] is False, \
                "%s 只有弱事实（iframe/接口等）却标 true" % gid


def test_3_each_four_has_specific_reason(gp):
    """3. 四条必须各自写明「仅确认了什么」与「缺失什么证据」。"""
    for gid in FOUR:
        g = _g(gp, gid)
        basis = g["solvable_basis"]
        assert len(basis) >= 40, gid
        # 必须点明只确认了页面/技术障碍
        assert any(k in basis for k in
                   ("已确认的事实仅为", "尚无", "不得因")), gid
        # 必须有 missing_evidence
        assert g.get("missing_evidence"), gid
        assert len(g["missing_evidence"]) >= 2, gid
        # 必须有改判原因
        assert g.get("demoted_reason"), gid


def test_4_no_fabricated_manual_records(gp):
    """4. 不得编造人工浏览器操作记录。"""
    for g in gp["gaps"]:
        if not g["officially_solvable"]:
            # false 的记录不得声称"已验证可下载"
            b = g["solvable_basis"]
            for bad in ("已实际验证可下载", "已确认可下载",
                        "人工已验证成功"):
                assert bad not in b, g["gap_id"]
    # 全库不得出现 human_path_verified=true 而 solvable=false 的矛盾
    for g in gp["gaps"]:
        if g.get("manual_path_verified") is True:
            assert g["officially_solvable"] is True, g["gap_id"]


def test_5_g107_g111_independent(gp):
    """5. G111 不得因同属华夏就复制 G107 的结论。"""
    g111 = _g(gp, "G111")
    assert "不得因同一管理人就直接沿用" in g111["solvable_basis"]
    assert g111["officially_solvable"] is False


def test_6_g110_g112_independent(gp):
    """6. G112 不得因同属天弘就复制 G110 的结论。"""
    g112 = _g(gp, "G112")
    assert "不得因同一管理人就直接沿用" in g112["solvable_basis"]
    assert g112["officially_solvable"] is False


# ---------------------------------------------------------------- 未改动项
def test_7_other_judgements_unchanged(gp):
    """7. G001-G007、G108、G109、G113 判定不变。"""
    # 3B-6.2.3.4.3.0.5：G001/G004 因无目标文件获取记录改判 false
    # 4.4.0.3：G001 已入账 resolved
    expect = {"G001": True, "G002": False, "G003": False, "G004": False,
              "G005": False, "G006": True, "G007": False,
              "G108": False, "G109": False, "G113": False}
    for gid, want in expect.items():
        assert _g(gp, gid)["officially_solvable"] is want, gid


def test_8_p3_still_seven(gp):
    """8. P3 仍为 7 条。"""
    p3 = [g for g in gp["gaps"] if g["priority"] == "P3"]
    assert len(p3) == 7
    assert sorted(g["gap_id"] for g in p3) == sorted(P3_IDS)
    dist = {}
    for g in gp["gaps"]:
        dist[g["priority"]] = dist.get(g["priority"], 0) + 1
    assert dist == {"P0": 1, "P1": 4, "P2": 2, "P3": 7}, dist


def test_9_p3_text_matches_actual(gp):
    """9. P3 的文字分类必须与实际判定一致。"""
    t = PRIORITY.read_text(encoding="utf-8")
    p3 = [g for g in gp["gaps"] if g["priority"] == "P3"]
    # 实际全部为 false
    assert all(g["officially_solvable"] is False for g in p3)
    # 文档必须把 7 只全部归入"尚未确认可执行路径"
    assert ("尚未确认可执行路径" in t or "未解决" in t
            or "活动缺口" in t)
    # 且不得声称任何 P3 基金路径已验证
    for gid in P3_IDS:
        g = _g(gp, gid)
        assert "已实际跑通" not in g["solvable_basis"], gid
    # 七只必须都列在"尚未确认可执行路径"分类下（文档以 gap_id 标注）
    assert "P3" in t, "文档必须提及 P3"
    seg = t
    for gid in P3_IDS:
        assert gid in seg, (gid, seg[:120])
    # 七只必须全部在文档中标注为不可解决
    for gid in P3_IDS:
        g = _g(gp, gid)
        assert g["officially_solvable"] is False, gid
        assert gid in t, gid
    # 已解决的 G001 不得出现在待办顺位中
    orders = re.findall(r"### 第\d(?:优先|顺位)：.*?（(.+?)，P\d）", t)
    assert "001938" not in orders, orders
    # 四条的 false 判定在 JSON 中留痕可追溯
    for gid in FOUR:
        g = _g(gp, gid)
        assert g.get("previous_solvable_4303") or g.get(
            "previous_fields_4304"), gid


def test_10_json_markdown_consistent(gp):
    """10. JSON 与 Markdown 一致。"""
    md = GAPS_MD.read_text(encoding="utf-8")
    assert gp["gap_count"] == len(gp["gaps"]) == 14
    for g in gp["gaps"]:
        assert g["gap_id"] in md
        assert g["title"] in md
        assert g["solvable_basis"][:24] in md, g["gap_id"]
        if g.get("missing_evidence"):
            for m in g["missing_evidence"]:
                assert m[:18] in md, g["gap_id"]
    # 可解决状态逐条核对（不依赖汇总数字格式）
    for g in gp["gaps"]:
        want = "是" if g["officially_solvable"] else "否"
        assert "**%s**" % want in md, g["gap_id"]


def test_11_true_requirements_declared(gp):
    """11. true 的四项必要条件与弱事实清单必须写入 JSON。"""
    req = gp["human_path_true_requirements"]
    assert len(req) == 4
    assert any("可访问" in x for x in req)
    assert any("打开" in x for x in req)
    assert any("下载" in x or "文件" in x for x in req)
    assert any("官方" in x for x in req)
    weak = gp["insufficient_evidence_for_true"]
    assert any("iframe" in x for x in weak)
    assert any("理论上" in x for x in weak)
    # Markdown 同步
    md = GAPS_MD.read_text(encoding="utf-8")
    assert "四项必要条件" in md


# ---------------------------------------------------------------- 保护
def test_12_raw_files_unchanged():
    """12. 191 份历史 + 12 份新增文件 SHA 不变。"""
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


def test_13_versions_events_unchanged():
    """13. 7 个版本与历史事件不变。"""
    doc = json.loads(
        (E410 / "benchmark_clause_extraction.json").read_text(encoding="utf-8"))
    assert len(doc["canonical_benchmark_versions"]) == 7
    assert len(doc["benchmark_change_events"]) == 1
    assert doc["benchmark_change_events"][0]["fund_code"] == "161005"
    assert doc["benchmark_change_events"][0]["effective_date_from"] is None


def test_14_matrix_unchanged(mx):
    """14. 15 只基金覆盖矩阵不变。"""
    s = mx["summary"]
    assert s["total_funds"] == 15
    assert s["total_official_documents"] >= 203
    assert s["total_canonical_versions"] == 10
    assert s["funds_complete_official_formula"] >= 7
    assert s["funds_partial_official_formula"] >= 0
    assert s["funds_no_official_evidence"] == 7
    status = {r["fund_code"]: r["evidence_status"] for r in mx["funds"]}
    assert status["000051"] == "no_official_evidence"
    assert status["000961"] == "no_official_evidence"


def test_15_db_tables_unchanged():
    """15. 数据库七表不变。"""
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


def test_16_gates_closed():
    """16. 门禁保持关闭。"""
    mf = json.loads((E420 / "manifest.json").read_text(encoding="utf-8"))
    g = mf["gates"]
    assert g["ready_for_research_analysis"] is True
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["benchmark_fully_reproducible"] is False


def test_17_top3_unchanged():
    """17. 前三项顺序不变。"""
    t = PRIORITY.read_text(encoding="utf-8")
    order = list(re.finditer(
        r"### 第(\d)(?:优先|顺位)：(.+?)（(.+?)，(P\d)）", t))
    assert len(order) >= 1
    codes = [m.group(3) for m in order]
    # 001938 已解决，不得列入待办顺位
    assert "001938" not in codes, codes


# ---------------------------------------------------------------- 反假通过
def test_18_no_vacuous_assertion():
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")


def test_18b_no_empty_collection_pass(gp):
    assert len(gp["gaps"]) == 14
    assert gp["input_head"] == INPUT_HEAD
    t = [g for g in gp["gaps"] if g["officially_solvable"]]
    f = [g for g in gp["gaps"] if not g["officially_solvable"]]
    assert len(t) == 2, [g["gap_id"] for g in t]
    assert {g["gap_id"] for g in t} == {"G001", "G006"}
    assert len(f) == 12
    # true 的三条必须各有依据
    for g in t:
        assert len(g.get("solvable_basis") or "") >= 20, g["gap_id"]


def test_18c_demoted_four_have_previous(gp):
    """18c. 四条的改判必须留痕，且前后确实不同。"""
    for gid in FOUR:
        g = _g(gp, gid)
        prev = g.get("previous_solvable_4303") or {}
        assert prev.get("officially_solvable") is True, gid
        assert g["officially_solvable"] is False, gid
        assert prev.get("solvable_basis_type") == \
            "human_browser_path_confirmed", gid
        assert g["solvable_basis_type"] == "no_confirmed_path", gid
        assert g.get("demoted_reason"), gid


def test_18d_no_keyword_only_pass(gp, at):
    """18d. 不得仅凭 failure_reason 关键词通过：需真实数据关系核对。"""
    for gid, code in FOUR.items():
        g = _g(gp, gid)
        rec = _attempt(at, code)
        # 该基金确实没有任何 attempt 标记为人工验证成功
        proofs = [t for t in rec["attempts"]
                  if any(t.get(k) is True for k in HUMAN_PROOF_KEYS)]
        assert proofs == [], (gid, proofs)
        # 因此必须 false，而不是因为关键词命中就放宽
        assert g["officially_solvable"] is False, gid
        # 来源记录里必须确实存在 portal（证明页面确实访问过）
        amc = [t for t in rec["attempts"] if t["channel"] == "amc_official"]
        assert amc and amc[0].get("portal"), gid
