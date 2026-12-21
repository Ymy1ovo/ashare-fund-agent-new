"""涨跌幅限制规则识别（3B-9.26）：基于可验证证券属性与规则生效日期。

规则来源：
- 深圳证券交易所《创业板交易特别规定》（2020年修订）：创业板存量股票及
  相关基金涨跌幅限制比例自 2020-08-24 起由 10% 调整为 20%
  （深交所 2020-08-21 新闻发言人答记者问 / 新闻发布会官方口径）。
- 上海证券交易所《科创板股票交易特别规定》：科创板竞价交易涨跌幅比例 20%，
  科创板于 2019-07-22 开市（在此之前不存在适用该规则的科创板证券）。
- 主板（含已确认类别的普通ETF）：10%（上交所/深交所主板交易规则既有口径）。

板块识别只依据证券名称/跟踪指数等可验证元数据文本（"创业板"/"科创"），
不凭代码前缀猜测；元数据不足以识别板块且类别也未知时返回 UNKNOWN。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

CHINEXT_20_EFFECTIVE = date(2020, 8, 24)
STAR_20_EFFECTIVE = date(2019, 7, 22)

_KNOWN_MAIN_CATEGORIES = frozenset({
    "宽基指数ETF", "科技成长ETF", "消费与医药ETF",
    "跨境ETF", "债券ETF", "黄金ETF", "商品ETF",
})


@dataclass(frozen=True)
class PriceLimitDecision:
    """某个证券在某个交易日的涨跌幅规则决定。"""

    pct: float | None
    status: str  # known | unknown
    board: str  # chinext | star | main | unknown
    effective_from: date | None
    source: str
    rule_version: str
    reason: str = ""


def _as_date(value) -> date | None:
    if value is None:
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def identify_board(name: str | None = None,
                   tracking_index: str | None = None) -> str:
    """按证券名称/跟踪指数识别板块；无可验证文本时为 unknown（不按代码前缀猜）。"""
    text = f"{name or ''} {tracking_index or ''}"
    if "创业板" in text:
        return "chinext"
    if "科创" in text:
        return "star"
    return "unknown"


def resolve_price_limit(code: str, on_date, *, category: str | None = None,
                        name: str | None = None,
                        tracking_index: str | None = None,
                        override_pct=None,
                        category_known: bool | None = None) -> PriceLimitDecision:
    """确定 code 在 on_date 的涨跌幅比例；无法确认时返回 unknown（pct=None）。"""
    day = _as_date(on_date)
    board = identify_board(name, tracking_index)
    if override_pct is not None:
        try:
            pct = float(override_pct)
        except (TypeError, ValueError):
            pct = None
        if pct is None or not (0 < pct <= 0.5):
            return PriceLimitDecision(
                pct=None, status="unknown", board=board, effective_from=None,
                source="", rule_version="",
                reason=f"invalid price limit override for {code}: {override_pct!r}")
        return PriceLimitDecision(
            pct=pct, status="known", board=board, effective_from=None,
            source="instrument_override (BacktestConfig.instrument_overrides)",
            rule_version="override-v1")
    if day is None:
        return PriceLimitDecision(
            pct=None, status="unknown", board=board, effective_from=None,
            source="", rule_version="", reason="missing trade date")
    if board == "chinext":
        if day >= CHINEXT_20_EFFECTIVE:
            return PriceLimitDecision(
                pct=0.20, status="known", board=board,
                effective_from=CHINEXT_20_EFFECTIVE,
                source="深圳证券交易所《创业板交易特别规定》(2020修订): "
                       "存量股票及相关基金涨跌幅2020-08-24调整为20%",
                rule_version="chinext-20pct-from-2020-08-24")
        return PriceLimitDecision(
            pct=0.10, status="known", board=board, effective_from=None,
            source="深圳证券交易所创业板改革前规则: 创业板涨跌幅10%",
            rule_version="chinext-10pct-before-2020-08-24")
    if board == "star":
        if day < STAR_20_EFFECTIVE:
            return PriceLimitDecision(
                pct=None, status="unknown", board=board, effective_from=None,
                source="", rule_version="",
                reason="科创板规则尚未生效（2019-07-22开市前无适用规则）")
        return PriceLimitDecision(
            pct=0.20, status="known", board=board,
            effective_from=STAR_20_EFFECTIVE,
            source="上海证券交易所《科创板股票交易特别规定》: 竞价交易涨跌幅20%",
            rule_version="star-20pct-from-2019-07-22")
    known_category = category_known
    if known_category is None:
        known_category = category in _KNOWN_MAIN_CATEGORIES
    if known_category:
        return PriceLimitDecision(
            pct=0.10, status="known", board="main", effective_from=None,
            source="SSE/SZSE main-board trading rules (10%); category-confirmed",
            rule_version="main-10pct")
    return PriceLimitDecision(
        pct=None, status="unknown", board="unknown", effective_from=None,
        source="", rule_version="",
        reason="缺少可验证的板块/类别元数据，不能推断涨跌幅规则")
