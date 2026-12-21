"""阶段 3B-13：场外基金筛选、详情与多基金对比工作台服务层（只读研究沙盒）。

不修改正式库、不生成正式排名或买卖信号；所有公开结果显式携带
``research_only=True`` 与 ``is_formal_advice=False``。
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable, Mapping

from app import gates as gate_module
from app.fund.research.classification import classify_fund
from app.fund.research.indicators import compute_nav_indicators
from app.fund.research.peer_comparison import (
    annualized_from_return, common_window, series_span, value_on, window_return,
)
from app.fund.research.scoring import (
    SCORING_VERSION, classify_type_group, screen_fund, screen_funds,
    score_fund, score_funds,
)
from app.fund_research_workbench.data_access_ro import (
    WorkbenchDataError, compute_money_indicators_ro, database_path, finite_number,
    load_aum_info_ro, load_benchmark_info_ro, load_dividend_history_ro,
    load_fee_coverage_map_ro, load_fee_info_ro, load_money_rows_ro,
    load_money_series_ro, load_nav_series_ro, load_subscription_info_ro,
    load_universe_ro, query, ro_session, table_exists, valid_iso_date,
)

PHASE = "3B-13"
RESEARCH_ONLY = True
IS_FORMAL_ADVICE = False
SANDBOX_NOTICE = (
    "研究沙盒：仅用于历史数据研究，不构成任何正式投资建议；三项业务门禁当前关闭"
)
BOUNDARY = {
    "is_forecast": False,
    "is_investment_advice": False,
    "can_be_used_as": "描述性历史观察",
    "cannot_be_used_as": [
        "未来收益预测", "申赎操作建议", "跨类别正式排名依据", "单一年度收益推导长期结论",
    ],
}
CODE_RE = re.compile(r"^[0-9]{6}$")
RETURN_METRICS = ("ret_1m", "ret_3m", "ret_6m", "ret_12m", "ret_36m")
SCREEN_CONFIG_KEYS = {
    "product_classes", "type_groups", "investment_subtypes", "established_before",
    "min_history_days", "min_nav_rows", "require_quality_ok", "return_min",
    "return_max", "annualized_min", "annualized_max", "max_drawdown_max",
    "volatility_max", "stability_min", "require_peer_available",
    "require_benchmark_available", "aum_min", "aum_max", "min_aum_credibility",
    "require_aum_point_in_time", "require_subscription_known",
    "purchase_status_allowed", "redeem_status_allowed", "require_alipay_known",
}
_BOOL_SCREEN_KEYS = {
    "require_quality_ok", "require_peer_available", "require_benchmark_available",
    "require_aum_point_in_time", "require_subscription_known",
    "require_alipay_known",
}
_LIST_SCREEN_KEYS = {
    "product_classes", "type_groups", "investment_subtypes",
    "purchase_status_allowed", "redeem_status_allowed",
}
_NUM_SCREEN_KEYS = {
    "annualized_min", "annualized_max", "max_drawdown_max", "volatility_max",
    "stability_min", "aum_min", "aum_max",
}
_INT_SCREEN_KEYS = {"min_history_days", "min_nav_rows"}


def _flags() -> dict[str, Any]:
    return {
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "notice": SANDBOX_NOTICE,
        "gates": gate_module.report_gate_dict(),
    }


def _validate_screen_config(config: Mapping[str, Any] | None) -> dict[str, Any]:
    """校验并规范化 3B-9.18 既有筛选配置；未知键/非法类型 fail-closed。"""
    if config is None:
        return {}
    if not isinstance(config, Mapping):
        raise WorkbenchDataError("筛选配置必须是 Mapping/dict")
    unknown = set(config) - SCREEN_CONFIG_KEYS
    if unknown:
        raise WorkbenchDataError(f"筛选配置含未知键: {sorted(unknown)}")
    out: dict[str, Any] = {}
    for key, val in config.items():
        if val is None:
            continue
        if key in _BOOL_SCREEN_KEYS:
            if not isinstance(val, bool):
                raise WorkbenchDataError(f"筛选配置 {key} 必须是 bool")
            out[key] = val
        elif key in _LIST_SCREEN_KEYS:
            if isinstance(val, (str, bytes)) or not isinstance(val, (list, tuple, set)):
                raise WorkbenchDataError(f"筛选配置 {key} 必须是字符串列表")
            items = []
            for item in val:
                if not isinstance(item, str) or not item.strip():
                    raise WorkbenchDataError(f"筛选配置 {key} 含非法字符串项: {item!r}")
                items.append(item.strip())
            out[key] = items
        elif key in _INT_SCREEN_KEYS:
            if isinstance(val, bool) or not isinstance(val, int) or val < 0:
                raise WorkbenchDataError(f"筛选配置 {key} 必须是非负整数")
            out[key] = int(val)
        elif key in _NUM_SCREEN_KEYS:
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                raise WorkbenchDataError(f"筛选配置 {key} 必须是有限数值")
            f = float(val)
            if not math.isfinite(f):
                raise WorkbenchDataError(f"筛选配置 {key} 不能是 NaN/Inf")
            if key == "stability_min" and not (0.0 <= f <= 1.0):
                raise WorkbenchDataError("筛选配置 stability_min 必须在 0~1 之间")
            out[key] = f
        elif key in ("return_min", "return_max"):
            if not isinstance(val, Mapping):
                raise WorkbenchDataError(f"筛选配置 {key} 必须是 dict")
            sub: dict[str, float] = {}
            for metric, threshold in val.items():
                if metric not in RETURN_METRICS:
                    raise WorkbenchDataError(
                        f"筛选配置 {key} 含未知收益指标: {metric!r}")
                f = finite_number(threshold)
                if f is None:
                    raise WorkbenchDataError(
                        f"筛选配置 {key}.{metric} 必须是有限数值")
                sub[metric] = f
            out[key] = sub
        elif key == "established_before":
            if not valid_iso_date(val):
                raise WorkbenchDataError("筛选配置 established_before 必须是 YYYY-MM-DD")
            out[key] = str(val).strip()[:10]
        elif key == "min_aum_credibility":
            if val not in ("A", "B", "C", "D"):
                raise WorkbenchDataError("min_aum_credibility 必须是 A/B/C/D")
            out[key] = val
    return out


def apply_screening(snapshot: Mapping[str, Any],
                    config: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """对只读快照应用既有 3B-9.18 筛选器；不排序、不排名。"""
    if not isinstance(snapshot, Mapping) or "_records" not in snapshot \
            or "_peer_contexts" not in snapshot:
        raise WorkbenchDataError("研究快照结构非法（缺少筛选输入）")
    cfg = _validate_screen_config(config)
    records = snapshot["_records"]
    peer_contexts = snapshot["_peer_contexts"]
    screening = screen_funds(records, cfg, peer_contexts=peer_contexts)
    items = [dict(it) for it in snapshot.get("items") or []]
    if len(items) != len(screening["results"]):
        raise WorkbenchDataError("研究快照与筛选结果数量不一致")
    for item, res in zip(items, screening["results"]):
        item["screening_status"] = res["screening_status"]
        item["screening_passed_conditions"] = res["passed_conditions"]
        item["screening_failed_conditions"] = res["failed_conditions"]
        item["screening_insufficient_conditions"] = res["insufficient_conditions"]
        item["screening_conditions"] = res["conditions"]
    out = {k: v for k, v in snapshot.items() if not str(k).startswith("_")}
    out["items"] = items
    out["screening"] = {
        "config": screening["config"],
        "summary": screening["summary"],
        "cross_type_comparison_allowed": False,
        "ranking_generated": False,
        "investment_advice": False,
    }
    out["summary"] = {
        **dict(snapshot.get("summary") or {}),
        "total": screening["summary"]["total"],
        "pass": screening["summary"]["pass"],
        "fail": screening["summary"]["fail"],
        "insufficient_data": screening["summary"]["insufficient_data"],
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
    }
    return out


def build_screening_workspace(db_path: Path | str,
                              config: Mapping[str, Any] | None = None
                              ) -> dict[str, Any]:
    """一步构建筛选工作区（只读快照 + 应用筛选）。"""
    return apply_screening(load_research_snapshot(db_path), config)


def _pick_representative(reports: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, str]:
    """与 engine._pick_representative 相同的显式代表份额规则。"""
    def rows_of(r: dict[str, Any]) -> int | None:
        q = r.get("quality")
        if not isinstance(q, dict) or "rows" not in q:
            return None
        return int(q.get("rows") or 0)

    rows_map = {r["share_code"]: rows_of(r) for r in reports}
    known = {k: v for k, v in rows_map.items() if v is not None}
    unknown_count = len(rows_map) - len(known)
    if not known:
        primary = next(
            (r for r in reports if r.get("share_code") == r.get("fund_code")),
            min(reports, key=lambda r: r["share_code"]))
        return primary, (
            "净值记录数未知（quality 缺失），按主份额代码优先选择 "
            f"{primary['share_code']}，数据充分性未确认")
    with_data = [r for r in reports if (rows_map.get(r["share_code"]) or 0) > 0]
    if not with_data:
        return None, (
            f"全部 {len(reports)} 个份额均无净值记录"
            + (f"（{unknown_count} 个记录数未知）" if unknown_count else "")
            + "，标记 insufficient_data")
    primaries = [r for r in with_data if r.get("share_code") == r.get("fund_code")]
    if primaries:
        p = max(primaries, key=lambda r: rows_map[r["share_code"]] or 0)
        return p, (
            f"主份额 {p['share_code']} 且有 {rows_map[p['share_code']]} 条净值记录")
    best = sorted(
        with_data,
        key=lambda r: (-(rows_map[r["share_code"]] or 0), r["share_code"]))[0]
    return best, (
        "主份额数据不足或不存在，改选净值记录最多的份额 "
        f"{best['share_code']}（{rows_map[best['share_code']]} 条）")


def _build_share_report_ro(conn, entry: dict[str, Any], *,
                           series_cache: dict[str, Any] | None = None,
                           money_cache: dict[str, Any] | None = None
                           ) -> dict[str, Any]:
    """只读构造单份额 report（结构与 engine.analyze_fund 对齐，不写库）。"""
    code = entry["share_code"]
    base = {
        "fund_id": entry["fund_id"],
        "fund_code": entry["fund_code"],
        "fund_name": entry["fund_name"],
        "share_code": code,
        "share_name": entry["share_name"],
        "share_class_id": entry["share_class_id"],
        "product_class": entry["product_class"],
        "investment_subtype": entry["investment_subtype"],
        "peer_group": entry["peer_group"],
        "is_money_fund": entry["product_class"] == "money_market",
    }
    if base["is_money_fund"]:
        cache = money_cache if money_cache is not None else {}
        if code in cache:
            m = cache[code]
        else:
            m = load_money_series_ro(conn, code)
            cache[code] = m
        if not m or not m.get("rows"):
            return {
                **base, "status": "no_nav_data", "quality": None,
                "quality_display": None,
                "indicators": {"status": "insufficient_data",
                               "reason": "无货币收益数据"},
            }
        ind = compute_money_indicators_ro(conn, m)
        quality = {
            "code": code, "rows": m["rows"], "date_min": m["date_min"],
            "date_max": m["date_max"], "null_unit": 0, "null_acc": 0,
            "duplicate_dates": 0,
        }
        flags = []
        if m["null_per_10k"]:
            flags.append(f"null_per_10k:{m['null_per_10k']}")
        if m["null_seven_day"]:
            flags.append(f"null_seven_day:{m['null_seven_day']}")
        if m["gap_count_over_threshold"]:
            flags.append(f"gaps_over_threshold:{m['gap_count_over_threshold']}")
        quality_display = {
            **quality,
            "null_per_10k": m["null_per_10k"],
            "null_seven_day": m["null_seven_day"],
            "max_gap_days": m["max_gap_days"],
            "gap_count_over_threshold": m["gap_count_over_threshold"],
            "gaps_sample": m["gaps_sample"],
            "continuity_verification": "cannot_verify",
            "uses_unit_nav": False,
            "quality_flags": flags,
        }
        return {
            **base, "status": "ok", "quality": quality,
            "quality_display": quality_display, "indicators": ind,
        }
    cache = series_cache if series_cache is not None else {}
    if code in cache:
        series = cache[code]
    else:
        series = load_nav_series_ro(conn, code)
        cache[code] = series
    if series is None or not series.points:
        return {
            **base, "status": "no_nav_data", "quality": None,
            "quality_display": None,
            "indicators": {"status": "insufficient_data",
                           "reason": "该份额无 net_value 净值记录"},
        }
    quality = series.quality.as_dict()
    ind = compute_nav_indicators(series, field_name="acc_nav")
    return {
        **base, "status": "ok", "quality": quality,
        "quality_display": quality, "indicators": ind,
    }

def _build_records_for_entries_ro(conn, target_entries: list[dict[str, Any]], *,
                                  all_entries: list[dict[str, Any]],
                                  db_path: Path,
                                  series_cache: dict[str, Any] | None = None,
                                  money_cache: dict[str, Any] | None = None
                                  ) -> list[dict[str, Any]]:
    """为指定条目（按 fund_id 归并）构造可喂给 3B-9.18 评分/筛选的 record。"""
    series_cache = series_cache if series_cache is not None else {}
    money_cache = money_cache if money_cache is not None else {}
    peer_funds: dict[str, set[int]] = defaultdict(set)
    for e in all_entries:
        pg = e.get("peer_group") or {}
        pk = pg.get("peer_key")
        if pk is not None:
            peer_funds[pk].add(int(e["fund_id"]))
    grouped: dict[int, list[dict[str, Any]]] = {}
    for e in sorted(target_entries,
                    key=lambda x: (str(x["fund_code"]), str(x["share_code"]))):
        grouped.setdefault(int(e["fund_id"]), []).append(e)
    records: list[dict[str, Any]] = []
    for fid in sorted(grouped,
                      key=lambda i: (str(grouped[i][0]["fund_code"]), i)):
        fund_entries = grouped[fid]
        reports = [
            _build_share_report_ro(conn, e, series_cache=series_cache,
                                   money_cache=money_cache)
            for e in fund_entries
        ]
        rep, rep_reason = _pick_representative(reports)
        head = rep if rep is not None else min(
            reports, key=lambda r: str(r["share_code"]))
        head_entry = next(
            e for e in fund_entries if e["share_code"] == head["share_code"])
        pg = head_entry.get("peer_group") or {}
        pk = pg.get("peer_key")
        records.append({
            "fund_id": fid,
            "fund_code": head["fund_code"],
            "fund_name": head["fund_name"],
            "share_code": head["share_code"],
            "share_name": head["share_name"],
            "share_class_id": head["share_class_id"],
            "product_class": head["product_class"],
            "investment_subtype": head["investment_subtype"],
            "fund_type_l1": head_entry.get("fund_type_l1"),
            "fund_type_l2": head_entry.get("fund_type_l2"),
            "is_money_fund": bool(head["is_money_fund"]),
            "established_date": head_entry.get("established_date"),
            "benchmark": head_entry.get("benchmark"),
            "tracking_index": head_entry.get("tracking_index"),
            "peer_group": pg,
            "peer_group_meta": {
                "verifiable_group": pg.get("verifiable_group"),
                "member_count": len(peer_funds.get(pk, set())) if pk else None,
            },
            "status": "ok" if (rep is not None
                               and isinstance(rep.get("quality"), dict))
            else "insufficient_data",
            "quality": head["quality"],
            "quality_display": head["quality_display"],
            "indicators": head["indicators"],
            "benchmark_compute": load_benchmark_info_ro(
                db_path, head["fund_code"]),
            "aum": load_aum_info_ro(conn, fund_id=fid,
                                    share_class_id=head["share_class_id"]),
            "subscription": load_subscription_info_ro(
                conn, head["share_class_id"]),
            "representative_reason": rep_reason,
            "share_count": len(reports),
        })
    return records


def _peer_key_of(record: Mapping[str, Any]) -> str | None:
    pg = record.get("peer_group")
    if isinstance(pg, Mapping):
        return pg.get("peer_key") or pg.get("key")
    if isinstance(pg, str) and pg:
        return pg
    return None


def _peer_verifiable_of(record: Mapping[str, Any]) -> bool:
    meta = record.get("peer_group_meta") or {}
    pg = record.get("peer_group")
    for obj in (meta, pg if isinstance(pg, Mapping) else {}):
        if isinstance(obj, Mapping) and obj.get("verifiable_group") is not None:
            return bool(obj.get("verifiable_group"))
    return False


def _build_peer_contexts_ro(conn, records: list[dict[str, Any]],
                            series_cache: dict[str, Any] | None = None
                            ) -> dict[int, dict[str, Any]]:
    """同类相对评分上下文（与 scoring.build_peer_contexts 同逻辑，数据全只读）。"""
    cache = series_cache if series_cache is not None else {}
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in records:
        key = _peer_key_of(rec)
        if key:
            grouped[key].append(rec)
    contexts: dict[int, dict[str, Any]] = {}
    for key, members in grouped.items():
        type_groups = {classify_type_group(r) for r in members}
        base: dict[str, Any] = {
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
        elif not all(_peer_verifiable_of(r) for r in members):
            base["reason"] = "同类组不可验证（verifiable_group 非 True），阻断相对评分"
        elif type_groups == {"货币基金"}:
            base["reason"] = "货币基金不使用净值型同类相对评分"
        else:
            spans = []
            series_list = []
            for rec in members:
                code = rec.get("share_code")
                if code not in cache:
                    cache[code] = load_nav_series_ro(conn, code) if code else None
                s = cache[code]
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
                        returns = [
                            window_return(s, cw["date_min"], cw["date_max"])
                            for s in series_list
                        ]
                        if any(r.get("status") != "ok" for r in returns):
                            base["reason"] = "同类成员在共同区间收益不可算，阻断相对评分"
                        else:
                            ranges = {
                                (r.get("actual_start_date"),
                                 r.get("actual_end_date")) for r in returns
                            }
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
                                    for rec, r in zip(members, returns)
                                ]
        for rec in members:
            if rec.get("fund_id") is not None:
                contexts[int(rec["fund_id"])] = {
                    "peer_key": base["peer_key"],
                    "type_group": base["type_group"],
                    "eligible": base["eligible"],
                    "reason": base["reason"],
                    "member_count": base["member_count"],
                    "members": [dict(m) for m in base["members"]],
                    "common_window": dict(base["common_window"])
                    if isinstance(base["common_window"], Mapping) else {},
                    "not_alpha": True,
                    "excess_return_status": "not_available",
                }
    return contexts


def _metric_view(node: Any, *, mode: str = "generic") -> dict[str, Any]:
    if not isinstance(node, dict):
        return {"value": None, "status": "missing", "reason": "指标节点缺失"}
    status = node.get("status") or "unknown"
    reason = node.get("reason")
    value = finite_number(node.get("value"))
    if mode == "annualized" and value is None:
        value = finite_number(node.get("annualized_return"))
    if mode == "max_drawdown" and status == "ok" and (
            node.get("degraded") is True or node.get("complete_interval") is False):
        return {"value": None, "status": "degraded",
                "reason": node.get("reason") or "最大回撤为分段/降级结果，不能当作完整历史最大回撤"}
    if mode == "volatility" and status == "ok" and node.get("annualized") is not True:
        return {"value": None, "status": "not_annualized",
                "reason": node.get("reason") or "波动率未年化，不可用"}
    if mode == "stability" and status == "ok":
        samples = node.get("samples")
        if isinstance(samples, bool) or not isinstance(samples, int) or samples < 5:
            return {"value": None, "status": "insufficient_samples",
                    "reason": node.get("reason") or "滚动窗口样本不足 5 个"}
    if status != "ok" or value is None:
        return {
            "value": None,
            "status": status if status != "ok" else "invalid_value",
            "reason": reason or ("指标值缺失或非有限" if status == "ok" else None),
        }
    out: dict[str, Any] = {"value": value, "status": "ok", "reason": None}
    for key in ("degraded", "complete_interval", "annualized", "samples",
                "window_days", "return_value", "actual_start_date",
                "actual_end_date"):
        if key in node:
            out[key] = node[key]
    if mode == "max_drawdown":
        out["degraded"] = bool(node.get("degraded")) if node.get("degraded") is not None else False
        out["complete_interval"] = node.get("complete_interval")
    return out


_NOT_APPLICABLE_NAV_METRIC = {
    "value": None, "status": "not_applicable",
    "reason": "货币基金使用每万份收益/7日年化口径，不使用净值型指标",
}


def _extract_nav_metrics(indicators: Any) -> dict[str, dict[str, Any]]:
    ind = indicators if isinstance(indicators, dict) else {}
    returns = ind.get("returns") if isinstance(ind.get("returns"), dict) else {}
    risk = ind.get("risk") if isinstance(ind.get("risk"), dict) else {}
    stab = (ind.get("stability") if isinstance(ind.get("stability"), dict) else {}).get(
        "rolling_positive_ratio_90d")
    out: dict[str, dict[str, Any]] = {}
    for key in RETURN_METRICS:
        out[key] = _metric_view(returns.get(key))
    out["annualized_return"] = _metric_view(ind.get("annualized_return"), mode="annualized")
    out["max_drawdown"] = _metric_view(risk.get("max_drawdown"), mode="max_drawdown")
    out["volatility"] = _metric_view(risk.get("volatility"), mode="volatility")
    out["stability"] = _metric_view(stab, mode="stability")
    ra = ind.get("risk_adjusted") if isinstance(ind.get("risk_adjusted"), dict) else {}
    out["sharpe"] = _metric_view(ra.get("sharpe"))
    return out


def _extract_money_metrics(indicators: Any) -> dict[str, Any]:
    stats = (indicators if isinstance(indicators, dict) else {}).get("stats")
    stats = stats if isinstance(stats, dict) else {}
    out: dict[str, Any] = {}
    for key in ("per_10k_yield", "seven_day_annual",
                "cumulative_per_10k_近1年", "cumulative_per_10k_近3年"):
        node = stats.get(key)
        out[key] = dict(node) if isinstance(node, dict) else {
            "status": "missing", "reason": "指标节点缺失"}
    return out


def _span_days(date_min: Any, date_max: Any) -> int | None:
    if not valid_iso_date(date_min) or not valid_iso_date(date_max):
        return None
    d0 = date.fromisoformat(str(date_min)[:10])
    d1 = date.fromisoformat(str(date_max)[:10])
    return (d1 - d0).days if d1 >= d0 else None


def _build_item(record: Mapping[str, Any], score_res: Mapping[str, Any],
                fee_map: Mapping[int, Mapping[str, Any]]) -> dict[str, Any]:
    money = bool(record.get("is_money_fund"))
    ind = record.get("indicators") if isinstance(record.get("indicators"), dict) else {}
    qdisplay = record.get("quality_display") or record.get("quality") or {}
    if money:
        metrics = {k: dict(_NOT_APPLICABLE_NAV_METRIC)
                   for k in (*RETURN_METRICS, "annualized_return", "max_drawdown",
                             "volatility", "stability", "sharpe")}
        money_metrics = _extract_money_metrics(ind)
        rows = ind.get("rows") if isinstance(ind.get("rows"), int) else qdisplay.get("rows")
        dmin = ind.get("date_min") or qdisplay.get("date_min")
        dmax = ind.get("date_max") or qdisplay.get("date_max")
    else:
        metrics = _extract_nav_metrics(ind)
        money_metrics = None
        rows = qdisplay.get("rows")
        dmin = qdisplay.get("date_min")
        dmax = qdisplay.get("date_max")
    fee = dict(fee_map.get(int(record.get("share_class_id") or 0)) or {})
    return {
        "fund_id": record.get("fund_id"),
        "fund_code": record.get("fund_code"),
        "fund_name": record.get("fund_name"),
        "share_code": record.get("share_code"),
        "share_name": record.get("share_name"),
        "share_class_id": record.get("share_class_id"),
        "share_count": record.get("share_count"),
        "product_class": record.get("product_class"),
        "investment_subtype": record.get("investment_subtype"),
        "type_group": score_res.get("type_group") or classify_type_group(dict(record)),
        "peer_key": _peer_key_of(record),
        "peer_group": dict(record.get("peer_group") or {})
        if isinstance(record.get("peer_group"), Mapping) else record.get("peer_group"),
        "established_date": record.get("established_date"),
        "benchmark": record.get("benchmark"),
        "tracking_index": record.get("tracking_index"),
        "is_money_fund": money,
        "metric_basis": "money_yield" if money else "acc_nav_cumulative_proxy",
        "rows": rows,
        "date_min": dmin,
        "date_max": dmax,
        "history_days": _span_days(dmin, dmax),
        "metrics": metrics,
        "money_metrics": money_metrics,
        "quality": {
            "rows": qdisplay.get("rows"),
            "date_min": qdisplay.get("date_min"),
            "date_max": qdisplay.get("date_max"),
            "gap_count_over_threshold": qdisplay.get("gap_count_over_threshold"),
            "max_gap_days": qdisplay.get("max_gap_days"),
            "continuity_verification": qdisplay.get("continuity_verification"),
            "acc_usable_as_total_return": qdisplay.get("acc_usable_as_total_return"),
            "quality_flags": list(qdisplay.get("quality_flags") or []),
        },
        "fee": {
            "purchase_tier_count": int(fee.get("purchase_tier_count") or 0),
            "redemption_tier_count": int(fee.get("redemption_tier_count") or 0),
            "has_complete_fees": bool(fee.get("has_complete_fees")),
        },
        "benchmark_status": (record.get("benchmark_compute") or {}).get("status")
        if isinstance(record.get("benchmark_compute"), Mapping) else None,
        "benchmark_available": bool(score_res.get("benchmark_data_available")),
        "score": {
            "scoring_status": score_res.get("scoring_status"),
            "score": score_res.get("score"),
            "max_available_score": score_res.get("max_available_score"),
            "coverage_ratio": score_res.get("coverage_ratio"),
            "scoring_profile": score_res.get("scoring_profile"),
            "scoring_version": score_res.get("scoring_version"),
            "available_dimension_count": score_res.get("available_dimension_count"),
            "partial_dimension_count": score_res.get("partial_dimension_count"),
            "unavailable_dimensions": list(score_res.get("unavailable_dimensions") or []),
        },
        "representative_reason": record.get("representative_reason"),
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
    }


def load_research_snapshot(db_path: Path | str) -> dict[str, Any]:
    """只读加载研究池、指标、评分与筛选输入快照（不含页面展示派生）。"""
    path = Path(db_path)
    with ro_session(path) as conn:
        entries = load_universe_ro(conn)
        series_cache: dict[str, Any] = {}
        money_cache: dict[str, Any] = {}
        records = _build_records_for_entries_ro(
            conn, entries, all_entries=entries, db_path=path,
            series_cache=series_cache, money_cache=money_cache)
        peer_contexts = _build_peer_contexts_ro(conn, records, series_cache)
        fee_map = load_fee_coverage_map_ro(conn)
    scoring = score_funds(records, peer_contexts=peer_contexts)
    items = [
        _build_item(rec, score_res, fee_map)
        for rec, score_res in zip(records, scoring["results"])
    ]
    by_pc: dict[str, int] = {}
    for e in entries:
        pc = str(e.get("product_class") or "unknown")
        by_pc[pc] = by_pc.get(pc, 0) + 1
    options = {
        "product_classes": sorted({str(e.get("product_class"))
                                   for e in entries if e.get("product_class")}),
        "type_groups": sorted({classify_type_group(r) for r in records}),
        "investment_subtypes": sorted({str(e.get("investment_subtype"))
                                       for e in entries if e.get("investment_subtype")}),
    }
    scoring_summary = {
        k: scoring.get(k) for k in (
            "summary", "summary_by_type_group", "weights", "money_weights",
            "weights_total", "cross_type_comparison_allowed", "ranking_generated",
            "investment_advice", "is_forecast", "formal_research_qualified",
            "readiness")
    }
    return {
        "phase": PHASE,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "scoring_version": SCORING_VERSION,
        **_flags(),
        "boundary": dict(BOUNDARY),
        "universe": {
            "share_count": len(entries),
            "fund_count": len(records),
            "by_product_class": by_pc,
            "terminated_included": False,
            "onshore_etf_included": False,
        },
        "options": options,
        "items": items,
        "scoring_summary": scoring_summary,
        "summary": {
            "share_count": len(entries),
            "fund_count": len(records),
            "scoring": dict(scoring.get("summary") or {}),
            "research_only": RESEARCH_ONLY,
            "is_formal_advice": IS_FORMAL_ADVICE,
        },
        "limitations": [
            "收益口径为 acc_nav_cumulative_proxy（描述性累计净值代理，非官方复权总回报）",
            "分红记录不完整（3B-4.4 已核验），未用分红修复历史收益",
            "净值连续性 cannot_verify（无真实公布日历）",
            "货币基金使用每万份收益/7日年化独立口径，不与净值型基金混比",
            "研究评分不是正式排名、投资资格或未来预测；三项业务门禁保持关闭",
        ],
        "_records": records,
        "_peer_contexts": peer_contexts,
        "_score_results": {int(r["fund_id"]): r for r in scoring["results"]},
    }

_FUND_RAW_SELECT = """
    SELECT m.fund_id, m.fund_code_primary, m.fund_name, m.fund_full_name,
           m.fund_company, m.fund_type_l1, m.fund_type_l2, m.is_index_fund,
           m.tracking_index, m.benchmark, m.established_date,
           m.lifecycle_status, s.share_class_id, s.share_class_code,
           s.share_class_name, s.is_primary
    FROM fund_master m
    JOIN fund_share_classes s ON s.fund_id = m.fund_id
"""


def _lookup_fund_raw_ro(conn, code: str) -> list[dict[str, Any]]:
    rows = query(conn, _FUND_RAW_SELECT + " WHERE m.fund_code_primary=? "
                 "ORDER BY s.share_class_code", (code,), what="基金本体查询")
    if not rows:
        rows = query(conn, _FUND_RAW_SELECT + " WHERE s.share_class_code=? "
                     "ORDER BY s.share_class_code", (code,), what="份额代码查询")
    if not rows:
        return []
    fid = int(rows[0]["fund_id"])
    all_rows = query(conn, _FUND_RAW_SELECT + " WHERE m.fund_id=? "
                     "ORDER BY s.share_class_code", (fid,), what="同基金份额查询")
    return [dict(r) for r in all_rows]


def _basic_info_from_raw(row: dict[str, Any]) -> dict[str, Any]:
    c = classify_fund(row)
    return {
        "fund_id": int(row["fund_id"]),
        "fund_code": row.get("fund_code_primary"),
        "fund_name": row.get("fund_name"),
        "fund_full_name": row.get("fund_full_name"),
        "fund_company": row.get("fund_company"),
        "fund_type_l1": row.get("fund_type_l1"),
        "fund_type_l2": row.get("fund_type_l2"),
        "established_date": row.get("established_date"),
        "benchmark": row.get("benchmark"),
        "tracking_index": row.get("tracking_index"),
        "lifecycle_status": row.get("lifecycle_status"),
        "product_class": c.get("product_class"),
        "investment_subtype": c.get("investment_subtype"),
        "classification_basis": c.get("basis"),
        "classification_confidence": c.get("confidence"),
    }


def _detail_response(query: Any, status: str, reason: str | None = None,
                     **extra: Any) -> dict[str, Any]:
    out = {
        "phase": PHASE, "query": query, "status": status, "reason": reason,
        **_flags(), "boundary": dict(BOUNDARY),
    }
    out.update(extra)
    return out


def build_fund_detail(db_path: Path | str, code: str, *,
                      share_code: str | None = None,
                      snapshot: Mapping[str, Any] | None = None
                      ) -> dict[str, Any]:
    """只读构建单基金详情（指标/评分/净值走势/分红历史/费率摘要）。"""
    q = {"code": code, "share_code": share_code}
    if not isinstance(code, str) or not CODE_RE.match(code.strip()):
        return _detail_response(q, "invalid_code", "代码格式非法（要求 6 位数字）")
    code = code.strip()
    if share_code is not None:
        if not isinstance(share_code, str) or not CODE_RE.match(share_code.strip()):
            return _detail_response(q, "invalid_code", "share_code 格式非法（要求 6 位数字）")
        share_code = share_code.strip()
    path = Path(db_path)
    with ro_session(path) as conn:
        entries = load_universe_ro(conn)
        matches = [e for e in entries
                   if e["fund_code"] == code or e["share_code"] == code]
        if not matches:
            raw = _lookup_fund_raw_ro(conn, code)
            if not raw:
                return _detail_response(q, "not_found", "数据库中不存在该基金/份额代码")
            r0 = raw[0]
            if r0.get("lifecycle_status") == "terminated":
                return _detail_response(
                    q, "terminated",
                    "该基金在库中标记为 terminated（已知清盘事件）；不纳入默认研究池",
                    basic_info=_basic_info_from_raw(r0))
            c = classify_fund(r0)
            return _detail_response(
                q, "excluded_product",
                f"产品分类 {c.get('product_class')} 不在场外默认研究池"
                f"（lifecycle_status={r0.get('lifecycle_status')!r}）",
                basic_info=_basic_info_from_raw(r0))
        fund_id = int(matches[0]["fund_id"])
        fund_entries = sorted(
            [e for e in entries if int(e["fund_id"]) == fund_id],
            key=lambda e: str(e["share_code"]))
        entry_by_code = {e["share_code"]: e for e in fund_entries}
        if share_code is not None and share_code not in entry_by_code:
            return _detail_response(
                q, "invalid_code",
                f"份额代码 {share_code} 不属于基金 {fund_entries[0]['fund_code']}",
                basic_info=_basic_info_from_raw(dict(matches[0])))
        series_cache: dict[str, Any] = {}
        money_cache: dict[str, Any] = {}
        snap_records: dict[int, dict[str, Any]] = {}
        snap_scores: dict[int, dict[str, Any]] = {}
        if isinstance(snapshot, Mapping):
            for r in snapshot.get("_records") or []:
                if isinstance(r, Mapping) and r.get("fund_id") is not None:
                    snap_records[int(r["fund_id"])] = dict(r)
            raw_scores = snapshot.get("_score_results")
            if isinstance(raw_scores, Mapping):
                snap_scores = {int(k): v for k, v in raw_scores.items()}
        snap_rec = snap_records.get(fund_id)
        reports: list[dict[str, Any]] = []
        for e in fund_entries:
            if snap_rec is not None \
                    and e["share_code"] == snap_rec.get("share_code"):
                rep_quality = snap_rec.get("quality")
                reports.append({
                    "fund_id": e["fund_id"], "fund_code": e["fund_code"],
                    "fund_name": e["fund_name"],
                    "share_code": e["share_code"],
                    "share_name": e["share_name"],
                    "share_class_id": e["share_class_id"],
                    "product_class": e["product_class"],
                    "investment_subtype": e["investment_subtype"],
                    "peer_group": e["peer_group"],
                    "is_money_fund": e["product_class"] == "money_market",
                    "status": "ok" if (
                        snap_rec.get("status") == "ok"
                        and isinstance(rep_quality, dict)) else "no_nav_data",
                    "quality": rep_quality,
                    "quality_display": snap_rec.get("quality_display") or rep_quality,
                    "indicators": snap_rec.get("indicators"),
                })
            else:
                reports.append(_build_share_report_ro(
                    conn, e, series_cache=series_cache,
                    money_cache=money_cache))
        report_by_code = {r["share_code"]: r for r in reports}
        if snap_rec is not None:
            rep_report = report_by_code.get(snap_rec.get("share_code"))
            rep_reason = (snap_rec.get("representative_reason")
                          or _pick_representative(reports)[1])
        else:
            rep_report, rep_reason = _pick_representative(reports)
        rep_code = rep_report["share_code"] if rep_report is not None else None
        rep_entry = entry_by_code.get(rep_code) if rep_code else None
        if share_code is not None:
            sel_code = share_code
        elif code in entry_by_code:
            sel_code = code
        elif rep_code is not None:
            sel_code = rep_code
        else:
            sel_code = min(entry_by_code)
        sel_entry = entry_by_code[sel_code]
        sel_report = report_by_code[sel_code]
        has_data = any(r["status"] == "ok" for r in reports)
        status = "found" if has_data else "no_nav_data"
        reason = None if has_data else (
            "基金信息存在，但名下所有份额都没有净值/货币收益记录；不补录、不填 0")
        shares = []
        for e in fund_entries:
            r = report_by_code[e["share_code"]]
            qd = r.get("quality_display") or r.get("quality") or {}
            shares.append({
                "share_code": e["share_code"],
                "share_name": e["share_name"],
                "is_primary": e["is_primary"],
                "share_class_id": e["share_class_id"],
                "data_status": r["status"],
                "rows": qd.get("rows"),
                "date_min": qd.get("date_min"),
                "date_max": qd.get("date_max"),
                "is_selected": e["share_code"] == sel_code,
                "is_representative": e["share_code"] == rep_code,
            })
        score_res = (snap_scores.get(fund_id)
                     if (snap_scores and has_data) else None)
        if score_res is None and has_data and rep_entry is not None \
                and rep_report is not None:
            pk = (rep_entry.get("peer_group") or {}).get("peer_key")
            peer_entries = ([e for e in entries
                             if (e.get("peer_group") or {}).get("peer_key") == pk]
                            if pk else fund_entries)
            peer_records = _build_records_for_entries_ro(
                conn, peer_entries, all_entries=entries, db_path=path,
                series_cache=series_cache, money_cache=money_cache)
            peer_ctx = _build_peer_contexts_ro(conn, peer_records, series_cache)
            target_rec = next(
                (r for r in peer_records if int(r["fund_id"]) == fund_id), None)
            if target_rec is not None:
                score_res = score_fund(
                    target_rec, peer_context=peer_ctx.get(fund_id))
        sel_is_money = bool(sel_report["is_money_fund"])
        indicators = sel_report.get("indicators") if sel_report["status"] == "ok" else None
        quality = (sel_report.get("quality_display")
                   or sel_report.get("quality")) if sel_report["status"] == "ok" else None
        nav_series: list[dict[str, Any]] = []
        money_series: list[dict[str, Any]] = []
        indicators_unit_nav = None
        if sel_report["status"] == "ok":
            if sel_is_money:
                money_series = [
                    {"date": r["nav_date"], "per_10k_yield": r["per_10k_yield"],
                     "seven_day_annual": r["seven_day_annual"]}
                    for r in load_money_rows_ro(conn, sel_entry["share_class_id"])
                ]
            else:
                series = series_cache.get(sel_code)
                if series is None and sel_code not in series_cache:
                    series = load_nav_series_ro(conn, sel_code)
                    series_cache[sel_code] = series
                if series is not None:
                    nav_series = [
                        {"date": p.nav_date, "unit_nav": p.unit_nav,
                         "acc_nav": p.acc_nav}
                        for p in series.points
                    ]
        dividends = load_dividend_history_ro(conn, sel_entry["share_class_id"])
        fees = load_fee_info_ro(conn, sel_code)
        aum = load_aum_info_ro(conn, fund_id=fund_id,
                               share_class_id=sel_entry["share_class_id"])
        subscription = load_subscription_info_ro(
            conn, sel_entry["share_class_id"])
        full_name_rows = query(
            conn, "SELECT fund_full_name FROM fund_master WHERE fund_id=?",
            (fund_id,), what="基金全称查询")
        full_name = (full_name_rows[0]["fund_full_name"]
                     if full_name_rows else None)
        base = sel_entry
        basic_info = {
            "fund_id": fund_id,
            "fund_code": base["fund_code"],
            "fund_name": base["fund_name"],
            "fund_full_name": full_name,
            "fund_company": base["fund_company"],
            "fund_type_l1": base["fund_type_l1"],
            "fund_type_l2": base["fund_type_l2"],
            "established_date": base["established_date"],
            "benchmark": base["benchmark"],
            "tracking_index": base["tracking_index"],
            "lifecycle_status": base["lifecycle_status"],
            "share_code": sel_code,
            "share_name": sel_entry["share_name"],
            "is_primary": sel_entry["is_primary"],
        }
        classification = {
            "product_class": base["product_class"],
            "investment_subtype": base["investment_subtype"],
            "basis": base.get("basis"),
            "confidence": base.get("confidence"),
            "peer_group": base["peer_group"],
            "index_scope": base.get("index_scope"),
        }
        limitations = [
            "净值连续性 cannot_verify（无真实公布日历）",
            "收益基于 acc_nav 原值，未用不完整分红数据修复；acc_nav 代理不是官方复权总回报",
            "规模数据为平台观测日期，不可作历史时点因子",
            "支付宝可购买状态 unknown；费率信息不代表支付宝实际费率",
            "研究评分不是正式排名、投资资格或未来预测，不构成本研究以外用途依据",
        ]
        if sel_is_money:
            limitations.insert(0, "货币基金使用每万份收益/7日年化独立口径，不使用净值型指标")
        if sel_report["status"] == "ok" and isinstance(indicators, dict):
            if sel_is_money:
                metrics_summary = {
                    k: dict(_NOT_APPLICABLE_NAV_METRIC)
                    for k in (*RETURN_METRICS, "annualized_return",
                              "max_drawdown", "volatility", "stability", "sharpe")
                }
                money_metrics_summary = _extract_money_metrics(indicators)
            else:
                metrics_summary = _extract_nav_metrics(indicators)
                money_metrics_summary = None
        else:
            metrics_summary = None
            money_metrics_summary = None
        return _detail_response(
            q, status, reason,
            basic_info=basic_info,
            classification=classification,
            shares=shares,
            selected_share_code=sel_code,
            representative_share_code=rep_code,
            representative_reason=rep_reason,
            is_money_fund=sel_is_money,
            metric_basis="money_yield" if sel_is_money else "acc_nav_cumulative_proxy",
            quality=quality,
            indicators=indicators,
            metrics_summary=metrics_summary,
            money_metrics_summary=money_metrics_summary,
            indicators_unit_nav=indicators_unit_nav,
            score=score_res,
            score_share_code=rep_code,
            nav_series=nav_series,
            money_series=money_series,
            nav_series_note=(
                "货币基金不适用净值走势；以下收益序列为每万份收益/7日年化独立口径"
                if sel_is_money else
                "单位净值不含分红；累计净值仅作描述性累计代理，不是官方复权总回报"),
            dividend_history=dividends,
            fee_info=fees,
            aum_info=aum,
            subscription_info=subscription,
            research_only=RESEARCH_ONLY,
            is_formal_advice=IS_FORMAL_ADVICE,
            limitations=limitations,
        )

def _resolve_comparison_share(conn, entries: list[dict[str, Any]], code: str, *,
                              series_cache: dict[str, Any],
                              money_cache: dict[str, Any]
                              ) -> tuple[dict[str, Any] | None, str | None]:
    direct = [e for e in entries if e["share_code"] == code]
    if direct:
        return direct[0], None
    fund_matches = [e for e in entries if e["fund_code"] == code]
    if fund_matches:
        reports = [
            _build_share_report_ro(conn, e, series_cache=series_cache,
                                   money_cache=money_cache)
            for e in fund_matches
        ]
        rep, _ = _pick_representative(reports)
        if rep is None:
            return None, "该基金所有份额均无有效净值记录"
        return next(e for e in fund_matches
                    if e["share_code"] == rep["share_code"]), None
    return None, "不在场外默认研究池或不存在"


def build_comparison(db_path: Path | str, codes: Iterable[str], *,
                     start_date: str | None = None,
                     end_date: str | None = None) -> dict[str, Any]:
    """只读构建多基金同口径对比（共同历史区间 + 归一化累计净值走势）。"""
    raw_list = list(codes) if isinstance(codes, (list, tuple, set)) else codes
    q = {"codes": raw_list, "start_date": start_date, "end_date": end_date}

    def blocked(status: str, reason: str, *, funds: Any = None,
                **extra: Any) -> dict[str, Any]:
        out = {
            "phase": PHASE, "query": q, "status": status, "reason": reason,
            **_flags(), "boundary": dict(BOUNDARY),
            "comparison_basis": "acc_nav_common_window_descriptive_proxy",
            "funds": funds if funds is not None else [],
            "curves": {},
            "common_window": None,
            "same_peer_group": extra.pop("same_peer_group", None),
            "cross_group_comparison_allowed": False,
            "ranking_generated": False,
            "excess_return_status": "not_available",
            "limitations": [
                "不生成正式排名或申赎信号",
                "acc_nav 为描述性累计净值代理，非官方复权总回报",
            ],
        }
        out.update(extra)
        return out

    if not isinstance(raw_list, list) or len(raw_list) < 2:
        return blocked("invalid_request", "至少选择 2 只基金/份额代码进行对比")
    codes_norm: list[str] = []
    for c in raw_list:
        if not isinstance(c, str) or not CODE_RE.match(c.strip()):
            return blocked("invalid_code", f"代码格式非法（要求 6 位数字）：{c!r}")
        codes_norm.append(c.strip())
    if len(set(codes_norm)) != len(codes_norm):
        return blocked("invalid_request", "对比代码重复，请去重后再试")
    for label, val in (("start_date", start_date), ("end_date", end_date)):
        if val is not None and not valid_iso_date(val):
            return blocked("invalid_request", f"{label} 必须是 YYYY-MM-DD 合法日期")
    if start_date is not None and end_date is not None \
            and str(start_date)[:10] > str(end_date)[:10]:
        return blocked("invalid_request", "start_date 不能晚于 end_date")
    start_bound = str(start_date)[:10] if start_date else None
    end_bound = str(end_date)[:10] if end_date else None
    path = Path(db_path)
    with ro_session(path) as conn:
        entries = load_universe_ro(conn)
        series_cache: dict[str, Any] = {}
        money_cache: dict[str, Any] = {}
        infos: list[dict[str, Any]] = []
        resolved_entries: list[dict[str, Any]] = []
        for code in codes_norm:
            entry, why = _resolve_comparison_share(
                conn, entries, code, series_cache=series_cache,
                money_cache=money_cache)
            if entry is None:
                return blocked(
                    "insufficient_data", f"代码 {code} {why}",
                    funds=[{
                        "requested_code": code, "status": "not_found",
                        "reason": why,
                    }],
                    same_peer_group=None)
            resolved_entries.append(entry)
            infos.append({
                "requested_code": code,
                "fund_id": entry["fund_id"],
                "fund_code": entry["fund_code"],
                "fund_name": entry["fund_name"],
                "share_code": entry["share_code"],
                "share_name": entry["share_name"],
                "product_class": entry["product_class"],
                "investment_subtype": entry["investment_subtype"],
                "type_group": classify_type_group(entry),
                "peer_key": (entry.get("peer_group") or {}).get("peer_key"),
                "is_money_fund": entry["product_class"] == "money_market",
            })
        share_codes = [i["share_code"] for i in infos]
        if len(set(share_codes)) != len(share_codes):
            return blocked(
                "invalid_request", "不同请求代码解析到同一份额，请检查后再试",
                funds=infos)
        if any(i["is_money_fund"] for i in infos):
            return blocked(
                "insufficient_data",
                "货币基金使用每万份收益/7日年化口径，不可与净值型基金按净值走势混比",
                funds=infos, same_peer_group=None)
        peer_keys = {i["peer_key"] for i in infos}
        if len(peer_keys) != 1 or None in peer_keys or "" in peer_keys:
            return blocked(
                "not_comparable",
                "所选基金不属于同一同类组（peer_key 不一致或 unknown），"
                "按研究规则不可跨组横向比较",
                funds=infos, same_peer_group=False)
        peer_key = next(iter(peer_keys))
        series_list = []
        for info in infos:
            code = info["share_code"]
            if code not in series_cache:
                series_cache[code] = load_nav_series_ro(conn, code)
            s = series_cache[code]
            if s is None or not getattr(s, "points", None):
                return blocked(
                    "insufficient_data", f"{code} 无净值序列",
                    funds=infos, same_peer_group=True)
            if not getattr(s.quality, "acc_usable_as_total_return", False):
                return blocked(
                    "insufficient_data",
                    f"{code} acc_nav 代理资格不成立（缺失/非正/非有限/重复冲突）",
                    funds=infos, same_peer_group=True)
            series_list.append(s)
        spans = []
        for info, s in zip(infos, series_list):
            sp = series_span(s)
            dmin, dmax = sp.get("date_min"), sp.get("date_max")
            if dmin and start_bound and dmin < start_bound:
                dmin = start_bound
            if dmax and end_bound and dmax > end_bound:
                dmax = end_bound
            if not dmin or not dmax or dmin >= dmax:
                return blocked(
                    "insufficient_data",
                    f"{info['share_code']} 在所选区间内有效净值跨度不足",
                    funds=infos, same_peer_group=True)
            sp["date_min"] = dmin
            sp["date_max"] = dmax
            spans.append(sp)
        cw = common_window(spans)
        if cw.get("status") != "ok":
            return blocked(
                "insufficient_data",
                f"共同历史区间不可用：{cw.get('reason') or cw.get('status')}",
                funds=infos, same_peer_group=True, common_window=cw)
        for info, s in zip(infos, series_list):
            if value_on(s, cw["date_min"], field_name="acc_nav") is None \
                    or value_on(s, cw["date_max"], field_name="acc_nav") is None:
                return blocked(
                    "insufficient_data",
                    f"共同区间端点未在 {info['share_code']} 精确命中有效 acc_nav"
                    "（不向前后找值）",
                    funds=infos, same_peer_group=True, common_window=cw)
        wrs = [window_return(s, cw["date_min"], cw["date_max"])
               for s in series_list]
        bad = [(info["share_code"], wr) for info, wr in zip(infos, wrs)
               if wr.get("status") != "ok"]
        if bad:
            detail = "；".join(f"{code}: {wr.get('reason')}" for code, wr in bad)
            return blocked(
                "insufficient_data",
                f"共同区间内存在缺口/缺失或异常值，阻断计算：{detail}",
                funds=[{**info, "window_return": wr}
                       for info, wr in zip(infos, wrs)],
                same_peer_group=True, common_window=cw)
        ranges = {(wr.get("actual_start_date"), wr.get("actual_end_date"))
                  for wr in wrs}
        if len(ranges) != 1 or next(iter(ranges)) != (
                cw["date_min"], cw["date_max"]):
            return blocked(
                "insufficient_data",
                "各基金实际采用起止日期不一致或偏离共同区间，阻断对比",
                funds=[{**info, "window_return": wr}
                       for info, wr in zip(infos, wrs)],
                same_peer_group=True, common_window=cw)
        start = cw["date_min"]
        end = cw["date_max"]
        span_days = (date.fromisoformat(end) - date.fromisoformat(start)).days
        maps: list[dict[str, float]] = []
        for s in series_list:
            mp: dict[str, float] = {}
            for p in s.points:
                if start <= p.nav_date <= end:
                    v = finite_number(p.acc_nav)
                    if v is not None and v > 0:
                        mp[p.nav_date] = v
            maps.append(mp)
        common_dates = sorted(set(maps[0]).intersection(
            *[set(m) for m in maps[1:]]))
        if len(common_dates) < 2 or common_dates[0] != start \
                or common_dates[-1] != end:
            return blocked(
                "insufficient_data",
                "共同有效净值日期不足或起止端点未同时命中，阻断对比",
                funds=infos, same_peer_group=True, common_window=cw)
        curves: dict[str, Any] = {}
        funds: list[dict[str, Any]] = []
        for info, s, wr, mp in zip(infos, series_list, wrs, maps):
            base_v = mp[start]
            pts = [{
                "date": d,
                "acc_nav": mp[d],
                "normalized_acc_nav": round(mp[d] / base_v, 8),
                "cumulative_nav_change_rate": round(mp[d] / base_v - 1.0, 8),
            } for d in common_dates]
            curves[info["share_code"]] = {
                "fund_code": info["fund_code"],
                "fund_name": info["fund_name"],
                "share_code": info["share_code"],
                "share_name": info["share_name"],
                "base_acc_nav": base_v,
                "base_date": start,
                "points": pts,
            }
            ann = annualized_from_return(
                finite_number(wr.get("return_value")), span_days)
            funds.append({
                **info,
                "actual_start_date": start,
                "actual_end_date": end,
                "span_days": span_days,
                "nav_rows_total": len(s.points),
                "window_return": wr,
                "cumulative_nav_change_rate": wr.get("return_value"),
                "annualized": ann,
            })
        pg = resolved_entries[0].get("peer_group") or {}
        verifiable = bool(pg.get("verifiable_group"))
        limitations = [
            "对比基于 acc_nav 在共同历史区间的描述性累计变化率（归一化起点=1.0），"
            "非官方复权总回报",
            "同类相对表现不是 Alpha；基准超额收益不可算（excess_return_status=not_available）",
            "不生成正式排名、资金分配或申赎信号；不同 peer_key 不可横向比较",
        ]
        if not verifiable:
            limitations.append(
                "该同类组基准族不可验证（verifiable_group=False），仅作描述性并排对照")
        return {
            "phase": PHASE, "query": q, "status": "ok", "reason": None,
            **_flags(), "boundary": dict(BOUNDARY),
            "comparison_basis": "acc_nav_common_window_descriptive_proxy",
            "basis_note": ("基于 acc_nav 在共同历史区间的描述性累计变化率，"
                           "归一化起点=1.0；不构成排名或投资建议"),
            "same_peer_group": True,
            "peer_key": peer_key,
            "verifiable_group": verifiable,
            "cross_group_comparison_allowed": False,
            "ranking_generated": False,
            "excess_return_status": "not_available",
            "common_window": {
                **cw,
                "common_date_count": len(common_dates),
                "common_dates_start": common_dates[0],
                "common_dates_end": common_dates[-1],
            },
            "funds": funds,
            "curves": curves,
            "limitations": limitations,
        }