"""阶段 3B-9.16：基金净值写入前的统一质量校验（纯函数）。

规则：
- unit_nav 非空时必须为有限正数；acc_nav 可缺失(NULL)，存在时必须为有限正数；
  两者分别校验，不得互相替代。
- money_yield 的 per_10k_yield 必须为有限数值；seven_day_annual 可缺失(NULL)，
  存在时必须为有限数值。
- daily_return 存在时必须为有限数值；负收益率是正常市场数据，不拒绝。
- nav_date 必须通过严格日历校验，且不得晚于 Asia/Shanghai 的今天、
  不得早于 MIN_NAV_DATE；原始非法字符串不做截取猜测。
- 同一日期同字段重复且值相同 → 幂等折叠为一条；值冲突 → 显式拒绝，
  不采用“最后一条覆盖”。
"""
from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import date, datetime
from typing import Any

from app.fund.models import NavRecord
from app.fund.normalize import MIN_NAV_DATE, SHANGHAI_TZ, to_float, to_iso_date


class NavPayloadError(ValueError):
    """净值响应结构不可解析（区别于已解析但质量不合格的 rejected）。"""


def validate_nav_date(value: Any, *, today: date | None = None) -> tuple[str | None, str | None]:
    """返回 (YYYY-MM-DD, None) 或 (None, 原因码)。"""
    d = to_iso_date(value)
    if not isinstance(d, str) or len(d) != 10:
        return None, "invalid_date"
    try:
        day = date.fromisoformat(d)
    except ValueError:
        return None, "invalid_date"
    cutoff = today or datetime.now(SHANGHAI_TZ).date()
    if day > cutoff:
        return None, "future_date"
    if day < MIN_NAV_DATE:
        return None, "date_before_minimum"
    return d, None


def _date_reason(label: str, index: int, raw: Any, code: str) -> str:
    if code == "future_date":
        return f"{label}第 {index} 行日期为未来日期: {raw!r}"
    if code == "date_before_minimum":
        return f"{label}第 {index} 行日期过早(早于 {MIN_NAV_DATE.isoformat()}): {raw!r}"
    return f"{label}第 {index} 行日期非法: {raw!r}"


def _is_missing_primary(raw: Any) -> bool:
    if raw is None:
        return True
    if isinstance(raw, str) and not raw.strip():
        return True
    return False


def _finite_number(raw: Any) -> float | None:
    """只接受有限数值；不把 NaN/±Infinity 当作有效值。"""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    v = to_float(raw)
    if v is None or not math.isfinite(v):
        return None
    return v


def parse_nav_payload(nav_rows, *, money: bool, source: str, ingested_at: str,
                      missing_primary_as_reject: bool = True,
                      today: date | None = None) -> tuple[list[NavRecord], list[str]]:
    """把原始行解析成 NavRecord；结构错误抛 NavPayloadError，质量问题进 rejects。

    missing_primary_as_reject=False 用于首次导入：缺失必填主值只跳过该行
    （不写、不填 0），不算质量拒绝；非有限值/非正数/非法日期仍需拒绝。
    """
    rejects: list[str] = []
    if money:
        if not isinstance(nav_rows, (list, tuple)):
            raise NavPayloadError("货币基金响应不是记录列表")
        money_map: dict[str, tuple[float, float | None]] = {}
        for i, r in enumerate(nav_rows):
            if not isinstance(r, Mapping):
                raise NavPayloadError(f"第 {i} 行不是对象")
            if "nav_date" not in r:
                raise NavPayloadError(f"第 {i} 行缺少 nav_date")
            raw_d = r.get("nav_date")
            d, date_code = validate_nav_date(raw_d, today=today)
            if date_code:
                rejects.append(_date_reason("货币基金", i, raw_d, date_code))
                continue
            raw_p = r.get("per_10k_yield")
            p = _finite_number(raw_p)
            if p is None:
                if _is_missing_primary(raw_p) and not missing_primary_as_reject:
                    continue
                rejects.append(f"{d}: per_10k_yield 缺失或非有限数值({raw_p!r})")
                continue
            raw_s = r.get("seven_day_annual")
            if raw_s is None:
                seven = None
            else:
                seven = _finite_number(raw_s)
                if seven is None:
                    rejects.append(f"{d}: seven_day_annual 非有限数值({raw_s!r})")
                    continue
            value = (p, seven)
            if d in money_map and money_map[d] != value:
                rejects.append(f"{d}: 同日重复且值冲突")
                continue
            money_map[d] = value
        recs = [
            NavRecord(nav_date=d, nav_kind="money_yield",
                      per_10k_yield=money_map[d][0],
                      seven_day_annual=money_map[d][1],
                      source=source, ingested_at=ingested_at)
            for d in sorted(money_map)
        ]
        return recs, rejects

    if not isinstance(nav_rows, Mapping):
        raise NavPayloadError("净值响应结构不是映射")
    unit_rows = nav_rows.get("unit") or []
    acc_rows = nav_rows.get("acc") or []
    if not isinstance(unit_rows, (list, tuple)) or not isinstance(acc_rows, (list, tuple)):
        raise NavPayloadError("单位净值/累计净值响应不是记录列表")

    unit_map: dict[str, float] = {}
    for i, r in enumerate(unit_rows):
        if not isinstance(r, Mapping):
            raise NavPayloadError(f"单位净值第 {i} 行不是对象")
        if "nav_date" not in r:
            raise NavPayloadError(f"单位净值第 {i} 行缺少 nav_date")
        raw_d = r.get("nav_date")
        d, date_code = validate_nav_date(raw_d, today=today)
        if date_code:
            rejects.append(_date_reason("单位净值", i, raw_d, date_code))
            continue
        raw = r.get("unit_nav")
        v = _finite_number(raw)
        if v is None:
            if _is_missing_primary(raw) and not missing_primary_as_reject:
                continue
            rejects.append(f"{d}: unit_nav 缺失或非有限正数({raw!r})")
            continue
        if v <= 0:
            rejects.append(f"{d}: unit_nav 非正数({raw!r})")
            continue
        if d in unit_map and unit_map[d] != v:
            rejects.append(f"{d}: unit_nav 同日重复且值冲突")
            continue
        unit_map[d] = v

    acc_map: dict[str, float] = {}
    for i, r in enumerate(acc_rows):
        if not isinstance(r, Mapping):
            raise NavPayloadError(f"累计净值第 {i} 行不是对象")
        if "nav_date" not in r:
            raise NavPayloadError(f"累计净值第 {i} 行缺少 nav_date")
        raw_d = r.get("nav_date")
        d, date_code = validate_nav_date(raw_d, today=today)
        if date_code:
            rejects.append(_date_reason("累计净值", i, raw_d, date_code))
            continue
        raw = r.get("acc_nav")
        if _is_missing_primary(raw):
            continue
        v = _finite_number(raw)
        if v is None:
            rejects.append(f"{d}: acc_nav 非有限正数({raw!r})")
            continue
        if v <= 0:
            rejects.append(f"{d}: acc_nav 非正数({raw!r})")
            continue
        if d in acc_map and acc_map[d] != v:
            rejects.append(f"{d}: acc_nav 同日重复且值冲突")
            continue
        acc_map[d] = v

    recs = [
        NavRecord(nav_date=d, nav_kind="net_value",
                  unit_nav=unit_map[d], acc_nav=acc_map.get(d),
                  source=source, ingested_at=ingested_at)
        for d in sorted(unit_map)
    ]
    return recs, rejects


def _number_problem(value: Any) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "invalid_number"
    if not math.isfinite(float(value)):
        return "nonfinite_value"
    return None


def nav_record_problems(rec: NavRecord, *, today: date | None = None) -> list[tuple[str, str]]:
    """仓储写入前的字段级校验，返回 [(field, reason_code), ...]。"""
    problems: list[tuple[str, str]] = []
    d, date_code = validate_nav_date(rec.nav_date, today=today)
    if date_code or not isinstance(rec.nav_date, str) or rec.nav_date != d:
        problems.append(("nav_date", date_code or "invalid_date_format"))
    if rec.nav_kind not in ("net_value", "money_yield"):
        return problems + [("nav_kind", "unsupported_nav_kind")]

    if rec.nav_kind == "net_value":
        if rec.per_10k_yield is not None:
            problems.append(("per_10k_yield", "field_not_allowed_for_kind"))
        if rec.seven_day_annual is not None:
            problems.append(("seven_day_annual", "field_not_allowed_for_kind"))
        for field in ("unit_nav", "acc_nav"):
            value = getattr(rec, field)
            if value is None:
                continue
            code = _number_problem(value)
            if code:
                problems.append((field, code))
            elif float(value) <= 0:
                problems.append((field, "nonpositive_unit_nav" if field == "unit_nav"
                                 else "nonpositive_acc_nav"))
        if rec.daily_return is not None:
            code = _number_problem(rec.daily_return)
            if code:
                problems.append(("daily_return", code))
    else:
        for field in ("unit_nav", "acc_nav"):
            if getattr(rec, field) is not None:
                problems.append((field, "field_not_allowed_for_kind"))
        if rec.per_10k_yield is not None:
            code = _number_problem(rec.per_10k_yield)
            if code:
                problems.append(("per_10k_yield", code))
        if rec.seven_day_annual is not None:
            code = _number_problem(rec.seven_day_annual)
            if code:
                problems.append(("seven_day_annual", code))
        if rec.daily_return is not None:
            code = _number_problem(rec.daily_return)
            if code:
                problems.append(("daily_return", code))
    return problems
