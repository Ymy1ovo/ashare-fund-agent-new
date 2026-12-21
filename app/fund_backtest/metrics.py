"""场外基金回测绩效指标与研究汇总（3B-10.3 MVP 研究模块，非正式投资建议）。

所有汇总显式携带 research_only=True / is_formal_advice=False；对账失败、
费用不一致、权益非正等一律 fail-closed，禁止静默跳过或除零。
"""
from __future__ import annotations

import math
import statistics
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any, Sequence

from app.fund_backtest.engine import DailyEquityPoint, FundBacktestResult
from app.fund_backtest.models import FundBacktestError, FundRuleError


@dataclass(frozen=True)
class FundPerformanceSummary:
    start_date: str
    end_date: str
    trading_days_count: int
    calendar_days: int
    initial_cash: float
    final_equity: float
    total_return: float
    annualized_return: float | None
    max_drawdown: float
    max_drawdown_peak_date: str | None
    max_drawdown_trough_date: str | None
    annualized_volatility: float | None
    sharpe_ratio: float | None
    total_fees_paid: float
    purchase_fees_paid: float
    redeem_fees_paid: float
    fee_drag_ratio: float
    purchase_count: int
    redeem_count: int
    rejected_count: int
    pending_at_end_count: int
    all_reconcile_ok: bool
    dividend_cash_income: float = 0.0
    dividend_reinvest_income: float = 0.0
    total_dividend_income: float = 0.0
    dividend_count: int = 0
    research_only: bool = True
    is_formal_advice: bool = False
    note: str = "MVP研究沙盒汇总，不构成投资建议"


def _finite_equity(point: DailyEquityPoint) -> float:
    value = point.total_equity
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(float(value)):
        raise FundRuleError(
            f"{point.trade_date} 权益不是有限数值: {value!r}")
    return float(value)


def calc_daily_returns(equity_curve: Sequence[DailyEquityPoint]) -> list[float]:
    """逐日收益；前一交易日权益 <=0 时拒绝，禁止除零或静默跳过。"""
    values = [_finite_equity(p) for p in equity_curve]
    returns: list[float] = []
    for prev, cur in zip(values, values[1:]):
        if prev <= 0:
            raise FundRuleError(f"前一交易日权益非正，无法计算日收益: {prev}")
        returns.append(cur / prev - 1.0)
    return returns


def calc_max_drawdown(equity_curve: Sequence[DailyEquityPoint],
                      ) -> tuple[float, str | None, str | None]:
    """最大回撤（<=0）及峰/谷日期；单调不跌返回 (0.0, None, None)。"""
    if not equity_curve:
        raise FundRuleError("equity_curve 为空，无法计算最大回撤")
    peak_value = -math.inf
    peak_date: str | None = None
    best_dd = 0.0
    best_peak: str | None = None
    best_trough: str | None = None
    for point in equity_curve:
        value = _finite_equity(point)
        if value > peak_value:
            peak_value = value
            peak_date = point.trade_date
        if peak_value > 0:
            dd = (peak_value - value) / peak_value
            if dd > best_dd:
                best_dd = dd
                best_peak = peak_date
                best_trough = point.trade_date
    if best_dd <= 0:
        return 0.0, None, None
    return -best_dd, best_peak, best_trough


def summarize_fund_backtest(result: FundBacktestResult, *,
                            risk_free_rate: float = 0.0,
                            annual_trading_days: int = 252) -> FundPerformanceSummary:
    """从回测结果严格计算绩效与费用拆解；对账/费用不一致时 fail-closed。"""
    if isinstance(risk_free_rate, bool) or not isinstance(risk_free_rate, (int, float)) \
            or not math.isfinite(float(risk_free_rate)):
        raise FundRuleError(f"risk_free_rate 必须是有限数值: {risk_free_rate!r}")
    if isinstance(annual_trading_days, bool) \
            or not isinstance(annual_trading_days, int) or annual_trading_days <= 0:
        raise FundRuleError(f"annual_trading_days 必须是正整数: {annual_trading_days!r}")
    curve = tuple(result.equity_curve or ())
    if not curve:
        raise FundRuleError("equity_curve 为空，无法汇总绩效")
    for point in curve:
        if getattr(point, "reconcile_ok", None) is not True:
            raise FundBacktestError(
                f"{point.trade_date} 历史对账字段非 True，拒绝汇总（fail-closed）")
    if not isinstance(result.final_reconcile, dict) \
            or result.final_reconcile.get("ok") is not True:
        raise FundBacktestError(
            f"最终对账字段非 True，拒绝汇总（fail-closed）: {result.final_reconcile!r}")
    purchase_fees = 0.0
    redeem_fees = 0.0
    purchase_count = 0
    redeem_count = 0
    for conf in result.confirmations or ():
        fee_amount = float(conf.fee.fee_amount)
        if not math.isfinite(fee_amount) or fee_amount < 0:
            raise FundBacktestError(f"确认回执费用非法: {conf.order_id} {fee_amount!r}")
        if conf.side == "purchase":
            purchase_fees += fee_amount
            purchase_count += 1
        elif conf.side == "redeem":
            redeem_fees += fee_amount
            redeem_count += 1
        else:
            raise FundBacktestError(f"未知确认方向: {conf.side!r}")
    total_fees = float(result.total_fees_paid)
    if not math.isfinite(total_fees) or abs(
            purchase_fees + redeem_fees - total_fees) > 1e-6:
        raise FundBacktestError(
            f"费用拆解不一致: purchase+redeem={purchase_fees + redeem_fees:.6f} "
            f"vs total_fees_paid={total_fees:.6f}（fail-closed）")
    initial = float(result.config.initial_cash)
    final_equity = _finite_equity(curve[-1])
    if abs(float(result.final_equity) - final_equity) > 1e-6:
        raise FundBacktestError(
            f"终值不一致: result.final_equity={result.final_equity} "
            f"vs curve[-1]={final_equity}（fail-closed）")
    start_date = curve[0].trade_date
    end_date = curve[-1].trade_date
    calendar_days = (date.fromisoformat(end_date) - date.fromisoformat(start_date)).days
    total_return = final_equity / initial - 1.0
    div_cash = 0.0
    div_reinvest = 0.0
    div_receipts = tuple(getattr(result, "dividend_receipts", ()) or ())
    for receipt in div_receipts:
        gross = float(receipt.gross_cash)
        if not math.isfinite(gross) or gross < 0:
            raise FundBacktestError(f"分红回执金额非法: {receipt.event_id} {gross!r}")
        if receipt.mode == "cash":
            div_cash += gross
        elif receipt.mode == "reinvest":
            div_reinvest += gross
        else:
            raise FundBacktestError(f"未知分红回执方式: {receipt.mode!r}")
    div_total = div_cash + div_reinvest
    if abs(div_total - float(getattr(result, "total_dividend_income", 0.0))) > 1e-6:
        raise FundBacktestError(
            f"分红汇总不一致: receipts={div_total:.6f} vs "
            f"total_dividend_income={getattr(result, 'total_dividend_income', 0.0)}"
            "（fail-closed）")
    annualized_return: float | None = None
    if len(curve) >= 2 and calendar_days >= 1 and final_equity > 0:
        annualized_return = (final_equity / initial) ** (365.0 / calendar_days) - 1.0
    max_dd, peak_date, trough_date = calc_max_drawdown(curve)
    daily = calc_daily_returns(curve)
    annualized_volatility: float | None = None
    sharpe_ratio: float | None = None
    if len(daily) >= 2:
        stdev = statistics.stdev(daily)
        annualized_volatility = stdev * math.sqrt(annual_trading_days)
        if stdev > 0:
            rf_daily = float(risk_free_rate) / annual_trading_days
            sharpe_ratio = (statistics.mean(daily) - rf_daily) / stdev \
                * math.sqrt(annual_trading_days)
    return FundPerformanceSummary(
        start_date=start_date,
        end_date=end_date,
        trading_days_count=len(curve),
        calendar_days=calendar_days,
        initial_cash=initial,
        final_equity=final_equity,
        total_return=total_return,
        annualized_return=annualized_return,
        max_drawdown=max_dd,
        max_drawdown_peak_date=peak_date,
        max_drawdown_trough_date=trough_date,
        annualized_volatility=annualized_volatility,
        sharpe_ratio=sharpe_ratio,
        total_fees_paid=total_fees,
        purchase_fees_paid=purchase_fees,
        redeem_fees_paid=redeem_fees,
        fee_drag_ratio=total_fees / initial,
        purchase_count=purchase_count,
        redeem_count=redeem_count,
        rejected_count=len(result.rejected_orders or ()),
        pending_at_end_count=len(result.pending_orders_at_end or ()),
        all_reconcile_ok=True,
        dividend_cash_income=div_cash,
        dividend_reinvest_income=div_reinvest,
        total_dividend_income=div_total,
        dividend_count=len(div_receipts),
        research_only=True,
        is_formal_advice=False,
    )


def format_summary_dict(summary: FundPerformanceSummary) -> dict[str, Any]:
    """JSON 友好序列化（保留 research_only / is_formal_advice 标记）。"""
    payload = asdict(summary)
    payload["research_only"] = True
    payload["is_formal_advice"] = False
    return payload
