"""阶段 3B-10.3：场外基金回测绩效指标、费用拆解与汇总测试（内存对象）。"""
from __future__ import annotations

import json
import sys
from dataclasses import replace
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_backtest import (  # noqa: E402
    FeeBreakdown, FeeTier, FundBacktestError, FundRuleError, FundRuleSpec,
    OrderRequest, TradeConfirmation, build_dca_orders,
)
from app.fund_backtest.engine import (  # noqa: E402
    DailyEquityPoint, FundBacktestConfig, FundBacktestEngine, FundBacktestResult,
)
from app.fund_backtest.metrics import (  # noqa: E402
    calc_daily_returns, calc_max_drawdown, format_summary_dict,
    summarize_fund_backtest,
)

DAYS = [
    "2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05",
    "2024-01-08", "2024-01-09", "2024-01-10", "2024-01-11", "2024-01-12",
    "2024-01-15", "2024-01-16", "2024-01-17", "2024-01-18", "2024-01-19",
]


def _point(day, equity):
    return DailyEquityPoint(
        trade_date=day, available_cash=equity, pending_purchase_cash=0.0,
        pending_redeem_cash=0.0, holdings_market_value=0.0,
        total_equity=equity, total_fees_paid=0.0, realized_pnl=0.0,
        unrealized_pnl=0.0, reconcile_ok=True)


def _result(curve, confirmations=(), total_fees=0.0, initial=100000.0):
    cfg = FundBacktestConfig(start_date=curve[0].trade_date,
                             end_date=curve[-1].trade_date,
                             initial_cash=initial)
    return FundBacktestResult(
        config=cfg, equity_curve=tuple(curve), confirmations=tuple(confirmations),
        rejected_orders=(), pending_orders_at_end=(),
        final_reconcile={"ok": True, "errors": []},
        total_fees_paid=total_fees, final_equity=curve[-1].total_equity,
        total_return=curve[-1].total_equity / initial - 1.0)


# ================================================================ 1/2. 回撤与收益手算
def test_hand_computed_return_and_drawdown():
    curve = [_point("2024-01-01", 100000.0), _point("2024-01-02", 110000.0),
             _point("2024-01-03", 99000.0), _point("2024-01-04", 121000.0)]
    dd, peak, trough = calc_max_drawdown(curve)
    assert dd == pytest.approx(-0.10)
    assert peak == "2024-01-02" and trough == "2024-01-03"
    assert calc_daily_returns(curve) == pytest.approx([0.10, -0.10, 121000/99000 - 1])
    summary = summarize_fund_backtest(_result(curve))
    assert summary.total_return == pytest.approx(0.21)
    assert summary.max_drawdown == pytest.approx(-0.10)
    assert summary.max_drawdown_peak_date == "2024-01-02"
    assert summary.max_drawdown_trough_date == "2024-01-03"
    assert summary.trading_days_count == 4
    assert summary.calendar_days == 3


def test_monotonic_curve_max_drawdown_zero():
    curve = [_point(DAYS[i], 100000.0 * (1.01 ** i)) for i in range(5)]
    dd, peak, trough = calc_max_drawdown(curve)
    assert dd == 0.0 and peak is None and trough is None
    with pytest.raises(FundRuleError):
        calc_max_drawdown([])


# ================================================================ 3. 非正权益拒绝
def test_daily_returns_reject_nonpositive_equity():
    curve = [_point("2024-01-01", 100000.0), _point("2024-01-02", 0.0),
             _point("2024-01-03", 100.0)]
    with pytest.raises(FundRuleError):
        calc_daily_returns(curve)
    curve_neg = [_point("2024-01-01", -5.0), _point("2024-01-02", 100.0)]
    with pytest.raises(FundRuleError):
        calc_daily_returns(curve_neg)


# ================================================================ 4/5. 短周期与零波动安全返回
def test_all_cash_zero_vol_sharpe_none():
    curve = [_point(d, 100000.0) for d in DAYS]
    summary = summarize_fund_backtest(_result(curve))
    assert summary.annualized_volatility == pytest.approx(0.0)
    assert summary.sharpe_ratio is None
    assert summary.total_return == pytest.approx(0.0)


def test_single_day_short_period_returns_none_metrics():
    curve = [_point("2024-01-02", 100000.0)]
    summary = summarize_fund_backtest(_result(curve))
    assert summary.annualized_return is None
    assert summary.annualized_volatility is None
    assert summary.sharpe_ratio is None
    assert summary.max_drawdown == pytest.approx(0.0)


# ================================================================ 6. 费用拆解（真实引擎端到端）
def _rule():
    return FundRuleSpec(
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
        purchase_discount=0.1)


def _navs(default=2.0):
    return {"000001": {d: default for d in DAYS}}


def test_fee_split_purchase_plus_redeem_equals_total():
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1],
                             initial_cash=100000.0)
    engine = FundBacktestEngine(cfg, {"000001": _rule()}, list(DAYS), _navs())
    result = engine.run([
        OrderRequest(order_id="b1", fund_code="000001", side="purchase",
                     trade_date=DAYS[0], amount=10000.0),
        OrderRequest(order_id="r1", fund_code="000001", side="redeem",
                     trade_date=DAYS[3], shares=1000.0),
    ])
    summary = summarize_fund_backtest(result)
    purchase_fees = sum(c.fee.fee_amount for c in result.confirmations
                        if c.side == "purchase")
    redeem_fees = sum(c.fee.fee_amount for c in result.confirmations
                      if c.side == "redeem")
    assert summary.purchase_fees_paid == pytest.approx(purchase_fees, abs=1e-9)
    assert summary.redeem_fees_paid == pytest.approx(redeem_fees, abs=1e-9)
    assert summary.purchase_fees_paid + summary.redeem_fees_paid == pytest.approx(
        summary.total_fees_paid, abs=1e-6)
    assert summary.fee_drag_ratio == pytest.approx(
        summary.total_fees_paid / 100000.0, abs=1e-12)
    assert summary.purchase_count == 1 and summary.redeem_count == 1
    assert summary.rejected_count == 0 and summary.pending_at_end_count == 0


# ================================================================ 7. DCA 端到端与序列化标记
def test_dca_end_to_end_summary_json_and_research_markers():
    cfg = FundBacktestConfig(start_date=DAYS[0], end_date=DAYS[-1],
                             initial_cash=25000.0)
    engine = FundBacktestEngine(cfg, {"000001": _rule()}, list(DAYS), _navs())
    orders = build_dca_orders("000001", DAYS, 10000.0, frequency="every_n_days",
                              step=5)
    result = engine.run(orders)
    summary = summarize_fund_backtest(result)
    assert summary.purchase_count == 2
    assert summary.rejected_count == 1  # 第三期余额不足显式拒绝
    payload = format_summary_dict(summary)
    text = json.dumps(payload)  # 必须 JSON 可序列化
    assert payload["research_only"] is True
    assert payload["is_formal_advice"] is False
    assert "不构成投资建议" in payload["note"]
    assert "buy" not in text.lower() and "sell" not in text.lower()


# ================================================================ 8. 篡改 fail-closed
def test_tampered_fee_total_fails_closed():
    curve = [_point("2024-01-01", 100000.0), _point("2024-01-02", 101000.0)]
    conf = TradeConfirmation(
        order_id="b1", fund_code="000001", side="purchase",
        trade_date="2024-01-01", confirm_date="2024-01-02", settle_date=None,
        nav_used=2.0,
        fee=FeeBreakdown(gross_amount=10000.0, fee_rate=0.015, discount=0.1,
                         effective_rate=0.0015, fee_amount=14.9775,
                         net_amount=9985.0225, shares=4992.51),
        shares=4992.51, cash_delta=-10000.0)
    good = _result(curve, confirmations=[conf], total_fees=14.9775)
    assert summarize_fund_backtest(good).total_fees_paid == pytest.approx(14.9775, abs=1e-9)
    tampered = replace(good, total_fees_paid=999.0)
    with pytest.raises(FundBacktestError):
        summarize_fund_backtest(tampered)


def test_tampered_reconcile_flag_fails_closed():
    curve = [_point("2024-01-01", 100000.0),
             replace(_point("2024-01-02", 101000.0), reconcile_ok=False)]
    with pytest.raises(FundBacktestError):
        summarize_fund_backtest(_result(curve))
    curve2 = [_point("2024-01-01", 100000.0), _point("2024-01-02", 101000.0)]
    bad_final = replace(_result(curve2), final_reconcile={"ok": False, "errors": ["x"]})
    with pytest.raises(FundBacktestError):
        summarize_fund_backtest(bad_final)
