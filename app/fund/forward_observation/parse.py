"""解析层（3B-9.9，3B-9.9.1 修订版）。

- 只解析，不做任何推断、填充、修正。
- 解析失败与"无净值"严格区分：前者 PARSE_FAILED，后者 SUCCESS_NO_NAV。
- 返回数据不符合基本质量要求（日期非法、净值非正）→ DATA_INVALID。
- 净值日期一律按 Asia/Shanghai（UTC+8，无夏令时）提取；禁止 UTC 取整、
  禁止简单加一天、禁止静默修正非法日期。
"""
from __future__ import annotations

import datetime as _dt
import json
import re
from dataclasses import dataclass, field

from . import PARSER_VERSION

try:  # 首选具名时区；缺 tzdata 时回退到等价固定偏移（中国无夏令时）
    from zoneinfo import ZoneInfo
    _SHANGHAI = ZoneInfo("Asia/Shanghai")
except Exception:  # noqa: BLE001
    _SHANGHAI = _dt.timezone(_dt.timedelta(hours=8), name="Asia/Shanghai")

SHANGHAI_TZ_NAME = "Asia/Shanghai"


@dataclass
class ParsedNav:
    nav_date: str
    nav_value: float | None
    nav_type: str  # net_value | money_yield
    extra: dict = field(default_factory=dict)


@dataclass
class ParseOutcome:
    status: str  # SUCCESS_WITH_NAV | SUCCESS_NO_NAV | PARSE_FAILED | DATA_INVALID
    records: list[ParsedNav] = field(default_factory=list)
    detail: str = ""
    parser_version: str = PARSER_VERSION


_JS_VAR = re.compile(r"var\s+(Data_netWorthTrend|Data_ACWorthTrend)\s*=\s*(\[.*?\]);", re.S)


def _valid_date(s: str) -> bool:
    """严格日历日期校验：格式 + 真实存在（如 2026-02-30、2026-13-01 拒绝）。"""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s or ""):
        return False
    try:
        _dt.date.fromisoformat(s)
    except ValueError:
        return False
    return True


def timestamp_ms_to_nav_date(ms: int | str) -> str:
    """Eastmoney 毫秒时间戳 → 净值日期（Asia/Shanghai 转换，禁止 UTC 取整）。"""
    return _dt.datetime.fromtimestamp(int(ms) / 1000, tz=_SHANGHAI).date().isoformat()


def parse_pingzhong(body: bytes) -> ParseOutcome:
    """解析 pingzhongdata {code}.js。取单位净值序列（x=日期毫秒戳，y=净值）。"""
    try:
        text = body.decode("utf-8", errors="replace")
    except Exception as e:  # noqa: BLE001
        return ParseOutcome(status="PARSE_FAILED", detail=f"decode failed: {e}")
    found = dict(_JS_VAR.findall(text))
    raw = found.get("Data_netWorthTrend")
    if raw is None:
        return ParseOutcome(status="PARSE_FAILED", detail="Data_netWorthTrend not found")
    try:
        items = json.loads(raw)
    except Exception as e:  # noqa: BLE001
        return ParseOutcome(status="PARSE_FAILED", detail=f"JSON failed: {e}")
    if not items:
        return ParseOutcome(status="SUCCESS_NO_NAV", detail="empty Data_netWorthTrend")
    recs: list[ParsedNav] = []
    for it in items:
        try:
            d = timestamp_ms_to_nav_date(it["x"])
            v = float(it["y"])
        except Exception:  # noqa: BLE001
            return ParseOutcome(status="DATA_INVALID", detail=f"bad item: {it!r}"[:200])
        if not _valid_date(d) or not (v > 0):
            return ParseOutcome(status="DATA_INVALID", detail=f"invalid date/value: {d}/{v}")
        recs.append(ParsedNav(nav_date=d, nav_value=v, nav_type="net_value"))
    return ParseOutcome(status="SUCCESS_WITH_NAV", records=recs,
                        detail=f"{len(recs)} net_value points")


def parse_money_lsjz(body: bytes) -> ParseOutcome:
    """解析 api.fund.eastmoney.com/f10/lsjz 响应（Data.LSJZList）。"""
    try:
        data = json.loads(body.decode("utf-8", errors="replace"))
    except Exception as e:  # noqa: BLE001
        return ParseOutcome(status="PARSE_FAILED", detail=f"JSON failed: {e}")
    try:
        lst = (data.get("Data") or {}).get("LSJZList") or []
    except Exception:  # noqa: BLE001
        return ParseOutcome(status="PARSE_FAILED", detail="Data.LSJZList missing")
    if not lst:
        return ParseOutcome(status="SUCCESS_NO_NAV", detail="empty LSJZList")
    recs: list[ParsedNav] = []
    for it in lst:
        d = str(it.get("FSRQ", ""))
        try:
            v = float(it.get("DWJZ"))
            ann = float(it.get("LJJZ"))
        except Exception:  # noqa: BLE001
            return ParseOutcome(status="DATA_INVALID", detail=f"bad item: {it!r}"[:200])
        if not _valid_date(d) or not (v >= 0):
            return ParseOutcome(status="DATA_INVALID", detail=f"invalid date/value: {d}/{v}")
        recs.append(ParsedNav(nav_date=d, nav_value=v, nav_type="money_yield",
                              extra={"seven_day_annual": ann}))
    return ParseOutcome(status="SUCCESS_WITH_NAV", records=recs,
                        detail=f"{len(recs)} money_yield points")
