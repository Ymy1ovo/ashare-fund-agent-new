"""阶段 3B-9.18：场外基金可配置筛选与可解释研究评分（第一版）。

本模块只消费既有数据质量/收益/风险/同类比较结果，不重新实现收益指标，
不读取未来数据做回测，不生成排名、Alpha、买卖指令或交易信号。

评分采用“原始加权得分 + 可用分制”：
- score 是已可用维度实际得分之和，不把可用维度重新归一化为 100；
- max_available_score 是当前数据条件下可得最高分；
- coverage_ratio = max_available_score / 100；
- 缺失维度 score=None，不赋 0；
- 核心收益维度缺失或覆盖率 < 60% -> insufficient_data（score=None）；
- 覆盖 60%~不足 100% -> provisional（部分原始得分，不归一化）；
- 全部维度可用 -> scored（仍只是研究评分，不是正式投资资格）。
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import sqlite3
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any

from app.database.db import get_connection

# ---------------------------------------------------------------- 公开常量
WEIGHTS = {
    "return": 25,
    "risk_control": 25,
    "stability": 20,
    "peer_relative": 15,
    "data_quality_verifiability": 15,
}

# 货币基金独立口径：不使用净值型收益/回撤/波动率，也不参与净值型同类排名。
MONEY_WEIGHTS = {
    "yield_performance": 40,
    "yield_stability": 25,
    "data_quality_verifiability": 35,
}
SCORE_TOTAL = 100.0
MIN_COVERAGE_RATIO = 0.60
SCORING_VERSION = "3B-9.18.v1"

DIMENSION_LABELS = {
    "return": "中长期收益表现",
    "risk_control": "风险控制与最大回撤",
    "stability": "收益稳定性",
    "peer_relative": "同类相对表现",
    "data_quality_verifiability": "数据质量与可验证性",
    "yield_performance": "货币基金收益表现",
    "yield_stability": "货币基金收益稳定性",
}

TYPE_GROUPS = (
    "股票型基金", "混合型基金", "债券型基金", "指数型基金",
    "QDII基金", "货币基金", "其他无法明确分类",
)

# 绝对量表阈值是研究分档约定，并非收益预测或同类排名；类型只使用对应表。
RETURN_SCALES = {
    "equity_like": {"ret_6m": 0.15, "ret_12m": 0.30, "ret_36m": 0.90},
    "balanced": {"ret_6m": 0.08, "ret_12m": 0.15, "ret_36m": 0.45},
    "bond": {"ret_6m": 0.04, "ret_12m": 0.08, "ret_36m": 0.24},
}
RISK_SCALES = {
    "equity_like": {"max_drawdown": 0.35, "volatility": 0.30},
    "balanced": {"max_drawdown": 0.15, "volatility": 0.15},
    "bond": {"max_drawdown": 0.05, "volatility": 0.06},
}

_BENCHMARK_BLOCKED = {
    "status": "blocked", "benchmark_daily_return": None,
    "blocked_reasons": ["基准数据不可用或未提供"],
    "can_compute_formal_return": False,
}


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    f = float(value)
    return f if math.isfinite(f) else None


def _as_path(db_path: Path | str | None) -> Path | None:
    if db_path is None or isinstance(db_path, Path):
        return db_path
    return Path(db_path)


def _clip(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, float(value)))


def _round(value: Any, digits: int = 4) -> float | None:
    n = _number(value)
    return None if n is None else round(n, digits)


def _peer_key(record: dict) -> str | None:
    pg = record.get("peer_group")
    if isinstance(pg, dict):
        return pg.get("peer_key") or pg.get("key")
    if isinstance(pg, str) and pg:
        return pg
    return None


def _peer_verifiable(record: dict) -> bool:
    meta = record.get("peer_group_meta") or {}
    pg = record.get("peer_group")
    for obj in (meta, pg if isinstance(pg, dict) else {}):
        if obj.get("verifiable_group") is not None:
            return bool(obj.get("verifiable_group"))
    return False


def classify_type_group(record: dict) -> str:
    """把已有产品结构/类型映射为用户要求的类型组；不猜未知类型。"""
    pc = str(record.get("product_class") or "")
    ft = str(record.get("fund_type_l1") or record.get("fund_type") or "")
    if pc == "money_market" or "货币" in ft:
        return "货币基金"
    if pc == "qdii" or "QDII" in ft.upper():
        return "QDII基金"
    if pc in ("ordinary_index", "etf_linked") or "指数" in ft:
        return "指数型基金"
    if pc in ("bond_pure", "bond_mixed") or "债券" in ft:
        return "债券型基金"
    if pc == "active_equity":
        if "股票" in ft:
            return "股票型基金"
        if "混合" in ft:
            return "混合型基金"
        return "其他无法明确分类"
    if pc == "lof":
        sub = str(record.get("investment_subtype") or "")
        if sub == "index":
            return "指数型基金"
        if "股票" in ft:
            return "股票型基金"
        if "混合" in ft:
            return "混合型基金"
        return "其他无法明确分类"
    if "股票" in ft:
        return "股票型基金"
    if "混合" in ft:
        return "混合型基金"
    return "其他无法明确分类"


def _scale_profile(type_group: str) -> str | None:
    if type_group in ("股票型基金", "指数型基金", "QDII基金"):
        return "equity_like"
    if type_group == "混合型基金":
        return "balanced"
    if type_group == "债券型基金":
        return "bond"
    return None


def _unavailable(key: str, weight: float, reason: str, basis: dict) -> dict:
    b = dict(basis)
    b["reason"] = reason
    return {
        "key": key, "label": DIMENSION_LABELS.get(key, key),
        "weight": weight, "max_score": weight,
        "status": "unavailable", "available": False,
        "partial": False,
        "score": None, "reason": reason, "basis": b,
    }


def _ok_dim(key: str, weight: float, score: float, basis: dict, *,
            max_score: float | None = None, status: str = "ok") -> dict:
    effective_max = weight if max_score is None else max_score
    return {
        "key": key, "label": DIMENSION_LABELS.get(key, key),
        "weight": weight, "max_score": effective_max,
        "status": status, "available": True,
        "partial": status == "partial",
        "score": round(score, 4), "reason": None, "basis": basis,
    }


_VERIFIED_CONTINUITY_VALUES = {
    "verified", "continuity_verified", "verified_continuity", "verify",
}


def _continuity_assessment(q: dict) -> dict:
    """区分已验证、未验证与验证证据缺失；未知状态一律不按已验证处理。"""
    raw_status = q.get("continuity_verification") if isinstance(q, dict) else None
    gap_raw = q.get("gap_count_over_threshold") if isinstance(q, dict) else None
    gap_count = None
    if isinstance(gap_raw, bool):
        gap_count = None
    elif isinstance(gap_raw, int) and gap_raw >= 0:
        gap_count = gap_raw
    elif (isinstance(gap_raw, float) and math.isfinite(gap_raw)
          and gap_raw.is_integer() and gap_raw >= 0):
        gap_count = int(gap_raw)
    verified = raw_status is True or (
        isinstance(raw_status, str)
        and raw_status.strip().lower() in _VERIFIED_CONTINUITY_VALUES
    )
    missing_status = raw_status is None or (
        isinstance(raw_status, str) and not raw_status.strip()
    )
    if verified:
        if gap_count is None:
            return {
                "status": "verification_data_missing",
                "raw_status": raw_status,
                "gap_count": None,
                "component": None,
                "included": False,
                "reason": "连续性验证状态已声明已验证，但缺少 gap_count_over_threshold 证据",
            }
        if gap_count == 0:
            return {
                "status": "verified_no_gap",
                "raw_status": raw_status,
                "gap_count": 0,
                "component": 1.0,
                "included": True,
                "reason": "连续性已验证且无超阈值缺口",
            }
        return {
            "status": "verified_with_gap",
            "raw_status": raw_status,
            "gap_count": gap_count,
            "component": _clip(1.0 - gap_count / 3.0),
            "included": True,
            "reason": f"连续性已验证但存在 {gap_count} 个超阈值缺口，连续性子项按缺口下降",
        }
    if missing_status:
        return {
            "status": "verification_data_missing",
            "raw_status": raw_status,
            "gap_count": gap_count,
            "component": None,
            "included": False,
            "reason": "缺少 continuity_verification 验证状态，不能视为已验证",
        }
    return {
        "status": "unverified",
        "raw_status": raw_status,
        "gap_count": gap_count,
        "component": None,
        "included": False,
        "reason": (
            f"连续性状态为 {raw_status!r}，尚未验证；"
            "即使 gap_count_over_threshold=0 也不得按已验证满分计分"
        ),
    }


def _quality_partial_score(weight: float, integrity: float, span_score: float,
                           q: dict) -> tuple[float, float, str, dict]:
    """计算质量分；连续性未验证/证据缺失时排除连续性子项并下调可得最高分。"""
    cont = _continuity_assessment(q)
    if cont["component"] is None:
        score = weight * (0.4 * integrity + 0.3 * span_score)
        return score, round(weight * 0.7, 4), "partial", cont
    score = weight * (
        0.4 * integrity + 0.3 * span_score + 0.3 * cont["component"])
    return score, weight, "ok", cont


def _q(record: dict) -> dict:
    return record.get("quality") or {}


def _ind(record: dict) -> dict:
    return record.get("indicators") or {}


def _node_value(node: dict) -> float | None:
    if not isinstance(node, dict):
        return None
    v = node.get("return_value", node.get("value"))
    return _number(v)


def _nav_quality_problem(record: dict) -> str | None:
    """关键净值质量不合格时，禁止把看似正常的指标用于评分。"""
    q = _q(record)
    ind = _ind(record)
    rows = q.get("rows")
    if not isinstance(rows, int) or rows <= 0:
        return "净值质量摘要缺失或净值记录为 0"
    if (q.get("acc_usable_as_total_return") is False
            or ind.get("acc_usable_as_total_return") is False):
        return ("acc_nav 代理资格不成立/净值质量不合格"
                "（存在缺失、非正、非有限或冲突重复）")
    for field in ("nonpositive_acc", "nonfinite_acc",
                  "duplicate_value_conflicts"):
        if int(q.get(field) or 0) > 0:
            return f"净值质量不合格：{field}>0"
    if int(q.get("null_acc") or 0) > 0:
        return "净值质量不合格：null_acc>0"
    return None


def _dim_return(record: dict, weight: float, profile: str) -> dict:
    rets = _ind(record).get("returns") or {}
    required = ("ret_6m", "ret_12m", "ret_36m")
    values = {}
    dates = {}
    samples = {}
    missing = []
    for key in required:
        node = rets.get(key) or {}
        v = _node_value(node)
        if node.get("status") != "ok" or v is None:
            missing.append(key)
            continue
        values[key] = v
        dates[key] = {
            "actual_start_date": node.get("actual_start_date"),
            "actual_end_date": node.get("actual_end_date"),
        }
        samples[key] = node.get("sample_count")
    scales = RETURN_SCALES.get(profile) or RETURN_SCALES["balanced"]
    basis = {
        "metrics": values,
        "dates": dates,
        "sample_counts": samples,
        "source_paths": {
            k: f"indicators.returns.{k}.return_value" for k in required},
        "source_fields": "acc_nav_cumulative_proxy/return_value（非官方复权总回报）",
        "scales": scales,
        "weights_within_dimension": {"ret_6m": 0.2, "ret_12m": 0.3, "ret_36m": 0.5},
        "formula": (
            "25 × [0.2×clip(ret_6m/scale_6m) + "
            "0.3×clip(ret_12m/scale_12m) + 0.5×clip(ret_36m/scale_36m)]；"
            "绝对量表为研究分档约定，不是未来预测"),
        "missing_windows": missing,
        "not_forecast": True,
    }
    if missing:
        return _unavailable(
            "return", weight,
            "缺少有效收益窗口: " + ", ".join(missing) + "；不把缺失收益当 0 分",
            basis)
    score = weight * (
        0.2 * _clip(values["ret_6m"] / scales["ret_6m"])
        + 0.3 * _clip(values["ret_12m"] / scales["ret_12m"])
        + 0.5 * _clip(values["ret_36m"] / scales["ret_36m"])
    )
    return _ok_dim("return", weight, score, basis)


def _dim_risk(record: dict, weight: float, profile: str) -> dict:
    risk = _ind(record).get("risk") or {}
    mdd = risk.get("max_drawdown") or {}
    vol = risk.get("volatility") or {}
    mdd_v = _number(mdd.get("value"))
    vol_v = _number(vol.get("value"))
    degraded = bool(mdd.get("degraded"))
    complete = mdd.get("complete_interval")
    if complete is False:
        degraded = True
    scales = RISK_SCALES.get(profile) or RISK_SCALES["balanced"]
    basis = {
        "max_drawdown": mdd_v,
        "max_drawdown_status": mdd.get("status"),
        "max_drawdown_degraded": degraded,
        "complete_interval": complete,
        "max_drawdown_degraded_reason": mdd.get("degraded_reason"),
        "invalid_value_count": mdd.get("invalid_value_count"),
        "volatility": vol_v,
        "volatility_annualized": vol.get("annualized"),
        "volatility_status": vol.get("status"),
        "source_paths": {
            "max_drawdown": "indicators.risk.max_drawdown.value",
            "volatility": "indicators.risk.volatility.value",
        },
        "scales": scales,
        "formula": (
            "25 × [0.6×clip(1 − max_drawdown/scale_mdd) + "
            "0.4×clip(1 − annualized_volatility/scale_vol)]；"
            "仅完整区间可用，降级分段结果不得当完整历史最大回撤"),
        "max_drawdown_method": "acc_nav 原值区间最大回撤（未用分红修复）",
    }
    if (mdd.get("status") != "ok" or mdd_v is None or degraded):
        reason = ("最大回撤为分段可观测结果（degraded=True/complete_interval=False），"
                  "不得当作完整历史最大回撤评分" if degraded else
                  "最大回撤不可用（缺少完整有效区间），不给风险评分")
        return _unavailable("risk_control", weight, reason, basis)
    if (vol.get("status") != "ok" or vol_v is None
            or vol.get("annualized") is not True):
        return _unavailable(
            "risk_control", weight,
            "波动率不可用或未年化，不能用未年化波动率替代风险评分",
            basis)
    score = weight * (
        0.6 * _clip(1.0 - mdd_v / scales["max_drawdown"])
        + 0.4 * _clip(1.0 - vol_v / scales["volatility"])
    )
    return _ok_dim("risk_control", weight, score, basis)


def _dim_stability(record: dict, weight: float) -> dict:
    node = ((_ind(record).get("stability") or {})
            .get("rolling_positive_ratio_90d") or {})
    value = _number(node.get("value"))
    samples = node.get("samples")
    basis = {
        "rolling_positive_ratio_90d": value,
        "samples": samples,
        "window_days": node.get("window_days", 90),
        "min_required_samples": 5,
        "source_paths": ["indicators.stability.rolling_positive_ratio_90d.value"],
        "formula": "20 × clip(90 日滚动正收益比例)；有效窗口不足 5 个不评分",
        "note": "基于既有滚动正收益比例；有效窗口不足时不得给出正常评分",
    }
    if (node.get("status") != "ok" or value is None
            or not isinstance(samples, int) or samples < 5):
        return _unavailable(
            "stability", weight,
            "收益稳定性不可用：滚动正收益有效窗口不足 5 个或状态非 ok",
            basis)
    return _ok_dim("stability", weight, weight * _clip(value), basis)


def _dim_peer(record: dict, weight: float, peer_context: dict | None) -> dict:
    peer_key = _peer_key(record)
    type_group = classify_type_group(record)
    basis = {
        "peer_key": peer_key,
        "type_group": type_group,
        "not_alpha": True,
        "excess_return_status": "not_available",
        "note": ("同类相对表现仅为同组共同区间的描述性分位，"
                 "不是 Alpha，不是基准超额收益"),
    }
    if not peer_context:
        return _unavailable(
            "peer_relative", weight,
            "无同类比较上下文或同类共同区间不可用，不给同类相对评分",
            basis)
    ctx_type = peer_context.get("type_group")
    if ctx_type != type_group:
        return _unavailable(
            "peer_relative", weight,
            f"同类比较类型隔离不通过：基金类型 {type_group} 与上下文 {ctx_type} 不一致",
            {**basis, "context_type_group": ctx_type})
    if not peer_context.get("eligible"):
        return _unavailable(
            "peer_relative", weight,
            str(peer_context.get("reason") or "同类比较不满足可用条件"),
            basis)
    ctx_key = peer_context.get("peer_key")
    if peer_key and ctx_key and ctx_key != peer_key:
        return _unavailable(
            "peer_relative", weight,
            f"同类比较组不一致：{peer_key} != {ctx_key}",
            basis)
    common = peer_context.get("common_window") or {}
    if common.get("status") not in (None, "ok"):
        return _unavailable(
            "peer_relative", weight,
            str(common.get("reason") or "同类共同区间不可用"), basis)
    members = peer_context.get("members") or []
    if len(members) < 5 or int(peer_context.get("member_count") or 0) < 5:
        return _unavailable(
            "peer_relative", weight,
            "同类可比成员不足 5 个，仅描述性，不计算同类相对评分", basis)
    parsed = []
    for m in members:
        if not isinstance(m, dict):
            return _unavailable("peer_relative", weight,
                                "同类成员记录格式不可用", basis)
        v = _number(m.get("return_value"))
        sd = m.get("actual_start_date")
        ed = m.get("actual_end_date")
        if (v is None or not sd or not ed or sd == "None" or ed == "None"):
            return _unavailable(
                "peer_relative", weight,
                "同类成员收益或实际采用起止日期不完整，阻断同类相对评分", basis)
        parsed.append((m, v, sd, ed))
    ranges = {(x[2], x[3]) for x in parsed}
    if len(ranges) != 1:
        return _unavailable(
            "peer_relative", weight,
            "同类成员实际采用起止日期不一致，阻断同类相对评分；不做跨区间比较",
            {**basis, "member_actual_ranges": sorted(ranges)})
    own_id = record.get("fund_id")
    own = next((x for x in parsed if x[0].get("fund_id") == own_id), None)
    if own is None:
        return _unavailable(
            "peer_relative", weight,
            "当前基金不在同类可比成员中，不给同类相对评分", basis)
    values = sorted(x[1] for x in parsed)
    n = len(values)
    better_or_equal = sum(1 for x in values if x <= own[1])
    percentile = _clip((better_or_equal - 1) / (n - 1)) if n > 1 else 0.0
    common_sd, common_ed = next(iter(ranges))
    basis.update({
        "members": [
            {"fund_id": x[0].get("fund_id"),
             "return_value": round(x[1], 8),
             "actual_start_date": x[2],
             "actual_end_date": x[3]}
            for x in parsed
        ],
        "member_count": len(parsed),
        "fund_return_value": round(own[1], 8),
        "actual_start_date": common_sd,
        "actual_end_date": common_ed,
        "common_window": {
            "date_min": common.get("date_min"),
            "date_max": common.get("date_max"),
            "span_days": common.get("span_days"),
        },
        "percentile_ascending": round(percentile, 6),
        "formula": (
            "15 × percentile（= (组内收益 ≤ 本基金收益的成员数 − 1)/(n−1)）；"
            "仅在相同 peer_key、相同类型、≥5 个成员且实际起止日期完全一致的"
            "共同区间上计算；不是 Alpha/超额收益"),
        "source_paths": ["peer_context.members", "indicators.returns/peer window"],
    })
    return _ok_dim("peer_relative", weight, weight * percentile, basis)


def _dim_nav_quality(record: dict, weight: float) -> dict:
    q = _q(record)
    rows = q.get("rows")
    dmin, dmax = q.get("date_min"), q.get("date_max")
    basis = {
        "rows": rows, "date_min": dmin, "date_max": dmax,
        "source_paths": ["quality.rows", "quality.date_min", "quality.date_max",
                         "quality.continuity_verification",
                         "quality.gap_count_over_threshold"],
        "note": "质量分只衡量已知字段完整性/历史跨度/缺口；连续性 cannot_verify，"
                "不是 PIT 验证或正式投资研究资格",
        "continuity_verification": q.get("continuity_verification"),
        "pit_verified": False,
        "formal_research_qualified": False,
    }
    if not isinstance(rows, int) or rows <= 0 or not dmin or not dmax:
        return _unavailable("data_quality_verifiability", weight,
                            "净值质量摘要缺失，无法评估数据质量", basis)
    try:
        span_days = (date.fromisoformat(str(dmax))
                     - date.fromisoformat(str(dmin))).days
    except (TypeError, ValueError):
        return _unavailable("data_quality_verifiability", weight,
                            "净值日期范围非法", basis)
    issue_fields = (
        "null_unit", "null_acc", "nonpositive_unit", "nonpositive_acc",
        "nonfinite_unit", "nonfinite_acc", "duplicate_value_conflicts",
    )
    issues = {f: int(q.get(f) or 0) for f in issue_fields}
    total_issues = sum(issues.values())
    integrity = _clip(1.0 - total_issues / max(2 * rows, 1))
    span_score = _clip(span_days / 1095.0)
    score, effective_max, dim_status, cont = _quality_partial_score(
        weight, integrity, span_score, q)
    basis.update({
        "span_days": span_days,
        "issue_counts": issues,
        "total_issues": total_issues,
        "gap_count_over_threshold": cont["gap_count"],
        "max_gap_days": q.get("max_gap_days"),
        "duplicate_dates": q.get("duplicate_dates"),
        "continuity_status": cont["status"],
        "continuity_component_included": cont["included"],
        "continuity_reason": cont["reason"],
        "excluded_components": [] if cont["included"] else ["continuity"],
        "partial": dim_status == "partial",
        "effective_max_score": effective_max,
        "components": {
            "integrity": round(integrity, 6),
            "history_span": round(span_score, 6),
            "continuity": (None if cont["component"] is None
                           else round(cont["component"], 6)),
        },
        "formula": (
            f"{weight:g} × [0.4×integrity + 0.3×clip(span_days/1095)"
            + (" + 0.3×continuity]；连续性仅在 verified 时计分："
               "无缺口=1，已验证有缺口=clip(1−gap_count/3)"
               if cont["included"] else
               "]；连续性未验证/证据缺失不计分，"
               f"实际可得最高 {effective_max:g} 分，未重新归一化")
            + "；integrity=clip(1−issue_count/(2×rows))"),
    })
    return _ok_dim("data_quality_verifiability", weight, score, basis,
                   max_score=effective_max, status=dim_status)


def _dim_money_yield(stats: dict, weight: float) -> dict:
    n1 = stats.get("cumulative_per_10k_近1年") or {}
    n3 = stats.get("cumulative_per_10k_近3年") or {}
    r1, r3 = _number(n1.get("as_return_pct")), _number(n3.get("as_return_pct"))
    basis = {
        "source_paths": [
            "indicators.stats.cumulative_per_10k_近1年.as_return_pct",
            "indicators.stats.cumulative_per_10k_近3年.as_return_pct",
        ],
        "one_year_as_return_pct": r1, "three_year_as_return_pct": r3,
        "one_year_status": n1.get("status"), "three_year_status": n3.get("status"),
        "sample_days": {"one_year": n1.get("sample_days"),
                        "three_year": n3.get("sample_days")},
        "scales_pct": {"one_year": 3.0, "three_year": 9.0},
        "formula": (
            "40 × [0.6×clip(1年万份收益累计折算%/3.0) + "
            "0.4×clip(3年累计折算%/9.0)]；"
            "金额累加/10000 是近似折算，未计复利，不是官方收益率"),
        "note": "货币基金独立口径，不使用 unit_nav/acc_nav，不与净值型基金比较",
    }
    if n1.get("status") != "ok" or n3.get("status") != "ok" \
            or r1 is None or r3 is None:
        return _unavailable(
            "yield_performance", weight,
            "缺少有效的近1年/近3年每万份收益累计，不给货币基金收益评分",
            basis)
    score = weight * (0.6 * _clip(r1 / 3.0) + 0.4 * _clip(r3 / 9.0))
    return _ok_dim("yield_performance", weight, score, basis)


def _dim_money_stability(stats: dict, weight: float) -> dict:
    node = stats.get("seven_day_annual") or {}
    mean, low, high = (_number(node.get("mean")),
                       _number(node.get("min")), _number(node.get("max")))
    basis = {
        "source_paths": ["indicators.stats.seven_day_annual.min",
                         "indicators.stats.seven_day_annual.max",
                         "indicators.stats.seven_day_annual.mean"],
        "seven_day_annual": {"mean": mean, "min": low, "max": high,
                             "latest": node.get("latest"),
                             "sample_days": node.get("sample_days")},
        "spread_pct_points": None if low is None or high is None else round(high - low, 6),
        "scale_pct_points": 3.0,
        "formula": "25 × clip(1 − (7日年化max−min)/3.0)；7日年化为参考值，不是承诺收益",
    }
    if node.get("status") != "ok" or mean is None or low is None or high is None:
        return _unavailable(
            "yield_stability", weight,
            "7日年化区间统计不可用，不给货币基金稳定性评分", basis)
    if high < low:
        return _unavailable("yield_stability", weight,
                            "7日年化区间异常（max<min）", basis)
    spread = high - low
    score = weight * _clip(1.0 - spread / 3.0)
    return _ok_dim("yield_stability", weight, score, basis)


def _dim_money_quality(record: dict, weight: float) -> dict:
    q = _q(record)
    rows = q.get("rows")
    dmin, dmax = q.get("date_min"), q.get("date_max")
    basis = {
        "rows": rows, "date_min": dmin, "date_max": dmax,
        "source_paths": ["quality.rows", "quality.date_min", "quality.date_max",
                         "quality.null_per_10k", "quality.null_seven_day",
                         "quality.continuity_verification",
                         "quality.gap_count_over_threshold"],
        "note": "货币基金数据质量分；只衡量万份收益/7日年化记录完整性，"
                "不是 PIT 验证或正式投资研究资格",
        "continuity_verification": q.get("continuity_verification"),
        "pit_verified": False,
        "formal_research_qualified": False,
    }
    if not isinstance(rows, int) or rows <= 0 or not dmin or not dmax:
        return _unavailable("data_quality_verifiability", weight,
                            "货币基金质量摘要缺失", basis)
    try:
        span_days = (date.fromisoformat(str(dmax))
                     - date.fromisoformat(str(dmin))).days
    except (TypeError, ValueError):
        return _unavailable("data_quality_verifiability", weight,
                            "货币基金日期范围非法", basis)
    nulls = int(q.get("null_per_10k") or 0) + int(q.get("null_seven_day") or 0)
    integrity = _clip(1.0 - nulls / max(2 * rows, 1))
    span_score = _clip(span_days / 1095.0)
    score, effective_max, dim_status, cont = _quality_partial_score(
        weight, integrity, span_score, q)
    basis.update({
        "span_days": span_days, "null_per_10k": q.get("null_per_10k"),
        "null_seven_day": q.get("null_seven_day"),
        "gap_count_over_threshold": cont["gap_count"],
        "max_gap_days": q.get("max_gap_days"),
        "continuity_status": cont["status"],
        "continuity_component_included": cont["included"],
        "continuity_reason": cont["reason"],
        "excluded_components": [] if cont["included"] else ["continuity"],
        "partial": dim_status == "partial",
        "effective_max_score": effective_max,
        "components": {
            "integrity": round(integrity, 6),
            "history_span": round(span_score, 6),
            "continuity": (None if cont["component"] is None
                           else round(cont["component"], 6)),
        },
        "formula": (
            f"{weight:g} × [0.4×integrity + 0.3×clip(span_days/1095)"
            + (" + 0.3×continuity]；连续性仅在 verified 时计分："
               "无缺口=1，已验证有缺口=clip(1−gap_count/3)"
               if cont["included"] else
               "]；连续性未验证/证据缺失不计分，"
               f"实际可得最高 {effective_max:g} 分，未重新归一化")
            + "；integrity=clip(1−(null_per_10k+null_seven_day)/(2×rows))"),
    })
    return _ok_dim("data_quality_verifiability", weight, score, basis,
                   max_score=effective_max, status=dim_status)


def _benchmark_available(record: dict) -> bool:
    bc = record.get("benchmark_compute") or {}
    status = bc.get("status")
    if status not in ("computable", "ok"):
        return False
    # 兼容 assess_fund_benchmark 的 sample_result 结构与简化输入
    daily = bc.get("benchmark_daily_return")
    if daily is None and isinstance(bc.get("sample_result"), dict):
        daily = bc["sample_result"].get("benchmark_daily_return")
    return _number(daily) is not None


def _key_metrics(record: dict, money: bool = False) -> dict:
    if money:
        stats = _ind(record).get("stats") or {}
        return {
            "money_yield": {
                "rows": stats.get("rows"), "date_min": stats.get("date_min"),
                "date_max": stats.get("date_max"),
                "per_10k_yield": stats.get("per_10k_yield"),
                "seven_day_annual": stats.get("seven_day_annual"),
                "cumulative_per_10k_近1年": stats.get("cumulative_per_10k_近1年"),
                "cumulative_per_10k_近3年": stats.get("cumulative_per_10k_近3年"),
            },
            "nav_metrics_not_applicable": True,
        }
    ind = _ind(record)
    rets = ind.get("returns") or {}
    out_rets = {}
    for key in ("ret_1m", "ret_3m", "ret_6m", "ret_12m", "ret_36m",
                "ret_since_inception"):
        node = rets.get(key) or {}
        out_rets[key] = {
            "status": node.get("status"),
            "return_value": _node_value(node),
            "actual_start_date": node.get("actual_start_date"),
            "actual_end_date": node.get("actual_end_date"),
            "sample_count": node.get("sample_count"),
            "reason": node.get("reason"),
        }
    ann = ind.get("annualized_return") or {}
    risk = ind.get("risk") or {}
    mdd = risk.get("max_drawdown") or {}
    vol = risk.get("volatility") or {}
    stability = ((ind.get("stability") or {})
                 .get("rolling_positive_ratio_90d") or {})
    return {
        "returns": out_rets,
        "annualized_return": {
            "status": ann.get("status"),
            "return_value": _number(ann.get("return_value")),
            "annualized_return": _number(ann.get("annualized_return", ann.get("value"))),
            "actual_start_date": ann.get("actual_start_date"),
            "actual_end_date": ann.get("actual_end_date"),
        },
        "max_drawdown": {
            "status": mdd.get("status"), "value": _number(mdd.get("value")),
            "degraded": bool(mdd.get("degraded")),
            "complete_interval": mdd.get("complete_interval"),
            "invalid_value_count": mdd.get("invalid_value_count"),
            "reason": mdd.get("reason") or mdd.get("degraded_reason"),
        },
        "volatility": {
            "status": vol.get("status"), "value": _number(vol.get("value")),
            "annualized": vol.get("annualized"),
        },
        "stability": {
            "rolling_positive_ratio_90d": {
                "status": stability.get("status"),
                "value": _number(stability.get("value")),
                "samples": stability.get("samples"),
            }
        },
        "acc_usable_as_total_return": ind.get("acc_usable_as_total_return"),
        "return_basis": ind.get("return_basis"),
    }


def _base_result(record: dict, type_group: str, *, profile: str) -> dict:
    q = _q(record)
    money = profile == "money_market_v1"
    b = {
        "fund_id": record.get("fund_id"),
        "fund_code": record.get("fund_code"),
        "fund_name": record.get("fund_name"),
        "share_code": record.get("share_code"),
        "share_name": record.get("share_name"),
        "product_class": record.get("product_class"),
        "investment_subtype": record.get("investment_subtype"),
        "fund_type_l1": record.get("fund_type_l1"),
        "type_group": type_group,
        "peer_group": _peer_key(record),
        "is_money_fund": bool(money or type_group == "货币基金"),
        "scoring_profile": profile,
        "scoring_version": SCORING_VERSION,
        "weights_total": SCORE_TOTAL,
        "score_scale": "0-100 raw weighted points (not renormalized)",
        "score_is_normalized": False,
        "ranking_generated": False,
        "investment_advice": False,
        "is_forecast": False,
        "formal_research_qualified": False,
        "excess_return_status": "not_available",
        "excess_return": None,
        "excess_return_reason": (
            "本轮不计算基准超额收益：无可用/经证据验证的基准序列；"
            "同类相对分位不是 Alpha，不能替代超额收益"),
        "benchmark_data_available": _benchmark_available(record),
        "benchmark_data_status": (record.get("benchmark_compute") or {}).get("status"),
        "data_dates": {"date_min": q.get("date_min"), "date_max": q.get("date_max")},
        "key_metrics": _key_metrics(record, money=money),
        "uses_nav_metrics": not money,
        "returns_metrics_applicable": not money,
        "readiness": {
            "ready_for_research_scoring": True,
            "ready_for_backtest": False,
            "ready_for_formal_ranking": False,
            "formal_research_qualified": False,
            "ready_for_formal_ranking_note": (
                "研究评分≠正式排名/投资资格；PIT、连续性与基准证据未全部验证"),
        },
    }
    return b


def _finalize(base: dict, dims: dict, weights: dict, *,
              core_key: str, money: bool = False) -> dict:
    total = float(sum(weights.values()))
    unavailable = [k for k in weights
                   if dims.get(k, {}).get("status") == "unavailable"]
    unavailable_reasons = {
        k: dims[k].get("reason") for k in unavailable}
    partial_dims = [d for d in dims.values() if d.get("status") == "partial"]
    available_dims = [d for d in dims.values()
                      if d.get("status") in ("ok", "partial")]
    max_available = round(sum(
        d.get("max_score", d["weight"]) for d in available_dims), 4)
    coverage = round(max_available / total, 6) if total else 0.0
    core_ok = dims.get(core_key, {}).get("status") in ("ok", "partial")
    all_ok = not unavailable and not partial_dims
    if all_ok:
        status = "scored"
        score = round(sum(d["score"] for d in available_dims), 4)
    elif core_ok and coverage >= MIN_COVERAGE_RATIO:
        status = "provisional"
        score = round(sum(d["score"] for d in available_dims), 4)
    else:
        status = "insufficient_data"
        score = None
    limitations = []
    for k in unavailable:
        limitations.append(f"{k} 不可用：{unavailable_reasons[k]}")
    for d in partial_dims:
        basis = d.get("basis") or {}
        reason = basis.get("continuity_reason") or "该维度仅部分可计分"
        limitations.append(
            f"{d['key']} 部分计分：{reason}；"
            f"实际可得最高 {d.get('max_score', d['weight'])} 分，"
            f"完整权重 {d['weight']} 分中未验证部分未计入 max_available_score，"
            "未重新归一化")
    if money:
        limitations.extend([
            "货币基金独立评分：不使用 unit_nav/acc_nav，不与净值型基金比较收益、回撤或波动率",
            "每万份收益累计/10000 为近似折算金额口径，7日年化为参考值，不是官方已实现收益或承诺收益",
        ])
    else:
        limitations.extend([
            "收益口径为 acc_nav_cumulative_proxy（非官方复权总回报）；分红记录不完整，未用分红修复历史收益",
            "规模为平台观测日期数据（C 级，非 PIT）；支付宝可购买状态 unknown",
        ])
    _qbasis = (dims.get("data_quality_verifiability") or {}).get("basis") or {}
    _cont_status = _qbasis.get("continuity_status")
    if _cont_status == "unverified":
        limitations.append(
            "连续性尚未验证：连续性子项不计分，数据质量维度按部分计分")
    elif _cont_status == "verification_data_missing":
        limitations.append(
            "连续性验证数据缺失：连续性子项不计分，数据质量维度按部分计分")
    elif _cont_status == "verified_with_gap":
        limitations.append(
            "连续性已验证但存在超阈值缺口：连续性子项已按缺口下降计分")
    elif _cont_status == "verified_no_gap":
        limitations.append(
            "连续性已验证且无超阈值缺口；PIT/历史时点可得性仍未验证")
    limitations.extend([
        "PIT/历史时点可得性未验证；本评分不是正式投资研究资格",
        "历史描述性研究评分不代表未来表现，不是排名、Alpha、买入/卖出指令或资金分配",
    ])
    if not base["benchmark_data_available"]:
        limitations.append(
            "基准数据不可用/受阻：未计算基准超额收益，同类相对表现不替代基准超额收益")
    if unavailable or partial_dims:
        limitations.append(
            "未对可用维度重新归一化为100分；score 仅为当前可用维度原始得分之和")
    base.update({
        "weights": dict(weights),
        "dimension_count": len(weights),
        "available_dimension_count": len(available_dims),
        "partial_dimension_count": len(partial_dims),
        "dimension_scores": dims,
        "unavailable_dimensions": unavailable,
        "unavailable_reasons": unavailable_reasons,
        "max_available_score": max_available,
        "coverage_ratio": coverage,
        "min_coverage_ratio": MIN_COVERAGE_RATIO,
        "score": score,
        "score_is_normalized": False,
        "score_out_of": total,
        "scoring_status": status,
        "limitations": limitations,
    })
    strengths, risks = _explain(base, dims, status)
    base["strengths"] = strengths
    base["risks"] = risks
    return base


def _explain(base: dict, dims: dict, status: str) -> tuple[list[str], list[str]]:
    strengths, risks = [], []
    for key, d in dims.items():
        if d["status"] not in ("ok", "partial") or d["weight"] <= 0:
            continue
        denom = d.get("max_score") or d["weight"]
        ratio = (d["score"] or 0.0) / denom if denom else 0.0
        if ratio >= 0.70:
            label = {
                "return": "中长期收益维度处于本类型绝对量表较高区间（历史描述，不预测未来）",
                "risk_control": "最大回撤/年化波动率处于本类型绝对量表较稳健区间",
                "stability": "90日滚动正收益比例较高（有效窗口≥5）",
                "peer_relative": "同组共同区间相对表现位于较高分位（仅描述，不是Alpha）",
                "data_quality_verifiability": (
                    "已知完整性/历史跨度子项得分较高（连续性未验证，未按满分计）"
                    if d["status"] == "partial" else
                    "净值完整性/历史跨度/连续性数据质量较高"),
                "yield_performance": "近1年/近3年万份收益累计在货币基金绝对量表较高（金额近似口径）",
                "yield_stability": "7日年化区间较集中",
            }.get(key)
            if label:
                strengths.append(label)
        elif ratio < 0.40:
            label = {
                "return": "中长期收益绝对量表得分偏低（历史收益不等于未来差，仅描述）",
                "risk_control": "回撤/波动风险绝对量表得分偏低",
                "stability": "滚动正收益比例偏低",
                "peer_relative": "同组共同区间相对表现位于较低分位（非Alpha）",
                "data_quality_verifiability": "净值数据质量绝对量表得分偏低",
                "yield_performance": "近1年/近3年万份收益累计绝对量表得分偏低",
                "yield_stability": "7日年化区间波动较大",
            }.get(key)
            if label:
                risks.append(label)
    for k in base.get("unavailable_dimensions", []):
        risks.append(f"{DIMENSION_LABELS.get(k, k)}不可用：{base['unavailable_reasons'].get(k)}")
    risks.append("PIT/历史连续性未验证；研究评分不等于正式投资资格，也不代表未来收益")
    if not base.get("benchmark_data_available", False):
        risks.append("基准不可用：未计算超额收益；同类相对表现不是Alpha")
    return strengths, risks


def _unclassified(record: dict) -> dict:
    profile = "unclassified"
    base = _base_result(record, "其他无法明确分类", profile=profile)
    base["weights"] = dict(WEIGHTS)
    base["dimension_count"] = len(WEIGHTS)
    base["available_dimension_count"] = 0
    base["unavailable_dimensions"] = list(WEIGHTS)
    base["unavailable_reasons"] = {
        k: "无法确认基金类型，不能自动归入评分组" for k in WEIGHTS}
    base["max_available_score"] = 0.0
    base["coverage_ratio"] = 0.0
    base["score"] = None
    base["scoring_status"] = "insufficient_data"
    base["score_is_normalized"] = False
    base["score_out_of"] = 100.0
    base["limitations"] = [
        "无法确认基金类型：不自动归入股票/混合/债券/指数/QDII/货币评分组",
        "类型未知属数据不足，不当作表现差；不生成研究评分",
        "PIT/历史时点可得性未验证；本评分不是正式投资资格或买卖建议",
    ]
    base["strengths"] = []
    base["risks"] = ["基金类型无法明确分类，暂不能评分"]
    base["dimension_scores"] = {
        k: _unavailable(k, w, "无法确认基金类型，不能自动归入评分组",
                        {"type_group": "其他无法明确分类",
                         "source_paths": ["fund_type_l1", "product_class"]})
        for k, w in WEIGHTS.items()
    }
    return base


def _score_money(record: dict, type_group: str = "货币基金") -> dict:
    base = _base_result(record, type_group, profile="money_market_v1")
    ind = _ind(record)
    stats = ind.get("stats") or {}
    if ind.get("uses_unit_nav") is True or (
            ind.get("nav_kind") not in (None, "money_yield")):
        dims = {
            "yield_performance": _unavailable(
                "yield_performance", MONEY_WEIGHTS["yield_performance"],
                "货币基金指标口径异常，不使用净值型指标",
                {"source_paths": ["indicators.nav_kind", "indicators.uses_unit_nav"]}),
            "yield_stability": _unavailable(
                "yield_stability", MONEY_WEIGHTS["yield_stability"],
                "货币基金指标口径异常", {}),
            "data_quality_verifiability": _dim_money_quality(
                record, MONEY_WEIGHTS["data_quality_verifiability"]),
        }
    else:
        dims = {
            "yield_performance": _dim_money_yield(
                stats, MONEY_WEIGHTS["yield_performance"]),
            "yield_stability": _dim_money_stability(
                stats, MONEY_WEIGHTS["yield_stability"]),
            "data_quality_verifiability": _dim_money_quality(
                record, MONEY_WEIGHTS["data_quality_verifiability"]),
        }
    return _finalize(base, dims, MONEY_WEIGHTS,
                     core_key="yield_performance", money=True)


def score_fund(record: dict, *, peer_context: dict | None = None,
               config: dict | None = None) -> dict:
    """对单只基金（本体/代表份额 record）计算可解释研究评分。"""
    type_group = classify_type_group(record)
    if type_group == "其他无法明确分类":
        return _unclassified(record)
    if type_group == "货币基金" or record.get("is_money_fund") is True:
        return _score_money(record, type_group)
    profile = _scale_profile(type_group) or "balanced"
    base = _base_result(record, type_group, profile="net_value_v1")
    problem = _nav_quality_problem(record)
    if problem:
        dims = {}
        for key, weight in WEIGHTS.items():
            if key == "data_quality_verifiability":
                dims[key] = _dim_nav_quality(record, weight)
            else:
                dims[key] = _unavailable(
                    key, weight, "净值质量不合格：" + problem,
                    {"source_paths": ["quality", "indicators"],
                     "quality_problem": problem})
    else:
        dims = {
            "return": _dim_return(record, WEIGHTS["return"], profile),
            "risk_control": _dim_risk(record, WEIGHTS["risk_control"], profile),
            "stability": _dim_stability(record, WEIGHTS["stability"]),
            "peer_relative": _dim_peer(record, WEIGHTS["peer_relative"], peer_context),
            "data_quality_verifiability": _dim_nav_quality(
                record, WEIGHTS["data_quality_verifiability"]),
        }
    return _finalize(base, dims, WEIGHTS, core_key="return", money=False)


def score_funds(records: list[dict], *, peer_contexts: dict | None = None,
                config: dict | None = None) -> dict:
    """批量评分；不跨类型排名，结果保持输入顺序。"""
    peer_contexts = peer_contexts or {}
    results = [score_fund(rec, peer_context=peer_contexts.get(rec.get("fund_id")),
                          config=config) for rec in records]
    summary = {"total": len(results), "scored": 0, "provisional": 0,
               "insufficient_data": 0}
    by_type: dict[str, dict] = {}
    for r in results:
        st = r["scoring_status"]
        summary[st] = summary.get(st, 0) + 1
        t = by_type.setdefault(r["type_group"], {
            "total": 0, "scored": 0, "provisional": 0,
            "insufficient_data": 0})
        t["total"] += 1
        t[st] = t.get(st, 0) + 1
    return {
        "results": results,
        "summary": summary,
        "summary_by_type_group": by_type,
        "weights": dict(WEIGHTS),
        "money_weights": dict(MONEY_WEIGHTS),
        "weights_total": SCORE_TOTAL,
        "cross_type_comparison_allowed": False,
        "ranking_generated": False,
        "investment_advice": False,
        "is_forecast": False,
        "formal_research_qualified": False,
        "readiness": {"ready_for_backtest": False,
                      "ready_for_formal_ranking": False,
                      "benchmark_fully_reproducible": False},
    }


# ================================================================ 筛选
_CONFIG_DEFAULT = {
    "product_classes": None,
    "type_groups": None,
    "investment_subtypes": None,
    "established_before": None,
    "min_history_days": None,
    "min_nav_rows": None,
    "require_quality_ok": False,
    "return_min": None,
    "return_max": None,
    "annualized_min": None,
    "annualized_max": None,
    "max_drawdown_max": None,
    "volatility_max": None,
    "stability_min": None,
    "require_peer_available": False,
    "require_benchmark_available": False,
    "aum_min": None,
    "aum_max": None,
    "min_aum_credibility": None,
    "require_aum_point_in_time": False,
    "require_subscription_known": False,
    "purchase_status_allowed": None,
    "redeem_status_allowed": None,
    "require_alipay_known": False,
}


def _cond(name: str, label: str, status: str, *, actual: Any = None,
          expected: Any = None, source: Any = None, reason: str | None = None) -> dict:
    return {"name": name, "label": label, "status": status,
            "actual": actual, "expected": expected, "source": source,
            "reason": reason}


def _check_threshold(name: str, label: str, value: float | None,
                     threshold: Any, *, kind: str = "min") -> dict:
    if value is None:
        return _cond(name, label, "insufficient_data", actual=None,
                     expected={"kind": kind, "value": threshold},
                     reason="所需指标缺失或不可用，暂时无法判断")
    ok = value >= threshold if kind == "min" else value <= threshold
    return _cond(name, label, "pass" if ok else "fail",
                 actual=value, expected={"kind": kind, "value": threshold},
                 reason=None if ok else f"实际值 {value} 不满足 {kind} {threshold}")


def _metric_screen(record: dict, metric: str, kind: str, threshold: Any) -> dict:
    if metric == "annualized_return":
        node = _ind(record).get("annualized_return") or {}
        value = _number(node.get("annualized_return", node.get("value")))
        source = "indicators.annualized_return.value"
    elif metric == "stability":
        node = ((_ind(record).get("stability") or {})
                .get("rolling_positive_ratio_90d") or {})
        samples = node.get("samples")
        value = _number(node.get("value")) if (
            node.get("status") == "ok" and isinstance(samples, int)
            and samples >= 5) else None
        source = "indicators.stability.rolling_positive_ratio_90d.value"
    elif metric in ("max_drawdown", "volatility"):
        risk = _ind(record).get("risk") or {}
        node = risk.get(metric) or {}
        if metric == "max_drawdown":
            value = _number(node.get("value"))
            if node.get("status") != "ok" or node.get("degraded") \
                    or node.get("complete_interval") is False:
                value = None
            source = "indicators.risk.max_drawdown.value"
        else:
            value = _number(node.get("value")) if (
                node.get("status") == "ok"
                and node.get("annualized") is True) else None
            source = "indicators.risk.volatility.value"
    else:
        node = (_ind(record).get("returns") or {}).get(metric) or {}
        value = _node_value(node) if node.get("status") == "ok" else None
        source = f"indicators.returns.{metric}.return_value"
    if metric.startswith("ret_"):
        name = f"return_{kind}.{metric}"
    elif metric == "annualized_return":
        name = f"annualized_{kind}"
    elif metric == "max_drawdown":
        name = "max_drawdown_max"
    elif metric == "volatility":
        name = "volatility_max"
    elif metric == "stability":
        name = "stability_min"
    else:
        name = f"{kind}_{metric}"
    return _check_threshold(name, f"{metric} {kind}",
                            value, threshold, kind=kind)


def _quality_ok(record: dict) -> bool | None:
    q = _q(record)
    if not isinstance(q.get("rows"), int) or q.get("rows") <= 0:
        return None
    if record.get("is_money_fund") is True or classify_type_group(record) == "货币基金":
        bad = int(q.get("null_per_10k") or 0) + int(q.get("null_seven_day") or 0)
        return bad == 0 and int(q.get("gap_count_over_threshold") or 0) == 0
    return _nav_quality_problem(record) is None


def screen_fund(record: dict, config: dict | None = None,
                *, peer_context: dict | None = None) -> dict:
    """按配置逐项筛选；数据不足返回 insufficient_data，不判表现差。"""
    cfg = dict(_CONFIG_DEFAULT)
    cfg.update(config or {})
    type_group = classify_type_group(record)
    conditions = []
    for key, label in (("product_classes", "基金产品类别"),
                       ("type_groups", "基金类型"),
                       ("investment_subtypes", "投资子类型")):
        allowed = cfg.get(key)
        if allowed is None:
            continue
        allowed = list(allowed) if not isinstance(allowed, str) else [allowed]
        if key == "type_groups":
            actual = type_group
        elif key == "product_classes":
            actual = record.get("product_class")
        else:
            actual = record.get("investment_subtype")
        if not actual or (key == "type_groups" and actual == "其他无法明确分类"):
            conditions.append(_cond(key, label, "insufficient_data", actual=actual,
                                    expected=allowed,
                                    reason="类型/子类型未知，不能自动归组"))
        else:
            ok = actual in allowed
            conditions.append(_cond(key, label, "pass" if ok else "fail",
                                    actual=actual, expected=allowed,
                                    reason=None if ok else f"{actual} 不在允许集合"))
    if cfg.get("established_before"):
        est = record.get("established_date")
        if not est:
            conditions.append(_cond("established_before", "成立时间",
                                    "insufficient_data", actual=None,
                                    expected=cfg["established_before"],
                                    reason="成立日期未知"))
        else:
            ok = str(est) <= str(cfg["established_before"])
            conditions.append(_cond("established_before", "成立时间",
                                    "pass" if ok else "fail", actual=est,
                                    expected=f"<= {cfg['established_before']}"))
    q = _q(record)
    if cfg.get("min_history_days") is not None:
        try:
            span = (date.fromisoformat(str(q.get("date_max")))
                    - date.fromisoformat(str(q.get("date_min")))).days
            value = span
        except (TypeError, ValueError):
            value = None
        conditions.append(_check_threshold(
            "min_history_days", "历史数据长度（自然日）", value,
            cfg["min_history_days"], kind="min"))
    if cfg.get("min_nav_rows") is not None:
        rows = q.get("rows") if isinstance(q.get("rows"), int) else None
        conditions.append(_check_threshold(
            "min_nav_rows", "净值记录数", rows, cfg["min_nav_rows"], kind="min"))
    if cfg.get("require_quality_ok"):
        qok = _quality_ok(record)
        conditions.append(_cond(
            "require_quality_ok", "净值数据质量",
            "pass" if qok is True else ("fail" if qok is False
                                         else "insufficient_data"),
            actual=qok, expected=True,
            reason=("数据质量合格" if qok is True else
                    ("数据质量不合格" if qok is False else "质量摘要缺失"))))
    for metric, threshold in (cfg.get("return_min") or {}).items():
        conditions.append(_metric_screen(record, metric, "min", threshold))
    for metric, threshold in (cfg.get("return_max") or {}).items():
        conditions.append(_metric_screen(record, metric, "max", threshold))
    if cfg.get("annualized_min") is not None:
        conditions.append(_metric_screen(record, "annualized_return", "min",
                                         cfg["annualized_min"]))
    if cfg.get("annualized_max") is not None:
        conditions.append(_metric_screen(record, "annualized_return", "max",
                                         cfg["annualized_max"]))
    if cfg.get("max_drawdown_max") is not None:
        conditions.append(_metric_screen(record, "max_drawdown", "max",
                                         cfg["max_drawdown_max"]))
    if cfg.get("volatility_max") is not None:
        conditions.append(_metric_screen(record, "volatility", "max",
                                         cfg["volatility_max"]))
    if cfg.get("stability_min") is not None:
        conditions.append(_metric_screen(record, "stability", "min",
                                         cfg["stability_min"]))
    if cfg.get("require_peer_available"):
        available = bool(peer_context and peer_context.get("eligible"))
        conditions.append(_cond(
            "require_peer_available", "同类比较数据可用性",
            "pass" if available else "insufficient_data",
            actual=available, expected=True,
            reason=("同类共同区间可用" if available else
                    "同类比较数据不可用，不等于基金表现差")))
    if cfg.get("require_benchmark_available"):
        available = _benchmark_available(record)
        conditions.append(_cond(
            "require_benchmark_available", "基准比较数据可用性",
            "pass" if available else "insufficient_data",
            actual=available, expected=True,
            reason=("基准数据可计算" if available else
                    "基准数据不可用/受阻，暂时无法判断")))
    aum = record.get("aum") or {}
    if any(cfg.get(k) is not None for k in ("aum_min", "aum_max")) \
            or cfg.get("min_aum_credibility") or cfg.get("require_aum_point_in_time"):
        value = _number(aum.get("normalized_aum_yi"))
        if not aum.get("available") or value is None or not aum.get("report_date"):
            conditions.append(_cond(
                "aum", "基金规模（亿元）", "insufficient_data", actual=value,
                expected={"min": cfg.get("aum_min"), "max": cfg.get("aum_max")},
                source="aum.normalized_aum_yi",
                reason="规模数据缺失/单位或报告日期未知，暂时无法判断"))
        else:
            if cfg.get("aum_min") is not None:
                conditions.append(_check_threshold(
                    "aum_min", "基金规模（亿元）", value,
                    cfg["aum_min"], kind="min"))
            if cfg.get("aum_max") is not None:
                conditions.append(_check_threshold(
                    "aum_max", "基金规模（亿元）", value,
                    cfg["aum_max"], kind="max"))
        if cfg.get("min_aum_credibility"):
            level = aum.get("credibility_level")
            order = {"A": 4, "B": 3, "C": 2, "D": 1, "unknown": 0, None: 0}
            have = order.get(level, 0)
            need = order.get(str(cfg["min_aum_credibility"]), 0)
            if have == 0:
                conditions.append(_cond(
                    "min_aum_credibility", "规模数据可信度",
                    "insufficient_data", actual=level,
                    expected=cfg["min_aum_credibility"],
                    reason="规模数据可信度未知"))
            else:
                ok = have >= need
                conditions.append(_cond(
                    "min_aum_credibility", "规模数据可信度",
                    "pass" if ok else "fail", actual=level,
                    expected=f">= {cfg['min_aum_credibility']}",
                    reason=None if ok else f"可信度 {level} 低于要求"))
        if cfg.get("require_aum_point_in_time"):
            pit = aum.get("point_in_time_usable")
            if pit is None:
                conditions.append(_cond(
                    "require_aum_point_in_time", "规模 PIT 可用性",
                    "insufficient_data", actual=None, expected=True,
                    reason="规模 PIT 可用性未知"))
            else:
                conditions.append(_cond(
                    "require_aum_point_in_time", "规模 PIT 可用性",
                    "pass" if pit is True else "fail", actual=pit,
                    expected=True,
                    reason=None if pit is True else "规模为平台观测日期，非 PIT 可用"))
    sub = record.get("subscription") or {}
    if cfg.get("require_subscription_known") or cfg.get("purchase_status_allowed") \
            or cfg.get("redeem_status_allowed") or cfg.get("require_alipay_known"):
        if not sub.get("available"):
            conditions.append(_cond(
                "subscription", "申购赎回状态信息", "insufficient_data",
                actual=None, expected="known",
                source="subscription",
                reason="无申购/赎回状态记录，暂时无法判断"))
        else:
            if cfg.get("require_subscription_known"):
                known = bool(sub.get("purchase_status") and sub.get("redeem_status")
                             and sub.get("as_of_date"))
                conditions.append(_cond(
                    "require_subscription_known", "申购赎回状态已知",
                    "pass" if known else "insufficient_data",
                    actual={"purchase_status": sub.get("purchase_status"),
                            "redeem_status": sub.get("redeem_status"),
                            "as_of_date": sub.get("as_of_date")},
                    expected="known",
                    reason=None if known else "申购或赎回状态/日期缺失"))
            if cfg.get("purchase_status_allowed"):
                actual = sub.get("purchase_status")
                status = "insufficient_data" if not actual else (
                    "pass" if actual in cfg["purchase_status_allowed"] else "fail")
                conditions.append(_cond(
                    "purchase_status_allowed", "申购状态", status,
                    actual=actual, expected=cfg["purchase_status_allowed"]))
            if cfg.get("redeem_status_allowed"):
                actual = sub.get("redeem_status")
                status = "insufficient_data" if not actual else (
                    "pass" if actual in cfg["redeem_status_allowed"] else "fail")
                conditions.append(_cond(
                    "redeem_status_allowed", "赎回状态", status,
                    actual=actual, expected=cfg["redeem_status_allowed"]))
            if cfg.get("require_alipay_known"):
                actual = sub.get("alipay_purchasable")
                known = actual in ("yes", "no")
                conditions.append(_cond(
                    "require_alipay_known", "支付宝可购买状态已知",
                    "pass" if known else "insufficient_data",
                    actual=actual, expected="yes/no",
                    reason=None if known else "支付宝可购买状态 unknown，不等于不可购买"))
    failed = [c["name"] for c in conditions if c["status"] == "fail"]
    insufficient = [c["name"] for c in conditions
                    if c["status"] == "insufficient_data"]
    if failed:
        status = "fail"
    elif insufficient:
        status = "insufficient_data"
    else:
        status = "pass"
    return {
        "fund_code": record.get("fund_code"),
        "fund_name": record.get("fund_name"),
        "share_code": record.get("share_code"),
        "product_class": record.get("product_class"),
        "type_group": type_group,
        "investment_subtype": record.get("investment_subtype"),
        "peer_key": _peer_key(record),
        "screening_status": status,
        "conditions": conditions,
        "passed_conditions": [c["name"] for c in conditions if c["status"] == "pass"],
        "failed_conditions": failed,
        "insufficient_conditions": insufficient,
        "fail_reasons": [c for c in conditions if c["status"] == "fail"],
        "insufficient_reasons": [
            c for c in conditions if c["status"] == "insufficient_data"],
        "config_used": cfg,
    }


def screen_funds(records: list[dict], config: dict | None = None, *,
                 peer_contexts: dict | None = None) -> dict:
    peer_contexts = peer_contexts or {}
    results = [screen_fund(rec, config,
                           peer_context=peer_contexts.get(rec.get("fund_id")))
               for rec in records]
    buckets = {"pass": [], "fail": [], "insufficient_data": []}
    for r in results:
        buckets[r["screening_status"]].append(r)
    cfg = dict(_CONFIG_DEFAULT)
    cfg.update(config or {})
    return {
        "config": cfg,
        "summary": {
            "total": len(results),
            "pass": len(buckets["pass"]),
            "fail": len(buckets["fail"]),
            "insufficient_data": len(buckets["insufficient_data"]),
        },
        "results": results,
        "passed": buckets["pass"],
        "failed": buckets["fail"],
        "insufficient_data": buckets["insufficient_data"],
        "cross_type_comparison_allowed": False,
        "ranking_generated": False,
        "investment_advice": False,
    }


# ================================================================ 数据读取辅助
def _table_columns(conn, table: str) -> set[str]:
    try:
        return {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    except sqlite3.OperationalError:
        return set()


def _parse_detail(detail: Any) -> dict:
    if isinstance(detail, dict):
        return detail
    if not isinstance(detail, str) or not detail.strip():
        return {}
    try:
        obj = json.loads(detail)
        return obj if isinstance(obj, dict) else {}
    except (ValueError, TypeError):
        return {}


def load_aum_info(db_path: Path | str | None = None, *, fund_id: int | None = None,
                  share_class_id: int | None = None) -> dict:
    """只读最新规模记录及可信度；不把平台观测日期当作 PIT 报告期。"""
    db_path = _as_path(db_path)
    try:
        with get_connection(db_path) as conn:
            cols = _table_columns(conn, "fund_aum_history")
            if not cols:
                return {"available": False, "reason": "fund_aum_history 表不存在"}
            wanted = ["aum_id", "fund_id", "share_class_id", "report_date",
                      "aum_total", "shares_total", "aum_unit", "source",
                      "ingested_at"]
            for extra in ("evidence_level", "detail", "disclosed_at"):
                if extra in cols:
                    wanted.append(extra)
            select_cols = ", ".join(wanted)
            where = []
            params: list[Any] = []
            if share_class_id is not None:
                where.append("share_class_id=?")
                params.append(share_class_id)
            if fund_id is not None:
                where.append("fund_id=?")
                params.append(fund_id)
            if not where:
                return {"available": False, "reason": "缺少 fund_id/share_class_id"}
            sql = (
                f"SELECT {select_cols} FROM fund_aum_history "
                f"WHERE ({' OR '.join(where)}) AND report_date IS NOT NULL "
                "AND aum_total IS NOT NULL "
                "ORDER BY CASE WHEN share_class_id=? THEN 0 ELSE 1 END, "
                "report_date DESC, aum_id DESC LIMIT 1")
            params.append(share_class_id if share_class_id is not None else -1)
            row = conn.execute(sql, params).fetchone()
            if row is None:
                return {"available": False, "reason": "no_aum_record"}
            rec = dict(row)
    except sqlite3.OperationalError as exc:
        return {"available": False, "reason": f"aum_read_error: {exc}"}
    detail = _parse_detail(rec.get("detail"))
    value = _number(rec.get("aum_total"))
    unit = rec.get("aum_unit")
    yi = None
    if value is not None:
        if unit in ("亿元", "亿"):
            yi = value
        elif unit == "万元":
            yi = value / 10000.0
        elif unit in ("元", "CNY", "RMB"):
            yi = value / 1e8
    level = rec.get("evidence_level")
    if level not in ("A", "B", "C", "D"):
        level = "C" if rec.get("source") else "unknown"
    pit = detail.get("point_in_time_usable")
    return {
        "available": True,
        "aum_total": value,
        "aum_unit": unit,
        "normalized_aum_yi": None if yi is None else round(yi, 6),
        "report_date": rec.get("report_date"),
        "source": rec.get("source"),
        "evidence_level": rec.get("evidence_level"),
        "credibility_level": level,
        "date_semantics": detail.get("date_semantics", "unknown"),
        "period_end_verified": detail.get("period_end_verified"),
        "publication_date_verified": detail.get("publication_date_verified"),
        "point_in_time_usable": bool(pit) if isinstance(pit, bool) else False,
        "pit_evidence": "explicit" if isinstance(pit, bool) else "unknown",
        "disclosed_at": rec.get("disclosed_at"),
        "record": rec,
    }


def load_subscription_info(db_path: Path | str | None = None, *,
                          share_class_id: int | None = None) -> dict:
    """只读最新申赎状态快照；支付宝可购买状态 unknown 保持 unknown。"""
    db_path = _as_path(db_path)
    if share_class_id is None:
        return {"available": False, "reason": "缺少 share_class_id"}
    try:
        with get_connection(db_path) as conn:
            cols = _table_columns(conn, "fund_subscription_status")
            if not cols:
                return {"available": False, "reason": "fund_subscription_status 表不存在"}
            wanted = [c for c in (
                "status_id", "share_class_id", "as_of_date", "purchase_status",
                "redeem_status", "daily_limit", "min_purchase", "next_open_date",
                "alipay_purchasable", "source", "ingested_at") if c in cols]
            row = conn.execute(
                f"SELECT {', '.join(wanted)} FROM fund_subscription_status "
                "WHERE share_class_id=? ORDER BY as_of_date DESC, status_id DESC LIMIT 1",
                (share_class_id,)).fetchone()
            if row is None:
                return {"available": False, "reason": "no_subscription_status"}
            rec = dict(row)
    except sqlite3.OperationalError as exc:
        return {"available": False, "reason": f"subscription_read_error: {exc}"}
    return {"available": True, **rec}


def _benchmark_info(fund_code: str, db_path: Path | None = None) -> dict:
    try:
        from app.fund.benchmark_engine.service import assess_fund_benchmark
        res = assess_fund_benchmark(fund_code, db_path=db_path)
    except Exception as exc:  # 上游证据表缺失/阻断不影响其他基金评分
        return {"status": "blocked", "benchmark_daily_return": None,
                "blocked_reasons": [f"benchmark_assess_unavailable: {exc}"],
                "can_compute_formal_return": False}
    sample = res.get("sample_result") if isinstance(res, dict) else None
    daily = None
    if isinstance(sample, dict):
        daily = sample.get("benchmark_daily_return")
    status = res.get("status") if isinstance(res, dict) else "blocked"
    return {"status": status, "sample_result": sample,
            "benchmark_daily_return": daily,
            "blocked_reasons": (res.get("blocked_reasons") or [])
            if isinstance(res, dict) else [],
            "can_compute_formal_return": bool(
                status in ("computable", "ok") and _number(daily) is not None)}


def build_scoring_records(db_path: Path | str | None = None) -> tuple[list[dict], dict]:
    """从既有 analyze_universe() 输出构建基金本体级 record（只读）。"""
    db_path = _as_path(db_path)
    from app.fund.research.data_access import load_universe
    from app.fund.research.engine import analyze_universe

    uni = analyze_universe(db_path)
    entries = load_universe(db_path)
    by_share = {e["share_code"]: e for e in entries}
    reports = {r["share_code"]: r for r in uni.get("reports", [])}
    groups = (uni.get("peer_analysis") or {}).get("groups") or {}
    records = []
    for m in uni.get("merged_by_fund", []):
        rep = m.get("representative_share")
        entry = by_share.get(rep)
        rr = reports.get(rep)
        if entry is None:
            entry = next((e for e in entries
                          if e.get("fund_id") == m.get("fund_id")), {})
            rep = rep or entry.get("share_code")
            rr = reports.get(entry.get("share_code")) or rr
        pg = m.get("peer_group") or entry.get("peer_group")
        pkey = pg.get("peer_key") if isinstance(pg, dict) else pg
        peer_meta = groups.get(pkey) or {}
        product_class = m.get("product_class") or entry.get("product_class")
        is_money = bool(rr.get("is_money_fund")) if rr else (
            product_class == "money_market")
        record = {
            "fund_id": m.get("fund_id"),
            "fund_code": m.get("fund_code"),
            "fund_name": m.get("fund_name"),
            "share_code": rep,
            "share_name": (rr or {}).get("share_name") or entry.get("share_name"),
            "product_class": product_class,
            "investment_subtype": m.get("investment_subtype")
            or entry.get("investment_subtype"),
            "fund_type_l1": entry.get("fund_type_l1"),
            "fund_type_l2": entry.get("fund_type_l2"),
            "is_money_fund": is_money,
            "established_date": entry.get("established_date"),
            "peer_group": pg,
            "peer_group_meta": {
                "verifiable_group": peer_meta.get("verifiable_group"),
                "member_count": peer_meta.get("member_count"),
            },
            "quality": (rr or {}).get("quality"),
            "indicators": (rr or {}).get("indicators"),
            "benchmark_compute": _benchmark_info(m.get("fund_code"), db_path),
            "aum": load_aum_info(db_path, fund_id=m.get("fund_id"),
                                 share_class_id=entry.get("share_class_id")),
            "subscription": load_subscription_info(
                db_path, share_class_id=entry.get("share_class_id")),
            "representative_reason": m.get("representative_reason"),
            "share_count": m.get("share_count"),
        }
        records.append(record)
    uni_summary = {
        "share_count": len(entries),
        "fund_count": len(records),
        "by_product_class": (uni.get("universe") or {}).get("by_product_class", {}),
        "terminated_included": (uni.get("universe") or {}).get(
            "terminated_included", False),
        "onshore_etf_included": (uni.get("universe") or {}).get(
            "onshore_etf_included", False),
    }
    return records, uni_summary


def build_peer_contexts(records: list[dict],
                        db_path: Path | str | None = None) -> dict[int, dict]:
    """按 peer_key 构建同类相对评分上下文；任何区间/成员不一致都阻断。"""
    db_path = _as_path(db_path)
    from app.fund.research.data_access import load_nav_series
    from app.fund.research.peer_comparison import (
        common_window, series_span, window_return,
    )
    grouped: dict[str, list[dict]] = defaultdict(list)
    for rec in records:
        key = _peer_key(rec)
        if key:
            grouped[key].append(rec)
    contexts: dict[int, dict] = {}
    series_cache: dict[str, Any] = {}
    for key, members in grouped.items():
        type_groups = {classify_type_group(r) for r in members}
        base = {
            "peer_key": key,
            "type_group": next(iter(type_groups)) if len(type_groups) == 1 else None,
            "eligible": False,
            "reason": None,
            "member_count": len(members),
            "members": [],
            "common_window": {},
            "not_alpha": True,
            "excess_return_status": "not_available",
        }
        if len(type_groups) != 1:
            base["reason"] = "同类组成员基金类型不一致，阻断同类比较"
        elif len(members) < 5:
            base["reason"] = f"同类成员仅 {len(members)} 个（<5），仅描述性"
        elif not all(_peer_verifiable(r) for r in members):
            base["reason"] = "同类组不可验证（verifiable_group 非 True），阻断相对评分"
        elif type_groups == {"货币基金"}:
            base["reason"] = "货币基金不使用净值型同类相对评分"
        else:
            spans = []
            series_list = []
            for rec in members:
                code = rec.get("share_code")
                if code not in series_cache:
                    series_cache[code] = load_nav_series(
                        db_path, code=code, nav_kind="net_value") if code else None
                s = series_cache[code]
                if s is None or not getattr(s, "points", None):
                    base["reason"] = f"成员 {rec.get('fund_code')} 无净值序列"
                    break
                if not getattr(s.quality, "acc_usable_as_total_return", False):
                    base["reason"] = (
                        f"成员 {rec.get('fund_code')} acc_nav 代理资格不成立")
                    break
                spans.append(series_span(s))
                series_list.append(s)
            else:
                if any(not sp.get("date_min") or not sp.get("date_max")
                       for sp in spans):
                    base["reason"] = "同类成员存在无有效跨度的净值序列"
                else:
                    cw = common_window(spans)
                    if cw.get("status") != "ok":
                        base["reason"] = str(cw.get("reason") or "同类共同区间不可用")
                    else:
                        returns = [window_return(s, cw["date_min"], cw["date_max"])
                                   for s in series_list]
                        if any(r.get("status") != "ok" for r in returns):
                            base["reason"] = "同类成员在共同区间收益不可算，阻断相对评分"
                        else:
                            ranges = {
                                (r.get("actual_start_date"),
                                 r.get("actual_end_date")) for r in returns}
                            if len(ranges) != 1:
                                base["reason"] = (
                                    "同类成员实际采用起止日期不一致，阻断同类相对评分")
                            else:
                                base["eligible"] = True
                                base["common_window"] = cw
                                base["members"] = [
                                    {"fund_id": rec.get("fund_id"),
                                     "fund_code": rec.get("fund_code"),
                                     "return_value": r.get("return_value"),
                                     "actual_start_date": r.get("actual_start_date"),
                                     "actual_end_date": r.get("actual_end_date")}
                                    for rec, r in zip(members, returns)]
        for rec in members:
            if rec.get("fund_id") is not None:
                contexts[rec["fund_id"]] = copy.deepcopy(base)
    return contexts


def run_screening_and_scoring(db_path: Path | str | None = None, *,
                              screen_config: dict | None = None) -> dict:
    """批量运行：只读现有数据库，输出筛选与评分（不排名/不写库）。"""
    db_path = _as_path(db_path)
    records, universe = build_scoring_records(db_path)
    peer_contexts = build_peer_contexts(records, db_path)
    screening = screen_funds(records, screen_config,
                             peer_contexts=peer_contexts)
    scoring = score_funds(records, peer_contexts=peer_contexts)
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "scoring_version": SCORING_VERSION,
        "universe": universe,
        "screening": screening,
        "scoring": scoring,
        "gate": {
            "ready_for_research_scoring": True,
            "ready_for_backtest": False,
            "ready_for_formal_ranking": False,
            "benchmark_fully_reproducible": False,
            "formal_research_qualified": False,
            "note": "研究评分第一版；不是正式投资研究资格、排名、Alpha或交易信号",
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="3B-9.18 场外基金可解释筛选与评分（只读研究工具）")
    parser.add_argument("--db", default=None, help="SQLite 数据库路径（只读使用）")
    parser.add_argument("--screen-config", default=None,
                        help="筛选配置 JSON 字符串或 JSON 文件路径")
    parser.add_argument("--out", default=None, help="输出 JSON 文件路径")
    args = parser.parse_args(argv)
    cfg = None
    if args.screen_config:
        p = Path(args.screen_config)
        cfg = json.loads(p.read_text(encoding="utf-8")) if p.exists() \
            else json.loads(args.screen_config)
    doc = run_screening_and_scoring(args.db, screen_config=cfg)
    text = json.dumps(doc, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
