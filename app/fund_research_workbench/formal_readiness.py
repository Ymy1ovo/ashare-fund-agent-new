"""阶段 3B-47：正式决策就绪度只读审计（不打开门禁、不写库、不构成正式建议）。

把门禁状态、数据新鲜度、多窗口后续验证样本、跨日快照稳定性、
同类组可靠性、数据完整性 P1 与数据质量非 ok 记录收敛为一份可复算的
就绪度检查清单；任何硬条件不满足即 fail-closed 为 blocked。
本模块永远不修改 app/gates.py 静态门禁，也不输出正式投资建议。
"""
from __future__ import annotations

import math
from datetime import date, datetime
from pathlib import Path
from typing import Any, Mapping

from app import gates as gate_module
from app.fund_research_workbench.data_access_ro import WorkbenchDataError
from app.fund_research_workbench.data_completeness_priority import (
    NAV_FRESHNESS_MAX_LAG_DAYS,
    build_data_completeness_priorities,
)
from app.fund_research_workbench.decision_history import load_decision_snapshot
from app.fund_research_workbench.decision_stability import (
    summarize_decision_stability,
)
from app.fund_research_workbench.decision_validation import (
    validate_snapshot_multi_window,
)

PHASE = "3B-47"
POLICY_VERSION = "3B-47.v1"
RESEARCH_ONLY = True
IS_FORMAL_ADVICE = False
MAX_NAV_LAG_DAYS = NAV_FRESHNESS_MAX_LAG_DAYS
MIN_VALIDATED_SERIES = 1
MIN_STABILITY_SERIES = 1
MIN_HIGH_RELIABILITY_GROUPS = 1
FORMAL_READINESS_NOTE = (
    "研究沙盒正式决策就绪度审计：仅检查门禁、数据新鲜度、多窗口后续验证样本、"
    "快照稳定性、同类组可靠性与数据完整性；不打开门禁、不修改正式库，"
    "不构成正式投资建议或交易指令。"
)


def _lag_days(as_of: str, latest_nav: Any) -> int | None:
    if not isinstance(latest_nav, str):
        return None
    try:
        return max(
            (date.fromisoformat(as_of) - date.fromisoformat(latest_nav)).days, 0)
    except ValueError:
        return None


def build_formal_readiness(
    db_path: Path | str, history_dir: Path | str, *,
    as_of_date: str | None = None,
) -> dict[str, Any]:
    """只读评估正式决策就绪度；任一硬条件不满足即 blocked。"""
    priorities = build_data_completeness_priorities(
        db_path, history_dir=history_dir, as_of_date=as_of_date)
    as_of = str(priorities.get("as_of_date"))
    gates = gate_module.report_gate_dict()
    stability = summarize_decision_stability(history_dir, allow_missing=True)
    series = stability.get("series") or []
    audit_summary = priorities.get("audit_summary") or {}
    latest_nav = audit_summary.get("latest_nav_date")
    lag_days = _lag_days(as_of, latest_nav)

    validation_details: list[dict[str, Any]] = []
    validated_series = 0
    descriptive_window_pairs = 0
    for s in series:
        ids = s.get("snapshot_ids") or []
        if not ids:
            continue
        latest_id = str(ids[-1])
        try:
            snap = load_decision_snapshot(history_dir, latest_id)
            mw = validate_snapshot_multi_window(snap, db_path)
        except Exception as exc:  # noqa: BLE001 - 审计需显式记录单序列失败
            validation_details.append({
                "series_key": s.get("series_key"),
                "snapshot_id": latest_id,
                "status": "error",
                "error": f"{type(exc).__name__}: {exc}",
                "descriptive_window_pairs": 0,
            })
            continue
        pairs = 0
        for r in mw.get("results") or []:
            if r.get("status") == "no_data":
                continue
            for w in r.get("windows") or []:
                if w.get("status") == "descriptive_available":
                    pairs += 1
        if pairs > 0:
            validated_series += 1
        descriptive_window_pairs += pairs
        validation_details.append({
            "series_key": s.get("series_key"),
            "snapshot_id": latest_id,
            "status": mw.get("status"),
            "descriptive_window_pairs": pairs,
        })

    status_counts: dict[str, int] = {}
    stable_ready_series = 0
    for s in series:
        st = str(s.get("status") or "unknown")
        status_counts[st] = status_counts.get(st, 0) + 1
        if int(s.get("point_count") or 0) >= 2 and st in (
                "stable", "changed_explained"):
            stable_ready_series += 1

    peer_summary = priorities.get("peer_reliability_summary") or {}
    rel_counts = peer_summary.get("reliability_counts") or {}
    high_groups = int(rel_counts.get("high") or 0)
    priority_counts = priorities.get("priority_counts") or {}
    p1_items = [x for x in priorities.get("items") or []
                if x.get("priority") == "P1"]
    p1_count = int(priority_counts.get("P1") or len(p1_items))
    non_ok_item = next(
        (x for x in priorities.get("items") or []
         if x.get("item_id") == "data:quality_non_ok"), None)
    non_ok_count = int(non_ok_item.get("count") or 0) if non_ok_item else 0

    checks: list[dict[str, Any]] = []

    def add_check(key: str, title: str, passed: bool, requirement: str,
                  value: Any, detail: str, *, blocking: bool = True) -> None:
        checks.append({
            "key": key,
            "title": title,
            "passed": bool(passed),
            "blocking": bool(blocking),
            "requirement": requirement,
            "value": value,
            "detail": detail,
        })

    gates_open = all(gates.get(k) is True for k in gate_module.GATE_KEYS)
    add_check(
        "gates_open", "三项业务门禁全部开启", gates_open,
        "ready_for_backtest / ready_for_formal_ranking / "
        "benchmark_fully_reproducible 全部为 true",
        {k: gates.get(k) for k in gate_module.GATE_KEYS},
        "当前静态门禁保持关闭；本审计不修改 app/gates.py" if not gates_open
        else "三项业务门禁均已开启")

    fresh_ok = lag_days is not None and lag_days <= MAX_NAV_LAG_DAYS
    add_check(
        "nav_freshness", "正式库净值数据新鲜度", fresh_ok,
        f"as_of_date 与最新净值日滞后 ≤ {MAX_NAV_LAG_DAYS} 天",
        {"latest_nav_date": latest_nav, "as_of_date": as_of,
         "lag_days": lag_days, "max_nav_lag_days": MAX_NAV_LAG_DAYS},
        f"最新净值 {latest_nav}，as_of_date {as_of}，滞后 "
        f"{lag_days} 天" if lag_days is not None
        else "无法确定最新净值日期")

    validation_ok = validated_series >= MIN_VALIDATED_SERIES
    add_check(
        "validation_samples", "多窗口后续净值验证样本", validation_ok,
        f"至少 {MIN_VALIDATED_SERIES} 个判断序列最新快照在 "
        "20/60/120 条窗口中至少有 1 个 descriptive_available",
        {"series_count": len(series), "validated_series_count": validated_series,
         "descriptive_window_pairs": descriptive_window_pairs,
         "min_validated_series": MIN_VALIDATED_SERIES,
         "details": validation_details},
        f"已验证序列 {validated_series}/{len(series)}，"
        f"可用窗口对 {descriptive_window_pairs} 个")

    stability_ok = stable_ready_series >= MIN_STABILITY_SERIES
    add_check(
        "stability_samples", "跨日判断快照稳定性样本", stability_ok,
        f"至少 {MIN_STABILITY_SERIES} 个序列具有 ≥2 个快照日且状态为 "
        "stable 或 changed_explained",
        {"series_count": len(series), "stable_ready_series_count": stable_ready_series,
         "stability_status_counts": dict(sorted(status_counts.items())),
         "min_stability_series": MIN_STABILITY_SERIES},
        f"可用稳定序列 {stable_ready_series}/{len(series)}；状态分布 "
        f"{dict(sorted(status_counts.items())) or '无'}")

    reliability_ok = high_groups >= MIN_HIGH_RELIABILITY_GROUPS
    add_check(
        "peer_reliability", "同类组高可靠性覆盖", reliability_ok,
        f"至少 {MIN_HIGH_RELIABILITY_GROUPS} 个 high 可靠性同类组",
        {"reliability_counts": rel_counts, "high_reliability_groups": high_groups,
         "group_count": peer_summary.get("group_count", 0),
         "min_high_reliability_groups": MIN_HIGH_RELIABILITY_GROUPS},
        f"high 可靠性同类组 {high_groups}/{peer_summary.get('group_count', 0)}")

    add_check(
        "data_completeness_p1", "数据完整性 P1 项清零", p1_count == 0,
        "数据完整性优先级 P1 项 = 0",
        {"p1_item_count": p1_count,
         "p1_item_ids": [x.get("item_id") for x in p1_items]},
        f"P1 项 {p1_count} 个：{[x.get('item_id') for x in p1_items]}")

    add_check(
        "data_quality_non_ok", "数据质量非 ok 记录清零", non_ok_count == 0,
        "fund_data_quality 非 ok 记录 = 0",
        {"data_quality_non_ok_count": non_ok_count},
        f"非 ok 记录 {non_ok_count} 条")

    blocking_reasons = [
        f"{c['key']}: {c['detail']}" for c in checks
        if c["blocking"] and not c["passed"]]
    ready = len(blocking_reasons) == 0
    return {
        "phase": PHASE,
        "policy_version": POLICY_VERSION,
        "status": "ready" if ready else "blocked",
        "ready_for_formal_investment": ready,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "as_of_date": as_of,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "notice": FORMAL_READINESS_NOTE,
        "gates": gates,
        "check_count": len(checks),
        "checks": checks,
        "blocking_reason_count": len(blocking_reasons),
        "blocking_reasons": blocking_reasons,
        "summary": {
            "latest_nav_date": latest_nav,
            "lag_days": lag_days,
            "series_count": len(series),
            "validated_series_count": validated_series,
            "descriptive_window_pairs": descriptive_window_pairs,
            "stable_ready_series_count": stable_ready_series,
            "stability_status_counts": dict(sorted(status_counts.items())),
            "high_reliability_groups": high_groups,
            "peer_reliability_counts": rel_counts,
            "p1_item_count": p1_count,
            "data_quality_non_ok_count": non_ok_count,
        },
        "next_priority_ids": priorities.get("next_priority_ids") or [],
        "next_p1_items": p1_items[:5],
        "limitations": [
            "本审计只判断证据是否满足预设就绪条件，不修改门禁静态策略；门禁开启必须另行审计与授权",
            "不自动补数据、不写正式库、不伪造数据；P1 项需官方来源与授权后补录",
            "即使全部检查通过，仍需人工复核并单独评审门禁放行，不构成正式投资建议或交易指令",
        ],
    }


def _fmt(value: Any) -> str:
    if value is None:
        return "N/A"
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, float):
        return f"{value:.6f}" if math.isfinite(value) else "N/A"
    return str(value)


def _cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def render_formal_readiness_markdown(payload: Mapping[str, Any]) -> str:
    """渲染正式决策就绪度 Markdown（只读，研究沙盒标识 fail-closed）。"""
    if not isinstance(payload, Mapping):
        raise WorkbenchDataError("payload 必须是 Mapping")
    if payload.get("research_only") is not True \
            or payload.get("is_formal_advice") is not False:
        raise WorkbenchDataError("正式决策就绪度审计研究沙盒标识非法")
    checks = payload.get("checks")
    if not isinstance(checks, list):
        raise WorkbenchDataError("正式决策就绪度审计缺少 checks")
    lines: list[str] = [
        "# 正式决策就绪度审计（研究沙盒，只读）",
        "",
        f"> {payload.get('notice') or FORMAL_READINESS_NOTE}",
        "",
        f"- 阶段/策略版本：{_fmt(payload.get('phase'))} / "
        f"{_fmt(payload.get('policy_version'))}",
        f"- as_of_date：{_fmt(payload.get('as_of_date'))}",
        f"- 就绪状态：`{_fmt(payload.get('status'))}`；"
        f"ready_for_formal_investment={_fmt(payload.get('ready_for_formal_investment'))}",
        "",
        "## 检查清单",
        "",
        "| 检查 | 结果 | 要求 | 详情 |",
        "| --- | --- | --- | --- |",
    ]
    for c in checks:
        if not isinstance(c, Mapping):
            continue
        lines.append(
            f"| {_cell(c.get('key'))} {_cell(c.get('title'))} | "
            f"{'通过' if c.get('passed') else '未通过'} | "
            f"{_cell(c.get('requirement'))} | {_cell(c.get('detail'))} |")
    lines.extend(["", "## 阻塞原因", ""])
    reasons = payload.get("blocking_reasons") or []
    if reasons:
        for r in reasons:
            lines.append(f"- {_fmt(r)}")
    else:
        lines.append("- 无（但仍需按流程人工复核门禁放行）")
    lines.extend(["", "## 限制", ""])
    for item in payload.get("limitations") or []:
        lines.append(f"- {_fmt(item)}")
    lines.append("")
    return "\n".join(lines)
