"""独立场外基金回测引擎（3B-10.2 MVP 研究模块，非正式投资建议）。

日净值驱动、未知价（T日净值）确认、逐日对账 fail-closed。
每日顺序：校验净值 -> 到账结算 -> 在途确认（用申请日T净值）-> 新订单 -> 日终对账。
缺净值/NaN/Inf/非正/非法日期一律抛 FundRuleError，禁止前值填充或跳过。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Iterable, Mapping, Sequence

from app.fund_backtest.ledger import FundLedger
from app.fund_backtest.models import (
    DividendEvent, DividendRecord, FundBacktestError, FundRuleError, FundRuleSpec,
    OrderRequest, PendingOrder, TradeConfirmation,
)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) \
        and math.isfinite(float(value))


def _parse_day(value: Any, field_name: str = "date") -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except Exception as exc:
        raise FundRuleError(f"{field_name} 不是合法日期 YYYY-MM-DD: {value!r}") from exc


def validate_trading_days(trading_days: Sequence[str]) -> list[str]:
    """交易日序列必须非空、升序、去重、合法日期（规范化为 YYYY-MM-DD）。"""
    if trading_days is None:
        raise FundRuleError("trading_days 不能为空")
    days = list(trading_days)
    if not days:
        raise FundRuleError("trading_days 不能为空")
    parsed = [_parse_day(d, "trading_days") for d in days]
    normalized = [d.isoformat() for d in parsed]
    if normalized != sorted(set(normalized)):
        raise FundRuleError("trading_days 必须升序且不重复")
    return normalized


def _validate_nav_value(fund_code: str, day: str, value: Any) -> float:
    if not _is_number(value) or float(value) <= 0:
        raise FundRuleError(
            f"{fund_code} 在 {day} 的净值非法（必须为有限正数）: {value!r}")
    return float(value)


def nav_records_to_map(records) -> dict[str, dict[str, float]]:
    """将 (fund_code, NavRecord) 条目（或带 fund_code 的记录）转为净值映射。

    只接受 nav_status=="normal" 且 unit_nav 为有限正数；其余直接抛
    FundRuleError，禁止伪造或填充缺失日。重复 (code, date) 亦拒绝。
    """
    out: dict[str, dict[str, float]] = {}
    for item in records or []:
        if isinstance(item, (tuple, list)) and len(item) == 2:
            code, record = item
        elif hasattr(item, "fund_code"):
            code, record = item.fund_code, item
        else:
            raise FundRuleError(f"无法识别净值记录条目（需 (fund_code, record)）: {item!r}")
        if not isinstance(code, str) or not code:
            raise FundRuleError(f"fund_code 非法: {code!r}")
        status = getattr(record, "nav_status", None)
        if status != "normal":
            raise FundRuleError(f"{code} 净值状态非 normal（{status!r}），拒绝转换")
        day = _parse_day(getattr(record, "nav_date", None), "nav_date").isoformat()
        value = _validate_nav_value(code, day, getattr(record, "unit_nav", None))
        per_fund = out.setdefault(code, {})
        if day in per_fund:
            raise FundRuleError(f"{code} 在 {day} 有重复净值记录")
        per_fund[day] = value
    return out


@dataclass(frozen=True)
class FundBacktestConfig:
    start_date: str
    end_date: str
    initial_cash: float
    allow_end_pending: bool = True
    dividend_mode: str = "cash"

    def __post_init__(self) -> None:
        start = _parse_day(self.start_date, "start_date")
        end = _parse_day(self.end_date, "end_date")
        if start > end:
            raise FundRuleError(f"start_date 不能晚于 end_date: {self.start_date} > {self.end_date}")
        if not _is_number(self.initial_cash) or float(self.initial_cash) <= 0:
            raise FundRuleError(f"initial_cash 必须为正: {self.initial_cash!r}")
        if not isinstance(self.allow_end_pending, bool):
            raise FundRuleError(f"allow_end_pending 必须是 bool: {self.allow_end_pending!r}")
        if self.dividend_mode not in ("cash", "reinvest"):
            raise FundRuleError(
                f"dividend_mode 仅支持 cash/reinvest: {self.dividend_mode!r}")


@dataclass(frozen=True)
class DailyEquityPoint:
    trade_date: str
    available_cash: float
    pending_purchase_cash: float
    pending_redeem_cash: float
    holdings_market_value: float
    total_equity: float
    total_fees_paid: float
    realized_pnl: float
    unrealized_pnl: float
    reconcile_ok: bool


@dataclass
class FundBacktestResult:
    config: FundBacktestConfig
    equity_curve: tuple[DailyEquityPoint, ...]
    confirmations: tuple[TradeConfirmation, ...]
    rejected_orders: tuple[dict[str, Any], ...] = ()
    pending_orders_at_end: tuple[PendingOrder, ...] = ()
    final_reconcile: dict[str, Any] = field(default_factory=dict)
    total_fees_paid: float = 0.0
    final_equity: float = 0.0
    total_return: float = 0.0
    nav_source_note: str = ""
    dividend_receipts: tuple[DividendRecord, ...] = ()
    total_dividend_income: float = 0.0


def build_lump_sum_order(fund_code: str, trade_date: str, amount: float,
                         order_id: str | None = None) -> OrderRequest:
    if not _is_number(amount) or float(amount) <= 0:
        raise FundRuleError(f"amount 必须为正: {amount!r}")
    day = _parse_day(trade_date, "trade_date").isoformat()
    return OrderRequest(order_id=order_id or f"lump-{fund_code}-{day}",
                        fund_code=fund_code, side="purchase",
                        trade_date=day, amount=float(amount))


def build_dca_orders(fund_code: str, trading_days: Sequence[str], amount: float,
                     *, frequency: str = "every_n_days", step: int = 5,
                     start_date: str | None = None,
                     end_date: str | None = None) -> list[OrderRequest]:
    """定投调度（纯函数，只生成订单；仍由引擎统一校验余额/费率/确认）。"""
    if not _is_number(amount) or float(amount) <= 0:
        raise FundRuleError(f"amount 必须为正: {amount!r}")
    if frequency not in ("every_n_days", "monthly_first", "weekly_first"):
        raise FundRuleError(f"不支持的 frequency: {frequency!r}")
    if isinstance(step, bool) or not isinstance(step, int) or step < 1:
        raise FundRuleError(f"step 必须为正整数: {step!r}")
    days = validate_trading_days(trading_days)
    start = _parse_day(start_date, "start_date").isoformat() if start_date else None
    end = _parse_day(end_date, "end_date").isoformat() if end_date else None
    if start and end and start > end:
        raise FundRuleError("start_date 不能晚于 end_date")
    filtered = [d for d in days if (start is None or d >= start)
                and (end is None or d <= end)]
    picked: list[str] = []
    if frequency == "every_n_days":
        picked = [d for i, d in enumerate(filtered) if i % step == 0]
    elif frequency == "monthly_first":
        seen: set[str] = set()
        for d in filtered:
            ym = d[:7]
            if ym not in seen:
                seen.add(ym)
                picked.append(d)
    else:  # weekly_first
        seen = set()
        for d in filtered:
            iso = date.fromisoformat(d).isocalendar()
            key = f"{iso[0]}-W{iso[1]:02d}"
            if key not in seen:
                seen.add(key)
                picked.append(d)
    return [OrderRequest(order_id=f"dca-{fund_code}-{d}-{n}",
                         fund_code=fund_code, side="purchase", trade_date=d,
                         amount=float(amount))
            for n, d in enumerate(picked)]


class FundBacktestEngine:
    """日净值驱动回测引擎（研究沙盒）。"""

    def __init__(self, config: FundBacktestConfig,
                 rules: Mapping[str, FundRuleSpec],
                 trading_days: Sequence[str],
                 nav_by_date: Mapping[str, Mapping[str, float]],
                 *, nav_source_note: str = "",
                 dividends: Iterable[DividendEvent] | None = None) -> None:
        if not isinstance(config, FundBacktestConfig):
            raise FundRuleError(f"config 必须是 FundBacktestConfig: {config!r}")
        self.config = config
        self.trading_days = validate_trading_days(trading_days)
        self._day_index = {d: i for i, d in enumerate(self.trading_days)}
        self._range_days = [d for d in self.trading_days
                            if config.start_date <= d <= config.end_date]
        if not self._range_days:
            raise FundRuleError("回测区间内没有交易日")
        self.rules: dict[str, FundRuleSpec] = {}
        for code, rule in dict(rules or {}).items():
            if not isinstance(rule, FundRuleSpec):
                raise FundRuleError(f"{code} 的规则必须是 FundRuleSpec: {rule!r}")
            if rule.fund_code != code:
                raise FundRuleError(f"规则基金代码不一致: key={code}, spec={rule.fund_code}")
            self.rules[code] = rule
        self.nav_by_date: dict[str, dict[str, float]] = {}
        for code, per_day in dict(nav_by_date or {}).items():
            cleaned: dict[str, float] = {}
            for day, value in dict(per_day or {}).items():
                iso = _parse_day(day, "nav date").isoformat()
                if iso in cleaned:
                    raise FundRuleError(f"{code} 在 {iso} 有重复净值")
                cleaned[iso] = _validate_nav_value(code, iso, value)
            self.nav_by_date[code] = cleaned
        self.nav_source_note = nav_source_note
        self._dividends_by_day: dict[str, list[DividendEvent]] = {}
        for event in sorted(dividends or (), key=lambda e: (
                e.ex_date, e.fund_code, float(e.cash_per_share))):
            if not isinstance(event, DividendEvent):
                raise FundRuleError(f"dividends 必须是 DividendEvent: {event!r}")
            self._dividends_by_day.setdefault(event.ex_date, []).append(event)

    def _require_nav(self, fund_code: str, day: str) -> float:
        per = self.nav_by_date.get(fund_code)
        if per is None or day not in per:
            raise FundRuleError(f"{fund_code} 在 {day} 缺少净值（禁止前值填充）")
        return _validate_nav_value(fund_code, day, per[day])

    def run(self, orders: Iterable[OrderRequest]) -> FundBacktestResult:
        ledger = FundLedger(initial_cash=float(self.config.initial_cash))
        rejected: list[dict[str, Any]] = []
        in_range = set(self._range_days)
        by_trade_day: dict[str, list[OrderRequest]] = {}
        for order in list(orders or []):
            if not isinstance(order, OrderRequest):
                raise FundRuleError(f"orders 必须是 OrderRequest 列表: {order!r}")
            if order.trade_date not in in_range:
                reason = ("non_trading_day" if order.trade_date not in self._day_index
                          else "outside_backtest_range")
                rejected.append({
                    "order_id": order.order_id, "fund_code": order.fund_code,
                    "side": order.side, "trade_date": order.trade_date,
                    "reason": reason})
                continue
            by_trade_day.setdefault(order.trade_date, []).append(order)
        points: list[DailyEquityPoint] = []
        last_reconcile: dict[str, Any] = {}
        for day in self._range_days:
            # a) 当日涉及持仓/新订单基金的当日净值先行校验（缺失即 fail-closed）
            involved: set[str] = {lot.fund_code for lot in ledger.lots
                                  if lot.remaining_shares > 0}
            involved.update(o.fund_code for o in by_trade_day.get(day, []))
            for code in sorted(involved):
                self._require_nav(code, day)
            # b) 到账结算（settle_date == d 且已确认）
            for pending in list(ledger.pending_orders.values()):
                if (pending.side == "redeem" and pending.status == "confirmed"
                        and pending.settle_date == day):
                    ledger.settle_redeem(pending.order_id)
            # c) 在途确认：严格使用申请日 T 的净值
            for pending in list(ledger.pending_orders.values()):
                if pending.confirm_date != day or pending.status != "pending":
                    continue
                rule = self.rules.get(pending.fund_code)
                if rule is None:
                    raise FundRuleError(f"缺少规则: {pending.fund_code}")
                nav_t = self._require_nav(pending.fund_code, pending.trade_date)
                if pending.side == "purchase":
                    ledger.confirm_purchase(pending.order_id, nav_t, rule)
                else:
                    ledger.confirm_redeem(pending.order_id, nav_t, rule)
            # c2) 当日分红：确认之后、当日新单之前（资格含当日确认批次）
            for event in self._dividends_by_day.get(day, []):
                nav_ex = None
                if self.config.dividend_mode == "reinvest" \
                        and event.reinvest_nav is None:
                    nav_ex = self._require_nav(event.fund_code, day)
                ledger.apply_dividend(event, mode=self.config.dividend_mode,
                                      nav_on_ex_date=nav_ex)
            # d) 当日新订单（输入顺序）
            for order in by_trade_day.get(day, []):
                rule = self.rules.get(order.fund_code)
                if rule is None:
                    rejected.append({
                        "order_id": order.order_id, "fund_code": order.fund_code,
                        "side": order.side, "trade_date": order.trade_date,
                        "reason": "unknown_fund_rule"})
                    continue
                idx = self._day_index[day]
                if order.side == "purchase":
                    confirm_idx = idx + rule.purchase_confirm_days
                    settle_idx = None
                else:
                    confirm_idx = idx + rule.redeem_confirm_days
                    settle_idx = idx + rule.redeem_settle_days
                if confirm_idx >= len(self.trading_days) or (
                        settle_idx is not None
                        and settle_idx >= len(self.trading_days)):
                    rejected.append({
                        "order_id": order.order_id, "fund_code": order.fund_code,
                        "side": order.side, "trade_date": order.trade_date,
                        "reason": "confirm_date_outside_calendar"})
                    continue
                try:
                    if order.side == "purchase":
                        ledger.submit_purchase(order, rule,
                                               self.trading_days[confirm_idx])
                    else:
                        ledger.submit_redeem(order, rule,
                                             self.trading_days[confirm_idx],
                                             self.trading_days[settle_idx])
                except FundBacktestError as exc:
                    rejected.append({
                        "order_id": order.order_id, "fund_code": order.fund_code,
                        "side": order.side, "trade_date": order.trade_date,
                        "reason": str(exc), "error_type": type(exc).__name__})
            # e) 日终对账
            today_navs: dict[str, float] = {}
            for lot in ledger.lots:
                if lot.remaining_shares > 0 and lot.fund_code not in today_navs:
                    today_navs[lot.fund_code] = self._require_nav(lot.fund_code, day)
            rec = ledger.reconcile(today_navs)
            if not rec["ok"]:
                raise FundBacktestError(
                    f"{day} 日终对账失败: {rec['errors']}")
            last_reconcile = rec
            points.append(DailyEquityPoint(
                trade_date=day,
                available_cash=ledger.available_cash,
                pending_purchase_cash=ledger.pending_purchase_cash,
                pending_redeem_cash=ledger.pending_redeem_cash,
                holdings_market_value=float(rec["holdings_market_value"]),
                total_equity=float(rec["total_equity"]),
                total_fees_paid=ledger.total_fees_paid,
                realized_pnl=ledger.realized_pnl,
                unrealized_pnl=float(rec["unrealized_pnl"] or 0.0),
                reconcile_ok=True))
        pending_at_end = tuple(ledger.pending_orders.values())
        if pending_at_end and not self.config.allow_end_pending:
            raise FundBacktestError(
                f"回测结束日仍有在途订单 {len(pending_at_end)} 笔且 allow_end_pending=False")
        final_equity = points[-1].total_equity if points else float(self.config.initial_cash)
        return FundBacktestResult(
            config=self.config,
            equity_curve=tuple(points),
            confirmations=tuple(ledger.confirmations),
            rejected_orders=tuple(rejected),
            pending_orders_at_end=pending_at_end,
            final_reconcile=last_reconcile,
            total_fees_paid=ledger.total_fees_paid,
            final_equity=final_equity,
            total_return=final_equity / float(self.config.initial_cash) - 1.0,
            nav_source_note=self.nav_source_note,
            dividend_receipts=tuple(ledger.dividend_receipts),
            total_dividend_income=(ledger.dividend_cash_total
                                   + ledger.dividend_reinvest_total))
