"""W26 全市场历史分析：指标计算、历史市场宽度、类型轮动、状态判断与筛选。

数据全部来自独立市场库 data/market_agent.db（market_fund_nav_history 等）；
正式库 data/fund_agent.db 只在市场概览时只读读取。所有结论均为研究沙盒口径。
"""
from __future__ import annotations

import bisect
import json
import math
import re
import sqlite3
import statistics
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

from app.market_agent.market_analysis import analyze_market
from app.market_agent.store import (
    _resolve_path,
    _table_exists,
    connect_market_db,
    default_market_db_path,
    get_latest_snapshot,
)
from app.market_agent.utils import (
    IS_FORMAL_ADVICE,
    RESEARCH_ONLY,
    MarketAgentError,
    now_iso,
)

RISK_FREE_RATE = 0.02
TRADING_DAYS_PER_YEAR = 252

METRIC_COLUMNS = (
    "fund_code", "fund_name", "fund_type", "nav_kind",
    "history_start", "history_end", "history_rows",
    "latest_unit_nav", "latest_acc_nav", "latest_daily_return",
    "latest_seven_day_annual",
    "return_1m", "return_3m", "return_6m", "return_1y", "return_3y", "return_5y",
    "cagr_3y", "cagr_5y", "cagr_since_inception",
    "vol_1y", "vol_3y",
    "max_drawdown_1y", "max_drawdown_3y", "max_drawdown_5y", "max_drawdown_since",
    "sharpe_1y", "sharpe_3y", "calmar_3y", "positive_days_ratio_1y",
    "above_ma200", "ma200_rising", "momentum_12m", "momentum_6m",
    "trend_state", "score_composite", "outlier_days", "quality_flag", "updated_at",
)
_PERIOD_DAYS = {
    "return_1m": 30,
    "return_3m": 91,
    "return_6m": 182,
    "return_1y": 365,
    "return_3y": 1095,
    "return_5y": 1825,
}


def _r(value: float | None, digits: int = 8) -> float | None:
    if value is None or not math.isfinite(float(value)):
        return None
    return round(float(value), digits)


def _safe_median(values: Iterable[float | None]) -> float | None:
    clean = [float(v) for v in values if v is not None and math.isfinite(float(v))]
    if not clean:
        return None
    return round(statistics.median(clean), 8)


def _max_drawdown(tri: Sequence[float]) -> float | None:
    if len(tri) < 2:
        return None
    peak = tri[0]
    worst = 0.0
    for v in tri:
        if v > peak:
            peak = v
        if peak > 0:
            dd = v / peak - 1.0
            if dd < worst:
                worst = dd
    return round(worst, 8)


def _window_start(dates: Sequence[str], days: int) -> tuple[int | None, float]:
    if not dates:
        return None, 0.0
    end_day = date.fromisoformat(dates[-1])
    start_day = end_day - timedelta(days=days)
    start_iso = start_day.isoformat()
    if dates[0] > start_iso:
        return None, 0.0
    idx = bisect.bisect_left(dates, start_iso)
    if idx >= len(dates):
        return None, 0.0
    actual_days = (end_day - date.fromisoformat(dates[idx])).days
    return idx, max(actual_days, 1) / 365.25


def _ann_stats(rets: Sequence[float], min_obs: int) -> tuple[float | None, float | None]:
    if len(rets) < min_obs or len(rets) < 2:
        return None, None
    try:
        mean_d = statistics.fmean(rets)
        std_d = statistics.stdev(rets)
    except statistics.StatisticsError:
        return None, None
    vol = std_d * math.sqrt(TRADING_DAYS_PER_YEAR)
    sharpe = ((mean_d * TRADING_DAYS_PER_YEAR) - RISK_FREE_RATE) / vol if vol > 0 else None
    return _r(vol), _r(sharpe, 4)


def compute_fund_metric_row(
    code: str,
    rows: Sequence[Sequence[Any]],
    *,
    fund_name: str | None,
    fund_type: str | None,
    updated_at: str,
    breadth: dict[str, list[float]] | None = None,
) -> dict[str, Any]:
    """由单只基金历史行计算全量绩效/趋势指标（纯函数，便于测试）。"""
    dates: list[str] = []
    tri: list[float] = []
    rets: list[float] = []
    unit_vals: list[float | None] = []
    is_money = all(r[1] is None for r in rows) and any(r[4] is not None for r in rows)
    nav_kind = "money_yield" if is_money else "net_value"
    tri_val = 1.0
    prev_unit: float | None = None
    latest_unit = latest_acc = latest_daily = latest_seven = None
    outlier_days = 0
    breadth = breadth if breadth is not None else {}
    for i, r in enumerate(rows):
        day, unit, acc, dr, per10k, seven = r
        if day is None:
            continue
        raw_ret = None
        if i == 0:
            ret = 0.0
        else:
            if dr is not None:
                try:
                    raw_ret = float(dr)
                except (TypeError, ValueError):
                    raw_ret = None
                if raw_ret is not None and not math.isfinite(raw_ret):
                    raw_ret = None
            if raw_ret is None and unit is not None and prev_unit and prev_unit > 0:
                raw_ret = float(unit) / prev_unit - 1.0
            if raw_ret is None and is_money and per10k is not None:
                raw_ret = float(per10k) / 10000.0
            ret = raw_ret if raw_ret is not None else 0.0
        if not math.isfinite(ret):
            ret = 0.0
        if i > 0 and abs(ret) > 0.25:
            outlier_days += 1
        tri_val *= (1.0 + ret)
        if not math.isfinite(tri_val) or tri_val <= 0:
            tri_val = tri[-1] if tri else 1.0
        dates.append(str(day))
        rets.append(ret)
        tri.append(tri_val)
        unit_vals.append(unit)
        if unit is not None:
            latest_unit = unit
            prev_unit = float(unit)
        if acc is not None:
            latest_acc = acc
        if dr is not None:
            latest_daily = dr
        if seven is not None:
            latest_seven = seven
        if not is_money and unit is not None:
            b = breadth.get(str(day))
            if b is None:
                b = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
                breadth[str(day)] = b
            b[0] += 1.0  # fund_count
            if i > 0 and raw_ret is not None:
                b[1] += 1.0  # return_count
                if raw_ret > 1e-12:
                    b[2] += 1.0
                elif raw_ret < -1e-12:
                    b[3] += 1.0
                else:
                    b[4] += 1.0
                b[5] += raw_ret
    n = len(dates)
    out: dict[str, Any] = {
        "fund_code": code,
        "fund_name": fund_name or code,
        "fund_type": fund_type or "unknown",
        "nav_kind": nav_kind,
        "history_start": dates[0] if dates else None,
        "history_end": dates[-1] if dates else None,
        "history_rows": n,
        "latest_unit_nav": _r(latest_unit, 6),
        "latest_acc_nav": _r(latest_acc, 6),
        "latest_daily_return": _r(latest_daily, 8),
        "latest_seven_day_annual": _r(latest_seven, 4),
        "updated_at": updated_at,
    }
    period_years: dict[str, float | None] = {}
    for col, days in _PERIOD_DAYS.items():
        val = None
        years = None
        idx, yrs = _window_start(dates, days)
        if idx is not None and tri[idx] > 0:
            val = tri[-1] / tri[idx] - 1.0
            years = yrs
        out[col] = _r(val)
        period_years[col] = years
    out["cagr_3y"] = (
        _r((1.0 + out["return_3y"]) ** (1.0 / period_years["return_3y"]) - 1.0)
        if out["return_3y"] is not None and period_years["return_3y"] and out["return_3y"] > -1 else None
    )
    out["cagr_5y"] = (
        _r((1.0 + out["return_5y"]) ** (1.0 / period_years["return_5y"]) - 1.0)
        if out["return_5y"] is not None and period_years["return_5y"] and out["return_5y"] > -1 else None
    )
    if n >= 2 and tri[-1] > 0:
        total_days = (date.fromisoformat(dates[-1]) - date.fromisoformat(dates[0])).days
        out["cagr_since_inception"] = (
            _r((tri[-1] / tri[0]) ** (365.25 / total_days) - 1.0)
            if total_days >= 365 else None
        )
    else:
        out["cagr_since_inception"] = None
    # 波动/夏普/回撤/正收益占比
    for tag, days, min_obs in (("1y", 365, 60), ("3y", 1095, 200)):
        idx, _yrs = _window_start(dates, days)
        if idx is None:
            out[f"vol_{tag}"] = None
            out[f"sharpe_{tag}"] = None
        else:
            vol, sharpe = _ann_stats(rets[idx:], min_obs)
            out[f"vol_{tag}"] = vol
            out[f"sharpe_{tag}"] = sharpe
    for tag, days in (("1y", 365), ("3y", 1095), ("5y", 1825)):
        idx, _yrs = _window_start(dates, days)
        out[f"max_drawdown_{tag}"] = _max_drawdown(tri[idx:]) if idx is not None else None
    out["max_drawdown_since"] = _max_drawdown(tri)
    out["calmar_3y"] = (
        _r(out["cagr_3y"] / abs(out["max_drawdown_3y"]), 4)
        if out["cagr_3y"] is not None and out["max_drawdown_3y"] is not None and out["max_drawdown_3y"] < 0
        else None
    )
    idx1y, _ = _window_start(dates, 365)
    if idx1y is not None:
        w_rets = rets[idx1y:]
        out["positive_days_ratio_1y"] = (
            _r(sum(1 for x in w_rets if x > 0) / len(w_rets), 4) if w_rets else None
        )
    else:
        out["positive_days_ratio_1y"] = None
    # 趋势
    above = rising = None
    ma200 = ma200_prev = None
    if n >= 200:
        ma200 = sum(tri[-200:]) / 200.0
        above = bool(tri[-1] > ma200)
    if n >= 220:
        ma200_prev = sum(tri[-220:-20]) / 200.0
        if ma200 is not None:
            rising = bool(ma200 > ma200_prev)
    if nav_kind == "money_yield":
        trend_state = "money_market"
    elif n < 200:
        trend_state = "insufficient"
    elif above and rising:
        trend_state = "uptrend"
    elif not above:
        trend_state = "below_ma200"
    else:
        trend_state = "ma200_not_rising"
    out["above_ma200"] = None if above is None else (1 if above else 0)
    out["ma200_rising"] = None if rising is None else (1 if rising else 0)
    out["momentum_12m"] = out["return_1y"]
    out["momentum_6m"] = out["return_6m"]
    out["trend_state"] = trend_state
    if nav_kind == "net_value":
        sharpe = out["sharpe_3y"] if out["sharpe_3y"] is not None else out["sharpe_1y"]
        cagr = out["cagr_3y"] if out["cagr_3y"] is not None else out["return_1y"]
        r1 = out["return_1y"]
        dd = out["max_drawdown_3y"] if out["max_drawdown_3y"] is not None else out["max_drawdown_1y"]
        if any(v is not None for v in (sharpe, cagr, r1)):
            out["score_composite"] = _r(
                0.35 * (sharpe or 0.0) + 0.30 * (r1 or 0.0)
                + 0.25 * (cagr or 0.0) + 0.10 * (dd or 0.0), 6
            )
        else:
            out["score_composite"] = None
    else:
        out["score_composite"] = None
    out["outlier_days"] = outlier_days
    out["quality_flag"] = "outlier" if outlier_days > 0 else "ok"
    return out


def compute_all_market_metrics(
    market_db_path: Path | str | None = None,
    *,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
    print_progress: bool = True,
) -> dict[str, Any]:
    """流式扫描全市场历史净值，计算单基指标、历史宽度与类型轮动表。"""
    db_path = _resolve_path(market_db_path, default_market_db_path())
    if not db_path.exists():
        raise MarketAgentError(f"市场库不存在: {db_path}")
    conn = connect_market_db(db_path, read_only=False)
    t0 = time.monotonic()
    updated_at = now_iso()
    breadth: dict[str, list[float]] = {}
    metric_rows: list[dict[str, Any]] = []
    meta: dict[str, list[Any]] = {}
    funds_processed = 0
    try:
        for r in conn.execute(
            "SELECT fund_code, fund_name, fund_type FROM market_universe"
        ):
            meta[r[0]] = [r[1], r[2]]
        latest = conn.execute("SELECT MAX(snapshot_date) FROM market_nav_snapshot").fetchone()
        if latest and latest[0]:
            for r in conn.execute(
                "SELECT fund_code, fund_name, fund_type FROM market_nav_snapshot WHERE snapshot_date=?",
                (latest[0],),
            ):
                item = meta.get(r[0], [None, None])
                meta[r[0]] = [r[1] or item[0], r[2] or item[1]]
        if not _table_exists(conn, "market_fund_nav_history"):
            raise MarketAgentError("market_fund_nav_history 表不存在，请先运行全量历史抓取")
        cursor = conn.execute(
            """
            SELECT fund_code, nav_date, unit_nav, acc_nav, daily_return,
                   per_10k_yield, seven_day_annual
            FROM market_fund_nav_history ORDER BY fund_code, nav_date
            """
        )
        current_code: str | None = None
        current_rows: list[tuple[Any, ...]] = []
        last_log = time.monotonic()

        def flush(code: str, rows: list[tuple[Any, ...]]) -> None:
            nonlocal funds_processed, last_log
            name, ftype = meta.get(code, [code, "unknown"])
            metric_rows.append(compute_fund_metric_row(
                code, rows, fund_name=name, fund_type=ftype,
                updated_at=updated_at, breadth=breadth,
            ))
            funds_processed += 1
            if print_progress:
                now = time.monotonic()
                if funds_processed % 2000 == 0 or now - last_log >= 8.0:
                    last_log = now
                    print(f"[metrics] {funds_processed} funds rows={len(metric_rows)} elapsed={now - t0:.0f}s", flush=True)
                    if progress_callback:
                        progress_callback({"funds_processed": funds_processed, "elapsed": now - t0})

        for r in cursor:
            code, day, unit, acc, dr, per10k, seven = r
            if current_code is None:
                current_code = code
            elif code != current_code:
                flush(current_code, current_rows)
                current_rows = []
                current_code = code
            current_rows.append((day, unit, acc, dr, per10k, seven))
        if current_code is not None:
            flush(current_code, current_rows)
        # 历史市场宽度
        dates_sorted = sorted(breadth)
        breadth_rows = []
        composite = 1.0
        for day in dates_sorted:
            fc, rc, up, down, flat, sum_ret = breadth[day]
            avg = sum_ret / rc if rc > 0 else None
            if avg is not None:
                composite *= (1.0 + avg)
            breadth_rows.append((
                day, int(fc), int(rc), int(up), int(down), int(flat),
                _r(up / rc, 6) if rc > 0 else None,
                None,  # 历史中位涨跌不逐日计算，保留 NULL（不伪造）
                _r(avg, 8), _r(composite, 10), updated_at,
            ))
        # 类型指标：仅统计近期仍在更新净值的存续基金，避免清盘/停更基金污染当前类型轮动
        type_groups: dict[str, list[dict[str, Any]]] = {}
        as_of = max((r["history_end"] for r in metric_rows if r["history_end"]), default=updated_at[:10])
        try:
            active_cutoff = (
                date.fromisoformat(as_of) - timedelta(days=45)
            ).isoformat()
        except ValueError:
            active_cutoff = ""
        for row in metric_rows:
            if not row.get("fund_type"):
                continue
            if active_cutoff and (not row.get("history_end") or row["history_end"] < active_cutoff):
                continue
            type_groups.setdefault(str(row["fund_type"]), []).append(row)
        type_rows = []
        for ftype, items in type_groups.items():
            with_1y = [x for x in items if x.get("return_1y") is not None]
            r1m = [x.get("return_1m") for x in items if x.get("return_1m") is not None]
            r1y = [x.get("return_1y") for x in with_1y if x.get("return_1y") is not None]
            type_rows.append((
                as_of, ftype, len(items), len(with_1y),
                _safe_median(x.get("return_1m") for x in items),
                _safe_median(x.get("return_3m") for x in items),
                _safe_median(x.get("return_6m") for x in items),
                _safe_median(r1y),
                _safe_median(x.get("return_3y") for x in items),
                _safe_median(x.get("max_drawdown_1y") for x in items),
                _safe_median(x.get("max_drawdown_3y") for x in items),
                _safe_median(x.get("sharpe_1y") for x in items),
                _safe_median(x.get("sharpe_3y") for x in items),
                _r(sum(1 for v in r1m if v > 0) / len(r1m), 6) if r1m else None,
                _r(max(r1y), 8) if r1y else None,
                _r(min(r1y), 8) if r1y else None,
                updated_at,
            ))
        metric_tuples = [tuple(row.get(c) for c in METRIC_COLUMNS) for row in metric_rows]
        with conn:
            conn.execute("DELETE FROM market_fund_metrics")
            conn.execute("DELETE FROM market_breadth_daily")
            conn.execute("DELETE FROM market_type_metrics")
            if metric_tuples:
                cols = ", ".join(METRIC_COLUMNS)
                marks = ", ".join("?" for _ in METRIC_COLUMNS)
                conn.executemany(
                    f"INSERT INTO market_fund_metrics ({cols}) VALUES ({marks})",
                    metric_tuples,
                )
            if breadth_rows:
                conn.executemany(
                    """
                    INSERT INTO market_breadth_daily (
                        trade_date, fund_count, return_count, up_count, down_count,
                        flat_count, up_ratio, median_return, avg_return,
                        composite_index, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    breadth_rows,
                )
            if type_rows:
                conn.executemany(
                    """
                    INSERT INTO market_type_metrics (
                        as_of_date, fund_type, fund_count, with_1y_count,
                        median_return_1m, median_return_3m, median_return_6m,
                        median_return_1y, median_return_3y,
                        median_max_drawdown_1y, median_max_drawdown_3y,
                        median_sharpe_1y, median_sharpe_3y,
                        up_ratio_1m, best_return_1y, worst_return_1y, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    type_rows,
                )
    finally:
        conn.close()
    elapsed = round(time.monotonic() - t0, 2)
    summary = {
        "market_db_path": str(db_path),
        "funds_processed": funds_processed,
        "metrics_rows": len(metric_rows),
        "net_value_funds": sum(1 for r in metric_rows if r["nav_kind"] == "net_value"),
        "money_funds": sum(1 for r in metric_rows if r["nav_kind"] == "money_yield"),
        "breadth_days": len(breadth_rows),
        "breadth_start": breadth_rows[0][0] if breadth_rows else None,
        "breadth_end": breadth_rows[-1][0] if breadth_rows else None,
        "type_count": len(type_rows),
        "as_of_date": as_of,
        "elapsed_seconds": elapsed,
        "updated_at": updated_at,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
    }
    if print_progress:
        print("[metrics] DONE " + json.dumps(summary, ensure_ascii=False), flush=True)
    return summary


# ---------------------------------------------------------------------------
# 查询/筛选/分析
# ---------------------------------------------------------------------------

def get_metrics_status(market_db_path: Path | str | None = None) -> dict[str, Any]:
    path = _resolve_path(market_db_path, default_market_db_path())
    if not path.exists():
        return {"exists": False, "history_rows": 0, "history_funds": 0,
                "metrics_rows": 0, "breadth_days": 0}
    conn = connect_market_db(path, read_only=True)
    try:
        def one(sql: str) -> Any:
            try:
                return conn.execute(sql).fetchone()[0]
            except sqlite3.Error:
                return 0

        status_rows = []
        if _table_exists(conn, "market_history_fund_status"):
            status_rows = [dict(r) for r in conn.execute(
                "SELECT status, COUNT(*) AS cnt, COALESCE(SUM(row_count),0) AS rows "
                "FROM market_history_fund_status GROUP BY status"
            ).fetchall()]
        # 历史表可达数千万行：优先用抓取状态表聚合（O(3万)），避免每次 COUNT 扫全表
        if status_rows:
            agg = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(row_count),0), MIN(min_date), MAX(max_date) "
                "FROM market_history_fund_status WHERE row_count > 0"
            ).fetchone()
            history_funds = int(agg[0] or 0)
            history_rows = int(agg[1] or 0)
            history_min = agg[2]
            history_max = agg[3]
        else:
            history_funds = int(one("SELECT COUNT(DISTINCT fund_code) FROM market_fund_nav_history") or 0)
            history_rows = int(one("SELECT COUNT(*) FROM market_fund_nav_history") or 0)
            history_min = one("SELECT MIN(nav_date) FROM market_fund_nav_history") or None
            history_max = one("SELECT MAX(nav_date) FROM market_fund_nav_history") or None
        return {
            "exists": True,
            "history_rows": history_rows,
            "history_funds": history_funds,
            "history_min_date": history_min,
            "history_max_date": history_max,
            "status_counts": {x["status"]: int(x["cnt"]) for x in status_rows},
            "status_rows": status_rows,
            "metrics_rows": int(one("SELECT COUNT(*) FROM market_fund_metrics") or 0),
            "metrics_updated_at": one("SELECT MAX(updated_at) FROM market_fund_metrics") or None,
            "breadth_days": int(one("SELECT COUNT(*) FROM market_breadth_daily") or 0),
            "breadth_start": one("SELECT MIN(trade_date) FROM market_breadth_daily") or None,
            "breadth_end": one("SELECT MAX(trade_date) FROM market_breadth_daily") or None,
            "type_metrics_rows": int(one("SELECT COUNT(*) FROM market_type_metrics") or 0),
            "research_only": RESEARCH_ONLY,
            "is_formal_advice": IS_FORMAL_ADVICE,
        }
    finally:
        conn.close()


def get_fund_full_profile(market_db_path: Path | str | None,
                          code: str) -> dict[str, Any] | None:
    path = _resolve_path(market_db_path, default_market_db_path())
    if not path.exists():
        return None
    conn = connect_market_db(path, read_only=True)
    try:
        if not _table_exists(conn, "market_fund_metrics"):
            return None
        row = conn.execute(
            "SELECT * FROM market_fund_metrics WHERE fund_code=?", (code,)
        ).fetchone()
        if row is None:
            return None
        profile = dict(row)
        latest_snap = None
        try:
            latest = conn.execute("SELECT MAX(snapshot_date) FROM market_nav_snapshot").fetchone()[0]
            if latest:
                sr = conn.execute(
                    "SELECT * FROM market_nav_snapshot WHERE snapshot_date=? AND fund_code=?",
                    (latest, code),
                ).fetchone()
                if sr:
                    latest_snap = dict(sr)
        except sqlite3.Error:
            pass
        if latest_snap:
            for key in ("fund_name", "fund_type", "unit_nav", "acc_nav", "daily_return",
                        "purchase_status", "purchase_state", "redeem_status", "redeem_state", "fee", "fee_rate"):
                if latest_snap.get(key) is not None:
                    profile[f"snapshot_{key}"] = latest_snap[key]
        profile["snapshot_date"] = latest_snap.get("snapshot_date") if latest_snap else None
        # 同类型近 3 年收益排名（仅净值型，衡量相对位置，不代表未来）
        ftype = profile.get("fund_type") or profile.get("snapshot_fund_type")
        if ftype and profile.get("return_3y") is not None:
            try:
                stat = conn.execute(
                    """
                    SELECT COUNT(*),
                           SUM(CASE WHEN return_3y > ? THEN 1 ELSE 0 END),
                           SUM(CASE WHEN return_3y = ? THEN 1 ELSE 0 END)
                    FROM market_fund_metrics
                    WHERE nav_kind='net_value' AND fund_type=? AND return_3y IS NOT NULL
                    """,
                    (profile["return_3y"], profile["return_3y"], ftype),
                ).fetchone()
                total = int(stat[0] or 0)
                better = int(stat[1] or 0)
                same = int(stat[2] or 0)
                if total > 0:
                    rank = better + 1 + max(0, (same - 1) // 2)
                    profile["type_return_3y_total"] = total
                    profile["type_return_3y_rank"] = rank
                    profile["type_return_3y_percentile"] = round(1.0 - (rank - 1) / max(total, 1), 4)
            except sqlite3.Error:
                pass
        return profile
    finally:
        conn.close()


_ORDER_COLUMNS = {
    "return_1m": "m.return_1m",
    "return_3m": "m.return_3m",
    "return_6m": "m.return_6m",
    "return_1y": "m.return_1y",
    "return_3y": "m.return_3y",
    "return_5y": "m.return_5y",
    "cagr_3y": "m.cagr_3y",
    "cagr_5y": "m.cagr_5y",
    "sharpe_1y": "m.sharpe_1y",
    "sharpe_3y": "m.sharpe_3y",
    "max_drawdown_1y": "m.max_drawdown_1y",
    "max_drawdown_3y": "m.max_drawdown_3y",
    "max_drawdown_5y": "m.max_drawdown_5y",
    "vol_1y": "m.vol_1y",
    "vol_3y": "m.vol_3y",
    "score": "m.score_composite",
    "history_rows": "m.history_rows",
}


def _dedupe_share_key(name: str) -> str:
    s = re.sub(r"[（(]\s*(?:QDII|人民币|美元|现汇|现钞)\s*[）)]", "", name)
    s = re.sub(r"(?:人民币|美元|现汇|现钞)$", "", s)
    s = re.sub(r"[ABCDEHIRYO]$", "", s)
    return s.strip()


def screen_funds(
    market_db_path: Path | str | None = None,
    *,
    fund_type_keyword: str | None = None,
    name_keyword: str | None = None,
    period: str = "return_1y",
    order_by: str | None = None,
    descending: bool = True,
    limit: int = 20,
    min_history_rows: int = 250,
    max_drawdown_limit: float | None = None,
    max_drawdown_period: str = "max_drawdown_3y",
    min_sharpe: float | None = None,
    sharpe_period: str = "sharpe_3y",
    purchase_states: Sequence[str] | None = None,
    exclude_money: bool = True,
    dedupe: bool = True,
    include_stale: bool = False,
    include_flagged: bool = False,
) -> list[dict[str, Any]]:
    """全市场指标筛选/排行（只读）。max_drawdown_limit 如 -0.2 表示回撤不深于20%。"""
    path = _resolve_path(market_db_path, default_market_db_path())
    if not path.exists():
        return []
    order_key = order_by or period
    if order_key not in _ORDER_COLUMNS:
        raise MarketAgentError(f"不支持的排序字段: {order_key}")
    if max_drawdown_period not in ("max_drawdown_1y", "max_drawdown_3y", "max_drawdown_5y", "max_drawdown_since"):
        raise MarketAgentError(f"不支持的回撤周期: {max_drawdown_period}")
    if sharpe_period not in ("sharpe_1y", "sharpe_3y"):
        raise MarketAgentError(f"不支持的夏普周期: {sharpe_period}")
    order_col = _ORDER_COLUMNS[order_key]
    limit = max(1, min(int(limit), 200))
    conn = connect_market_db(path, read_only=True)
    try:
        if not _table_exists(conn, "market_fund_metrics"):
            return []
        latest_snap = None
        try:
            row = conn.execute("SELECT MAX(snapshot_date) FROM market_nav_snapshot").fetchone()
            latest_snap = row[0] if row else None
        except sqlite3.Error:
            pass
        params: list[Any] = []
        where = [f"{order_col} IS NOT NULL", "m.history_rows >= ?"]
        params.append(int(min_history_rows))
        if exclude_money:
            where.append("m.nav_kind = 'net_value'")
        if not include_flagged:
            where.append("(m.quality_flag IS NULL OR m.quality_flag = 'ok')")
        if not include_stale:
            stale_row = conn.execute("SELECT MAX(history_end) FROM market_fund_metrics").fetchone()
            latest_end = stale_row[0] if stale_row else None
            if latest_end:
                try:
                    stale_cutoff = (
                        date.fromisoformat(latest_end) - timedelta(days=45)
                    ).isoformat()
                    where.append("m.history_end IS NOT NULL AND m.history_end >= ?")
                    params.append(stale_cutoff)
                except ValueError:
                    pass
        if fund_type_keyword:
            where.append("COALESCE(s.fund_type, m.fund_type) LIKE ?")
            params.append(f"%{fund_type_keyword}%")
        if name_keyword:
            where.append("COALESCE(s.fund_name, m.fund_name) LIKE ?")
            params.append(f"%{name_keyword}%")
        if max_drawdown_limit is not None:
            where.append(f"m.{max_drawdown_period} IS NOT NULL AND m.{max_drawdown_period} >= ?")
            params.append(float(max_drawdown_limit))
        if min_sharpe is not None:
            where.append(f"m.{sharpe_period} IS NOT NULL AND m.{sharpe_period} >= ?")
            params.append(float(min_sharpe))
        if purchase_states:
            marks = ",".join("?" for _ in purchase_states)
            where.append(f"s.purchase_state IN ({marks})")
            params.extend(purchase_states)
        join_snap = (
            "LEFT JOIN market_nav_snapshot s ON s.fund_code = m.fund_code AND s.snapshot_date = ?"
            if latest_snap else ""
        )
        sql = f"""
            SELECT m.*, s.purchase_status, s.purchase_state, s.redeem_status,
                   s.redeem_state, s.fee, s.fee_rate, s.snapshot_date,
                   COALESCE(s.fund_name, m.fund_name) AS display_name,
                   COALESCE(s.fund_type, m.fund_type) AS display_type
            FROM market_fund_metrics m
            {join_snap}
            WHERE {' AND '.join(where)}
            ORDER BY {order_col} {'DESC' if descending else 'ASC'}, m.fund_code
            LIMIT ?
        """
        qparams: list[Any] = []
        if latest_snap:
            qparams.append(latest_snap)
        qparams.extend(params)
        qparams.append(limit if not dedupe else min(limit * 4, 400))
        rows = conn.execute(sql, tuple(qparams)).fetchall()
        out = []
        seen: set[str] = set()
        for r in rows:
            item = dict(r)
            item["fund_name"] = item.pop("display_name", item.get("fund_name"))
            item["fund_type"] = item.pop("display_type", item.get("fund_type"))
            if dedupe:
                key = f"{item['fund_type']}|{_dedupe_share_key(str(item['fund_name'] or ''))}"
                if key in seen:
                    continue
                seen.add(key)
            out.append(item)
            if len(out) >= limit:
                break
        return out
    finally:
        conn.close()


def compare_funds(market_db_path: Path | str | None,
                  codes: Sequence[str]) -> list[dict[str, Any]]:
    out = []
    for code in codes:
        profile = get_fund_full_profile(market_db_path, code)
        if profile:
            out.append(profile)
    return out


def get_type_rotation(market_db_path: Path | str | None = None) -> dict[str, Any]:
    path = _resolve_path(market_db_path, default_market_db_path())
    if not path.exists():
        return {"available": False, "rows": []}
    conn = connect_market_db(path, read_only=True)
    try:
        if not _table_exists(conn, "market_type_metrics"):
            return {"available": False, "rows": []}
        as_of = conn.execute("SELECT MAX(as_of_date) FROM market_type_metrics").fetchone()[0]
        if not as_of:
            return {"available": False, "rows": []}
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM market_type_metrics WHERE as_of_date=? ORDER BY fund_count DESC",
            (as_of,),
        ).fetchall()]
        return {
            "available": True,
            "as_of_date": as_of,
            "rows": rows,
            "leaders_1y": sorted(
                [r for r in rows if r.get("median_return_1y") is not None and (r.get("with_1y_count") or 0) >= 5],
                key=lambda r: float(r["median_return_1y"]), reverse=True,
            )[:8],
            "laggards_1y": sorted(
                [r for r in rows if r.get("median_return_1y") is not None and (r.get("with_1y_count") or 0) >= 5],
                key=lambda r: float(r["median_return_1y"]),
            )[:8],
            "research_only": RESEARCH_ONLY,
            "is_formal_advice": IS_FORMAL_ADVICE,
        }
    finally:
        conn.close()


def get_market_regime(market_db_path: Path | str | None = None, *,
                      as_of: str | None = None) -> dict[str, Any]:
    """基于全市场历史等权复合指数与涨跌宽度判断中期市场状态（研究沙盒）。"""
    path = _resolve_path(market_db_path, default_market_db_path())
    if not path.exists():
        return {"available": False, "regime": "unknown", "regime_label": "unknown"}
    conn = connect_market_db(path, read_only=True)
    try:
        if not _table_exists(conn, "market_breadth_daily"):
            return {"available": False, "regime": "unknown", "regime_label": "unknown"}
        if as_of:
            rows = conn.execute(
                "SELECT * FROM (SELECT * FROM market_breadth_daily WHERE trade_date <= ? "
                "ORDER BY trade_date DESC LIMIT 300) ORDER BY trade_date",
                (as_of,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM (SELECT * FROM market_breadth_daily ORDER BY trade_date DESC LIMIT 300) "
                "ORDER BY trade_date"
            ).fetchall()
        if not rows:
            return {"available": False, "regime": "unknown", "regime_label": "unknown"}
        rows = [dict(r) for r in rows]
        comp = [float(r["composite_index"]) for r in rows if r.get("composite_index") is not None]
        uptimes = [float(r["up_ratio"]) for r in rows if r.get("up_ratio") is not None]
        avg_rets = [float(r["avg_return"]) for r in rows if r.get("avg_return") is not None]
        latest = rows[-1]
        ma200 = ma200_prev = None
        above = rising = None
        if len(comp) >= 220:
            ma200 = sum(comp[-200:]) / 200.0
            ma200_prev = sum(comp[-220:-20]) / 200.0
            above = comp[-1] > ma200
            rising = ma200 > ma200_prev
        elif len(comp) >= 200:
            ma200 = sum(comp[-200:]) / 200.0
            above = comp[-1] > ma200
        ret20 = comp[-1] / comp[-21] - 1.0 if len(comp) > 20 else None
        ret60 = comp[-1] / comp[-61] - 1.0 if len(comp) > 60 else None
        vol20 = None
        if len(avg_rets) >= 20:
            try:
                vol20 = statistics.stdev(avg_rets[-20:]) * math.sqrt(TRADING_DAYS_PER_YEAR)
            except statistics.StatisticsError:
                vol20 = None
        up20 = sum(uptimes[-20:]) / 20.0 if len(uptimes) >= 20 else (
            sum(uptimes) / len(uptimes) if uptimes else None)
        if above is None or rising is None or ret20 is None:
            regime = "unknown"
            label = "unknown（历史宽度数据不足）"
        elif above and rising and (up20 is None or up20 >= 0.50) and ret20 > 0:
            regime = "risk_on"
            label = "风险偏好偏强（中期趋势向上）"
        elif (not above and not rising) or ret20 <= -0.05:
            regime = "risk_off"
            label = "风险偏好偏弱（防御观察）"
        else:
            regime = "neutral"
            label = "中性 / 震荡（方向待确认）"
        score = None
        if above is not None and rising is not None and up20 is not None and ret20 is not None:
            score = round(
                (40 if above else 0) + (20 if rising else 0)
                + 20 * max(0.0, min(1.0, (up20 - 0.3) / 0.4))
                + 20 * max(0.0, min(1.0, (ret20 + 0.05) / 0.10)), 1
            )
        explanation = (
            f"截至 {latest['trade_date']}：全市场等权复合指数 {comp[-1]:.4f}，"
            f"200日均线 {ma200:.4f}" if ma200 is not None else
            f"截至 {latest['trade_date']}：复合指数 {comp[-1]:.4f}"
        )
        explanation += (
            f"；价格{'位于' if above else '低于'}200日均线，"
            f"200日均线{'上行' if rising else '未上行'}；"
            f"近20日复合收益 {ret20 * 100:+.2f}%，近20日平均上涨占比 "
            f"{up20 * 100:.1f}%；近20日年化波动 {vol20 * 100:.2f}%"
            if (ret20 is not None and up20 is not None and vol20 is not None)
            else "；部分趋势指标数据不足"
        ) + "。注意：全市场等权宽度受小盘/冷门基金影响，仅作研究参考，不单独构成交易指令。"
        return {
            "available": True,
            "as_of": latest["trade_date"],
            "regime": regime,
            "regime_label": label,
            "regime_score": score,
            "composite_index": round(comp[-1], 6),
            "ma200": round(ma200, 6) if ma200 is not None else None,
            "above_ma200": above,
            "ma200_rising": rising,
            "ret_20d": _r(ret20, 6),
            "ret_60d": _r(ret60, 6),
            "vol_20d": _r(vol20, 6),
            "up_ratio_20d": _r(up20, 6),
            "breadth_last": {
                "trade_date": latest["trade_date"],
                "fund_count": latest["fund_count"],
                "return_count": latest["return_count"],
                "up_count": latest["up_count"],
                "down_count": latest["down_count"],
                "flat_count": latest["flat_count"],
                "up_ratio": latest["up_ratio"],
                "avg_return": latest["avg_return"],
            },
            "explanation": explanation,
            "research_only": RESEARCH_ONLY,
            "is_formal_advice": IS_FORMAL_ADVICE,
        }
    finally:
        conn.close()


def get_full_market_overview(
    market_db_path: Path | str | None = None,
    *,
    formal_db_path: Path | str | None = None,
) -> dict[str, Any]:
    """全市场研究总览：快照 + 历史覆盖 + 中期状态 + 类型轮动 + 领涨基金。"""
    snapshot_analysis = analyze_market(market_db_path, formal_db_path=formal_db_path)
    metrics_status = get_metrics_status(market_db_path)
    regime = get_market_regime(market_db_path)
    rotation = get_type_rotation(market_db_path)
    top_1y = screen_funds(
        market_db_path, period="return_1y", limit=10,
        min_history_rows=250,
    ) if metrics_status.get("metrics_rows") else []
    contributors = {
        "snapshot_analysis": snapshot_analysis,
        "metrics_status": metrics_status,
        "regime": regime,
        "type_rotation": rotation,
        "top_return_1y": top_1y,
    }
    return {
        "available": bool(snapshot_analysis.get("available") or metrics_status.get("metrics_rows")),
        "snapshot_analysis": snapshot_analysis,
        "metrics_status": metrics_status,
        "regime": regime,
        "type_rotation": rotation,
        "top_return_1y": top_1y,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
    }
