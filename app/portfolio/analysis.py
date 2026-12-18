"""阶段 3B-9.19 场外基金组合结构、历史风险与相关性分析。

复用：既有 `fund_master/fund_share_classes/fund_nav_daily`、`load_nav_series`
（3B-9.16/9.17 质量与收益口径）、`compute_nav_indicators`（组合合成净值序列的
窗口/年化/波动/回撤）、`classification`（类型/指数范围）与 `return_contract`。

边界：当前持仓权重是**静态权重回溯**，不是真实历史账户收益；没有历史持仓快照
时绝不声称真实历史组合表现。收益相关性不是底层股票持仓重叠；压力测试是静态
假设，不是预测或真实压力测试模型；不使用单基金研究评分推导组合收益/风险。
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, datetime, timezone
from itertools import combinations
from pathlib import Path
from typing import Any

from app.database.db import get_connection
from app.fund.research.classification import (
    classify_fund, index_scope as classify_index_scope, peer_group_key,
)
from app.fund.research.data_access import audit_nav_series, load_nav_series
from app.fund.research.indicators import compute_nav_indicators
from app.fund.research.scoring import classify_type_group
from app.fund.return_contract import MAX_GAP_DAYS_FOR_RETURN
from app.portfolio.store import (
    PortfolioNotFoundError, PortfolioValidationError,
    get_portfolio, get_snapshot, list_holdings,
)

MIN_CORRELATION_SAMPLES = 30
HIGH_CORRELATION_THRESHOLD = 0.8
STRESS_SINGLE_FUND_SHOCKS = (0.05, 0.10, 0.20)
STRESS_GROUP_SHOCK = 0.10
PORTFOLIO_RETURN_METHOD = "static_weight_aligned_fund_acc_nav_returns"


def _path(db_path: Path | str | None) -> Path | None:
    return db_path if db_path is None or isinstance(db_path, Path) else Path(db_path)


def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    v = float(value)
    return v if math.isfinite(v) else None


def _manifest_match(conn, holding: dict) -> tuple[dict, dict | None]:
    """返回 (holding enrichment, master row dict or None)。"""
    fund_code = holding.get("fund_code")
    fid = holding.get("fund_id")
    row = None
    if fid is not None:
        row = conn.execute(
            "SELECT * FROM fund_master WHERE fund_id=?", (fid,)).fetchone()
    if row is None and fund_code:
        row = conn.execute(
            "SELECT * FROM fund_master WHERE fund_code_primary=?",
            (fund_code,)).fetchone()
    out = {
        "holding_id": holding.get("holding_id"),
        "snapshot_holding_id": holding.get("snapshot_holding_id"),
        "original_holding_id": holding.get("original_holding_id"),
        "fund_code": fund_code,
        "fund_name": holding.get("fund_name"),
        "share_code": holding.get("share_code"),
        "shares": holding.get("shares"),
        "market_value": holding.get("market_value"),
        "cost_amount": holding.get("cost_amount"),
        "cost_nav": holding.get("cost_nav"),
        "purchase_date": holding.get("purchase_date"),
        "redeem_fee_rate": holding.get("redeem_fee_rate"),
        "recorded_at": holding.get("recorded_at"),
        "matched": row is not None,
        "match_status": holding.get("match_status"),
        "match_reason": holding.get("match_reason"),
        "fund_id": holding.get("fund_id"),
        "share_class_id": holding.get("share_class_id"),
        "resolved_share_code": None,
        "resolved_share_name": None,
        "fund_type_l1": None, "fund_type_l2": None,
        "product_class": None, "investment_subtype": None,
        "type_group": "其他无法明确分类",
        "index_scope": "unknown", "tracking_index": None,
        "benchmark": None, "is_index_fund": None,
        "classified": False,
        "classification_basis": None,
        "lifecycle_status": None,
        "weight": None,
    }
    if row is None:
        out["match_status"] = out["match_status"] or "unmatched_fund_code"
        out["match_reason"] = out["match_reason"] or "fund_master 无匹配记录"
        return out, None
    master = dict(row)
    out.update({
        "fund_name": master.get("fund_name") or holding.get("fund_name"),
        "fund_id": master.get("fund_id"),
        "fund_type_l1": master.get("fund_type_l1"),
        "fund_type_l2": master.get("fund_type_l2"),
        "tracking_index": master.get("tracking_index"),
        "benchmark": master.get("benchmark"),
        "is_index_fund": master.get("is_index_fund"),
        "lifecycle_status": master.get("lifecycle_status"),
    })
    sc = None
    if holding.get("share_class_id") is not None:
        sc = conn.execute(
            "SELECT share_class_id, share_class_code, share_class_name, fund_id "
            "FROM fund_share_classes WHERE share_class_id=?",
            (holding.get("share_class_id"),)).fetchone()
    if sc is None and holding.get("share_code"):
        sc = conn.execute(
            "SELECT share_class_id, share_class_code, share_class_name, fund_id "
            "FROM fund_share_classes WHERE share_class_code=?",
            (holding.get("share_code"),)).fetchone()
    if sc is not None and int(sc["fund_id"]) == int(master["fund_id"]):
        out["share_class_id"] = int(sc["share_class_id"])
        out["resolved_share_code"] = sc["share_class_code"]
        out["resolved_share_name"] = sc["share_class_name"]
    elif holding.get("share_code") is None:
        sc = conn.execute(
            "SELECT share_class_id, share_class_code, share_class_name, fund_id "
            "FROM fund_share_classes WHERE fund_id=? "
            "ORDER BY CASE WHEN is_primary=1 THEN 0 ELSE 1 END, share_class_code LIMIT 1",
            (master["fund_id"],)).fetchone()
        if sc is not None:
            out["share_class_id"] = int(sc["share_class_id"])
            out["resolved_share_code"] = sc["share_class_code"]
            out["resolved_share_name"] = sc["share_class_name"]
    classification = classify_fund(master)
    pg = peer_group_key(
        classification, master.get("fund_name"), master.get("benchmark"),
        tracking_index=master.get("tracking_index"))
    out.update({
        "product_class": classification.get("product_class"),
        "investment_subtype": classification.get("investment_subtype"),
        "type_group": classify_type_group({
            "product_class": classification.get("product_class"),
            "investment_subtype": classification.get("investment_subtype"),
            "fund_type_l1": master.get("fund_type_l1"),
            "fund_name": master.get("fund_name"),
        }),
        "index_scope": classify_index_scope(master.get("fund_name")),
        "classified": True,
        "classification_basis": classification.get("basis"),
        "peer_group": pg,
    })
    return out, master


def _load_inputs(portfolio_id: int, db_path: Path | str | None = None,
                 snapshot_id: int | None = None) -> dict:
    path = _path(db_path)
    portfolio = get_portfolio(portfolio_id, db_path=path, include_holdings=False)
    snap = None
    if snapshot_id is not None:
        snap = get_snapshot(snapshot_id, db_path=path)
        if int(snap["portfolio_id"]) != int(portfolio_id):
            raise PortfolioNotFoundError(
                f"snapshot {snapshot_id} 不属于 portfolio {portfolio_id}")
        raw_holdings = []
        for h in snap["holdings"]:
            item = {k: v for k, v in h.items()
                    if k not in ("snapshot_holding_id", "snapshot_id")}
            item["holding_id"] = h.get("original_holding_id") or h.get("snapshot_holding_id")
            item["snapshot_holding_id"] = h.get("snapshot_holding_id")
            item["original_holding_id"] = h.get("original_holding_id")
            raw_holdings.append(item)
        holdings_source = "historical_snapshot"
    else:
        raw_holdings = list_holdings(portfolio_id, db_path=path)
        holdings_source = "current"
    with get_connection(path) as conn:
        enriched = [_manifest_match(conn, h)[0] for h in raw_holdings]
    return {
        "portfolio": portfolio,
        "snapshot": snap,
        "snapshot_id": snapshot_id,
        "holdings_source": holdings_source,
        "holdings": enriched,
    }


def _structure_from_inputs(inputs: dict) -> dict:
    holdings = inputs["holdings"]
    portfolio = inputs["portfolio"]
    values = [_finite(h.get("market_value")) for h in holdings]
    known_value = sum(v for v in values if v is not None)
    missing_ids = [h.get("holding_id") for h, v in zip(holdings, values) if v is None]
    weights_complete = bool(holdings) and not missing_ids and known_value > 0
    weights: dict[str, float] = {}
    if weights_complete:
        for h, v in zip(holdings, values):
            weights[str(h["holding_id"])] = round(float(v) / known_value, 8)
    total_value = round(known_value, 6) if weights_complete else None
    for h in holdings:
        h["weight"] = weights.get(str(h.get("holding_id"))) if weights_complete else None

    def distribution(field: str) -> list[dict]:
        groups: dict[str, list[dict]] = defaultdict(list)
        for h in holdings:
            key = h.get(field)
            if key is None or key == "":
                key = "unknown"
            groups[str(key)].append(h)
        out = []
        for key in sorted(groups):
            members = groups[key]
            known_mv = [h.get("market_value") for h in members
                        if _finite(h.get("market_value")) is not None]
            weight = None
            if weights_complete:
                weight = round(sum(weights[str(h["holding_id"])] for h in members), 8)
            out.append({
                "key": key, "holding_count": len(members),
                "holding_ids": [h.get("holding_id") for h in members],
                "market_value": (round(sum(known_mv), 6) if weights_complete else None),
                "known_market_value": round(sum(known_mv), 6),
                "weight": weight,
            })
        return out

    # 指数暴露仅对能确认指数/基准/方向的持仓给出证据；不能把 active 的未知当暴露。
    def exposure_key(h: dict) -> str:
        pg = h.get("peer_group") or {}
        for k in ("tracking_family", "benchmark_family"):
            fam = pg.get(k)
            if fam and fam != "unknown":
                return str(fam)
        return str(h.get("tracking_index") or h.get("benchmark")
                   or h.get("index_scope") or "unknown")

    direction_groups: dict[str, list[dict]] = defaultdict(list)
    index_groups: dict[str, list[dict]] = defaultdict(list)
    for h in holdings:
        direction_groups[exposure_key(h)].append(h)
        if h.get("product_class") in ("ordinary_index", "etf_linked") or (
                h.get("product_class") == "lof"
                and h.get("investment_subtype") == "index"):
            index_groups[exposure_key(h)].append(h)
    def _direction_out(groups: dict[str, list[dict]]) -> list[dict]:
        out = []
        for key in sorted(groups):
            members = groups[key]
            weight = None
            if weights_complete:
                weight = round(sum(weights[str(h["holding_id"])] for h in members), 8)
            out.append({"key": key, "holding_count": len(members),
                        "holding_ids": [h.get("holding_id") for h in members],
                        "weight": weight,
                        "evidence": "tracking_index/benchmark/index_scope 字段，未知不当作已识别"})
        return out
    sorted_weights = sorted(weights.values(), reverse=True) if weights_complete else []
    concentration = {
        "status": "ok" if weights_complete else "insufficient_data",
        "reason": None if weights_complete else "持仓市值不完整或合计为0，不输出集中度权重",
        "max_single_weight": sorted_weights[0] if weights_complete else None,
        "top3_weight": round(sum(sorted_weights[:3]), 8) if weights_complete else None,
        "top5_weight": round(sum(sorted_weights[:5]), 8) if weights_complete else None,
        "denominator": "sum_of_holding_market_value" if weights_complete else None,
    }
    return {
        "portfolio": portfolio,
        "holdings_source": inputs["holdings_source"],
        "snapshot_id": inputs["snapshot_id"],
        "snapshot": ({"snapshot_id": inputs["snapshot"]["snapshot_id"],
                      "snapshot_date": inputs["snapshot"]["snapshot_date"],
                      "note": inputs["snapshot"].get("note")}
                     if inputs.get("snapshot") else None),
        "holdings": holdings,
        "holding_count": len(holdings),
        "matched_holding_count": sum(1 for h in holdings if h["matched"]),
        "unmatched_holdings": [
            {"holding_id": h.get("holding_id"), "fund_code": h.get("fund_code"),
             "match_status": h.get("match_status"), "match_reason": h.get("match_reason")}
            for h in holdings if not h["matched"]],
        "total_market_value": total_value,
        "known_market_value": round(known_value, 6),
        "weights_complete": weights_complete,
        "weight_status": "complete" if weights_complete else "incomplete",
        "weight_denominator": ("sum_of_holding_market_value" if weights_complete
                               else None),
        "weight_reason": (None if weights_complete else
                          ("没有持仓" if not holdings else
                           "存在 market_value 缺失/非有限/合计为0；不假装完整权重")),
        "weights": weights if weights_complete else None,
        "weight_by_holding": {
            str(h["holding_id"]): weights.get(str(h["holding_id"])) for h in holdings
        } if weights_complete else {},
        "missing_market_value_holding_ids": missing_ids,
        "concentration": concentration,
        "max_single_weight": concentration["max_single_weight"],
        "top3_weight": concentration["top3_weight"],
        "top5_weight": concentration["top5_weight"],
        "by_type_group": distribution("type_group"),
        "by_product_class": distribution("product_class"),
        "by_investment_subtype": distribution("investment_subtype"),
        "index_exposure": _direction_out(index_groups),
        "market_direction_exposure": _direction_out(direction_groups),
        "index_exposure_note": "仅按现有 tracking_index/benchmark/index_scope 与产品分类字段；覆盖未知项保留 unknown，不猜底层股票。",
        "limitations": [
            "组合权重分母是已录入持仓 market_value 合计；缺失市值的持仓会使权重不完整，不输出完整权重。",
            "指数/投资方向暴露仅基于基金分类、跟踪指数、基准文本；不代表底层股票持仓真实重叠。",
            "未连接支付宝/券商，不含现金、申赎在途或真实账户流水。",
        ],
    }


def _usable_nav_values(holding: dict, db_path: Path | str | None = None) -> tuple[dict | None, dict | None]:
    """返回 (date_iso -> acc_nav value map, series); 资本/货币口径不混用。"""
    if not holding.get("matched") or holding.get("type_group") == "货币基金" \
            or holding.get("product_class") == "money_market":
        return None, None
    sid = holding.get("share_class_id")
    code = holding.get("resolved_share_code")
    if not sid or not code:
        return None, None
    series = load_nav_series(db_path, code=code, nav_kind="net_value")
    if series is None or not series.points:
        return None, series
    if not getattr(series.quality, "acc_usable_as_total_return", False):
        return None, series
    values = {}
    for p in series.points:
        v = _finite(p.acc_nav)
        if v is not None and v > 0:
            values[p.d.isoformat()] = v
    return (values or None), series


def _series_quality(series) -> dict | None:
    if series is None:
        return None
    q = series.quality
    return {
        "rows": q.rows,
        "date_min": q.date_min, "date_max": q.date_max,
        "acc_usable_as_total_return": q.acc_usable_as_total_return,
        "nonpositive_acc": q.nonpositive_acc,
        "nonfinite_acc": q.nonfinite_acc,
        "null_acc": q.null_acc,
        "duplicate_dates": q.duplicate_dates,
        "duplicate_value_conflicts": q.duplicate_value_conflicts,
        "max_gap_days": q.max_gap_days,
        "gap_count_over_threshold": q.gap_count_over_threshold,
        "continuity_verification": q.continuity_verification,
        "note": "质量来自既有 audit_nav_series；acc_nav 为累计净值代理，不是官方复权总回报；连续性与PIT未验证",
    }


def _performance_from_inputs(inputs: dict, structure: dict,
                             db_path: Path | str | None = None) -> dict:
    holdings = inputs["holdings"]
    historical = inputs["holdings_source"] == "historical_snapshot"
    mode = ("historical_snapshot_weight_backfill" if historical
            else "static_current_weight_backfill")
    base = {
        "status": "insufficient_data",
        "mode": mode,
        "is_static_weight_backfill": True,
        "uses_historical_snapshots": historical,
        "is_real_account_return": False,
        "return_mode_label": ("历史持仓快照权重的静态回溯（非完整账户交易收益）"
                              if historical else
                              "当前持仓权重的静态回溯（非真实历史账户收益）"),
        "weight_denominator": structure.get("weight_denominator"),
        "weights": structure.get("weights"),
        "snapshot_id": inputs.get("snapshot_id"),
        "series": [],
        "included_funds": [],
        "excluded_funds": [],
        "date_alignment": {"method": "intersection_of_all_included_funds_valid_acc_nav_dates"},
        "returns": {},
        "cumulative_return": None,
        "annualized_return": None,
        "start_date": None,
        "end_date": None,
        "actual_start_date": None,
        "actual_end_date": None,
        "sample_count": 0,
        "missing_days": None,
        "risk": {
            "status": "insufficient_data",
            "reason": "组合收益序列不可用，不能输出组合风险指标",
            "volatility": None, "max_drawdown": None,
            "downside_volatility": None, "worst_interval": None,
            "actual_start_date": None, "actual_end_date": None,
            "sample_count": 0, "data_quality_status": "insufficient_data",
        },
        "limitations": [
            "当前/快照权重的历史回溯均不是现金流水完整的真实账户收益；不是未来预测。",
            "不使用单只基金评分推导组合收益/风险。",
            "收益以 acc_nav 原值（累计净值代理）计算，非官方复权总回报；分红未修复。",
        ],
        "reason": None,
    }
    if not holdings:
        base["reason"] = "组合没有持仓，无法计算组合历史收益/风险"
        base["excluded_funds"] = []
        return base
    if not structure.get("weights_complete"):
        base["reason"] = ("持仓市值不完整或合计为0，不能假装完整权重回溯"
                          + (f"；缺失 market_value holding_ids={structure.get('missing_market_value_holding_ids')}"
                             if structure.get("missing_market_value_holding_ids") else ""))
        base["excluded_funds"] = [
            {"holding_id": h.get("holding_id"), "fund_code": h.get("fund_code"),
             "reason": "market_value 缺失/合计为0，权重不可用"}
            for h in holdings]
        return base

    values_by_holding: dict[str, dict] = {}
    series_by_holding: dict[str, Any] = {}
    excluded = []
    for h in holdings:
        hid = str(h.get("holding_id"))
        if h.get("type_group") == "货币基金" or h.get("product_class") == "money_market":
            excluded.append({"holding_id": h.get("holding_id"),
                             "fund_code": h.get("fund_code"),
                             "reason": "货币基金独立万份收益/7日年化口径，不纳入净值型组合收益与波动率计算"})
            continue
        if not h.get("matched"):
            excluded.append({"holding_id": h.get("holding_id"),
                             "fund_code": h.get("fund_code"),
                             "reason": h.get("match_reason") or "fund_master 无匹配"})
            continue
        values, series = _usable_nav_values(h, db_path)
        series_by_holding[hid] = series
        if not values:
            reason = ("无有效 net_value 序列" if series is None or not series.points
                      else "acc_nav 质量不满足完整、有限正、无冲突代理资格")
            excluded.append({"holding_id": h.get("holding_id"),
                             "fund_code": h.get("fund_code"), "reason": reason})
            continue
        values_by_holding[hid] = values
        base["included_funds"].append({
            "holding_id": h.get("holding_id"), "fund_code": h.get("fund_code"),
            "fund_name": h.get("fund_name"), "share_code": h.get("resolved_share_code"),
            "type_group": h.get("type_group"), "weight": structure["weights"].get(hid),
            "date_min": min(values), "date_max": max(values), "valid_nav_points": len(values),
            "data_start": min(values), "data_end": max(values),
        })
    if excluded:
        base["excluded_funds"] = excluded
        base["reason"] = ("部分持仓无法进入净值型组合收益计算（缺失/未匹配/口径不支持）；"
                          "不默默剔除后假装完整组合：" +
                          "；".join(f"{x.get('fund_code')}:{x.get('reason')}" for x in excluded))
        base["date_alignment"]["excluded_funds"] = excluded
        return base
    if len(values_by_holding) != len(holdings):
        base["reason"] = "部分持仓无有效净值序列，组合历史收益不可用"
        return base
    common_dates = sorted(set.intersection(*(set(v) for v in values_by_holding.values())))
    if len(common_dates) < 2:
        base["reason"] = f"所有持仓共同有效净值日期仅 {len(common_dates)} 个，样本不足"
        base["date_alignment"].update({"common_date_count": len(common_dates),
                                       "common_dates": common_dates})
        return base
    gaps = []
    for a, b in zip(common_dates, common_dates[1:]):
        gap = (date.fromisoformat(b) - date.fromisoformat(a)).days
        if gap > MAX_GAP_DAYS_FOR_RETURN:
            gaps.append({"from": a, "to": b, "days": gap})
    alignment = {
        "method": "intersection_of_all_included_funds_valid_acc_nav_dates",
        "common_date_count": len(common_dates),
        "first_common_date": common_dates[0], "last_common_date": common_dates[-1],
        "common_dates": common_dates,
        "max_gap_days": max(((date.fromisoformat(b) - date.fromisoformat(a)).days
                             for a, b in zip(common_dates, common_dates[1:])), default=0),
        "gaps_over_threshold": gaps,
        "all_holdings_included": True,
        "excluded_funds": [],
    }
    base["date_alignment"] = alignment
    if gaps:
        base["reason"] = ("共同有效日期之间存在超过 15 天的缺口，禁止跨越缺口计算组合收益："
                          + "; ".join(f"{x['from']}→{x['to']}({x['days']}天)" for x in gaps[:3]))
        return base
    # 对齐后的组合日收益：所有基金使用相邻共同净值的同一区间收益，静态权重加权。
    weights = structure["weights"]
    levels = [1.0]
    series_out = [{"date": common_dates[0], "level": 1.0, "daily_return": None}]
    portfolio_returns = []
    for d_prev, d_cur in zip(common_dates, common_dates[1:]):
        ret = 0.0
        for h in holdings:
            hid = str(h["holding_id"])
            va = values_by_holding[hid][d_prev]
            vb = values_by_holding[hid][d_cur]
            ret += weights[hid] * (vb / va - 1.0)
        levels.append(levels[-1] * (1.0 + ret))
        portfolio_returns.append(ret)
        series_out.append({"date": d_cur, "level": round(levels[-1], 8),
                           "daily_return": round(ret, 8)})
    raw_rows = [{"nav_date": d, "unit_nav": round(v, 8), "acc_nav": round(v, 8)}
                for d, v in zip(common_dates, levels)]
    synthetic = audit_nav_series(
        f"PORTFOLIO-{inputs['portfolio']['portfolio_id']}", 0, 0,
        f"{inputs['portfolio']['portfolio_name']} 静态权重回溯组合指数",
        "net_value", raw_rows)
    ind = compute_nav_indicators(synthetic, field_name="acc_nav")
    risk = ind.get("risk") or {}
    mdd = risk.get("max_drawdown") or {}
    vol = risk.get("volatility") or {}
    downside = risk.get("downside_volatility") or {}
    worst = None
    if mdd.get("detail"):
        detail = mdd["detail"]
        worst = {
            "peak_date": detail.get("peak_date"),
            "trough_date": detail.get("trough_date"),
            "max_drawdown": mdd.get("value"),
            "recovery": mdd.get("recovery"),
        }
    risk_out = {
        "status": "ok" if mdd.get("status") == "ok" and vol.get("status") == "ok" else "insufficient_data",
        "reason": None if mdd.get("status") == "ok" else (mdd.get("reason") or vol.get("reason")),
        "max_drawdown": mdd,
        "volatility": vol,
        "downside_volatility": downside,
        "worst_interval": worst,
        "actual_start_date": common_dates[0],
        "actual_end_date": common_dates[-1],
        "sample_count": len(series_out),
        "return_sample_count": len(portfolio_returns),
        "calculation_method": (
            "由所有持仓按共同有效 acc_nav 日期对齐、组合日收益加权后构造组合合成净值序列，"
            "再复用 compute_nav_indicators 计算波动/回撤；不是加权单基金最大回撤"),
        "data_quality_status": "proxy_ok_with_limitations",
        "limitations": [
            "风险指标基于静态权重回溯的组合合成序列，不是真实历史账户波动/回撤。",
            "最大回撤由组合收益序列计算，不是各基金最大回撤加权和。",
            "连续性 cannot_verify、PIT 未验证，仅研究风险参考。",
        ],
    }
    base.update({
        "status": "ok",
        "series": series_out,
        "returns": ind.get("returns") or {},
        "annualized_return": ind.get("annualized_return") or {},
        "cumulative_return": round(levels[-1] - 1.0, 8),
        "start_date": common_dates[0], "end_date": common_dates[-1],
        "actual_start_date": common_dates[0], "actual_end_date": common_dates[-1],
        "sample_count": len(common_dates),
        "return_sample_count": len(portfolio_returns),
        "missing_days": 0,
        "risk": risk_out,
        "date_alignment": alignment,
    })
    return base


def _pair_correlation(a: dict, b: dict, values_a: dict | None, values_b: dict | None) -> dict:
    base = {
        "fund_code_a": a.get("fund_code"), "fund_code_b": b.get("fund_code"),
        "holding_id_a": a.get("holding_id"), "holding_id_b": b.get("holding_id"),
        "share_code_a": a.get("resolved_share_code"),
        "share_code_b": b.get("resolved_share_code"),
        "same_fund_different_share": (
            a.get("fund_id") is not None and a.get("fund_id") == b.get("fund_id")
            and a.get("share_class_id") != b.get("share_class_id")),
        "status": "insufficient_data", "correlation": None,
        "common_sample_count": 0, "date_min": None, "date_max": None,
        "reason": None, "high_correlation": False,
        "high_positive_correlation": False,
        "note": "收益相关性只表示历史走势相似，不代表底层股票持仓完全相同。",
    }
    for h, nm in ((a, "a"), (b, "b")):
        if h.get("type_group") == "货币基金" or h.get("product_class") == "money_market":
            base["reason"] = "货币基金独立万份收益/7日年化口径，不参与净值型基金日收益相关性"
            return base
        if not h.get("matched"):
            base["reason"] = h.get("match_reason") or "fund_master 无匹配"
            return base
    if not values_a or not values_b:
        base["reason"] = "至少一只基金无有效完整 acc_nav 序列，不能可靠计算相关性"
        return base
    common = sorted(set(values_a) & set(values_b))
    if len(common) < 2:
        base["reason"] = f"共同有效净值日期仅 {len(common)} 个"
        return base
    pairs = []
    gap_skips = []
    for d_prev, d_cur in zip(common, common[1:]):
        gap = (date.fromisoformat(d_cur) - date.fromisoformat(d_prev)).days
        if gap > MAX_GAP_DAYS_FOR_RETURN:
            gap_skips.append({"from": d_prev, "to": d_cur, "days": gap})
            continue
        pairs.append((values_a[d_cur] / values_a[d_prev] - 1.0,
                      values_b[d_cur] / values_b[d_prev] - 1.0, d_prev, d_cur))
    n = len(pairs)
    base["common_sample_count"] = n
    base["gap_skipped_intervals"] = gap_skips
    if n < MIN_CORRELATION_SAMPLES:
        base["reason"] = (f"共同有效收益样本 {n} 个，少于最低门槛 {MIN_CORRELATION_SAMPLES}，"
                          "不生成可靠相关性结论")
        return base
    xs = [p[0] for p in pairs]
    ys = [p[1] for p in pairs]
    mx = sum(xs) / n
    my = sum(ys) / n
    cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    vx = sum((x - mx) ** 2 for x in xs)
    vy = sum((y - my) ** 2 for y in ys)
    if vx <= 0 or vy <= 0:
        base["reason"] = "至少一侧收益方差为 0，相关系数无定义"
        return base
    corr = max(-1.0, min(1.0, cov / math.sqrt(vx * vy)))
    base.update({
        "status": "ok", "correlation": round(corr, 8),
        "common_sample_count": n,
        "date_min": pairs[0][2], "date_max": pairs[-1][3],
        "high_correlation": abs(corr) >= HIGH_CORRELATION_THRESHOLD,
        "high_positive_correlation": corr >= HIGH_CORRELATION_THRESHOLD,
        "threshold": HIGH_CORRELATION_THRESHOLD,
        "reason": None,
    })
    return base


def _correlations_from_inputs(inputs: dict, db_path: Path | str | None = None) -> dict:
    holdings = inputs["holdings"]
    cache: dict[str, tuple[dict | None, Any]] = {}
    for h in holdings:
        key = str(h.get("holding_id"))
        cache[key] = _usable_nav_values(h, db_path)
    pairs = []
    for a, b in combinations(holdings, 2):
        va = cache[str(a.get("holding_id"))][0]
        vb = cache[str(b.get("holding_id"))][0]
        pairs.append(_pair_correlation(a, b, va, vb))
    valid = [p for p in pairs if p["status"] == "ok"]
    high = [p for p in valid if p["high_correlation"]]
    high_pos = [p for p in valid if p["high_positive_correlation"]]
    if not holdings or len(holdings) < 2:
        status = "not_applicable"
        reason = "组合少于 2 只持仓，相关性无可配对对象"
    elif valid:
        status = "ok"
        reason = None
    else:
        status = "insufficient_data"
        reason = "没有满足最低样本门槛的可计算基金对"
    return {
        "status": status, "reason": reason,
        "method": "pearson_daily_acc_nav_returns",
        "return_interval": "相邻共同有效净值日期（间隔>15天跳过，不跨缺口）",
        "minimum_common_samples": MIN_CORRELATION_SAMPLES,
        "high_correlation_threshold": HIGH_CORRELATION_THRESHOLD,
        "high_correlation_definition": "abs(correlation) >= 0.8；高正相关更接近同向走势",
        "pair_count": len(pairs), "valid_pair_count": len(valid),
        "insufficient_pair_count": len(pairs) - len(valid),
        "pairs": pairs,
        "high_correlation_pairs": high,
        "high_positive_correlation_pairs": high_pos,
        "same_fund_share_pairs": [p for p in pairs if p["same_fund_different_share"]],
        "underlying_holdings_overlap_known": False,
        "underlying_overlap_note": ("当前数据库无基金底层股票持仓明细；收益相关性、类型、"
                                    "指数/基准和名称只用于暴露线索，不能声称已识别真实股票持仓重叠。"),
        "limitations": [
            "相关性仅为历史日收益统计，样本不足的基金对明确返回 insufficient_data，不生成结论。",
            "高相关只表示历史走势相似，不代表底层持仓完全相同；不是 Alpha，不是预测。",
            "同日不同份额的同一基金可能高度相关，已标记 same_fund_different_share。",
        ],
    }


def _stress_from_inputs(inputs: dict, structure: dict) -> dict:
    holdings = inputs["holdings"]
    base = {
        "status": "insufficient_data",
        "reason": None,
        "is_static_scenario": True, "is_prediction": False,
        "is_real_stress_model": False,
        "shock_basis": "假设持仓市值单日/同步瞬时冲击；未建模流动性、相关性变化、汇率、税或交易成本",
        "single_fund_shocks_pct": [5, 10, 20],
        "group_shock_pct": int(STRESS_GROUP_SHOCK * 100),
        "scenarios": [],
        "group_scenarios": [],
        "double_counting_note": (
            "类型组按互斥 type_group 分类：股票型基金与指数型基金互不重叠，"
            "每个情景仅按该组权重计算一次；不同情景是独立并列，不相加。"),
        "limitations": [
            "仅为静态假设情景，不是预测、不是真实压力测试模型、不构成买卖指令。",
            "未连接账户，不含现金、申赎在途、税费、流动性与赎回限制。",
        ],
    }
    if not structure.get("weights_complete"):
        base["reason"] = "持仓权重不完整，无法可靠计算压力情景损失"
        return base
    total = structure["total_market_value"]
    weights = structure["weights"]
    if total is None or total <= 0:
        base["reason"] = "总持仓市值为空/为0"
        return base
    single = []
    for h in holdings:
        w = weights[str(h["holding_id"])]
        for shock in STRESS_SINGLE_FUND_SHOCKS:
            loss = round(total * w * shock, 2)
            single.append({
                "scenario": f"single_fund_down_{int(shock*100)}pct",
                "scenario_type": "single_fund",
                "holding_id": h["holding_id"], "fund_code": h["fund_code"],
                "fund_name": h["fund_name"], "shock_pct": int(shock * 100),
                "weight": w, "loss_amount": loss,
                "loss_ratio": round(w * shock, 8),
                "status": "ok",
                "formula": "holding_market_value × shock_pct（= total_market_value × weight × shock）",
                "is_static_scenario": True, "is_prediction": False,
            })
    group_scenarios = []
    for group, shock in (("股票型基金", STRESS_GROUP_SHOCK), ("指数型基金", STRESS_GROUP_SHOCK)):
        members = [h for h in holdings if h.get("type_group") == group]
        exposed_weight = round(sum(weights[str(h["holding_id"])] for h in members), 8)
        loss = round(total * exposed_weight * shock, 2)
        group_scenarios.append({
            "scenario": ("all_stock_funds_down" if group == "股票型基金"
                         else "all_index_funds_down"),
            "scenario_type": "group_synchronous",
            "group": group, "shock_pct": int(shock * 100),
            "holding_count": len(members),
            "holding_ids": [h["holding_id"] for h in members],
            "exposed_weight": exposed_weight,
            "exposed_market_value": round(total * exposed_weight, 2),
            "loss_amount": loss,
            "loss_ratio": round(exposed_weight * shock, 8),
            "status": "ok",
            "formula": "同类型组暴露市值 × -shock_pct；按互斥 type_group 分组一次计算",
            "double_counting_note": base["double_counting_note"],
            "is_static_scenario": True, "is_prediction": False,
        })
    base.update({"status": "ok", "scenarios": single,
                 "group_scenarios": group_scenarios})
    return base


def _data_quality_from_inputs(inputs: dict, structure: dict, performance: dict,
                              db_path: Path | str | None = None) -> dict:
    holdings = inputs["holdings"]
    per_holding = []
    any_unmatched = False
    any_series_unusable = False
    for h in holdings:
        if not h.get("matched"):
            any_unmatched = True
        values, series = _usable_nav_values(h, db_path)
        q = _series_quality(series)
        if h.get("type_group") != "货币基金" and not values:
            any_series_unusable = True
        per_holding.append({
            "holding_id": h.get("holding_id"), "fund_code": h.get("fund_code"),
            "fund_name": h.get("fund_name"), "share_code": h.get("resolved_share_code"),
            "matched": h.get("matched"), "match_status": h.get("match_status"),
            "type_group": h.get("type_group"), "quality": q,
            "series_usable_for_nav_analysis": bool(values),
        })
    status = ("insufficient_data" if not structure["weights_complete"]
              or any_unmatched or any_series_unusable
              or performance.get("status") != "ok"
              else "ok_with_proxy_limitations")
    limitations = [
        "历史净值连续性 cannot_verify；PIT 未验证；收益/风险仅是研究辅助，不是正式投资资格。",
        "acc_nav 为累计净值描述性代理，不是官方复权总回报；分红记录不完整，未修复分红。",
        "支付宝可购买状态/真实账户信息未接入；规模与申赎状态不在组合强制输入。",
        "当前数据库没有底层股票持仓明细，不能声称真实持仓重叠已识别。",
    ]
    if performance.get("status") != "ok":
        limitations.append("组合收益/风险因权重、共同区间或数据缺失降级为 insufficient_data；数据不足不当作零风险。")
    return {
        "status": status,
        "holdings": per_holding,
        "weights_complete": structure["weights_complete"],
        "all_holdings_matched": not any_unmatched,
        "all_nav_series_usable": not any_series_unusable,
        "source": "现有 fund_nav_daily/audit_nav_series 质量摘要；不重新清洗历史值",
        "limitations": limitations,
    }


def _key_risks(structure: dict, performance: dict, correlations: dict,
               stress: dict, inputs: dict) -> list[str]:
    risks = []
    if not structure["weights_complete"]:
        risks.append("持仓市值不完整或合计为0，无法可靠判断集中度、组合风险与压力损失。")
    elif structure["top3_weight"] is not None and structure["top3_weight"] >= 0.7:
        risks.append(f"前三大持仓权重 {structure['top3_weight']:.2%}，集中度较高；集中度仅是结构事实，不是买卖建议。")
    if structure["max_single_weight"] is not None and structure["max_single_weight"] >= 0.5:
        risks.append(f"最大单只基金权重 {structure['max_single_weight']:.2%}，存在单一基金暴露。")
    if structure.get("unmatched_holdings"):
        risks.append("存在无法匹配主数据的持仓；相关历史收益/风险/暴露不能完整判断。")
    # 同基金多份额合计权重。
    by_fund = defaultdict(float)
    share_counts = defaultdict(int)
    if structure.get("weights_complete"):
        for h in inputs["holdings"]:
            fid = h.get("fund_id")
            if fid is not None:
                by_fund[fid] += structure["weights"].get(str(h["holding_id"]), 0.0)
                share_counts[fid] += 1
        high_same = [(fid, w) for fid, w in by_fund.items()
                     if share_counts[fid] > 1 and w >= 0.3]
        if high_same:
            risks.append("同一基金不同份额合计权重较高（存在份额重复暴露，份额不是独立资产）；需看基金级合计。")
    if correlations.get("high_correlation_pairs"):
        risks.append(f"发现 {len(correlations['high_correlation_pairs'])} 对高相关基金（|r|≥0.8）；高相关只表示历史走势相似，不是底层持仓重叠结论。")
    if performance.get("status") != "ok":
        risks.append("组合历史收益/风险数据不足：" + str(performance.get("reason")))
    else:
        mdd = performance.get("risk", {}).get("max_drawdown") or {}
        if mdd.get("status") == "ok" and _finite(mdd.get("value")) is not None:
            risks.append(f"组合静态权重合成序列的最大回撤约 {mdd.get('value'):.2%}（历史回撤不是未来损失上限）。")
    if stress.get("status") != "ok":
        risks.append("压力测试不可用：" + str(stress.get("reason")))
    if any(h.get("type_group") == "货币基金" for h in inputs["holdings"]):
        risks.append("组合含货币基金：本轮未将货币基金每万份收益并入净值型组合历史收益/风险，含货币基金时组合历史风险不可算。")
    risks.extend([
        "当前持仓权重静态回溯不代表真实历史账户收益；没有完整历史持仓/现金流，不能用于业绩归因或回测。",
        "收益相关性、类型、指数/基准和名称不是底层股票持仓重叠；数据库无持仓穿透数据。",
        "acc_nav 为累计净值代理非官方复权总回报；PIT/连续性未验证；本报告不构成投资建议或自动交易信号。",
    ])
    return risks


def build_portfolio_report(portfolio_id: int, db_path: Path | str | None = None,
                           *, snapshot_id: int | None = None) -> dict:
    db_path = _path(db_path)
    inputs = _load_inputs(portfolio_id, db_path=db_path, snapshot_id=snapshot_id)
    structure = _structure_from_inputs(inputs)
    performance = _performance_from_inputs(inputs, structure, db_path)
    correlations = _correlations_from_inputs(inputs, db_path)
    stress = _stress_from_inputs(inputs, structure)
    data_quality = _data_quality_from_inputs(inputs, structure, performance, db_path)
    unavailable = []
    if performance.get("status") != "ok":
        unavailable.append({"item": "portfolio_performance_and_risk",
                            "reason": performance.get("reason")})
    if stress.get("status") != "ok":
        unavailable.append({"item": "stress_test", "reason": stress.get("reason")})
    if correlations.get("status") != "ok":
        unavailable.append({"item": "all_fund_correlations",
                            "reason": correlations.get("reason")})
    for p in correlations.get("pairs", []):
        if p.get("status") != "ok":
            unavailable.append({"item": f"correlation:{p.get('fund_code_a')}-{p.get('fund_code_b')}",
                                "reason": p.get("reason")})
    unavailable.append({"item": "underlying_stock_holdings_overlap（底层股票持仓重叠）",
                        "reason": "数据库无底层持仓穿透数据；只提供收益相关性/类型/指数方向线索，不声称真实股票持仓重叠"})
    if any(x.get("index_exposure_note") for x in []):
        pass
    data_dates = {
        "holdings_source": inputs["holdings_source"],
        "snapshot_id": inputs.get("snapshot_id"),
        "snapshot_date": (inputs.get("snapshot") or {}).get("snapshot_date"),
        "portfolio_data_dates": performance.get("date_alignment", {}),
        "fund_nav_dates": [
            {"holding_id": h.get("holding_id"), "fund_code": h.get("fund_code"),
             "resolved_share_code": h.get("resolved_share_code"),
             "data_quality": next((x["quality"] for x in data_quality["holdings"]
                                  if x["holding_id"] == h.get("holding_id")), None)}
            for h in inputs["holdings"]
        ],
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    methodology = {
        "portfolio_return_formula": (
            "共同有效日期 d_prev,d_cur 上 r_portfolio = Σ_i weight_i × (acc_nav_i[d_cur]/acc_nav_i[d_prev]-1)；"
            "level_0=1、level_t=level_prev×(1+r_portfolio)；窗口/回撤/波动率复用 compute_nav_indicators"),
        "weight_formula": "weight_i = market_value_i / sum(market_value)；分母在结果中明确记录",
        "return_mode": performance.get("mode"),
        "return_mode_explanation": performance.get("return_mode_label"),
        "uses_fund_score_for_portfolio_metrics": False,
        "data_sources": ["fund_master", "fund_share_classes", "fund_nav_daily/audit_nav_series",
                         "portfolio/portfolio_holding", "portfolio_snapshot/portfolio_snapshot_holding"],
        "score_note": "组合收益与风险不使用 3B-9.18 单基金评分推导；评分与组合分析互不替代。",
        "correlation_method": "pearson daily acc_nav returns; threshold>=30 common valid return pairs; |r|>=0.8 high-correlation flag",
        "stress_method": "静态持仓市值假设冲击，不是预测或真实压力测试模型",
    }
    return {
        "portfolio": inputs["portfolio"],
        "holdings_source": inputs["holdings_source"],
        "snapshot_id": inputs.get("snapshot_id"),
        "snapshot": structure.get("snapshot"),
        "structure": structure,
        "performance": performance,
        "risk": performance.get("risk"),
        "correlations": correlations,
        "concentration": structure.get("concentration"),
        "stress_tests": stress,
        "data_quality": data_quality,
        "data_dates": data_dates,
        "unavailable": unavailable,
        "key_risks": _key_risks(structure, performance, correlations, stress, inputs),
        "methodology": methodology,
        "limitations": list(dict.fromkeys(
            structure.get("limitations", []) + performance.get("limitations", [])
            + correlations.get("limitations", []) + stress.get("limitations", [])
            + data_quality.get("limitations", []))),
        "research_only": True,
        "investment_advice": False,
        "is_forecast": False,
        "automatic_trading": False,
        "uses_fund_score_for_portfolio_metrics": False,
        "readiness": {"ready_for_research_analysis": True,
                      "ready_for_backtest": False,
                      "ready_for_formal_ranking": False,
                      "benchmark_fully_reproducible": False},
    }


def analyze_structure(portfolio_id: int, db_path: Path | str | None = None,
                      *, snapshot_id: int | None = None) -> dict:
    db_path = _path(db_path)
    inputs = _load_inputs(portfolio_id, db_path, snapshot_id)
    return _structure_from_inputs(inputs)


def analyze_performance(portfolio_id: int, db_path: Path | str | None = None,
                        *, snapshot_id: int | None = None) -> dict:
    db_path = _path(db_path)
    inputs = _load_inputs(portfolio_id, db_path, snapshot_id)
    structure = _structure_from_inputs(inputs)
    return _performance_from_inputs(inputs, structure, db_path)


def analyze_correlations(portfolio_id: int, db_path: Path | str | None = None,
                         *, snapshot_id: int | None = None) -> dict:
    db_path = _path(db_path)
    inputs = _load_inputs(portfolio_id, db_path, snapshot_id)
    return _correlations_from_inputs(inputs, db_path)


def analyze_stress_test(portfolio_id: int, db_path: Path | str | None = None,
                        *, snapshot_id: int | None = None) -> dict:
    db_path = _path(db_path)
    inputs = _load_inputs(portfolio_id, db_path, snapshot_id)
    structure = _structure_from_inputs(inputs)
    return _stress_from_inputs(inputs, structure)


def analyze_portfolio(portfolio_id: int, db_path: Path | str | None = None,
                      *, snapshot_id: int | None = None) -> dict:
    return build_portfolio_report(portfolio_id, db_path, snapshot_id=snapshot_id)
