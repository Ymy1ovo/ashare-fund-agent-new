"""场外基金「描述性净值分析视图」（3B-9.6）。

严格边界
--------
1. 只读。不改 fund_nav_daily，不写 daily_return，不建正式收益字段。
2. 由 acc_nav 计算的变化率**只能**叫 cumulative_nav_change_rate（累计净值变化率）。
   严禁叫 daily_return / total_return / adjusted_return / 分红再投资收益 / 正式复权收益。
3. acc_nav **不是**分红再投资复权净值：它只把现金分红加回、不含再投资收益。
4. 不插值、不前向填充、不用 unit_nav 补 acc_nav、不删原始记录、不跨缺口串接。
5. 货币基金（per_10k_yield / seven_day_annual）走独立口径，绝不混入本视图。

依据：reports/phase3B9_5_nav_quality_audit.md（3B-9.5 封板）
"""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from app.database.db import get_connection
from app.fund.research.data_access import MAX_GAP_DAYS_FOR_RETURN

# 变化率指标的唯一合法名称
RATE_FIELD_NAME = "cumulative_nav_change_rate"
RATE_FIELD_NAME_CN = "累计净值变化率"
# 明确禁止的名称（供测试与自检使用）
FORBIDDEN_NAMES = (
    "daily_return", "total_return", "adjusted_return",
    "分红再投资收益", "正式复权收益",
)

# ---------------------------------------------------------------- 事件登记表
# 5 次「可确证」份额折算（单位净值归 1.0000 且累计净值连续，无同日分红）
# 缺少官方折算公告与比例，本视图**不补造比例**，仅用于阻断跨折算区间的计算。
CONFIRMED_CONVERSIONS: tuple[tuple[str, str], ...] = (
    ("161725", "2017-09-26"),
    ("161725", "2019-07-02"),
    ("161725", "2020-08-26"),
    ("000030", "2016-05-17"),
    ("000053", "2018-12-18"),
)

# 10 条「有分红记录」的大幅波动观察点。分红是主因，残差率 -2.39%~+2.26%
# 由当日涨跌承担但未逐日核验行情，故标记为 dividend_anomaly 而非「已解释」。
DIVIDEND_ANOMALY_DATES: tuple[tuple[str, str], ...] = (
    ("161005", "2007-01-05"),
    ("161005", "2016-02-23"),
    ("050002", "2007-05-11"),   # 复合事件，见下
    ("000001", "2007-01-12"),
    ("000001", "2010-09-07"),
    ("000011", "2012-05-15"),
    ("000021", "2010-09-13"),
    ("000021", "2011-12-28"),
    ("000067", "2015-02-10"),
    ("000613", "2016-12-09"),
)

# 分红 + 疑似折算复合事件：无法与分红分离归因，**不计入** 5 次确证折算
DIVIDEND_CONVERSION_SUSPECTED: tuple[tuple[str, str], ...] = (
    ("050002", "2007-05-11"),
)

# 历史断裂（自然日间隔过大，禁止跨接）
HISTORICAL_BREAKS: tuple[tuple[str, str, str], ...] = (
    ("000037", "2013-06-20", "2020-04-22"),
)

# 计算状态
STATUS_OK = "ok"
STATUS_BLOCKED_NULL_ACC = "blocked_null_acc_nav"
STATUS_BLOCKED_NONPOSITIVE = "blocked_nonpositive_acc_nav"
STATUS_BLOCKED_CONVERSION = "blocked_confirmed_conversion"
STATUS_BLOCKED_DIVIDEND_ANOMALY = "blocked_dividend_anomaly"
STATUS_BLOCKED_GAP = "blocked_gap_over_threshold"
STATUS_BLOCKED_BREAK = "blocked_historical_break"


def _d(s: str) -> date:
    return datetime.strptime(s, "%Y-%m-%d").date()


@dataclass(frozen=True)
class NavObservation:
    """一条相邻观察记录的变化率结果（含阻断信息）。"""

    previous_nav_date: str
    current_nav_date: str
    previous_acc_nav: float | None
    current_acc_nav: float | None
    observation_days: int
    cumulative_nav_change_rate: float | None
    calculation_status: str
    exclusion_reason: str
    data_quality_flags: tuple[str, ...] = ()

    @property
    def is_valid(self) -> bool:
        return self.calculation_status == STATUS_OK

    def as_dict(self) -> dict:
        return {
            "previous_nav_date": self.previous_nav_date,
            "current_nav_date": self.current_nav_date,
            "previous_acc_nav": self.previous_acc_nav,
            "current_acc_nav": self.current_acc_nav,
            "observation_days": self.observation_days,
            RATE_FIELD_NAME: self.cumulative_nav_change_rate,
            "calculation_status": self.calculation_status,
            "exclusion_reason": self.exclusion_reason,
            "data_quality_flags": list(self.data_quality_flags),
        }


@dataclass
class RangeChange:
    """指定观察区间的累计净值变化。"""

    code: str
    start_date: str | None
    end_date: str | None
    start_acc_nav: float | None
    end_acc_nav: float | None
    observation_days: int | None
    cumulative_nav_change: float | None
    calculation_status: str
    reason: str
    data_quality_flags: tuple[str, ...] = ()

    def as_dict(self) -> dict:
        return {
            "code": self.code,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "start_acc_nav": self.start_acc_nav,
            "end_acc_nav": self.end_acc_nav,
            "observation_days": self.observation_days,
            "cumulative_nav_change": self.cumulative_nav_change,
            "calculation_status": self.calculation_status,
            "reason": self.reason,
            "data_quality_flags": list(self.data_quality_flags),
        }


@dataclass
class CoverageSummary:
    """数据覆盖与不可用区间概览。"""

    code: str
    share_class_name: str
    rows: int
    first_date: str | None
    last_date: str | None
    valid_observations: int
    blocked_observations: int
    max_observation_gap_days: int
    coverage_ratio: float | None
    unusable_ranges: list[dict] = field(default_factory=list)
    quality_flags: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "code": self.code,
            "share_class_name": self.share_class_name,
            "rows": self.rows,
            "first_date": self.first_date,
            "last_date": self.last_date,
            "valid_observations": self.valid_observations,
            "blocked_observations": self.blocked_observations,
            "max_observation_gap_days": self.max_observation_gap_days,
            "coverage_ratio": self.coverage_ratio,
            "unusable_ranges": self.unusable_ranges,
            "quality_flags": self.quality_flags,
            "notes": self.notes,
        }


@dataclass
class DescriptiveRisk:
    """描述性波动与描述性最大回撤。

    口径声明：基于**累计净值观察序列**，不是严格复权收益风险指标。
    """

    code: str
    n_observations: int
    mean_observation_days: float | None
    mean_change_rate: float | None
    std_change_rate: float | None
    annualized_volatility_estimate: float | None
    max_drawdown: float | None
    max_drawdown_window: tuple[str, str] | None
    segment_count: int
    segments: list[dict] = field(default_factory=list)
    calculation_status: str = "ok"
    reason: str = ""
    basis: str = (
        "基于累计净值(acc_nav)观察序列的描述性指标；"
        "acc_nav 不含分红再投资收益，故不得作为严格复权收益风险指标"
    )

    def as_dict(self) -> dict:
        return {
            "code": self.code,
            "n_observations": self.n_observations,
            "mean_observation_days": self.mean_observation_days,
            "mean_change_rate": self.mean_change_rate,
            "std_change_rate": self.std_change_rate,
            "annualized_volatility_estimate": self.annualized_volatility_estimate,
            "max_drawdown": self.max_drawdown,
            "max_drawdown_window": list(self.max_drawdown_window) if self.max_drawdown_window else None,
            "segment_count": self.segment_count,
            "segments": self.segments,
            "calculation_status": self.calculation_status,
            "reason": self.reason,
            "basis": self.basis,
        }


# ---------------------------------------------------------------- 事件索引
def _event_lookup(code: str) -> dict[str, tuple[str, str]]:
    """返回 {date: (event_type, flag)}。"""
    out: dict[str, tuple[str, str]] = {}
    for c, d in CONFIRMED_CONVERSIONS:
        if c == code:
            out[d] = ("confirmed_conversion", "confirmed_conversion")
    for c, d in DIVIDEND_ANOMALY_DATES:
        if c == code:
            # 复合事件优先标记
            if (c, d) in DIVIDEND_CONVERSION_SUSPECTED:
                out[d] = ("dividend_conversion_suspected", "dividend_conversion_suspected")
            else:
                out.setdefault(d, ("dividend_anomaly", "dividend_anomaly"))
    return out


def _break_ranges(code: str) -> list[tuple[str, str]]:
    return [(a, b) for c, a, b in HISTORICAL_BREAKS if c == code]


def _overlaps_break(pd: str, cd: str, a: str, b: str) -> bool:
    """观察区间 [pd, cd] 是否与历史断裂区间 [a, b] 发生交集。

    采用半开语义：断裂起止当天都可能存在真实记录，因此仅当区间真正
    深入断裂内部或跨越始末时才阻断。等价判定 `pd < b and cd > a`，可覆盖：

    - 起点在断裂之前、终点落在断裂内部  -> 阻断
    - 完全位于断裂内部                  -> 阻断
    - 起点在断裂内部、终点在断裂之后    -> 阻断
    - 恰为断裂两端那一对 (a, b)         -> 阻断
    - 完全位于断裂之前（cd <= a）       -> 不阻断
    - 完全位于断裂之后（pd >= b）       -> 不阻断
    """
    return pd < b and cd > a


# ---------------------------------------------------------------- 数据读取
def _load_rows(conn, code: str) -> tuple[int | None, str, list[dict], str]:
    row = conn.execute(
        """SELECT share_class_id, share_class_name FROM fund_share_classes
           WHERE share_class_code=?""", (code,)).fetchone()
    if row is None:
        return None, "", [], ""
    scid = int(row["share_class_id"])
    name = row["share_class_name"]
    kinds = [r[0] for r in conn.execute(
        "SELECT DISTINCT nav_kind FROM fund_nav_daily WHERE share_class_id=?", (scid,))]
    kind = "money_yield" if kinds and all(k == "money_yield" for k in kinds) else "net_value"
    rows = [dict(r) for r in conn.execute(
        """SELECT nav_date, unit_nav, acc_nav FROM fund_nav_daily
           WHERE share_class_id=? AND nav_kind=? ORDER BY nav_date""", (scid, kind))]
    return scid, name, rows, kind


def _classify_pair(code: str, prev: dict, cur: dict,
                   events: dict[str, tuple[str, str]],
                   breaks: list[tuple[str, str]]) -> NavObservation:
    """判定相邻观察对是否可用于计算，并给出阻断原因。"""
    pd, cd = prev["nav_date"], cur["nav_date"]
    pa, ca = prev["acc_nav"], cur["acc_nav"]
    days = (_d(cd) - _d(pd)).days
    flags: list[str] = []

    # 真实事件日期落在 (pd, cd] 区间内即视为跨事件
    crossed = [d for d in events if pd < d <= cd]

    # 1) 断裂优先（最严重）——统一交集判定，逐对与区间计算共用同一规则
    for a, b in breaks:
        if _overlaps_break(pd, cd, a, b):
            return NavObservation(pd, cd, pa, ca, days, None,
                                  STATUS_BLOCKED_BREAK,
                                  f"与历史断裂区间 {a}~{b} 相交，禁止跨接",
                                  ("historical_break",))

    # 2) 确证折算
    for d in crossed:
        if events[d][0] == "confirmed_conversion":
            return NavObservation(pd, cd, pa, ca, days, None,
                                  STATUS_BLOCKED_CONVERSION,
                                  f"跨越确证份额折算日 {d}，单位净值口径已变",
                                  ("confirmed_conversion",))

    # 3) 分红异常 / 复合事件
    for d in crossed:
        et = events[d][0]
        if et == "dividend_conversion_suspected":
            return NavObservation(pd, cd, pa, ca, days, None,
                                  STATUS_BLOCKED_DIVIDEND_ANOMALY,
                                  f"跨越 {d} 分红+疑似折算复合事件，无法分离归因",
                                  ("dividend_conversion_suspected",))
        if et == "dividend_anomaly":
            return NavObservation(pd, cd, pa, ca, days, None,
                                  STATUS_BLOCKED_DIVIDEND_ANOMALY,
                                  f"跨越分红相关异常观察点 {d}，残差待核",
                                  ("dividend_anomaly",))

    # 4) 缺口过大
    if days > MAX_GAP_DAYS_FOR_RETURN:
        return NavObservation(pd, cd, pa, ca, days, None,
                              STATUS_BLOCKED_GAP,
                              f"观察间隔 {days} 天 > {MAX_GAP_DAYS_FOR_RETURN} 天阈值",
                              ("gap_over_threshold",))

    # 5) acc_nav 缺失
    if pa is None or ca is None:
        return NavObservation(pd, cd, pa, ca, days, None,
                              STATUS_BLOCKED_NULL_ACC,
                              "acc_nav 为空，不插值/不前向填充",
                              ("null_acc_nav",))

    # 6) acc_nav 非正
    if pa <= 0 or ca <= 0:
        return NavObservation(pd, cd, pa, ca, days, None,
                              STATUS_BLOCKED_NONPOSITIVE,
                              "acc_nav ≤ 0，定义域非法",
                              ("nonpositive_acc_nav",))

    rate = ca / pa - 1.0
    return NavObservation(pd, cd, pa, ca, days, rate, STATUS_OK, "", tuple(flags))


# ---------------------------------------------------------------- 主入口
def build_change_rate_series(db_path: Path | None = None, *,
                             code: str) -> list[NavObservation]:
    """读取单份额净值，输出相邻有效观察日的累计净值变化率序列。"""
    with get_connection(db_path) as conn:
        scid, _name, rows, kind = _load_rows(conn, code)
    if scid is None or kind != "net_value" or not rows:
        return []
    events = _event_lookup(code)
    breaks = _break_ranges(code)
    return [_classify_pair(code, a, b, events, breaks)
            for a, b in zip(rows, rows[1:])]


def cumulative_change_between(db_path: Path | None = None, *,
                              code: str, start: str, end: str) -> RangeChange:
    """指定观察区间的累计净值变化（端点必须精确命中、且不跨阻断事件）。"""
    with get_connection(db_path) as conn:
        scid, _name, rows, kind = _load_rows(conn, code)
    if scid is None:
        return RangeChange(code, None, None, None, None, None, None,
                           "not_found", "份额代码不存在")
    if kind != "net_value":
        return RangeChange(code, None, None, None, None, None, None,
                           "not_applicable",
                           "货币基金使用 per_10k_yield/seven_day_annual，不进入累计净值口径")
    if _d(start) > _d(end):
        return RangeChange(code, start, end, None, None, None, None,
                           "invalid_range", "起始日晚于结束日")

    bydate = {r["nav_date"]: r for r in rows}
    if start not in bydate or end not in bydate:
        miss = [d for d in (start, end) if d not in bydate]
        return RangeChange(code, start, end, None, None, None, None,
                           "endpoint_not_observed",
                           f"端点未命中真实观察记录：{miss}（不向前后找值伪装）")
    pa, ca = bydate[start]["acc_nav"], bydate[end]["acc_nav"]
    days = (_d(end) - _d(start)).days

    # ---- 区间内部逐对复用 _classify_pair，任一对不通过即整段阻断 ----
    # 这是本次修复的核心：端点都有效不代表区间可算，中间的空值/非正/缺口/
    # 折算/分红异常/断裂同样必须阻断，且需保留具体状态与原因。
    events = _event_lookup(code)
    breaks = _break_ranges(code)

    # 1) 整段是否与历史断裂相交（与逐对判定共用同一函数）
    for a, b in breaks:
        if _overlaps_break(start, end, a, b):
            return RangeChange(code, start, end, pa, ca, days, None,
                               STATUS_BLOCKED_BREAK,
                               f"区间 {start}~{end} 与历史断裂 {a}~{b} 相交",
                               ("historical_break",))

    # 2) 区间内所有相邻观察对逐条判定
    idx = [i for i, r in enumerate(rows) if start <= r["nav_date"] <= end]
    inner_block: NavObservation | None = None
    for i in range(idx[0], idx[-1]):
        o = _classify_pair(code, rows[i], rows[i + 1], events, breaks)
        if not o.is_valid:
            inner_block = o
            break
    if inner_block is not None:
        return RangeChange(code, start, end, pa, ca, days, None,
                           inner_block.calculation_status,
                           f"区间内部 {inner_block.previous_nav_date}~"
                           f"{inner_block.current_nav_date} 阻断："
                           f"{inner_block.exclusion_reason}",
                           inner_block.data_quality_flags)

    # 3) 端点自身校验（区间仅一个端点时也需覆盖）
    if pa is None or ca is None:
        return RangeChange(code, start, end, pa, ca, days, None,
                           STATUS_BLOCKED_NULL_ACC, "端点 acc_nav 为空",
                           ("null_acc_nav",))
    if pa <= 0 or ca <= 0:
        return RangeChange(code, start, end, pa, ca, days, None,
                           STATUS_BLOCKED_NONPOSITIVE, "端点 acc_nav ≤ 0",
                           ("nonpositive_acc_nav",))
    return RangeChange(code, start, end, pa, ca, days, ca / pa - 1.0, STATUS_OK, "")


def coverage_summary(db_path: Path | None = None, *, code: str) -> CoverageSummary:
    """覆盖率 / 缺失 / 不可用区间概览。"""
    with get_connection(db_path) as conn:
        scid, name, rows, kind = _load_rows(conn, code)
    if scid is None:
        return CoverageSummary(code, "", 0, None, None, 0, 0, 0, None,
                               [], ["share_class_not_found"])
    if kind != "net_value":
        return CoverageSummary(
            code, name, len(rows), rows[0]["nav_date"] if rows else None,
            rows[-1]["nav_date"] if rows else None, 0, 0, 0, None, [],
            ["money_fund"],
            ["货币基金按 per_10k_yield/seven_day_annual 独立口径统计，不进入本视图"])
    obs = [_classify_pair(code, a, b, _event_lookup(code), _break_ranges(code))
           for a, b in zip(rows, rows[1:])]
    valid = sum(1 for o in obs if o.is_valid)
    blocked = len(obs) - valid
    maxgap = max((o.observation_days for o in obs), default=0)
    null_acc = sum(1 for r in rows if r["acc_nav"] is None)
    first = rows[0]["nav_date"] if rows else None
    last = rows[-1]["nav_date"] if rows else None
    span_days = (_d(last) - _d(first)).days + 1 if first and last else 0
    ratio = round(len(rows) / span_days, 6) if span_days else None

    unusable: list[dict] = []
    reasons: dict[str, int] = {}
    for o in obs:
        if not o.is_valid:
            reasons[o.calculation_status] = reasons.get(o.calculation_status, 0) + 1
    for st, n in sorted(reasons.items()):
        ex = next(o for o in obs if o.calculation_status == st)
        unusable.append({"status": st, "count": n, "example": ex.exclusion_reason})

    flags = []
    if null_acc:
        flags.append(f"null_acc_nav:{null_acc}")
    if maxgap > MAX_GAP_DAYS_FOR_RETURN:
        flags.append(f"max_gap_days:{maxgap}")
    if _event_lookup(code):
        flags.append("has_registered_nav_events")
    if _break_ranges(code):
        flags.append("has_historical_break")
    notes = [
        "acc_nav 不含分红再投资收益，不能等同于复权净值",
        "覆盖率 = 净值和记录数 / 首末日期自然日跨度，非交易日覆盖率（无公布日历数据）",
    ]
    return CoverageSummary(code, name, len(rows), first, last, valid, blocked,
                           maxgap, ratio, unusable, flags, notes)


def _segments(obs: list[NavObservation]) -> list[list[NavObservation]]:
    """按阻断点切分为连续可计算段。"""
    segs: list[list[NavObservation]] = []
    cur: list[NavObservation] = []
    for o in obs:
        if o.is_valid:
            cur.append(o)
        else:
            if len(cur) >= 1:
                segs.append(cur)
            cur = []
    if cur:
        segs.append(cur)
    return segs


def descriptive_risk(db_path: Path | None = None, *, code: str) -> DescriptiveRisk:
    """描述性波动率与描述性最大回撤（按连续段分别计算，不跨阻断点）。"""
    obs = build_change_rate_series(db_path=db_path, code=code)
    if not obs:
        return DescriptiveRisk(code, 0, None, None, None, None, None, None, 0,
                               calculation_status="insufficient_data",
                               reason="无可用净值记录或非净值型份额")
    valid = [o for o in obs if o.is_valid]
    if len(valid) < 2:
        return DescriptiveRisk(code, len(valid), None, None, None, None, None, None, 0,
                               calculation_status="insufficient_data",
                               reason=f"有效观察对仅 {len(valid)} 个，不足以计算描述性波动")
    rates = [o.cumulative_nav_change_rate for o in valid]
    days = [o.observation_days for o in valid]
    mean_days = statistics.fmean(days)
    std = statistics.pstdev(rates) if len(rates) > 1 else 0.0
    mean_rate = statistics.fmean(rates)
    ann = None
    if mean_days and mean_days > 0:
        periods_per_year = 365.0 / mean_days
        ann = std * math.sqrt(periods_per_year)

    segs = _segments(obs)
    worst_dd = None
    worst_win = None
    seg_info = []
    for s in segs:
        # 用段内首个观察对的 previous 值作为起点，链式构造累计净值序列
        chain: list[tuple[str, float]] = [(s[0].previous_nav_date, s[0].previous_acc_nav)]
        for o in s:
            chain.append((o.current_nav_date, o.current_acc_nav))
        peak = chain[0][1]
        peak_d = chain[0][0]
        dd = 0.0
        win = (chain[0][0], chain[0][0])
        for d, v in chain:
            if v > peak:
                peak, peak_d = v, d
            if peak > 0:
                cur_dd = v / peak - 1.0
                if cur_dd < dd:
                    dd, win = cur_dd, (peak_d, d)
        seg_info.append({"start": chain[0][0], "end": chain[-1][0],
                         "points": len(chain), "max_drawdown": dd})
        if worst_dd is None or dd < worst_dd:
            worst_dd, worst_win = dd, win

    return DescriptiveRisk(
        code=code, n_observations=len(valid),
        mean_observation_days=round(mean_days, 4),
        mean_change_rate=mean_rate, std_change_rate=std,
        annualized_volatility_estimate=ann,
        max_drawdown=worst_dd, max_drawdown_window=worst_win,
        segment_count=len(segs), segments=seg_info,
        calculation_status="ok", reason="")


# ---------------------------------------------------------------- 货币基金
@dataclass
class MoneyFundView:
    """货币基金独立口径视图（不与普通基金混算、不混排名）。"""

    code: str
    share_class_name: str
    rows: int
    first_date: str | None
    last_date: str | None
    mean_per_10k_yield: float | None
    latest_seven_day_annual: float | None
    null_per_10k: int
    null_seven_day: int
    calculation_status: str = "ok"
    note: str = ("货币基金使用 per_10k_yield（每万份收益）与 seven_day_annual（七日年化）；"
                 "每万份收益不是单位净值日收益，不得与累计净值变化率混合比较或排名")

    def as_dict(self) -> dict:
        return {
            "code": self.code,
            "share_class_name": self.share_class_name,
            "rows": self.rows,
            "first_date": self.first_date,
            "last_date": self.last_date,
            "mean_per_10k_yield": self.mean_per_10k_yield,
            "latest_seven_day_annual": self.latest_seven_day_annual,
            "null_per_10k": self.null_per_10k,
            "null_seven_day": self.null_seven_day,
            "calculation_status": self.calculation_status,
            "note": self.note,
        }


def build_money_fund_view(db_path: Path | None = None, *, code: str) -> MoneyFundView:
    with get_connection(db_path) as conn:
        row = conn.execute(
            """SELECT share_class_id, share_class_name FROM fund_share_classes
               WHERE share_class_code=?""", (code,)).fetchone()
        if row is None:
            return MoneyFundView(code, "", 0, None, None, None, None, 0, 0,
                                 "not_found")
        scid = int(row["share_class_id"])
        rows = [dict(r) for r in conn.execute(
            """SELECT nav_date, per_10k_yield, seven_day_annual FROM fund_nav_daily
               WHERE share_class_id=? AND nav_kind='money_yield' ORDER BY nav_date""",
            (scid,))]
    if not rows:
        return MoneyFundView(code, row["share_class_name"], 0, None, None,
                             None, None, 0, 0, "insufficient_data")
    vals = [r["per_10k_yield"] for r in rows if r["per_10k_yield"] is not None]
    ann = [r["seven_day_annual"] for r in rows if r["seven_day_annual"] is not None]
    return MoneyFundView(
        code=code, share_class_name=row["share_class_name"], rows=len(rows),
        first_date=rows[0]["nav_date"], last_date=rows[-1]["nav_date"],
        mean_per_10k_yield=(statistics.fmean(vals) if vals else None),
        latest_seven_day_annual=(ann[-1] if ann else None),
        null_per_10k=len(rows) - len(vals),
        null_seven_day=len(rows) - len(ann))
