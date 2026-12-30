"""W26 全市场历史选基回测：同一资产配置框架下，用全市场历史净值做逐月动态选基。

- 每个资产桶在每月末仅用当时可得数据计算过去 252 个交易日收益、波动、夏普与
  126 日动量，按截面分位综合评分选出候选基金；风险桶只保留趋势有效（价格>200日均线
  且 200日均线上行）的基金；失效桶权重转入债券桶；
- 下一交易日（T+1）收盘执行，单边成本 0.20%；
- 仅使用回测起点前已成立的基金（按历史首个净值日判断），但基金列表来自当前存续
  基金（存在幸存者偏差），结果仅作研究参考，不构成正式投资建议。
"""
from __future__ import annotations

import json
import math
import sqlite3
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Mapping, Sequence

from app.market_agent.decision import (
    LOCKUP_KEYWORDS,
    SLEEVES,
    SLEEVE_BY_KEY,
    assign_sleeve,
)
from app.market_agent.store import (
    _resolve_path,
    _table_exists,
    connect_market_db,
    default_market_db_path,
)
from app.market_agent.strategy import (
    STRATEGY_ID as FIXED_STRATEGY_ID,
    TARGET_ANNUAL_RETURN,
    run_backtest_8pct,
    COST_ASSUMPTION_ONE_WAY,
)
from app.market_agent.utils import (
    IS_FORMAL_ADVICE,
    RESEARCH_ONLY,
    MarketAgentError,
    compute_performance_metrics,
    normalize_date,
    now_iso,
)

UNIVERSE_STRATEGY_ID = "w26_full_universe_walkforward_v1"
BACKTEST_START_DEFAULT = "2017-01-03"


def _pct_rank(values: "Any") -> "Any":
    import numpy as np

    arr = np.asarray(values, dtype=float)
    n = len(arr)
    if n == 0:
        return arr
    order = np.argsort(arr, kind="mergesort")
    ranks = np.empty(n, dtype=float)
    ranks[order] = np.arange(n, dtype=float)
    if n > 1:
        ranks /= (n - 1)
    return ranks


def _load_candidates(conn: sqlite3.Connection, start_date: str) -> list[dict[str, Any]]:
    latest = conn.execute("SELECT MAX(snapshot_date) FROM market_nav_snapshot").fetchone()[0]
    cutoff = (date.fromisoformat(start_date) - timedelta(days=400)).isoformat()
    if latest:
        rows = conn.execute(
            """
            SELECT s.fund_code AS fund_code,
                   COALESCE(s.fund_name, m.fund_name) AS fund_name,
                   COALESCE(s.fund_type, m.fund_type) AS fund_type,
                   m.nav_kind, m.history_start, m.history_end, m.history_rows,
                   m.outlier_days, m.quality_flag
            FROM market_fund_metrics m
            JOIN market_nav_snapshot s
              ON s.fund_code = m.fund_code AND s.snapshot_date = ?
            WHERE m.nav_kind = 'net_value' AND m.history_rows >= 500
              AND m.history_start IS NOT NULL AND m.history_start <= ?
              AND s.purchase_state IN ('open', 'limited', 'suspended')
            """,
            (latest, cutoff),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT m.fund_code, m.fund_name, m.fund_type, m.nav_kind,
                   m.history_start, m.history_end, m.history_rows
            FROM market_fund_metrics m
            WHERE m.nav_kind = 'net_value' AND m.history_rows >= 500
              AND m.history_start IS NOT NULL AND m.history_start <= ?
            """,
            (cutoff,),
        ).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        name = str(item.get("fund_name") or "")
        if any(k in name for k in LOCKUP_KEYWORDS):
            continue
        if item.get("quality_flag") not in (None, "ok"):
            continue
        if any(k in name for k in ("货币", "FOF")):
            continue
        sleeve = assign_sleeve(item)
        if not sleeve:
            continue
        item["sleeve"] = sleeve
        out.append(item)
    return out


def _load_matrices(
    conn: sqlite3.Connection,
    candidates: Sequence[Mapping[str, Any]],
    dates: Sequence[str],
    full_start: str,
    end_date: str,
) -> tuple["Any", "Any", "Any", list[str]]:
    import numpy as np

    date_idx = {d: i for i, d in enumerate(dates)}
    n_dates = len(dates)
    n_funds = len(candidates)
    tri = np.full((n_funds, n_dates), np.nan, dtype=np.float64)
    obs = np.zeros((n_funds, n_dates), dtype=bool)
    codes = [str(c["fund_code"]) for c in candidates]
    for j, code in enumerate(codes):
        rows = conn.execute(
            """
            SELECT nav_date, daily_return, unit_nav FROM market_fund_nav_history
            WHERE fund_code=? AND nav_date>=? AND nav_date<=? ORDER BY nav_date
            """,
            (code, full_start, end_date),
        ).fetchall()
        if not rows:
            continue
        val = 1.0
        prev_unit = None
        observed: list[tuple[int, float]] = []
        for day, dr, unit in rows:
            idx = date_idx.get(str(day))
            if idx is None:
                continue
            ret = dr
            if ret is None and unit is not None and prev_unit and prev_unit > 0:
                ret = float(unit) / prev_unit - 1.0
            if unit is not None:
                prev_unit = float(unit)
            if ret is None:
                ret = 0.0
            val *= (1.0 + float(ret))
            if not math.isfinite(val) or val <= 0:
                val = observed[-1][1] if observed else 1.0
            observed.append((idx, val))
            obs[j, idx] = True
        if not observed:
            continue
        # 从首个观测日起前向填充总收益指数，保证每个交易日有可得净值
        start_i = observed[0][0]
        cur = observed[0][1]
        pos = 0
        for i in range(start_i, n_dates):
            if pos < len(observed) and observed[pos][0] == i:
                cur = observed[pos][1]
                pos += 1
            tri[j, i] = cur
    rets = np.zeros_like(tri)
    valid = ~np.isnan(tri)
    rets[:, 1:] = np.where(
        valid[:, 1:] & valid[:, :-1] & (tri[:, :-1] > 0),
        tri[:, 1:] / np.where(tri[:, :-1] != 0, tri[:, :-1], 1.0) - 1.0,
        0.0,
    )
    return tri, rets, obs, codes


def run_full_universe_backtest(
    market_db_path: Path | str | None = None,
    *,
    start_date: str = BACKTEST_START_DEFAULT,
    end_date: str | None = None,
    cost_oneway: float = COST_ASSUMPTION_ONE_WAY,
    lookback_days: int = 252,
    slope_days: int = 20,
    include_curve: bool = False,
    print_progress: bool = True,
) -> dict[str, Any]:
    """逐月全市场选基回测（研究沙盒；存在幸存者偏差，详见 rules/warnings）。"""
    import numpy as np

    db_path = _resolve_path(market_db_path, default_market_db_path())
    if not db_path.exists():
        raise MarketAgentError(f"市场库不存在: {db_path}")
    start_norm = normalize_date(start_date) or BACKTEST_START_DEFAULT
    conn = connect_market_db(db_path, read_only=True)
    t0 = time.monotonic()
    try:
        if not (_table_exists(conn, "market_fund_metrics") and _table_exists(conn, "market_fund_nav_history")):
            raise MarketAgentError("缺少全市场历史指标或历史净值表，请先完成 ingest-history 与 compute-metrics")
        end_row = conn.execute("SELECT MAX(nav_date) FROM market_fund_nav_history").fetchone()
        history_end = end_row[0] if end_row else None
        end_norm = normalize_date(end_date) if end_date else history_end
        if not end_norm:
            raise MarketAgentError("无可用历史净值日期")
        candidates = _load_candidates(conn, start_norm)
        if not candidates:
            raise MarketAgentError(
                "回测起点前没有满足条件（>=500条历史+成立满400天）的候选基金；"
                "可尝试更晚的 start_date 或确认全市场历史指标已计算")
        warmup_start = (date.fromisoformat(start_norm) - timedelta(days=520)).isoformat()
        if _table_exists(conn, "market_breadth_daily"):
            date_rows = conn.execute(
                "SELECT trade_date FROM market_breadth_daily WHERE trade_date>=? AND trade_date<=? ORDER BY trade_date",
                (warmup_start, end_norm),
            ).fetchall()
        else:
            date_rows = []
        dates = [r[0] for r in date_rows]
        if len(dates) < lookback_days + slope_days + 10:
            raise MarketAgentError("历史交易日不足，无法运行全市场回测")
        start_idx = next((i for i, d in enumerate(dates) if d >= start_norm), None)
        if start_idx is None:
            raise MarketAgentError(f"开始日期晚于历史数据: {start_norm}")
        end_idx = len(dates) - 1
        tri, rets, obs, codes = _load_matrices(conn, candidates, dates, warmup_start, end_norm)
        if print_progress:
            print(
                f"[universe-bt] candidates={len(candidates)} dates={len(dates)} "
                f"start_idx={start_idx} load={time.monotonic() - t0:.1f}s",
                flush=True,
            )
    finally:
        conn.close()

    n_funds = len(candidates)
    n_dates = len(dates)
    first_idx = np.full(n_funds, n_dates, dtype=int)
    for j in range(n_funds):
        valid_idx = np.where(~np.isnan(tri[j]))[0]
        if len(valid_idx):
            first_idx[j] = int(valid_idx[0])
    sleeve_indices: dict[str, np.ndarray] = {}
    for s in SLEEVES:
        idxs = [j for j, c in enumerate(candidates) if c["sleeve"] == s["key"]]
        sleeve_indices[s["key"]] = np.array(idxs, dtype=int)
    recent_window = 10
    selected_history: list[dict[str, Any]] = []

    def compute_target(t: int) -> tuple[np.ndarray, dict[str, Any]]:
        target = np.zeros(n_funds, dtype=float)
        info: dict[str, Any] = {
            "signal_date": dates[t],
            "sleeves": {},
            "active_risk_weight": 0.0,
            "bond_weight": 0.0,
        }
        sleeve_w = {s["key"]: float(s["base_weight"]) for s in SLEEVES}
        chosen: dict[str, list[tuple[int, float]]] = {}
        inactive_weight = 0.0

        def eligible_bonds(t_idx: int) -> tuple[np.ndarray, np.ndarray]:
            idxs = sleeve_indices["bond"]
            if len(idxs) == 0:
                return np.array([], dtype=int), np.array([])
            keep = []
            for j in idxs:
                if first_idx[j] > t_idx - lookback_days:
                    continue
                if not obs[j, max(0, t_idx - recent_window + 1):t_idx + 1].any():
                    continue
                if np.isnan(tri[j, t_idx]) or np.isnan(tri[j, t_idx - lookback_days]):
                    continue
                keep.append(j)
            if not keep:
                return np.array([], dtype=int), np.array([])
            ks = np.array(keep, dtype=int)
            r252 = tri[ks, t_idx] / tri[ks, t_idx - lookback_days] - 1.0
            r126 = tri[ks, t_idx] / tri[ks, max(0, t_idx - 126)] - 1.0
            w = rets[ks, t_idx - lookback_days + 1:t_idx + 1]
            mean = w.mean(axis=1)
            vol = w.std(axis=1, ddof=1) * math.sqrt(252)
            sharpe = np.full(len(ks), -999.0, dtype=float)
            ok_vol = vol > 1e-6
            sharpe[ok_vol] = (mean[ok_vol] * 252 - 0.02) / vol[ok_vol]
            score = 0.4 * _pct_rank(r252) + 0.4 * _pct_rank(sharpe) + 0.2 * _pct_rank(r126)
            return ks, score

        # 风险桶
        for sleeve in SLEEVES:
            key = sleeve["key"]
            if key == "bond":
                continue
            idxs = sleeve_indices[key]
            if len(idxs) == 0:
                info["sleeves"][key] = {"active": False, "selected": [], "reason": "无候选基金"}
                inactive_weight += sleeve_w[key]
                continue
            keep = []
            for j in idxs:
                if first_idx[j] > t - lookback_days:
                    continue
                if not obs[j, max(0, t - recent_window + 1):t + 1].any():
                    continue
                if np.isnan(tri[j, t]) or np.isnan(tri[j, t - lookback_days]):
                    continue
                # 趋势过滤：价格 > 200日均线 且 200日均线 > 20个交易日前值
                win_now = tri[j, t - 199:t + 1]
                win_prev = tri[j, t - 199 - slope_days:t + 1 - slope_days]
                if np.isnan(win_now).any() or np.isnan(win_prev).any():
                    continue
                ma_now = float(win_now.mean())
                ma_prev = float(win_prev.mean())
                if not (tri[j, t] > ma_now and ma_now > ma_prev):
                    continue
                keep.append(j)
            if not keep:
                info["sleeves"][key] = {"active": False, "selected": [], "reason": "无趋势有效候选"}
                inactive_weight += sleeve_w[key]
                continue
            ks = np.array(keep, dtype=int)
            r252 = tri[ks, t] / tri[ks, t - lookback_days] - 1.0
            r126 = tri[ks, t] / tri[ks, max(0, t - 126)] - 1.0
            w = rets[ks, t - lookback_days + 1:t + 1]
            mean = w.mean(axis=1)
            vol = w.std(axis=1, ddof=1) * math.sqrt(252)
            sharpe = np.full(len(ks), -999.0, dtype=float)
            ok_vol = vol > 1e-6
            sharpe[ok_vol] = (mean[ok_vol] * 252 - 0.02) / vol[ok_vol]
            score = 0.4 * _pct_rank(r252) + 0.4 * _pct_rank(sharpe) + 0.2 * _pct_rank(r126)
            best = int(ks[int(np.argmax(score))])
            chosen[key] = [(best, 1.0)]
            target[best] += sleeve_w[key]
            info["sleeves"][key] = {
                "active": True, "selected": [codes[best]],
                "score": round(float(score.max()), 6),
                "reason": "趋势有效且截面综合评分居前",
            }
            info["active_risk_weight"] += sleeve_w[key]
        # 债券桶：基础权重 + 失效风险仓位，按评分选前 2 只（60/40）
        bond_weight = sleeve_w["bond"] + inactive_weight
        info["bond_weight"] = bond_weight
        ks, scores = eligible_bonds(t)
        if len(ks) and bond_weight > 0:
            order = np.argsort(scores)[::-1]
            picks = [int(ks[order[0]])]
            if len(order) >= 2:
                picks.append(int(ks[order[1]]))
            splits = [0.6, 0.4] if len(picks) >= 2 else [1.0]
            info["sleeves"]["bond"] = {
                "active": True,
                "selected": [codes[p] for p in picks],
                "scores": [round(float(scores[order[i]]), 6) for i in range(len(picks))],
                "reason": "债券防御桶按历史风险调整评分选取",
            }
            for p, share in zip(picks, splits):
                target[p] += bond_weight * share
        else:
            info["sleeves"]["bond"] = {"active": False, "selected": [], "reason": "无债券候选，权重留作现金"}
        return target, info

    # 回测循环：起点按当时可得信号建仓，之后月末信号、次日 T+1 收盘执行
    equity = np.empty(end_idx - start_idx + 1, dtype=float)
    curve_dates = dates[start_idx:end_idx + 1]
    w, init_info = compute_target(start_idx)
    pending: np.ndarray | None = None
    port = 1.0
    equity[0] = 1.0
    selected_history.append({"signal_date": dates[start_idx], **init_info})
    turnover_total = 0.0
    rebalance_count = 0
    for step, i in enumerate(range(start_idx + 1, end_idx + 1), start=1):
        r_i = float(np.dot(w, rets[:, i]))
        port *= (1.0 + r_i)
        denom = 1.0 + r_i
        if denom > 0:
            w = w * (1.0 + rets[:, i]) / denom
        if pending is not None:
            delta = float(np.abs(pending - w).sum())
            port *= max(0.0, 1.0 - delta * cost_oneway)
            w = pending.copy()
            pending = None
            turnover_total += delta / 2.0
            rebalance_count += 1
        equity[step] = port
        if i + 1 <= end_idx and dates[i + 1][:7] != dates[i][:7]:
            pending, pinfo = compute_target(i)
            # 避免记录重复信号：仅记录每月
            selected_history.append({"signal_date": dates[i], **pinfo})
    metrics = compute_performance_metrics(curve_dates, list(equity), rf=0.02)
    years = metrics["years"]
    metrics.update({
        "turnover_total": round(turnover_total, 4),
        "turnover_per_year": round(turnover_total / years, 4) if years > 0 else None,
        "rebalance_count": rebalance_count,
        "cost_assumption_one_way": cost_oneway,
        "target_annual_return": TARGET_ANNUAL_RETURN,
        "excess_vs_target": round(metrics["cagr"] - TARGET_ANNUAL_RETURN, 6),
    })
    reference = None
    try:
        from app.market_agent.store import load_strategy_history

        _meta, fixed_hist = load_strategy_history(db_path)
        if fixed_hist:
            fixed = run_backtest_8pct(
                histories=fixed_hist, market_db_path=db_path,
                start_date=start_norm, end_date=end_norm,
                cost_oneway=cost_oneway, include_curve=False,
                with_cost_sensitivity=False, with_benchmarks=True,
            )
            reference = {
                "strategy_id": fixed.get("strategy_id"),
                "start_date": fixed.get("start_date"),
                "end_date": fixed.get("end_date"),
                "cagr": fixed["metrics"]["cagr"],
                "max_drawdown": fixed["metrics"]["max_drawdown"],
                "annualized_volatility": fixed["metrics"]["annualized_volatility"],
                "sharpe_ratio": fixed["metrics"]["sharpe_ratio"],
                "benchmarks": fixed.get("benchmarks"),
            }
    except Exception:
        reference = None
    warnings = [
        "全市场选基回测使用当前存续基金列表（幸存者偏差），且历史份额分类基于当前名称/类型，结果可能偏乐观。",
        "每月末仅用当时可得历史数据选基（252日收益/夏普/126日动量分位综合评分 + 200日均线趋势过滤），下一交易日 T+1 收盘执行，单边成本 0.20%。",
        "选基结果与固定 6 只代表基金策略不同；历史回测不代表未来收益，8% 为目标非保证。",
    ]
    result: dict[str, Any] = {
        "strategy_id": UNIVERSE_STRATEGY_ID,
        "strategy_name": "8%目标·全市场历史选基回测（研究沙盒·月度动态选基）",
        "target_annual_return": TARGET_ANNUAL_RETURN,
        "start_date": curve_dates[0],
        "end_date": curve_dates[-1],
        "run_date": curve_dates[-1],
        "universe_candidates": len(candidates),
        "universe_by_sleeve": {k: int(len(v)) for k, v in sleeve_indices.items()},
        "metrics": metrics,
        "fixed_strategy_reference": reference,
        "rules": {
            "signal_rule": "每月末：风险桶内先过滤价格>200日均线且200日均线上行，再按过去252日收益、252日夏普、126日动量截面分位综合评分选最高者；无效桶权重转入债券桶选前2只（60/40）",
            "rebalance_rule": "月末信号，下一交易日（T+1）收盘执行；单边成本 0.20%",
            "lookback_days": lookback_days,
            "slope_days": slope_days,
            "sleeves": [
                {"key": s["key"], "name": s["name"], "base_weight": s["base_weight"]}
                for s in SLEEVES
            ],
            "target_note": "8%为研究目标而非保证；历史回测不代表未来，存在幸存者偏差。",
        },
        "selected_history": selected_history,
        "warnings": warnings,
        "elapsed_seconds": round(time.monotonic() - t0, 2),
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
    }
    if include_curve:
        result["equity_curve"] = [
            {"trade_date": d, "equity": round(float(v), 8)}
            for d, v in zip(curve_dates, equity)
        ]
    return result
