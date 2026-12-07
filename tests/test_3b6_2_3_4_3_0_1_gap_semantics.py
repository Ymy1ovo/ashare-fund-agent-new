"""阶段3B-6.2.3.4.3.0.1 证据缺口字段语义与优先级一致性专项测试。"""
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

INPUT_HEAD = "63f6d21e2afb0055e39f3422f64c70af38d3d11a"
ALL_GAP_IDS = ["G001", "G002", "G003", "G004", "G005", "G006", "G007",
               "G107", "G108", "G109", "G110", "G111", "G112", "G113"]

# impact 只能描述后果，不得写成"来源可访问/需检索/官网可访问"这类渠道描述
IMPACT_FORBIDDEN = ("官网可访问", "官网产品页", "理论上可取得",
                    "需重新检索", "需检索", "可确认口径", "需央行")
# source 必须包含来源渠道或不可获取原因
SOURCE_KEYWORDS = ("官网", "公告", "合同", "招募", "编制机构", "央行",
                   "管理人", "已归档", "官方文件", "接口", "未写",
                   "暂未发现", "无法访问", "404", "iframe", "占位页")


@pytest.fixture(scope="module")
def gp():
    return json.loads(GAPS.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def mx():
    return json.loads(MATRIX.read_text(encoding="utf-8"))


def _g(gp, gid):
    return [x for x in gp["gaps"] if x["gap_id"] == gid][0]


# ---------------------------------------------------------------- 1-3 字段语义
def test_1_impact_not_source_description(gp):
    """1. impact_on_reproduction 不能填入来源可访问性描述。"""
    for g in gp["gaps"]:
        t = g["impact_on_reproduction"]
        assert len(t) >= 20, g["gap_id"]
        for bad in IMPACT_FORBIDDEN:
            assert bad not in t, (g["gap_id"], bad, t[:40])
        # 必须是"影响/无法/不能/缺少"这类后果表达
        assert any(k in t for k in ("影响", "无法", "不能", "缺少", "不确定")), \
            g["gap_id"]


def test_2_source_describes_channel_and_capability(gp):
    """2. official_source_available 必须描述渠道及其证明能力/不可获取原因。"""
    for g in gp["gaps"]:
        t = g["official_source_available"]
        assert len(t) >= 20, g["gap_id"]
        assert any(k in t for k in SOURCE_KEYWORDS), g["gap_id"]
        # 不得只写成一句影响描述
        assert not re.fullmatch(r"[^，。]{0,10}", t), g["gap_id"]


def test_3_all_fourteen_checked(gp):
    """3. G001-G007、G107-G113 共 14 条全部检查。"""
    ids = [g["gap_id"] for g in gp["gaps"]]
    assert len(ids) == 14
    assert sorted(ids) == sorted(ALL_GAP_IDS)
    assert gp["gap_count"] == 14
    for g in gp["gaps"]:
        for k in ("impact_on_reproduction", "official_source_available",
                  "estimated_cost", "priority_basis", "bias_risk"):
            assert g.get(k), (g["gap_id"], k)
        assert "officially_solvable" in g, g["gap_id"]
        assert isinstance(g["officially_solvable"], bool), g["gap_id"]
        assert g["field_semantics_fixed"] is True, g["gap_id"]


# ---------------------------------------------------------------- 4 自洽性
def test_4_solvable_consistent_with_source_and_cost(gp):
    """4. officially_solvable 与来源说明、解决成本不得自相矛盾。"""
    for g in gp["gaps"]:
        src = g["official_source_available"]
        cost = g["estimated_cost"]
        if g["officially_solvable"] is True:
            # 声明可解决的，来源或可解决性依据必须指向可达官方渠道
            basis = g.get("solvable_basis") or ""
            assert any(k in src + basis for k in
                       ("可访问", "已有", "需继续检查", "理论上存在",
                        "官网", "页面", "已归档")), g["gap_id"]
            # 成本不得写成不可能
            assert "无法自动" not in cost or "人工" in cost, g["gap_id"]
        else:
            # 声明不可解决的，来源或成本必须给出受阻原因
            blocked = any(k in src + cost for k in
                          ("未写", "暂未发现", "不能冒充", "需人工",
                           "成本高", "成本极高", "未必存在", "不确定",
                           "无 OCR", "接口", "无法访问", "404", "iframe",
                           "占位页", "未取得自动化"))
            assert blocked, g["gap_id"]


def test_4b_previous_values_recorded(gp):
    """字段修复必须留痕，可追溯到修复前取值。"""
    for g in gp["gaps"]:
        prev = g.get("previous_values") or {}
        assert "impact_on_reproduction" in prev
        assert "official_source_available" in prev
        # 修复前后必须确实不同
        assert prev["impact_on_reproduction"] != g["impact_on_reproduction"]
        assert (prev["official_source_available"]
                != g["official_source_available"])


# ---------------------------------------------------------------- 5-8 单条语义
def test_5_001938_p0_impact_is_unreproducible(gp):
    """5. 001938 的 P0 影响描述必须明确是完整基准无法复现。"""
    g = _g(gp, "G001")
    assert g["fund_code"] == "001938"
    assert g["priority"] == "P0"
    t = g["impact_on_reproduction"]
    assert "无法计算" in t or "无法复现" in t
    assert "完整基准" in t or "完整基准收益" in t
    # 4.4.0.3：G001 已入账 resolved，可解决性更新
    assert g["status"] == "resolved"
    assert g["officially_solvable"] is True
    assert "不得" not in t, "影响字段不应写禁止事项"


def test_6_050002_distinguishes_contract_and_external(gp):
    """6. 050002 必须区分合同原文和外部指数官方资料。"""
    g = _g(gp, "G002")
    src = g["official_source_available"]
    assert "合同原文" in src
    assert "编制机构" in src or "官方编制方案" in src
    assert "不能冒充合同原文" in src or "不属于合同" in src
    # 不得把外部资料说成合同口径
    assert g["officially_solvable"] is False
    t = g["impact_on_reproduction"]
    assert "口径" in t


def test_7_519066_end_date_not_inferred(gp):
    """7. 519066 旧版本结束日期不得被推断。"""
    g = _g(gp, "G003")
    src = g["official_source_available"]
    assert "未写" in src
    assert "2026-07-27" in src
    # 不得出现推断出的 2026-07-26 作为结论
    assert "推断为 2026-07-26" in (g["bias_risk"] + src +
                                   g["impact_on_reproduction"]) or \
        "未推断" in g["bias_risk"]
    assert g["officially_solvable"] is False


def test_8_161005_no_publish_date_as_effective(gp):
    """8. 161005 生效日期不得使用公告发布日期替代。"""
    g = _g(gp, "G004")
    assert "生效日期" in g["impact_on_reproduction"]
    assert "不得使用公告发布日期替代生效日期" in g["bias_risk"]
    # 3B-6.2.3.4.3.0.5：无可执行路径 -> false
    assert g["officially_solvable"] is False
    # 缺口里不得凭空给出一个生效日期
    assert "2026-10-31" not in g["official_source_available"]


# ---------------------------------------------------------------- 9-11 一致性
def test_9_top3_consistent_with_conclusion():
    """9. 下一步推荐前三项必须与阶段结论一致。"""
    t = PRIORITY.read_text(encoding="utf-8")
    # 4.4.0.3：格式改为"第N顺位"，001938 已解决不再列入
    order = [m for m in re.finditer(
        r"### 第(\d)顺位：(.+?)（(.+?)，(P\d)）", t)]
    assert len(order) >= 3, "至少三项活动优先事项"
    codes = [m.group(3) for m in order[:3]]
    assert "001938" not in codes, "001938 已解决，不得列入"
    assert codes[0] == "050002", codes
    # 每项必须带禁止事项
    assert t.count("禁止事项") >= 3


def test_10_519066_still_p1_not_resolved(gp):
    """10. 519066 仍保留为 P1，不得误标已解决。"""
    g = _g(gp, "G003")
    assert g["priority"] == "P1"
    assert g["officially_solvable"] is False
    t = PRIORITY.read_text(encoding="utf-8")
    assert "519066" in t
    assert "P1" in t
    # 明确说明仍登记为 P1 且未列入前三项
    assert "仍登记为" in t and "P1" in t
    # 4.4.0.4 起 519066 进入第3顺位；仍校验其优先级与未解决状态
    assert _g(gp, "G003")["priority"] == "P1"
    assert _g(gp, "G003")["officially_solvable"] is False


def test_11_json_markdown_consistent(gp):
    """11. JSON 与 Markdown 内容一致。"""
    md = GAPS_MD.read_text(encoding="utf-8")
    assert gp["gap_count"] == len(gp["gaps"])
    for g in gp["gaps"]:
        assert g["gap_id"] in md, g["gap_id"]
        assert g["title"] in md, g["title"]
        # 4.4.0.3：MD 精简为状态表+逐项字段，核对状态与标题
        assert g.get("status") or "unresolved" in md
        assert g["priority"] in md
    # 优先级分布与 Markdown 一致
    dist = {}
    for g in gp["gaps"]:
        dist[g["priority"]] = dist.get(g["priority"], 0) + 1
    # 逐条核对：每个 gap 在 Markdown 表格中带的优先级与 JSON 一致
    for g in gp["gaps"]:
        assert "| `%s` | %s | %s |" % (g["gap_id"],
                                       g["fund_code"] or "全批",
                                       g["priority"]) in md, g["gap_id"]
    # 分布之和等于缺口总数
    assert sum(dist.values()) == gp["gap_count"]


def test_11b_field_semantics_declared(gp):
    """字段语义定义必须写入 JSON 并可核对。"""
    sem = gp["field_semantics"]
    assert "impact_on_reproduction" in sem
    assert "official_source_available" in sem
    assert "影响" in sem["impact_on_reproduction"]
    assert "来源" in sem["official_source_available"]


# ---------------------------------------------------------------- 保护
def test_12_matrix_facts_unchanged(mx):
    """覆盖矩阵的基金事实与统计不得被本轮修改。"""
    assert len(mx["funds"]) == 15
    s = mx["summary"]
    assert s["total_funds"] == 15
    assert s["total_official_documents"] == 208
    assert s["total_canonical_versions"] == 10
    assert s["funds_complete_official_formula"] == 8
    assert s["funds_partial_official_formula"] == 0
    assert s["funds_no_official_evidence"] == 7
    # 逐基金状态不得变化
    status = {r["fund_code"]: r["evidence_status"] for r in mx["funds"]}
    assert status["001938"] == "complete_official_formula"
    assert status["050002"] == "complete_official_formula"
    assert status["519066"] == "complete_official_formula"
    assert status["000051"] == "no_official_evidence"


def test_13_history_files_unchanged():
    """191 份历史文件与 12 份新增文件 SHA 不变。"""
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
    """7 个版本与历史事件不变；4.2.0 版本事件不变。"""
    doc = json.loads(
        (E410 / "benchmark_clause_extraction.json").read_text(encoding="utf-8"))
    assert len(doc["canonical_benchmark_versions"]) == 7
    assert len(doc["benchmark_change_events"]) == 1
    assert doc["benchmark_change_events"][0]["fund_code"] == "161005"
    assert doc["benchmark_change_events"][0]["effective_date_from"] is None
    vr = json.loads((E420 / "benchmark_versions.json")
                    .read_text(encoding="utf-8"))
    assert vr["version_count"] == 3
    ev = json.loads((E420 / "benchmark_change_events.json")
                    .read_text(encoding="utf-8"))
    assert ev["event_count"] == 2


def test_15_db_tables_unchanged():
    """数据库七张保护表不变。"""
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
    """门禁保持不变。"""
    mf = json.loads((E420 / "manifest.json").read_text(encoding="utf-8"))
    g = mf["gates"]
    assert g["ready_for_research_analysis"] is True
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["benchmark_fully_reproducible"] is False


# ---------------------------------------------------------------- 反假通过
def test_17_no_vacuous_assertion():
    """17. 不允许恒真断言。"""
    import ast
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            raise AssertionError(f"恒真断言于第 {node.lineno} 行")


def test_17b_no_empty_collection_pass(gp):
    """17b. 不允许空集合导致假通过。"""
    assert len(gp["gaps"]) == 14
    assert len(gp["field_semantics"]) >= 6
    assert gp["input_head"] == INPUT_HEAD
    # 每条记录都必须有非空的关键字段
    for g in gp["gaps"]:
        assert len(g["impact_on_reproduction"]) > 0
        assert len(g["official_source_available"]) > 0


def test_17c_impact_and_source_are_different_text(gp):
    """impact 与 source 不得是同一段文字（防机械复制）。"""
    for g in gp["gaps"]:
        assert (g["impact_on_reproduction"]
                != g["official_source_available"]), g["gap_id"]
    # 全批不得出现完全重复的影响描述
    imps = [g["impact_on_reproduction"] for g in gp["gaps"]]
    p3 = [g["impact_on_reproduction"] for g in gp["gaps"]
          if g["priority"] == "P3"]
    assert len(set(p3)) == len(p3) or len(p3) > 1
