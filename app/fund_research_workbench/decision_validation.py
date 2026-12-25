"""阶段 3B-44：历史研究判断快照 vs 后续净值观察的基础验证（只读）。

- 只读取正式库 `fund_nav_daily` 中快照日期之后的净值记录，不写库；
- 至少需要 `min_observations` 条后续净值才输出描述性变化；不足则显式
  返回 insufficient_horizon，不推测判断是否有效；
- 即使有足够观察，也只给描述性后续变化，不证明预测能力或正式投资价值。
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from app import gates as gate_module
from app.fund_research_workbench.data_access_ro import (
    WorkbenchDataError, ro_session,
)
from app.fund_research_workbench.decision_history import (
    entities_from_snapshot, validate_snapshot_id,
)

PHASE = "3B-44"
RESEARCH_ONLY = True
IS_FORMAL_ADVICE = False
VALIDATION_NOTE = (
    "研究沙盒历史判断后续观察：仅展示快照日期之后的实际净值描述性变化，"
    "不证明判断预测力，不构成正式投资建议或交易指令。"
)
PHASE_MULTI_WINDOW = "3B-46"
DEFAULT_WINDOWS = (20, 60, 120)
MULTI_WINDOW_NOTE = (
    "研究沙盒历史判断多窗口后续观察：按快照日期后首个 20/60/120 条有效净值分别"
    "计算描述性变化与回撤；不证明预测力，不构成正式投资建议或交易指令。"
)


def _finite_positive(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    f = float(value)
    return f if math.isfinite(f) and f > 0 else None


def _max_drawdown(values: list[float]) -> float | None:
    if not values:
        return None
    peak = values[0]
    worst = 0.0
    for v in values:
        if v > peak:
            peak = v
        if peak > 0:
            worst = max(worst, (peak - v) / peak)
    return round(worst, 8)


def _load_post_snapshot_series(
    conn: Any, code: str, snap_date: str,
) -> dict[str, Any]:
    share = conn.execute(
        "SELECT share_class_id FROM fund_share_classes "
        "WHERE share_class_code=? ORDER BY share_class_id LIMIT 1",
        (code,)).fetchone()
    if share is None:
        return {"found": False, "reason": f"份额代码 {code} 不在正式库",
                "dates": [], "values": [], "field_used": None}
    sid_int = int(share["share_class_id"])
    rows = conn.execute(
        "SELECT nav_date, acc_nav, unit_nav FROM fund_nav_daily "
        "WHERE share_class_id=? AND nav_kind='net_value' AND nav_date > ? "
        "ORDER BY nav_date", (sid_int, snap_date)).fetchall()
    dates: list[str] = []
    values: list[float] = []
    field_used = None
    for r in rows:
        v = _finite_positive(r["acc_nav"])
        if v is not None:
            field_used = field_used or "acc_nav"
        else:
            v = _finite_positive(r["unit_nav"])
            if v is not None:
                field_used = field_used or "unit_nav"
        if v is not None:
            dates.append(str(r["nav_date"])[:10])
            values.append(v)
    return {"found": True, "reason": None, "dates": dates, "values": values,
            "field_used": field_used}


def _normalize_windows(windows: Any) -> list[int]:
    if isinstance(windows, bool) or not isinstance(windows, (list, tuple)):
        raise WorkbenchDataError("windows 必须是正整数序列")
    out: list[int] = []
    for w in windows:
        if isinstance(w, bool) or not isinstance(w, int) or w <= 0:
            raise WorkbenchDataError(f"窗口要求必须是正整数: {w!r}")
        if w not in out:
            out.append(w)
    if not out:
        raise WorkbenchDataError("windows 不能为空")
    return sorted(out)


def validate_snapshot_against_nav(
    snapshot: dict[str, Any], db_path: Path | str, *,
    min_observations: int = 20,
) -> dict[str, Any]:
    """用快照日期之后的净值记录做基础后续观察验证（只读，描述性）。"""
    if not isinstance(snapshot, dict):
        raise WorkbenchDataError("snapshot 必须是对象")
    sid = validate_snapshot_id(snapshot.get("snapshot_id"))
    snap_date = str(snapshot.get("snapshot_date") or "")
    entities = entities_from_snapshot(snapshot)
    results: list[dict[str, Any]] = []
    path = Path(db_path)
    with ro_session(path) as conn:
        for key, entity in sorted(entities.items()):
            code = str(entity.get("share_code") or key)
            series = _load_post_snapshot_series(conn, code, snap_date)
            if not series["found"]:
                results.append({
                    "entity_key": key, "share_code": code,
                    "status": "no_data",
                    "reason": series["reason"],
                    "observations": 0,
                })
                continue
            dates = series["dates"]
            values = series["values"]
            field_used = series["field_used"]
            if len(values) < min_observations:
                results.append({
                    "entity_key": key, "share_code": code,
                    "fund_name": entity.get("fund_name"),
                    "status": "insufficient_horizon",
                    "reason": (
                        f"快照日期 {snap_date} 之后有效净值观察 {len(values)} 条，"
                        f"少于最少要求 {min_observations} 条"),
                    "observations": len(values),
                    "min_observations": min_observations,
                    "first_nav_date": dates[0] if dates else None,
                    "latest_nav_date": dates[-1] if dates else None,
                    "descriptive_only": True,
                    "cannot_prove_predictive_value": True,
                })
                continue
            cumulative = values[-1] / values[0] - 1.0
            results.append({
                "entity_key": key, "share_code": code,
                "fund_name": entity.get("fund_name"),
                "status": "descriptive_available",
                "observations": len(values),
                "min_observations": min_observations,
                "first_nav_date": dates[0],
                "latest_nav_date": dates[-1],
                "nav_field_used": field_used,
                "start_share_nav": round(values[0], 6),
                "latest_share_nav": round(values[-1], 6),
                "post_snapshot_cumulative_change": round(cumulative, 8),
                "post_snapshot_max_drawdown": _max_drawdown(values),
                "descriptive_only": True,
                "cannot_prove_predictive_value": True,
                "note": "仅描述快照后净值变化，不等于判断正确或可预测未来",
            })
    if not results:
        overall = "no_entities"
    elif all(r.get("status") == "descriptive_available" for r in results):
        overall = "descriptive_available"
    else:
        overall = "insufficient_evidence"
    return {
        "phase": PHASE,
        "status": overall,
        "snapshot_id": sid,
        "snapshot_date": snap_date,
        "snapshot_type": snapshot.get("snapshot_type"),
        "snapshot_key": snapshot.get("snapshot_key"),
        "min_observations": min_observations,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "notice": VALIDATION_NOTE,
        "gates": gate_module.report_gate_dict(),
        "results": results,
        "limitations": [
            "仅展示快照日期之后的实际净值描述性变化",
            "观察不足时显式返回 insufficient_horizon，不推测判断有效性",
            "不证明预测能力、不构成正式投资建议或交易指令",
        ],
    }


def validate_snapshot_multi_window(
    snapshot: dict[str, Any], db_path: Path | str, *,
    windows: tuple[int, ...] | list[int] = DEFAULT_WINDOWS,
) -> dict[str, Any]:
    """按快照日后首个 N 条有效净值做多窗口描述性观察验证（只读）。"""
    if not isinstance(snapshot, dict):
        raise WorkbenchDataError("snapshot 必须是对象")
    sid = validate_snapshot_id(snapshot.get("snapshot_id"))
    snap_date = str(snapshot.get("snapshot_date") or "")
    win_list = _normalize_windows(windows)
    entities = entities_from_snapshot(snapshot)
    results: list[dict[str, Any]] = []
    path = Path(db_path)
    with ro_session(path) as conn:
        for key, entity in sorted(entities.items()):
            code = str(entity.get("share_code") or key)
            series = _load_post_snapshot_series(conn, code, snap_date)
            if not series["found"]:
                results.append({
                    "entity_key": key, "share_code": code,
                    "fund_name": entity.get("fund_name"),
                    "status": "no_data",
                    "reason": series["reason"],
                    "total_post_snapshot_observations": 0,
                    "windows": [],
                })
                continue
            dates = series["dates"]
            values = series["values"]
            n = len(values)
            witems: list[dict[str, Any]] = []
            for w in win_list:
                if n >= w:
                    vals = values[:w]
                    cumulative = vals[-1] / vals[0] - 1.0
                    witems.append({
                        "window": w,
                        "min_observations": w,
                        "status": "descriptive_available",
                        "observations": w,
                        "available_observations": n,
                        "first_nav_date": dates[0],
                        "window_end_nav_date": dates[w - 1],
                        "start_share_nav": round(vals[0], 6),
                        "window_end_share_nav": round(vals[-1], 6),
                        "window_cumulative_change": round(cumulative, 8),
                        "window_max_drawdown": _max_drawdown(vals),
                        "descriptive_only": True,
                        "cannot_prove_predictive_value": True,
                    })
                else:
                    witems.append({
                        "window": w,
                        "min_observations": w,
                        "status": "insufficient_horizon",
                        "observations": n,
                        "available_observations": n,
                        "first_nav_date": dates[0] if dates else None,
                        "window_end_nav_date": None,
                        "window_cumulative_change": None,
                        "window_max_drawdown": None,
                        "reason": (
                            f"快照日期 {snap_date} 之后有效净值观察 {n} 条，"
                            f"少于窗口要求 {w} 条"),
                        "descriptive_only": True,
                        "cannot_prove_predictive_value": True,
                    })
            avail = sum(
                1 for x in witems if x["status"] == "descriptive_available")
            if avail == len(win_list):
                ent_status = "descriptive_available"
            elif avail == 0:
                ent_status = "insufficient_horizon"
            else:
                ent_status = "partial_descriptive"
            results.append({
                "entity_key": key,
                "share_code": code,
                "fund_name": entity.get("fund_name"),
                "status": ent_status,
                "total_post_snapshot_observations": n,
                "first_nav_date": dates[0] if dates else None,
                "latest_nav_date": dates[-1] if dates else None,
                "nav_field_used": series["field_used"],
                "windows": witems,
            })
    window_summary: list[dict[str, Any]] = []
    for w in win_list:
        statuses: list[str] = []
        for r in results:
            if r["status"] == "no_data":
                statuses.append("no_data")
                continue
            wi = next(x for x in r["windows"] if x["window"] == w)
            statuses.append(str(wi["status"]))
        avail_c = sum(1 for s in statuses if s == "descriptive_available")
        no_data_c = sum(1 for s in statuses if s == "no_data")
        insuff_c = len(statuses) - avail_c - no_data_c
        if results and avail_c == len(results):
            wstatus = "descriptive_available"
        elif avail_c == 0:
            wstatus = "insufficient_evidence"
        else:
            wstatus = "partial_descriptive"
        window_summary.append({
            "window": w,
            "min_observations": w,
            "overall_status": wstatus,
            "descriptive_available_entities": avail_c,
            "insufficient_horizon_entities": insuff_c,
            "no_data_entities": no_data_c,
        })
    if not results:
        overall = "no_entities"
    elif all(r["status"] == "descriptive_available" for r in results):
        overall = "descriptive_available"
    elif any(r["status"] in ("descriptive_available", "partial_descriptive")
             for r in results):
        overall = "partial_descriptive"
    else:
        overall = "insufficient_evidence"
    return {
        "phase": PHASE_MULTI_WINDOW,
        "status": overall,
        "snapshot_id": sid,
        "snapshot_date": snap_date,
        "snapshot_type": snapshot.get("snapshot_type"),
        "snapshot_key": snapshot.get("snapshot_key"),
        "windows": win_list,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "notice": MULTI_WINDOW_NOTE,
        "gates": gate_module.report_gate_dict(),
        "window_summary": window_summary,
        "results": results,
        "limitations": [
            "每个窗口使用快照日期之后的首个 N 条有效净值，仅作描述性观察",
            "不足窗口要求时显式 insufficient_horizon，不推测判断有效性",
            "不证明预测能力、不构成正式投资建议或交易指令",
        ],
    }
