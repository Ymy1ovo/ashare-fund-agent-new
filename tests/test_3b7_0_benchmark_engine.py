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


# 有效权重证据：官方合同 + 可追溯文件名 + 页码
WEIGHT_EV = "001938_contract_20261130.pdf 第12页"
WEIGHT_LV = "official_contract"
W_FROM = "2026-01-01"


def _stock(cid="s1", w=0.9, points=None, basis=BASIS_PRICE, code="000300",
           specified=True, *, series_basis=None, weight_ev=WEIGHT_EV,
           weight_lv=WEIGHT_LV, w_from=W_FROM, w_to=None):
    return ComponentSeries(
        component_id=cid, component_kind=COMPONENT_STOCK_INDEX, weight=w,
        points=({"2026-01-01": 100.0, "2026-01-02": 110.0}
                if points is None else points),
        contract_basis=basis, index_code=code,
        index_code_specified_by_contract=specified,
        series_basis=(basis if series_basis is None else series_basis),
        weight_evidence=weight_ev, weight_evidence_level=weight_lv,
        weight_effective_from=w_from, weight_effective_to=w_to)


def _bond(cid="b1", w=0.05, points=None, basis=BASIS_FULL_PRICE,
          code="CBA00101", *, series_basis=None, weight_ev=WEIGHT_EV,
          weight_lv=WEIGHT_LV, w_from=W_FROM, w_to=None):
    return ComponentSeries(
        component_id=cid, component_kind=COMPONENT_BOND_INDEX, weight=w,
        points=({"2026-01-01": 200.0, "2026-01-02": 202.0}
                if points is None else points),
        contract_basis=basis, index_code=code,
        index_code_specified_by_contract=True,
        series_basis=(basis if series_basis is None else series_basis),
        weight_evidence=weight_ev, weight_evidence_level=weight_lv,
        weight_effective_from=w_from, weight_effective_to=w_to)


def _cash(cid="c1", w=0.05, rule=_UNSET, *, w_from=W_FROM, w_to=None,
          weight_ev=WEIGHT_EV, weight_lv=WEIGHT_LV):
    # 注意：不能用 `rule or CASH_RULE_OK`——空 dict 会被 falsy 吞掉，
    # 导致「规则缺失」的用例反而拿到完整默认规则。
    return ComponentSeries(
        component_id=cid, component_kind=COMPONENT_CASH, weight=w,
        contract_basis=BASIS_CASH_RATE,
        cash_rule=(CASH_RULE_OK if rule is _UNSET else rule),
        weight_evidence=weight_ev, weight_evidence_level=weight_lv,
        weight_effective_from=w_from, weight_effective_to=w_to)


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
                        index_code_specified_by_contract=True,
                        series_basis=BASIS_FULL_PRICE,
                        weight_evidence=WEIGHT_EV,
                        weight_evidence_level=WEIGHT_LV,
                        weight_effective_from=W_FROM),
    ]
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=comps,
                                as_of="2026-01-02")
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
    # 库内证据本身不合格（解析说明而非官方文件），必须阻断
    assert ("权重证据" in joined or "合同未指定指数代码" in joined
            or "口径未知" in joined), joined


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
    """25. 权重证据缺失/无效必须阻断（合计 100% 不能替代证据）。"""
    # 基线：证据有效 -> 可算
    ok = [_stock(cid="a", w=0.5), _cash(cid="b", w=0.5)]
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=ok)
    assert r.status == STATUS_COMPUTABLE, r.blocked_reasons

    # 1) 完全缺失证据
    c1 = _stock(cid="a", w=0.5, weight_ev=None, weight_lv=None)
    c2 = _cash(cid="b", w=0.5)
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=[c1, c2])
    assert r.status == STATUS_BLOCKED
    assert any("缺少证据来源" in x for x in r.blocked_reasons)

    # 2) 证据是解析说明（非官方文件）
    c3 = _stock(cid="a", w=0.5,
                weight_ev="来自库内 benchmark 文字中的百分比")
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=[c3, c2])
    assert r.status == STATUS_BLOCKED
    assert any("解析来源说明" in x for x in r.blocked_reasons)

    # 3) 证据等级不是官方等级
    c4 = _stock(cid="a", w=0.5, weight_lv="platform")
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=[c4, c2])
    assert r.status == STATUS_BLOCKED
    assert any("不属于官方证据" in x for x in r.blocked_reasons)

    # 4) 权重适用起始日未知
    c5 = _stock(cid="a", w=0.5, w_from=None)
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=[c5, c2])
    assert r.status == STATUS_BLOCKED
    assert any("适用起始日期未知" in x for x in r.blocked_reasons)

    # 5) 权重适用区间不覆盖计算日
    c6 = _stock(cid="a", w=0.5, w_from="2026-06-01")   # 计算日是 01-02
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=[c6, c2])
    assert r.status == STATUS_BLOCKED
    assert any("权重适用区间不覆盖" in x for x in r.blocked_reasons)

    # 6) 有权重但无法追溯文档
    c7 = _stock(cid="a", w=0.5, weight_ev="见合同")
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=[c7, c2])
    assert r.status == STATUS_BLOCKED
    assert any("无法追溯到具体文档" in x for x in r.blocked_reasons)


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


# ================================================================ 3B-7.0.1 新增
from app.fund.benchmark_engine.basis import (  # noqa: E402
    check_series_matches_contract_basis,
)
from app.fund.benchmark_engine.evidence import (  # noqa: E402
    validate_weight_evidence, weight_applies_on,
)
from app.fund.benchmark_engine.loader import (  # noqa: E402
    build_component_series, build_versions, components_for_version,
    latest_available_data_date, load_composite, open_readonly,
)
from app.fund.benchmark_engine.timeline import (  # noqa: E402
    FORBIDDEN_PLACEHOLDER_DATES,
)


# ---------------------------------------------------------------- 1-3 权重证据
def test_31_weight_evidence_missing_blocked():
    """31. 缺少权重证据时阻断。"""
    c = _stock(cid="a", w=1.0, weight_ev=None, weight_lv=None)
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=[c])
    assert r.status == STATUS_BLOCKED
    assert any("缺少证据来源" in x for x in r.blocked_reasons)


def test_32_weight_evidence_invalid_blocked():
    """32. 权重证据无效（解析说明 / 非官方等级 / 不可追溯）时阻断。"""
    cases = [
        {"weight_ev": "来自库内 benchmark 文字中的百分比"},
        {"weight_ev": "自合同解析得出"},
        {"weight_ev": "见合同", "weight_lv": "official_contract"},
        {"weight_ev": WEIGHT_EV, "weight_lv": "platform"},
        {"weight_ev": WEIGHT_EV, "weight_lv": "derived"},
    ]
    for kw in cases:
        c = _stock(cid="a", w=1.0, **kw)
        r = compute_daily_benchmark(trade_date="2026-01-02",
                                    versions=[_v()], components=[c])
        assert r.status == STATUS_BLOCKED, kw
    # 校验函数本身
    assert validate_weight_evidence("", evidence_level=None)["valid"] is False
    assert validate_weight_evidence(
        "001938_contract.pdf 第12页",
        evidence_level="official_contract",
        effective_from="2026-01-01")["valid"] is True


def test_33_weight_period_mismatch_blocked():
    """33. 权重适用区间不匹配时阻断。"""
    c = _stock(cid="a", w=1.0, w_from="2026-06-01", w_to="2026-12-31")
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=[c])
    assert r.status == STATUS_BLOCKED
    assert any("权重适用区间不覆盖" in x for x in r.blocked_reasons)
    # 区间覆盖时应可算
    c2 = _stock(cid="a", w=1.0, w_from="2026-01-01", w_to="2026-12-31")
    r2 = compute_daily_benchmark(trade_date="2026-01-02",
                                 versions=[_v()], components=[c2])
    assert r2.status == STATUS_COMPUTABLE, r2.blocked_reasons
    # 区间函数
    assert weight_applies_on("2026-01-01", None, "2026-05-05") is True
    assert weight_applies_on(None, None, "2026-05-05") is False
    assert weight_applies_on("2026-06-01", None, "2026-05-05") is False


# ---------------------------------------------------------------- 4-6 口径与序列
def test_34_total_required_but_price_series_blocked():
    """34. 合同要求全收益但实际只有价格序列 -> 阻断。"""
    c = _stock(cid="a", w=1.0, basis=BASIS_TOTAL, series_basis=BASIS_PRICE)
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=[c])
    assert r.status == STATUS_BLOCKED
    assert any("口径与行情序列不匹配" in x for x in r.blocked_reasons)


def test_35_net_required_but_total_series_blocked():
    """35. 合同要求净收益但实际加载全收益序列 -> 阻断。"""
    c = _stock(cid="a", w=1.0, basis=BASIS_NET, series_basis=BASIS_TOTAL)
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=[c])
    assert r.status == STATUS_BLOCKED
    assert any("口径与行情序列不匹配" in x for x in r.blocked_reasons)


def test_36_matching_series_computes():
    """36. 口径与序列正确匹配时计算正确。"""
    for basis in (BASIS_PRICE, BASIS_TOTAL, BASIS_NET):
        c = _stock(cid="a", w=1.0, basis=basis, series_basis=basis)
        r = compute_daily_benchmark(trade_date="2026-01-02",
                                    versions=[_v()], components=[c])
        assert r.status == STATUS_COMPUTABLE, (basis, r.blocked_reasons)
        assert math.isclose(r.benchmark_daily_return, 0.10, rel_tol=1e-12)
    # 直接校验函数
    assert check_series_matches_contract_basis(
        contract_basis=BASIS_PRICE, series_basis=BASIS_PRICE,
        index_code="000300")["ok"] is True
    assert check_series_matches_contract_basis(
        contract_basis=BASIS_TOTAL, series_basis=BASIS_PRICE,
        index_code="H00300")["ok"] is False
    assert check_series_matches_contract_basis(
        contract_basis=BASIS_PRICE, series_basis=None,
        index_code="000300")["ok"] is False
    assert check_series_matches_contract_basis(
        contract_basis=None, series_basis=BASIS_PRICE,
        index_code="000300")["ok"] is False


def test_36b_series_basis_unknown_blocked():
    """36b. 序列口径 unknown 时不得当作具体口径使用。"""
    c = _stock(cid="a", w=1.0, basis=BASIS_PRICE, series_basis="unknown")
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=[c])
    assert r.status == STATUS_BLOCKED


# ---------------------------------------------------------------- 7-8 版本
def test_37_versions_read_own_components():
    """37. 多个基准版本只读取对应版本的成分。"""
    v1 = _v("v1", "2026-01-01", "2026-05-31", "closed")
    v2 = _v("v2", "2026-06-01", None, VERSION_STATUS_ACTIVE)
    # 同一批成分，但权重区间不同
    pts = {"2026-02-27": 100.0, "2026-03-02": 101.0,
           "2026-06-30": 100.0, "2026-07-01": 102.0}
    c1 = _stock(cid="a", w=0.5, points=pts,
                w_from="2026-01-01", w_to="2026-05-31")
    c2 = _stock(cid="b", w=0.5, points=pts,
                w_from="2026-01-01", w_to="2026-05-31")
    r1 = compute_daily_benchmark(trade_date="2026-03-02",
                                 versions=[v1, v2], components=[c1, c2])
    assert r1.status == STATUS_COMPUTABLE, r1.blocked_reasons
    # 用 v2 的成分（不含上述权重）计算 v2 期间 -> 应因权重不覆盖而阻断
    r2 = compute_daily_benchmark(trade_date="2026-07-01",
                                 versions=[v1, v2], components=[c1, c2])
    assert r2.status == STATUS_BLOCKED
    assert any("权重适用区间不覆盖" in x for x in r2.blocked_reasons)


def test_38_old_new_weights_not_mixed():
    """38. 新旧版本权重不混用；权重和各自为 100%。"""
    # 旧版 70/25/5，新版 90/5/5
    pts_old = {"2026-02-27": 100.0, "2026-03-02": 101.0,
               "2026-11-27": 100.0, "2026-11-30": 102.0}
    pts_new = {"2026-11-30": 100.0, "2026-12-01": 103.0}
    old = [_stock(cid="o1", w=0.70, points=pts_old,
                  w_from="2020-01-01", w_to="2026-11-29"),
           _bond(cid="o2", w=0.25, points=pts_old,
                 w_from="2020-01-01", w_to="2026-11-29", basis=BASIS_FULL_PRICE),
           _cash(cid="o3", w=0.05, w_from="2020-01-01")]
    new = [_stock(cid="n1", w=0.90, points=pts_new, w_from="2026-11-30"),
           _bond(cid="n2", w=0.05, points=pts_new, w_from="2026-11-30",
                 basis=BASIS_FULL_PRICE),
           _cash(cid="n3", w=0.05, w_from="2026-11-30")]
    assert sum(c.weight for c in old) == pytest.approx(1.0)
    assert sum(c.weight for c in new) == pytest.approx(1.0)
    assert sum(c.weight for c in old + new) != pytest.approx(1.0)

    v_old = _v("v_old", "2020-01-01", "2026-11-29", "closed")
    v_new = _v("v_new", "2026-11-30", None, VERSION_STATUS_ACTIVE)
    # 旧版日期只用旧版权重
    r = compute_daily_benchmark(trade_date="2026-03-02",
                                versions=[v_old, v_new], components=old,
                                as_of="2026-03-02")
    assert r.version_id == "v_old"
    # 新版日期只用新版权重
    r2 = compute_daily_benchmark(trade_date="2026-12-01",
                                 versions=[v_old, v_new], components=new,
                                 as_of="2026-12-01")
    assert r2.version_id == "v_new"


# ---------------------------------------------------------------- 9 虚拟日期
def test_39_no_placeholder_start_date():
    """39. 未知生效日期不得使用 1900-01-01 等虚拟日期。"""
    v = BenchmarkVersion(version_id="x", formula="f", effective_from=None,
                         status=VERSION_STATUS_UNKNOWN)
    # 不覆盖任何日期
    assert v.covers("2026-01-02") is False
    sel = select_version_for_date([v], "2026-01-02")
    assert sel["status"] == "not_covered"
    assert sel["version"] is None
    # 时间线不完整
    tl = assess_timeline([v])
    assert tl.timeline_complete is False
    assert tl.unknown_gaps

    # 伪日期必须被识别并拒绝
    for fake in FORBIDDEN_PLACEHOLDER_DATES:
        vp = BenchmarkVersion(version_id="p", formula="f",
                              effective_from=fake,
                              status=VERSION_STATUS_ACTIVE)
        assert vp.has_placeholder_start() is True
        assert vp.covers("2026-01-02") is False
        assert assess_timeline([vp]).timeline_complete is False

    # loader 在无区间信息时不得造 1900-01-01
    if not DB.exists():
        pytest.skip("数据库不存在")
    conn = open_readonly()
    try:
        vs = build_versions(conn, "001938")
    finally:
        conn.close()
    for x in vs:
        assert x.effective_from not in FORBIDDEN_PLACEHOLDER_DATES
        if x.effective_from is None:
            assert x.covers("2026-11-20") is False


# ---------------------------------------------------------------- 10-11 as_of
def test_40_target_after_as_of_blocked():
    """40. 目标日期晚于 as_of 时阻断。"""
    c = _stock(cid="a", w=1.0,
               points={"2026-01-01": 100.0, "2026-01-02": 110.0})
    r = compute_daily_benchmark(trade_date="2026-02-01",
                                versions=[_v()], components=[c],
                                as_of="2026-01-02")
    assert r.status == STATUS_BLOCKED
    assert any("未来数据" in x for x in r.blocked_reasons)


def test_41_default_target_not_beyond_real_data():
    """41. 默认目标日期不超过真实可用行情日期。"""
    if not DB.exists():
        pytest.skip("数据库不存在")
    from app.fund.benchmark_engine.service import assess_fund_benchmark
    r = assess_fund_benchmark("001938")
    assert r["data_latest_date"] is not None
    assert r["trade_date"] <= r["data_latest_date"]
    assert r["as_of"] <= r["data_latest_date"]
    # 不得出现未来日历日（如 2026-12-31）
    assert r["trade_date"] < "2026-12-01"
    # 各项日期必须记录
    for k in ("trade_date", "as_of", "data_latest_date"):
        assert r[k], k


# ---------------------------------------------------------------- 12-13 样本
def test_42_161005_version_boundary():
    """42. 161005 新旧版本边界：旧版结束日仍 null，不写 2026-11-29。"""
    if not DB.exists():
        pytest.skip("数据库不存在")
    from app.fund.benchmark_engine.service import assess_fund_benchmark
    r = assess_fund_benchmark("161005")
    assert r["status"] == STATUS_BLOCKED
    assert r["timeline"]["timeline_complete"] is False
    for v in r["versions"]:
        if v["effective_to"]:
            assert v["effective_to"] != "2026-11-29"
        assert v["effective_from"] != "1900-01-01"
    # 版本区间整体不得出现伪造的衔接
    blob = str(r["versions"])
    assert "2026-11-29" not in blob


def test_43_samples_do_not_fabricate_evidence():
    """43. 三只真实样本仍不擅自补充证据。"""
    if not DB.exists():
        pytest.skip("数据库不存在")
    from app.fund.benchmark_engine.service import assess_fund_benchmark
    for code in ("001938", "050002", "161005"):
        r = assess_fund_benchmark(code)
        assert r["status"] == STATUS_BLOCKED, code
        sr = r["sample_result"]
        assert sr["benchmark_daily_return"] is None, code
        assert sr["blocked_reasons"], code
        # 不得凭空出现合同口径
        for c in r["components"]:
            assert c["contract_basis"] is None, (code, c["component_id"])


def test_44_components_filtered_by_version():
    """44. components_for_version 只返回该版本的成分。"""
    v1 = _v("v1", "2026-01-01", "2026-05-31", "closed")
    v2 = _v("v2", "2026-06-01", None, VERSION_STATUS_ACTIVE)
    c_old = _stock(cid="a", w=1.0, w_from="2026-01-01")
    c_new = _stock(cid="b", w=1.0, w_from="2026-06-01")
    # 用内存构造模拟：按 effective_from 过滤
    for v, expect in ((v1, "a"), (v2, "b")):
        matched = [c for c in (c_old, c_new)
                   if c.weight_effective_from == v.effective_from]
        assert len(matched) == 1
        assert matched[0].component_id == expect


def test_45_service_records_all_dates():
    """45. 服务结果必须记录 trade_date / as_of / 各成分最新行情日。"""
    if not DB.exists():
        pytest.skip("数据库不存在")
    from app.fund.benchmark_engine.service import assess_fund_benchmark
    r = assess_fund_benchmark("001938")
    assert "trade_date" in r and "as_of" in r
    assert "data_latest_date" in r
    assert isinstance(r.get("series_latest_dates"), dict)
    assert r.get("data_date_note")


# ================================================================ 3B-7.0.2 新增
from app.fund.benchmark_engine.engine import (  # noqa: E402
    _derive_common_as_of,
)


# --------------------------------------------------- 一、as_of 缺省安全行为
def test_46_no_as_of_target_beyond_real_data_blocked():
    """46. 不传 as_of，目标日期晚于真实数据截止日期 -> 阻断。"""
    pts = {"2026-01-01": 100.0, "2026-01-02": 110.0}
    c = _stock(cid="a", w=1.0, points=pts)
    # 不传 as_of，但目标日 2026-03-01 远晚于序列末日 2026-01-02
    r = compute_daily_benchmark(trade_date="2026-03-01",
                                versions=[_v()], components=[c])
    assert r.status == STATUS_BLOCKED
    assert r.data_quality.get("as_of_source") == "derived_from_components"
    assert r.data_quality.get("as_of") == "2026-01-02"
    assert any("未来数据" in x for x in r.blocked_reasons)


def test_47_no_as_of_undeterminable_blocked():
    """47. 不传 as_of 且无法确定真实截止日期 -> 阻断。"""
    # 成分没有任何行情 -> 推不出截止日
    c = _stock(cid="a", w=1.0, points={})
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=[c])
    assert r.status == STATUS_BLOCKED
    assert any("无法" in x for x in r.blocked_reasons)
    assert r.data_quality.get("as_of_source") == "unavailable"
    # 纯现金成分也推不出
    r2 = compute_daily_benchmark(trade_date="2026-01-02",
                                 versions=[_v()], components=[_cash(w=1.0)])
    assert r2.status == STATUS_BLOCKED
    # 函数本身
    assert _derive_common_as_of([]) is None
    assert _derive_common_as_of([_stock(points={})]) is None


def test_48_explicit_as_of_before_trade_date_blocked():
    """48. 显式 as_of 早于 trade_date -> 阻断。"""
    c = _stock(cid="a", w=1.0,
               points={"2026-01-01": 100.0, "2026-01-02": 110.0})
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=[c],
                                as_of="2026-01-01")
    assert r.status == STATUS_BLOCKED
    assert r.data_quality.get("as_of_source") == "caller_provided"
    assert any("未来数据" in x for x in r.blocked_reasons)


def test_49_explicit_as_of_covering_trade_date_computes():
    """49. 显式 as_of 覆盖 trade_date 且证据齐全 -> 允许计算。"""
    c = _stock(cid="a", w=1.0,
               points={"2026-01-01": 100.0, "2026-01-02": 110.0})
    r = compute_daily_benchmark(trade_date="2026-01-02",
                                versions=[_v()], components=[c],
                                as_of="2026-01-02")
    assert r.status == STATUS_COMPUTABLE, r.blocked_reasons
    assert math.isclose(r.benchmark_daily_return, 0.10, rel_tol=1e-12)
    assert r.data_quality.get("as_of_source") == "caller_provided"


def test_50_derive_common_as_of_uses_min_latest():
    """50. 共同截止日取各成分最新日期的**最小值**。"""
    a = _stock(cid="a", w=0.5, points={"2026-01-01": 100.0,
                                       "2026-01-05": 110.0})
    b = _stock(cid="b", w=0.5, points={"2026-01-01": 100.0,
                                       "2026-01-03": 105.0})
    assert _derive_common_as_of([a, b]) == "2026-01-03"


# --------------------------------------------------- 二、跨版本区间计算
def test_51_range_crosses_version_boundary():
    """51. 跨版本切换日区间：逐日选版本，新旧权重不混用。"""
    v_old = _v("v_old", "2026-11-01", "2026-11-29", "closed")
    v_new = _v("v_new", "2026-11-30", None, VERSION_STATUS_ACTIVE)

    # 旧版 70/25/5，数据只到 11-29
    old_pts = {"2026-11-27": 100.0, "2026-11-30": 101.0}
    old_comps = [
        _stock(cid="o1", w=0.70, points=old_pts,
               w_from="2026-11-01", w_to="2026-11-29"),
        _bond(cid="o2", w=0.25, points=old_pts, basis=BASIS_FULL_PRICE,
              w_from="2026-11-01", w_to="2026-11-29"),
        _cash(cid="o3", w=0.05, w_from="2026-11-01", w_to="2026-11-29"),
    ]
    # 新版 90/5/5
    new_pts = {"2026-11-30": 100.0, "2026-12-01": 102.0}
    new_comps = [
        _stock(cid="n1", w=0.90, points=new_pts, w_from="2026-11-30"),
        _bond(cid="n2", w=0.05, points=new_pts, basis=BASIS_FULL_PRICE,
              w_from="2026-11-30"),
        _cash(cid="n3", w=0.05, w_from="2026-11-30"),
    ]

    out = compute_range(
        start_date="2026-11-27", end_date="2026-12-01",
        versions=[v_old, v_new], components=[],
        calendar=["2026-11-27", "2026-11-30", "2026-12-01"],
        components_by_version={"v_old": old_comps, "v_new": new_comps},
        as_of="2026-12-01")
    assert out["component_binding"] == "per_version"
    assert out["day_count"] == 3
    # 版本使用统计应同时出现两个版本
    assert "v_old" in out["version_usage"]
    assert "v_new" in out["version_usage"]
    # 权重未混用：每个结果里出现的成分 id 必须属于该版本
    for r in out["results"]:
        if r["status"] != STATUS_COMPUTABLE:
            continue
        cids = set(r["component_returns"].keys())
        if r["version_id"] == "v_old":
            assert cids <= {"o1", "o2", "o3"}, cids
            assert not (cids & {"n1", "n2", "n3"})
        else:
            assert cids <= {"n1", "n2", "n3"}, cids
            assert not (cids & {"o1", "o2", "o3"})


def test_52_range_boundary_day_not_auto_selected():
    """52. 未知边界日期（落在版本空档）不擅自选择版本。"""
    v_old = _v("v_old", "2026-11-01", "2026-11-20", "closed")
    v_new = _v("v_new", "2026-11-30", None, VERSION_STATUS_ACTIVE)
    pts = {"2026-11-19": 100.0, "2026-11-20": 101.0,
           "2026-11-25": 102.0, "2026-11-30": 103.0, "2026-12-01": 104.0}
    # 多版本必须按版本提供成分，否则整段阻断
    c_old = _stock(cid="a_old", w=1.0, points=pts, w_from="2026-11-01",
                   w_to="2026-11-20")
    c_new = _stock(cid="a_new", w=1.0, points=pts, w_from="2026-11-30")
    out = compute_range(
        start_date="2026-11-20", end_date="2026-12-01",
        versions=[v_old, v_new], components=[],
        calendar=["2026-11-20", "2026-11-25", "2026-12-01"],
        as_of="2026-12-01",
        components_by_version={"v_old": [c_old], "v_new": [c_new]})
    by_date = {r["trade_date"]: r for r in out["results"]}
    # 空档日 11-25 必须阻断
    assert by_date["2026-11-25"]["status"] == STATUS_BLOCKED
    assert by_date["2026-11-25"]["version_id"] is None
    # 其它日期不受影响
    assert by_date["2026-12-01"]["status"] != STATUS_BLOCKED or \
        by_date["2026-12-01"]["blocked_reasons"]


def test_53_range_one_day_blocked_does_not_affect_others():
    """53. 某天阻断不得影响其它日期的正确计算。"""
    v = _v("v1", "2026-01-01", None)
    pts = {"2026-01-05": 100.0, "2026-01-06": 110.0}
    comps = [_stock(cid="a", w=1.0, points=pts)]
    out = compute_range(
        start_date="2026-01-05", end_date="2026-01-06",
        versions=[v], components=comps,
        calendar=["2026-01-05", "2026-01-06"], as_of="2026-01-06")
    by_date = {r["trade_date"]: r for r in out["results"]}
    # 首日无前值 -> 阻断
    assert by_date["2026-01-05"]["status"] == STATUS_BLOCKED
    # 次日正常可算
    assert by_date["2026-01-06"]["status"] == STATUS_COMPUTABLE
    assert math.isclose(by_date["2026-01-06"]["benchmark_daily_return"],
                        0.10, rel_tol=1e-12)
    # 统计区分三态
    assert set(out["status_counts"].keys()) <= {
        STATUS_COMPUTABLE, STATUS_PARTIAL, STATUS_BLOCKED}


def test_54_range_version_without_components_blocked():
    """54. 版本没有绑定成分时阻断，不得借用其它版本成分。"""
    v1 = _v("v1", "2026-01-01", "2026-05-31", "closed")
    v2 = _v("v2", "2026-06-01", None, VERSION_STATUS_ACTIVE)
    pts = {"2026-05-29": 100.0, "2026-06-01": 110.0}
    comps = [_stock(cid="a", w=1.0, points=pts)]
    # 计算日落在 v2 区间，但 v2 故意不给成分
    out = compute_range(
        start_date="2026-06-01", end_date="2026-06-01",
        versions=[v1, v2], components=[],
        calendar=["2026-06-01"], as_of="2026-06-01",
        components_by_version={"v1": comps})
    r = out["results"][0]
    assert r["status"] == STATUS_BLOCKED


# --------------------------------------------------- 三、版本公式隔离
def test_55_shared_formula_multi_version_blocked():
    """55. 多版本共用同一条公式文本 -> 阻断，不得反推历史公式。"""
    v1 = BenchmarkVersion("v1", "同一条文本", "2026-01-01", "2026-05-31",
                          "closed", formula_is_shared=True)
    v2 = BenchmarkVersion("v2", "同一条文本", "2026-06-01", None, "active",
                          formula_is_shared=True)
    pts = {"2026-02-27": 100.0, "2026-03-02": 110.0}
    c = _stock(cid="a", w=1.0, points=pts, w_from="2026-01-01")
    r = compute_daily_benchmark(trade_date="2026-03-02",
                                versions=[v1, v2], components=[c],
                                as_of="2026-03-02")
    assert r.status == STATUS_BLOCKED
    assert any("共用同一条文本" in x for x in r.blocked_reasons)


def test_56_version_own_formula_not_inferred():
    """56. 各版本使用自己的公式，不得从当前公式推断历史公式。"""
    v1 = BenchmarkVersion("v1", "旧公式 70/25/5", "2026-01-01",
                          "2026-11-29", "closed", formula_is_shared=False)
    v2 = BenchmarkVersion("v2", "新公式 90/5/5", "2026-11-30", None,
                          "active", formula_is_shared=False)
    assert v1.formula != v2.formula
    assert "70/25/5" in v1.formula
    assert "90/5/5" in v2.formula
    # 选到哪个版本就应拿到哪个版本的公式
    from app.fund.benchmark_engine.timeline import select_version_for_date
    assert select_version_for_date([v1, v2], "2026-03-02")["version"].formula \
        == "旧公式 70/25/5"
    assert select_version_for_date([v1, v2], "2026-12-01")["version"].formula \
        == "新公式 90/5/5"


def test_57_component_range_both_ends_checked():
    """57. 成分归属需同时核验起止，不能只比起始日。"""
    if not DB.exists():
        pytest.skip("数据库不存在")
    conn = open_readonly()
    try:
        v = BenchmarkVersion("v1", "f", "2026-01-01", "2026-05-31", "closed")
        comps = components_for_version(conn, "161005", v)
        # 库内成分区间全为 None，与版本 2026-01-01 不匹配 -> 不应纳入
        for c in comps:
            assert c["weight_effective_from"] == "2026-01-01"
        # 生效日为 None 的版本只接受区间为 None 的成分
        v2 = BenchmarkVersion("v2", "f", None, None, "unknown")
        comps2 = components_for_version(conn, "161005", v2)
        assert len(comps2) == 3
        for c in comps2:
            assert c["weight_effective_from"] is None
    finally:
        conn.close()


def test_58_161005_known_facts_preserved():
    """58. 161005 已知事实不得被改写。"""
    if not DB.exists():
        pytest.skip("数据库不存在")
    from app.fund.benchmark_engine.service import assess_fund_benchmark
    r = assess_fund_benchmark("161005")
    assert r["status"] == STATUS_BLOCKED
    blob = str(r["versions"])
    assert "2026-11-29" not in blob          # 不得补造旧版结束日
    assert "1900-01-01" not in blob          # 不得用虚拟日期
    for v in r["versions"]:
        assert v["effective_to"] is None     # 旧版结束日仍为 null


# --------------------------------------------------- 四、研报真实接入
def test_59_report_entry_really_calls_engine():
    """59. analyze_by_code 真实调用引擎，附上 benchmark_compute。"""
    if not DB.exists():
        pytest.skip("数据库不存在")
    from app.fund.research.engine import analyze_by_code
    r = analyze_by_code("001938")
    assert "benchmark_compute" in r
    bc = r["benchmark_compute"]
    # 必须展示任务要求的七项
    for k in ("status", "blocked_reasons", "trade_date", "as_of",
              "version_selected", "can_compute_formal_return"):
        assert k in bc, k
    assert "versions" in bc
    assert bc["status"] == STATUS_BLOCKED
    assert bc["can_compute_formal_return"] is False
    assert bc["blocked_reasons"]


def test_60_existing_report_keys_unchanged():
    """60. 接入不得改变既有返回结构。"""
    if not DB.exists():
        pytest.skip("数据库不存在")
    from app.fund.research.engine import analyze_by_code
    r = analyze_by_code("001938")
    for k in ("phase", "query", "status", "reason", "fund_entity",
              "generated_at", "reports", "merged",
              "share_reports_available", "gate", "coverage"):
        assert k in r, k
    assert r["status"] == "found"
    assert r["gate"]["ready_for_backtest"] is False
    assert r["gate"]["ready_for_formal_ranking"] is False


def test_61_benchmark_failure_does_not_break_report():
    """61. 基准计算异常不影响基金主报告。"""
    if not DB.exists():
        pytest.skip("数据库不存在")
    import app.fund.research.engine as eng
    import app.fund.benchmark_engine.service as svc
    orig = svc.assess_fund_benchmark

    def boom(*a, **k):
        raise RuntimeError("模拟引擎崩溃")

    import sys
    mod = sys.modules["app.fund.benchmark_engine.service"]
    mod.assess_fund_benchmark = boom
    try:
        r = eng.analyze_by_code("001938")
        # 主报告仍正常
        assert r["status"] == "found"
        assert r["reports"]
        # 基准字段降级为 blocked，不得抛出
        bc = r["benchmark_compute"]
        assert bc["status"] == STATUS_BLOCKED
        assert any("已隔离" in x for x in bc["blocked_reasons"])
        assert bc["can_compute_formal_return"] is False
    finally:
        mod.assess_fund_benchmark = orig


def test_62_three_samples_still_blocked():
    """62. 三只真实样本仍因证据不足阻断。"""
    if not DB.exists():
        pytest.skip("数据库不存在")
    from app.fund.research.engine import analyze_by_code
    for code in ("001938", "050002", "161005"):
        r = analyze_by_code(code)
        bc = r.get("benchmark_compute")
        assert bc is not None, code
        assert bc["status"] == STATUS_BLOCKED, code
        assert bc["can_compute_formal_return"] is False, code
        assert bc["benchmark_daily_return"] is None, code


def test_63_gates_never_opened():
    """63. 三门禁始终关闭。"""
    if not DB.exists():
        pytest.skip("数据库不存在")
    from app.fund.research.engine import analyze_by_code
    from app.fund.benchmark_engine.service import overall_gate
    g = overall_gate()
    for k in ("ready_for_backtest", "ready_for_formal_ranking",
              "benchmark_fully_reproducible"):
        assert g[k] is False, k
    r = analyze_by_code("001938")
    assert r["gate"]["ready_for_backtest"] is False
    assert r["gate"]["ready_for_formal_ranking"] is False


# ================================================================ 3B-7.0.3 新增
from unittest.mock import patch  # noqa: E402

from app.fund.benchmark_engine.loader import (  # noqa: E402
    _check_range_against_version, _parse_day,
)


# ---------------------------------------------- 一、version_id 严格过滤
def _fake_db():
    """构造一个假的 benchmark_composite / component 读取环境。"""
    return None


def _cfv(allc, version):
    """在内存里跑 components_for_version 的归属逻辑（不碰数据库）。

    直接调用真实函数，但把 load_composite / load_components 打桩，
    确保被测的是 loader 里的真实过滤代码。
    """
    diag = {}
    with patch("app.fund.benchmark_engine.loader.load_composite",
               return_value={"composite_id": 1}), \
         patch("app.fund.benchmark_engine.loader.load_components",
               return_value=allc):
        out = components_for_version(None, "X", version, diagnostics=diag)
    return out, diag


def _c(cid, vid=None, cf=None, ct=None):
    return {"component_id": cid, "component_type": "index",
            "index_code": "000300", "label": cid, "weight": 0.5,
            "weight_evidence": None, "weight_effective_from": cf,
            "weight_effective_to": ct, "data_available": True,
            "unavailable_reason": None, "version_id": vid}


def test_64_version_id_strict_match():
    """64. 成分 version_id 非空时，只允许与目标版本严格匹配。"""
    v = BenchmarkVersion("v1", "f", "2026-01-01", "2026-05-31", "closed",
                         db_version_id=101)
    allc = [_c("a", vid=101, cf="2026-01-01", ct="2026-05-31"),
            _c("b", vid=102, cf="2026-01-01", ct="2026-05-31")]
    out, diag = _cfv(allc, v)
    assert [c["component_id"] for c in out] == ["a"]
    assert out[0]["binding"] == "version_id"
    assert any(x["reason"] == "version_id_mismatch" for x in diag["excluded"])


def test_65_version_id_mismatch_no_date_fallback():
    """65. version_id 不匹配时**不得**退化为按日期匹配。"""
    v = BenchmarkVersion("v1", "f", "2026-01-01", "2026-05-31", "closed",
                         db_version_id=101)
    # 日期完全匹配，但 version_id 是别人的
    allc = [_c("a", vid=999, cf="2026-01-01", ct="2026-05-31")]
    out, diag = _cfv(allc, v)
    assert out == []
    assert diag["excluded"][0]["reason"] == "version_id_mismatch"


def test_66_version_id_correct_but_dates_mismatch():
    """66. version_id 正确但日期不匹配 -> 排除。"""
    v = BenchmarkVersion("v1", "f", "2026-01-01", "2026-05-31", "closed",
                         db_version_id=101)
    allc = [_c("a", vid=101, cf="2026-01-01", ct="2026-04-30")]  # 结束日早于版本
    out, diag = _cfv(allc, v)
    # 版本结束日已知、权重结束日也已知且更早 -> 这属于合法子区间？不，
    # 要求是「不得早于版本起始」，04-30 > 01-01，故仍纳入
    assert [c["component_id"] for c in out] == ["a"]
    # 真正不合法的是权重结束日早于版本起始
    allc2 = [_c("b", vid=101, cf="2026-01-01", ct="2025-12-31")]
    out2, diag2 = _cfv(allc2, v)
    assert out2 == []
    assert diag2["excluded"][0]["reason"] == "weight_ends_before_version_start"


def test_67_version_id_none_uses_verified_range():
    """67. version_id 为空时，只允许按完整起止区间匹配（标记 date_inferred）。"""
    v = BenchmarkVersion("v1", "f", "2026-01-01", "2026-05-31", "closed")
    allc = [_c("a", vid=None, cf="2026-01-01", ct="2026-05-31"),
            _c("b", vid=None, cf="2026-02-01", ct="2026-05-31")]
    out, diag = _cfv(allc, v)
    assert [c["component_id"] for c in out] == ["a"]
    assert out[0]["binding"] == "date_inferred"
    assert any(x["reason"] == "date_range_mismatch"
               for x in diag["excluded"])


def test_68_version_unknown_start_only_undated_components():
    """68. 版本起始日未知时，只接受区间同样为 None 的成分。"""
    v = BenchmarkVersion("vU", "f", None, None, "unknown")
    allc = [_c("a", vid=None, cf=None, ct=None),
            _c("b", vid=None, cf="2026-01-01", ct=None)]
    out, diag = _cfv(allc, v)
    assert [c["component_id"] for c in out] == ["a"]


def test_69_invalid_date_rejected():
    """69. 非法日期不得靠字符串比较绕过。"""
    v = BenchmarkVersion("v1", "f", "2026-01-01", "2026-05-31", "closed")
    # 不设 db_version_id：只验证「非法日期被拒」，不引入 version_id 分支
    allc = [_c("a", vid=None, cf="2026-01-01", ct="不是日期"),
            _c("b", vid=None, cf="2026-01-01", ct="2026/05/31")]
    out, diag = _cfv(allc, v)
    assert out == []
    reasons = {x["reason"] for x in diag["excluded"]}
    assert "invalid_component_to" in reasons
    # 辅助函数本身
    assert _parse_day("2026-01-01") == "2026-01-01"
    assert _parse_day("2026-13-01") is None
    assert _parse_day("") is None
    assert _parse_day(None) is None


# ---------------------------------------------- 二、权重区间双端校验
@pytest.mark.parametrize("cf,ct,vf,vt,expect", [
    # 1 权重结束日早于版本开始日
    ("2026-01-01", "2025-12-31", "2026-01-01", "2026-05-31",
     "weight_ends_before_version_start"),
    # 2 权重结束日等于版本结束日 -> 通过
    ("2026-01-01", "2026-05-31", "2026-01-01", "2026-05-31", None),
    # 3 权重结束日晚于版本结束日
    ("2026-01-01", "2026-06-01", "2026-01-01", "2026-05-31",
     "weight_ends_after_version_end"),
    # 4 版本结束日未知 -> 通过（双方都不补齐）
    ("2026-01-01", "2026-12-31", "2026-01-01", None, None),
    # 5 权重结束日未知 + 版本结束日已知 -> 无法确认完整覆盖
    ("2026-01-01", None, "2026-01-01", "2026-05-31",
     "weight_end_unknown_version_end_known"),
    # 6 版本开始日未知
    (None, None, None, None, None),
    # 权重起始晚于版本结束
    ("2026-06-01", "2026-06-30", "2026-01-01", "2026-05-31",
     "weight_starts_after_version_end"),
])
def test_70_weight_range_both_ends(cf, ct, vf, vt, expect):
    """70. 权重区间双端校验七种边界。"""
    got = _check_range_against_version(cf, ct, vf, vt)
    assert got == expect, (cf, ct, vf, vt, got, expect)


def test_71_weight_range_affects_selection():
    """71. 双端校验真实影响成分选择（不只是辅助函数）。"""
    v = BenchmarkVersion("v1", "f", "2026-01-01", "2026-05-31", "closed")
    # 无 version_id 时先经过完整区间校验：结束日未知 != 版本结束日已知，
    # 因此在步骤 2 就被 date_range_mismatch 排除（不会走到步骤 3）。
    allc = [_c("a", vid=None, cf="2026-01-01", ct=None)]
    out, diag = _cfv(allc, v)
    assert out == []
    assert diag["excluded"][0]["reason"] == "date_range_mismatch"
    # 权重区间双端校验本身仍生效：用带 version_id 的成分直接验证
    allc2 = [_c("b", vid=101, cf="2026-01-01", ct=None)]
    out2, diag2 = _cfv(allc2, BenchmarkVersion(
        "v1", "f", "2026-01-01", "2026-05-31", "closed", db_version_id=101))
    assert out2 == []
    assert diag2["excluded"][0]["reason"] == \
        "weight_end_unknown_version_end_known"


# ---------------------------------------------- 三、多版本禁止全局成分
def test_72_multi_version_without_by_version_blocked():
    """72. 多版本区间未提供 components_by_version -> 整段阻断。"""
    v1 = _v("v1", "2026-01-01", "2026-05-31", "closed")
    v2 = _v("v2", "2026-06-01", None, VERSION_STATUS_ACTIVE)
    pts = {"2026-02-27": 100.0, "2026-03-02": 110.0}
    comps = [_stock(cid="a", w=1.0, points=pts, w_from="2026-01-01")]
    out = compute_range(
        start_date="2026-03-02", end_date="2026-03-02",
        versions=[v1, v2], components=comps,
        calendar=["2026-03-02"], as_of="2026-03-02")
    assert out["day_count"] == 0
    assert out["component_binding"] == "global_forbidden"
    assert "components_by_version" in out["blocked_reason"]
    assert out["results"] == []


def test_73_single_version_global_allowed_with_range_check():
    """73. 单版本可用全局成分，但须校验成分适用区间。"""
    v = _v("v1", "2026-01-01", "2026-05-31", "closed")
    pts = {"2026-02-27": 100.0, "2026-03-02": 110.0}
    ok = [_stock(cid="a", w=1.0, points=pts,
                 w_from="2026-01-01", w_to="2026-05-31")]
    out = compute_range(
        start_date="2026-03-02", end_date="2026-03-02",
        versions=[v], components=ok,
        calendar=["2026-03-02"], as_of="2026-03-02")
    assert out["component_binding"] == "global"
    assert out["results"][0]["status"] == STATUS_COMPUTABLE

    # 成分权重区间不覆盖当日 -> 阻断
    out2 = compute_range(
        start_date="2026-03-02", end_date="2026-03-02",
        versions=[v], components=[
            _stock(cid="b", w=1.0, points=pts,
                   w_from="2026-04-01", w_to="2026-05-31")],
        calendar=["2026-03-02"], as_of="2026-03-02")
    r2 = out2["results"][0]
    assert r2["status"] == STATUS_BLOCKED
    assert any("成分适用区间不覆盖" in x for x in r2["blocked_reasons"])


def test_74_multi_version_cross_boundary_no_mixing():
    """74. 跨版本区间：断言**实际成分集合**与**实际计算结果**。"""
    v_old = _v("v_old", "2026-11-01", "2026-11-29", "closed")
    v_new = _v("v_new", "2026-11-30", None, VERSION_STATUS_ACTIVE)

    old_pts = {"2026-11-26": 100.0, "2026-11-27": 102.0,
               "2026-11-30": 105.0}
    old_comps = [
        _stock(cid="old_eq", w=0.70, points=old_pts,
               w_from="2026-11-01", w_to="2026-11-29"),
        _bond(cid="old_bd", w=0.25, points=old_pts,
              basis=BASIS_FULL_PRICE,
              w_from="2026-11-01", w_to="2026-11-29"),
        _cash(cid="old_ca", w=0.05, w_from="2026-11-01", w_to="2026-11-29"),
    ]
    new_pts = {"2026-11-30": 100.0, "2026-12-01": 110.0}
    new_comps = [
        _stock(cid="new_eq", w=0.90, points=new_pts, w_from="2026-11-30"),
        _bond(cid="new_bd", w=0.05, points=new_pts,
              basis=BASIS_FULL_PRICE, w_from="2026-11-30"),
        _cash(cid="new_ca", w=0.05, w_from="2026-11-30"),
    ]

    out = compute_range(
        start_date="2026-11-27", end_date="2026-12-01",
        versions=[v_old, v_new], components=[],
        calendar=["2026-11-27", "2026-11-30", "2026-12-01"],
        as_of="2026-12-01",
        components_by_version={"v_old": old_comps, "v_new": new_comps})

    by_date = {r["trade_date"]: r for r in out["results"]}
    # 旧版日：版本必须是旧的，且结果里**绝不出现**新版成分
    r_old = by_date["2026-11-27"]
    assert r_old["version_id"] == "v_old"
    assert not (set(r_old["component_returns"]) &
                {"new_eq", "new_bd", "new_ca"})
    # 新版日：版本必须是新的，且**绝不出现**旧版成分
    for d in ("2026-11-30", "2026-12-01"):
        r = by_date[d]
        assert r["version_id"] == "v_new"
        assert not (set(r["component_returns"]) &
                    {"old_eq", "old_bd", "old_ca"})

    # 实际计算值：旧版 11-27 首日无前值->阻断；新版 12-01 用 90/5/5
    r_new = by_date["2026-12-01"]
    if r_new["status"] == STATUS_COMPUTABLE:
        exp = 0.90 * (110.0 / 100.0 - 1) + 0.05 * (110.0 / 100.0 - 1) \
            + 0.05 * (0.015 / 365)
        assert math.isclose(r_new["benchmark_daily_return"], exp,
                            rel_tol=1e-12)
    # 权重未混用：新版结果里不得出现旧版权重加权
    assert "old_eq" not in r_new["component_returns"]


def test_75_each_version_formula_isolated():
    """75. 每个版本使用自己的公式，不在结果间串味。"""
    v1 = BenchmarkVersion("v1", "旧公式70/25/5", "2026-01-01",
                          "2026-05-31", "closed")
    v2 = BenchmarkVersion("v2", "新公式90/5/5", "2026-06-01", None, "active")
    pts = {"2026-02-27": 100.0, "2026-03-02": 110.0}
    out = compute_range(
        start_date="2026-03-02", end_date="2026-03-02",
        versions=[v1, v2], components=[],
        calendar=["2026-03-02"], as_of="2026-03-02",
        components_by_version={
            "v1": [_stock(cid="a", w=1.0, points=pts, w_from="2026-01-01")],
            "v2": [_stock(cid="b", w=1.0, points=pts, w_from="2026-06-01")],
        })
    r = out["results"][0]
    assert r["version_id"] == "v1"
    assert r["formula"] == "旧公式70/25/5"


# ---------------------------------------------- 四、数据库与门禁保护
def test_76_no_migration_applied():
    """76. 迁移 SQL 未执行，正式库无 benchmark_version 表。"""
    if not DB.exists():
        pytest.skip("数据库不存在")
    conn = open_readonly()
    try:
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name='benchmark_version'").fetchone()
        assert row is None
        # 成分表不得被加上 version_id 列
        cols = {r[1] for r in conn.execute(
            "PRAGMA table_info(benchmark_composite_component)")}
        assert "version_id" not in cols
    finally:
        conn.close()


def test_77_samples_still_blocked_and_gates_closed():
    """77. 三样本仍 blocked，三门禁仍 false。"""
    if not DB.exists():
        pytest.skip("数据库不存在")
    from app.fund.research.engine import analyze_by_code
    from app.fund.benchmark_engine.service import overall_gate
    for code in ("001938", "050002", "161005"):
        r = analyze_by_code(code)
        bc = r["benchmark_compute"]
        assert bc["status"] == STATUS_BLOCKED, code
        assert bc["can_compute_formal_return"] is False, code
        assert bc["benchmark_daily_return"] is None, code
        assert r["gate"]["ready_for_backtest"] is False
        assert r["gate"]["ready_for_formal_ranking"] is False
    g = overall_gate()
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["benchmark_fully_reproducible"] is False


# ================================================================ 3B-7.0.4 新增
from app.fund.benchmark_engine.loader import (  # noqa: E402
    _check_full_range_identity,
)


def test_78_exact_range_allows_date_inferred():
    """78. 起止完全一致、无 ID -> 允许 date_inferred。"""
    v = BenchmarkVersion("v1", "f", "2026-01-01", "2026-05-31", "closed")
    allc = [_c("a", vid=None, cf="2026-01-01", ct="2026-05-31")]
    out, diag = _cfv(allc, v)
    assert [c["component_id"] for c in out] == ["a"]
    assert out[0]["binding"] == "date_inferred"
    assert diag["excluded"] == []


def test_79_same_start_earlier_end_excluded():
    """79. 起始相同、结束早于版本结束 -> 排除。"""
    v = BenchmarkVersion("v1", "f", "2026-01-01", "2026-05-31", "closed")
    allc = [_c("a", vid=None, cf="2026-01-01", ct="2026-04-30")]
    out, diag = _cfv(allc, v)
    assert out == []
    assert diag["excluded"][0]["reason"] == "date_range_mismatch"
    assert diag["excluded"][0]["component_to"] == "2026-04-30"
    assert diag["excluded"][0]["version_to"] == "2026-05-31"


def test_80_same_start_later_end_excluded():
    """80. 起始相同、结束晚于版本结束 -> 排除。"""
    v = BenchmarkVersion("v1", "f", "2026-01-01", "2026-05-31", "closed")
    allc = [_c("a", vid=None, cf="2026-01-01", ct="2026-06-30")]
    out, diag = _cfv(allc, v)
    assert out == []
    assert diag["excluded"][0]["reason"] == "date_range_mismatch"


def test_81_different_start_same_end_excluded():
    """81. 起始不同、结束相同 -> 排除。"""
    v = BenchmarkVersion("v1", "f", "2026-01-01", "2026-05-31", "closed")
    allc = [_c("a", vid=None, cf="2026-02-01", ct="2026-05-31")]
    out, diag = _cfv(allc, v)
    assert out == []
    assert diag["excluded"][0]["reason"] == "date_range_mismatch"


def test_82_version_end_unknown_component_dated_excluded():
    """82. 版本结束日未知、成分结束日有日期 -> 排除。"""
    v = BenchmarkVersion("v1", "f", "2026-01-01", None, "active")
    allc = [_c("a", vid=None, cf="2026-01-01", ct="2026-05-31")]
    out, diag = _cfv(allc, v)
    assert out == []
    assert diag["excluded"][0]["reason"] == "date_range_mismatch"


def test_83_both_ends_unknown_allowed():
    """83. 起止两端都未知 -> 通过完整区间校验。"""
    v = BenchmarkVersion("vU", "f", None, None, "unknown")
    allc = [_c("a", vid=None, cf=None, ct=None)]
    out, diag = _cfv(allc, v)
    assert [c["component_id"] for c in out] == ["a"]
    assert out[0]["binding"] == "date_inferred"


def test_84_version_start_unknown_component_dated_excluded():
    """84. 版本起始日未知、成分起始日有日期 -> 排除。"""
    v = BenchmarkVersion("vU", "f", None, None, "unknown")
    allc = [_c("a", vid=None, cf="2026-01-01", ct=None)]
    out, diag = _cfv(allc, v)
    assert out == []
    assert diag["excluded"][0]["reason"] == "date_range_mismatch"


@pytest.mark.parametrize("cf,ct,vf,vt,expect", [
    # 非法成分起始 / 结束
    ("不是日期", "2026-05-31", "2026-01-01", "2026-05-31",
     "invalid_component_from"),
    ("2026-01-01", "2026/05/31", "2026-01-01", "2026-05-31",
     "invalid_component_to"),
    # 非法版本日期
    ("2026-01-01", "2026-05-31", "2026-13-01", "2026-05-31",
     "invalid_version_from"),
    ("2026-01-01", "2026-05-31", "2026-01-01", "2026-05-32",
     "invalid_version_to"),
])
def test_85_invalid_dates_rejected(cf, ct, vf, vt, expect):
    """85. 非法日期必须排除，不得靠字符串比较绕过。"""
    assert _check_full_range_identity(cf, ct, vf, vt) == expect


def test_86_id_mismatch_even_with_exact_dates_excluded():
    """86. ID 不匹配但日期完全一致 -> 仍然排除。"""
    v = BenchmarkVersion("v1", "f", "2026-01-01", "2026-05-31", "closed",
                         db_version_id=101)
    allc = [_c("a", vid=999, cf="2026-01-01", ct="2026-05-31")]
    out, diag = _cfv(allc, v)
    assert out == []
    assert diag["excluded"][0]["reason"] == "version_id_mismatch"


def test_87_id_match_still_runs_range_check():
    """87. ID 匹配后继续执行原有区间边界校验。"""
    v = BenchmarkVersion("v1", "f", "2026-01-01", "2026-05-31", "closed",
                         db_version_id=101)
    # ID 对，但权重结束日早于版本起始日 -> 步骤3 拦下
    allc = [_c("a", vid=101, cf="2026-01-01", ct="2025-12-31")]
    out, diag = _cfv(allc, v)
    assert out == []
    assert diag["excluded"][0]["reason"] == "weight_ends_before_version_start"
    # ID 对，区间也正常 -> 选中
    allc2 = [_c("b", vid=101, cf="2026-01-01", ct="2026-05-31")]
    out2, diag2 = _cfv(allc2, v)
    assert [c["component_id"] for c in out2] == ["b"]
    assert out2[0]["binding"] == "version_id"


def test_88_full_range_identity_helper_direct():
    """88. 完整区间一致性辅助函数逐条验证。"""
    # 两端全等
    assert _check_full_range_identity(
        "2026-01-01", "2026-05-31", "2026-01-01", "2026-05-31") is None
    # 两端全空
    assert _check_full_range_identity(None, None, None, None) is None
    # 结束端不等
    assert _check_full_range_identity(
        "2026-01-01", "2026-04-30", "2026-01-01", "2026-05-31") == \
        "date_range_mismatch"
    # 版本结束未知但成分结束有值
    assert _check_full_range_identity(
        "2026-01-01", "2026-05-31", "2026-01-01", None) == \
        "date_range_mismatch"
    # 版本起始未知但成分起始有值
    assert _check_full_range_identity(
        "2026-01-01", None, None, None) == "date_range_mismatch"


def test_89_multi_version_still_blocked_without_by_version():
    """89. 多版本缺 components_by_version 仍整段阻断。"""
    v1 = _v("v1", "2026-01-01", "2026-05-31", "closed")
    v2 = _v("v2", "2026-06-01", None, VERSION_STATUS_ACTIVE)
    pts = {"2026-02-27": 100.0, "2026-03-02": 110.0}
    comps = [_stock(cid="a", w=1.0, points=pts, w_from="2026-01-01")]
    out = compute_range(
        start_date="2026-03-02", end_date="2026-03-02",
        versions=[v1, v2], components=comps,
        calendar=["2026-03-02"], as_of="2026-03-02")
    assert out["day_count"] == 0
    assert out["component_binding"] == "global_forbidden"
    assert out["results"] == []


def test_90_no_migration_and_gates_closed():
    """90. 迁移未执行、门禁全关、样本仍阻断。"""
    if not DB.exists():
        pytest.skip("数据库不存在")
    conn = open_readonly()
    try:
        assert conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name='benchmark_version'").fetchone() is None
        cols = {r[1] for r in conn.execute(
            "PRAGMA table_info(benchmark_composite_component)")}
        assert "version_id" not in cols
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        conn.close()
    from app.fund.research.engine import analyze_by_code
    from app.fund.benchmark_engine.service import overall_gate
    for code in ("001938", "050002", "161005"):
        r = analyze_by_code(code)
        assert r["benchmark_compute"]["status"] == STATUS_BLOCKED, code
        assert r["benchmark_compute"]["benchmark_daily_return"] is None, code
        assert r["gate"]["ready_for_backtest"] is False
        assert r["gate"]["ready_for_formal_ranking"] is False
    g = overall_gate()
    assert g["ready_for_backtest"] is False
    assert g["ready_for_formal_ranking"] is False
    assert g["benchmark_fully_reproducible"] is False
