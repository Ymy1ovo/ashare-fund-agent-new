"""阶段3B-6.0.4 场外基金同类比较与超额收益验证边界。

**本模块只做研究性描述与稳健性分析，不产生排名、不建议买卖。**

三条铁律：

1. **公平窗口**：成立时间不同的基金不能直接比「成立以来收益」。
   必须用共同历史区间，或按自然日滚动窗口，且端点必须精确命中净值。
2. **基准阻断**：指数收益口径为 ``unknown`` 时，
   ``excess_return_status`` 必须是 ``not_available``，
   **不得**用同类相对表现冒充超额收益，也不得把同类排名说成 Alpha。
3. **缺口不跨越**：沿用 3B-5.x 的 ``MAX_GAP_DAYS_FOR_RETURN``，
   超过阈值的缺口内不计算相邻收益，不填充、不插值、不当 0 收益。
"""
from __future__ import annotations

import math
from datetime import date, timedelta

from app.fund.research.data_access import (
    MAX_GAP_DAYS_FOR_RETURN, NavSeries, load_nav_series,
)
from app.fund.return_contract import make_return_result
from app.fund.research.quality import LEVEL_A, LEVEL_B, LEVEL_C, LEVEL_D

# ---------------------------------------------------------------- 状态常量
EXCESS_NOT_AVAILABLE = "not_available"
EXCESS_INSUFFICIENT = "insufficient_data"

PEER_COMPARABLE = "comparable"
PEER_DESCRIPTIVE_ONLY = "descriptive_only"
PEER_EXCLUDED = "excluded"

# 运行窗口（自然日）
WINDOW_1Y = 365
WINDOW_3Y = 1095
WINDOW_5Y = 1826

# 滚动窗口最小可接受样本（个独立滚动窗口）
MIN_ROLLING_WINDOWS = 5


# ---------------------------------------------------------------- 窗口工具
def series_span(series: NavSeries, *, field_name: str = "acc_nav") -> dict:
    """序列的有效跨度：只统计该字段非空且为正的点。"""
    pts = [(p.d, getattr(p, field_name)) for p in series.points]
    pts = [(d, v) for d, v in pts if v is not None and v > 0]
    if not pts:
        return {"date_min": None, "date_max": None, "valid_points": 0,
                "span_days": 0}
    dmin, dmax = pts[0][0], pts[-1][0]
    return {"date_min": dmin.isoformat(), "date_max": dmax.isoformat(),
            "valid_points": len(pts), "span_days": (dmax - dmin).days}


def common_window(spans: list[dict]) -> dict:
    """多只基金的**共同历史区间**。

    只保留所有基金都有有效数据的交集；任一基金跨度过短则整体不可比。
    """
    valid = [s for s in spans if s.get("date_min") and s.get("date_max")]
    if len(valid) < 2:
        return {"status": EXCESS_INSUFFICIENT,
                "reason": f"有效跨度不足 2 只（实际 {len(valid)}）",
                "date_min": None, "date_max": None, "fund_count": len(valid)}
    dmin = max(s["date_min"] for s in valid)
    dmax = min(s["date_max"] for s in valid)
    if dmin >= dmax:
        return {"status": EXCESS_INSUFFICIENT,
                "reason": "交集为空：没有共同的历史区间",
                "date_min": None, "date_max": None, "fund_count": len(valid)}
    days = (date.fromisoformat(dmax) - date.fromisoformat(dmin)).days
    return {"status": "ok", "reason": None, "date_min": dmin, "date_max": dmax,
            "span_days": days, "fund_count": len(valid),
            "dropped_funds": [s for s in spans if s not in valid]}


def value_on(series: NavSeries, target_iso: str,
             *, field_name: str = "acc_nav") -> float | None:
    """取指定日期的净值，**必须精确命中**，不向前后找。"""
    t = date.fromisoformat(target_iso)
    for p in series.points:
        if p.d == t:
            v = getattr(p, field_name)
            return v if (v is not None and v > 0) else None
    return None


def has_gap_between(series: NavSeries, start_iso: str, end_iso: str) -> bool:
    """区间内部是否有超阈值缺口（端点相接不算跨越，半开区间）。"""
    return any(g["from"] < end_iso and g["to"] > start_iso
               for g in series.quality.gaps)


# ---------------------------------------------------------------- 区间收益
def _valid_positive(value) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(float(value)) and float(value) > 0
    except (TypeError, ValueError, OverflowError):
        return False


def _align_target(series: NavSeries, target: date, field_name: str):
    """目标日之前最近真实有效净值；超阈值缺口/过远/无效值返回原因。"""
    prior = [p for p in series.points if p.d <= target]
    if not prior:
        return None, {"code": "no_prior",
                      "reason": f"目标日 {target.isoformat()} 之前无真实净值记录"}
    p = prior[-1]
    if p.d == target:
        if not _valid_positive(getattr(p, field_name)):
            return p, {"code": "invalid_endpoint",
                       "reason": f"目标日 {target.isoformat()} 的 {field_name} 缺失或非有限正数"}
        return p, None
    later = [q for q in series.points if q.d > target]
    if later:
        nxt = later[0]
        gap = (nxt.d - p.d).days
        if gap > MAX_GAP_DAYS_FOR_RETURN:
            return p, {"code": "inside_gap",
                       "reason": (f"目标日 {target.isoformat()} 位于 {p.nav_date}~{nxt.nav_date} "
                                  f"的超阈值缺口内（{gap} 天 > {MAX_GAP_DAYS_FOR_RETURN} 天）"),
                       "gap_days": gap,
                       "gap": {"from": p.nav_date, "to": nxt.nav_date, "days": gap}}
    else:
        delta = (target - p.d).days
        if delta > MAX_GAP_DAYS_FOR_RETURN:
            return p, {"code": "stale",
                       "reason": (f"目标日 {target.isoformat()} 距最近真实净值日 {p.nav_date} "
                                  f"已 {delta} 天（> {MAX_GAP_DAYS_FOR_RETURN} 天），"
                                  "无法确认为非交易日，数据不足")}
    if not _valid_positive(getattr(p, field_name)):
        return p, {"code": "invalid_endpoint",
                   "reason": (f"目标日 {target.isoformat()} 之前最近净值日 {p.nav_date} "
                              f"的 {field_name} 缺失或非有限正数")}
    return p, None


def window_return(series: NavSeries, start_iso: str, end_iso: str,
                  *, field_name: str = "acc_nav") -> dict:
    """区间累计收益：目标日遇非交易日取之前最近真实有效净值，并记录实际日期。"""
    method = "aligned_target_nearest_prior_valid_nav"
    try:
        start_target = date.fromisoformat(start_iso)
        end_target = date.fromisoformat(end_iso)
    except ValueError:
        return make_return_result(
            status="insufficient_data", reason="区间日期格式非法",
            requested_start_date=start_iso, requested_end_date=end_iso,
            calculation_method=method, field=field_name)
    if start_target > end_target:
        return make_return_result(
            status="insufficient_data", reason="起始日晚于结束日",
            requested_start_date=start_iso, requested_end_date=end_iso,
            calculation_method=method, field=field_name)

    start_p, start_err = _align_target(series, start_target, field_name)
    end_p, end_err = _align_target(series, end_target, field_name)
    base = dict(requested_start_date=start_iso, requested_end_date=end_iso,
                calculation_method=method, field=field_name)
    if start_err is not None:
        return make_return_result(
            status="insufficient_data",
            reason=f"起点不可用：{start_err['reason']}",
            actual_end_date=end_p.nav_date if end_p else None,
            missing_days=int(start_err.get("gap_days") or 0), **base)
    if end_err is not None:
        return make_return_result(
            status="insufficient_data",
            reason=f"终点不可用：{end_err['reason']}",
            actual_start_date=start_p.nav_date,
            missing_days=int(end_err.get("gap_days") or 0), **base)
    actual_start, actual_end = start_p.nav_date, end_p.nav_date
    if actual_start >= actual_end:
        return make_return_result(
            status="insufficient_data", reason="区间有效净值样本不足 2 个",
            actual_start_date=actual_start, actual_end_date=actual_end,
            sample_count=1, **base)

    pts = [p for p in series.points
           if actual_start <= p.nav_date <= actual_end]
    valid_count = sum(1 for p in pts if _valid_positive(getattr(p, field_name)))
    invalid_count = len(pts) - valid_count
    gaps = [g for g in series.quality.gaps
            if g["from"] < actual_end and g["to"] > actual_start]
    missing_days = sum(int(g.get("days") or 0) for g in gaps)
    out_base = dict(actual_start_date=actual_start, actual_end_date=actual_end,
                    sample_count=valid_count, missing_days=missing_days, **base)
    if series.quality.duplicate_value_conflicts:
        return make_return_result(
            status="insufficient_data",
            reason=(f"净值序列存在 {series.quality.duplicate_value_conflicts} 个"
                    "同日冲突重复记录，不采用第一条蒙混"), **out_base)
    if gaps:
        return make_return_result(
            status="insufficient_data",
            reason=f"区间内存在 {len(gaps)} 处超阈值缺口，不跨越计算",
            gap_count=len(gaps), gaps=gaps[:3], **out_base)
    if invalid_count:
        return make_return_result(
            status="insufficient_data",
            reason=(f"区间内有 {invalid_count} 条 {field_name} 缺失或为非有限/非正数值，"
                    "不忽略缺失后假装区间完整"),
            invalid_value_count=invalid_count, **out_base)

    v0 = float(getattr(start_p, field_name))
    v1 = float(getattr(end_p, field_name))
    ret = v1 / v0 - 1.0
    span_days = (date.fromisoformat(actual_end) - date.fromisoformat(actual_start)).days
    ann = None
    if span_days >= 365:
        ann = annualized_from_return(ret, span_days).get("value")
    return make_return_result(
        status="ok", return_value=round(ret, 8), annualized_return=ann,
        span_days=span_days, start_value=v0, end_value=v1,
        gaps=[], invalid_value_count=0, **out_base)


def annualized_from_return(total_return: float | None, days: int) -> dict:
    """按自然日年化。不足 1 年不年化（返回 None，避免外推）。"""
    if total_return is None or days <= 0:
        return {"value": None, "status": "insufficient_data",
                "reason": "收益或区间无效"}
    if days < 365:
        return {"value": None, "status": "insufficient_data",
                "reason": f"区间仅 {days} 天，不足 1 年不年化",
                "basis": "natural_days"}
    years = days / 365.0
    try:
        ann = (1 + total_return) ** (1 / years) - 1
    except (ValueError, ZeroDivisionError, OverflowError):
        return {"value": None, "status": "insufficient_data",
                "reason": "年化计算失败（收益异常）", "basis": "natural_days"}
    return {"value": round(ann, 8), "status": "ok", "reason": None,
            "basis": "natural_days", "years": round(years, 4)}


# ---------------------------------------------------------------- 滚动窗口
def rolling_windows(series: NavSeries, *, window_days: int,
                    field_name: str = "acc_nav",
                    step_days: int = 30) -> dict:
    """滚动窗口收益序列。

    按 step_days 自然日起一个目标窗口；起点/终点若遇周末或节假日，
    取目标日之前最近真实有效净值，并记录 requested/actual 日期。
    跨越超阈值缺口或区间内含缺失/异常值的窗口跳过并计数。
    """
    pts = [(p.d, getattr(p, field_name)) for p in series.points]
    pts = [(d, v) for d, v in pts if _valid_positive(v)]
    if len(pts) < 2:
        return {"status": "insufficient_data", "reason": "有效净值不足 2 条",
                "windows": [], "valid_count": 0, "skipped_count": 0}
    invalid_dates = {p.nav_date for p in series.points
                     if not _valid_positive(getattr(p, field_name))}
    index = {d: v for d, v in pts}
    first, last = pts[0][0], pts[-1][0]
    results = []
    skipped = 0
    skipped_align = 0
    skipped_gap = 0
    skipped_invalid = 0
    cur = first
    while cur + timedelta(days=window_days) <= last:
        end_target = cur + timedelta(days=window_days)
        start_p, start_err = _align_target(series, cur, field_name)
        end_p, end_err = _align_target(series, end_target, field_name)
        if (start_err is not None or end_err is not None or start_p is None
                or end_p is None or start_p.d >= end_p.d):
            skipped += 1
            skipped_align += 1
        else:
            s_iso, e_iso = start_p.nav_date, end_p.nav_date
            if has_gap_between(series, s_iso, e_iso):
                skipped += 1
                skipped_gap += 1
            elif any(s_iso <= nd <= e_iso for nd in invalid_dates):
                skipped += 1
                skipped_invalid += 1
            else:
                valid_count = sum(
                    1 for p in series.points
                    if s_iso <= p.nav_date <= e_iso
                    and _valid_positive(getattr(p, field_name)))
                ret = index[end_p.d] / index[start_p.d] - 1.0
                results.append({
                    "start_date": s_iso, "end_date": e_iso,
                    "requested_start_date": cur.isoformat(),
                    "requested_end_date": end_target.isoformat(),
                    "actual_start_date": s_iso, "actual_end_date": e_iso,
                    "sample_count": valid_count, "missing_days": 0,
                    "return": round(ret, 8), "return_value": round(ret, 8),
                    "value": round(ret, 8),
                    "calculation_method": "aligned_target_nearest_prior_valid_nav",
                    "field": field_name,
                })
        cur += timedelta(days=step_days)

    if len(results) < MIN_ROLLING_WINDOWS:
        return {"status": "insufficient_data",
                "reason": (f"有效滚动窗口仅 {len(results)} 个，"
                           f"不足 {MIN_ROLLING_WINDOWS} 个"
                           f"（跳过 {skipped} 个）"),
                "windows": results, "valid_count": len(results),
                "skipped_count": skipped, "skipped_align": skipped_align,
                "skipped_gap": skipped_gap, "skipped_invalid": skipped_invalid}

    rets = sorted(r["return"] for r in results)
    n = len(rets)
    positive = sum(1 for r in rets if r > 0)
    median = (rets[n // 2] if n % 2 else (rets[n // 2 - 1] + rets[n // 2]) / 2)
    return {
        "status": "ok", "reason": None,
        "window_days": window_days, "step_days": step_days,
        "windows": results, "valid_count": n, "skipped_count": skipped,
        "skipped_align": skipped_align, "skipped_gap": skipped_gap,
        "skipped_invalid": skipped_invalid,
        "positive_ratio": round(positive / n, 6),
        "median_return": round(median, 8),
        "min_return": round(rets[0], 8),
        "max_return": round(rets[-1], 8),
        "spread": round(rets[-1] - rets[0], 8),
    }


def best_window_dependency(rolling: dict) -> dict:
    """最佳单一窗口依赖度。

    若最佳窗口收益显著高于中位数，说明整体优势可能依赖单个短期窗口。
    """
    if rolling.get("status") != "ok":
        return {"status": "insufficient_data",
                "reason": rolling.get("reason")}
    best = max(rolling["windows"], key=lambda r: r["return"])
    med = rolling["median_return"]
    excess = best["return"] - med
    # 判定阈值：最佳窗口高出中位数 2 倍区间宽度以上 → 高度依赖
    high_dependency = bool(rolling["spread"] > 0
                           and excess > rolling["spread"] * 0.5)
    return {
        "status": "ok",
        "best_window": best,
        "median_return": med,
        "excess_over_median": round(excess, 8),
        "high_dependency": high_dependency,
        "note": ("整体优势可能主要来自单一窗口，需谨慎解读"
                 if high_dependency else "窗口分布相对均匀"),
    }


def exclude_best_window(rolling: dict) -> dict:
    """剔除最佳窗口后的结果，检验结论是否稳健。"""
    if rolling.get("status") != "ok" or rolling["valid_count"] < 2:
        return {"status": "insufficient_data",
                "reason": rolling.get("reason") or "窗口不足"}
    wins = sorted(rolling["windows"], key=lambda r: r["return"])
    trimmed = wins[:-1]
    if not trimmed:
        return {"status": "insufficient_data", "reason": "剔除后无剩余窗口"}
    rets = [r["return"] for r in trimmed]
    return {
        "status": "ok",
        "remaining_count": len(trimmed),
        "median_return": round(sorted(rets)[len(rets) // 2], 8),
        "positive_ratio": round(sum(1 for r in rets if r > 0) / len(rets), 6),
        "changed_sign_from_positive_to_non_positive": (
            rolling["positive_ratio"] > 0.5
            and sum(1 for r in rets if r > 0) / len(rets) <= 0.5),
    }
