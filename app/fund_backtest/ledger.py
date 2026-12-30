"""场外基金 FIFO 份额账本（3B-10.1 MVP 研究模块，非正式投资建议）。

状态流转：
  申购：available_cash -> pending_purchase_cash（submit）-> ShareLot（confirm）
  赎回：份额预占（submit，lot.remaining 不变）-> pending_redeem_cash（confirm 消耗批次）
        -> available_cash（settle）
重复确认/重复结算/超额提交一律拒绝；total_equity 含未确认赎回的预占份额
市值与在途现金，保证对账守恒。
"""
from __future__ import annotations

import math
from datetime import date
from typing import Any

from app.fund_backtest.fees import calc_holding_days, resolve_purchase_fee, resolve_redeem_fee
from app.fund_backtest.holding import holding_period_state, summarize_redeemable
from app.fund_backtest.models import (
    DividendEvent, DividendRecord, FeeBreakdown, FundBacktestError, FundRuleError,
    FundRuleSpec, InsufficientBalanceError, InsufficientSharesError, OrderRequest,
    PendingOrder, ShareLot, TradeConfirmation, closed_period_full_held,
    ensure_open_period_for_trade,
)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) \
        and math.isfinite(float(value))


def _parse_date(value: Any, field_name: str) -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except Exception as exc:
        raise FundRuleError(f"{field_name} 不是合法日期: {value!r}") from exc


class FundLedger:
    """独立现金与 FIFO 份额账本（纯内存，无数据库依赖）。"""

    def __init__(self, initial_cash: float) -> None:
        if not _is_number(initial_cash) or float(initial_cash) < 0:
            raise FundBacktestError(f"initial_cash 非法: {initial_cash!r}")
        self.initial_cash = float(initial_cash)
        self.available_cash = float(initial_cash)
        self.pending_purchase_cash = 0.0
        self.pending_redeem_cash = 0.0
        self.total_fees_paid = 0.0
        self.realized_pnl = 0.0
        self.realized_cash_flow = 0.0
        self.lots: list[ShareLot] = []
        self.pending_orders: dict[str, PendingOrder] = {}
        self.confirmations: list[TradeConfirmation] = []
        self._lot_net_cost: dict[str, float] = {}
        self._lot_consumed: dict[str, float] = {}
        self.dividend_cash_total = 0.0
        self.dividend_reinvest_total = 0.0
        self.dividend_receipts: list[DividendRecord] = []
        self._dividend_keys: set[tuple[str, str, float]] = set()

    # ---------- helpers ----------
    def _sorted_lots(self) -> list[ShareLot]:
        return sorted(self.lots, key=lambda lot: (lot.confirm_date, lot.lot_id))

    def _check_rule(self, order: OrderRequest, rule: FundRuleSpec) -> None:
        if not isinstance(rule, FundRuleSpec):
            raise FundRuleError(f"rule 必须是 FundRuleSpec: {rule!r}")
        if order.fund_code != rule.fund_code:
            raise FundRuleError(
                f"订单基金 {order.fund_code} 与规则基金 {rule.fund_code} 不一致")

    def _reserved_by_lot(self) -> dict[str, float]:
        reserved: dict[str, float] = {}
        for pending in self.pending_orders.values():
            if pending.status != "pending":
                continue
            for item in pending.reserved_lots:
                reserved[item["lot_id"]] = reserved.get(item["lot_id"], 0.0) \
                    + float(item["shares"])
        return reserved

    def available_shares(self, fund_code: str) -> float:
        reserved = self._reserved_by_lot()
        total = 0.0
        for lot in self._sorted_lots():
            if lot.fund_code == fund_code:
                total += max(0.0, lot.remaining_shares - reserved.get(lot.lot_id, 0.0))
        return total

    def total_shares(self, fund_code: str | None = None) -> float:
        return sum(lot.remaining_shares for lot in self.lots
                   if fund_code is None or lot.fund_code == fund_code)

    def redeemable_shares(self, fund_code: str, trade_date: Any,
                          rule: FundRuleSpec) -> float:
        """指定申请日可赎回份额（排除在途预占与持有期锁定份额）。"""
        return summarize_redeemable(
            self.lots, self._reserved_by_lot(), fund_code, trade_date, rule
        )["redeemable"]

    def locked_shares(self, fund_code: str, trade_date: Any,
                      rule: FundRuleSpec) -> float:
        """指定申请日因持有期锁定而不可赎回的份额。"""
        return summarize_redeemable(
            self.lots, self._reserved_by_lot(), fund_code, trade_date, rule
        )["locked"]

    # ---------- purchase ----------
    def submit_purchase(self, order: OrderRequest, rule: FundRuleSpec,
                        confirm_date: str) -> PendingOrder:
        self._check_rule(order, rule)
        if order.side != "purchase":
            raise FundBacktestError(f"submit_purchase 只接受 purchase: {order.side!r}")
        ensure_open_period_for_trade(rule.open_closed_periods, order.trade_date, "申购")
        if order.order_id in self.pending_orders:
            raise FundBacktestError(f"订单已在途，禁止重复提交: {order.order_id}")
        if order.amount is None or not _is_number(order.amount) \
                or float(order.amount) <= 0:
            raise FundBacktestError(f"申购金额必须为正: {order.amount!r}")
        if float(order.amount) < float(rule.min_purchase_amount):
            raise FundBacktestError(
                f"申购金额 {order.amount} 低于最小值 {rule.min_purchase_amount}")
        if float(order.amount) > self.available_cash + 1e-9:
            raise InsufficientBalanceError(
                f"可用现金不足: 需要 {order.amount}, 可用 {self.available_cash}")
        confirm_day = _parse_date(confirm_date, "confirm_date")
        if confirm_day < _parse_date(order.trade_date, "trade_date"):
            raise FundBacktestError("confirm_date 不能早于 trade_date")
        amount = float(order.amount)
        self.available_cash -= amount
        self.pending_purchase_cash += amount
        pending = PendingOrder(
            order_id=order.order_id, fund_code=order.fund_code, side="purchase",
            trade_date=order.trade_date, confirm_date=str(confirm_date)[:10],
            settle_date=None, requested_amount=amount)
        self.pending_orders[order.order_id] = pending
        return pending

    def confirm_purchase(self, order_id: str, nav_on_trade_date,
                         rule: FundRuleSpec) -> TradeConfirmation:
        pending = self.pending_orders.get(order_id)
        if pending is None or pending.side != "purchase" \
                or pending.status != "pending":
            raise FundBacktestError(f"申购订单不存在或已确认，禁止重复确认: {order_id}")
        if pending.fund_code != rule.fund_code:
            raise FundRuleError("确认规则基金与订单不一致")
        if not _is_number(nav_on_trade_date) or float(nav_on_trade_date) <= 0:
            raise FundRuleError(f"确认净值必须为正（T日未知价）: {nav_on_trade_date!r}")
        gross = float(pending.requested_amount or 0.0)
        breakdown = resolve_purchase_fee(gross, rule, nav=float(nav_on_trade_date))
        self.pending_purchase_cash -= gross
        if self.pending_purchase_cash < -1e-9:
            raise FundBacktestError("在途申购现金出现负数（账本损坏）")
        self.pending_purchase_cash = max(0.0, self.pending_purchase_cash)
        lot_id = f"{order_id}:lot"
        lot = ShareLot(
            lot_id=lot_id, fund_code=pending.fund_code,
            trade_date=pending.trade_date, confirm_date=pending.confirm_date,
            initial_shares=breakdown.shares, remaining_shares=breakdown.shares,
            confirm_nav=float(nav_on_trade_date), cost_cash=gross)
        self.lots.append(lot)
        self.lots = self._sorted_lots()
        self._lot_net_cost[lot_id] = breakdown.net_amount
        self._lot_consumed.setdefault(lot_id, 0.0)
        self.total_fees_paid += breakdown.fee_amount
        del self.pending_orders[order_id]
        conf = TradeConfirmation(
            order_id=order_id, fund_code=pending.fund_code, side="purchase",
            trade_date=pending.trade_date, confirm_date=pending.confirm_date,
            settle_date=None, nav_used=float(nav_on_trade_date), fee=breakdown,
            shares=breakdown.shares, cash_delta=-gross)
        self.confirmations.append(conf)
        return conf

    # ---------- redeem ----------
    def submit_redeem(self, order: OrderRequest, rule: FundRuleSpec,
                      confirm_date: str, settle_date: str) -> PendingOrder:
        self._check_rule(order, rule)
        if order.side != "redeem":
            raise FundBacktestError(f"submit_redeem 只接受 redeem: {order.side!r}")
        ensure_open_period_for_trade(rule.open_closed_periods, order.trade_date, "赎回")
        if order.order_id in self.pending_orders:
            raise FundBacktestError(f"订单已在途，禁止重复提交: {order.order_id}")
        if order.shares is None or not _is_number(order.shares) \
                or float(order.shares) <= 0:
            raise FundBacktestError(f"赎回份额必须为正: {order.shares!r}")
        if float(order.shares) < float(rule.min_redeem_shares):
            raise FundBacktestError(
                f"赎回份额 {order.shares} 低于最小值 {rule.min_redeem_shares}")
        confirm_day = _parse_date(confirm_date, "confirm_date")
        settle_day = _parse_date(settle_date, "settle_date")
        if confirm_day < _parse_date(order.trade_date, "trade_date"):
            raise FundBacktestError("confirm_date 不能早于 trade_date")
        if settle_day < confirm_day:
            raise FundBacktestError("settle_date 不能早于 confirm_date")
        need = float(order.shares)
        reserved = self._reserved_by_lot()
        available = self.available_shares(order.fund_code)
        if need > available + 1e-9:
            raise InsufficientSharesError(
                f"可用份额不足: 需要 {need}, 可用 {available}")
        summary = summarize_redeemable(
            self.lots, reserved, order.fund_code, order.trade_date, rule)
        if need > float(summary["redeemable"]) + 1e-9:
            raise InsufficientSharesError(
                f"可用份额不足（持有期锁定）: 需要 {need}, "
                f"可赎回 {float(summary['redeemable'])}, "
                f"锁定 {float(summary['locked'])}, "
                f"下一开放日 {summary['next_open_date']}")
        allocations: list[dict[str, Any]] = []
        remaining_need = need
        for lot in self._sorted_lots():
            if remaining_need <= 1e-12:
                break
            if lot.fund_code != order.fund_code:
                continue
            free = lot.remaining_shares - reserved.get(lot.lot_id, 0.0)
            if free <= 1e-12:
                continue
            state = holding_period_state(lot, order.trade_date, rule)
            if state["locked"]:
                continue
            take = min(free, remaining_need)
            allocations.append({"lot_id": lot.lot_id, "shares": take})
            remaining_need -= take
        if remaining_need > 1e-9:
            raise InsufficientSharesError(
                f"可用份额不足（持有期锁定）: 需要 {need}, 剩余未分配 {remaining_need}")
        pending = PendingOrder(
            order_id=order.order_id, fund_code=order.fund_code, side="redeem",
            trade_date=order.trade_date, confirm_date=str(confirm_date)[:10],
            settle_date=str(settle_date)[:10], requested_shares=need,
            reserved_lots=allocations)
        self.pending_orders[order.order_id] = pending
        return pending

    def confirm_redeem(self, order_id: str, nav_on_trade_date,
                       rule: FundRuleSpec) -> TradeConfirmation:
        pending = self.pending_orders.get(order_id)
        if pending is None or pending.side != "redeem":
            raise FundBacktestError(f"赎回订单不存在: {order_id}")
        if pending.status != "pending":
            raise FundBacktestError(f"赎回订单已确认，禁止重复确认: {order_id}")
        if pending.fund_code != rule.fund_code:
            raise FundRuleError("确认规则基金与订单不一致")
        if not _is_number(nav_on_trade_date) or float(nav_on_trade_date) <= 0:
            raise FundRuleError(f"确认净值必须为正（T日未知价）: {nav_on_trade_date!r}")
        nav = float(nav_on_trade_date)
        lots_by_id = {lot.lot_id: lot for lot in self.lots}
        consumptions: list[dict[str, Any]] = []
        total_gross = total_fee = total_net = 0.0
        for item in pending.reserved_lots:
            lot = lots_by_id.get(item["lot_id"])
            if lot is None:
                raise FundBacktestError(f"预占批次不存在: {item['lot_id']}")
            shares = float(item["shares"])
            holding = calc_holding_days(lot.confirm_date, pending.confirm_date)
            basis = getattr(rule, "redeem_fee_basis", "holding_days")
            full_closed = None
            if basis == "closed_period":
                full_closed = closed_period_full_held(
                    rule.open_closed_periods, lot.trade_date, pending.trade_date)
            bd = resolve_redeem_fee(holding, shares, nav, rule,
                                    full_closed_period=full_closed)
            remaining_before = lot.remaining_shares
            net_cost_before = self._lot_net_cost.get(lot.lot_id, 0.0)
            cost_consumed = (net_cost_before * (shares / remaining_before)
                             if remaining_before > 0 else 0.0)
            lot.remaining_shares -= shares
            self._lot_net_cost[lot.lot_id] = net_cost_before - cost_consumed
            self._lot_consumed[lot.lot_id] = \
                self._lot_consumed.get(lot.lot_id, 0.0) + shares
            # realized 为毛口径（未扣赎回费）；赎回费经 total_fees_paid 单独扣除，
            # 与守恒式 initial + realized + unrealized - total_fees 一致。
            self.realized_pnl += bd.gross_amount - cost_consumed
            consumption = {
                "lot_id": lot.lot_id, "shares": shares,
                "holding_days": holding, "fee_rate": bd.fee_rate,
                "gross_amount": bd.gross_amount, "fee_amount": bd.fee_amount,
                "net_amount": bd.net_amount, "cost_basis_net": cost_consumed,
            }
            if full_closed is not None:
                consumption["closed_period_full"] = full_closed
            consumptions.append(consumption)
            total_gross += bd.gross_amount
            total_fee += bd.fee_amount
            total_net += bd.net_amount
        aggregate = FeeBreakdown(
            gross_amount=total_gross,
            fee_rate=(total_fee / total_gross if total_gross > 0 else 0.0),
            discount=1.0,
            effective_rate=(total_fee / total_gross if total_gross > 0 else 0.0),
            fee_amount=total_fee, net_amount=total_net,
            shares=float(pending.requested_shares or 0.0), matched_tier=None)
        self.pending_redeem_cash += total_net
        self.total_fees_paid += total_fee
        self.realized_cash_flow += total_net
        pending.status = "confirmed"
        pending.confirmed_net_amount = total_net
        conf = TradeConfirmation(
            order_id=order_id, fund_code=pending.fund_code, side="redeem",
            trade_date=pending.trade_date, confirm_date=pending.confirm_date,
            settle_date=pending.settle_date, nav_used=nav, fee=aggregate,
            shares=float(pending.requested_shares or 0.0), cash_delta=total_net,
            lot_consumptions=tuple(consumptions))
        self.confirmations.append(conf)
        return conf

    def settle_redeem(self, order_id: str) -> float:
        pending = self.pending_orders.get(order_id)
        if pending is None or pending.side != "redeem" \
                or pending.status != "confirmed":
            raise FundBacktestError(
                f"赎回订单不存在/未确认/已结算，禁止重复结算: {order_id}")
        amount = float(pending.confirmed_net_amount or 0.0)
        self.pending_redeem_cash -= amount
        if self.pending_redeem_cash < -1e-9:
            raise FundBacktestError("在途赎回现金出现负数（账本损坏）")
        self.pending_redeem_cash = max(0.0, self.pending_redeem_cash)
        self.available_cash += amount
        del self.pending_orders[order_id]
        return amount

    # ---------- dividends ----------
    def apply_dividend(self, event: DividendEvent, *, mode: str = "cash",
                       nav_on_ex_date: float | None = None) -> DividendRecord:
        """应用一笔分红：现金入可用现金，或红利再投生成新份额批次。

        资格份额 = 确认日 <= 除息日且剩余份额 > 0 的批次之和（在途未确认不享）。
        现金口径：available_cash += gross 并累计 dividend_cash_total（即时到账，
        无应收科目）。红利再投免申购费生成新批次（等额成本进入持仓成本，
        市值增加 gross），两种方式的分红金额均计入守恒式 dividend_income 项。
        """
        if not isinstance(event, DividendEvent):
            raise FundRuleError(f"event 必须是 DividendEvent: {event!r}")
        if mode not in ("cash", "reinvest"):
            raise FundRuleError(f"dividend mode 仅支持 cash/reinvest: {mode!r}")
        key = (event.fund_code, event.ex_date, float(event.cash_per_share))
        if key in self._dividend_keys:
            raise FundBacktestError(f"分红事件重复应用，已拒绝: {key}")
        nav_used: float | None = None
        if mode == "reinvest":
            nav_used = event.reinvest_nav if event.reinvest_nav is not None \
                else nav_on_ex_date
            if nav_used is None or not _is_number(nav_used) or float(nav_used) <= 0:
                raise FundRuleError(
                    "红利再投缺少合法净值（reinvest_nav 与除息日净值均不可用），"
                    "fail-closed")
            nav_used = float(nav_used)
        eligible = sum(
            lot.remaining_shares for lot in self.lots
            if lot.fund_code == event.fund_code
            and lot.confirm_date <= event.ex_date
            and lot.remaining_shares > 0)
        gross = eligible * float(event.cash_per_share)
        event_id = f"{event.fund_code}|{event.ex_date}|{float(event.cash_per_share):.10g}"
        new_shares = 0.0
        lot_id: str | None = None
        if mode == "cash":
            if gross > 0:
                self.available_cash += gross
                self.dividend_cash_total += gross
        else:
            if gross > 0:
                new_shares = gross / nav_used  # type: ignore[operator]
                lot_id = f"div:{event_id}"
                lot = ShareLot(
                    lot_id=lot_id, fund_code=event.fund_code,
                    trade_date=event.ex_date, confirm_date=event.ex_date,
                    initial_shares=new_shares, remaining_shares=new_shares,
                    confirm_nav=nav_used, cost_cash=gross)  # type: ignore[arg-type]
                self.lots.append(lot)
                self.lots = self._sorted_lots()
                self._lot_net_cost[lot_id] = gross
                self._lot_consumed.setdefault(lot_id, 0.0)
                self.dividend_reinvest_total += gross
        receipt = DividendRecord(
            event_id=event_id, fund_code=event.fund_code, ex_date=event.ex_date,
            pay_date=event.pay_date, mode=mode, eligible_shares=eligible,
            cash_per_share=float(event.cash_per_share), gross_cash=gross,
            reinvest_nav=nav_used, new_shares=new_shares, lot_id=lot_id)
        self._dividend_keys.add(key)
        self.dividend_receipts.append(receipt)
        return receipt

    # ---------- valuation / reconcile ----------
    def holdings_market_value(self, nav_by_fund: dict[str, float]) -> float:
        total = 0.0
        for lot in self.lots:
            if lot.remaining_shares <= 0:
                continue
            if lot.fund_code not in nav_by_fund:
                raise FundBacktestError(
                    f"缺少净值估值，无法计算 {lot.fund_code} 持仓市值")
            nav = nav_by_fund[lot.fund_code]
            if not _is_number(nav) or float(nav) <= 0:
                raise FundRuleError(f"估值净值必须为正: {nav!r}")
            total += lot.remaining_shares * float(nav)
        return total

    def total_equity(self, nav_by_fund: dict[str, float]) -> float:
        return (self.available_cash + self.pending_purchase_cash
                + self.pending_redeem_cash
                + self.holdings_market_value(nav_by_fund))

    def reconcile(self, nav_by_fund: dict[str, float]) -> dict[str, Any]:
        errors: list[str] = []
        if self.available_cash < -1e-9:
            errors.append(f"available_cash 为负: {self.available_cash}")
        if self.pending_purchase_cash < -1e-9:
            errors.append(f"pending_purchase_cash 为负: {self.pending_purchase_cash}")
        if self.pending_redeem_cash < -1e-9:
            errors.append(f"pending_redeem_cash 为负: {self.pending_redeem_cash}")
        if self.dividend_cash_total < -1e-9 or self.dividend_reinvest_total < -1e-9:
            errors.append("分红累计金额出现负数（账本损坏）")
        reserved = self._reserved_by_lot()
        for lot in self.lots:
            if lot.remaining_shares < -1e-9:
                errors.append(f"{lot.lot_id} 剩余份额为负: {lot.remaining_shares}")
            consumed = self._lot_consumed.get(lot.lot_id, 0.0)
            if abs(lot.remaining_shares + consumed - lot.initial_shares) > 1e-6:
                errors.append(
                    f"{lot.lot_id} 份额不一致: remaining+consumed="
                    f"{lot.remaining_shares + consumed} vs initial={lot.initial_shares}")
            if reserved.get(lot.lot_id, 0.0) > lot.remaining_shares + 1e-9:
                errors.append(f"{lot.lot_id} 预占份额超过剩余份额")
        expected_pending_purchase = sum(
            float(p.requested_amount or 0.0) for p in self.pending_orders.values()
            if p.side == "purchase" and p.status == "pending")
        if abs(expected_pending_purchase - self.pending_purchase_cash) > 1e-6:
            errors.append("pending_purchase_cash 与在途申购订单合计不一致")
        expected_pending_redeem = sum(
            float(p.confirmed_net_amount or 0.0)
            for p in self.pending_orders.values()
            if p.side == "redeem" and p.status == "confirmed")
        if abs(expected_pending_redeem - self.pending_redeem_cash) > 1e-6:
            errors.append("pending_redeem_cash 与已确认未到账赎回合计不一致")
        equity = None
        unrealized = None
        holdings_mv = 0.0
        try:
            holdings_mv = self.holdings_market_value(nav_by_fund)
            equity = (self.available_cash + self.pending_purchase_cash
                      + self.pending_redeem_cash + holdings_mv)
        except (FundBacktestError, FundRuleError) as exc:
            errors.append(str(exc))
        holdings_cost_net = sum(self._lot_net_cost.values())
        if equity is not None:
            unrealized = holdings_mv - holdings_cost_net
            # 现金分红经可用现金、再投经新增份额市值进入权益，两者均计入分红收入项；
            # 再投批次等额成本使 unrealized 在除息日不变，收入项如实增加 gross。
            expected = (self.initial_cash + self.realized_pnl + unrealized
                        + self.dividend_cash_total + self.dividend_reinvest_total
                        - self.total_fees_paid)
            if abs(equity - expected) > 1e-6:
                errors.append(
                    f"权益守恒不一致: equity={equity:.6f} vs expected={expected:.6f}")
        else:
            expected = None
        return {
            "ok": not errors,
            "errors": errors,
            "total_equity": equity,
            "expected_equity": expected,
            "realized_pnl": self.realized_pnl,
            "unrealized_pnl": unrealized,
            "total_fees_paid": self.total_fees_paid,
            "available_cash": self.available_cash,
            "pending_purchase_cash": self.pending_purchase_cash,
            "pending_redeem_cash": self.pending_redeem_cash,
            "holdings_market_value": holdings_mv,
            "holdings_cost_net": holdings_cost_net,
            "dividend_cash_total": self.dividend_cash_total,
            "dividend_reinvest_total": self.dividend_reinvest_total,
            "dividend_income": (self.dividend_cash_total
                                + self.dividend_reinvest_total),
        }
