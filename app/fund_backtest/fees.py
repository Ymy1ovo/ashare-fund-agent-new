"""费率阶梯纯函数（3B-9.25.1 风格：缺失/重叠/无匹配一律 fail-closed）。"""
from __future__ import annotations

import math
from datetime import date
from typing import Any

from app.fund_backtest.models import FeeBreakdown, FundRuleError


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) \
        and math.isfinite(float(value))


def _unique_tier(tiers, predicate, what: str):
    tiers = tuple(tiers or ())
    if not tiers:
        raise FundRuleError(f"{what} 费率档位表为空，无法确定费率（fail-closed）")
    matched = [t for t in tiers if predicate(t)]
    if not matched:
        raise FundRuleError(f"{what} 无匹配费率档位（fail-closed）")
    if len(matched) > 1:
        raise FundRuleError(
            f"{what} 命中多个费率档位（重叠），拒绝猜测: {[t.tier_order for t in matched]}")
    return matched[0]


def resolve_purchase_fee(gross_amount, rule, nav=None) -> FeeBreakdown:
    """申购费：外扣 net=gross/(1+eff)；内扣 fee=gross*eff。eff=tier.rate*discount。"""
    if not _is_number(gross_amount) or float(gross_amount) <= 0:
        raise FundRuleError(f"申购金额必须为正: {gross_amount!r}")
    if nav is not None and (not _is_number(nav) or float(nav) <= 0):
        raise FundRuleError(f"净值必须为正: {nav!r}")
    mode = getattr(rule, "purchase_fee_mode", None)
    if mode not in ("outer", "inner"):
        raise FundRuleError(f"purchase_fee_mode 仅支持 outer/inner: {mode!r}")
    discount = getattr(rule, "purchase_discount", None)
    if not _is_number(discount) or not (0 < float(discount) <= 1):
        raise FundRuleError(f"purchase_discount 必须在 (0, 1] 内: {discount!r}")
    gross = float(gross_amount)
    tier = _unique_tier(getattr(rule, "purchase_fee_tiers", ()),
                        lambda t: t.matches_purchase(gross), "申购")
    effective = float(tier.rate) * float(discount)
    if mode == "outer":
        net = gross / (1.0 + effective)
        fee = gross - net
    else:
        fee = gross * effective
        net = gross - fee
    shares = net / float(nav) if nav is not None else 0.0
    return FeeBreakdown(gross_amount=gross, fee_rate=float(tier.rate),
                        discount=float(discount), effective_rate=effective,
                        fee_amount=fee, net_amount=net, shares=shares,
                        matched_tier=tier)


def resolve_redeem_fee(holding_days, shares, nav, rule, *,
                       full_closed_period: bool | None = None) -> FeeBreakdown:
    """赎回费：holding_days 基准按持有天数、closed_period 基准按满/不满封闭期选档。"""
    if isinstance(holding_days, bool) or not isinstance(holding_days, int) \
            or holding_days < 0:
        raise FundRuleError(f"holding_days 必须是非负整数: {holding_days!r}")
    if not _is_number(shares) or float(shares) <= 0:
        raise FundRuleError(f"赎回份额必须为正: {shares!r}")
    if not _is_number(nav) or float(nav) <= 0:
        raise FundRuleError(f"净值必须为正: {nav!r}")
    basis = getattr(rule, "redeem_fee_basis", "holding_days")
    if basis == "closed_period":
        if not isinstance(full_closed_period, bool):
            raise FundRuleError(
                f"closed_period 基准必须提供 bool full_closed_period: {full_closed_period!r}")
        tier = _unique_tier(getattr(rule, "redeem_fee_tiers", ()),
                            lambda t: t.matches_closed_period(full_closed_period),
                            "赎回(封闭期)")
    else:
        if full_closed_period is not None:
            raise FundRuleError(
                "holding_days 基准不接受 full_closed_period 参数（fail-closed）")
        tier = _unique_tier(getattr(rule, "redeem_fee_tiers", ()),
                            lambda t: t.matches_holding(holding_days), "赎回")
    gross = float(shares) * float(nav)
    fee = gross * float(tier.rate)
    return FeeBreakdown(gross_amount=gross, fee_rate=float(tier.rate),
                        discount=1.0, effective_rate=float(tier.rate),
                        fee_amount=fee, net_amount=gross - fee,
                        shares=float(shares), matched_tier=tier)


def calc_holding_days(buy_confirm_date, redeem_confirm_date) -> int:
    """自然日持有天数 (redeem_confirm - buy_confirm).days；倒序/非法日期拒绝。"""
    def _parse(value):
        if isinstance(value, date):
            return value
        try:
            return date.fromisoformat(str(value)[:10])
        except Exception as exc:
            raise FundRuleError(f"非法日期: {value!r}") from exc
    buy, redeem = _parse(buy_confirm_date), _parse(redeem_confirm_date)
    days = (redeem - buy).days
    if days < 0:
        raise FundRuleError(
            f"持有天数为负（赎回确认日早于买入确认日）: {buy} -> {redeem}")
    return days
