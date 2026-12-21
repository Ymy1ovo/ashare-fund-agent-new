"""阶段 3B-10.2：独立场外基金回测引擎专项测试（内存对象，无数据库）。"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_backtest import (  # noqa: E402
    FeeTier, FundBacktestError, FundRuleError, FundRuleSpec, OrderRequest,
)
from app.fund_backtest.engine import (  # noqa: E402
    FundBacktestConfig, FundBacktestEngine, build_dca_orders,
    build_lump_sum_order, nav_records_to_map,
)
from app.fund.models import NavRecord  # noqa: E402

# 2024-01-01 起 15 个工作日（周一至周五两周 + 次周一至周五）
DAYS = [
    "2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05",
    "2024-01-08", "2024-01-09", "2024-01-10", "2024-01-11", "2024-01-12",
    "2024-01-15", "2024-01-16", "2024-01-17", "2024-01-18", "2024-01-19",
]


def _rule(**overrides):
    kwargs = dict(
        fund_code="000001", purchase_confirm_days=1, redeem_confirm_days=1,
        redeem_settle_days=2,
        purchase_fee_tiers=(
            FeeTier(tier_order=0, rate=0.015, upper_bound=1_000_000.0, source="test"),),
        redeem_fee_tiers=(
            FeeTier(tier_order=0, rate=0.015, holding_days_max=7, source="test"),
            FeeTier(tier_order=1, rate=0.005, holding_days_min=7,
                    holding_days_max=30, source="test"),
            FeeTier(tier_order=2, rate=0.0, holding_days_min=30, source="test"),
        ),
        purchase_discount=0.1,
    )
    kwargs.update(overrides)
    return FundRuleSpec(**kwargs)


def _navs(default=2.0, **overrides):
    m = {d: default for d in DAYS}
    m.update(overrides)
    return {"000001": m}


def _engine(initial=100000.0, navs=None, days=None, rule=None, **cfg_over):
    days = DAYS if days is None else days
    cfg = FundBacktestConfig(
        start_date=days[0] if days else DAYS[0],
        end_date=days[-1] if days else DAYS[-1],
        initial_cash=initial, **cfg_over)
    return FundBacktestEngine(cfg, {"000001": rule or _rule()},
                              list(days), navs or _navs())


# ================================================================ 1. 未知价 T 日净值
def test_purchase_confirms_at_trade_date_nav_not_next_day():
    engine = _engine(navs=_navs(**{DAYS[0]: 2.0, DAYS[1]: 9.0}))
    result = engine.run([OrderRequest(
        order_id="o1", fund_code="000001", side="purchase",
        trade_date=DAYS[0], amount=10000.0)])
    conf = result.confirmations[0]
    assert conf.nav_used == pytest.approx(2.0)
    assert conf.shares == pytest.approx((10000.0 / 1.0015) / 2.0, abs=1e-9)
    assert conf.confirm_date == DAYS[1]
    assert all(p.reconcile_ok for p in result.equity_curve)


# ================================================================ 2. 生命周期与在途资金时序
def test_full_lifecycle_cash_availability_timing():
    engine = _engine(initial=20000.0)
    orders = [
        OrderRequest(order_id="buy1", fund_code="000001", side="purchase",
                     trade_date=DAYS[0], amount=10000.0),
        OrderRequest(order_id="sell1", fund_code="000001", side="redeem",
                     trade_date=DAYS[2], shares=1000.0),
        # DAYS[4]: 赎回已确认(DAYS[3])未到账(DAYS[4] 当日到账在申购处理之前) ->
        # 当日在途不可用前先结算，当日新申购可用到账资金
        OrderRequest(order_id="buy2", fund_code="000001", side="purchase",
                     trade_date=DAYS[4], amount=11000.0),
    ]
    result = engine.run(orders)
    by_day = {p.trade_date: p for p in result.equity_curve}
    # DAYS[3]=赎回确认日(持有: lot确认DAYS[1]->DAYS[3]=2天, 1.5%费), 到账 DAYS[4]
    assert by_day[DAYS[3]].pending_redeem_cash > 0
    # DAYS[4] 到账先行，随后 buy2 提交成功（可用现金含到账款）
    assert [r["order_id"] for r in result.rejected_orders] == []
    assert by_day[DAYS[4]].pending_redeem_cash == pytest.approx(0.0)
    assert by_day[DAYS[4]].pending_purchase_cash == pytest.approx(11000.0)
    assert all(p.reconcile_ok for p in result.equity_curve)
    assert result.final_reconcile["ok"] is True


def test_pending_redeem_cash_not_reusable_before_settle():
    engine = _engine(initial=11000.0)
    orders = [
        OrderRequest(order_id="buy1", fund_code="000001", side="purchase",
                     trade_date=DAYS[0], amount=10000.0),
        OrderRequest(order_id="sell1", fund_code="000001", side="redeem",
                     trade_date=DAYS[2], shares=4000.0),
        # DAYS[3]: 赎回确认日当日，钱仍在途；可用仅 1000 -> 2000 申购被拒
        OrderRequest(order_id="buy_early", fund_code="000001", side="purchase",
                     trade_date=DAYS[3], amount=2000.0),
    ]
    result = engine.run(orders)
    rejected = {r["order_id"] for r in result.rejected_orders}
    assert "buy_early" in rejected
    assert all(p.reconcile_ok for p in result.equity_curve)


# ================================================================ 3. 定投调度
def test_dca_every_n_days_and_rejected_when_balance_insufficient():
    orders = build_dca_orders("000001", DAYS, 10000.0, frequency="every_n_days",
                              step=5)
    assert [o.trade_date for o in orders] == [DAYS[0], DAYS[5], DAYS[10]]
    engine = _engine(initial=25000.0)
    result = engine.run(orders)
    rejected = {r["order_id"] for r in result.rejected_orders}
    assert orders[2].order_id in rejected
    assert orders[0].order_id not in rejected and orders[1].order_id not in rejected
    assert all(p.reconcile_ok for p in result.equity_curve)
    assert result.final_reconcile["ok"] is True


def test_dca_monthly_first_and_weekly_first():
    days = DAYS + ["2024-01-22", "2024-02-01", "2024-02-02", "2024-02-05"]
    monthly = build_dca_orders("000001", days, 1000.0, frequency="monthly_first")
    assert [o.trade_date for o in monthly] == ["2024-01-01", "2024-02-01"]
    weekly = build_dca_orders("000001", days, 1000.0, frequency="weekly_first")
    assert [o.trade_date for o in weekly] == [
        "2024-01-01", "2024-01-08", "2024-01-15", "2024-01-22", "2024-02-01",
        "2024-02-05"]
    lump = build_lump_sum_order("000001", DAYS[0], 5000.0, order_id="lump1")
    assert lump.side == "purchase" and lump.amount == pytest.approx(5000.0)
    with pytest.raises(FundRuleError):
        build_dca_orders("000001", days, 1000.0, frequency="daily")
    with pytest.raises(FundRuleError):
        build_dca_orders("000001", [], 1000.0)


# ================================================================ 4. FIFO 跨批次赎回费
def test_engine_fifo_cross_batch_redeem_fees():
    engine = _engine(initial=100000.0, navs=_navs(default=1.0, **{DAYS[9]: 2.0}))
    orders = [
        OrderRequest(order_id="b1", fund_code="000001", side="purchase",
                     trade_date=DAYS[0], amount=10150.0),   # 确认 DAYS[1] nav1.0 -> 10000份(外扣后9985.02/1.0)
        OrderRequest(order_id="b2", fund_code="000001", side="purchase",
                     trade_date=DAYS[8], amount=20300.0),   # 确认 DAYS[9] nav2.0
        OrderRequest(order_id="r1", fund_code="000001", side="redeem",
                     trade_date=DAYS[10], shares=11000.0),
    ]
    result = engine.run(orders)
    redeem_conf = [c for c in result.confirmations if c.side == "redeem"][0]
    assert len(redeem_conf.lot_consumptions) == 2
    first, second = redeem_conf.lot_consumptions
    # 批次1 确认 01-02 -> 赎回确认 01-16(DAYS[11]) = 14天 -> 0.5%
    assert first["holding_days"] == 14 and first["fee_rate"] == pytest.approx(0.005)
    # 批次2 确认 01-12 -> 01-16 = 4天 -> 1.5%
    assert second["holding_days"] == 4 and second["fee_rate"] == pytest.approx(0.015)
    assert all(p.reconcile_ok for p in result.equity_curve)


def test_engine_redeem_short_holding_15pct_tier():
    engine = _engine(initial=100000.0)
    orders = [
        OrderRequest(order_id="b1", fund_code="000001", side="purchase",
                     trade_date=DAYS[0], amount=10000.0),
        OrderRequest(order_id="r1", fund_code="000001", side="redeem",
                     trade_date=DAYS[2], shares=1000.0),
    ]
    result = engine.run(orders)
    rconf = [c for c in result.confirmations if c.side == "redeem"][0]
    # 确认 DAYS[1] -> 赎回确认 DAYS[3] = 2 天 <7 -> 1.5%
    assert rconf.lot_consumptions[0]["holding_days"] == 2
    assert rconf.fee.fee_amount == pytest.approx(1000.0 * 2.0 * 0.015)


# ================================================================ 5/6. fail-closed 校验
@pytest.mark.parametrize("bad_nav", [None, float("nan"), float("inf"), 0.0, -1.0])
def test_missing_or_bad_nav_on_involved_day_raises(bad_nav):
    navs = _navs()
    if bad_nav is None:
        del navs["000001"][DAYS[0]]
    else:
        navs["000001"][DAYS[0]] = bad_nav
    with pytest.raises(FundRuleError):
        engine = _engine(navs=navs)
        engine.run([OrderRequest(order_id="o1", fund_code="000001", side="purchase",
                                 trade_date=DAYS[0], amount=100.0)])


@pytest.mark.parametrize("bad_days", [[], [DAYS[1], DAYS[0]], [DAYS[0], DAYS[0]],
                                      ["2024-13-01"]])
def test_bad_trading_calendar_raises(bad_days):
    with pytest.raises(FundRuleError):
        _engine(days=bad_days)


def test_bad_config_raises():
    with pytest.raises(FundRuleError):
        FundBacktestConfig(start_date=DAYS[-1], end_date=DAYS[0], initial_cash=1000.0)
    with pytest.raises(FundRuleError):
        FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1], initial_cash=0)


# ================================================================ 7. 守恒与手算终值
def test_final_equity_matches_hand_calc_and_daily_reconcile():
    navs = _navs(default=2.0, **{DAYS[-1]: 3.0})
    engine = _engine(navs=navs)
    result = engine.run([OrderRequest(
        order_id="o1", fund_code="000001", side="purchase",
        trade_date=DAYS[0], amount=10000.0)])
    shares = (10000.0 / 1.0015) / 2.0
    expected_final = 90000.0 + shares * 3.0
    assert result.final_equity == pytest.approx(expected_final, abs=1e-6)
    assert result.total_return == pytest.approx(expected_final / 100000.0 - 1, abs=1e-9)
    assert len(result.equity_curve) == len(DAYS)
    assert all(p.reconcile_ok for p in result.equity_curve)
    assert result.final_reconcile["ok"] is True


# ================================================================ 8. NavRecord 适配器
def test_nav_records_to_map_adapter_and_fail_closed():
    records = [
        ("000001", NavRecord(nav_date=DAYS[0], unit_nav=2.0, nav_status="normal")),
        ("000001", NavRecord(nav_date=DAYS[1], unit_nav=2.1, nav_status="normal")),
    ]
    m = nav_records_to_map(records)
    assert m == {"000001": {DAYS[0]: 2.0, DAYS[1]: 2.1}}
    with pytest.raises(FundRuleError):
        nav_records_to_map([("000001", NavRecord(nav_date=DAYS[0], unit_nav=2.0,
                                                 nav_status="suspended"))])
    with pytest.raises(FundRuleError):
        nav_records_to_map([("000001", NavRecord(nav_date=DAYS[0], unit_nav=None))])
    with pytest.raises(FundRuleError):
        nav_records_to_map([("000001", NavRecord(nav_date=DAYS[0],
                                                 unit_nav=float("nan")))])
    with pytest.raises(FundRuleError):
        nav_records_to_map(records + [records[0]])  # 重复 (code,date)


# ================================================================ 9. 期末在途守恒
def test_pending_at_end_still_reconciles_when_allowed():
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[5],
                             initial_cash=100000.0, allow_end_pending=True)
    engine = FundBacktestEngine(cfg, {"000001": _rule()}, list(DAYS), _navs())
    result = engine.run([OrderRequest(
        order_id="late", fund_code="000001", side="purchase",
        trade_date=DAYS[5], amount=10000.0)])
    # 确认日在 DAYS[6]（日历内、区间外）-> 期末仍在途
    assert len(result.pending_orders_at_end) == 1
    assert result.pending_orders_at_end[0].order_id == "late"
    assert result.final_equity == pytest.approx(100000.0, abs=1e-6)
    assert result.final_reconcile["ok"] is True
    assert all(p.reconcile_ok for p in result.equity_curve)


def test_pending_at_end_rejected_when_not_allowed():
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[5],
                             initial_cash=100000.0, allow_end_pending=False)
    engine = FundBacktestEngine(cfg, {"000001": _rule()}, list(DAYS), _navs())
    with pytest.raises(FundBacktestError):
        engine.run([OrderRequest(order_id="late", fund_code="000001", side="purchase",
                                 trade_date=DAYS[5], amount=10000.0)])


def test_non_trading_day_and_out_of_calendar_orders_rejected():
    engine = _engine()
    result = engine.run([
        OrderRequest(order_id="weekend", fund_code="000001", side="purchase",
                     trade_date="2024-01-06", amount=100.0),  # 周六非交易日
        OrderRequest(order_id="lastday", fund_code="000001", side="purchase",
                     trade_date=DAYS[-1], amount=100.0),  # 确认日超出日历
    ])
    rejected = {r["order_id"]: r["reason"] for r in result.rejected_orders}
    assert "weekend" in rejected and "lastday" in rejected
    assert all(p.reconcile_ok for p in result.equity_curve)
