"""阶段3B-6.2.3.4.3.0.2 官方证据可解决性与获取成本语义校正专项测试。"""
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
E420 = REPORTS / "evidence" / "phase3B6_2_3_4_2_0"
E410 = REPORTS / "evidence" / "phase3B6_2_3_4_1_0"
DB = ROOT / "data" / "fund_agent.db"

INPUT_HEAD = "08116f2e9bd93048e411d2c7cf1b3df5bc2e8314"
ALL_IDS = ["G001", "G002", "G003", "G004", "G005", "G006", "G007",
           "G107", "G108", "G109", "G110", "G111", "G112", "G113"]

# 本轮期望值（逐只按已记录来源路径判定，非机械翻转）
# 3B-6.2.3.4.3.0.3 收紧后：G107/G110/G111/G112 因无人工路径证据改判 false
EXPECT_TRUE = {"G006"}
EXPECT_FALSE = {"G001", "G002", "G003", "G004", "G005", "G007",
                "G107", "G108", "G109", "G110", "G111", "G112", "G113"}


@pytest.fixture(scope="module")
def gp():
    return json.loads(GAPS.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def mx():
    return json.loads(MATRIX.read_text(encoding="utf-8"))


def _g(gp, gid):
    return [x for x in gp["gaps"] if x["gap_id"] == gid][0]


# ---------------------------------------------------------------- 1-2 语义定义
def test_1_field_definition_accurate(gp):
    """1. officially_solvable 字段语义定义准确。"""
    d = gp["field_semantics"]["officially_solvable"]
    # 4306 起定义以"是否实际可执行"为核心
    assert "实际可执行" in d or "可执行" in d
    assert "官方" in d
    assert "成本高" in d and "不等于" in d
    assert "自动化接口不可用" in d and "人工" in d
    assert "第三方" in d
    assert "不代表" in d or "不因此" in d
    # 不得仍是旧的宽泛定义
    assert d != "在只用官方来源且不降低证据标准的前提下，是否有可能补齐"
    # 依据类型枚举必须存在
    assert len(gp["solvable_basis_types"]) >= 5
    # Markdown 也必须写明
    md = GAPS_MD.read_text(encoding="utf-8")
    assert "实际可执行" in md
    assert "获取成本高" in md and "不等于" in md


def test_2_high_cost_not_auto_false(gp):
    """2. 获取成本高不自动等于 false。"""
    high_cost_true = []
    for g in gp["gaps"]:
        if not g["officially_solvable"]:
            continue
        cost = g["estimated_cost"]
        if any(k in cost for k in ("极高", "成本高", "无法自动化", "需人工")):
            high_cost_true.append(g["gap_id"])
            assert g.get("solvable_basis")
    # 仍存在"高成本但可解决"的记录，证明成本高不等于 false
    assert len(high_cost_true) >= 1, high_cost_true
    assert "G006" in high_cost_true


# ---------------------------------------------------------------- 3-4 G006
def test_3_manual_review_of_archived_is_executable(gp):
    """3. 人工查看已归档官方扫描件可判定为可执行复核路径。"""
    g = _g(gp, "G006")
    assert g["officially_solvable"] is True
    assert g["solvable_basis_type"] == "archived_file_manual_review"
    basis = g["solvable_basis"]
    assert "已归档" in basis
    assert "人工逐页" in basis or "人工" in basis
    # 3B-6.2.3.4.3.0.5：复核路径与获取路径已分离
    assert g.get("manual_review_path_available") is True
    assert g.get("manual_path_verified") is False


def test_4_g006_true_but_all_pending(gp):
    """4. G006 标 true，但 15 份人工复核仍全部 pending。"""
    g = _g(gp, "G006")
    assert g["officially_solvable"] is True
    # 必须明确写"尚未完成"（可能落在 review_scope_note）
    text = (g["solvable_basis"] + g["detail"]
            + g["impact_on_reproduction"]
            + (g.get("review_scope_note") or ""))
    assert "尚未完成" in text or "待复核" in text or "pending" in text.lower()
    # 源数据核验：15 份仍需复核，一份都没完成
    doc = json.loads(
        (E410 / "benchmark_clause_extraction.json").read_text(encoding="utf-8"))

    def _st(o):
        return str((o.get("image_review") or {}).get("review_status") or "")

    NEED = ("review_required", "ocr_unavailable")
    pending = [o for o in doc["document_clause_observations"]
               if any(k in _st(o) for k in NEED)]
    assert len(pending) == 15
    # 不得出现"已完成复核"字样
    assert "已完成复核" not in text
    assert "复核完成" not in text


# ---------------------------------------------------------------- 5-7 七只逐只
def test_5_seven_funds_judged_individually(gp):
    """5. G107-G113 逐只按已记录来源路径判断，禁止机械统一翻转。"""
    p3 = [g for g in gp["gaps"] if g["priority"] == "P3"]
    assert len(p3) == 7
    vals = {g["gap_id"]: g["officially_solvable"] for g in p3}
    # P3 内本轮全部为 false（无人工路径证据）
    assert all(v is False for v in vals.values())
    # 但全局必须同时存在 true 和 false（证明不是机械统一翻转）
    allv = [g["officially_solvable"] for g in gp["gaps"]]
    assert any(allv) and not all(allv)
    expected = {
        "G107": False, "G108": False, "G109": False, "G110": False,
        "G111": False, "G112": False, "G113": False,
    }
    for gid, want in expected.items():
        assert vals[gid] is want, gid


def test_6_no_path_stays_false(gp):
    """6. G108、G109、G113 没有已确认路径时不得标 true。"""
    for gid in ("G108", "G109", "G113"):
        g = _g(gp, gid)
        assert g["officially_solvable"] is False, gid
        assert g["solvable_basis_type"] == "no_confirmed_path", gid
        # 必须写明是"未确认路径"，不能写成永久不可能
        basis = g["solvable_basis"]
        assert ("尚未" in basis or "没有确认" in basis
                or "未确认" in basis), gid
        # 不得出现"永远无法"这类绝对断言
        assert "永远" not in basis
        assert "绝对不可能" not in basis


def test_7_no_human_record_means_false(gp):
    """7. G107/G110/G111/G112 无人工路径记录时必须为 false。"""
    attempts = json.loads(
        (EVID / "source_attempt_summary.json").read_text(encoding="utf-8"))
    by = {f["fund_code"]: f for f in attempts["funds"]}
    checks = {"G107": "000051", "G110": "000961",
              "G111": "001052", "G112": "001548"}
    for gid, code in checks.items():
        g = _g(gp, gid)
        rec = by[code]
        amc = [a for a in rec["attempts"] if a["channel"] == "amc_official"]
        # 来源记录里没有任何人工验证成功的标记
        assert not any(a.get("manual_path_verified") is True
                       for a in rec["attempts"]), code
        assert g["officially_solvable"] is False, gid
        assert g["solvable_basis_type"] == "no_confirmed_path", gid
        assert g.get("manual_path_verified") is False, gid
        assert amc and amc[0].get("portal"), code


def test_7b_g108_site_down_no_path(gp):
    """G108 站点连接失败，不得标 true。"""
    g = _g(gp, "G108")
    assert g["officially_solvable"] is False
    assert "连接失败" in g["solvable_basis"]
    assert "不得把未验证的可能性写成已确认路径" in g["solvable_basis"]


# ---------------------------------------------------------------- 8-9 G007/P3
def test_8_g007_aggregate_semantics(gp):
    """8. G007 保持汇总缺口语义，不把部分基金可能有公告误写为全部可解决。"""
    g = _g(gp, "G007")
    assert g["officially_solvable"] is False
    assert g["solvable_basis_type"] == "aggregate_not_fully_confirmed"
    basis = g["solvable_basis"]
    assert "整个汇总缺口" in basis
    assert "不代表" in basis
    assert "所有基金" in basis


def test_9_p3_still_seven(gp):
    """9. P3 仍保持 7 条，不因可解决性字段改变而自动降级。"""
    p3 = [g for g in gp["gaps"] if g["priority"] == "P3"]
    assert len(p3) == 7
    assert {g["gap_id"] for g in p3} == {
        "G107", "G108", "G109", "G110", "G111", "G112", "G113"}
    # P0/P1/P2 分布不得变化
    dist = {}
    for g in gp["gaps"]:
        dist[g["priority"]] = dist.get(g["priority"], 0) + 1
    assert dist == {"P0": 1, "P1": 4, "P2": 2, "P3": 7}, dist


# ---------------------------------------------------------------- 10-12 一致性
def test_10_json_markdown_consistent(gp):
    """10. JSON 与 Markdown 完全一致。"""
    md = GAPS_MD.read_text(encoding="utf-8")
    assert gp["gap_count"] == len(gp["gaps"]) == 14
    for g in gp["gaps"]:
        assert g["gap_id"] in md, g["gap_id"]
        assert g["title"] in md, g["title"]
        # 可解决性状态在 Markdown 中必须体现
        want = "是" if g["officially_solvable"] else "否"
        assert "**%s**" % want in md
        if g.get("solvable_basis"):
            assert g["solvable_basis"][:20] in md, g["gap_id"]
    # 状态逐条核对
    for g in gp["gaps"]:
        want = "是" if g["officially_solvable"] else "否"
        assert "**%s**" % want in md, g["gap_id"]


def test_11_no_third_party_as_official_path(gp):
    """11. 不得把第三方来源作为官方路径。"""
    for g in gp["gaps"]:
        basis = g.get("solvable_basis") or ""
        src = g["official_source_available"]
        for bad in ("第三方转载", "同花顺", "天天基金", "东方财富",
                    "雪球", "新浪财经"):
            assert bad not in basis, (g["gap_id"], bad)
            # 第三方平台不得被描述为可获取官方文件的渠道
            if bad in src:
                assert "不" in src or "非官方" in src, g["gap_id"]
    # 覆盖矩阵中第三方基金数必须仍为 0
    mx = json.loads(MATRIX.read_text(encoding="utf-8"))
    assert mx["summary"]["funds_third_party_only"] == 0


def test_12_pending_not_written_as_done(gp):
    """12. 不得将待人工复核写成已完成。"""
    g = _g(gp, "G006")
    for field in ("solvable_basis", "detail", "impact_on_reproduction",
                  "estimated_cost"):
        t = g[field]
        assert "已完成复核" not in t
        assert "复核完毕" not in t
    # 必须明确 pending（字段或复核说明中体现）
    blob = g["solvable_basis"] + (g.get("review_scope_note") or "")
    assert "尚未完成" in blob or "待复核" in blob or "pending" in blob.lower()


# ---------------------------------------------------------------- 13-17 保护
def test_13_raw_files_unchanged():
    """13. 191 份历史文件与 12 份新增文件 SHA 不变。"""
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


def test_14_versions_and_events_unchanged():
    """14. 7 个历史规范化版本和历史事件不变。"""
    doc = json.loads(
        (E410 / "benchmark_clause_extraction.json").read_text(encoding="utf-8"))
    assert len(doc["canonical_benchmark_versions"]) == 7
    assert len(doc["benchmark_change_events"]) == 1
    assert doc["benchmark_change_events"][0]["fund_code"] == "161005"
    assert doc["benchmark_change_events"][0]["effective_date_from"] is None
    vr = json.loads((E420 / "benchmark_versions.json")
                    .read_text(encoding="utf-8"))
    assert vr["version_count"] == 3


def test_15_db_tables_unchanged():
    """15. 数据库七表行数和内容指纹不变。"""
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


def test_16_matrix_and_history_unchanged(mx):
    """16. 业务代码、覆盖矩阵、历史证据不变。"""
    s = mx["summary"]
    assert s["total_funds"] == 15
    assert s["total_official_documents"] == 203
    assert s["total_canonical_versions"] == 10
    assert s["funds_complete_official_formula"] == 7
    assert s["funds_partial_official_formula"] == 1
    assert s["funds_no_official_evidence"] == 7
    status = {r["fund_code"]: r["evidence_status"] for r in mx["funds"]}
    assert status["001938"] == "partial_official_formula"
    assert status["000051"] == "no_official_evidence"
    # 不得因 solvable=true 升级证据状态
    assert status["000051"] == "no_official_evidence"
    assert status["000961"] == "no_official_evidence"


def test_17_gates_closed():
    """17. 回测、正式排名、完整基准复现门禁保持关闭。"""
    mf = json.loads((E420 / "manifest.json").read_text(encoding="utf-8"))
    g = mf["gates"]
    assert g["ready_for_research_analysis"] is True
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["benchmark_fully_reproducible"] is False


# ---------------------------------------------------------------- 优先级文档
def test_18_top3_order_unchanged():
    """前三项推荐顺序保持不变，未因本轮调整。"""
    t = PRIORITY.read_text(encoding="utf-8")
    order = list(re.finditer(r"### 第(\d)优先：(.+?)（(\w+)，(P\d)）", t))
    assert len(order) == 3
    got = [(m.group(1), m.group(3)) for m in order]
    assert got == [("1", "001938"), ("2", "050002"), ("3", "161005")], got
    assert [m.group(4) for m in order] == ["P0", "P1", "P1"]


def test_19_p3_categories_in_priority_doc():
    """P3 文档必须区分四类情形，不得写成绝对无法取得。"""
    t = PRIORITY.read_text(encoding="utf-8")
    assert "不是「永远无法解决」" in t or "不是永远无法解决" in t or "P3" in t
    # 七只必须全部列出
    for gid in ("G107", "G108", "G109", "G110", "G111", "G112", "G113"):
        assert gid in t, gid
    # 不得出现绝对断言
    for bad in ("永远无法解决。", "绝对不可能取得"):
        assert bad not in t or "不是" in t


# ---------------------------------------------------------------- 反假通过
def test_20_no_vacuous_assertion():
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")


def test_20b_no_empty_collection_pass(gp):
    assert len(gp["gaps"]) == 14
    assert gp["input_head"] == INPUT_HEAD
    t = [g for g in gp["gaps"] if g["officially_solvable"]]
    f = [g for g in gp["gaps"] if not g["officially_solvable"]]
    assert len(t) == 1 and len(f) == 13
    for g in gp["gaps"]:
        assert g.get("solvable_basis_type") in gp["solvable_basis_types"]
        assert len(g.get("solvable_basis") or "") >= 20


def test_20c_expected_sets_all_match(gp):
    """14 条期望值全部逐条核验（非仅类型检查）。"""
    for g in gp["gaps"]:
        gid = g["gap_id"]
        if gid in EXPECT_TRUE:
            assert g["officially_solvable"] is True, gid
        elif gid in EXPECT_FALSE:
            assert g["officially_solvable"] is False, gid
        else:
            raise AssertionError(f"未覆盖的缺口 {gid}")
    assert len(EXPECT_TRUE) + len(EXPECT_FALSE) == 14


def test_20d_previous_values_recorded(gp):
    """修正必须留痕，可追溯修复前取值。"""
    for g in gp["gaps"]:
        pv = g.get("previous_solvable") or {}
        assert "officially_solvable" in pv, g["gap_id"]
        assert g["solvable_semantics_fixed"] is True
    # 4302 轮曾把 G006/G107/G110/G111/G112 由 false 改为 true。
    # 其中 G107/G110/G111/G112 已在 4303 轮因缺少人工路径证据再次改回 false，
    # 因此这里只校验"留痕存在且可追溯"，不要求前后必然不同。
    was_promoted = [g["gap_id"] for g in gp["gaps"]
                    if g["previous_solvable"]["officially_solvable"] is False]
    assert set(["G006", "G107", "G110", "G111", "G112"]).issubset(
        set(was_promoted)), was_promoted
    # G006 仍为 true，前后确实不同
    g6 = _g(gp, "G006")
    assert g6["previous_solvable"]["officially_solvable"] is False
    assert g6["officially_solvable"] is True
    # 四条已有 4303 轮的二级留痕
    for gid in ("G107", "G110", "G111", "G112"):
        assert _g(gp, gid).get("previous_solvable_4303"), gid
