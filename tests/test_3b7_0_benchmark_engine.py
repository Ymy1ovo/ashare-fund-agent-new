"""阶段3B-7.0 复合业绩比较基准计算引擎专项测试。

覆盖 12 项强制要求，全部验证**业务结果**而非文档字符串。
"""
from __future__ import annotations

import math
import sqlite3
from pathlib import Path

import pytest

from app.fund.benchmark_engine.basis import (
    BASIS_CASH_RATE, BASIS_FULL_PRICE, BASIS_NET, BASIS_NET_PRICE,
    BASIS_PRICE, BASIS_TOTAL, BASIS_UNKNOWN, BASIS_WEALTH,
    COMPONENT_BOND_INDEX, COMPONENT_CASH, COMPONENT_STOCK_INDEX,
    assess_component_basis, daily_cash_return, mixed_basis_conflict,
)
from app.fund.benchmark_engine.engine import (
    STATUS_BLOCKED, STATUS_COMPUTABLE, STATUS_PARTIAL,
    ComponentSeries, compute_daily_benchmark, compute_range,
)
from app.fund.benchmark_engine.timeline import (
    VERSION_STATUS_ACTIVE, VERSION_STATUS_UNKNOWN, BenchmarkVersion,
    assess_timeline, select_version_for_date,
)

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "fund_agent.db"

CASH_RULE_OK = {"rate_value": 0.015, "day_count_basis": "ACT/365",
                "compounding": "simple", "tax_treatment": "after_tax"}

_UNSET = object()


def _v(vid="v1", frm="2026-01-01", to=None, status=VERSION_STATUS_ACTIVE):
    return BenchmarkVersion(version_id=vid, formula="test", effective_from=frm,
                            effective_to=to, status=status)


def _stock(cid="s1", w=0.9, points=None, basis=BASIS_PRICE, code="000300",
           specified=True):
    return ComponentSeries(
        component_id=cid, component_kind=COMPONENT_STOCK_INDEX, weight=w,
        points=points or {"2026-01-01": 100.0, "2026-01-02": 110.0},
        contract_basis=basis, index_code=code,
        index_code_specified_by_contract=specified,
        weight_evidence="contract p1")


def _bond(cid="b1", w=0.05, points=None, basis=BASIS_FULL_PRICE,
          code="CBA00101"):
    return ComponentSeries(
        component_id=cid, component_kind=COMPONENT_BOND_INDEX, weight=w,
        points=points or {"2026-01-01": 200.0, "2026-01-02": 202.0},
        contract_basis=basis, index_code=code,
        index_code_specified_by_contract=True,
        weight_evidence="contract p1")


def _cash(cid="c1", w=0.05, rule=_UNSET):
    # 注意：不能用 `rule or CASH_RULE_OK`——空 dict 会被 falsy 吞掉，
    # 导致「规则缺失」的用例反而拿到完整默认规则。
    return ComponentSeries(
        component_id=cid, component_kind=COMPONENT_CASH, weight=w,
        contract_basis=BASIS_CASH_RATE,
        cash_rule=(CASH_RULE_OK if rule is _UNSET else rule),
        weight_evidence="contract p1")


# ---------------------------------------------------------------- 1 正确计算
def test_01_full_evidence_computes_correctly():
    """1. 口径明确 + 数据完整 -> 复合基准计算正确。"""
    comps = [
        _stock(w=0.90, points={"2026-01-01": 100.0, "2026-01-02": 110.0}),
        _bond(w=0.05, points={"2026-01-01": 200.0, "2026-01-02": 202.0}),
        _cash(w=0.05),
    ]
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=comps)
    assert r.status == STATUS_COMPUTABLE, r.blocked_reasons
    # 0.9*0.10 + 0.05*0.01 + 0.05*(0.015/365)
    expected = 0.9 * 0.10 + 0.05 * 0.01 + 0.05 * (0.015 / 365)
    assert math.isclose(r.benchmark_daily_return, expected, rel_tol=1e-12)
    assert r.weight_total == pytest.approx(1.0)
    assert r.version_id == "v1"


# ---------------------------------------------------------------- 2 股票口径混用
def test_02_stock_basis_mixed_blocked():
    """2. 股票指数价格/全收益/净收益混用必须阻断。"""
    comps = [
        _stock(cid="s1", w=0.5, basis=BASIS_PRICE, code="000300"),
        _stock(cid="s2", w=0.5, basis=BASIS_TOTAL, code="H00300"),
    ]
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=comps)
    assert r.status == STATUS_BLOCKED
    joined = " ".join(r.blocked_reasons)
    assert "口径不一致" in joined or "禁止混用" in joined


def test_02b_net_vs_total_not_interchangeable():
    """2b. 净收益与全收益是不同口径，不得互相替代。"""
    a = assess_component_basis(component_kind=COMPONENT_STOCK_INDEX,
                               basis=BASIS_NET, index_code="N00300",
                               index_code_specified_by_contract=True)
    assert a.known is True
    assert a.basis == BASIS_NET
    assert a.basis != BASIS_TOTAL


# ---------------------------------------------------------------- 3 债券口径不明
def test_03_bond_basis_unknown_blocked():
    """3. 债券指数收益口径不明确必须阻断正式计算。"""
    comps = [
        _stock(w=0.95),
        _bond(w=0.05, basis=None),
    ]
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=comps)
    assert r.status == STATUS_BLOCKED
    assert any("口径未知" in x for x in r.blocked_reasons)


def test_03b_bond_bases_distinct():
    """3b. 全价/净价/财富三种债券口径互不相等。"""
    bases = {BASIS_FULL_PRICE, BASIS_NET_PRICE, BASIS_WEALTH}
    assert len(bases) == 3


# ---------------------------------------------------------------- 4 未指定代码
def test_04_no_index_code_specified_blocked():
    """4. 合同未指定指数代码时不得自动选择候选指数。"""
    comps = [_stock(w=1.0, code="000300", specified=False)]
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=comps)
    assert r.status == STATUS_BLOCKED
    assert any("合同未指定指数代码" in x for x in r.blocked_reasons)


def test_04b_candidates_not_auto_selected():
    """4b. 000300 / H00300 / N00300 三个候选不得被自动择一。"""
    for code in ("000300", "H00300", "N00300"):
        comps = [_stock(w=1.0, code=code, specified=False)]
        r = compute_daily_benchmark(trade_date="2026-01-02",
                                    versions=[_v()], components=comps)
        assert r.status == STATUS_BLOCKED, code


# ---------------------------------------------------------------- 5 权重
def test_05_weight_sum_not_100_blocked():
    """5. 权重合计不为 100% 必须阻断。"""
    comps = [_stock(w=0.90), _cash(w=0.05)]   # 合计 95%
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=comps)
    assert r.status == STATUS_BLOCKED
    assert any("权重合计" in x for x in r.blocked_reasons)
    assert r.weight_total == pytest.approx(0.95)


def test_05b_negative_weight_blocked():
    comps = [_stock(w=1.10), _cash(w=-0.10)]
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=comps)
    assert r.status == STATUS_BLOCKED


# ---------------------------------------------------------------- 6 现金规则
def test_06_cash_rule_incomplete_blocked():
    """6. 现金利率计息规则不完整必须阻断。"""
    for bad in ({}, {"rate_value": 0.015},
                {"rate_value": 0.015, "day_count_basis": "ACT/365"},
                {"rate_value": 0.015, "day_count_basis": "ACT/365",
                 "compounding": "simple"}):
        comps = [_stock(w=0.95), _cash(w=0.05, rule=bad)]
        r = compute_daily_benchmark(trade_date="2026-01-02",
                                    versions=[_v()], components=comps)
        assert r.status == STATUS_BLOCKED, bad


def test_06b_cash_daily_return_no_assumption():
    """6b. 规则不完整时不得算出任何数字（抛异常而非猜）。"""
    with pytest.raises(ValueError):
        daily_cash_return({})
    with pytest.raises(ValueError):
        daily_cash_return({"rate_value": 0.015})
    # 规则完整时才计算
    assert daily_cash_return(CASH_RULE_OK) == pytest.approx(0.015 / 365)
    # 复利与单利不同
    comp = dict(CASH_RULE_OK, compounding="compound")
    assert daily_cash_return(comp) != daily_cash_return(CASH_RULE_OK)


# ---------------------------------------------------------------- 7 版本切换
def test_07_version_switch_selects_correctly():
    """7. 基准版本生效日期切换正确。"""
    v1 = _v("v1", "2026-01-01", "2026-05-31", "closed")
    v2 = _v("v2", "2026-06-01", None, VERSION_STATUS_ACTIVE)
    versions = [v1, v2]
    assert select_version_for_date(versions, "2026-05-31")["version"].version_id == "v1"
    assert select_version_for_date(versions, "2026-06-01")["version"].version_id == "v2"
    assert select_version_for_date(versions, "2026-09-01")["version"].version_id == "v2"
    # 首尾相接 -> 完整
    assert assess_timeline(versions).timeline_complete is True


def test_07b_outside_range_not_covered():
    """7b. 区间外日期不得被任何版本覆盖。"""
    v = _v("v1", "2026-06-01", None)
    sel = select_version_for_date([v], "2026-01-01")
    assert sel["status"] == "not_covered"
    assert sel["version"] is None


# ---------------------------------------------------------------- 8 旧版结束日
def test_08_old_version_end_not_fabricated():
    """8. 旧版本结束日期缺失时不得补造日期。"""
    v1 = _v("v1", "2020-01-01", None, VERSION_STATUS_UNKNOWN)
    v2 = _v("v2", "2026-11-30", None, VERSION_STATUS_ACTIVE)
    tl = assess_timeline([v1, v2])
    assert tl.timeline_complete is False
    assert "v1" in tl.open_ended_versions
    # 不得把结束日写成 2026-11-29
    assert v1.effective_to is None
    blob = str(tl.as_dict())
    assert "2026-11-29" not in blob


def test_08b_161005_boundary_not_inferred():
    """8b. 161005 场景：新版本 2026-11-30 生效，旧版结束日仍为 null。"""
    old = _v("v_old", "2020-01-01", None, VERSION_STATUS_UNKNOWN)
    new = _v("v_new", "2026-11-30", None, VERSION_STATUS_ACTIVE)
    tl = assess_timeline([old, new])
    assert tl.timeline_complete is False
    assert old.effective_to is None
    assert "2026-11-29" not in str(tl.as_dict())
    # 新版本当日应命中新版本
    assert select_version_for_date([old, new], "2026-11-30")["version"].version_id == "v_new"


# ---------------------------------------------------------------- 9 中间版本
def test_09_intermediate_version_unknown_incomplete():
    """9. 中间版本 unknown 时不得声称历史时间线完整。"""
    v1 = _v("v1", "2020-01-01", "2022-12-31", "closed")
    v3 = _v("v3", "2026-01-01", None, VERSION_STATUS_ACTIVE)
    tl = assess_timeline([v1, v3])
    assert tl.timeline_complete is False
    assert tl.unknown_gaps
    joined = str(tl.as_dict())
    assert "空档" in joined or "中间版本" in joined


# ---------------------------------------------------------------- 10 缺口
def test_10_missing_data_no_cross_gap():
    """10. 指数行情缺失时不得跨缺口计算。"""
    # 2026-01-01 与 2026-01-05 有数据，中间缺失
    pts = {"2026-01-01": 100.0, "2026-01-05": 110.0}
    comps = [_stock(w=1.0, points=pts)]
    r = compute_daily_benchmark(trade_date="2026-01-03",
                                versions=[_v()], components=comps)
    assert r.status in (STATUS_BLOCKED, STATUS_PARTIAL)
    assert any("无行情" in x for x in r.missing_components)
    assert r.benchmark_daily_return is None


def test_10b_beyond_last_point_no_extrapolation():
    """10b. 超出序列末日的日期不得外推。"""
    pts = {"2026-01-01": 100.0, "2026-01-02": 110.0}
    comps = [_stock(w=1.0, points=pts)]
    r = compute_daily_benchmark(trade_date="2026-01-08",
                                versions=[_v()], components=comps)
    assert r.status == STATUS_BLOCKED
    assert r.benchmark_daily_return is None


def test_10c_first_day_no_previous_point():
    """10c. 首日无前值不得当 0 收益。"""
    pts = {"2026-01-02": 110.0}
    comps = [_stock(w=1.0, points=pts)]
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=comps)
    assert r.status == STATUS_BLOCKED
    assert r.benchmark_daily_return is None


# ---------------------------------------------------------------- 11 未来数据
def test_11_future_data_blocked():
    """11. 未来数据不得进入历史计算。"""
    comps = [_stock(w=1.0, points={"2026-01-01": 100.0, "2026-01-02": 110.0})]
    r = compute_daily_benchmark(trade_date="2026-06-01",
                                versions=[_v()], components=comps,
                                as_of="2026-01-02")
    assert r.status == STATUS_BLOCKED
    assert any("未来数据" in x for x in r.blocked_reasons)


# ---------------------------------------------------------------- 12 可追溯
def test_12_result_traceable():
    """12. 结果必须可追溯到公式版本、数据源与证据。"""
    comps = [_stock(w=0.95), _cash(w=0.05)]
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=comps)
    assert r.status == STATUS_COMPUTABLE
    d = r.as_dict()
    assert d["version_id"] == "v1"
    assert d["formula"] == "test"
    assert d["traceable"]["version_id"] == "v1"
    assert d["basis_status"]
    assert d["data_quality"]["component_count"] == 2
    # 每个成分的口径必须记录
    for cid in ("s1", "c1"):
        assert cid in d["basis_status"]
        assert "basis" in d["basis_status"][cid]


# ---------------------------------------------------------------- 附加
def test_13_partial_when_some_components_missing():
    """部分成分缺数据 -> partial，且不给出正式基准收益。"""
    comps = [
        _stock(cid="s1", w=0.95,
               points={"2026-01-01": 100.0, "2026-01-02": 110.0}),
        ComponentSeries(component_id="s2", component_kind=COMPONENT_BOND_INDEX,
                        weight=0.05, points={},
                        contract_basis=BASIS_FULL_PRICE, index_code="X1",
                        index_code_specified_by_contract=True),
    ]
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=comps)
    assert r.status == STATUS_PARTIAL
    assert r.benchmark_daily_return is None
    assert r.data_quality["partial_weighted_return"] > 0


def test_14_price_point_not_double_differenced():
    """点位必须只差分一次：单期收益 = close/prev - 1。"""
    pts = {"2026-01-01": 100.0, "2026-01-02": 110.0}
    comps = [_stock(w=1.0, points=pts)]
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=comps)
    assert math.isclose(r.benchmark_daily_return, 0.10, rel_tol=1e-12)


def test_15_range_computation():
    """区间计算返回逐日结果与状态统计。"""
    pts = {"2026-01-01": 100.0, "2026-01-02": 110.0, "2026-01-05": 121.0}
    comps = [_stock(w=1.0, points=pts)]
    out = compute_range(start_date="2026-01-01", end_date="2026-01-05",
                        versions=[_v()], components=comps,
                        calendar=["2026-01-01", "2026-01-02", "2026-01-05"])
    assert out["day_count"] == 3
    assert out["status_counts"].get(STATUS_COMPUTABLE, 0) >= 1
    assert out["status_counts"].get(STATUS_BLOCKED, 0) >= 1   # 首日无前值


def test_16_infinite_and_zero_close_rejected():
    """inf / 0 / 负数收盘价不得参与计算。"""
    for bad in (float("inf"), 0.0, -1.0, float("nan")):
        pts = {"2026-01-01": 100.0, "2026-01-02": bad}
        comps = [_stock(w=1.0, points=pts)]
        r = compute_daily_benchmark(trade_date="2026-01-02",
                                    versions=[_v()], components=comps)
        assert r.status == STATUS_BLOCKED, bad


def test_17_native_basis_never_becomes_contract_basis():
    """指数自身收益类型不得被当作合同口径。"""
    cs = _stock(w=1.0, basis=None)
    cs.index_native_basis = BASIS_TOTAL
    cs.contract_basis = None
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=[cs])
    assert r.status == STATUS_BLOCKED
    assert any("口径未知" in x for x in r.blocked_reasons)


# ---------------------------------------------------------------- 真实样本
@pytest.mark.skipif(not DB.exists(), reason="数据库不存在")
def test_18_real_fund_001938_blocked():
    """001938：合同口径未核验 -> 必须阻断。"""
    from app.fund.benchmark_engine.service import assess_fund_benchmark
    r = assess_fund_benchmark("001938")
    assert r["status"] == STATUS_BLOCKED
    sr = r["sample_result"]
    assert sr["benchmark_daily_return"] is None
    assert sr["blocked_reasons"]


@pytest.mark.skipif(not DB.exists(), reason="数据库不存在")
def test_19_real_fund_050002_blocked():
    """050002：合同未指定指数代码与收益类型 -> 必须阻断。"""
    from app.fund.benchmark_engine.service import assess_fund_benchmark
    r = assess_fund_benchmark("050002")
    assert r["status"] == STATUS_BLOCKED
    sr = r["sample_result"]
    assert sr["benchmark_daily_return"] is None
    joined = " ".join(sr["blocked_reasons"])
    assert "合同未指定指数代码" in joined or "口径未知" in joined


@pytest.mark.skipif(not DB.exists(), reason="数据库不存在")
def test_20_real_fund_161005_timeline_incomplete():
    """161005：新版 2026-11-30 生效，旧版结束日 null，时间线不完整。"""
    from app.fund.benchmark_engine.service import assess_fund_benchmark
    r = assess_fund_benchmark("161005")
    assert r["status"] == STATUS_BLOCKED
    assert r["timeline"]["timeline_complete"] is False
    # 不得把旧版结束日写成 2026-11-29
    for v in r["versions"]:
        if v["effective_to"]:
            assert v["effective_to"] != "2026-11-29"


@pytest.mark.skipif(not DB.exists(), reason="数据库不存在")
def test_21_gates_still_closed():
    """所有门禁保持关闭。"""
    from app.fund.benchmark_engine.service import overall_gate
    g = overall_gate()
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["benchmark_fully_reproducible"] is False


@pytest.mark.skipif(not DB.exists(), reason="数据库不存在")
def test_22_database_readonly():
    """引擎只读，不写入数据库。"""
    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        before = conn.execute(
            "SELECT count(*) FROM benchmark_composite_component").fetchone()[0]
    finally:
        conn.close()
    from app.fund.benchmark_engine.service import assess_fund_benchmark
    assess_fund_benchmark("001938")
    conn = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    try:
        after = conn.execute(
            "SELECT count(*) FROM benchmark_composite_component").fetchone()[0]
        assert conn.execute("pragma integrity_check").fetchone()[0] == "ok"
    finally:
        conn.close()
    assert before == after


def test_23_no_vacuous_assertions():
    """AST 检查：本测试文件不得有恒真断言。"""
    import ast
    import re as _re
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    bad = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        e = node.test
        if isinstance(e, ast.Constant) and e.value is True:
            bad.append((node.lineno, "assert True"))
        if isinstance(e, ast.BoolOp):
            for v in e.values:
                if isinstance(v, ast.Constant) and v.value is True:
                    bad.append((node.lineno, "or/and True"))
        if isinstance(e, ast.IfExp):
            if isinstance(e.orelse, ast.Constant) and e.orelse.value is True:
                bad.append((node.lineno, "if-else True"))
        if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.Not):
            if isinstance(e.operand, ast.List) and not e.operand.elts:
                bad.append((node.lineno, "空列表恒真"))
        if isinstance(e, ast.Compare) and len(e.comparators) == 1:
            l, r = e.left, e.comparators[0]
            if (isinstance(l, ast.Constant) and isinstance(l.value, str)
                    and isinstance(r, ast.Constant)
                    and isinstance(r.value, str)):
                bad.append((node.lineno, "字符串字面量比较"))
    assert not bad, bad


# ---------------------------------------------------------------- 证据齐备可算
def test_24_evidence_complete_then_computable():
    """证据齐备时引擎确实能算出正确结果（对照被阻断的场景）。"""
    classs = [
        _stock(cid="hs300", w=0.90, code="000300", basis=BASIS_PRICE,
               points={"2026-11-30": 4000.0, "2026-12-01": 4040.0}),
        _bond(cid="cba", w=0.05, code="CBA00101", basis=BASIS_FULL_PRICE,
              points={"2026-11-30": 200.0, "2026-12-01": 200.4}),
        _cash(cid="dep", w=0.05),
    ]
    v = _v("v_new", "2026-11-30", None)
    r = compute_daily_benchmark(trade_date="2026-12-01",
                                versions=[v], components=classs)
    assert r.status == STATUS_COMPUTABLE, r.blocked_reasons
    exp = 0.90 * 0.01 + 0.05 * 0.002 + 0.05 * (0.015 / 365)
    assert math.isclose(r.benchmark_daily_return, exp, rel_tol=1e-12)


def test_25_weight_evidence_required():
    """权重必须带证据来源。"""
    cs = _stock(w=0.5)
    cs2 = _cash(w=0.5)
    cs2.weight_evidence = None
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=[cs, cs2])
    # 权重证据缺失不阻断数值计算，但必须可追溯
    assert r.as_dict()["traceable"]["evidence"]


def test_26_stock_and_bond_same_basis_not_conflict():
    """股票与债券使用各自合法口径不算冲突。"""
    comps = [
        _stock(w=0.90, basis=BASIS_PRICE),
        _bond(w=0.10, basis=BASIS_FULL_PRICE),
    ]
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=comps)
    assert r.status == STATUS_COMPUTABLE, r.blocked_reasons


def test_27_cross_type_conflict_detected():
    """同类型口径冲突检测函数本身正确。"""
    c = mixed_basis_conflict({
        "a": (COMPONENT_STOCK_INDEX, BASIS_PRICE),
        "b": (COMPONENT_STOCK_INDEX, BASIS_TOTAL),
        "c": (COMPONENT_BOND_INDEX, BASIS_FULL_PRICE),
    })
    assert len(c) == 1
    assert c[0]["component_kind"] == COMPONENT_STOCK_INDEX
    assert set(c[0]["components"]) == {"a", "b"}


def test_28_timeline_open_ended_old_version_detected():
    """开放结束的旧版本必须被识别为不完整。"""
    v1 = _v("v1", "2020-01-01", None, VERSION_STATUS_UNKNOWN)
    v2 = _v("v2", "2026-11-30", None, VERSION_STATUS_ACTIVE)
    tl = assess_timeline([v1, v2])
    assert tl.timeline_complete is False
    assert "v1" in tl.open_ended_versions
    # 版本 1 的结束日必须仍是 None
    assert v1.effective_to is None


def test_29_engine_does_not_mutate_inputs():
    """引擎不得修改传入的点位字典或版本对象。"""
    pts = {"2026-01-01": 100.0, "2026-01-02": 110.0}
    snapshot = dict(pts)
    cs = _stock(w=1.0, points=pts)
    v = _v()
    compute_daily_benchmark(trade_date="2026-01-02", versions=[v],
                            components=[cs])
    assert pts == snapshot
    assert v.effective_to is None


def test_30_no_forward_fill_flag():
    """结果中必须能看出是否发生过填充（本引擎从不填充）。"""
    pts = {"2026-01-01": 100.0, "2026-01-05": 110.0}
    cs = _stock(w=1.0, points=pts)
    r = compute_daily_benchmark(trade_date="2026-01-03",
                                versions=[_v()], components=[cs])
    d = r.as_dict()
    assert d["benchmark_daily_return"] is None
    assert d["data_quality"]["missing_count"] >= 1
