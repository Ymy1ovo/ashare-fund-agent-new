"""阶段 3B-14：多基金组合级定投回测（研究沙盒，非正式投资建议）。

复用既有 3B-10.x 单基金回测引擎/账本/指标，不修改其核心逻辑：
- 多基金共享同一初始现金池；按 plan 顺序生成单笔/定投订单；
- 同一天多笔订单按 plan 输入顺序由引擎处理，现金不足时后序订单显式拒绝；
- 任意基金缺净值/缺规则/费率不完整/重复代码一律 fail-closed；
- 数据库路径适配全程 SQLite URI mode=ro 只读；
- 所有公开汇总显式携带 research_only=True / is_formal_advice=False。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from app.fund_backtest.adapter import (
    build_rule_from_db, load_fund_dividends, load_fund_nav_map,
)
from app.fund_backtest.engine import (
    FundBacktestConfig, FundBacktestEngine, FundBacktestResult,
    build_dca_orders, build_lump_sum_order, validate_trading_days,
)
from app.fund_backtest.metrics import (
    FundPerformanceSummary, format_summary_dict, summarize_fund_backtest,
)
from app.fund_backtest.models import (
    DividendEvent, FundBacktestError, FundRuleError, FundRuleSpec, OrderRequest,
)

VALID_MODES = ("lump_sum", "dca")
VALID_FREQUENCIES = ("every_n_days", "monthly_first", "weekly_first")
_RULE_OVERRIDE_KEYS = {
    "purchase_confirm_days", "redeem_confirm_days", "redeem_settle_days",
    "purchase_discount", "purchase_fee_mode", "require_fee_tiers",
    "holding_period_mode", "holding_period_days",
}


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) \
        and math.isfinite(float(value))


def _parse_day(value: Any, field_name: str) -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except Exception as exc:
        raise FundRuleError(f"{field_name} 不是合法日期 YYYY-MM-DD: {value!r}") from exc


@dataclass(frozen=True)
class PortfolioFundPlan:
    """组合内单只基金的申购计划（纯内存；rule 可为 None 供 DB 适配层补齐）。"""

    fund_code: str
    amount: float
    mode: str = "dca"
    frequency: str = "monthly_first"
    step: int = 5
    start_date: str | None = None
    end_date: str | None = None
    rule: FundRuleSpec | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.fund_code, str) or not self.fund_code.strip():
            raise FundRuleError(f"fund_code 必须是非空字符串: {self.fund_code!r}")
        code = self.fund_code.strip()
        object.__setattr__(self, "fund_code", code)
        if self.mode not in VALID_MODES:
            raise FundRuleError(f"mode 仅支持 {VALID_MODES}: {self.mode!r}")
        if not _is_number(self.amount) or float(self.amount) <= 0:
            raise FundRuleError(f"amount 必须为正数: {self.amount!r}")
        object.__setattr__(self, "amount", float(self.amount))
        if self.frequency not in VALID_FREQUENCIES:
            raise FundRuleError(
                f"frequency 仅支持 {VALID_FREQUENCIES}: {self.frequency!r}")
        if isinstance(self.step, bool) or not isinstance(self.step, int) \
                or self.step < 1:
            raise FundRuleError(f"step 必须为正整数: {self.step!r}")
        start = (_parse_day(self.start_date, "start_date").isoformat()
                 if self.start_date is not None else None)
        end = (_parse_day(self.end_date, "end_date").isoformat()
               if self.end_date is not None else None)
        if start and end and start > end:
            raise FundRuleError("start_date 不能晚于 end_date")
        object.__setattr__(self, "start_date", start)
        object.__setattr__(self, "end_date", end)
        if self.rule is not None:
            if not isinstance(self.rule, FundRuleSpec):
                raise FundRuleError(f"rule 必须是 FundRuleSpec 或 None: {self.rule!r}")
            if self.rule.fund_code != code:
                raise FundRuleError(
                    f"规则基金代码与计划不一致: {self.rule.fund_code} vs {code}")


def _validate_plans(plans: Iterable[PortfolioFundPlan]) -> list[PortfolioFundPlan]:
    if plans is None:
        raise FundRuleError("plans 不能为空")
    plan_list = list(plans)
    if not plan_list:
        raise FundRuleError("plans 不能为空")
    seen: set[str] = set()
    for plan in plan_list:
        if not isinstance(plan, PortfolioFundPlan):
            raise FundRuleError(f"plan 必须是 PortfolioFundPlan: {plan!r}")
        if plan.fund_code in seen:
            raise FundRuleError(f"组合计划中存在重复基金代码: {plan.fund_code}")
        seen.add(plan.fund_code)
    return plan_list


def build_portfolio_orders(trading_days: Sequence[str],
                           plans: Iterable[PortfolioFundPlan], *,
                           extra_orders: Iterable[OrderRequest] | None = None
                           ) -> list[OrderRequest]:
    """按计划顺序生成组合申购订单；同日顺序即现金使用优先级。"""
    days = validate_trading_days(trading_days)
    plan_list = _validate_plans(plans)
    orders: list[OrderRequest] = []
    for plan in plan_list:
        if plan.mode == "lump_sum":
            filtered = [
                d for d in days
                if (plan.start_date is None or d >= plan.start_date)
                and (plan.end_date is None or d <= plan.end_date)
            ]
            if not filtered:
                raise FundRuleError(
                    f"{plan.fund_code} 单笔申购区间内没有交易日（fail-closed）")
            orders.append(build_lump_sum_order(
                plan.fund_code, filtered[0], plan.amount))
        else:
            dca = build_dca_orders(
                plan.fund_code, days, plan.amount, frequency=plan.frequency,
                step=plan.step, start_date=plan.start_date,
                end_date=plan.end_date)
            if not dca:
                raise FundRuleError(
                    f"{plan.fund_code} 定投区间内没有交易日或未生成订单（fail-closed）")
            orders.extend(dca)
    if extra_orders is not None:
        for order in list(extra_orders):
            if not isinstance(order, OrderRequest):
                raise FundRuleError(f"extra_orders 必须是 OrderRequest: {order!r}")
            orders.append(order)
    return orders


def run_portfolio_backtest(
    config: FundBacktestConfig,
    plans: Iterable[PortfolioFundPlan],
    trading_days: Sequence[str],
    nav_by_date: Mapping[str, Mapping[str, float]],
    *,
    dividends: Iterable[DividendEvent] | None = None,
    nav_source_note: str = "",
    extra_orders: Iterable[OrderRequest] | None = None,
) -> tuple[FundBacktestResult, FundPerformanceSummary]:
    """纯内存多基金组合回测（共享现金池，复用单基金引擎与严格汇总）。"""
    if not isinstance(config, FundBacktestConfig):
        raise FundRuleError(f"config 必须是 FundBacktestConfig: {config!r}")
    plan_list = _validate_plans(plans)
    rules: dict[str, FundRuleSpec] = {}
    for plan in plan_list:
        if plan.rule is None:
            raise FundRuleError(
                f"{plan.fund_code} 缺少 FundRuleSpec（纯引擎运行不允许缺失规则）")
        rules[plan.fund_code] = plan.rule
    if not isinstance(nav_by_date, Mapping):
        raise FundRuleError("nav_by_date 必须是基金代码到净值映射的 Mapping")
    missing = [code for code in rules if code not in nav_by_date]
    if missing:
        raise FundRuleError(f"nav_by_date 缺少基金净值映射: {missing}（fail-closed）")
    orders = build_portfolio_orders(trading_days, plan_list,
                                    extra_orders=extra_orders)
    engine = FundBacktestEngine(
        config, rules, trading_days, nav_by_date,
        nav_source_note=nav_source_note, dividends=dividends)
    result = engine.run(orders)
    summary = summarize_fund_backtest(result)
    return result, summary


def portfolio_breakdown(result: FundBacktestResult,
                        fund_codes: Iterable[str]) -> dict[str, Any]:
    """按基金拆解确认费用/分红/被拒订单；与结果总额不一致时 fail-closed。"""
    if not isinstance(result, FundBacktestResult):
        raise FundRuleError(f"result 必须是 FundBacktestResult: {result!r}")
    if isinstance(fund_codes, (str, bytes)):
        raise FundRuleError("fund_codes 必须是基金代码序列，不能是单个字符串")
    codes = list(fund_codes or [])
    if not codes:
        raise FundRuleError("fund_codes 不能为空")
    if any(not isinstance(c, str) or not c.strip() for c in codes):
        raise FundRuleError("fund_codes 含非法基金代码")
    if len(set(codes)) != len(codes):
        raise FundRuleError("fund_codes 含重复基金代码")
    by_fund: dict[str, dict[str, Any]] = {}
    for code in codes:
        by_fund[code] = {
            "fund_code": code,
            "purchase_count": 0,
            "purchase_gross": 0.0,
            "purchase_fees": 0.0,
            "purchase_net": 0.0,
            "redeem_count": 0,
            "redeem_gross": 0.0,
            "redeem_fees": 0.0,
            "redeem_net": 0.0,
            "dividend_count": 0,
            "dividend_cash_income": 0.0,
            "dividend_reinvest_income": 0.0,
            "total_dividend_income": 0.0,
            "rejected_count": 0,
            "research_only": True,
            "is_formal_advice": False,
        }
    for conf in result.confirmations or ():
        code = getattr(conf, "fund_code", None)
        if code not in by_fund:
            raise FundBacktestError(f"确认回执包含未声明基金: {code!r}")
        rec = by_fund[code]
        fee = conf.fee
        gross = float(fee.gross_amount)
        fee_amt = float(fee.fee_amount)
        net = float(fee.net_amount)
        for label, value in (("gross_amount", gross), ("fee_amount", fee_amt),
                             ("net_amount", net)):
            if not math.isfinite(value) or value < 0:
                raise FundBacktestError(
                    f"{code} {conf.order_id} {label} 非法: {value!r}")
        if conf.side == "purchase":
            rec["purchase_count"] += 1
            rec["purchase_gross"] += gross
            rec["purchase_fees"] += fee_amt
            rec["purchase_net"] += net
        elif conf.side == "redeem":
            rec["redeem_count"] += 1
            rec["redeem_gross"] += gross
            rec["redeem_fees"] += fee_amt
            rec["redeem_net"] += net
        else:
            raise FundBacktestError(f"未知确认方向: {conf.side!r}")
    for receipt in getattr(result, "dividend_receipts", ()) or ():
        code = getattr(receipt, "fund_code", None)
        if code not in by_fund:
            raise FundBacktestError(f"分红回执包含未声明基金: {code!r}")
        gross = float(receipt.gross_cash)
        if not math.isfinite(gross) or gross < 0:
            raise FundBacktestError(
                f"{code} 分红回执金额非法: {receipt.event_id} {gross!r}")
        rec = by_fund[code]
        rec["dividend_count"] += 1
        if receipt.mode == "cash":
            rec["dividend_cash_income"] += gross
        elif receipt.mode == "reinvest":
            rec["dividend_reinvest_income"] += gross
        else:
            raise FundBacktestError(f"未知分红回执方式: {receipt.mode!r}")
        rec["total_dividend_income"] += gross
    for item in result.rejected_orders or ():
        code = item.get("fund_code") if isinstance(item, Mapping) else None
        if code not in by_fund:
            raise FundBacktestError(f"被拒订单包含未声明基金: {code!r}")
        by_fund[code]["rejected_count"] += 1
    total_purchase_fees = sum(r["purchase_fees"] for r in by_fund.values())
    total_redeem_fees = sum(r["redeem_fees"] for r in by_fund.values())
    total_fees = total_purchase_fees + total_redeem_fees
    if abs(total_fees - float(result.total_fees_paid)) > 1e-6:
        raise FundBacktestError(
            f"分基金费用合计 {total_fees:.6f} 与 total_fees_paid "
            f"{result.total_fees_paid:.6f} 不一致（fail-closed）")
    total_div = sum(r["total_dividend_income"] for r in by_fund.values())
    result_div = float(getattr(result, "total_dividend_income", 0.0))
    if abs(total_div - result_div) > 1e-6:
        raise FundBacktestError(
            f"分基金分红合计 {total_div:.6f} 与 total_dividend_income "
            f"{result_div:.6f} 不一致（fail-closed）")
    rejected_total = sum(r["rejected_count"] for r in by_fund.values())
    if rejected_total != len(result.rejected_orders or ()):
        raise FundBacktestError("分基金被拒订单数合计与 rejected_orders 不一致（fail-closed）")
    return {
        "fund_codes": list(codes),
        "by_fund": by_fund,
        "totals": {
            "purchase_fees": total_purchase_fees,
            "redeem_fees": total_redeem_fees,
            "total_fees": total_fees,
            "total_dividend_income": total_div,
            "rejected_count": rejected_total,
        },
        "research_only": True,
        "is_formal_advice": False,
        "note": "多基金组合分基金拆解为研究沙盒统计，不构成投资建议",
    }

def format_portfolio_summary_dict(summary: FundPerformanceSummary,
                                  breakdown: Mapping[str, Any]) -> dict[str, Any]:
    """组合汇总 JSON 友好序列化（保留研究标记与分基金拆解）。"""
    if not isinstance(summary, FundPerformanceSummary):
        raise FundRuleError(f"summary 必须是 FundPerformanceSummary: {summary!r}")
    if not isinstance(breakdown, Mapping) or "by_fund" not in breakdown:
        raise FundRuleError("breakdown 必须是 portfolio_breakdown 返回的 Mapping")
    payload = format_summary_dict(summary)
    payload["portfolio_breakdown"] = dict(breakdown)
    payload["research_only"] = True
    payload["is_formal_advice"] = False
    payload["note"] = "多基金组合级定投研究沙盒汇总，不构成投资建议"
    return payload


def run_portfolio_backtest_from_db(
    db_path: Path | str,
    config: FundBacktestConfig,
    plans: Iterable[PortfolioFundPlan],
    *,
    rule_overrides_by_code: Mapping[str, Any] | None = None,
    extra_orders: Iterable[OrderRequest] | None = None,
) -> tuple[FundBacktestResult, FundPerformanceSummary]:
    """只读 DB 适配：加载多基金净值/费率/分红并运行组合回测（fail-closed）。"""
    if not isinstance(config, FundBacktestConfig):
        raise FundRuleError(f"config 必须是 FundBacktestConfig: {config!r}")
    path = Path(db_path)
    plan_list = _validate_plans(plans)
    plan_codes = [p.fund_code for p in plan_list]
    if rule_overrides_by_code is None:
        overrides: Mapping[str, Any] = {}
    elif isinstance(rule_overrides_by_code, Mapping):
        overrides = dict(rule_overrides_by_code)
    else:
        raise FundRuleError("rule_overrides_by_code 必须是 Mapping 或 None")
    unknown_override = set(overrides) - set(plan_codes)
    if unknown_override:
        raise FundRuleError(
            f"rule_overrides_by_code 含未知基金代码: {sorted(unknown_override)}")
    resolved: list[PortfolioFundPlan] = []
    for plan in plan_list:
        code = plan.fund_code
        if plan.rule is not None:
            if code in overrides:
                raise FundRuleError(
                    f"{code} 同时提供了 plan.rule 与 rule_overrides_by_code")
            rule = plan.rule
        elif code in overrides:
            ov = overrides[code]
            if isinstance(ov, FundRuleSpec):
                if ov.fund_code != code:
                    raise FundRuleError(
                        f"override 规则基金代码不一致: {ov.fund_code} vs {code}")
                rule = ov
            elif isinstance(ov, Mapping):
                unknown_keys = set(ov) - _RULE_OVERRIDE_KEYS
                if unknown_keys:
                    raise FundRuleError(
                        f"{code} 的规则覆盖含未知键: {sorted(unknown_keys)}")
                rule = build_rule_from_db(path, code, **dict(ov))
            else:
                raise FundRuleError(
                    f"{code} 的规则覆盖必须是 FundRuleSpec/Mapping: {ov!r}")
        else:
            rule = build_rule_from_db(path, code)
        if rule.fund_code != code:
            raise FundRuleError(f"规则基金代码不一致: {rule.fund_code} vs {code}")
        resolved.append(replace(plan, rule=rule))
    nav_map, trading_days = load_fund_nav_map(
        path, plan_codes, config.start_date, config.end_date)
    for code in plan_codes:
        if not nav_map.get(code):
            raise FundRuleError(
                f"{code} 在回测区间内无有效净值记录（fail-closed，不填造净值）")
    dividends: list[DividendEvent] = []
    for code in plan_codes:
        try:
            events = load_fund_dividends(
                path, code, config.start_date, config.end_date)
        except FundRuleError as exc:
            if "no such table" not in str(exc):
                raise
            events = []
        dividends.extend(events)
    return run_portfolio_backtest(
        config, resolved, trading_days, nav_map,
        dividends=dividends,
        nav_source_note="SQLite URI ?mode=ro 只读加载（多基金组合回测）",
        extra_orders=extra_orders)