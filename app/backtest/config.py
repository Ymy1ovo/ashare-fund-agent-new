"""回测参数与 ETF 交易规则配置。

所有成本、规则均集中在此，不散落到撮合代码中。
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

from app.backtest.price_limits import PriceLimitDecision, resolve_price_limit


class BacktestConfigError(ValueError):
    """回测参数非法。"""


@dataclass(frozen=True)
class CostConfig:
    """交易成本。

    commission_rate: 成交金额比例佣金
    min_commission:  单笔最低佣金
    slippage_bps:    滑点（万分之几，1bp = 0.01%），买入抬价、卖出压价
    slippage_fixed:  固定滑点（元/股），与比例滑点二选一，默认用比例
    """

    commission_rate: float = 0.00025
    min_commission: float = 5.0
    slippage_bps: float = 5.0
    slippage_fixed: float = 0.0
    stamp_duty_rate: float = 0.0
    transfer_fee_rate: float = 0.0
    # 最低佣金模型：
    #   per_order（默认）：同一订单多次成交共用一份最低佣金额度，
    #                      按订单累计成交金额计算应收佣金
    #   per_fill：每笔成交独立收取 max(金额×费率, 最低佣金)
    min_commission_model: str = "per_order"

    def validate(self) -> None:
        if self.commission_rate < 0:
            raise BacktestConfigError("commission_rate 不能为负")
        if self.min_commission < 0:
            raise BacktestConfigError("min_commission 不能为负")
        if self.slippage_bps < 0 or self.slippage_fixed < 0:
            raise BacktestConfigError("滑点不能为负")
        if self.slippage_bps > 0 and self.slippage_fixed > 0:
            raise BacktestConfigError("比例滑点与固定滑点只能启用一种")
        if not 0 <= self.stamp_duty_rate < 0.01:
            raise BacktestConfigError("stamp_duty_rate 超出合理范围")
        if not 0 <= self.transfer_fee_rate < 0.01:
            raise BacktestConfigError("transfer_fee_rate 超出合理范围")
        if self.min_commission_model not in ("per_order", "per_fill"):
            raise BacktestConfigError(
                "min_commission_model 只能是 per_order 或 per_fill"
            )


@dataclass(frozen=True)
class InstrumentRule:
    """单只 ETF 的交易规则。"""

    code: str
    category: str
    settlement_days: int = 1
    lot_size: int = 100
    price_limit_pct: float = 0.10
    confirmed: bool = True
    notes: str = ""
    # 3B-9.26：涨跌幅规则的日期感知决议元数据（price_limit_pct 为兼容字段，
    # 实际撮合按交易日经 price_limit_pct_on() 动态解析）。
    board: str = "unknown"
    price_limit_status: str = "unknown"
    price_limit_source: str = ""
    price_limit_version: str = ""
    security_name: str = ""
    tracking_index: str = ""
    price_limit_override_pct: float | None = None

    def validate(self) -> None:
        if self.settlement_days not in (0, 1):
            raise BacktestConfigError(f"{self.code} settlement_days 只支持 0 或 1")
        if self.lot_size <= 0:
            raise BacktestConfigError(f"{self.code} lot_size 必须为正")
        if not 0 < self.price_limit_pct <= 0.5:
            raise BacktestConfigError(f"{self.code} price_limit_pct 超出范围")
        if self.price_limit_override_pct is not None and not (
                0 < self.price_limit_override_pct <= 0.5):
            raise BacktestConfigError(f"{self.code} price_limit override 超出范围")

    def price_limit_decision(self, on_date) -> PriceLimitDecision:
        return resolve_price_limit(
            self.code, on_date, category=self.category,
            name=self.security_name or None,
            tracking_index=self.tracking_index or None,
            override_pct=self.price_limit_override_pct,
            category_known=self.category in CATEGORY_RULES)

    def price_limit_pct_on(self, on_date) -> float | None:
        decision = self.price_limit_decision(on_date)
        return decision.pct if decision.status == "known" else None


# 类别默认规则；单只代码可通过 overrides 覆盖。
CATEGORY_RULES: dict[str, dict[str, Any]] = {
    "宽基指数ETF": {"settlement_days": 1, "lot_size": 100, "price_limit_pct": 0.10, "confirmed": True},
    "科技成长ETF": {"settlement_days": 1, "lot_size": 100, "price_limit_pct": 0.10, "confirmed": True},
    "消费与医药ETF": {"settlement_days": 1, "lot_size": 100, "price_limit_pct": 0.10, "confirmed": True},
    "跨境ETF": {"settlement_days": 0, "lot_size": 100, "price_limit_pct": 0.10, "confirmed": True,
                "notes": "跨境ETF按T+0配置；额度与申赎限制未建模"},
    "债券ETF": {"settlement_days": 0, "lot_size": 100, "price_limit_pct": 0.10, "confirmed": False,
                "notes": "债券ETF涨跌幅限制未逐一确认，采用10%保守上限"},
    "黄金ETF": {"settlement_days": 0, "lot_size": 100, "price_limit_pct": 0.10, "confirmed": True,
                "notes": "黄金ETF按T+0配置"},
    "商品ETF": {"settlement_days": 0, "lot_size": 100, "price_limit_pct": 0.10, "confirmed": False,
                "notes": "商品ETF规则未逐一确认，采用保守默认"},
}

DEFAULT_CATEGORY_RULE: dict[str, Any] = {
    "settlement_days": 1,
    "lot_size": 100,
    "price_limit_pct": 0.10,
    "confirmed": False,
    "notes": "未知类别：结算/整手按保守默认，涨跌幅规则未知不套用普通规则",
}

def rule_for(code: str, category: str, overrides: dict[str, dict[str, Any]] | None = None,
             *, name: str | None = None,
             tracking_index: str | None = None) -> InstrumentRule:
    """按类别 + 可验证元数据 + 日期规则生成交易规则。

    涨跌幅不再按代码前缀猜测：板块由证券名称/跟踪指数识别，比例按交易日
    经 price_limits 解析（含创业板 2020-08-24 前后切换）；无法确认时状态
    为 unknown，撮合不得套用普通 10%（price_limit_pct 仅作兼容字段）。
    """
    payload = dict(CATEGORY_RULES.get(category, DEFAULT_CATEGORY_RULE))
    override_pct = None
    if overrides and code in overrides:
        payload.update(overrides[code])
        # 3B-9.26.1：仅显式给出 price_limit_pct 时才是涨跌幅 override；
        # 只覆盖其它字段时不得把类别默认值误当显式覆盖（显式 None 同样不算）。
        if "price_limit_pct" in overrides[code]:
            override_pct = overrides[code]["price_limit_pct"]
    decision = resolve_price_limit(
        code, date.today(), category=category, name=name,
        tracking_index=tracking_index, override_pct=override_pct,
        category_known=category in CATEGORY_RULES)
    if override_pct is not None:
        legacy_pct = float(override_pct)
    elif decision.pct is not None:
        legacy_pct = decision.pct
    else:
        legacy_pct = float(payload.get("price_limit_pct", 0.10))
    payload["price_limit_pct"] = legacy_pct
    payload["board"] = decision.board
    payload["price_limit_status"] = decision.status
    payload["price_limit_source"] = decision.source
    payload["price_limit_version"] = decision.rule_version
    payload["security_name"] = name or ""
    payload["tracking_index"] = tracking_index or ""
    payload["price_limit_override_pct"] = (
        float(override_pct) if override_pct is not None else None)
    rule = InstrumentRule(code=code, category=category, **payload)
    rule.validate()
    return rule


@dataclass(frozen=True)
class BacktestConfig:
    """一次回测的完整参数。"""

    start_date: str
    end_date: str
    initial_cash: float = 1_000_000.0
    execution_price: str = "open"          # open / close
    max_defer_days: int = 3                # 订单最多延期多少个交易日
    risk_free_rate: float = 0.0
    annualization: int = 252
    lot_size_override: int | None = None
    allow_partial_fill: bool = False
    rebalance_tolerance: float = 0.02       # 权重偏离小于该值不调仓
    cash_shortfall_policy: str = "reduce"  # reduce / reject
    # 阶段3A.3.2：是否应用已确认的公司行为（拆分/合并/现金分红）。
    # 关闭时退化为修复前的旧口径，用于回归对照；默认必须是 True。
    apply_corporate_actions: bool = True
    # 是否在 event 日立即把现金分红计入现金（True，默认）
    # 若为 False 则只调整份额、不记分红现金（不得在生产回测中关闭）
    apply_cash_distributions: bool = True
    # 3B-9.23：执行模式。formal 必须通过 ready_for_backtest 门禁；
    # research_sandbox 为明确标记的研究运行（不输出正式估值结论）。
    # execution_mode 不进入 as_dict/params_hash（治理模式不是策略经济参数，
    # 以免改变历史配置哈希）；结果中以 gate 快照单独留痕。
    execution_mode: str = "formal"
    costs: CostConfig = field(default_factory=CostConfig)
    instrument_overrides: dict[str, dict[str, Any]] = field(default_factory=dict)
    strategy_params: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        if self.start_date > self.end_date:
            raise BacktestConfigError("start_date 不能晚于 end_date")
        if self.initial_cash <= 0:
            raise BacktestConfigError("initial_cash 必须为正")
        if self.execution_price not in {"open", "close"}:
            raise BacktestConfigError("execution_price 只能是 open 或 close")
        if self.max_defer_days < 0:
            raise BacktestConfigError("max_defer_days 不能为负")
        if self.annualization < 1:
            raise BacktestConfigError("annualization 必须为正")
        if self.cash_shortfall_policy not in {"reduce", "reject"}:
            raise BacktestConfigError("cash_shortfall_policy 只能是 reduce 或 reject")
        if not 0 <= self.rebalance_tolerance < 1:
            raise BacktestConfigError("rebalance_tolerance 必须在 [0, 1) 内")
        if not -1 < self.risk_free_rate < 1:
            raise BacktestConfigError("risk_free_rate 超出范围")
        if self.execution_mode not in ("formal", "research_sandbox"):
            raise BacktestConfigError(
                "execution_mode 只能是 formal 或 research_sandbox")
        self.costs.validate()

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload.pop("execution_mode", None)
        return payload

    def params_hash(self) -> str:
        payload = json.dumps(self.as_dict(), ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
