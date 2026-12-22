"""场外基金回测核心模型（3B-10.1 MVP 研究模块）。

本包是独立的研究沙盒模块，不作为正式投资建议；所有未知费率/规则必须
fail-closed（明确抛错），禁止填默认 0% 或默认费率。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date
from typing import Any


class FundBacktestError(Exception):
    """场外基金回测账本/订单状态错误。"""


class FundRuleError(FundBacktestError):
    """规则、费率或参数非法/缺失（fail-closed）。"""


class InsufficientBalanceError(FundBacktestError):
    """可用现金不足。"""


class InsufficientSharesError(FundBacktestError):
    """可用份额不足。"""


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) \
        and math.isfinite(float(value))


def _parse_date(value: Any, field_name: str) -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except Exception as exc:
        raise FundRuleError(f"{field_name} 不是合法日期 YYYY-MM-DD: {value!r}") from exc


@dataclass(frozen=True)
class FeeTier:
    """单个费率档位。金额档位：下限含、上限不含；天数档位下限含、上限按 inclusivity。"""

    tier_order: int
    rate: float
    lower_bound: float | None = None
    upper_bound: float | None = None
    holding_days_min: int | None = None
    holding_days_max: int | None = None
    holding_days_max_inclusive: bool = False
    source: str = ""
    verified: bool = False

    def __post_init__(self) -> None:
        if isinstance(self.tier_order, bool) or not isinstance(self.tier_order, int) \
                or self.tier_order < 0:
            raise FundRuleError(f"tier_order 必须是非负整数: {self.tier_order!r}")
        if not _is_number(self.rate) or not (0 <= float(self.rate) <= 0.10):
            raise FundRuleError(f"rate 必须在 [0, 0.10] 内: {self.rate!r}")
        for name, value in (("lower_bound", self.lower_bound),
                            ("upper_bound", self.upper_bound)):
            if value is not None and (not _is_number(value) or float(value) < 0):
                raise FundRuleError(f"{name} 必须是非负数或 None: {value!r}")
        if self.lower_bound is not None and self.upper_bound is not None \
                and float(self.lower_bound) > float(self.upper_bound):
            raise FundRuleError("lower_bound 不能大于 upper_bound")
        for name, value in (("holding_days_min", self.holding_days_min),
                            ("holding_days_max", self.holding_days_max)):
            if value is not None and (isinstance(value, bool)
                                      or not isinstance(value, int) or value < 0):
                raise FundRuleError(f"{name} 必须是非负整数或 None: {value!r}")
        if self.holding_days_min is not None and self.holding_days_max is not None \
                and self.holding_days_min > self.holding_days_max:
            raise FundRuleError("holding_days_min 不能大于 holding_days_max")

    @classmethod
    def from_fee_rule_record(cls, record) -> "FeeTier":
        """适配 app.fund.models.FeeRuleRecord（rate 缺失时 fail-closed，不填默认值）。"""
        rate = getattr(record, "rate", None)
        if rate is None or not _is_number(rate):
            raise FundRuleError(f"FeeRuleRecord 缺少合法 rate，无法构造费率档位: {rate!r}")
        evidence = str(getattr(record, "evidence_level", "") or "").lower()
        return cls(
            tier_order=int(getattr(record, "tier_order", 0) or 0),
            rate=float(rate),
            lower_bound=getattr(record, "lower_bound", None),
            upper_bound=getattr(record, "upper_bound", None),
            holding_days_min=getattr(record, "holding_days_min", None),
            holding_days_max=getattr(record, "holding_days_max", None),
            holding_days_max_inclusive=False,
            source=str(getattr(record, "source", "") or ""),
            verified=evidence == "official" or evidence.startswith("official")
            or evidence == "verified",
        )

    def matches_purchase(self, amount: float) -> bool:
        if self.lower_bound is not None and amount < float(self.lower_bound):
            return False
        if self.upper_bound is not None and amount >= float(self.upper_bound):
            return False
        return True

    def matches_holding(self, holding_days: int) -> bool:
        if self.holding_days_min is not None and holding_days < self.holding_days_min:
            return False
        if self.holding_days_max is not None:
            if self.holding_days_max_inclusive:
                if holding_days > self.holding_days_max:
                    return False
            elif holding_days >= self.holding_days_max:
                return False
        return True


@dataclass(frozen=True)
class FundRuleSpec:
    """单只场外基金的交易与费率规则。"""

    fund_code: str
    purchase_confirm_days: int
    redeem_confirm_days: int
    redeem_settle_days: int
    purchase_fee_tiers: tuple[FeeTier, ...] = ()
    redeem_fee_tiers: tuple[FeeTier, ...] = ()
    purchase_fee_mode: str = "outer"
    purchase_discount: float = 1.0
    min_purchase_amount: float = 10.0
    min_redeem_shares: float = 0.01
    rule_source: str = ""
    rule_verified: bool = False
    holding_period_mode: str = "none"
    holding_period_days: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.fund_code, str) or not self.fund_code.strip():
            raise FundRuleError(f"fund_code 必须是非空字符串: {self.fund_code!r}")
        for name, value in (("purchase_confirm_days", self.purchase_confirm_days),
                            ("redeem_confirm_days", self.redeem_confirm_days),
                            ("redeem_settle_days", self.redeem_settle_days)):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise FundRuleError(f"{name} 必须是非负整数: {value!r}")
        if self.redeem_settle_days < self.redeem_confirm_days:
            raise FundRuleError("redeem_settle_days 必须 >= redeem_confirm_days")
        if self.purchase_fee_mode not in ("outer", "inner"):
            raise FundRuleError(
                f"purchase_fee_mode 仅支持 outer/inner: {self.purchase_fee_mode!r}")
        if not _is_number(self.purchase_discount) \
                or not (0 < float(self.purchase_discount) <= 1):
            raise FundRuleError(
                f"purchase_discount 必须在 (0, 1] 内: {self.purchase_discount!r}")
        if not _is_number(self.min_purchase_amount) or float(self.min_purchase_amount) < 0:
            raise FundRuleError(f"min_purchase_amount 非法: {self.min_purchase_amount!r}")
        if not _is_number(self.min_redeem_shares) or float(self.min_redeem_shares) <= 0:
            raise FundRuleError(f"min_redeem_shares 必须为正: {self.min_redeem_shares!r}")
        if self.holding_period_mode not in ("none", "lock", "rolling"):
            raise FundRuleError(
                f"holding_period_mode 仅支持 none/lock/rolling: {self.holding_period_mode!r}")
        if isinstance(self.holding_period_days, bool) \
                or not isinstance(self.holding_period_days, int) \
                or self.holding_period_days < 0:
            raise FundRuleError(
                f"holding_period_days 必须是非负整数: {self.holding_period_days!r}")
        if self.holding_period_mode == "none" and self.holding_period_days != 0:
            raise FundRuleError(
                f"holding_period_mode=none 时 holding_period_days 必须为 0: {self.holding_period_days!r}")
        if self.holding_period_mode in ("lock", "rolling") \
                and self.holding_period_days <= 0:
            raise FundRuleError(
                f"holding_period_mode={self.holding_period_mode} 时 "
                f"holding_period_days 必须为正整数: {self.holding_period_days!r}")
        object.__setattr__(self, "purchase_fee_tiers",
                           tuple(self.purchase_fee_tiers or ()))
        object.__setattr__(self, "redeem_fee_tiers",
                           tuple(self.redeem_fee_tiers or ()))
        for label, tiers in (("purchase_fee_tiers", self.purchase_fee_tiers),
                             ("redeem_fee_tiers", self.redeem_fee_tiers)):
            orders = [t.tier_order for t in tiers]
            if len(set(orders)) != len(orders):
                raise FundRuleError(f"{label} tier_order 重复: {orders}")
            for tier in tiers:
                if not isinstance(tier, FeeTier):
                    raise FundRuleError(f"{label} 必须是 FeeTier: {tier!r}")


@dataclass
class ShareLot:
    """份额批次（FIFO 核算持有天数与成本）。"""

    lot_id: str
    fund_code: str
    trade_date: str
    confirm_date: str
    initial_shares: float
    remaining_shares: float
    confirm_nav: float
    cost_cash: float

    def __post_init__(self) -> None:
        _parse_date(self.trade_date, "trade_date")
        _parse_date(self.confirm_date, "confirm_date")
        if not _is_number(self.initial_shares) or float(self.initial_shares) < 0:
            raise FundBacktestError(f"initial_shares 非法: {self.initial_shares!r}")
        if not _is_number(self.remaining_shares) \
                or float(self.remaining_shares) < 0 \
                or float(self.remaining_shares) > float(self.initial_shares) + 1e-9:
            raise FundBacktestError(
                f"remaining_shares 必须在 [0, initial] 内: {self.remaining_shares!r}")
        if not _is_number(self.confirm_nav) or float(self.confirm_nav) <= 0:
            raise FundRuleError(f"confirm_nav 必须为正: {self.confirm_nav!r}")
        if not _is_number(self.cost_cash) or float(self.cost_cash) < 0:
            raise FundBacktestError(f"cost_cash 非法: {self.cost_cash!r}")


@dataclass(frozen=True)
class OrderRequest:
    """申购/赎回申请。"""

    order_id: str
    fund_code: str
    side: str
    trade_date: str
    amount: float | None = None
    shares: float | None = None

    def __post_init__(self) -> None:
        if not self.order_id or not self.fund_code:
            raise FundBacktestError("order_id/fund_code 不能为空")
        if self.side not in ("purchase", "redeem"):
            raise FundBacktestError(f"side 仅支持 purchase/redeem: {self.side!r}")
        _parse_date(self.trade_date, "trade_date")
        for name, value in (("amount", self.amount), ("shares", self.shares)):
            if value is not None and (not _is_number(value) or float(value) <= 0):
                raise FundBacktestError(f"{name} 必须为正数或 None: {value!r}")


@dataclass
class PendingOrder:
    """在途申请（已提交未确认，或已确认赎回未到账）。"""

    order_id: str
    fund_code: str
    side: str
    trade_date: str
    confirm_date: str
    settle_date: str | None = None
    requested_amount: float | None = None
    requested_shares: float | None = None
    reserved_lots: list[dict[str, Any]] = field(default_factory=list)
    status: str = "pending"
    confirmed_net_amount: float | None = None


@dataclass(frozen=True)
class FeeBreakdown:
    """一笔费用拆解。"""

    gross_amount: float
    fee_rate: float
    discount: float
    effective_rate: float
    fee_amount: float
    net_amount: float
    shares: float = 0.0
    matched_tier: FeeTier | None = None


@dataclass(frozen=True)
class TradeConfirmation:
    """确认回执。"""

    order_id: str
    fund_code: str
    side: str
    trade_date: str
    confirm_date: str
    settle_date: str | None
    nav_used: float
    fee: FeeBreakdown
    shares: float
    cash_delta: float
    lot_consumptions: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True)
class DividendEvent:
    """分红事件（除息日分红）。cash_per_share 必须为有限正数。"""

    fund_code: str
    ex_date: str
    cash_per_share: float
    record_date: str | None = None
    pay_date: str | None = None
    reinvest_nav: float | None = None
    source: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.fund_code, str) or not self.fund_code.strip():
            raise FundRuleError(f"fund_code 必须是非空字符串: {self.fund_code!r}")
        _parse_date(self.ex_date, "ex_date")
        if self.record_date is not None:
            _parse_date(self.record_date, "record_date")
        if self.pay_date is not None:
            _parse_date(self.pay_date, "pay_date")
        if not _is_number(self.cash_per_share) or float(self.cash_per_share) <= 0:
            raise FundRuleError(
                f"cash_per_share 必须为有限正数: {self.cash_per_share!r}")
        if self.reinvest_nav is not None and (
                not _is_number(self.reinvest_nav) or float(self.reinvest_nav) <= 0):
            raise FundRuleError(
                f"reinvest_nav 必须为有限正数或 None: {self.reinvest_nav!r}")


@dataclass(frozen=True)
class DividendRecord:
    """分红结算回执。"""

    event_id: str
    fund_code: str
    ex_date: str
    pay_date: str | None
    mode: str  # cash | reinvest
    eligible_shares: float
    cash_per_share: float
    gross_cash: float
    reinvest_nav: float | None
    new_shares: float
    lot_id: str | None


# 账本方法约定的返回别名（与 DividendRecord 同一类型）。
DividendEventReceipt = DividendRecord
