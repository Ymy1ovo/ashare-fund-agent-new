"""净值型 / 货币型基金指标计算层。

全部指标返回 {"value": ..., "status": ..., "reason": ..., ...} 结构。
status 取值：
- ok                 正常算出
- insufficient_data  样本不足 / 窗口起点无可用净值
- not_available      字段缺失，本引擎不支持
- not_applicable     该指标不适用于此类基金（如货币基金算回撤）

铁律：
1. 窗口按**真实自然日**计算，不用「过去 20 条记录」冒充 1 个月。
2. 窗口端点必须**恰好命中**某条净值；命不中就返回 insufficient_data，
   不向前后找最近值伪装。
3. 不跨越超过 MAX_GAP_DAYS_FOR_RETURN 的缺口计算相邻收益。
4. 不把缺失日收益填 0。
5. 无风险利率缺失时不输出常规 Sharpe（可输出 zero_hurdle_sharpe 并明示）。
6. 年化因子在没有确认频率/连续性时返回未年化 + 标记。
"""
from __future__ import annotations

import math
from bisect import bisect_right
from datetime import date, datetime, timedelta

from app.fund.research.data_access import MAX_GAP_DAYS_FOR_RETURN, NavSeries
from app.fund.return_contract import make_return_result, subtract_months

# 年化参照值：仅在确认是逐交易日频率后才使用**观测频率**年化。
# 不使用固定的 252（那是美股惯例），而是从实际数据密度推导，
# 避免把「假设的交易日数」当成事实。
TRADING_DAYS_PER_YEAR_REFERENCE = 252

# 窗口定义：按日历月回退（目标日遇非交易日取之前最近真实有效净值）
WINDOWS = {
    "ret_1m": ("近 1 月", 1),
    "ret_3m": ("近 3 月", 3),
    "ret_6m": ("近 6 月", 6),
    "ret_12m": ("近 12 月", 12),
    "ret_36m": ("近 36 月", 36),
}

# 保留旧字段 window_days 的历史标签值；实际计算使用日历月与真实净值日期
WINDOW_LEGACY_DAYS = {"ret_1m": 30, "ret_3m": 91, "ret_6m": 182,
                      "ret_12m": 365, "ret_36m": 1095}


def _valid_nav_value(value) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(float(value)) and float(value) > 0
    except (TypeError, ValueError, OverflowError):
        return False


def _ok(value, **extra) -> dict:
    d = {"value": value, "status": "ok", "reason": None}
    d.update(extra)
    return d


def _na(reason: str, status: str = "insufficient_data", **extra) -> dict:
    d = {"value": None, "status": status, "reason": reason}
    d.update(extra)
    return d


def _pct(x: float | None) -> float | None:
    return None if x is None else round(x * 100, 6)


def _gaps_in_range(series: NavSeries, start_iso: str, end_iso: str) -> list[dict]:
    """区间内的超阈值缺口。唯一缺口判定入口，所有指标共用同一标准。"""
    return [g for g in series.quality.gaps
            if g["from"] >= start_iso and g["to"] <= end_iso]


def _null_count_in_range(series: NavSeries, start_iso: str, end_iso: str,
                         *, field_name: str) -> int:
    """区间内该字段的空值条数（含端点）。"""
    return sum(1 for p in series.points
               if start_iso <= p.nav_date <= end_iso
               and getattr(p, field_name) is None)


# ---------------------------------------------------------------- 窗口收益
def _field_stats(series: NavSeries, field_name: str, start_iso: str,
                 end_iso: str) -> tuple[int, int, int]:
    pts = [p for p in series.points if start_iso <= p.nav_date <= end_iso]
    valid = sum(1 for p in pts if _valid_nav_value(getattr(p, field_name)))
    return len(pts), valid, len(pts) - valid


def _gaps_days(gaps: list[dict]) -> int:
    return sum(int(g.get("days") or 0) for g in gaps)


def _align_endpoint(series: NavSeries, target: date, field_name: str):
    """目标日之前最近真实净值日；不足/缺口/无效值返回明确原因。

    目标日是非交易日（周末/节假日）时允许取之前最近真实净值；
    但如果目标日落在超过阈值的缺口内，或距最近净值日过远，
    视为数据缺口而非“休市”，绝不拿旧值冒充。
    """
    prior = [p for p in series.points if p.d <= target]
    if not prior:
        return None, {"code": "no_prior",
                      "reason": f"目标日 {target.isoformat()} 之前无任何真实净值记录"}
    p = prior[-1]
    if p.d == target:
        if not _valid_nav_value(getattr(p, field_name)):
            return p, {"code": "invalid_endpoint",
                       "reason": f"目标日 {target.isoformat()} 的 {field_name} 缺失或非有限正数"}
        return p, None
    later = [q for q in series.points if q.d > target]
    if later:
        nxt = later[0]
        gap = (nxt.d - p.d).days
        if gap > MAX_GAP_DAYS_FOR_RETURN:
            return p, {
                "code": "inside_gap",
                "reason": (f"目标日 {target.isoformat()} 位于 {p.nav_date}~{nxt.nav_date} "
                           f"的超阈值缺口内（{gap} 天 > {MAX_GAP_DAYS_FOR_RETURN} 天）"),
                "gap_days": gap,
                "gap": {"from": p.nav_date, "to": nxt.nav_date, "days": gap},
            }
    else:
        delta = (target - p.d).days
        if delta > MAX_GAP_DAYS_FOR_RETURN:
            return p, {
                "code": "stale",
                "reason": (f"目标日 {target.isoformat()} 距最近真实净值日 {p.nav_date} "
                           f"已 {delta} 天（> {MAX_GAP_DAYS_FOR_RETURN} 天），"
                           "无法确认为非交易日，数据不足"),
            }
    if not _valid_nav_value(getattr(p, field_name)):
        return p, {"code": "invalid_endpoint",
                   "reason": (f"目标日 {target.isoformat()} 之前最近净值日 {p.nav_date} "
                              f"的 {field_name} 缺失或非有限正数")}
    return p, None


def _window_return(series: NavSeries, months: int | None, *, field_name: str,
                   legacy_days: int | None = None,
                   requested_start: date | None = None,
                   requested_end: date | None = None) -> dict:
    """日历月窗口收益；起点取目标日之前最近真实有效净值。"""
    method = ("calendar_month_nearest_prior_valid_nav"
              if months is not None else "since_inception_nearest_prior_valid_nav")
    common = {"field": field_name, "calculation_method": method}
    if months is not None:
        common["window_months"] = months
    if legacy_days is not None:
        common["window_days"] = legacy_days
    if not series.points:
        return make_return_result(
            status="insufficient_data", reason="no_nav_data", **common)
    end_point = series.points[-1]
    end_req = requested_end or end_point.d
    end_val = getattr(end_point, field_name)
    if not _valid_nav_value(end_val):
        return make_return_result(
            status="insufficient_data",
            reason=f"终点 {end_point.nav_date} 无可用 {field_name}（缺失或非有限正数）",
            requested_start_date=(requested_start.isoformat()
                                  if requested_start else None),
            requested_end_date=end_req.isoformat(),
            actual_end_date=end_point.nav_date,
            **common)

    if requested_start is not None:
        start_target = requested_start
    elif months is None:
        start_target = series.points[0].d
    else:
        start_target = subtract_months(end_point.d, months)

    start_point, err = _align_endpoint(series, start_target, field_name)
    if err is not None:
        return make_return_result(
            status="insufficient_data",
            reason=f"窗口起点 {start_target.isoformat()} 不可用：{err['reason']}",
            requested_start_date=start_target.isoformat(),
            requested_end_date=end_req.isoformat(),
            actual_end_date=end_point.nav_date,
            sample_count=0,
            missing_days=int(err.get("gap_days") or 0),
            gaps=([err["gap"]] if err.get("gap") else []),
            candidate_start_date=(start_point.nav_date if start_point else None),
            **common)
    if start_point.d == end_point.d:
        return make_return_result(
            status="insufficient_data",
            reason="区间有效净值样本不足 2 个",
            requested_start_date=start_target.isoformat(),
            requested_end_date=end_req.isoformat(),
            actual_start_date=start_point.nav_date,
            actual_end_date=end_point.nav_date,
            sample_count=1,
            **common)

    actual_start, actual_end = start_point.nav_date, end_point.nav_date
    total_points, valid_count, invalid_count = _field_stats(
        series, field_name, actual_start, actual_end)
    gaps = _gaps_in_range(series, actual_start, actual_end)
    missing_days = _gaps_days(gaps)
    base = dict(requested_start_date=start_target.isoformat(),
                requested_end_date=end_req.isoformat(),
                actual_start_date=actual_start, actual_end_date=actual_end,
                sample_count=valid_count, missing_days=missing_days, **common)
    if series.quality.duplicate_value_conflicts:
        return make_return_result(
            status="insufficient_data",
            reason=(f"净值序列存在 {series.quality.duplicate_value_conflicts} 个"
                    "同日冲突重复记录，不采用第一条蒙混"),
            gaps=[], **base)
    if gaps:
        return make_return_result(
            status="insufficient_data",
            reason=(f"区间内存在 {len(gaps)} 处超过 {MAX_GAP_DAYS_FOR_RETURN} 天的缺口，"
                    "不跨越缺口计算收益"),
            gaps=gaps[:3], **base)
    if invalid_count:
        return make_return_result(
            status="insufficient_data",
            reason=(f"区间内有 {invalid_count} 条 {field_name} 缺失或为非有限/非正数值，"
                    "不忽略缺失后假装区间完整"),
            invalid_value_count=invalid_count, **base)

    ret = float(end_val) / float(getattr(start_point, field_name)) - 1.0
    span_days = (end_point.d - start_point.d).days
    ann = None
    ann_status, ann_reason = "insufficient_data", None
    if not math.isfinite(ret):
        return make_return_result(
            status="insufficient_data", reason="收益计算得到非有限值", **base)
    if span_days >= 365 and (1.0 + ret) > 0:
        ann = round((1.0 + ret) ** (365.25 / span_days) - 1.0, 6)
        ann_status = "ok"
    else:
        ann_reason = f"实际跨度仅 {span_days} 天，不足 1 年不年化"
    return make_return_result(
        status="ok", return_value=round(ret, 6), annualized_return=ann,
        value_pct=_pct(ret), start_value=float(getattr(start_point, field_name)),
        end_value=float(end_val), actual_span_days=span_days,
        gaps=[], invalid_value_count=0, annualization_status=ann_status,
        annualization_reason=ann_reason, **base)


# ---------------------------------------------------------------- 年化收益
def _annualized(series: NavSeries, *, field_name: str) -> dict:
    """成立以来年化：按实际自然日间隔；带统一结果结构。"""
    method = "自然日间隔复合年化"
    common = {"field": field_name, "method": method,
              "calculation_method": "natural_days_compound_annualized"}
    if len(series.points) < 2:
        return make_return_result(
            status="insufficient_data", reason="净值记录少于 2 条", **common)
    first, last = series.points[0], series.points[-1]
    v0 = getattr(first, field_name)
    v1 = getattr(last, field_name)
    actual_start, actual_end = first.nav_date, last.nav_date
    gaps = _gaps_in_range(series, actual_start, actual_end)
    nulls = _null_count_in_range(series, actual_start, actual_end,
                                 field_name=field_name)
    total_points, valid_count, invalid_count = _field_stats(
        series, field_name, actual_start, actual_end)
    base = dict(requested_start_date=actual_start, requested_end_date=actual_end,
                actual_start_date=actual_start, actual_end_date=actual_end,
                sample_count=valid_count, missing_days=_gaps_days(gaps), **common)
    if gaps:
        return make_return_result(
            status="insufficient_data",
            reason=(f"首尾区间内存在 {len(gaps)} 处超过 {MAX_GAP_DAYS_FOR_RETURN} 天的缺口，"
                    "不跨越缺口计算年化收益"),
            gaps=gaps[:3], **base)
    if nulls:
        return make_return_result(
            status="insufficient_data",
            reason=(f"区间内有 {nulls} 条 {field_name} 为空，"
                    "不忽略缺失后假装区间完整"),
            status_detail="null_nav", null_count=nulls, **base)
    non_null_invalid = invalid_count - nulls
    if non_null_invalid > 0:
        return make_return_result(
            status="insufficient_data",
            reason=(f"区间内有 {non_null_invalid} 条 {field_name} 为非有限或非正数值，"
                    "不忽略异常值后假装区间完整"),
            invalid_value_count=non_null_invalid, **base)
    if not _valid_nav_value(v0) or not _valid_nav_value(v1):
        return make_return_result(
            status="insufficient_data", reason=f"{field_name} 缺失或非正", **base)
    span_days = (last.d - first.d).days
    if span_days < 365:
        return make_return_result(
            status="insufficient_data",
            reason=f"实际跨度仅 {span_days} 天，不足 1 年不输出年化",
            actual_span_days=span_days, **base)
    total = float(v1) / float(v0)
    if total <= 0:
        return make_return_result(
            status="insufficient_data", reason="累计净值非正，无法年化", **base)
    years = span_days / 365.25
    ann = round(total ** (1.0 / years) - 1.0, 6)
    return make_return_result(
        status="ok", return_value=round(total - 1.0, 6),
        annualized_return=ann, value_pct=_pct(ann), span_days=span_days,
        years=round(years, 4), start_value=float(v0), end_value=float(v1),
        value=ann, **base)


# ---------------------------------------------------------------- 日收益序列
def _daily_returns(series: NavSeries, *, field_name: str) -> tuple[list[tuple[date, float, int]], list[dict]]:
    """返回 [(date, return, gap_days)]，跳过跨缺口与缺失值。"""
    out = []
    skipped = []
    for a, b in zip(series.points, series.points[1:]):
        gap = (b.d - a.d).days
        va = getattr(a, field_name)
        vb = getattr(b, field_name)
        if not _valid_nav_value(va) or not _valid_nav_value(vb):
            skipped.append({"date": b.nav_date, "reason": "missing_value"})
            continue
        if gap > MAX_GAP_DAYS_FOR_RETURN:
            skipped.append({"date": b.nav_date, "reason": f"gap_{gap}d",
                            "from": a.nav_date})
            continue
        out.append((b.d, vb / va - 1.0, gap))
    return out, skipped


def _gap_profile(rets: list[tuple[date, float, int]]) -> dict:
    """间隔结构画像。

    交易日频率的基金，间隔绝大多数是 1 天（连续交易日），
    其余是 2~4 天（周末）或 5~15 天（长假）。
    只有「1 天间隔占多数 + 无超阈值缺口」才算确认了交易日频率。
    """
    if not rets:
        return {"one_day_ratio": 0.0, "weekend_ratio": 0.0,
                "holiday_ratio": 0.0, "irregular_ratio": 1.0, "n": 0}
    n = len(rets)
    one = sum(1 for _, _, g in rets if g == 1)
    weekend = sum(1 for _, _, g in rets if 2 <= g <= 4)
    holiday = sum(1 for _, _, g in rets if 5 <= g <= MAX_GAP_DAYS_FOR_RETURN)
    irregular = sum(1 for _, _, g in rets if g > MAX_GAP_DAYS_FOR_RETURN)
    return {
        "n": n,
        "one_day_ratio": round(one / n, 4),
        "weekend_ratio": round(weekend / n, 4),
        "holiday_ratio": round(holiday / n, 4),
        "irregular_ratio": round(irregular / n, 4),
    }


def _annualization_profile(series: NavSeries, rets: list[tuple[date, float, int]]) -> dict:
    """判断能否年化，并给出观测频率。

    年化必要条件：
    1. 1 天间隔占比 ≥ 60%（证明是逐交易日公布，不是周频/月频）；
    2. 无超过阈值（15 天）的缺口；
    3. 跨度 ≥ 365 天（能估出稳定的年度频率）。

    满足后用**观测到的年频**（有效点数 / 年数）年化，不硬套 252。
    """
    prof = _gap_profile(rets)
    prof["gap_count_over_threshold"] = series.quality.gap_count_over_threshold
    if not rets:
        prof.update({"can_annualize": False,
                     "blocked_reason": "无有效收益点"})
        return prof

    span_days = (rets[-1][0] - rets[0][0]).days
    years = span_days / 365.25 if span_days else 0
    observed = (len(rets) / years) if years > 0 else None
    prof["span_days"] = span_days
    prof["observed_per_year"] = round(observed, 2) if observed else None

    reasons = []
    if prof["one_day_ratio"] < 0.60:
        reasons.append(f"1 天间隔占比仅 {prof['one_day_ratio']:.1%}，"
                       "无法确认为逐交易日公布频率")
    if prof["gap_count_over_threshold"] > 0:
        reasons.append(f"存在 {prof['gap_count_over_threshold']} 处超过 "
                       f"{MAX_GAP_DAYS_FOR_RETURN} 天的缺口")
    if span_days < 365:
        reasons.append(f"跨度仅 {span_days} 天，不足 1 年")

    if reasons:
        prof.update({"can_annualize": False,
                     "blocked_reason": "；".join(reasons)})
    else:
        prof.update({
            "can_annualize": True,
            "blocked_reason": None,
            "annualization_factor": round(observed, 2),
            "annualization_basis": (
                f"观测频率：{len(rets)} 个有效日收益 / {years:.2f} 年 "
                f"≈ {observed:.1f} 次/年；1 天间隔占比 {prof['one_day_ratio']:.1%}，"
                "无超阈值缺口 → 确认为逐交易日公布，按观测频率年化"
                f"（参考值 252，实际用 {observed:.1f}）"),
        })
    return prof


# ---------------------------------------------------------------- 波动率
def _volatility(series: NavSeries, *, field_name: str) -> dict:
    rets, skipped = _daily_returns(series, field_name=field_name)
    if len(rets) < 30:
        return _na(f"有效收益点数 {len(rets)} 不足 30")

    prof = _annualization_profile(series, rets)
    values = [r for _, r, _ in rets]
    mean = sum(values) / len(values)
    var = sum((x - mean) ** 2 for x in values) / (len(values) - 1)
    sd = math.sqrt(var)

    result = {
        "sample_size": len(values),
        "skipped_points": len(skipped),
        "daily_vol": round(sd, 8),
        "gap_profile": {k: prof[k] for k in
                        ("one_day_ratio", "weekend_ratio", "holiday_ratio",
                         "irregular_ratio")},
        "observed_per_year": prof.get("observed_per_year"),
    }
    if prof["can_annualize"]:
        factor = prof["annualization_factor"]
        ann = sd * math.sqrt(factor)
        result.update({
            "value": round(ann, 6),
            "value_pct": _pct(ann),
            "status": "ok",
            "reason": None,
            "annualized": True,
            "annualization_factor": factor,
            "annualization_basis": prof["annualization_basis"],
        })
    else:
        result.update({
            "value": round(sd, 8),
            "value_pct": _pct(sd),
            "status": "ok",
            "reason": None,
            "annualized": False,
            "annualization_blocked_reason": (
                prof["blocked_reason"]
                + "；只输出未年化日波动，不乘任何年化因子"),
        })
    return result


def _downside_volatility(series: NavSeries, *, field_name: str) -> dict:
    rets, _ = _daily_returns(series, field_name=field_name)
    if len(rets) < 30:
        return _na(f"有效收益点数 {len(rets)} 不足 30")
    downs = [r for _, r, _ in rets if r < 0]
    if not downs:
        return _na("区间内无负收益样本，下行波动率无定义",
                   status="not_applicable")
    mean_d = sum(downs) / len(downs)
    var = sum((x - mean_d) ** 2 for x in downs) / max(len(downs) - 1, 1)
    dv = math.sqrt(var)
    prof = _annualization_profile(series, rets)
    out = {"sample_size": len(downs),
           "daily_downside_vol": round(dv, 8)}
    if prof["can_annualize"]:
        factor = prof["annualization_factor"]
        out.update({"value": round(dv * math.sqrt(factor), 6),
                    "value_pct": _pct(dv * math.sqrt(factor)),
                    "status": "ok", "reason": None, "annualized": True,
                    "annualization_factor": factor,
                    "annualization_basis": prof["annualization_basis"]})
    else:
        out.update({"value": round(dv, 8), "value_pct": _pct(dv),
                    "status": "ok", "reason": None, "annualized": False,
                    "annualization_blocked_reason": (
                        prof["blocked_reason"] + "；不年化")})
    return out


# ---------------------------------------------------------------- 最大回撤
def _max_drawdown(series: NavSeries, *, field_name: str) -> dict:
    """最大回撤。

    空值与超阈值缺口都**不允许跨越**：
    - 有空值 → 只把空值前后的**连续段**当作可观测路径，返回分段结果并降级；
    - 有超阈值缺口 → 同理，缺口两端不视为连续路径。

    不允许静默跳过缺失点后把前后两点直接连线。
    """
    start_iso = series.points[0].nav_date if series.points else None
    end_iso = series.points[-1].nav_date if series.points else None
    gaps = (_gaps_in_range(series, start_iso, end_iso)
            if start_iso and end_iso else [])
    nulls = (_null_count_in_range(series, start_iso, end_iso, field_name=field_name)
             if start_iso and end_iso else 0)
    invalid_values = sum(1 for p in series.points
                         if not _valid_nav_value(getattr(p, field_name)))

    # 按「空值 / 超阈值缺口」把序列切成连续可观测段
    segments: list[list[tuple[date, float]]] = []
    cur: list[tuple[date, float]] = []
    prev = None
    for p in series.points:
        v = getattr(p, field_name)
        broken = False
        if prev is not None:
            if (p.d - prev.d).days > MAX_GAP_DAYS_FOR_RETURN:
                broken = True
        if not _valid_nav_value(v):
            broken = True
        if broken and cur:
            segments.append(cur)
            cur = []
        if _valid_nav_value(v):
            cur.append((p.d, v))
        prev = p
    if cur:
        segments.append(cur)

    degraded = bool(gaps) or invalid_values > 0
    seg_results = []
    for seg in segments:
        if len(seg) < 2:
            continue
        seg_worst = 0.0
        seg_peak = seg[0][1]
        seg_peak_date = seg[0][0]
        seg_info = None
        for d, v in seg[1:]:
            if v > seg_peak:
                seg_peak, seg_peak_date = v, d
                continue
            dd = 1 - v / seg_peak
            if dd > seg_worst:
                seg_worst = dd
                seg_info = {"peak_value": seg_peak,
                            "peak_date": seg_peak_date.isoformat(),
                            "trough_value": v, "trough_date": d.isoformat()}
        seg_results.append({"segment_start": seg[0][0].isoformat(),
                            "segment_end": seg[-1][0].isoformat(),
                            "points": len(seg),
                            "max_drawdown": round(seg_worst, 6),
                            "detail": seg_info})

    if not seg_results:
        return _na("无连续可观测净值段（空值或缺口过多）",
                   status="insufficient_data",
                   gaps=gaps[:3], null_count=nulls,
                   invalid_value_count=invalid_values)

    # ---- 全区间报告值 = 各**独立连续段**最大回撤的最大值 ----
    # 绝不把连续段重新拼接后再算一次：那样前一段的高峰会污染后一段的回撤。
    # 并列最大时的稳定规则：取**时间最早**的段（seg_results 已按时间顺序生成）。
    best_idx = 0
    for i, sr in enumerate(seg_results):
        if sr["max_drawdown"] > seg_results[best_idx]["max_drawdown"]:
            best_idx = i
    best = seg_results[best_idx]
    worst = best["max_drawdown"]
    worst_info = best["detail"]
    # 只取产生最大回撤的那一个连续段，修复时间不得跨段
    seg_candidates = [seg for seg in segments if len(seg) >= 2]
    best_seg = seg_candidates[best_idx]

    selection_rule = ("全区间最大回撤 = max(各连续段最大回撤)；"
                      "并列时取时间最早的一段；detail 与 recovery 均取自该段")

    # 修复时间：从谷底恢复到**同一连续段内**的前高，不跨段
    recovery = _na("无回撤")
    if worst_info:
        trough_d = datetime.strptime(worst_info["trough_date"], "%Y-%m-%d").date()
        peak_v = worst_info["peak_value"]
        recovered_at = None
        for d, v in best_seg:
            if d > trough_d and v >= peak_v:
                recovered_at = d
                break
        if recovered_at is None:
            last_d = best_seg[-1][0]
            recovery = {"value": (max(last_d, trough_d) - trough_d).days,
                        "status": "ongoing",
                        "reason": ("该连续段内尚未恢复至前高，标记 ongoing，"
                                   "不能当作已修复；未跨段寻找恢复点"),
                        "trough_date": trough_d.isoformat(),
                        "days_elapsed": (last_d - trough_d).days,
                        "segment_end": last_d.isoformat()}
        else:
            recovery = _ok((recovered_at - trough_d).days,
                           unit="自然日", trough_date=trough_d.isoformat(),
                           recovered_date=recovered_at.isoformat(),
                           status="ok",
                           within_same_segment=True)

    out = _ok(round(worst, 6), value_pct=_pct(worst),
              detail=worst_info, recovery=recovery,
              gap_count_over_threshold=len(gaps),
              null_count=nulls,
              invalid_value_count=invalid_values,
              segments=seg_results,
              segment_count=len(seg_results),
              selected_segment={
                  "index": best_idx,
                  "segment_start": best["segment_start"],
                  "segment_end": best["segment_end"],
                  "max_drawdown": best["max_drawdown"],
              },
              selection_rule=selection_rule,
              complete_interval=False if degraded else True,
              caveat="净值连续性 cannot_verify")
    if degraded:
        out["degraded"] = True
        out["degraded_reason"] = (
            f"区间内存在 {len(gaps)} 处超过 {MAX_GAP_DAYS_FOR_RETURN} 天的缺口"
            f"{'、' if gaps and nulls else ''}"
            f"{f'{nulls} 条 {field_name} 空值' if nulls else ''}；"
            f"{f'{invalid_values} 条 {field_name} 缺失/非有限/非正' if invalid_values else ''}；"
            "缺口与空值两端不视为连续路径。"
            "本值只是**可观测连续段内**的最大回撤，"
            "**不是全区间完整最大回撤**，可能被低估")
        out["status"] = "ok"
        out["note"] = "已降级为分段可观测结果，不输出无警告的完整最大回撤"
    else:
        out["degraded"] = False
    return out


# ---------------------------------------------------------------- 风险调整指标
def _risk_adjusted(series: NavSeries, *, field_name: str) -> dict:
    """Sharpe / Sortino / Calmar。

    无风险利率本项目**没有可靠数据源**，因此：
    - 不输出常规 sharpe；
    - 输出 zero_hurdle_sharpe 并明确命名与含义。
    """
    vol = _volatility(series, field_name=field_name)
    ann = _annualized(series, field_name=field_name)
    mdd = _max_drawdown(series, field_name=field_name)

    out = {
        "sharpe": _na("无风险利率无可靠数据源，不输出常规 Sharpe",
                      status="not_available",
                      note="避免把 0 冒充真实无风险利率"),
        "zero_hurdle_sharpe": _na("暂不可算"),
        "sortino": _na("无风险利率缺失，不输出常规 Sortino",
                       status="not_available"),
        "calmar": _na("暂不可算"),
    }

    # zero_hurdle_sharpe：分子用年化收益，分母用年化波动（若可年化）
    if vol.get("annualized") and ann.get("status") == "ok" and vol["value"]:
        z = ann["value"] / vol["value"]
        out["zero_hurdle_sharpe"] = {
            "value": round(z, 6), "status": "ok", "reason": None,
            "definition": "(年化收益 - 0) / 年化波动率",
            "warning": ("这是**零门槛** Sharpe，把无风险利率当作 0 计算；"
                        "**不是**常规无风险利率口径的 Sharpe，"
                        "不可与外部报告的 Sharpe 直接比较"),
        }
    else:
        reasons = []
        if not vol.get("annualized"):
            reasons.append("波动率无法年化")
        if ann.get("status") != "ok":
            reasons.append("年化收益不可算")
        out["zero_hurdle_sharpe"] = _na("；".join(reasons) or "数据不足",
                                        status="insufficient_data")

    # Calmar = 年化收益 / 最大回撤
    if ann.get("status") == "ok" and mdd.get("status") == "ok" and mdd["value"]:
        out["calmar"] = _ok(round(ann["value"] / mdd["value"], 6),
                            definition="年化收益 / 最大回撤",
                            caveat="最大回撤与年化收益口径依赖净值连续性")
    else:
        reasons = []
        if ann.get("status") != "ok":
            reasons.append("年化收益不可算")
        if mdd.get("status") != "ok" or not mdd.get("value"):
            reasons.append("最大回撤为 0 或不可算")
        out["calmar"] = _na("；".join(reasons) or "数据不足")

    return out


# ---------------------------------------------------------------- 滚动稳定性
def _gap_intersects_window(gap: dict, start_iso: str, end_iso: str) -> bool:
    """缺口区间与窗口区间是否相交（闭区间视为相交，端点相接不算）。

    [gap_from, gap_to] × [start, end] 相交 ⇔ gap_from < end AND gap_to > start

    覆盖：
    - 缺口完全在窗口内     gap_from > start, gap_to < end     → 相交
    - 缺口从外延伸到窗内    gap_from < start, gap_to < end     → 相交
    - 缺口从内延伸到窗外    gap_from > start, gap_to > end     → 相交
    - 缺口完全覆盖窗口      gap_from < start, gap_to > end     → 相交
    - 缺口与窗口不相交      gap_to <= start 或 gap_from >= end → 不相交
    """
    return gap["from"] < end_iso and gap["to"] > start_iso


def _rolling_stability(series: NavSeries, *, field_name: str,
                       window_days: int = 90) -> dict:
    """滚动 window_days 自然日窗口的正收益比例。

    每个窗口**独立**检查：
    1. 终点为真实有效净值；起点取目标日之前最近真实有效净值；
    2. 窗口内部不得有超过阈值的缺口；
    3. 窗口内部不得有该字段的缺失/非有限/非正值。
    不满足的窗口直接跳过并计数，**不跨越缺口**计算正收益比例。
    """
    pts = [(p.d, getattr(p, field_name)) for p in series.points]
    pts = [(d, v) for d, v in pts if _valid_nav_value(v)]
    if len(pts) < 10:
        return _na("有效净值点不足 10 条")

    all_gaps = series.quality.gaps
    invalid_dates = {p.nav_date for p in series.points
                     if not _valid_nav_value(getattr(p, field_name))}
    index = {d: v for d, v in pts}
    valid_dates = sorted(index)

    wins = 0
    total = 0
    skipped_gap = 0
    skipped_null = 0
    skipped_endpoint = 0

    for d, v in pts:
        target = d - timedelta(days=window_days)
        pos = bisect_right(valid_dates, target) - 1
        if pos < 0:
            skipped_endpoint += 1
            continue
        start_d = valid_dates[pos]
        if start_d >= d:
            skipped_endpoint += 1
            continue
        s_iso, e_iso = start_d.isoformat(), d.isoformat()
        # 区间**相交**判断：只要缺口与 [start, end] 有交集就跳过。
        # 用严格不等号，端点相接不算相交（缺口终点 == 窗口起点 时
        # 缺口已在窗口之外，不污染窗口内相邻收益）。
        if any(_gap_intersects_window(g, s_iso, e_iso) for g in all_gaps):
            skipped_gap += 1
            continue
        # 窗口内部缺失/非有限/非正值
        if any(s_iso <= nd <= e_iso for nd in invalid_dates):
            skipped_null += 1
            continue
        total += 1
        if v / index[start_d] - 1 > 0:
            wins += 1

    if total < 5:
        return _na(
            f"可观测滚动窗口仅 {total} 个，不足 5 个"
            f"（跳过端点缺失 {skipped_endpoint}、跨缺口 {skipped_gap}、"
            f"含空值 {skipped_null}）",
            status="insufficient_data",
            valid_windows=total, skipped_endpoint=skipped_endpoint,
            skipped_gap=skipped_gap, skipped_null=skipped_null)

    ratio = wins / total
    return _ok(round(ratio, 4), value_pct=_pct(ratio),
               window_days=window_days, samples=total,
               skipped_endpoint=skipped_endpoint,
               skipped_gap=skipped_gap,
               skipped_null=skipped_null,
               note=("每个窗口独立检查：终点为真实有效净值、起点取目标日前最近"
                     "真实有效净值、窗口内无超阈值缺口与缺失/异常值；"
                     "不满足的窗口跳过并计数，不跨越缺口计算"))


# ---------------------------------------------------------------- 主入口（净值型）
def compute_nav_indicators(series: NavSeries, *,
                           field_name: str = "acc_nav") -> dict:
    """净值型基金指标。field_name 默认 acc_nav（仅描述性累计净值收益代理）。"""
    q = series.quality
    is_acc = field_name == "acc_nav"
    proxy_ok = bool(q.acc_usable_as_total_return)
    return_basis = ("acc_nav_cumulative_proxy" if is_acc
                    else "unit_nav_price_only")
    field_note = (
        "acc_nav 是累计净值，仅作为描述性收益代理，不是官方复权总回报；"
        "不能默认所有基金都用同一口径：只有该份额 acc_nav 完整、"
        "有限正数且无冲突重复时才允许作为收益代理，"
        "分红/折算口径仍需独立证据核验。"
        if is_acc else
        "unit_nav 是不含分红的单位净值，不能直接当作完整总回报；"
        "仅作单位净值观察。")
    base = {
        "code": series.code,
        "nav_kind": series.nav_kind,
        "return_field": field_name,
        "return_field_note": field_note,
        "return_basis": return_basis,
        "is_official_total_return": False,
        "acc_usable_as_total_return": proxy_ok,
        "return_proxy_status": (
            ("usable_as_descriptive_proxy" if proxy_ok else "restricted")
            if is_acc else "unit_nav_not_total_return"),
        "sample_size": len(series.points),
        "date_min": q.date_min,
        "date_max": q.date_max,
        "continuity_verification": q.continuity_verification,
        "dividend_repair_used": False,
        "dividend_repair_note": (
            "分红记录不完整（3B-4.4 已核验），**未**用分红数据修复历史收益；"
            "收益全部基于 acc_nav 原值"),
    }

    rets = {}
    for key, (label, months) in WINDOWS.items():
        r = _window_return(series, months, field_name=field_name,
                           legacy_days=WINDOW_LEGACY_DAYS.get(key))
        r["label"] = label
        rets[key] = r
    if series.points:
        rets["ret_since_inception"] = _window_return(
            series, None, field_name=field_name,
            requested_start=series.points[0].d,
            legacy_days=(series.points[-1].d - series.points[0].d).days)
    else:
        rets["ret_since_inception"] = make_return_result(
            status="insufficient_data", reason="no_nav_data",
            calculation_method="since_inception_nearest_prior_valid_nav",
            field=field_name)
    rets["ret_since_inception"]["label"] = "成立以来收益"

    ann = _annualized(series, field_name=field_name)
    if is_acc and not proxy_ok:
        def _restrict(node: dict) -> dict:
            if node.get("status") != "ok":
                return node
            out = dict(node)
            out.update({
                "status": "insufficient_data",
                "reason": ("acc_nav 代理资格不成立：存在缺失/非有限非正/冲突重复，"
                           "不得把不完整累计净值当作收益代理"),
                "return_value": None, "value": None, "value_pct": None,
                "annualized_return": None,
            })
            return out
        rets = {k: _restrict(v) for k, v in rets.items()}
        ann = _restrict(ann)

    base["returns"] = rets
    base["annualized_return"] = ann
    base["risk"] = {
        "max_drawdown": _max_drawdown(series, field_name=field_name),
        "volatility": _volatility(series, field_name=field_name),
        "downside_volatility": _downside_volatility(series, field_name=field_name),
    }
    base["risk_adjusted"] = _risk_adjusted(series, field_name=field_name)
    base["stability"] = {
        "rolling_positive_ratio_90d": _rolling_stability(
            series, field_name=field_name, window_days=90),
    }
    base["not_computed"] = {
        "excess_return": "无基准收益序列，禁止计算超额收益",
        "style_stability": "无持仓数据，无法计算风格稳定性",
        "information_ratio": "无基准序列",
        "beta": "无基准序列",
    }
    return base


# ---------------------------------------------------------------- 货币基金
def _money_stats(money: dict, db_path=None) -> dict:
    """货币基金实际统计：累计万份收益、7日年化区间统计。

    注意口径：
    - 每万份收益是「元/万份/日」的金额，累加得到区间累计金额，**不是**收益率；
    - 折算成收益率需要除以 10000，这里同时给出折算值并标注。
    """
    from app.database.db import get_connection

    with get_connection(db_path) as conn:
        rows = [dict(r) for r in conn.execute(
            """SELECT nav_date, per_10k_yield, seven_day_annual
               FROM fund_nav_daily
               WHERE share_class_id=? AND nav_kind='money_yield'
               ORDER BY nav_date""",
            (money["share_class_id"],)).fetchall()]
    if not rows:
        return {"status": "insufficient_data", "reason": "无货币收益记录"}

    vals = [(r["nav_date"], r["per_10k_yield"]) for r in rows
            if r["per_10k_yield"] is not None]
    sevens = [(r["nav_date"], r["seven_day_annual"]) for r in rows
              if r["seven_day_annual"] is not None]

    out = {"rows": len(rows),
           "date_min": rows[0]["nav_date"], "date_max": rows[-1]["nav_date"]}

    if vals:
        total = sum(v for _, v in vals)
        out["per_10k_yield"] = {
            "status": "ok",
            "sample_days": len(vals),
            "cumulative_per_10k": round(total, 6),
            "cumulative_as_return": round(total / 10000.0, 8),
            "cumulative_as_return_pct": round(total / 10000.0 * 100, 6),
            "mean_per_day": round(total / len(vals), 8),
            "min": round(min(v for _, v in vals), 6),
            "max": round(max(v for _, v in vals), 6),
            "unit": "元/万份/日",
            "definition": ("累计万份收益 = Σ 每日每万份收益；"
                           "累计收益率 ≈ 累计金额 / 10000，"
                           "这是**近似折算**，未考虑复利与再投资"),
            "warning": "这是金额累加，不是净值、不是官方累计收益",
        }

    if sevens:
        sv = [v for _, v in sevens]
        out["seven_day_annual"] = {
            "status": "ok",
            "sample_days": len(sv),
            "latest": round(sv[-1], 6),
            "latest_date": sevens[-1][0],
            "mean": round(sum(sv) / len(sv), 6),
            "min": round(min(sv), 6),
            "max": round(max(sv), 6),
            "unit": "%",
            "warning": ("7日年化是滚动换算的**参考值**，"
                        "不是已实现收益，也不是承诺收益"),
        }

    # 近 1 年 / 近 3 年的万份收益累计（按自然日回溯）
    from datetime import datetime, timedelta
    last_d = datetime.strptime(rows[-1]["nav_date"], "%Y-%m-%d").date()
    for label, days in (("近1年", 365), ("近3年", 1095)):
        cutoff = (last_d - timedelta(days=days)).isoformat()
        seg = [v for d, v in vals if d >= cutoff]
        out[f"cumulative_per_10k_{label}"] = (
            {"status": "ok", "sample_days": len(seg),
             "value": round(sum(seg), 6),
             "as_return_pct": round(sum(seg) / 10000.0 * 100, 6)}
            if seg else {"status": "insufficient_data", "reason": f"{label}无数据"})

    out["not_applicable"] = {
        "max_drawdown": "货币基金用每万份收益口径，不计算净值型最大回撤",
        "volatility": "同上，不计算净值型波动率",
        "sharpe": "同上",
        "unit_nav_returns": "不使用单位净值",
    }
    return out


def compute_money_indicators(money: dict, db_path=None) -> dict:
    """货币基金独立口径：每万份收益 / 7日年化，绝不当净值用。"""
    if not money or not money.get("rows"):
        return {"code": money.get("code") if money else None,
                "status": "insufficient_data",
                "reason": "无货币收益数据"}

    stats = _money_stats(money, db_path)

    return {"stats": stats,
        "code": money["code"],
        "nav_kind": "money_yield",
        "rows": money["rows"],
        "date_min": money["date_min"],
        "date_max": money["date_max"],
        "continuity_verification": money["continuity_verification"],
        "uses_unit_nav": False,
        "nav_based_indicators": {
            "status": "not_applicable",
            "reason": ("货币基金不使用 unit_nav / acc_nav，"
                       "**不得**计算净值型收益、回撤、波动率"),
        },
        "per_10k_yield": {
            "label": "每万份收益（元/万份）",
            "unit": "元/万份/日",
            "null_count": money["null_per_10k"],
            "note": "这是每日每万份收益金额，**不是收益率、不是净值**",
            "usable_for_net_value_comparison": False,
        },
        "seven_day_annual": {
            "label": "7日年化收益率",
            "unit": "%",
            "null_count": money["null_seven_day"],
            "note": "年化换算后的**参考值**，不是已实现收益",
            "usable_for_net_value_comparison": False,
        },
        "max_gap_days": money["max_gap_days"],
        "gap_count_over_threshold": money["gap_count_over_threshold"],
        "comparison_rule": "只能与其他货币基金比较，禁止与净值型基金同榜",
    }
