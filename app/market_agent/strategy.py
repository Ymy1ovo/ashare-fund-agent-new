"""W25 年化 8% 目标·全球多资产趋势策略（研究沙盒，非正式投资建议）。

策略规则（固定、可复现、无未来数据泄漏）：
- 候选池：6 只场外基金（A股宽基/红利、美股标普500/纳指100、黄金、纯债）；
- 基准权重：15% / 10% / 10% / 25% / 25% / 15%；
- 趋势过滤：风险资产总收益指数收盘价 > 200 日均线，且 200 日均线高于
  20 个交易日前值；否则该资产基准仓位转入纯债防御；
- 调仓：每月最后一个交易日收盘后产生信号，下一交易日（T+1）收盘执行；
- 成本：按换手成交额单边 0.20% 计费（买入+卖出各计一次）；
- 总收益口径：单位净值 + 每份现金分红按除息日再投资；
- 8% 是研究目标而非收益保证，历史回测不预示未来表现。
"""
from __future__ import annotations

import math
import statistics
from datetime import date
from pathlib import Path
from typing import Any, Mapping, Sequence

from app.market_agent.store import (
    get_fund_by_code,
    load_strategy_history,
)
from app.market_agent.utils import (
    IS_FORMAL_ADVICE,
    RESEARCH_DISCLAIMER,
    RESEARCH_ONLY,
    MarketAgentError,
    compute_performance_metrics,
    normalize_date,
)

STRATEGY_ID = "w25_target8_global_multasset_trend_v1"
STRATEGY_NAME = "8%目标·全球多资产趋势策略（研究沙盒）"
TARGET_ANNUAL_RETURN = 0.08
BACKTEST_START_DATE = "2016-01-04"
TREND_LOOKBACK_DAYS = 200
TREND_SLOPE_DAYS = 20
COST_ASSUMPTION_ONE_WAY = 0.002
RISK_FREE_RATE = 0.02
DEFENSIVE_CODE = "000015"
REBALANCE_RULE = "月末最后交易日生成信号，下一交易日收盘执行（T+1）"
SIGNAL_RULE_TEXT = (
    "风险资产总收益指数收盘价高于200日均线，且200日均线高于20个交易日前的值；"
    "否则该资产基准仓位转入纯债防御"
)

CANDIDATES: tuple[dict[str, Any], ...] = (
    {
        "fund_code": "110020",
        "fund_name": "易方达沪深300ETF联接A",
        "asset_class": "A股宽基",
        "role": "A股核心宽基",
        "base_weight": 0.15,
        "defensive": False,
        "note": "沪深300场外指数联接基金",
    },
    {
        "fund_code": "090010",
        "fund_name": "大成中证红利指数A",
        "asset_class": "A股红利",
        "role": "A股红利/价值",
        "base_weight": 0.10,
        "defensive": False,
        "note": "中证红利场外指数基金",
    },
    {
        "fund_code": "050025",
        "fund_name": "博时标普500ETF联接A",
        "asset_class": "海外权益",
        "role": "美股标普500",
        "base_weight": 0.10,
        "defensive": False,
        "note": "标普500 QDII场外联接基金",
    },
    {
        "fund_code": "270042",
        "fund_name": "广发纳斯达克100ETF联接A",
        "asset_class": "海外权益",
        "role": "美股纳斯达克100",
        "base_weight": 0.25,
        "defensive": False,
        "note": "纳斯达克100 QDII场外联接基金",
    },
    {
        "fund_code": "000216",
        "fund_name": "华安黄金ETF联接A",
        "asset_class": "黄金",
        "role": "黄金",
        "base_weight": 0.25,
        "defensive": False,
        "note": "国内黄金ETF场外联接基金",
    },
    {
        "fund_code": "000015",
        "fund_name": "华夏纯债A",
        "asset_class": "债券",
        "role": "防御/现金替代",
        "base_weight": 0.15,
        "defensive": True,
        "note": "中长期纯债基金，作为趋势失效时的防御仓位",
    },
)
CANDIDATE_BY_CODE: dict[str, dict[str, Any]] = {c["fund_code"]: c for c in CANDIDATES}
BASE_WEIGHTS: dict[str, float] = {c["fund_code"]: float(c["base_weight"]) for c in CANDIDATES}


def _normalize_weight_map(weights: Mapping[str, float]) -> dict[str, float]:
    clean = {}
    for code, w in weights.items():
        val = float(w)
        if not math.isfinite(val) or val < 0:
            raise MarketAgentError(f"非法权重: {code}={w!r}")
        clean[code] = val
    total = sum(clean.values())
    if total <= 0:
        raise MarketAgentError("权重合计必须大于0")
    return {code: val / total for code, val in clean.items()}


def _rolling_mean(values: Sequence[float | None], end_idx: int, window: int) -> float | None:
    start = end_idx - window + 1
    if start < 0:
        return None
    chunk = values[start:end_idx + 1]
    if any(v is None for v in chunk):
        return None
    return sum(chunk) / window  # type: ignore[arg-type]


def compute_signals(
    histories: Mapping[str, Sequence[Mapping[str, Any]]],
    *,
    as_of: str | None = None,
    lookback: int = TREND_LOOKBACK_DAYS,
    slope_days: int = TREND_SLOPE_DAYS,
) -> list[dict[str, Any]]:
    """基于总收益指数计算各候选基金当前趋势信号（无未来数据）。"""
    as_of_norm = normalize_date(as_of) if as_of else None
    signals: list[dict[str, Any]] = []
    for cand in CANDIDATES:
        code = cand["fund_code"]
        raw_rows = list(histories.get(code) or [])
        rows = []
        for row in raw_rows:
            day = normalize_date(row.get("trade_date"))
            tri = row.get("total_return_index")
            if day is None or tri is None:
                continue
            if as_of_norm and day > as_of_norm:
                continue
            rows.append((day, float(tri), row.get("unit_nav")))
        rows.sort(key=lambda x: x[0])
        item: dict[str, Any] = {
            "fund_code": code,
            "fund_name": cand["fund_name"],
            "asset_class": cand["asset_class"],
            "role": cand["role"],
            "base_weight": float(cand["base_weight"]),
            "defensive": bool(cand.get("defensive")),
            "signal_date": rows[-1][0] if rows else None,
            "history_days": len(rows),
            "latest_unit_nav": rows[-1][2] if rows else None,
            "total_return_index": rows[-1][1] if rows else None,
            "ma200": None,
            "ma200_prev": None,
            "ma200_rising": None,
            "active": False,
            "signal_state": "insufficient_history",
            "signal_text": "历史数据不足，按防御处理",
        }
        if cand.get("defensive"):
            item["active"] = True
            item["signal_state"] = "defensive_always"
            item["signal_text"] = "防御资产，始终持有"
            signals.append(item)
            continue
        values = [r[1] for r in rows]
        if len(values) < lookback + slope_days:
            signals.append(item)
            continue
        latest = values[-1]
        ma = _rolling_mean(values, len(values) - 1, lookback)
        ma_prev = _rolling_mean(values, len(values) - 1 - slope_days, lookback)
        if ma is None or ma_prev is None:
            signals.append(item)
            continue
        above = latest > ma
        rising = ma > ma_prev
        active = bool(above and rising)
        if active:
            state = "active"
            text = "趋势有效：价格位于200日均线上方且均线上行"
        elif not above:
            state = "below_ma200"
            text = "趋势失效：价格低于200日均线"
        else:
            state = "ma200_not_rising"
            text = "趋势失效：200日均线未高于20个交易日前值"
        item.update({
            "ma200": round(ma, 6),
            "ma200_prev": round(ma_prev, 6),
            "ma200_rising": rising,
            "above_ma200": above,
            "active": active,
            "signal_state": state,
            "signal_text": text,
        })
        signals.append(item)
    return signals


def build_target_weights(
    signals: Sequence[Mapping[str, Any]],
    base_weights: Mapping[str, float] | None = None,
) -> dict[str, float]:
    """由信号与基准权重生成目标权重；失效风险资产仓位转入防御债券。"""
    weights = dict(base_weights or BASE_WEIGHTS)
    target: dict[str, float] = {}
    defensive_add = 0.0
    for sig in signals:
        code = sig["fund_code"]
        bw = float(weights.get(code, 0.0))
        if sig.get("defensive"):
            target[code] = target.get(code, 0.0) + bw
        elif sig.get("active"):
            target[code] = target.get(code, 0.0) + bw
        else:
            defensive_add += bw
    if defensive_add > 0:
        target[DEFENSIVE_CODE] = target.get(DEFENSIVE_CODE, 0.0) + defensive_add
    target = _normalize_weight_map(target or {DEFENSIVE_CODE: 1.0})
    rounded = {code: round(w, 6) for code, w in target.items()}
    residual = round(1.0 - sum(rounded.values()), 6)
    if residual != 0:
        rounded[DEFENSIVE_CODE] = round(rounded.get(DEFENSIVE_CODE, 0.0) + residual, 6)
    # 保持所有候选代码存在（权重可为0）
    for cand in CANDIDATES:
        rounded.setdefault(cand["fund_code"], 0.0)
    return rounded


def build_target_portfolio(
    market_db_path: Path | str | None = None,
    *,
    histories: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    as_of: str | None = None,
    formal_db_path: Path | str | None = None,
) -> dict[str, Any]:
    """生成当前目标配置组合与可执行性提示（研究沙盒）。"""
    if histories is None:
        _meta, histories = load_strategy_history(market_db_path)
    if not histories or all(not histories.get(c["fund_code"]) for c in CANDIDATES):
        return {
            "available": False,
            "as_of": None,
            "strategy_id": STRATEGY_ID,
            "strategy_name": STRATEGY_NAME,
            "message": "尚无策略候选历史，请先运行 refresh-strategy 准备候选基金总收益历史。",
            "signals": [],
            "target_weights": {},
            "constituents": [],
            "warnings": [],
            "research_only": RESEARCH_ONLY,
            "is_formal_advice": IS_FORMAL_ADVICE,
            "disclaimer": RESEARCH_DISCLAIMER,
        }
    signals = compute_signals(histories, as_of=as_of)
    target = build_target_weights(signals)
    constituents = []
    warnings: list[str] = []
    for sig in signals:
        code = sig["fund_code"]
        snapshot = get_fund_by_code(market_db_path, code) if market_db_path else None
        snap = snapshot or {}
        unit_nav = snap.get("unit_nav")
        if unit_nav is None:
            unit_nav = sig.get("latest_unit_nav")
        name = snap.get("fund_name") or sig.get("fund_name")
        purchase_status = snap.get("purchase_status")
        purchase_state = snap.get("purchase_state") or "unknown"
        redeem_status = snap.get("redeem_status")
        redeem_state = snap.get("redeem_state") or "unknown"
        fee = snap.get("fee")
        snapshot_date = snap.get("snapshot_date")
        trade_note = "unknown（未匹配到最新全市场快照）"
        if snapshot:
            label = purchase_status or "unknown"
            state_label = {
                "open": "开放", "limited": "限大额",
                "suspended": "暂停", "unknown": "unknown",
            }.get(purchase_state, "unknown")
            trade_note = f"{label}（{state_label}）"
            target_w = float(target.get(code, 0.0))
            if purchase_state == "suspended":
                warnings.append(
                    f"{code} {name} 最新快照申购状态为「{label}」；当前研究目标权重"
                    f" {target_w * 100:.2f}%，若趋势转强需要配置时须关注可执行性。")
            elif purchase_state == "limited":
                warnings.append(
                    f"{code} {name} 最新快照申购状态为「{label}」；当前研究目标权重"
                    f" {target_w * 100:.2f}%，若进入目标配置可能受单日申购额度限制。")
        constituents.append({
            "fund_code": code,
            "fund_name": name,
            "asset_class": sig["asset_class"],
            "role": sig["role"],
            "base_weight": round(float(sig["base_weight"]), 6),
            "target_weight": round(float(target.get(code, 0.0)), 6),
            "latest_unit_nav": unit_nav,
            "latest_snapshot_date": snapshot_date or snap.get("snapshot_date"),
            "signal_date": sig.get("signal_date"),
            "signal_state": sig.get("signal_state"),
            "signal_text": sig.get("signal_text"),
            "ma200": sig.get("ma200"),
            "ma200_prev": sig.get("ma200_prev"),
            "ma200_rising": sig.get("ma200_rising"),
            "active": bool(sig.get("active")),
            "purchase_status": purchase_status,
            "purchase_state": purchase_state,
            "redeem_status": redeem_status,
            "redeem_state": redeem_state,
            "fee": fee,
            "trade_status_note": trade_note,
        })
    as_of_effective = max(
        (c.get("signal_date") or "" for c in constituents), default=None
    ) or None
    risk_weight = round(sum(
        w for code, w in target.items()
        if code != DEFENSIVE_CODE
    ), 6)
    return {
        "available": True,
        "as_of": as_of_effective,
        "strategy_id": STRATEGY_ID,
        "strategy_name": STRATEGY_NAME,
        "signals": signals,
        "target_weights": target,
        "constituents": constituents,
        "risk_asset_weight": risk_weight,
        "defensive_weight": round(target.get(DEFENSIVE_CODE, 0.0), 6),
        "warnings": warnings,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "disclaimer": RESEARCH_DISCLAIMER,
    }


def _align_histories(
    histories: Mapping[str, Sequence[Mapping[str, Any]]],
) -> tuple[list[str], dict[str, list[float | None]]]:
    codes = [c["fund_code"] for c in CANDIDATES]
    per_fund: dict[str, dict[str, float]] = {}
    all_dates: set[str] = set()
    missing_codes: list[str] = []
    for code in codes:
        rows = histories.get(code) or []
        if len(rows) < 2:
            missing_codes.append(code)
            continue
        mapping: dict[str, float] = {}
        for row in rows:
            day = normalize_date(row.get("trade_date"))
            tri = row.get("total_return_index")
            if day is None or tri is None:
                continue
            val = float(tri)
            if not math.isfinite(val) or val <= 0:
                continue
            mapping[day] = val
        if len(mapping) < 2:
            missing_codes.append(code)
            continue
        per_fund[code] = mapping
        all_dates.update(mapping.keys())
    if missing_codes:
        raise MarketAgentError(f"策略候选历史缺失或不足: {', '.join(missing_codes)}")
    master_dates = sorted(all_dates)
    aligned: dict[str, list[float | None]] = {}
    for code in codes:
        mapping = per_fund[code]
        series: list[float | None] = []
        last_val: float | None = None
        for day in master_dates:
            if day in mapping:
                last_val = mapping[day]
            series.append(last_val)
        aligned[code] = series
    return master_dates, aligned


def _run_engine(
    dates: Sequence[str],
    aligned: Mapping[str, Sequence[float | None]],
    base_weights: Mapping[str, float],
    *,
    start_date: str,
    end_date: str | None,
    cost_oneway: float,
    use_trend: bool,
    lookback: int = TREND_LOOKBACK_DAYS,
    slope_days: int = TREND_SLOPE_DAYS,
) -> dict[str, Any]:
    codes = [c["fund_code"] for c in CANDIDATES]
    n_dates = len(dates)
    start_norm = normalize_date(start_date) or BACKTEST_START_DATE
    end_norm = normalize_date(end_date) if end_date else dates[-1]
    start_idx = next((i for i, d in enumerate(dates) if d >= start_norm), None)
    if start_idx is None:
        raise MarketAgentError(f"回测开始日期晚于全部历史数据: {start_date}")
    end_idx = next((i for i in range(n_dates - 1, -1, -1) if dates[i] <= end_norm), None)
    if end_idx is None or end_idx <= start_idx:
        raise MarketAgentError(f"回测区间内数据不足: {start_date} ~ {end_date}")
    # 日收益（前值填充后的总收益指数）
    rets: dict[str, list[float]] = {}
    for code in codes:
        series = aligned[code]
        r = [0.0] * n_dates
        for i in range(1, n_dates):
            prev, cur = series[i - 1], series[i]
            if prev is not None and cur is not None and prev > 0:
                r[i] = cur / prev - 1.0
        rets[code] = r
    # 信号矩阵（升序，不使用未来数据）
    active_map: dict[str, list[bool]] = {c["fund_code"]: [False] * n_dates for c in CANDIDATES}
    if use_trend:
        for cand in CANDIDATES:
            code = cand["fund_code"]
            if cand.get("defensive"):
                active_map[code] = [True] * n_dates
                continue
            series = aligned[code]
            prefix_sum = [0.0] * (n_dates + 1)
            prefix_cnt = [0] * (n_dates + 1)
            for i, v in enumerate(series):
                prefix_sum[i + 1] = prefix_sum[i] + (v if v is not None else 0.0)
                prefix_cnt[i + 1] = prefix_cnt[i] + (1 if v is not None else 0)
            active = [False] * n_dates
            need = lookback + slope_days
            for i in range(need - 1, n_dates):
                cur = series[i]
                if cur is None:
                    continue
                # 窗口 [i-lookback+1, i]
                s1_start = i - lookback + 1
                if prefix_cnt[i + 1] - prefix_cnt[s1_start] != lookback:
                    continue
                ma = (prefix_sum[i + 1] - prefix_sum[s1_start]) / lookback
                # 20 天前窗口结束于 i-slope_days
                e2 = i - slope_days
                s2_start = e2 - lookback + 1
                if s2_start < 0 or prefix_cnt[e2 + 1] - prefix_cnt[s2_start] != lookback:
                    continue
                ma_prev = (prefix_sum[e2 + 1] - prefix_sum[s2_start]) / lookback
                active[i] = bool(cur > ma and ma > ma_prev)
            active_map[code] = active
    else:
        for code in codes:
            active_map[code] = [True] * n_dates

    w0 = _normalize_weight_map({c: float(base_weights.get(c, 0.0)) for c in codes})
    w = [w0.get(c, 0.0) for c in codes]
    pending: list[float] | None = None
    port = 1.0
    curve: list[float] = [0.0] * n_dates
    curve[start_idx] = 1.0
    turn_total = 0.0
    rebalance_count = 0
    max_drift = 0.0
    for i in range(start_idx + 1, end_idx + 1):
        r_i = sum(w[j] * rets[codes[j]][i] for j in range(len(codes)))
        port *= (1.0 + r_i)
        denom = 1.0 + r_i
        if denom > 0:
            w = [w[j] * (1.0 + rets[codes[j]][i]) / denom for j in range(len(codes))]
        if pending is not None:
            delta = sum(abs(pending[j] - w[j]) for j in range(len(codes)))
            turnover = delta / 2.0
            port *= max(0.0, 1.0 - delta * cost_oneway)
            w = pending
            pending = None
            turn_total += turnover
            rebalance_count += 1
            max_drift = max(max_drift, turnover)
        curve[i] = port
        if i + 1 <= end_idx and dates[i + 1][:7] != dates[i][:7]:
            if use_trend:
                tw = {}
                defensive_add = 0.0
                for cand in CANDIDATES:
                    code = cand["fund_code"]
                    bw = float(base_weights.get(code, 0.0))
                    if cand.get("defensive") or active_map[code][i]:
                        tw[code] = bw
                    else:
                        defensive_add += bw
                tw[DEFENSIVE_CODE] = tw.get(DEFENSIVE_CODE, 0.0) + defensive_add
                tgt = _normalize_weight_map(tw)
            else:
                tgt = w0
            pending = [tgt.get(code, 0.0) for code in codes]
    out_dates = dates[start_idx:end_idx + 1]
    out_curve = curve[start_idx:end_idx + 1]
    return {
        "dates": out_dates,
        "equity": out_curve,
        "turnover_total": turn_total,
        "rebalance_count": rebalance_count,
    }


def run_backtest_8pct(
    histories: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    *,
    market_db_path: Path | str | None = None,
    formal_db_path: Path | str | None = None,
    start_date: str = BACKTEST_START_DATE,
    end_date: str | None = None,
    cost_oneway: float = COST_ASSUMPTION_ONE_WAY,
    include_curve: bool = True,
    with_cost_sensitivity: bool = True,
    with_benchmarks: bool = True,
) -> dict[str, Any]:
    """运行 8% 目标多资产趋势策略回测并返回完整结果字典。"""
    if histories is None:
        _meta, histories = load_strategy_history(market_db_path)
    if not histories:
        raise MarketAgentError("市场库中尚无策略候选历史，请先运行 refresh-strategy。")
    if cost_oneway < 0 or not math.isfinite(cost_oneway):
        raise MarketAgentError(f"非法单边成本假设: {cost_oneway!r}")
    dates, aligned = _align_histories(histories)
    engine = _run_engine(
        dates, aligned, BASE_WEIGHTS, start_date=start_date, end_date=end_date,
        cost_oneway=cost_oneway, use_trend=True,
    )
    metrics = compute_performance_metrics(engine["dates"], engine["equity"], rf=RISK_FREE_RATE)
    years = metrics["years"]
    metrics.update({
        "turnover_total": round(engine["turnover_total"], 4),
        "turnover_per_year": round(engine["turnover_total"] / years, 4) if years > 0 else None,
        "rebalance_count": engine["rebalance_count"],
        "cost_assumption_one_way": cost_oneway,
        "target_annual_return": TARGET_ANNUAL_RETURN,
        "excess_vs_target": round(metrics["cagr"] - TARGET_ANNUAL_RETURN, 6),
    })

    benchmarks: dict[str, Any] = {}
    if with_benchmarks:
        for key, label, weights in (
            ("static_60_40", "60%沪深300(110020)+40%纯债(000015) 月度再平衡",
             {"110020": 0.60, "000015": 0.40}),
            ("csi300_100", "100%沪深300(110020)", {"110020": 1.0}),
        ):
            eng_b = _run_engine(
                dates, aligned, weights, start_date=start_date, end_date=end_date,
                cost_oneway=cost_oneway, use_trend=False,
            )
            mb = compute_performance_metrics(eng_b["dates"], eng_b["equity"], rf=RISK_FREE_RATE)
            benchmarks[key] = {
                "label": label,
                "cagr": mb["cagr"],
                "max_drawdown": mb["max_drawdown"],
                "annualized_volatility": mb["annualized_volatility"],
                "sharpe_ratio": mb["sharpe_ratio"],
                "total_return": mb["total_return"],
            }

    sensitivity: dict[str, Any] = {}
    if with_cost_sensitivity:
        for cost in (0.0, 0.001, 0.002, 0.003, 0.005):
            eng_c = _run_engine(
                dates, aligned, BASE_WEIGHTS, start_date=start_date, end_date=end_date,
                cost_oneway=cost, use_trend=True,
            )
            if cost == cost_oneway:
                mc = metrics
            else:
                mc = compute_performance_metrics(eng_c["dates"], eng_c["equity"], rf=RISK_FREE_RATE)
            sensitivity[f"{cost:.3f}"] = {
                "cagr": mc["cagr"],
                "max_drawdown": mc["max_drawdown"],
                "sharpe_ratio": mc["sharpe_ratio"],
            }

    target_portfolio = build_target_portfolio(
        market_db_path, histories=histories, as_of=None, formal_db_path=formal_db_path,
    )
    rules = {
        "strategy_id": STRATEGY_ID,
        "strategy_name": STRATEGY_NAME,
        "target_annual_return": TARGET_ANNUAL_RETURN,
        "candidates": [
            {
                "fund_code": c["fund_code"], "fund_name": c["fund_name"],
                "asset_class": c["asset_class"], "role": c["role"],
                "base_weight": c["base_weight"], "defensive": c["defensive"],
            }
            for c in CANDIDATES
        ],
        "signal_rule": SIGNAL_RULE_TEXT,
        "trend_lookback_days": TREND_LOOKBACK_DAYS,
        "trend_slope_days": TREND_SLOPE_DAYS,
        "rebalance_rule": REBALANCE_RULE,
        "cost_assumption_one_way": cost_oneway,
        "risk_free_rate": RISK_FREE_RATE,
        "return_basis": "单位净值 + 每份现金分红按除息日再投资构建总收益指数",
        "target_note": "8%为研究目标而非保证；历史回测不预示未来收益。",
    }
    result: dict[str, Any] = {
        "strategy_id": STRATEGY_ID,
        "strategy_name": STRATEGY_NAME,
        "target_annual_return": TARGET_ANNUAL_RETURN,
        "start_date": engine["dates"][0],
        "end_date": engine["dates"][-1],
        "run_date": engine["dates"][-1],
        "metrics": metrics,
        "benchmarks": benchmarks,
        "cost_sensitivity": sensitivity,
        "rules": rules,
        "target_portfolio": target_portfolio,
        "target_weights": target_portfolio.get("target_weights", {}),
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "disclaimer": RESEARCH_DISCLAIMER,
    }
    if include_curve:
        result["equity_curve"] = [
            {"trade_date": d, "equity": round(v, 8)}
            for d, v in zip(engine["dates"], engine["equity"])
        ]
    return result


def cost_sensitivity_text(result: Mapping[str, Any]) -> str:
    sens = result.get("cost_sensitivity") or {}
    parts = []
    for key in sorted(sens):
        item = sens[key]
        parts.append(f"单边{float(key) * 100:.1f}%→CAGR {item.get('cagr', 0) * 100:.2f}%")
    return "；".join(parts)
