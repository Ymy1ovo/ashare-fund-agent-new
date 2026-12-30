"""W25 全市场基金研究/决策 Agent 通用工具。

纯函数模块：数值解析、代码规范化、申赎状态分类、分红解析、
总收益指数构建与绩效指标计算。所有输出统一携带研究沙盒标识。
"""
from __future__ import annotations

import math
import re
import statistics
from datetime import date, datetime
from typing import Any, Iterable, Mapping, Sequence

RESEARCH_ONLY = True
IS_FORMAL_ADVICE = False
RESEARCH_DISCLAIMER = (
    "研究沙盒输出：仅用于历史数据研究与学习，不构成任何正式投资建议或收益承诺；"
    "不提供交易指令。research_only=True，is_formal_advice=False。"
)
TRADE_STATE_LABELS = {
    "open": "开放",
    "limited": "限大额",
    "suspended": "暂停",
    "unknown": "unknown",
}


class MarketAgentError(RuntimeError):
    """市场分析 / 决策 Agent 数据读取或计算失败（fail-closed）。"""


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def clean_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float) and math.isnan(value):
        return None
    text = str(value).strip()
    if not text:
        return None
    lowered = text.lower()
    if lowered in {"---", "--", "-", "nan", "none", "null", "n/a", "na"}:
        return None
    return text


def normalize_code(value: Any) -> str | None:
    """归一化 6 位基金代码；非法输入返回 None。"""
    text = clean_text(value)
    if text is None:
        return None
    text = text.strip()
    if re.fullmatch(r"\d+\.0+", text):
        text = text.split(".", 1)[0]
    digits = re.sub(r"\D", "", text)
    if not digits:
        return None
    if len(digits) > 6:
        return None
    code = digits.zfill(6)
    return code if len(code) == 6 else None


def parse_number(value: Any) -> float | None:
    """解析普通数值（不做百分比换算）；缺失/非法/非有限值返回 None。"""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        val = float(value)
        return val if math.isfinite(val) else None
    text = clean_text(value)
    if text is None:
        return None
    text = text.replace(",", "").replace("，", "")
    text = re.sub(r"(元|份|手)$", "", text).strip()
    try:
        val = float(text)
    except ValueError:
        return None
    return val if math.isfinite(val) else None


def parse_percent_fraction(value: Any) -> float | None:
    """解析百分比并转换为小数（如 '0.39%' / 0.39 -> 0.0039）。"""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        val = float(value)
        return val / 100.0 if math.isfinite(val) else None
    text = clean_text(value)
    if text is None:
        return None
    text = text.replace(",", "").replace("，", "").strip()
    is_pct = text.endswith("%")
    if is_pct:
        text = text[:-1].strip()
    try:
        val = float(text)
    except ValueError:
        return None
    if not math.isfinite(val):
        return None
    # 基金日增长率列始终以百分点表示；无 % 时同样除以 100
    return val / 100.0


def parse_fee_rate(value: Any) -> float | None:
    """解析手续费文本（如 '0.15%'）为小数；无费率/免费返回 None 或 0。"""
    text = clean_text(value)
    if text is None:
        return None
    if "免费" in text or text == "0":
        return 0.0
    frac = parse_percent_fraction(value)
    return frac


def classify_trade_state(label: Any) -> str:
    """将申购/赎回状态文本归类为 open/limited/suspended/unknown。"""
    text = clean_text(label)
    if text is None:
        return "unknown"
    if any(key in text for key in ("限大额", "限制大额", "暂停大额")):
        return "limited"
    if any(key in text for key in ("暂停", "封闭", "停止")):
        return "suspended"
    if "开放" in text or "正常" in text:
        return "open"
    return "unknown"


def normalize_date(value: Any) -> str | None:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = clean_text(value)
    if text is None:
        return None
    text = text[:10].replace("/", "-")
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return None


def parse_dividend_text(text: Any) -> float:
    """解析分红文本为每份现金分红（元）；无法识别返回 0.0。"""
    cleaned = clean_text(text)
    if cleaned is None:
        return 0.0
    s = cleaned.replace(",", "")
    match = re.search(r"每\s*(\d+)\s*份.*?([0-9]+(?:\.[0-9]+)?)\s*元", s)
    if match:
        parts = float(match.group(1))
        amount = float(match.group(2))
        return amount / parts if parts > 0 else 0.0
    match = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*元", s)
    if match:
        return float(match.group(1)) / 10.0
    number = parse_number(s)
    if number is not None and number > 0:
        return number / 10.0
    return 0.0


def compute_total_return_index(
    nav_by_date: Mapping[str, Any],
    dividends_by_date: Mapping[str, Any] | None = None,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
) -> list[dict[str, Any]]:
    """由单位净值与每份现金分红构建复权总收益指数（分红按除息日再投资）。

    返回按日期升序的列表：``trade_date, unit_nav, dividend_per_share,
    total_return_index``。首日指数为 1.0；除息日收益因子为
    ``(nav_t + dividend_t) / nav_{t-1}``。分红日期非净值日时归入其后首个净值日。
    缺失/非法净值 fail-closed 抛出 MarketAgentError。
    """
    start = normalize_date(start_date) if start_date else None
    end = normalize_date(end_date) if end_date else None
    points: dict[str, float] = {}
    for raw_date, raw_nav in (nav_by_date or {}).items():
        day = normalize_date(raw_date)
        if day is None:
            continue
        nav = parse_number(raw_nav)
        if nav is None or nav <= 0:
            continue
        if start and day < start:
            continue
        if end and day > end:
            continue
        points[day] = nav
    if not points:
        raise MarketAgentError("无有效单位净值数据，无法构建总收益指数")
    dates = sorted(points)
    divs: dict[str, float] = {}
    for raw_date, raw_amt in (dividends_by_date or {}).items():
        day = normalize_date(raw_date)
        amt = parse_number(raw_amt)
        if day is None or amt is None or amt <= 0:
            continue
        # 归入日期 >= 除息日的首个净值日
        lo, hi = 0, len(dates)
        while lo < hi:
            mid = (lo + hi) // 2
            if dates[mid] < day:
                lo = mid + 1
            else:
                hi = mid
        if lo >= len(dates):
            continue
        target_day = dates[lo]
        divs[target_day] = divs.get(target_day, 0.0) + amt
    out: list[dict[str, Any]] = []
    tri = 1.0
    prev_nav: float | None = None
    for i, day in enumerate(dates):
        nav = points[day]
        div = divs.get(day, 0.0)
        if i == 0:
            tri = 1.0
        elif prev_nav is not None and prev_nav > 0:
            tri *= (nav + div) / prev_nav
        out.append({
            "trade_date": day,
            "unit_nav": nav,
            "dividend_per_share": round(div, 8),
            "total_return_index": round(tri, 10),
        })
        prev_nav = nav
    return out


def _safe_div(numerator: float, denominator: float) -> float | None:
    if denominator == 0 or not math.isfinite(numerator) or not math.isfinite(denominator):
        return None
    return numerator / denominator


def compute_performance_metrics(
    dates: Sequence[str],
    equity: Sequence[float],
    *,
    rf: float = 0.02,
    periods_per_year: int = 252,
) -> dict[str, Any]:
    """由净值曲线计算绩效指标（纯 Python；首年收益包含部分年度）。"""
    if len(dates) != len(equity) or len(dates) < 2:
        raise MarketAgentError("净值曲线长度不足，无法计算绩效指标")
    clean_dates = [normalize_date(d) for d in dates]
    if any(d is None for d in clean_dates):
        raise MarketAgentError("净值曲线包含非法日期")
    values = [float(v) for v in equity]
    if any(not math.isfinite(v) or v <= 0 for v in values):
        raise MarketAgentError("净值曲线包含非法净值")
    start_day = date.fromisoformat(clean_dates[0])
    end_day = date.fromisoformat(clean_dates[-1])
    years = max((end_day - start_day).days / 365.25, 0.0)
    if years <= 0:
        raise MarketAgentError("净值曲线日期范围不足一年/天数异常")
    total_return = values[-1] / values[0] - 1.0
    cagr = (values[-1] / values[0]) ** (1.0 / years) - 1.0
    daily_returns = [values[i] / values[i - 1] - 1.0 for i in range(1, len(values))]
    peak = values[0]
    max_dd = 0.0
    for v in values:
        if v > peak:
            peak = v
        dd = v / peak - 1.0
        if dd < max_dd:
            max_dd = dd
    if len(daily_returns) >= 2:
        mean_daily = statistics.fmean(daily_returns)
        std_daily = statistics.stdev(daily_returns)
        annual_vol = std_daily * math.sqrt(periods_per_year)
        sharpe = ((mean_daily * periods_per_year) - rf) / annual_vol if annual_vol > 0 else None
    else:
        mean_daily = daily_returns[0] if daily_returns else 0.0
        annual_vol = 0.0
        sharpe = None
    # 年度收益：首年使用期初 1.0，其余使用上年末
    yearly: dict[str, float] = {}
    last_by_year: dict[str, float] = {}
    for d, v in zip(clean_dates, values):
        last_by_year[d[:4]] = v
    years_sorted = sorted(last_by_year)
    prev_end = values[0]
    for idx, year in enumerate(years_sorted):
        end_val = last_by_year[year]
        if idx == 0:
            yearly[year] = round(end_val / prev_end - 1.0, 6)
        else:
            yearly[year] = round(end_val / prev_end - 1.0, 6)
        prev_end = end_val
    positive_years = sum(1 for v in yearly.values() if v > 0)
    return {
        "start_date": clean_dates[0],
        "end_date": clean_dates[-1],
        "years": round(years, 4),
        "total_return": round(total_return, 6),
        "cagr": round(cagr, 6),
        "max_drawdown": round(max_dd, 6),
        "annualized_volatility": round(annual_vol, 6),
        "sharpe_ratio": round(sharpe, 4) if sharpe is not None else None,
        "calmar_ratio": round(cagr / abs(max_dd), 4) if max_dd < 0 else None,
        "positive_years": positive_years,
        "total_years": len(yearly),
        "yearly_returns": yearly,
        "risk_free_rate": rf,
    }


def format_pct(value: Any, digits: int = 2) -> str:
    num = parse_number(value)
    if num is None:
        return "N/A"
    return f"{num * 100:.{digits}f}%"


def dumps_json_safe(payload: Any) -> str:
    import json
    return json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False)
