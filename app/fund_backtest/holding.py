"""阶段 3B-16：持有期锁定 / 滚动持有基金规则（研究沙盒，非正式投资建议）。

纯内存规则与批次状态计算，不依赖数据库：
- none：无持有期限制；
- lock：每笔份额自确认日起锁定 N 个自然日，解锁后任意交易日可申请赎回；
- rolling：每笔份额以确认日为锚点，每 N 个自然日为一个滚动持有期，
  仅周期到期日可申请赎回；未赎回则自动滚入下一周期。

赎回资格按赎回申请日（order.trade_date）判断；实际赎回费仍按既有
自然日持有天数（确认日到赎回确认日）匹配费率档位。
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Iterable, Mapping

from app.fund_backtest.models import FundRuleError, FundRuleSpec, ShareLot

VALID_HOLDING_PERIOD_MODES = ("none", "lock", "rolling")
HOLDING_PERIOD_HINT_KEYWORDS = ("持有期", "滚动持有", "最短持有")


def normalize_holding_period(mode: Any, days: Any) -> tuple[str, int]:
    """校验持有期模式与自然日天数，返回规范化 (mode, days)；非法即 fail-closed。"""
    if mode not in VALID_HOLDING_PERIOD_MODES:
        raise FundRuleError(
            f"holding_period_mode 仅支持 {VALID_HOLDING_PERIOD_MODES}: {mode!r}")
    if isinstance(days, bool) or not isinstance(days, int) or days < 0:
        raise FundRuleError(f"holding_period_days 必须是非负整数: {days!r}")
    if mode == "none" and days != 0:
        raise FundRuleError(
            f"holding_period_mode=none 时 holding_period_days 必须为 0: {days!r}")
    if mode in ("lock", "rolling") and days <= 0:
        raise FundRuleError(
            f"holding_period_mode={mode} 时 holding_period_days 必须为正整数: {days!r}")
    return str(mode), int(days)


def detect_holding_period_hint(*names: Any) -> bool:
    """按基金名称识别持有期/滚动持有特征（仅提示/守卫，不推断天数）。"""
    text = " ".join(str(n) for n in names if isinstance(n, str) and n.strip())
    if not text:
        return False
    return any(keyword in text for keyword in HOLDING_PERIOD_HINT_KEYWORDS)


def _parse_day(value: Any, field_name: str) -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except Exception as exc:
        raise FundRuleError(f"{field_name} 不是合法日期 YYYY-MM-DD: {value!r}") from exc


def holding_period_state(lot: ShareLot, trade_date: Any,
                         rule: FundRuleSpec) -> dict[str, Any]:
    """计算单个份额批次在赎回申请日的持有期状态（fail-closed）。"""
    if not isinstance(lot, ShareLot):
        raise FundRuleError(f"lot 必须是 ShareLot: {lot!r}")
    if not isinstance(rule, FundRuleSpec):
        raise FundRuleError(f"rule 必须是 FundRuleSpec: {rule!r}")
    mode, days = normalize_holding_period(rule.holding_period_mode,
                                          rule.holding_period_days)
    trade = _parse_day(trade_date, "trade_date")
    confirm = _parse_day(lot.confirm_date, "confirm_date")
    if trade < confirm:
        raise FundRuleError(
            f"trade_date {trade.isoformat()} 早于份额确认日 {confirm.isoformat()}")
    holding_days = (trade - confirm).days
    if mode == "none":
        return {
            "mode": mode, "days": 0, "holding_days": holding_days,
            "locked": False, "unlock_date": None, "next_open_date": None,
        }
    if mode == "lock":
        unlock = confirm + timedelta(days=days)
        locked = trade < unlock
        return {
            "mode": mode, "days": days, "holding_days": holding_days,
            "locked": locked, "unlock_date": unlock.isoformat(),
            "next_open_date": unlock.isoformat() if locked else None,
        }
    # rolling：仅确认日起每 N 个自然日的到期日可赎回
    if holding_days < days:
        next_open = confirm + timedelta(days=days)
        locked = True
    elif holding_days % days == 0:
        next_open = trade
        locked = False
    else:
        cycles = holding_days // days + 1
        next_open = confirm + timedelta(days=cycles * days)
        locked = True
    return {
        "mode": mode, "days": days, "holding_days": holding_days,
        "locked": locked, "unlock_date": next_open.isoformat(),
        "next_open_date": next_open.isoformat(),
    }


def summarize_redeemable(
    lots: Iterable[ShareLot],
    reserved_by_lot: Mapping[str, float],
    fund_code: str,
    trade_date: Any,
    rule: FundRuleSpec,
) -> dict[str, Any]:
    """汇总指定基金在赎回申请日的可赎回/锁定份额（排除在途预占）。"""
    total_free = 0.0
    redeemable = 0.0
    locked = 0.0
    locked_lots: list[dict[str, Any]] = []
    next_open_dates: list[str] = []
    ordered = sorted(lots, key=lambda lot: (lot.confirm_date, lot.lot_id))
    for lot in ordered:
        if lot.fund_code != fund_code:
            continue
        reserved = float(reserved_by_lot.get(lot.lot_id, 0.0))
        free = max(0.0, float(lot.remaining_shares) - reserved)
        if free <= 1e-12:
            continue
        total_free += free
        state = holding_period_state(lot, trade_date, rule)
        if state["locked"]:
            locked += free
            locked_lots.append({
                "lot_id": lot.lot_id, "free_shares": free,
                "confirm_date": lot.confirm_date,
                "holding_days": state["holding_days"],
                "next_open_date": state["next_open_date"],
            })
            if state["next_open_date"]:
                next_open_dates.append(state["next_open_date"])
        else:
            redeemable += free
    return {
        "fund_code": fund_code,
        "trade_date": _parse_day(trade_date, "trade_date").isoformat(),
        "mode": rule.holding_period_mode,
        "days": rule.holding_period_days,
        "total_free": total_free,
        "redeemable": redeemable,
        "locked": locked,
        "locked_lots": locked_lots,
        "next_open_date": min(next_open_dates) if next_open_dates else None,
    }
