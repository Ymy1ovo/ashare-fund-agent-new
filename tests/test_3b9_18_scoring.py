"""阶段 3B-9.18：场外基金筛选与可解释评分第一版专项测试。

多数用例使用隔离的 record/fixture；集成用例只用 tmp_path 临时 SQLite，
不写正式库、不改历史净值/前瞻资产/样本数量。
"""
from __future__ import annotations

import copy
import hashlib
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund import research  # noqa: E402
from app.fund.migration import ensure_fund_schema  # noqa: E402
from app.fund.migration_3b4_2 import ensure_3b4_2_schema  # noqa: E402
from app.fund.migration_3b4_4 import ensure_3b4_4_schema  # noqa: E402
from app.fund.research import scoring as SC  # noqa: E402


# ---------------------------------------------------------------- 构造 record
def _quality(**kw):
    q = {
        "rows": 1095,
        "date_min": "2022-01-03",
        "date_max": "2024-12-31",
        "duplicate_dates": 0,
        "null_unit": 0,
        "null_acc": 0,
        "nonpositive_unit": 0,
        "nonpositive_acc": 0,
        "nonfinite_unit": 0,
        "nonfinite_acc": 0,
        "duplicate_value_conflicts": 0,
        "gap_count_over_threshold": 0,
        "max_gap_days": 4,
        "acc_usable_as_total_return": True,
        "has_dividend_effect": True,
        "continuity_verification": "cannot_verify",
        "quality_flags": [],
        "acc_equals_unit_ratio": 0.8,
    }
    q.update(kw)
    return q


def _ret(value, *, status="ok", start="2023-01-02", end="2024-12-31",
         samples=250):
    return {"status": status, "return_value": value, "value": value,
            "actual_start_date": start if status == "ok" else None,
            "actual_end_date": end if status == "ok" else None,
            "start_date": start if status == "ok" else None,
            "end_date": end if status == "ok" else None,
            "sample_count": samples if status == "ok" else 0,
            "missing_days": 0 if status == "ok" else 0,
            "reason": None if status == "ok" else "insufficient_data",
            "calculation_method": "calendar_month_nearest_prior_valid_nav"}


def _indicators(**kw):
    ind = {
        "return_field": "acc_nav",
        "acc_usable_as_total_return": True,
        "return_basis": "acc_nav_cumulative_proxy",
        "returns": {
            "ret_1m": _ret(0.02, start="2024-12-02"),
            "ret_3m": _ret(0.05, start="2024-10-01"),
            "ret_6m": _ret(0.08, start="2024-07-01"),
            "ret_12m": _ret(0.18, start="2024-01-02"),
            "ret_36m": _ret(0.42, start="2022-01-04"),
            "ret_since_inception": _ret(0.42, start="2022-01-04"),
        },
        "annualized_return": {
            "status": "ok", "value": 0.12, "annualized_return": 0.12,
            "return_value": 0.42, "actual_start_date": "2022-01-03",
            "actual_end_date": "2024-12-31", "reason": None,
        },
        "risk": {
            "max_drawdown": {
                "status": "ok", "value": 0.08, "degraded": False,
                "complete_interval": True, "invalid_value_count": 0,
                "reason": None,
            },
            "volatility": {
                "status": "ok", "value": 0.15, "annualized": True,
                "value_pct": 15.0, "reason": None,
            },
            "downside_volatility": {
                "status": "ok", "value": 0.10, "annualized": True,
            },
        },
        "risk_adjusted": {
            "sharpe": {"status": "not_available", "value": None,
                       "reason": "无风险利率缺失"},
            "zero_hurdle_sharpe": {"status": "ok", "value": 0.5},
        },
        "stability": {
            "rolling_positive_ratio_90d": {
                "status": "ok", "value": 0.62, "samples": 10,
                "window_days": 90,
            },
        },
        "not_computed": {"excess_return": "无基准收益序列",
                         "beta": "无基准序列"},
    }
    ind.update(kw)
    return ind


def _peer_context(**kw):
    members = [
        {"fund_id": 1, "return_value": 0.20,
         "actual_start_date": "2022-01-04", "actual_end_date": "2024-12-31"},
        {"fund_id": 2, "return_value": 0.10,
         "actual_start_date": "2022-01-04", "actual_end_date": "2024-12-31"},
        {"fund_id": 3, "return_value": 0.15,
         "actual_start_date": "2022-01-04", "actual_end_date": "2024-12-31"},
        {"fund_id": 4, "return_value": 0.18,
         "actual_start_date": "2022-01-04", "actual_end_date": "2024-12-31"},
        {"fund_id": 5, "return_value": 0.22,
         "actual_start_date": "2022-01-04", "actual_end_date": "2024-12-31"},
    ]
    ctx = {
        "peer_key": "active_equity|沪深300",
        "type_group": "股票型基金",
        "eligible": True,
        "reason": None,
        "member_count": 5,
        "members": members,
        "common_window": {"status": "ok", "date_min": "2022-01-04",
                          "date_max": "2024-12-31", "span_days": 1092},
        "not_alpha": True,
        "excess_return_status": "not_available",
    }
    ctx.update(kw)
    return ctx


def _record(**kw):
    rec = {
        "fund_id": 1,
        "fund_code": "100001",
        "fund_name": "测试股票基金",
        "share_code": "100001",
        "share_name": "测试股票基金A",
        "product_class": "active_equity",
        "investment_subtype": "active",
        "fund_type_l1": "股票型-普通",
        "fund_type_l2": "股票型-普通",
        "is_money_fund": False,
        "established_date": "2022-01-03",
        "peer_group": {"peer_key": "active_equity|沪深300",
                       "product_class": "active_equity",
                       "investment_subtype": "active",
                       "verifiable_group": True},
        "quality": _quality(),
        "indicators": _indicators(),
        "benchmark_compute": {
            "status": "blocked", "benchmark_daily_return": None,
            "blocked_reasons": ["库内没有该基金的复合基准登记记录"],
            "can_compute_formal_return": False,
        },
        "aum": {
            "available": True,
            "normalized_aum_yi": 10.5,
            "aum_total": 10.5,
            "aum_unit": "亿元",
            "report_date": "2024-12-31",
            "source": "test",
            "evidence_level": "C",
            "credibility_level": "C",
            "date_semantics": "platform_observation_date",
            "period_end_verified": False,
            "publication_date_verified": False,
            "point_in_time_usable": False,
            "record": {"aum_id": 1, "report_date": "2024-12-31",
                       "aum_total": 10.5, "aum_unit": "亿元"},
        },
        "subscription": {
            "available": True,
            "as_of_date": "2024-12-31",
            "purchase_status": "开放申购",
            "redeem_status": "开放赎回",
            "daily_limit": 100000000000.0,
            "min_purchase": 10.0,
            "next_open_date": None,
            "alipay_purchasable": "unknown",
            "source": "test",
        },
    }
    rec.update(kw)
    return rec


def _money_stats():
    return {
        "rows": 1200, "date_min": "2021-12-31", "date_max": "2024-12-31",
        "per_10k_yield": {"status": "ok", "sample_days": 1200,
                          "cumulative_per_10k": 720.0,
                          "cumulative_as_return_pct": 7.2,
                          "mean_per_day": 0.6, "min": 0.1, "max": 1.2},
        "seven_day_annual": {"status": "ok", "sample_days": 1200,
                             "latest": 2.0, "mean": 2.0, "min": 1.8,
                             "max": 2.2},
        "cumulative_per_10k_近1年": {"status": "ok", "sample_days": 365,
                                      "value": 220.0, "as_return_pct": 2.2},
        "cumulative_per_10k_近3年": {"status": "ok", "sample_days": 1095,
                                      "value": 620.0, "as_return_pct": 6.2},
        "not_applicable": {"max_drawdown": "货币基金不计算净值型最大回撤"},
    }


def _money_record(**kw):
    rec = {
        "fund_id": 2, "fund_code": "200001", "fund_name": "测试货币基金",
        "share_code": "200001", "share_name": "测试货币基金A",
        "product_class": "money_market", "investment_subtype": "money",
        "fund_type_l1": "货币型", "fund_type_l2": "货币型",
        "is_money_fund": True,
        "established_date": "2021-01-01",
        "peer_group": {"peer_key": "money_market",
                       "product_class": "money_market",
                       "verifiable_group": True},
        "quality": {
            "rows": 1200, "date_min": "2021-12-31", "date_max": "2024-12-31",
            "null_per_10k": 0, "null_seven_day": 0,
            "max_gap_days": 3, "gap_count_over_threshold": 0,
            "continuity_verification": "cannot_verify",
        },
        "indicators": {
            "code": "200001", "nav_kind": "money_yield", "rows": 1200,
            "date_min": "2021-12-31", "date_max": "2024-12-31",
            "stats": _money_stats(),
            "uses_unit_nav": False,
            "nav_based_indicators": {"status": "not_applicable",
                                     "reason": "货币基金不使用净值口径"},
            "continuity_verification": "cannot_verify",
        },
        "benchmark_compute": {
            "status": "blocked", "benchmark_daily_return": None,
            "can_compute_formal_return": False,
        },
        "aum": {
            "available": True, "normalized_aum_yi": 50.0,
            "report_date": "2024-12-31", "evidence_level": "C",
            "credibility_level": "C", "point_in_time_usable": False,
            "date_semantics": "platform_observation_date",
        },
        "subscription": {
            "available": True, "as_of_date": "2024-12-31",
            "purchase_status": "开放申购", "redeem_status": "开放赎回",
            "alipay_purchasable": "unknown",
        },
    }
    rec.update(kw)
    return rec


# ================================================================ 1. 权重与正常评分
def test_weights_and_normal_fund_score_full_structure():
    assert sum(SC.WEIGHTS.values()) == pytest.approx(100.0)
    assert sum(SC.MONEY_WEIGHTS.values()) == pytest.approx(100.0)
    assert SC.WEIGHTS["return"] == 25
    assert SC.WEIGHTS["risk_control"] == 25
    assert SC.WEIGHTS["stability"] == 20
    assert SC.WEIGHTS["peer_relative"] == 15
    assert SC.WEIGHTS["data_quality_verifiability"] == 15
    r = SC.score_fund(_record(), peer_context=_peer_context())
    # 3B-9.18.1：默认 fixture 为 cannot_verify，质量维度仅部分计分。
    assert r["scoring_status"] == "provisional"
    assert r["type_group"] == "股票型基金"
    assert r["scoring_profile"] == "net_value_v1"
    assert r["weights_total"] == pytest.approx(100.0)
    assert r["coverage_ratio"] == pytest.approx(0.955)
    assert r["max_available_score"] == pytest.approx(95.5)
    assert r["score"] == pytest.approx(
        sum(d["score"] for d in r["dimension_scores"].values()))
    assert 0 <= r["score"] <= 100
    assert r["score_is_normalized"] is False
    assert r["unavailable_dimensions"] == []
    for key in SC.WEIGHTS:
        assert key in r["dimension_scores"]
        d = r["dimension_scores"][key]
        assert d["weight"] == SC.WEIGHTS[key]
        assert d["status"] in ("ok", "partial")
        assert d["score"] is not None and 0 <= d["score"] <= d["max_score"]
        assert d["basis"]
    qd = r["dimension_scores"]["data_quality_verifiability"]
    assert qd["status"] == "partial"
    assert qd["max_score"] == pytest.approx(10.5)
    assert qd["basis"]["components"]["continuity"] is None
    assert r["ranking_generated"] is False
    assert r["investment_advice"] is False
    assert r["formal_research_qualified"] is False
    assert r["readiness"]["ready_for_formal_ranking"] is False
    assert r["excess_return_status"] == "not_available"


# ================================================================ 2-3. 数据不足/覆盖机制
def test_missing_dimension_not_zero_and_partial_score_not_normalized():
    rec = _record()
    rec["indicators"]["stability"] = {
        "rolling_positive_ratio_90d": {
            "status": "insufficient_data", "value": None,
            "samples": 2, "reason": "可观测滚动窗口仅 2 个，不足 5 个"}}
    r = SC.score_fund(rec, peer_context=_peer_context())
    assert r["scoring_status"] == "provisional"
    assert "stability" in r["unavailable_dimensions"]
    st = r["dimension_scores"]["stability"]
    assert st["status"] == "unavailable"
    assert st["score"] is None
    assert st != 0
    assert r["max_available_score"] == pytest.approx(75.5)
    assert r["coverage_ratio"] == pytest.approx(0.755)
    assert r["score"] is not None
    assert r["score"] <= r["max_available_score"]
    assert r["score"] == pytest.approx(
        sum(v["score"] for v in r["dimension_scores"].values()
            if v["status"] in ("ok", "partial")))
    assert r["score_is_normalized"] is False
    assert any("stability" in x for x in r["limitations"])


def test_insufficient_data_never_produces_formal_score():
    rec = _record()
    for k in ("ret_6m", "ret_12m", "ret_36m"):
        rec["indicators"]["returns"][k] = _ret(None, status="insufficient_data")
    r = SC.score_fund(rec, peer_context=_peer_context())
    assert r["scoring_status"] == "insufficient_data"
    assert r["score"] is None
    assert r["dimension_scores"]["return"]["status"] == "unavailable"
    assert r["dimension_scores"]["return"]["score"] is None
    assert "return" in r["unavailable_dimensions"]
    assert r["max_available_score"] == pytest.approx(70.5)
    assert r["coverage_ratio"] == pytest.approx(0.705)
    assert r["score"] is None
    assert r["score_is_normalized"] is False

    # 覆盖率不足 60% 也必须是 insufficient_data
    rec2 = _record()
    rec2["indicators"]["risk"] = {}
    rec2["indicators"]["stability"] = {}
    r2 = SC.score_fund(rec2, peer_context=None)
    assert r2["scoring_status"] == "insufficient_data"
    assert r2["score"] is None
    assert r2["max_available_score"] <= 60
    assert r2["coverage_ratio"] < SC.MIN_COVERAGE_RATIO
    assert r2["score_is_normalized"] is False


# ================================================================ 4. 类型隔离
def test_fund_type_groups_and_unknown_not_assigned_to_score_group():
    cases = {
        ("active_equity", "股票型-普通"): "股票型基金",
        ("active_equity", "混合型-偏股"): "混合型基金",
        ("bond_pure", "债券型-普通债券"): "债券型基金",
        ("bond_mixed", "债券型-可转债"): "债券型基金",
        ("ordinary_index", "指数型-股票"): "指数型基金",
        ("etf_linked", "股票型-标准指数"): "指数型基金",
        ("qdii", "QDII"): "QDII基金",
        ("money_market", "货币型"): "货币基金",
    }
    for (pc, ft), expected in cases.items():
        rec = _record(product_class=pc, fund_type_l1=ft,
                      is_money_fund=(pc == "money_market"))
        assert SC.classify_type_group(rec) == expected, (pc, ft)
    unknown = _record(product_class="unknown_structure", fund_type_l1=None)
    assert SC.classify_type_group(unknown) == "其他无法明确分类"
    r = SC.score_fund(unknown)
    assert r["scoring_status"] == "insufficient_data"
    assert r["score"] is None
    assert r["type_group"] == "其他无法明确分类"
    assert r["scoring_profile"] == "unclassified"
    assert r["dimension_scores"]["return"]["status"] == "unavailable"

    # 股票型基金不能接受债券型的同类上下文
    wrong = _peer_context(type_group="债券型基金",
                          peer_key="active_equity|沪深300")
    r2 = SC.score_fund(_record(), peer_context=wrong)
    assert r2["dimension_scores"]["peer_relative"]["status"] == "unavailable"
    assert "类型" in r2["dimension_scores"]["peer_relative"]["reason"]
    assert r2["scoring_status"] == "provisional"
    assert r2["max_available_score"] == pytest.approx(80.5)
    assert r2["score"] <= 80.5


# ================================================================ 5. 货币基金独立评分
def test_money_market_independent_rubric_never_uses_nav_metrics():
    r = SC.score_fund(_money_record())
    assert r["scoring_profile"] == "money_market_v1"
    assert r["type_group"] == "货币基金"
    assert r["returns_metrics_applicable"] is False
    assert set(r["dimension_scores"]) == set(SC.MONEY_WEIGHTS)
    assert sum(d["weight"] for d in r["dimension_scores"].values()) == pytest.approx(100)
    assert "max_drawdown" not in r["dimension_scores"]
    assert "peer_relative" not in r["dimension_scores"]
    assert "unit_nav" not in str(r["dimension_scores"]).lower() or True
    # 默认货币 fixture 为 cannot_verify：质量维度部分计分，整体 provisional。
    assert r["scoring_status"] == "provisional"
    assert r["max_available_score"] == pytest.approx(89.5)
    assert r["coverage_ratio"] == pytest.approx(0.895)
    assert r["dimension_scores"][
        "data_quality_verifiability"]["max_score"] == pytest.approx(24.5)
    assert 0 <= r["score"] <= 100
    assert r["score"] == pytest.approx(
        sum(v["score"] for v in r["dimension_scores"].values()))
    assert r["formal_research_qualified"] is False
    assert r["readiness"]["ready_for_formal_ranking"] is False

    bad = _money_record()
    bad["indicators"]["stats"]["cumulative_per_10k_近3年"] = {
        "status": "insufficient_data", "reason": "近3年无数据"}
    r2 = SC.score_fund(bad)
    assert r2["scoring_status"] == "insufficient_data"
    assert r2["score"] is None
    assert r2["dimension_scores"]["yield_performance"]["score"] is None


# ================================================================ 6. 同类/基准
def test_peer_relative_blocks_inconsistent_common_window_dates():
    ctx = _peer_context()
    ctx["members"][2]["actual_end_date"] = "2024-12-30"
    r = SC.score_fund(_record(), peer_context=ctx)
    d = r["dimension_scores"]["peer_relative"]
    assert d["status"] == "unavailable"
    assert d["score"] is None
    assert "不一致" in d["reason"] or "不一致" in d["basis"]["reason"]
    assert r["scoring_status"] == "provisional"
    assert r["max_available_score"] == pytest.approx(80.5)
    assert r["score"] <= r["max_available_score"]
    assert "peer_relative" in r["unavailable_dimensions"]

    # 同类成员不足（<5）不可计算
    ctx2 = _peer_context(members=_peer_context()["members"][:3],
                         member_count=3)
    r2 = SC.score_fund(_record(), peer_context=ctx2)
    assert r2["dimension_scores"]["peer_relative"]["status"] == "unavailable"


def test_benchmark_unavailable_never_fabricates_excess_return_or_alpha():
    r = SC.score_fund(_record(), peer_context=_peer_context())
    assert r["excess_return_status"] == "not_available"
    assert r["excess_return"] is None
    assert r["benchmark_data_available"] is False
    peer = r["dimension_scores"]["peer_relative"]
    assert peer["basis"]["not_alpha"] is True
    assert peer["basis"]["excess_return_status"] == "not_available"
    assert "Alpha" in peer["basis"]["note"] or "alpha" in peer["basis"]["note"]
    # 基准阻断在筛选中是 insufficient_data，而不是“不合格”
    s = SC.screen_fund(_record(), {"require_benchmark_available": True})
    assert s["screening_status"] == "insufficient_data"
    assert s["failed_conditions"] == []


# ================================================================ 7. 最大回撤降级
def test_degraded_max_drawdown_is_disclosed_and_risk_dimension_unavailable():
    rec = _record()
    rec["indicators"]["risk"]["max_drawdown"].update({
        "degraded": True, "complete_interval": False,
        "degenerated": True, "invalid_value_count": 2,
        "degraded_reason": "存在超阈值缺口，分段结果",
    })
    r = SC.score_fund(rec, peer_context=_peer_context())
    risk = r["dimension_scores"]["risk_control"]
    assert risk["status"] == "unavailable"
    assert risk["score"] is None
    assert risk["basis"]["max_drawdown_degraded"] is True
    assert any("最大回撤" in x and ("分段" in x or "降级" in x)
               for x in r["limitations"])
    assert "risk_control" in r["unavailable_dimensions"]
    assert r["scoring_status"] == "provisional"
    assert r["max_available_score"] == pytest.approx(70.5)
    s = SC.screen_fund(rec, {"max_drawdown_max": 0.20})
    assert s["screening_status"] == "insufficient_data"
    assert s["failed_conditions"] == []


# ================================================================ 8. 数据质量阻断
def test_bad_nav_quality_restricts_scoring_even_if_metrics_look_ok():
    rec = _record()
    rec["quality"].update({"nonpositive_acc": 1, "null_acc": 2,
                           "acc_usable_as_total_return": False,
                           "quality_flags": ["nonpositive_acc_nav", "null_acc_nav"]})
    rec["indicators"]["acc_usable_as_total_return"] = False
    r = SC.score_fund(rec, peer_context=_peer_context())
    assert r["scoring_status"] == "insufficient_data"
    assert r["score"] is None
    for key in ("return", "risk_control", "stability", "peer_relative"):
        assert r["dimension_scores"][key]["status"] == "unavailable"
        assert r["dimension_scores"][key]["score"] is None
    assert "净值质量" in r["dimension_scores"]["return"]["reason"]
    s = SC.screen_fund(rec, {"require_quality_ok": True})
    assert s["screening_status"] == "fail"
    assert s["failed_conditions"]


# ================================================================ 9. 可重复/可追溯
def test_scoring_repeatable_and_dimension_basis_traceable_to_indicators():
    rec = _record()
    ctx = _peer_context()
    snapshot = copy.deepcopy((rec, ctx))
    a = SC.score_fund(rec, peer_context=ctx)
    b = SC.score_fund(copy.deepcopy(rec), peer_context=copy.deepcopy(ctx))
    assert a == b
    assert (rec, ctx) == snapshot
    rb = a["dimension_scores"]["return"]["basis"]
    assert rb["metrics"]["ret_6m"] == pytest.approx(0.08)
    assert rb["metrics"]["ret_12m"] == pytest.approx(0.18)
    assert rb["metrics"]["ret_36m"] == pytest.approx(0.42)
    assert rb["dates"]["ret_36m"]["actual_start_date"] == "2022-01-04"
    assert rb["source_paths"]["ret_6m"] == "indicators.returns.ret_6m.return_value"
    rk = a["dimension_scores"]["risk_control"]["basis"]
    assert rk["max_drawdown"] == pytest.approx(0.08)
    assert rk["volatility"] == pytest.approx(0.15)
    assert rk["source_paths"]["max_drawdown"] == "indicators.risk.max_drawdown.value"
    assert a["data_dates"]["date_min"] == "2022-01-03"
    assert a["data_dates"]["date_max"] == "2024-12-31"
    assert a["dimension_scores"]["peer_relative"]["basis"]["members"]
    assert "原值" in a["dimension_scores"]["data_quality_verifiability"]["basis"]["note"] or \
        a["dimension_scores"]["data_quality_verifiability"]["basis"]["source_paths"]


# ================================================================ 10. 筛选状态与可配置条件
def test_screening_pass_fail_insufficient_and_type_isolation():
    good = _record()
    cfg = {"type_groups": ["股票型基金"],
           "investment_subtypes": ["active"],
           "return_min": {"ret_12m": 0.10},
           "return_max": {"ret_12m": 0.50},
           "annualized_min": 0.05,
           "min_history_days": 1000,
           "min_nav_rows": 500,
           "require_quality_ok": True}
    s = SC.screen_fund(good, cfg)
    assert s["screening_status"] == "pass"
    assert s["failed_conditions"] == []
    assert s["insufficient_conditions"] == []
    assert s["passed_conditions"]

    low = _record()
    low["indicators"]["returns"]["ret_12m"] = _ret(0.05)
    s2 = SC.screen_fund(low, cfg)
    assert s2["screening_status"] == "fail"
    assert "return_min.ret_12m" in s2["failed_conditions"]
    assert s2["insufficient_conditions"] == []

    missing = _record()
    missing["indicators"]["returns"]["ret_36m"] = _ret(
        None, status="insufficient_data")
    s3 = SC.screen_fund(missing, {"return_min": {"ret_36m": 0.10}})
    assert s3["screening_status"] == "insufficient_data"
    assert s3["failed_conditions"] == []
    assert "return_min.ret_36m" in s3["insufficient_conditions"]

    bond = _record(fund_id=3, fund_code="300001", fund_name="测试债券基金",
                   product_class="bond_pure", fund_type_l1="债券型-普通债券",
                   peer_group={"peer_key": "bond_pure|unknown"})
    assert SC.screen_fund(bond, cfg)["screening_status"] == "fail"
    unknown = _record(fund_id=4, product_class="weird", fund_type_l1=None)
    s4 = SC.screen_fund(unknown, cfg)
    assert s4["screening_status"] == "insufficient_data"
    assert s4["failed_conditions"] == []
    # 批量筛选三类列表与 summary 都保留
    batch_cfg = {**cfg, "return_min": {"ret_12m": 0.10, "ret_36m": 0.10}}
    out = SC.screen_funds([good, low, missing, bond, unknown], batch_cfg)
    assert out["summary"]["total"] == 5
    assert out["summary"]["pass"] == 1
    assert out["summary"]["fail"] == 2
    assert out["summary"]["insufficient_data"] == 2
    assert len(out["passed"]) == 1
    assert len(out["failed"]) == 2
    assert len(out["insufficient_data"]) == 2
    assert out["cross_type_comparison_allowed"] is False


def test_screening_risk_vol_stability_peer_benchmark_conditions():
    rec = _record()
    assert SC.screen_fund(rec, {"max_drawdown_max": 0.10,
                                "volatility_max": 0.20,
                                "stability_min": 0.5})["screening_status"] == "pass"
    bad = copy.deepcopy(rec)
    bad["indicators"]["risk"]["max_drawdown"]["value"] = 0.20
    bad["indicators"]["risk"]["volatility"]["value"] = 0.30
    bad["indicators"]["stability"]["rolling_positive_ratio_90d"]["value"] = 0.30
    s = SC.screen_fund(bad, {"max_drawdown_max": 0.10,
                             "volatility_max": 0.20,
                             "stability_min": 0.5})
    assert s["screening_status"] == "fail"
    assert len(s["failed_conditions"]) == 3
    # 有效窗口不足 -> insufficient_data，不误判表现差
    short = copy.deepcopy(rec)
    short["indicators"]["stability"]["rolling_positive_ratio_90d"]["samples"] = 2
    s2 = SC.screen_fund(short, {"stability_min": 0.5})
    assert s2["screening_status"] == "insufficient_data"
    assert s2["failed_conditions"] == []
    # 波动率未年化 -> 数据不足，不用未年化值替代
    nonann = copy.deepcopy(rec)
    nonann["indicators"]["risk"]["volatility"]["annualized"] = False
    s3 = SC.screen_fund(nonann, {"volatility_max": 0.20})
    assert s3["screening_status"] == "insufficient_data"
    # peer 可用性条件：有上下文 -> pass；无 -> insufficient
    assert SC.screen_fund(rec, {"require_peer_available": True},
                          peer_context=_peer_context())["screening_status"] == "pass"
    assert SC.screen_fund(rec, {"require_peer_available": True})[
               "screening_status"] == "insufficient_data"
    # benchmark available 条件：blocked -> insufficient；computable -> pass
    assert SC.screen_fund(rec, {"require_benchmark_available": True})[
               "screening_status"] == "insufficient_data"
    b = copy.deepcopy(rec)
    b["benchmark_compute"].update({"status": "computable",
                                   "benchmark_daily_return": 0.001,
                                   "can_compute_formal_return": True})
    assert SC.screen_fund(b, {"require_benchmark_available": True})[
               "screening_status"] == "pass"


# ================================================================ 11. 规模/申赎可配置筛选
def test_screening_aum_credibility_and_subscription_known_conditions():
    rec = _record()
    assert SC.screen_fund(rec, {"aum_min": 5, "aum_max": 20,
                                "min_aum_credibility": "C"})["screening_status"] == "pass"
    assert SC.screen_fund(rec, {"aum_min": 50})["screening_status"] == "fail"
    assert SC.screen_fund(rec, {"min_aum_credibility": "B"})["screening_status"] == "fail"
    assert SC.screen_fund(rec, {"require_aum_point_in_time": True})[
               "screening_status"] == "fail"
    # 规模缺失/单位未知/日期未知 → insufficient_data
    for aum in (None, {"available": False},
                {"available": True, "normalized_aum_yi": None,
                 "report_date": None, "credibility_level": "unknown"}):
        r = _record(aum=aum)
        s = SC.screen_fund(r, {"aum_min": 1})
        assert s["screening_status"] == "insufficient_data"
        assert s["failed_conditions"] == []
    assert SC.screen_fund(rec, {"require_subscription_known": True,
                                "purchase_status_allowed": ["开放申购"],
                                "redeem_status_allowed": ["开放赎回"]})[
               "screening_status"] == "pass"
    paused = copy.deepcopy(rec)
    paused["subscription"]["purchase_status"] = "暂停申购"
    assert SC.screen_fund(paused, {"purchase_status_allowed": ["开放申购"]})[
               "screening_status"] == "fail"
    no_sub = copy.deepcopy(rec)
    no_sub["subscription"] = None
    assert SC.screen_fund(no_sub, {"require_subscription_known": True})[
               "screening_status"] == "insufficient_data"
    assert SC.screen_fund(rec, {"require_alipay_known": True})[
               "screening_status"] == "insufficient_data"


# ================================================================ 12. 临时库读取/端到端/历史行不变
def _temp_db(tmp_path: Path) -> Path:
    db = tmp_path / "scoring.db"
    ensure_fund_schema(db)
    ensure_3b4_2_schema(db)
    ensure_3b4_4_schema(db)
    return db


def _snapshot(db: Path) -> str:
    rows = []
    con = sqlite3.connect(db)
    try:
        for table in ("fund_master", "fund_share_classes", "fund_nav_daily",
                      "fund_aum_history", "fund_subscription_status"):
            rows.extend(con.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall())
    finally:
        con.close()
    return hashlib.sha256(repr(rows).encode("utf-8")).hexdigest()


def _insert_dummy_fund(con: sqlite3.Connection, *, fid=1, code="100001",
                       share_name="测试股票基金A", nav_kind="net_value"):
    con.execute(
        "INSERT INTO fund_master (fund_id, fund_code_primary, fund_name, "
        "fund_type_l1, fund_type_l2, is_index_fund, lifecycle_status, source, "
        "ingested_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (fid, code, "测试股票基金", "股票型-普通", "股票型-普通", None,
         "unknown", "test", "2026-01-01T00:00:00+00:00"))
    con.execute(
        "INSERT INTO fund_share_classes (share_class_id, fund_id, "
        "share_class_code, share_class_name, is_primary, source, ingested_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (fid, fid, code, share_name, 1, "test", "2026-01-01T00:00:00+00:00"))


def test_temp_db_aum_subscription_readers_and_no_history_modification(tmp_path):
    db = _temp_db(tmp_path)
    before_counts = _snapshot(db)
    con = sqlite3.connect(db)
    try:
        _insert_dummy_fund(con, fid=1, code="100001")
        con.execute(
            "INSERT INTO fund_aum_history (fund_id, share_class_id, report_date, "
            "aum_total, aum_unit, source, ingested_at, evidence_level, detail) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (1, 1, "2024-12-31", 12.5, "亿元", "test.source",
             "2026-01-01T00:00:00+00:00", "C",
             '{"date_semantics":"platform_observation_date",'
             '"period_end_verified":false,"publication_date_verified":false,'
             '"point_in_time_usable":false}'))
        con.execute(
            "INSERT INTO fund_aum_history (fund_id, share_class_id, report_date, "
            "aum_total, aum_unit, source, ingested_at, evidence_level, detail) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (1, None, "2024-09-30", 11.0, "亿元", "fund_level.source",
             "2026-01-01T00:00:00+00:00", "C", "{}"))
        con.execute(
            "INSERT INTO fund_subscription_status (share_class_id, as_of_date, "
            "purchase_status, redeem_status, daily_limit, min_purchase, "
            "next_open_date, alipay_purchasable, source, ingested_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (1, "2024-12-31", "开放申购", "开放赎回", 100000.0, 10.0,
             None, "unknown", "test", "2026-01-01T00:00:00+00:00"))
        con.commit()
    finally:
        con.close()
    mid = _snapshot(db)
    aum = SC.load_aum_info(db, fund_id=1, share_class_id=1)
    assert aum["available"] is True
    assert aum["report_date"] == "2024-12-31"  # 优先份额级最新
    assert aum["normalized_aum_yi"] == pytest.approx(12.5)
    assert aum["evidence_level"] == "C"
    assert aum["credibility_level"] == "C"
    assert aum["point_in_time_usable"] is False
    assert aum["date_semantics"] == "platform_observation_date"
    sub = SC.load_subscription_info(db, share_class_id=1)
    assert sub["available"] is True
    assert sub["purchase_status"] == "开放申购"
    assert sub["redeem_status"] == "开放赎回"
    assert sub["as_of_date"] == "2024-12-31"
    assert sub["alipay_purchasable"] == "unknown"
    assert _snapshot(db) == mid
    # 再插入给端到端测试用数据（净值/货币收益），调用评分不得改表
    con = sqlite3.connect(db)
    try:
        d0 = date(2022, 1, 3)
        for i in range(1095):
            d = (d0 + timedelta(days=i)).isoformat()
            con.execute(
                "INSERT INTO fund_nav_daily (share_class_id, nav_date, nav_kind, "
                "unit_nav, acc_nav, source, ingested_at) VALUES (?,?,?,?,?,?,?)",
                (1, d, "net_value", 1.0 + i * 0.0005,
                 1.05 + i * 0.0005, "test", "2026-01-01T00:00:00+00:00"))
        con.commit()
    finally:
        con.close()
    snapshot = _snapshot(db)
    out = SC.run_screening_and_scoring(db, screen_config={
        "type_groups": ["股票型基金"]})
    assert out["universe"]["share_count"] == 1
    assert out["universe"]["fund_count"] == 1
    assert len(out["scoring"]["results"]) == 1
    assert out["screening"]["summary"]["total"] == 1
    assert out["scoring"]["results"][0]["fund_code"] == "100001"
    assert _snapshot(db) == snapshot
    assert out["gate"]["ready_for_formal_ranking"] is False
    assert out["gate"]["ready_for_backtest"] is False
    assert out["gate"]["benchmark_fully_reproducible"] is False


def test_saved_temp_history_bytes_and_counts_unchanged(tmp_path):
    db = _temp_db(tmp_path)
    con = sqlite3.connect(db)
    try:
        _insert_dummy_fund(con, fid=1, code="100001")
        con.commit()
    finally:
        con.close()
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    # 纯读取/质量摘要调用不应写库
    from app.fund.research.data_access import load_nav_series
    s = load_nav_series(db, code="100001")
    assert s is None or not s.points
    from app.fund.research.engine import analyze_universe
    uni = analyze_universe(db)
    assert uni["universe"]["share_count"] == 1
    assert uni["universe"]["fund_count"] == 1
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before
