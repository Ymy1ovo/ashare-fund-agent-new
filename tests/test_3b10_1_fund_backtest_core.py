"""阶段 3B-10.1：场外基金回测核心模型、费率阶梯与 FIFO 份额账本测试。

全部内存对象（不使用数据库），金额逐项手算断言。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_backtest import (  # noqa: E402
    FeeTier, FundRuleSpec, FundRuleError, FundBacktestError,
    InsufficientBalanceError, InsufficientSharesError,
    OrderRequest, FundLedger,
)
from app.fund_backtest.fees import (  # noqa: E402
    calc_holding_days, resolve_purchase_fee, resolve_redeem_fee,
)


def _rule(**overrides):
    kwargs = dict(
        fund_code="000001",
        purchase_confirm_days=1,
        redeem_confirm_days=1,
        redeem_settle_days=2,
        purchase_fee_tiers=(
            FeeTier(tier_order=0, rate=0.015, upper_bound=1_000_000.0, source="test"),
            FeeTier(tier_order=1, rate=0.012, lower_bound=1_000_000.0, source="test"),
        ),
        redeem_fee_tiers=(
            FeeTier(tier_order=0, rate=0.015, holding_days_max=7, source="test"),
            FeeTier(tier_order=1, rate=0.005, holding_days_min=7,
                    holding_days_max=30, source="test"),
            FeeTier(tier_order=2, rate=0.0, holding_days_min=30, source="test"),
        ),
    )
    kwargs.update(overrides)
    return FundRuleSpec(**kwargs)


# ================================================================ 1. 申购费（外扣/内扣/折扣）
def test_purchase_outer_with_discount_exact():
    rule = _rule(purchase_discount=0.1)
    bd = resolve_purchase_fee(10000.0, rule, nav=2.0)
    assert bd.fee_rate == pytest.approx(0.015)
    assert bd.effective_rate == pytest.approx(0.0015)
    assert bd.net_amount == pytest.approx(10000.0 / 1.0015, abs=1e-9)
    assert bd.fee_amount == pytest.approx(10000.0 - 10000.0 / 1.0015, abs=1e-9)
    assert bd.shares == pytest.approx((10000.0 / 1.0015) / 2.0, abs=1e-9)
    assert bd.matched_tier is not None and bd.matched_tier.tier_order == 0


def test_purchase_inner_exact_and_no_nav_shares_zero():
    rule = _rule(purchase_fee_mode="inner", purchase_discount=1.0)
    bd = resolve_purchase_fee(10000.0, rule, nav=2.0)
    assert bd.fee_amount == pytest.approx(150.0)
    assert bd.net_amount == pytest.approx(9850.0)
    assert bd.shares == pytest.approx(4925.0)
    bd_no_nav = resolve_purchase_fee(10000.0, rule)
    assert bd_no_nav.shares == 0


def test_purchase_tier_boundary_and_discount():
    rule = _rule(purchase_discount=0.1)
    low = resolve_purchase_fee(999999.0, rule)
    high = resolve_purchase_fee(1000000.0, rule)
    assert low.fee_rate == pytest.approx(0.015)
    assert high.fee_rate == pytest.approx(0.012)
    assert high.effective_rate == pytest.approx(0.0012)


# ================================================================ 2. 赎回费阶梯与边界、折扣无关
@pytest.mark.parametrize("days,rate", [(0, 0.015), (6, 0.015), (7, 0.005),
                                        (29, 0.005), (30, 0.0), (365, 0.0)])
def test_redeem_fee_tier_boundaries(days, rate):
    rule = _rule(purchase_discount=0.1)  # 申购折扣不得影响赎回费
    bd = resolve_redeem_fee(days, 1000.0, 2.0, rule)
    assert bd.fee_rate == pytest.approx(rate)
    assert bd.effective_rate == pytest.approx(rate)
    assert bd.discount == pytest.approx(1.0)
    assert bd.gross_amount == pytest.approx(2000.0)
    assert bd.fee_amount == pytest.approx(2000.0 * rate)
    assert bd.net_amount == pytest.approx(2000.0 * (1 - rate))


def test_calc_holding_days_natural_days_and_reversed_rejected():
    assert calc_holding_days("2024-01-02", "2024-01-09") == 7
    assert calc_holding_days("2024-01-02", "2024-01-02") == 0
    with pytest.raises(FundRuleError):
        calc_holding_days("2024-01-09", "2024-01-02")
    with pytest.raises(FundRuleError):
        calc_holding_days("2024-13-01", "2024-01-02")


# ================================================================ 3. fail-closed
def test_fee_tier_rate_bounds():
    with pytest.raises(FundRuleError):
        FeeTier(tier_order=0, rate=0.11)
    with pytest.raises(FundRuleError):
        FeeTier(tier_order=0, rate=-0.001)
    assert FeeTier(tier_order=0, rate=0.10).rate == pytest.approx(0.10)


def test_missing_overlap_unmatched_and_invalid_inputs_raise():
    empty_rule = _rule(purchase_fee_tiers=())
    with pytest.raises(FundRuleError):
        resolve_purchase_fee(1000.0, empty_rule)
    # 金额低于最低档下限 -> 无匹配
    gap_rule = _rule(purchase_fee_tiers=(
        FeeTier(tier_order=0, rate=0.01, lower_bound=1000.0),))
    with pytest.raises(FundRuleError):
        resolve_purchase_fee(500.0, gap_rule)
    # 两档重叠命中同一金额 -> 拒绝
    overlap_rule = _rule(purchase_fee_tiers=(
        FeeTier(tier_order=0, rate=0.01),
        FeeTier(tier_order=1, rate=0.012, lower_bound=50.0),
    ))
    with pytest.raises(FundRuleError):
        resolve_purchase_fee(100.0, overlap_rule)
    rule = _rule()
    with pytest.raises(FundRuleError):
        resolve_purchase_fee(0.0, rule)
    with pytest.raises(FundRuleError):
        resolve_purchase_fee(1000.0, rule, nav=0)
    with pytest.raises(FundRuleError):
        resolve_purchase_fee(1000.0, rule, nav=-2.0)
    with pytest.raises(FundRuleError):
        resolve_redeem_fee(-1, 10.0, 2.0, rule)
    with pytest.raises(FundRuleError):
        resolve_redeem_fee(5, 0.0, 2.0, rule)
    with pytest.raises(FundRuleError):
        resolve_redeem_fee(5, 10.0, 0.0, rule)
    with pytest.raises(FundRuleError):
        resolve_redeem_fee(5, 10.0, 2.0, _rule(redeem_fee_tiers=()))


def test_illegal_rule_specs_raise():
    with pytest.raises(FundRuleError):
        _rule(purchase_fee_mode="half")
    with pytest.raises(FundRuleError):
        _rule(purchase_discount=0)
    with pytest.raises(FundRuleError):
        _rule(purchase_discount=1.5)
    with pytest.raises(FundRuleError):
        _rule(redeem_settle_days=0, redeem_confirm_days=1)
    with pytest.raises(FundRuleError):
        _rule(fund_code="")


# ================================================================ 7. FeeRuleRecord 适配器
def test_fee_tier_from_fee_rule_record():
    from app.fund.models import FeeRuleRecord
    rec = FeeRuleRecord(fee_type="redeem", source="AKShare", ingested_at="2024-01-01",
                        tier_order=1, lower_bound=None, upper_bound=None, rate=0.005,
                        holding_days_min=7, holding_days_max=30,
                        evidence_level="official")
    tier = FeeTier.from_fee_rule_record(rec)
    assert tier.tier_order == 1 and tier.rate == pytest.approx(0.005)
    assert tier.holding_days_min == 7 and tier.holding_days_max == 30
    assert tier.holding_days_max_inclusive is False
    assert tier.source == "AKShare" and tier.verified is True
    rec2 = FeeRuleRecord(fee_type="redeem", source="x", ingested_at="2024-01-01",
                         tier_order=0, rate=None, evidence_level="third_party")
    with pytest.raises(FundRuleError):
        FeeTier.from_fee_rule_record(rec2)  # rate 缺失不得默认 0


# ================================================================ 4/5/6/8. 账本生命周期与 FIFO
def _buy(ledger, rule, order_id, amount, trade_date, confirm_date, nav):
    ledger.submit_purchase(
        OrderRequest(order_id=order_id, fund_code="000001", side="purchase",
                     trade_date=trade_date, amount=amount),
        rule, confirm_date)
    return ledger.confirm_purchase(order_id, nav, rule)


def test_full_lifecycle_state_transitions_and_guards():
    rule = _rule(purchase_discount=0.1)
    ledger = FundLedger(initial_cash=100000.0)
    conf = _buy(ledger, rule, "o1", 10000.0, "2024-01-01", "2024-01-02", 2.0)
    expected_shares = (10000.0 / 1.0015) / 2.0
    assert conf.shares == pytest.approx(expected_shares, abs=1e-9)
    assert conf.fee.fee_amount == pytest.approx(10000.0 - 10000.0 / 1.0015, abs=1e-9)
    assert ledger.available_cash == pytest.approx(90000.0)
    assert ledger.pending_purchase_cash == pytest.approx(0.0)
    assert ledger.lots[0].confirm_date == "2024-01-02"
    assert ledger.lots[0].remaining_shares == pytest.approx(expected_shares, abs=1e-9)
    # 防重复确认
    with pytest.raises(FundBacktestError):
        ledger.confirm_purchase("o1", 2.0, rule)
    # 提交赎回（2024-01-09 确认：持有 7 天 -> 0.5% 档；nav 2.5）
    ledger.submit_redeem(
        OrderRequest(order_id="r1", fund_code="000001", side="redeem",
                     trade_date="2024-01-08", shares=1000.0),
        rule, "2024-01-09", "2024-01-10")
    rconf = ledger.confirm_redeem("r1", 2.5, rule)
    assert rconf.fee.fee_amount == pytest.approx(2500.0 * 0.005)
    assert rconf.cash_delta == pytest.approx(2487.5)
    assert ledger.pending_redeem_cash == pytest.approx(2487.5)
    assert ledger.available_cash == pytest.approx(90000.0)  # 到账前不可用
    assert ledger.lots[0].remaining_shares == pytest.approx(expected_shares - 1000.0, abs=1e-9)
    with pytest.raises(FundBacktestError):
        ledger.confirm_redeem("r1", 2.5, rule)  # 防重复确认
    ledger.settle_redeem("r1")
    assert ledger.available_cash == pytest.approx(92487.5)
    assert ledger.pending_redeem_cash == pytest.approx(0.0)
    with pytest.raises(FundBacktestError):
        ledger.settle_redeem("r1")  # 防重复结算
    # 超额赎回被拒绝
    with pytest.raises(InsufficientSharesError):
        ledger.submit_redeem(
            OrderRequest(order_id="r2", fund_code="000001", side="redeem",
                         trade_date="2024-01-11", shares=999999.0),
            rule, "2024-01-12", "2024-01-13")
    check = ledger.reconcile({"000001": 2.5})
    assert check["ok"], check["errors"]


def test_fifo_cross_batch_redeem_splits_fees_by_holding_days():
    rule = _rule(purchase_discount=1.0)
    ledger = FundLedger(initial_cash=100000.0)
    # 批次1: 2024-01-01 申请, 01-02 确认, nav 1.0, 金额 10000 外扣1.5% -> shares=10000/1.015
    c1 = _buy(ledger, rule, "b1", 10000.0, "2024-01-01", "2024-01-02", 1.0)
    # 批次2: 2024-01-19 申请, 01-20 确认, nav 2.0, 金额 10000 -> shares=(10000/1.015)/2
    c2 = _buy(ledger, rule, "b2", 10000.0, "2024-01-19", "2024-01-20", 2.0)
    redeem_shares = c1.shares + 100.0  # 先耗尽批次1，再动批次2 100 份
    ledger.submit_redeem(
        OrderRequest(order_id="r1", fund_code="000001", side="redeem",
                     trade_date="2024-01-31", shares=redeem_shares),
        rule, "2024-02-01", "2024-02-02")
    conf = ledger.confirm_redeem("r1", 2.0, rule)
    assert len(conf.lot_consumptions) == 2
    first, second = conf.lot_consumptions
    # 批次1 确认 01-02 -> 赎回确认 02-01 = 30 天 -> 0%
    assert first["lot_id"] == ledger.lots[0].lot_id
    assert first["holding_days"] == 30
    assert first["fee_rate"] == pytest.approx(0.0)
    assert first["fee_amount"] == pytest.approx(0.0)
    # 批次2 确认 01-20 -> 02-01 = 12 天 -> 0.5%
    assert second["holding_days"] == 12
    assert second["fee_rate"] == pytest.approx(0.005)
    assert second["fee_amount"] == pytest.approx(100.0 * 2.0 * 0.005)
    assert second["fee_amount"] == pytest.approx(1.0)
    assert conf.fee.fee_amount == pytest.approx(1.0)
    assert ledger.lots[0].remaining_shares == pytest.approx(0.0, abs=1e-9)
    assert ledger.lots[1].remaining_shares == pytest.approx(c2.shares - 100.0, abs=1e-9)
    check = ledger.reconcile({"000001": 2.0})
    assert check["ok"], check["errors"]


def test_unknown_price_uses_trade_date_nav_not_previous():
    rule = _rule(purchase_discount=1.0)
    ledger = FundLedger(initial_cash=100000.0)
    ledger.submit_purchase(
        OrderRequest(order_id="o1", fund_code="000001", side="purchase",
                     trade_date="2024-01-05", amount=10150.0),
        rule, "2024-01-08")
    conf = ledger.confirm_purchase("o1", 2.03, rule)  # T 日净值 2.03（非 T-1 的 1.0）
    # 外扣: net=10150/1.015=10000, shares=10000/2.03
    assert conf.nav_used == pytest.approx(2.03)
    assert conf.shares == pytest.approx(10000.0 / 2.03, abs=1e-9)
    assert ledger.lots[0].confirm_nav == pytest.approx(2.03)


def test_submit_guards_balance_minimum_and_reservation():
    rule = _rule()
    ledger = FundLedger(initial_cash=100.0)
    with pytest.raises(InsufficientBalanceError):
        ledger.submit_purchase(
            OrderRequest(order_id="big", fund_code="000001", side="purchase",
                         trade_date="2024-01-01", amount=1000.0),
            rule, "2024-01-02")
    with pytest.raises(FundBacktestError):
        ledger.submit_purchase(
            OrderRequest(order_id="small", fund_code="000001", side="purchase",
                         trade_date="2024-01-01", amount=5.0),
            rule, "2024-01-02")  # 低于最小申购 10 元
    # 已提交订单用非正净值确认 -> FundRuleError（fail-closed）
    ledger.submit_purchase(
        OrderRequest(order_id="pending1", fund_code="000001", side="purchase",
                     trade_date="2024-01-01", amount=50.0),
        rule, "2024-01-02")
    with pytest.raises(FundRuleError):
        ledger.confirm_purchase("pending1", 0, rule)


def test_reconcile_after_partial_and_cross_batch_redeems():
    rule = _rule(purchase_discount=0.1)
    ledger = FundLedger(initial_cash=50000.0)
    _buy(ledger, rule, "a", 10000.0, "2024-01-01", "2024-01-02", 1.0)
    _buy(ledger, rule, "b", 10000.0, "2024-01-10", "2024-01-11", 1.5)
    ledger.submit_redeem(
        OrderRequest(order_id="r", fund_code="000001", side="redeem",
                     trade_date="2024-01-20", shares=3000.0),
        rule, "2024-01-22", "2024-01-23")
    ledger.confirm_redeem("r", 1.8, rule)
    mid = ledger.reconcile({"000001": 1.8})
    assert mid["ok"], mid["errors"]
    ledger.settle_redeem("r")
    final = ledger.reconcile({"000001": 1.8})
    assert final["ok"], final["errors"]
    assert final["total_equity"] == pytest.approx(final["expected_equity"], abs=1e-6)
