"""W26 全市场决策引擎：市场状态 -> 资产配置 -> 全市场选基 -> 目标组合与风险压力。

- 资产配置沿用 W25 已验证的 8% 目标多资产趋势框架（A股核心/红利、美股宽基/科技、
  黄金、债券）及其趋势过滤；
- 基金选择不再只限于 6 只固定样本，而是基于全市场历史指标（market_fund_metrics）
  在每个资产桶内筛选/排序，自动去重同一基金的 A/C 等份额；
- 当前选基结果与历史回测样本差异、过拟合与幸存者偏差风险均在输出中显式披露。
"""
from __future__ import annotations

import bisect
import math
import re
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Mapping, Sequence

from app.market_agent.analytics import (
    _dedupe_share_key,
    get_full_market_overview,
    get_fund_full_profile,
    get_market_regime,
    get_metrics_status,
    get_type_rotation,
)
from app.market_agent.store import (
    _resolve_path,
    _table_exists,
    connect_market_db,
    default_market_db_path,
    get_latest_snapshot,
    load_latest_strategy_run,
    load_strategy_history,
)
from app.market_agent.strategy import (
    STRATEGY_ID,
    TARGET_ANNUAL_RETURN,
    run_backtest_8pct,
)
from app.market_agent.utils import (
    IS_FORMAL_ADVICE,
    RESEARCH_DISCLAIMER,
    RESEARCH_ONLY,
    MarketAgentError,
    format_pct,
    now_iso,
)

LOCKUP_KEYWORDS = ("定期开放", "定开", "封闭", "持有期", "持有", "滚动", "锁定期")
SLEEVES: tuple[dict[str, Any], ...] = (
    {
        "key": "a_share_core", "name": "A股核心宽基", "asset_class": "A股核心宽基",
        "base_weight": 0.15, "risk": True,
        "keywords": ("沪深300", "中证500", "创业板", "上证50", "中证1000", "A500", "科创50", "中证800", "深证100"),
    },
    {
        "key": "a_share_dividend", "name": "A股红利", "asset_class": "A股红利",
        "base_weight": 0.10, "risk": True, "keywords": ("红利", "股息"),
    },
    {
        "key": "us_broad", "name": "美股宽基(标普500)", "asset_class": "海外权益",
        "base_weight": 0.10, "risk": True, "keywords": ("标普500", "标普"),
    },
    {
        "key": "us_tech", "name": "美股科技(纳指100)", "asset_class": "海外权益",
        "base_weight": 0.25, "risk": True, "keywords": ("纳斯达克100", "纳指100", "纳斯达克", "纳指"),
    },
    {
        "key": "gold", "name": "黄金", "asset_class": "黄金",
        "base_weight": 0.25, "risk": True, "keywords": ("黄金", "金ETF"),
    },
    {
        "key": "bond", "name": "债券防御", "asset_class": "债券",
        "base_weight": 0.15, "risk": False, "keywords": (), "defensive": True,
    },
)
SLEEVE_BY_KEY = {s["key"]: s for s in SLEEVES}
STRESS_SHOCKS = {
    "a_share_core": -0.20,
    "a_share_dividend": -0.15,
    "us_broad": -0.20,
    "us_tech": -0.30,
    "gold": -0.15,
    "bond": 0.02,
}


def assign_sleeve(item: Mapping[str, Any]) -> str | None:
    """把一只基金分配到策略资产桶；不适合的返回 None。"""
    name = str(item.get("fund_name") or "")
    upper = name.upper()
    ftype = str(item.get("fund_type") or "")
    nav_kind = str(item.get("nav_kind") or "")
    if nav_kind == "money_yield" or "货币型" in ftype or ftype.startswith("FOF"):
        return None
    if any(k in name for k in ("黄金", "金ETF")) or "黄金" in ftype:
        if any(k in name for k in ("产业", "股票", "矿业", "珠宝", "有色")):
            return None
        return "gold"
    if "债券型" in ftype or "固收" in ftype:
        if "混合二级" in ftype or any(k in name for k in ("转债", "可转换", "二级债")):
            return None
        return "bond"
    if "红利" in name or "股息" in name:
        return "a_share_dividend"
    if "标普500" in name or "S&P 500" in upper or "S&P500" in upper:
        return "us_broad"
    if any(k in name for k in ("纳斯达克100", "纳指100")):
        return "us_tech"
    if "混合型" in ftype:
        return None
    if ftype in ("指数型-股票", "股票型", "指数型-其他") or "指数型-股票" in ftype:
        if any(k in name for k in ("恒生", "港股", "海外", "QDII", "全球", "日经", "德国", "法国",
                                   "美国", "中概", "亚太", "越南", "印度", "标普", "纳斯达克", "纳指")):
            return None
        if any(k in name for k in ("沪深300", "中证500", "创业板", "上证50", "中证1000",
                                   "A500", "科创50", "中证800", "深证100", "中小100", "中证A50")):
            return "a_share_core"
        return None
    return None


def _load_universe_metrics(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    latest = conn.execute("SELECT MAX(snapshot_date) FROM market_nav_snapshot").fetchone()[0]
    if latest:
        rows = conn.execute(
            """
            SELECT m.fund_code, m.nav_kind, m.history_rows, m.history_start, m.history_end,
                   m.latest_unit_nav, m.latest_acc_nav, m.latest_daily_return,
                   m.return_1m, m.return_3m, m.return_6m, m.return_1y, m.return_3y, m.return_5y,
                   m.cagr_3y, m.cagr_5y, m.cagr_since_inception,
                   m.vol_1y, m.vol_3y, m.max_drawdown_1y, m.max_drawdown_3y,
                   m.max_drawdown_5y, m.max_drawdown_since,
                   m.sharpe_1y, m.sharpe_3y, m.calmar_3y, m.positive_days_ratio_1y,
                   m.above_ma200, m.ma200_rising, m.momentum_12m, m.momentum_6m,
                   m.trend_state, m.score_composite, m.outlier_days, m.quality_flag,
                   COALESCE(s.fund_name, m.fund_name) AS fund_name,
                   COALESCE(s.fund_type, m.fund_type) AS fund_type,
                   s.purchase_status, s.purchase_state, s.redeem_status, s.redeem_state,
                   s.fee, s.fee_rate, s.snapshot_date
            FROM market_fund_metrics m
            LEFT JOIN market_nav_snapshot s
              ON s.fund_code = m.fund_code AND s.snapshot_date = ?
            WHERE m.history_rows >= 250
            """,
            (latest,),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT m.*, m.fund_name, m.fund_type,
                   NULL AS purchase_status, NULL AS purchase_state,
                   NULL AS redeem_status, NULL AS redeem_state,
                   NULL AS fee, NULL AS fee_rate, NULL AS snapshot_date
            FROM market_fund_metrics m WHERE m.history_rows >= 250
            """
        ).fetchall()
    return [dict(r) for r in rows]


def _is_lockup(name: str) -> bool:
    return any(k in name for k in LOCKUP_KEYWORDS)


def _fund_rank_key(item: Mapping[str, Any]) -> tuple[float, ...]:
    score = item.get("score_composite")
    sharpe = item.get("sharpe_3y") if item.get("sharpe_3y") is not None else item.get("sharpe_1y")
    r1 = item.get("return_1y")
    rows = item.get("history_rows")
    return (
        float(score) if score is not None else -999.0,
        float(sharpe) if sharpe is not None else -999.0,
        float(r1) if r1 is not None else -999.0,
        float(rows) if rows is not None else 0.0,
    )


def select_sleeve_candidates(
    universe: Sequence[Mapping[str, Any]],
    *,
    top_n: int = 5,
    min_history_rows: int = 750,
    require_3y: bool = True,
) -> dict[str, list[dict[str, Any]]]:
    """每个资产桶内按全市场指标排序、去重份额并返回候选列表。

    仅保留最新全市场快照覆盖的场外基金（排除场内 ETF/未收录代码），避免研究目标
    出现无法在开放式渠道办理的标的；优先选择开放申购/限大额，暂停申购仅在无其他
    候选时作为备选并给出提示。
    """
    out: dict[str, list[dict[str, Any]]] = {s["key"]: [] for s in SLEEVES}
    for item in universe:
        nav_kind = item.get("nav_kind")
        if nav_kind != "net_value":
            continue
        if not item.get("snapshot_date"):
            continue
        if (item.get("purchase_state") or "unknown") == "unknown":
            continue
        if (item.get("history_rows") or 0) < min_history_rows:
            continue
        if require_3y and item.get("return_3y") is None:
            continue
        name = str(item.get("fund_name") or "")
        if _is_lockup(name):
            continue
        if any(k in name for k in ("美元", "现汇", "现钞")):
            continue
        if item.get("score_composite") is None:
            continue
        if item.get("quality_flag") not in (None, "ok"):
            continue
        sleeve = assign_sleeve(item)
        if not sleeve:
            continue
        out[sleeve].append(dict(item))
    result: dict[str, list[dict[str, Any]]] = {}
    for sleeve, items in out.items():
        preferred = [x for x in items if (x.get("purchase_state") or "unknown") in ("open", "limited")]
        pool = preferred if preferred else items
        if sleeve == "bond":
            low_risk = [
                x for x in pool
                if x.get("max_drawdown_3y") is None or float(x["max_drawdown_3y"]) >= -0.12
            ]
            if low_risk:
                pool = low_risk
        ranked = sorted(pool, key=_fund_rank_key, reverse=True)
        deduped: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in ranked:
            key = _dedupe_share_key(str(item.get("fund_name") or ""))
            if key in seen:
                continue
            seen.add(key)
            deduped.append(item)
            if len(deduped) >= top_n:
                break
        result[sleeve] = deduped
    return result


def _trend_active(item: Mapping[str, Any] | None) -> bool:
    if not item:
        return False
    return item.get("above_ma200") == 1 and item.get("ma200_rising") == 1


def _trend_text(item: Mapping[str, Any] | None) -> str:
    if not item:
        return "无可用候选基金"
    above = item.get("above_ma200")
    rising = item.get("ma200_rising")
    if above == 1 and rising == 1:
        return "趋势有效：价格位于200日均线上方且200日均线上行"
    if above == 0:
        return "趋势失效：价格低于200日均线"
    if above == 1 and rising == 0:
        return "趋势失效：200日均线未高于20个交易日前值"
    return "趋势数据不足，按防御处理"


def _target_row_from_candidate(
    item: Mapping[str, Any],
    *,
    sleeve_key: str,
    sleeve_weight: float,
    fund_weight: float,
    base_weight: float,
    active: bool,
) -> dict[str, Any]:
    sleeve_meta = SLEEVE_BY_KEY[sleeve_key]
    code = item["fund_code"]
    purchase_state = item.get("purchase_state") or "unknown"
    purchase_status = item.get("purchase_status")
    redeem_status = item.get("redeem_status")
    trade_note = "unknown（未匹配到最新全市场快照）"
    if item.get("snapshot_date"):
        state_label = {
            "open": "开放", "limited": "限大额",
            "suspended": "暂停", "unknown": "unknown",
        }.get(purchase_state, "unknown")
        trade_note = f"{purchase_status or 'unknown'}（{state_label}）"
    return {
        "fund_code": code,
        "fund_name": item.get("fund_name"),
        "fund_type": item.get("fund_type"),
        "asset_class": sleeve_meta["asset_class"],
        "sleeve_key": sleeve_key,
        "sleeve_name": sleeve_meta["name"],
        "role": sleeve_meta["name"],
        "base_weight": round(base_weight, 6),
        "sleeve_weight": round(sleeve_weight, 6),
        "target_weight": round(fund_weight, 6),
        "latest_unit_nav": item.get("latest_unit_nav"),
        "latest_snapshot_date": item.get("snapshot_date"),
        "signal_date": item.get("history_end"),
        "signal_state": "active" if active else ("defensive_always" if sleeve_key == "bond" else "inactive_defensive"),
        "signal_text": _trend_text(item) if sleeve_key != "bond" else "债券防御资产，始终持有",
        "active": bool(active),
        "above_ma200": item.get("above_ma200"),
        "ma200": None,
        "ma200_rising": item.get("ma200_rising"),
        "purchase_status": purchase_status,
        "purchase_state": purchase_state,
        "redeem_status": redeem_status,
        "redeem_state": item.get("redeem_state") or "unknown",
        "fee": item.get("fee"),
        "trade_status_note": trade_note,
        "metrics": {
            "history_rows": item.get("history_rows"),
            "history_start": item.get("history_start"),
            "history_end": item.get("history_end"),
            "return_1m": item.get("return_1m"),
            "return_3m": item.get("return_3m"),
            "return_6m": item.get("return_6m"),
            "return_1y": item.get("return_1y"),
            "return_3y": item.get("return_3y"),
            "return_5y": item.get("return_5y"),
            "cagr_3y": item.get("cagr_3y"),
            "vol_1y": item.get("vol_1y"),
            "vol_3y": item.get("vol_3y"),
            "max_drawdown_1y": item.get("max_drawdown_1y"),
            "max_drawdown_3y": item.get("max_drawdown_3y"),
            "sharpe_1y": item.get("sharpe_1y"),
            "sharpe_3y": item.get("sharpe_3y"),
            "calmar_3y": item.get("calmar_3y"),
            "score_composite": item.get("score_composite"),
            "trend_state": item.get("trend_state"),
        },
    }


def _round_weights_keep_sum(weights: dict[str, float]) -> dict[str, float]:
    rounded = {k: round(float(v), 6) for k, v in weights.items() if v > 1e-9}
    total = sum(rounded.values())
    if total > 0:
        residual = round(1.0 - total, 6)
        if abs(residual) > 0 and rounded:
            key = max(rounded, key=lambda k: rounded[k])
            rounded[key] = round(rounded[key] + residual, 6)
    return rounded


def build_full_universe_target(
    market_db_path: Path | str | None = None,
    *,
    as_of: str | None = None,
) -> dict[str, Any]:
    """基于全市场筛选与趋势过滤生成当前研究目标组合。"""
    path = _resolve_path(market_db_path, default_market_db_path())
    if not path.exists():
        raise MarketAgentError(f"市场库不存在: {path}")
    conn = connect_market_db(path, read_only=True)
    try:
        if not _table_exists(conn, "market_fund_metrics"):
            raise MarketAgentError("market_fund_metrics 表不存在，请先运行 compute-metrics")
        universe = _load_universe_metrics(conn)
    finally:
        conn.close()
    if not universe:
        return {
            "available": False,
            "message": "尚无全市场历史指标（market_fund_metrics 为空），请先完成历史抓取与指标计算。",
            "target_weights": {},
            "constituents": [],
            "warnings": ["全市场历史指标为空。"],
            "research_only": RESEARCH_ONLY,
            "is_formal_advice": IS_FORMAL_ADVICE,
            "disclaimer": RESEARCH_DISCLAIMER,
        }
    candidates_by_sleeve = select_sleeve_candidates(
        universe, top_n=5, min_history_rows=750, require_3y=True)
    # 若某些桶 3 年门槛下为空，依次放宽到 500/250 行与 2 年历史
    empty_sleeves = [k for k, v in candidates_by_sleeve.items() if not v]
    if empty_sleeves:
        relaxed = select_sleeve_candidates(
            universe, top_n=5, min_history_rows=500, require_3y=False)
        for k in empty_sleeves:
            candidates_by_sleeve[k] = relaxed.get(k, [])
    empty_sleeves = [k for k, v in candidates_by_sleeve.items() if not v]
    if empty_sleeves:
        relaxed = select_sleeve_candidates(
            universe, top_n=5, min_history_rows=250, require_3y=False)
        for k in empty_sleeves:
            candidates_by_sleeve[k] = relaxed.get(k, [])
    sleeves_out: list[dict[str, Any]] = []
    weights: dict[str, float] = {}
    constituents: list[dict[str, Any]] = []
    warnings: list[str] = []
    inactive_weight = 0.0
    sleeve_decisions: dict[str, dict[str, Any]] = {}
    for sleeve in SLEEVES:
        key = sleeve["key"]
        base_w = float(sleeve["base_weight"])
        cands = candidates_by_sleeve.get(key) or []
        top = cands[0] if cands else None
        if sleeve.get("defensive"):
            active = True
            reason = "防御资产，始终持有"
        elif top is None:
            active = False
            reason = "无满足历史与指标条件的候选基金，权重转入债券防御"
            warnings.append(f"{sleeve['name']} 未找到合格候选基金，权重转入债券防御。")
        else:
            active = _trend_active(top)
            reason = _trend_text(top)
        sleeve_decisions[key] = {
            "key": key, "name": sleeve["name"], "asset_class": sleeve["asset_class"],
            "base_weight": base_w, "risk": bool(sleeve["risk"]),
            "active": active, "reason": reason,
            "selected_code": top.get("fund_code") if top else None,
        }
        sleeves_out.append(sleeve_decisions[key])
        if not active and sleeve["risk"]:
            inactive_weight += base_w
            # 仍记录候选但目标权重为 0
            if top is not None:
                constituents.append(_target_row_from_candidate(
                    top, sleeve_key=key, sleeve_weight=0.0, fund_weight=0.0,
                    base_weight=base_w, active=False,
                ))
    # 债券桶获得基础权重 + 失效风险仓位
    bond_cands = candidates_by_sleeve.get("bond") or []
    bond_target_total = float(SLEEVE_BY_KEY["bond"]["base_weight"]) + inactive_weight
    if bond_cands:
        if len(bond_cands) >= 2 and bond_target_total > 0:
            bond_splits = [(bond_cands[0], 0.6), (bond_cands[1], 0.4)]
        else:
            bond_splits = [(bond_cands[0], 1.0)]
        for item, share in bond_splits:
            fw = bond_target_total * share
            weights[item["fund_code"]] = weights.get(item["fund_code"], 0.0) + fw
            constituents.append(_target_row_from_candidate(
                item, sleeve_key="bond", sleeve_weight=bond_target_total,
                fund_weight=fw, base_weight=float(SLEEVE_BY_KEY["bond"]["base_weight"]),
                active=True,
            ))
            ps = item.get("purchase_state") or "unknown"
            if ps == "limited":
                warnings.append(
                    f"{item['fund_code']} {item.get('fund_name')} 申购状态为「限大额」，目标权重"
                    f" {format_pct(fw, 1)} 可能受单日额度限制。")
            elif ps == "suspended":
                warnings.append(
                    f"{item['fund_code']} {item.get('fund_name')} 申购状态为「暂停申购」，"
                    f"目标权重 {format_pct(fw, 1)} 的可执行性需关注。")
    else:
        warnings.append("债券桶未找到合格候选基金，目标组合存在未分配权重（需检查历史指标）。")
    # 活跃风险桶分配
    for sleeve in SLEEVES:
        if sleeve.get("defensive"):
            continue
        key = sleeve["key"]
        dec = sleeve_decisions[key]
        if not dec["active"]:
            continue
        cands = candidates_by_sleeve.get(key) or []
        base_w = float(sleeve["base_weight"])
        top = cands[0]
        active_second = (
            len(cands) >= 2 and _trend_active(cands[1])
            and (cands[1].get("purchase_state") or "unknown") != "suspended"
        )
        if active_second:
            splits = [(cands[0], 0.6), (cands[1], 0.4)]
        else:
            splits = [(cands[0], 1.0)]
        for item, share in splits:
            fw = base_w * share
            weights[item["fund_code"]] = weights.get(item["fund_code"], 0.0) + fw
            constituents.append(_target_row_from_candidate(
                item, sleeve_key=key, sleeve_weight=base_w, fund_weight=fw,
                base_weight=base_w, active=True,
            ))
            ps = item.get("purchase_state") or "unknown"
            if ps == "limited":
                warnings.append(
                    f"{item['fund_code']} {item.get('fund_name')} 申购状态为「限大额」，目标权重"
                    f" {format_pct(fw, 1)} 可能受单日额度限制。")
            elif ps == "suspended":
                warnings.append(
                    f"{item['fund_code']} {item.get('fund_name')} 申购状态为「暂停申购」，"
                    f"目标权重 {format_pct(fw, 1)} 的可执行性需关注。")
        if top is not None:
            dec["selected_code"] = top.get("fund_code")
            dec["selected_name"] = top.get("fund_name")
            dec["trend_active"] = True
    weights = _round_weights_keep_sum(weights)
    # 按目标权重更新 constituent 的映射与排序
    for c in constituents:
        c["target_weight"] = round(weights.get(c["fund_code"], 0.0), 6)
    constituents.sort(key=lambda x: (-float(x["target_weight"]), x["fund_code"]))
    risk_weight = round(sum(
        w for code, w in weights.items()
        if any(c["fund_code"] == code and c["sleeve_key"] != "bond" for c in constituents)
    ), 6)
    as_of_date = max(
        (str(x.get("history_end")) for x in universe if x.get("history_end")),
        default=as_of,
    ) if as_of is None else as_of
    candidates_out = {}
    for key, cands in candidates_by_sleeve.items():
        candidates_out[key] = [
            {
                "fund_code": x["fund_code"], "fund_name": x.get("fund_name"),
                "fund_type": x.get("fund_type"), "history_rows": x.get("history_rows"),
                "latest_unit_nav": x.get("latest_unit_nav"),
                "return_1m": x.get("return_1m"), "return_3m": x.get("return_3m"),
                "return_6m": x.get("return_6m"), "return_1y": x.get("return_1y"),
                "return_3y": x.get("return_3y"), "return_5y": x.get("return_5y"),
                "max_drawdown_1y": x.get("max_drawdown_1y"),
                "max_drawdown_3y": x.get("max_drawdown_3y"),
                "vol_1y": x.get("vol_1y"), "sharpe_1y": x.get("sharpe_1y"),
                "sharpe_3y": x.get("sharpe_3y"), "score_composite": x.get("score_composite"),
                "above_ma200": x.get("above_ma200"), "ma200_rising": x.get("ma200_rising"),
                "trend_state": x.get("trend_state"), "purchase_status": x.get("purchase_status"),
                "purchase_state": x.get("purchase_state"), "fee": x.get("fee"),
            }
            for x in cands
        ]
    return {
        "available": bool(weights),
        "as_of": as_of_date,
        "strategy_id": "w26_full_universe_target8_v1",
        "strategy_name": "8%目标·全市场多资产趋势决策（研究沙盒）",
        "sleeves": sleeves_out,
        "target_weights": weights,
        "constituents": constituents,
        "risk_asset_weight": risk_weight,
        "defensive_weight": round(sum(
            w for code, w in weights.items()
            if any(c["fund_code"] == code and c["sleeve_key"] == "bond" for c in constituents)
        ), 6),
        "candidates_by_sleeve": candidates_out,
        "inactive_risk_weight_moved_to_bond": round(inactive_weight, 6),
        "warnings": warnings,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "disclaimer": RESEARCH_DISCLAIMER,
    }


def _align_portfolio_returns(
    market_db_path: Path | str,
    weights: Mapping[str, float],
    *,
    lookback_days: int = 1095,
) -> tuple[list[str], list[float]]:
    codes = [c for c, w in weights.items() if w > 0]
    if not codes:
        return [], []
    conn = connect_market_db(market_db_path, read_only=True)
    try:
        end_row = conn.execute(
            "SELECT MAX(nav_date) FROM market_fund_nav_history WHERE fund_code IN (%s)"
            % ",".join("?" for _ in codes), tuple(codes),
        ).fetchone()
        end_date = end_row[0] if end_row else None
        if not end_date:
            return [], []
        start_date = (date.fromisoformat(end_date) - timedelta(days=lookback_days + 5)).isoformat()
        per_fund: dict[str, dict[str, float]] = {}
        all_dates: set[str] = set()
        for code in codes:
            rows = conn.execute(
                """
                SELECT nav_date, daily_return, unit_nav FROM market_fund_nav_history
                WHERE fund_code=? AND nav_date>=? AND nav_date<=? ORDER BY nav_date
                """,
                (code, start_date, end_date),
            ).fetchall()
            if not rows:
                continue
            mapping: dict[str, float] = {}
            prev_unit = None
            for day, dr, unit in rows:
                ret = dr
                if ret is None and unit is not None and prev_unit and prev_unit > 0:
                    ret = float(unit) / prev_unit - 1.0
                if unit is not None:
                    prev_unit = float(unit)
                if ret is None:
                    ret = 0.0
                mapping[str(day)] = float(ret)
                all_dates.add(str(day))
            per_fund[code] = mapping
        if not per_fund:
            return [], []
        dates = sorted(all_dates)
        if len(dates) < 2:
            return [], []
        # 权重按可用基金重新归一化
        avail_w = {c: float(w) for c, w in weights.items() if c in per_fund}
        total_w = sum(avail_w.values())
        if total_w <= 0:
            return [], []
        avail_w = {c: w / total_w for c, w in avail_w.items()}
        last_ret = {c: 0.0 for c in avail_w}
        port_rets: list[float] = []
        for day in dates:
            day_ret = 0.0
            for code, w in avail_w.items():
                dmap = per_fund[code]
                if day in dmap:
                    last_ret[code] = dmap[day]
                day_ret += w * last_ret[code]
            port_rets.append(day_ret)
        # 构建净值曲线（首日=1）
        tri = [1.0]
        for ret in port_rets[1:]:
            tri.append(tri[-1] * (1.0 + ret))
        return dates, tri
    finally:
        conn.close()


def compute_portfolio_risk(
    market_db_path: Path | str,
    target: Mapping[str, Any],
    *,
    lookback_days: int = 1095,
) -> dict[str, Any]:
    weights = target.get("target_weights") or {}
    dates, tri = _align_portfolio_returns(market_db_path, weights, lookback_days=lookback_days)
    if len(tri) < 30:
        return {
            "available": False,
            "message": "目标组合历史净值不足，无法计算组合风险指标（不填造数据）。",
            "lookback_days": lookback_days,
        }
    rets = [tri[i] / tri[i - 1] - 1.0 for i in range(1, len(tri))]
    days = (date.fromisoformat(dates[-1]) - date.fromisoformat(dates[0])).days
    years = max(days / 365.25, 1e-9)
    cagr = (tri[-1] / tri[0]) ** (1.0 / years) - 1.0
    peak = tri[0]
    max_dd = 0.0
    for v in tri:
        if v > peak:
            peak = v
        dd = v / peak - 1.0
        if dd < max_dd:
            max_dd = dd
    vol = None
    sharpe = None
    if len(rets) >= 2:
        mean_d = sum(rets) / len(rets)
        var_d = sum((x - mean_d) ** 2 for x in rets) / (len(rets) - 1)
        std_d = math.sqrt(var_d)
        vol = std_d * math.sqrt(252)
        if vol > 0:
            sharpe = (mean_d * 252 - 0.02) / vol
    sorted_rets = sorted(rets)
    var_idx = max(0, int(len(sorted_rets) * 0.05) - 1)
    var_95_1d = sorted_rets[var_idx] if sorted_rets else None
    var_95_1m = var_95_1d * math.sqrt(21) if var_95_1d is not None else None
    stress = 0.0
    sleeve_weight_map: dict[str, float] = {}
    for c in target.get("constituents", []):
        key = c.get("sleeve_key")
        if key:
            sleeve_weight_map[key] = sleeve_weight_map.get(key, 0.0) + float(c.get("target_weight") or 0.0)
    stress_breakdown = {}
    for sleeve_key, w in sleeve_weight_map.items():
        shock = STRESS_SHOCKS.get(sleeve_key, 0.0)
        impact = w * shock
        stress += impact
        stress_breakdown[sleeve_key] = {"weight": round(w, 6), "shock": shock, "impact": round(impact, 6)}
    return {
        "available": True,
        "start_date": dates[0],
        "end_date": dates[-1],
        "lookback_days": lookback_days,
        "cagr": round(cagr, 6),
        "max_drawdown": round(max_dd, 6),
        "annualized_volatility": round(vol, 6) if vol is not None else None,
        "sharpe_ratio": round(sharpe, 4) if sharpe is not None else None,
        "var_95_1d": round(var_95_1d, 6) if var_95_1d is not None else None,
        "var_95_1m_approx": round(var_95_1m, 6) if var_95_1m is not None else None,
        "stress_test": {
            "description": "情景压力测试（非预测）：A股核心-20%、红利-15%、美股宽基-20%、美股科技-30%、黄金-15%、债券+2%",
            "portfolio_impact": round(stress, 6),
            "breakdown": stress_breakdown,
        },
    }


def _reference_backtest(market_db_path: Path, reference: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
    if reference is not None:
        return dict(reference)
    cached = load_latest_strategy_run(market_db_path, STRATEGY_ID)
    if cached and cached.get("metrics"):
        return {
            "strategy_id": cached.get("strategy_id"),
            "start_date": cached.get("start_date"),
            "end_date": cached.get("end_date"),
            "metrics": cached.get("metrics"),
            "target_weights": cached.get("target_portfolio", {}).get("target_weights")
            if isinstance(cached.get("target_portfolio"), Mapping) else cached.get("target_portfolio"),
            "rules": cached.get("rules"),
            "source": "market_db.strategy_runs",
        }
    try:
        _meta, histories = load_strategy_history(market_db_path)
        if not histories:
            return None
        res = run_backtest_8pct(
            histories=histories, market_db_path=market_db_path,
            include_curve=False, with_cost_sensitivity=False, with_benchmarks=True,
        )
        return {
            "strategy_id": res.get("strategy_id"),
            "start_date": res.get("start_date"),
            "end_date": res.get("end_date"),
            "metrics": res.get("metrics"),
            "benchmarks": res.get("benchmarks"),
            "rules": res.get("rules"),
            "source": "live_recompute",
        }
    except Exception:
        return None


def build_decision(
    market_db_path: Path | str | None = None,
    *,
    target_return: float = TARGET_ANNUAL_RETURN,
    as_of: str | None = None,
    reference_strategy_result: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """完整决策输出：市场视图 + 资产配置 + 全市场选基 + 组合风险 + 目标评估。"""
    path = _resolve_path(market_db_path, default_market_db_path())
    overview = get_full_market_overview(path)
    regime = overview.get("regime") or {}
    rotation = overview.get("type_rotation") or {}
    status = overview.get("metrics_status") or get_metrics_status(path)
    target = build_full_universe_target(path, as_of=as_of)
    risk = compute_portfolio_risk(path, target) if target.get("available") else {
        "available": False, "message": "目标组合不可用",
    }
    ref = _reference_backtest(path, reference_strategy_result)
    warnings: list[str] = list(target.get("warnings") or [])
    if not status.get("metrics_rows"):
        warnings.append("全市场历史指标尚未计算；决策中的全市场选基可能为空。")
    else:
        warnings.append(
            f"历史指标覆盖 {status.get('history_funds', 0):,} 只基金 / "
            f"{status.get('metrics_rows', 0):,} 条评分记录"
            f"（历史区间 {status.get('history_min_date')} ~ {status.get('history_max_date')}）。"
        )
    warnings.append(
        "全市场筛选基于当前存续基金的历史净值（存在幸存者偏差）；回测参考来自 6 只代表基金的固定样本，"
        "当前选基结果与历史回测样本不完全相同，均不代表未来收益。")
    goal_assessment = None
    if ref and (ref.get("metrics") or {}).get("cagr") is not None:
        ref_cagr = float(ref["metrics"]["cagr"])
        ref_dd = ref["metrics"].get("max_drawdown")
        goal_assessment = {
            "target_annual_return": target_return,
            "reference_backtest_cagr": ref_cagr,
            "reference_backtest_max_drawdown": ref_dd,
            "difference": round(ref_cagr - target_return, 6),
            "status": (
                "backtest_near_target"
                if abs(ref_cagr - target_return) <= 0.01
                else ("backtest_above_target" if ref_cagr > target_return else "backtest_below_target")
            ),
            "note": (
                "历史参考回测年化与 8% 目标接近，但过去表现不代表未来；"
                "当前全市场选基组合的实盘表现可能显著偏离历史。"
            ),
        }
    return {
        "generated_at": now_iso(),
        "as_of": target.get("as_of") or regime.get("as_of") or status.get("history_max_date"),
        "target_annual_return": target_return,
        "market_view": {
            "regime": regime,
            "snapshot_summary": (overview.get("snapshot_analysis") or {}).get("summary_text"),
            "snapshot_date": (overview.get("snapshot_analysis") or {}).get("snapshot_date"),
            "type_rotation_leaders_1y": rotation.get("leaders_1y") or [],
            "type_rotation_laggards_1y": rotation.get("laggards_1y") or [],
            "top_return_1y": overview.get("top_return_1y") or [],
        },
        "target_portfolio": target,
        "target_weights": target.get("target_weights") or {},
        "portfolio_risk": risk,
        "reference_backtest": ref,
        "goal_assessment": goal_assessment,
        "data_coverage": status,
        "warnings": warnings,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "disclaimer": RESEARCH_DISCLAIMER,
    }


def render_decision_markdown(decision: Mapping[str, Any]) -> str:
    mv = decision.get("market_view") or {}
    reg = mv.get("regime") or {}
    target = decision.get("target_portfolio") or {}
    risk = decision.get("portfolio_risk") or {}
    ref = decision.get("reference_backtest") or {}
    goal = decision.get("goal_assessment") or {}
    lines = [
        "# 全市场决策研究报告（研究沙盒）",
        "",
        f"> 生成时间：{decision.get('generated_at')}；数据截至：{decision.get('as_of')}。"
        "research_only=True，is_formal_advice=False，不构成任何正式投资建议或收益承诺。",
        "",
        "## 一、市场状态",
        f"- 状态：{reg.get('regime_label', 'unknown')}（评分 {reg.get('regime_score')}）",
        f"- {reg.get('explanation', '历史宽度数据不足。')}",
    ]
    if mv.get("snapshot_summary"):
        lines.append(f"- 最新全市场快照：{mv['snapshot_summary']}")
    leaders = mv.get("type_rotation_leaders_1y") or []
    laggards = mv.get("type_rotation_laggards_1y") or []
    if leaders:
        lines.append("- 近1年类型中位收益领先：" + "；".join(
            f"{x['fund_type']} {format_pct(x.get('median_return_1y'))}" for x in leaders[:5]))
    if laggards:
        lines.append("- 近1年类型中位收益落后：" + "；".join(
            f"{x['fund_type']} {format_pct(x.get('median_return_1y'))}" for x in laggards[:5]))
    lines.extend(["", "## 二、资产配置与当前目标组合"])
    sleeves = target.get("sleeves") or []
    if sleeves:
        lines.append("| 资产桶 | 基准权重 | 当前信号 | 状态 | 说明 |")
        lines.append("| --- | --- | --- | --- | --- |")
        for s in sleeves:
            lines.append(
                f"| {s.get('name')} | {format_pct(s.get('base_weight'), 1)} | "
                f"{'有效' if s.get('active') else '失效'} | "
                f"{s.get('selected_code') or '无'} | {s.get('reason')} |")
    constituents = target.get("constituents") or []
    if constituents:
        lines.append("")
        lines.append("| 代码 | 名称 | 资产桶 | 趋势信号 | 目标权重 | 近1年 | 近3年 | 最大回撤3年 | 夏普3年 | 申购状态 |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
        for c in constituents:
            m = c.get("metrics") or {}
            lines.append(
                f"| {c.get('fund_code')} | {c.get('fund_name')} | {c.get('sleeve_name')} | "
                f"{c.get('signal_text')} | {format_pct(c.get('target_weight'), 1)} | "
                f"{format_pct(m.get('return_1y'))} | {format_pct(m.get('return_3y'))} | "
                f"{format_pct(m.get('max_drawdown_3y'))} | {m.get('sharpe_3y')} | "
                f"{c.get('purchase_status') or 'unknown'} |")
        lines.append("")
        lines.append(
            f"当前风险资产目标仓位 {format_pct(target.get('risk_asset_weight'), 1)}，"
            f"债券防御仓位 {format_pct(target.get('defensive_weight'), 1)}。")
    else:
        lines.append("- 当前无可用目标组合（请先完成历史抓取与指标计算）。")
    if risk.get("available"):
        lines.extend([
            "", "## 三、目标组合风险与压力测试",
            f"- 历史区间：{risk.get('start_date')} ~ {risk.get('end_date')}（{risk.get('lookback_days')} 天）",
            f"- 区间年化收益：{format_pct(risk.get('cagr'))}；最大回撤：{format_pct(risk.get('max_drawdown'))}；"
            f"年化波动：{format_pct(risk.get('annualized_volatility'))}；夏普：{risk.get('sharpe_ratio')}",
            f"- 单日 VaR 95%：{format_pct(risk.get('var_95_1d'))}；1个月近似 VaR 95%：{format_pct(risk.get('var_95_1m_approx'))}",
            f"- {risk.get('stress_test', {}).get('description')}；组合冲击估算："
            f"{format_pct(risk.get('stress_test', {}).get('portfolio_impact'))}",
        ])
    else:
        lines.extend(["", "## 三、目标组合风险", f"- {risk.get('message')}"])
    if ref and ref.get("metrics"):
        m = ref["metrics"]
        lines.extend([
            "", "## 四、8% 目标历史参考回测（6 只代表基金固定样本）",
            f"- 回测区间：{ref.get('start_date')} ~ {ref.get('end_date')}；年化收益：{format_pct(m.get('cagr'))}；"
            f"最大回撤：{format_pct(m.get('max_drawdown'))}；年化波动：{format_pct(m.get('annualized_volatility'))}；"
            f"夏普：{m.get('sharpe_ratio')}",
        ])
    if goal:
        lines.append(
            f"- 目标评估：目标 {format_pct(goal.get('target_annual_return'))}，历史参考 "
            f"{format_pct(goal.get('reference_backtest_cagr'))}（状态 {goal.get('status')}）。"
            f"{goal.get('note')}")
    if decision.get("warnings"):
        lines.extend(["", "## 五、风险提示与局限"])
        for w in decision["warnings"]:
            lines.append(f"- {w}")
    lines.extend(["", "---", RESEARCH_DISCLAIMER, ""])
    return "\n".join(lines)
