"""阶段 3B-45：历史研究判断快照稳定性汇总（只读，不预测，不排名）。

- 按 (snapshot_type, snapshot_key) 分组，对比同组相邻日期的快照；
- 单快照不足 2 个日期时显式返回 insufficient_history；
- 对档位/置信度变化但无风险标记/缺失指标变化的情况标记 unexplained；
- 不写数据库、不修改快照、不构成正式投资建议或交易指令。
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from app import gates as gate_module
from app.fund_research_workbench.decision_history import (
    compare_decision_snapshots, list_decision_snapshots,
)

PHASE = "3B-45"
RESEARCH_ONLY = True
IS_FORMAL_ADVICE = False
STABILITY_NOTE = (
    "研究沙盒历史判断稳定性汇总：只展示同一判断对象相邻快照的档位/置信度/"
    "证据变化，不判断预测能力，不生成正式排名或交易建议；不依赖用户持仓。"
)


def _changed_entities(entities: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for e in entities:
        if e.get("stable") is True:
            continue
        item: dict[str, Any] = {
            "entity_key": e.get("entity_key"),
            "change": e.get("change"),
            "stable": e.get("stable"),
            "explanation_required": e.get("explanation_required"),
        }
        if e.get("change") == "compared":
            item.update({
                "posture_before": e.get("posture_before"),
                "posture_after": e.get("posture_after"),
                "confidence_before": e.get("confidence_before"),
                "confidence_after": e.get("confidence_after"),
                "flags_added": [f.get("code") for f in (e.get("flags_added") or [])],
                "flags_removed": [f.get("code") for f in (e.get("flags_removed") or [])],
                "missing_added": e.get("missing_added") or [],
                "missing_removed": e.get("missing_removed") or [],
                "reasons_changed": e.get("reasons_changed"),
            })
        else:
            item["posture"] = (e.get("posture_after")
                               if e.get("change") == "added"
                               else e.get("posture_before"))
            item["confidence"] = (e.get("confidence_after")
                                  if e.get("change") == "added"
                                  else e.get("confidence_before"))
        out.append(item)
    return out


def _transition(left_id: str, right_id: str,
                cmp: dict[str, Any]) -> dict[str, Any]:
    summary = cmp.get("summary") or {}
    p_changed = int(summary.get("posture_changed_count") or 0)
    c_changed = int(summary.get("confidence_changed_count") or 0)
    e_changed = int(summary.get("evidence_changed_count") or 0)
    posture_or_conf = p_changed > 0 or c_changed > 0
    return {
        "left_snapshot_id": left_id,
        "right_snapshot_id": right_id,
        "left_date": (cmp.get("left") or {}).get("snapshot_date"),
        "right_date": (cmp.get("right") or {}).get("snapshot_date"),
        "overall_stability": summary.get("overall_stability"),
        "entity_count": summary.get("entity_count"),
        "stable_count": summary.get("stable_count"),
        "posture_changed_count": p_changed,
        "confidence_changed_count": c_changed,
        "evidence_changed_count": e_changed,
        "added_count": int(summary.get("added_count") or 0),
        "removed_count": int(summary.get("removed_count") or 0),
        "posture_or_confidence_changed": posture_or_conf,
        "has_evidence_change": e_changed > 0,
        "explanation_required": bool(summary.get("explanation_required")),
        "unexplained": bool(posture_or_conf and e_changed == 0),
        "changed_entities": _changed_entities(cmp.get("entities") or []),
    }


def _series_status(point_count: int, unexplained_count: int,
                   changed_count: int) -> str:
    if point_count < 2:
        return "insufficient_history"
    if unexplained_count > 0:
        return "changed_unexplained"
    if changed_count > 0:
        return "changed_explained"
    return "stable"


def summarize_decision_stability(
    history_dir: Path | str, *, allow_missing: bool = True,
) -> dict[str, Any]:
    """只读汇总历史判断快照稳定性（按类型+key 分组，按日期顺序对比）。"""
    entries = list_decision_snapshots(history_dir, allow_missing=allow_missing)
    valid = [e for e in entries if e.get("valid") is True]
    invalid = [e for e in entries if e.get("valid") is not True]
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for e in valid:
        typ = str(e.get("snapshot_type") or "")
        key = str(e.get("snapshot_key") or "")
        grouped.setdefault((typ, key), []).append(e)
    series_list: list[dict[str, Any]] = []
    for (typ, key) in sorted(grouped):
        points = sorted(
            grouped[(typ, key)],
            key=lambda e: (str(e.get("snapshot_date") or ""),
                           str(e.get("snapshot_id") or "")))
        ids = [str(p.get("snapshot_id")) for p in points]
        transitions: list[dict[str, Any]] = []
        for left_id, right_id in zip(ids, ids[1:]):
            cmp = compare_decision_snapshots(history_dir, left_id, right_id)
            if cmp.get("status") != "ok":
                raise ValueError(
                    f"同类型同 key 快照对比失败: {left_id} vs {right_id}: {cmp.get('reason')}")
            transitions.append(_transition(left_id, right_id, cmp))
        posture_total = sum(t["posture_changed_count"] for t in transitions)
        conf_total = sum(t["confidence_changed_count"] for t in transitions)
        ev_total = sum(t["evidence_changed_count"] for t in transitions)
        exp_total = sum(1 for t in transitions if t["explanation_required"])
        unexp_total = sum(1 for t in transitions if t["unexplained"])
        changed_total = sum(
            1 for t in transitions if t["overall_stability"] != "stable")
        stable_total = len(transitions) - changed_total
        status = _series_status(len(points), unexp_total, changed_total)
        series_list.append({
            "series_key": f"{typ}:{key}",
            "snapshot_type": typ,
            "snapshot_key": key,
            "point_count": len(points),
            "first_date": (points[0].get("snapshot_date") if points else None),
            "last_date": (points[-1].get("snapshot_date") if points else None),
            "snapshot_ids": ids,
            "transition_count": len(transitions),
            "stable_transition_count": stable_total,
            "changed_transition_count": changed_total,
            "posture_changed_count": posture_total,
            "confidence_changed_count": conf_total,
            "evidence_changed_count": ev_total,
            "explanation_required_count": exp_total,
            "unexplained_change_count": unexp_total,
            "needs_attention": bool(exp_total or unexp_total),
            "status": status,
            "transitions": transitions,
        })
    summary = {
        "series_count": len(series_list),
        "snapshot_count": len(valid),
        "invalid_snapshot_count": len(invalid),
        "insufficient_history_series_count": sum(
            1 for s in series_list if s["status"] == "insufficient_history"),
        "stable_series_count": sum(
            1 for s in series_list if s["status"] == "stable"),
        "changed_explained_series_count": sum(
            1 for s in series_list if s["status"] == "changed_explained"),
        "changed_unexplained_series_count": sum(
            1 for s in series_list if s["status"] == "changed_unexplained"),
        "posture_changed_count": sum(
            s["posture_changed_count"] for s in series_list),
        "confidence_changed_count": sum(
            s["confidence_changed_count"] for s in series_list),
        "evidence_changed_count": sum(
            s["evidence_changed_count"] for s in series_list),
        "explanation_required_count": sum(
            s["explanation_required_count"] for s in series_list),
        "unexplained_change_count": sum(
            s["unexplained_change_count"] for s in series_list),
    }
    root = Path(history_dir)
    return {
        "phase": PHASE,
        "status": "ok",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "notice": STABILITY_NOTE,
        "gates": gate_module.report_gate_dict(),
        "ranking_generated": False,
        "directory_exists": root.is_dir(),
        "invalid_snapshot_ids": [e.get("snapshot_id") for e in invalid],
        "summary": summary,
        "series": series_list,
        "limitations": [
            "同一判断对象至少需要 2 个不同日期的快照才能评估稳定性，否则显式返回 insufficient_history",
            "变化仅描述判断档位/置信度/证据变化，不判断对错，不证明预测能力",
            "历史快照只能按日向前积累，不能事后补造历史判断（避免前视偏差）",
            "不生成正式排名或交易指令，不依赖用户持仓",
        ],
    }
