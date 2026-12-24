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
            share = conn.execute(
                "SELECT share_class_id FROM fund_share_classes "
                "WHERE share_class_code=? ORDER BY share_class_id LIMIT 1",
                (code,)).fetchone()
            if share is None:
                results.append({
                    "entity_key": key, "share_code": code,
                    "status": "no_data",
                    "reason": f"份额代码 {code} 不在正式库",
                    "observations": 0,
                })
                continue
            sid_int = int(share["share_class_id"])
            rows = conn.execute(
                "SELECT nav_date, acc_nav, unit_nav FROM fund_nav_daily "
                "WHERE share_class_id=? AND nav_kind='net_value' AND nav_date > ? "
                "ORDER BY nav_date",
                (sid_int, snap_date)).fetchall()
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
