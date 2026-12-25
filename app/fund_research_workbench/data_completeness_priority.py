"""阶段 3B-46：数据完整性与验证样本优先级只读审计（不写库、不自动补数）。

把 3B-23 数据覆盖审计、3B-44/45 同类组可靠性与历史快照稳定性，
收敛为按 P1/P2/P3 排序的只读工作清单：
- 明确哪些缺口阻塞后续验证或同类组可靠性；
- 每条给出数量、原因、下一步与是否需要官方证据；
- 禁止自动补录、伪造数据或事后补造历史判断。
"""
from __future__ import annotations

import math
from datetime import date, datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

from app import gates as gate_module
from app.fund_research_workbench.data_access_ro import WorkbenchDataError
from app.fund_research_workbench.data_gap_audit import audit_data_coverage
from app.fund_research_workbench.decision_stability import (
    summarize_decision_stability,
)
from app.fund_research_workbench.peer_group_decision import list_peer_groups

PHASE = "3B-46"
NAV_FRESHNESS_MAX_LAG_DAYS = 5
RESEARCH_ONLY = True
IS_FORMAL_ADVICE = False
COMPLETENESS_NOTE = (
    "数据完整性与验证样本优先级只读审计：所有缺口显式列出，不自动写入正式库、"
    "不伪造数据、不填 0；补录需来源可追溯与明确授权；不构成正式投资建议。"
)
_PRIORITY_ORDER = {"P1": 1, "P2": 2, "P3": 3}
_GAP_CATEGORY = {
    "management_custody_fee_coverage": "fee_coverage",
    "holding_period_structured_data": "holding_period",
    "portfolio_holdings_empty": "portfolio",
    "annual_fee_share_class_columns": "fee_coverage",
}
_GAP_WHY = {
    "management_custody_fee_coverage": "影响年度费率核对、回测成本口径与非终止份额的成本可比性",
    "holding_period_structured_data": "影响持有期锁定/滚动持有规则与条件性回测完整性",
    "portfolio_holdings_empty": "组合持仓属于用户数据缺口，不影响单基金研究判断",
    "annual_fee_share_class_columns": "年度费率当前以 fund_fee_rules 为准，冗余列空值仅影响直接列读取",
}


def _priority_from_gap(gap_id: str, severity: str) -> str:
    if gap_id == "holding_period_structured_data":
        return "P1"
    if gap_id == "management_custody_fee_coverage":
        return "P1" if severity == "warning" else "P3"
    if gap_id == "portfolio_holdings_empty":
        return "P3"
    if gap_id == "annual_fee_share_class_columns":
        return "P3"
    return "P2" if severity == "warning" else "P3"


def _validate_as_of(value: Any) -> str:
    if not isinstance(value, str) or len(value) != 10:
        raise WorkbenchDataError(f"as_of_date 非法: {value!r}")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise WorkbenchDataError(f"as_of_date 非法: {value!r}") from exc


def build_data_completeness_priorities(
    db_path: Path | str, history_dir: Path | str | None = None, *,
    as_of_date: str | None = None,
) -> dict[str, Any]:
    """只读生成数据完整性/验证样本优先级清单（不写库、不补数）。"""
    as_of = _validate_as_of(as_of_date or date.today().isoformat())
    audit = audit_data_coverage(db_path)
    listing = list_peer_groups(db_path)
    snap_summary = None
    if history_dir is not None:
        stab = summarize_decision_stability(history_dir, allow_missing=True)
        snap_summary = stab.get("summary")
    summary = audit.get("summary") or {}
    fee = audit.get("fee_coverage") or {}
    total_classes = int(summary.get("share_class_count") or 0)
    items: list[dict[str, Any]] = []

    def add(item: dict[str, Any]) -> None:
        items.append(item)

    for g in audit.get("gaps") or []:
        gid = str(g.get("gap_id") or "unknown")
        severity = str(g.get("severity") or "info")
        category = _GAP_CATEGORY.get(gid, "data_coverage")
        add({
            "item_id": f"audit:{gid}",
            "priority": _priority_from_gap(gid, severity),
            "category": category,
            "title": str(g.get("title") or gid),
            "count": None,
            "detail": str(g.get("detail") or ""),
            "why_it_matters": _GAP_WHY.get(
                gid, "影响数据覆盖完整性或研究结论边界"),
            "next_action": str(
                g.get("recommendation")
                or "按官方证据补录并保留来源；不得伪造或填 0"),
            "can_auto_fix": False,
            "evidence_required": category != "portfolio",
        })

    both = int(fee.get("purchase_redeem_both_classes") or 0)
    missing_pr = max(total_classes - both, 0)
    if missing_pr > 0:
        add({
            "item_id": "fee:purchase_redeem_coverage",
            "priority": "P1" if missing_pr / max(total_classes, 1) > 0.1 else "P2",
            "category": "fee_coverage",
            "title": "申购/赎回费率双覆盖不足",
            "count": missing_pr,
            "detail": (
                f"purchase+redemption 双覆盖 {both}/{total_classes}，"
                f"缺 {missing_pr} 个份额"),
            "why_it_matters": "费率缺失时成本对照与回测 fail-closed 或显示 N/A",
            "next_action": "按官方公告/费率页补录 fund_fee_rules 并按需补生效日；不填 0",
            "can_auto_fix": False,
            "evidence_required": True,
        })
    sales = int(fee.get("sales_service_classes") or 0)
    missing_ss = max(total_classes - sales, 0)
    if missing_ss > 0:
        add({
            "item_id": "fee:sales_service_coverage",
            "priority": "P2",
            "category": "fee_coverage",
            "title": "销售服务费覆盖不足",
            "count": missing_ss,
            "detail": (
                f"sales_service 覆盖 {sales}/{total_classes}，"
                f"缺 {missing_ss} 个份额"),
            "why_it_matters": "C 类份额销售服务费口径不完整会影响持有成本对照",
            "next_action": "按官方费率页/公告补录销售服务费；不填 0",
            "can_auto_fix": False,
            "evidence_required": True,
        })

    groups = listing.get("groups") or []
    rel_counts = {"blocked": 0, "low": 0, "medium": 0, "high": 0}
    low_examples: list[dict[str, Any]] = []
    for g in groups:
        lvl = str(g.get("reliability_level") or "blocked")
        rel_counts[lvl] = rel_counts.get(lvl, 0) + 1
        if lvl in ("blocked", "low"):
            low_examples.append({
                "peer_key": g.get("peer_key"),
                "reliability_level": lvl,
                "member_count": g.get("member_count"),
                "valid_for_batch_decision": g.get("valid_for_batch_decision"),
                "reasons": (g.get("reliability_reasons") or [])[:3],
            })
    low_examples.sort(key=lambda x: (
        x["reliability_level"] != "blocked", str(x["peer_key"] or "")))
    blocked_low = rel_counts["blocked"] + rel_counts["low"]
    if blocked_low > 0:
        add({
            "item_id": "peer:reliability_blocked_low",
            "priority": "P1" if rel_counts["blocked"] > 0 else "P2",
            "category": "peer_group_reliability",
            "title": "同类组可靠性为 blocked/low",
            "count": blocked_low,
            "detail": (
                f"同类组 {len(groups)} 组：blocked={rel_counts['blocked']} / "
                f"low={rel_counts['low']} / medium={rel_counts['medium']} / "
                f"high={rel_counts['high']}"),
            "examples": low_examples[:5],
            "why_it_matters": "影响同类组批量判断与组内对照的可验证性",
            "next_action": (
                "补全基金基准映射/指数族或来源证据并等待成员扩展；"
                "禁止通过改数据抬升等级"),
            "can_auto_fix": False,
            "evidence_required": True,
        })
    if len(groups) > 0 and rel_counts["high"] == 0:
        add({
            "item_id": "peer:no_high_reliability_group",
            "priority": "P2",
            "category": "peer_group_reliability",
            "title": "尚无 high 可靠性同类组",
            "count": rel_counts["medium"],
            "detail": (
                f"当前 {len(groups)} 组中 high=0；medium={rel_counts['medium']} "
                f"组仅适合描述性对照"),
            "why_it_matters": "高可靠性同类组是第二阶段判断质量验证的样本基础",
            "next_action": (
                "补齐基准信息与成员数量后重新审计；不通过修改数据抬升可靠性"),
            "can_auto_fix": False,
            "evidence_required": True,
        })

    latest_nav = summary.get("latest_nav_date")
    lag_days: int | None = None
    if isinstance(latest_nav, str):
        try:
            lag_days = max(
                (date.fromisoformat(as_of) - date.fromisoformat(latest_nav)).days,
                0)
        except ValueError:
            lag_days = None
    if lag_days is None:
        add({
            "item_id": "data:nav_freshness_missing",
            "priority": "P1",
            "category": "nav_history",
            "title": "无法确定最新净值日期",
            "count": None,
            "detail": f"latest_nav_date={latest_nav!r}",
            "why_it_matters": "快照日后净值观察无法计算，后续验证不可用",
            "next_action": "检查净值数据源与库内 nav_date；不得伪造净值",
            "can_auto_fix": False,
            "evidence_required": True,
        })
    elif lag_days > NAV_FRESHNESS_MAX_LAG_DAYS:
        add({
            "item_id": "data:nav_freshness",
            "priority": "P1",
            "category": "nav_history",
            "title": "正式库最新净值日期滞后",
            "count": lag_days,
            "detail": (
                f"最新净值 {latest_nav}，距 as_of_date {as_of} 滞后 {lag_days} 天"),
            "why_it_matters": (
                "快照日后净值观察无法积累，历史判断后续验证保持 "
                "insufficient_horizon"),
            "next_action": (
                "待官方净值更新且获得明确授权后增量同步；不伪造净值、不手工填值"),
            "can_auto_fix": False,
            "evidence_required": True,
        })

    if snap_summary is not None:
        insuff = int(snap_summary.get("insufficient_history_series_count") or 0)
        series_n = int(snap_summary.get("series_count") or 0)
        if series_n == 0:
            add({
                "item_id": "history:no_snapshots",
                "priority": "P3",
                "category": "decision_history",
                "title": "尚无历史判断快照",
                "count": 0,
                "detail": "历史判断快照目录为空",
                "why_it_matters": "没有快照就无法评估判断稳定性与后续净值表现",
                "next_action": (
                    "按日手动运行 scripts/archive_daily_decision_snapshots.py；"
                    "不能事后补造历史判断"),
                "can_auto_fix": False,
                "evidence_required": False,
            })
        elif insuff > 0:
            add({
                "item_id": "history:insufficient_series",
                "priority": "P2",
                "category": "decision_history",
                "title": "历史判断快照跨日样本不足",
                "count": insuff,
                "detail": (
                    f"快照 {snap_summary.get('snapshot_count', 0)} 份，"
                    f"序列 {series_n} 个，历史不足序列 {insuff} 个"),
                "why_it_matters": "同一判断对象少于 2 个快照日，无法形成稳定性结论",
                "next_action": (
                    "按日向前手动归档积累跨日样本；禁止补造历史快照（避免前视偏差）"),
                "can_auto_fix": False,
                "evidence_required": False,
            })

    dq = audit.get("data_quality") or {}
    non_ok = dq.get("non_ok_count")
    if isinstance(non_ok, int) and non_ok > 0:
        add({
            "item_id": "data:quality_non_ok",
            "priority": "P2",
            "category": "data_quality",
            "title": "基金数据质量存在非 ok 记录",
            "count": non_ok,
            "detail": f"status_counts={dq.get('status_counts')}",
            "why_it_matters": "数据质量异常可能限制判断置信度与回测可用性",
            "next_action": "核对质量记录原因；不直接改写质量状态或伪造数据",
            "can_auto_fix": False,
            "evidence_required": True,
        })

    items.sort(key=lambda x: (
        _PRIORITY_ORDER.get(str(x.get("priority")), 9),
        str(x.get("category")), str(x.get("item_id"))))
    priority_counts = {
        p: sum(1 for x in items if x.get("priority") == p)
        for p in ("P1", "P2", "P3")
    }
    return {
        "phase": PHASE,
        "status": "ok",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "as_of_date": as_of,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "notice": COMPLETENESS_NOTE,
        "gates": gate_module.report_gate_dict(),
        "audit_summary": summary,
        "peer_reliability_summary": {
            "group_count": len(groups),
            "reliability_counts": rel_counts,
            "valid_for_batch_decision_count": sum(
                1 for g in groups if g.get("valid_for_batch_decision") is True),
            "blocked_low_examples": low_examples[:5],
        },
        "snapshot_stability_summary": snap_summary,
        "item_count": len(items),
        "priority_counts": priority_counts,
        "next_priority_ids": [
            x["item_id"] for x in items if x.get("priority") == "P1"][:5],
        "items": items,
        "limitations": [
            "优先级仅基于只读数据覆盖审计、同类组可靠性与快照稳定性，不构成正式投资建议或收益预测",
            "所有缺口保持显式，不自动写入正式库、不伪造数据、不填 0",
            "数据补录必须来源可追溯并有明确授权；本模块只输出只读优先级",
            "as_of_date 与净值滞后天数仅用于提示数据新鲜度",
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


def render_completeness_priorities_markdown(payload: Mapping[str, Any]) -> str:
    """渲染数据完整性优先级 Markdown（只读，研究沙盒标识 fail-closed）。"""
    if not isinstance(payload, Mapping):
        raise WorkbenchDataError("payload 必须是 Mapping")
    if payload.get("research_only") is not True \
            or payload.get("is_formal_advice") is not False:
        raise WorkbenchDataError("优先级审计研究沙盒标识非法")
    items = payload.get("items")
    if not isinstance(items, list):
        raise WorkbenchDataError("优先级审计缺少 items")
    pc = payload.get("priority_counts") or {}
    lines: list[str] = [
        "# 数据完整性与验证样本优先级（研究沙盒，只读）",
        "",
        f"> {payload.get('notice') or COMPLETENESS_NOTE}",
        "",
        f"- as_of_date: {_fmt(payload.get('as_of_date'))}",
        f"- 项目总数：{_fmt(payload.get('item_count'))}；"
        f"P1={_fmt(pc.get('P1'))}、P2={_fmt(pc.get('P2'))}、P3={_fmt(pc.get('P3'))}",
        "",
    ]
    for p in ("P1", "P2", "P3"):
        subset = [x for x in items if isinstance(x, Mapping)
                  and x.get("priority") == p]
        if not subset:
            continue
        lines.extend([f"## {p}", "",
                      "| 项目 | 类别 | 数量 | 说明 | 下一步 |",
                      "| --- | --- | --- | --- | --- |"])
        for x in subset:
            lines.append(
                f"| {_cell(x.get('item_id'))} | {_cell(x.get('category'))} | "
                f"{_cell(_fmt(x.get('count')))} | "
                f"{_cell(x.get('detail'))} | {_cell(x.get('next_action'))} |")
        lines.append("")
    lines.extend(["## 限制", ""])
    for item in payload.get("limitations") or []:
        lines.append(f"- {_fmt(item)}")
    lines.append("")
    return "\n".join(lines)
