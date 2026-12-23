"""阶段 3B-39：同组多基金批量研究判断摘要（只读，不排名，不依赖持仓）。

在 3B-38 单基金研究判断卡之上，对同一可验证 peer_key 同类组的多个份额
生成批量摘要：按判断档位分组、列出每只基金的理由/限制/缺口/改变条件，
并汇总组内共性限制与下一步核查项。

纪律：
- 只允许同一可验证同类组（peer_key 一致，拒绝跨组/unknown/混合货币）；
- 按输入代码顺序展示，不按收益或评分排序，不生成正式排名或交易指令；
- 不依赖用户持仓，不写数据库，不填 0、不编造数据。
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from app import gates as gate_module
from app.fund_research_workbench.decision_brief import (
    POSTURE_CONDITIONAL, POSTURE_INSUFFICIENT, POSTURE_LABELS,
    POSTURE_RESEARCH_READY, build_decision_brief,
)

PHASE = "3B-39"
RESEARCH_ONLY = True
IS_FORMAL_ADVICE = False
MAX_BATCH_CODES = 10
BATCH_NOTE = (
    "研究沙盒批量研究判断摘要：仅对同一同类组的基金按证据充分性分组，"
    "不按收益或评分排序、不生成正式排名，不构成任何正式投资建议或交易指令；"
    "不依赖用户持仓。"
)

POSTURE_ORDER = (
    POSTURE_RESEARCH_READY,
    POSTURE_CONDITIONAL,
    POSTURE_INSUFFICIENT,
)


def _peer_key_from_basic(basic: dict[str, Any] | None) -> str | None:
    pg = (basic or {}).get("peer_group")
    if isinstance(pg, dict):
        return pg.get("peer_key")
    if isinstance(pg, str):
        return pg
    return None


def _valid_peer_key(peer_key: Any) -> bool:
    if not isinstance(peer_key, str) or not peer_key.strip():
        return False
    key = peer_key.strip()
    if key.startswith("unknown") or key.endswith("|unknown"):
        return False
    return True


def _empty_group_summary() -> dict[str, Any]:
    return {
        "shared_flags": [],
        "frequent_flags": [],
        "missing_core_counts": [],
        "next_checks": [],
    }


def _blocked(status: str, reason: str, *, codes: list[str],
             funds: list[dict[str, Any]] | None = None,
             peer_key: str | None = None, same_peer_group: bool | None = None,
             extra: dict[str, Any] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "phase": PHASE,
        "query": {"codes": codes},
        "status": status,
        "reason": reason,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "notice": BATCH_NOTE,
        "gates": gate_module.report_gate_dict(),
        "peer_key": peer_key,
        "same_peer_group": same_peer_group,
        "ranking_generated": False,
        "count": len(funds or []),
        "posture_counts": {k: 0 for k in POSTURE_ORDER},
        "posture_groups": {k: [] for k in POSTURE_ORDER},
        "funds": funds or [],
        "group_summary": _empty_group_summary(),
        "limitations": [
            "只允许同一可验证 peer_key 同类组；不同组不可横向比较",
            "不按收益或评分排序，不生成正式排名或申赎指令",
            "不依赖用户持仓，不写数据库，不填 0",
        ],
    }
    if extra:
        out.update(extra)
    return out


def _fund_brief_card(code: str, brief: dict[str, Any]) -> dict[str, Any]:
    basic = brief.get("basic_info") or {}
    dec = brief.get("decision") or {}
    dq = brief.get("data_quality") or {}
    dg = brief.get("data_gaps") or {}
    return {
        "requested_code": code,
        "fund_code": basic.get("fund_code"),
        "fund_name": basic.get("fund_name"),
        "share_code": basic.get("share_code"),
        "share_name": basic.get("share_name"),
        "peer_key": _peer_key_from_basic(basic),
        "is_money_fund": basic.get("is_money_fund"),
        "posture": dec.get("posture"),
        "posture_label": dec.get("posture_label"),
        "confidence": dec.get("confidence"),
        "flag_counts": dec.get("flag_counts"),
        "missing_core_indicators": dg.get("missing_core_indicators") or [],
        "data_quality": {
            "overall_level": dq.get("overall_level"),
            "level_meaning": dq.get("level_meaning"),
            "weakest_indicator_level": dq.get("weakest_indicator_level"),
            "coverage": dq.get("coverage"),
        },
        "decision": dec,
    }


def _group_summary(funds: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(funds)
    flag_stats: dict[str, dict[str, Any]] = {}
    missing_stats: dict[str, int] = {}
    next_checks: list[str] = []
    seen_checks: set[str] = set()
    for f in funds:
        dec = f.get("decision") or {}
        for rf in dec.get("risk_flags") or []:
            code = rf.get("code")
            if not code:
                continue
            rec = flag_stats.setdefault(code, {
                "code": code,
                "severity": rf.get("severity"),
                "message": rf.get("message"),
                "fund_count": 0,
            })
            rec["fund_count"] += 1
        for key in f.get("missing_core_indicators") or []:
            missing_stats[key] = missing_stats.get(key, 0) + 1
        for item in dec.get("what_would_change_judgment") or []:
            if item not in seen_checks:
                seen_checks.add(item)
                next_checks.append(item)

    shared = sorted(
        [dict(v) for v in flag_stats.values() if v["fund_count"] == n],
        key=lambda x: x["code"])
    frequent = sorted(
        [dict(v) for v in flag_stats.values() if v["fund_count"] >= 2],
        key=lambda x: (-x["fund_count"], x["code"]))
    missing_core = [
        {"indicator": k, "fund_count": v}
        for k, v in sorted(missing_stats.items(), key=lambda kv: (-kv[1], kv[0]))
    ]
    return {
        "shared_flags": shared,
        "frequent_flags": frequent,
        "missing_core_counts": missing_core,
        "next_checks": next_checks[:8],
    }


def build_batch_decision_summary(
    db_path: Path | str | None, codes: Iterable[str],
) -> dict[str, Any]:
    """生成同组多基金批量研究判断摘要（只读，不依赖持仓）。"""
    raw_list = list(codes) if isinstance(codes, (list, tuple, set)) else None
    codes_list = raw_list if raw_list is not None else []
    if raw_list is None or len(raw_list) < 2:
        return _blocked("invalid_request", "至少选择 2 只基金/份额代码",
                        codes=codes_list)
    if len(raw_list) > MAX_BATCH_CODES:
        return _blocked(
            "invalid_request",
            f"批量摘要单次最多支持 {MAX_BATCH_CODES} 只基金/份额",
            codes=codes_list)
    codes_norm: list[str] = []
    for c in raw_list:
        if not isinstance(c, str) or not c.strip().isdigit() or len(c.strip()) != 6:
            return _blocked(
                "invalid_code",
                f"代码格式非法（要求 6 位数字）：{c!r}", codes=codes_list)
        codes_norm.append(c.strip())
    if len(set(codes_norm)) != len(codes_norm):
        return _blocked("invalid_request", "批量代码重复，请去重后再试",
                        codes=codes_norm)

    briefs: list[dict[str, Any]] = []
    for code in codes_norm:
        brief = build_decision_brief(code, Path(db_path) if db_path is not None else None)
        if brief.get("status") != "found":
            funds = [
                {
                    "requested_code": c,
                    "fund_code": (b.get("basic_info") or {}).get("fund_code"),
                    "fund_name": (b.get("basic_info") or {}).get("fund_name"),
                    "share_code": (b.get("basic_info") or {}).get("share_code"),
                    "peer_key": _peer_key_from_basic(b.get("basic_info")),
                }
                for c, b in zip(codes_norm[:len(briefs)], briefs)
            ]
            funds.append({
                "requested_code": code,
                "status": brief.get("status"),
                "reason": brief.get("reason"),
            })
            status = brief.get("status")
            if status == "invalid_code":
                return _blocked("invalid_code", str(brief.get("reason")),
                                codes=codes_norm, funds=funds)
            return _blocked("not_found", str(brief.get("reason")),
                            codes=codes_norm, funds=funds)
        briefs.append(brief)

    share_codes = [
        (b.get("basic_info") or {}).get("share_code") for b in briefs
    ]
    if len(set(share_codes)) != len(share_codes):
        funds = [
            {
                "requested_code": c,
                "fund_code": (b.get("basic_info") or {}).get("fund_code"),
                "fund_name": (b.get("basic_info") or {}).get("fund_name"),
                "share_code": (b.get("basic_info") or {}).get("share_code"),
                "peer_key": _peer_key_from_basic(b.get("basic_info")),
            }
            for c, b in zip(codes_norm, briefs)
        ]
        return _blocked("invalid_request", "不同请求代码解析到同一份额，请检查后再试",
                        codes=codes_norm, funds=funds, same_peer_group=False)

    peer_keys = [_peer_key_from_basic(b.get("basic_info")) for b in briefs]
    funds_info = [
        {
            "requested_code": c,
            "fund_code": (b.get("basic_info") or {}).get("fund_code"),
            "fund_name": (b.get("basic_info") or {}).get("fund_name"),
            "share_code": (b.get("basic_info") or {}).get("share_code"),
            "peer_key": pk,
        }
        for c, b, pk in zip(codes_norm, briefs, peer_keys)
    ]
    if any(not _valid_peer_key(pk) for pk in peer_keys):
        return _blocked(
            "not_comparable",
            "存在缺失或不可验证的同类组（peer_key），按研究规则拒绝批量比较",
            codes=codes_norm, funds=funds_info, same_peer_group=False)
    if len(set(peer_keys)) != 1:
        return _blocked(
            "not_comparable",
            "所选基金不属于同一同类组（peer_key 不一致），按研究规则不可跨组横向比较",
            codes=codes_norm, funds=funds_info, same_peer_group=False)
    peer_key = peer_keys[0]

    funds_out = [_fund_brief_card(c, b) for c, b in zip(codes_norm, briefs)]
    posture_groups: dict[str, list[dict[str, Any]]] = {
        k: [] for k in POSTURE_ORDER
    }
    for f in funds_out:
        posture = f.get("posture")
        if posture not in posture_groups:
            posture_groups[posture] = []
        posture_groups[posture].append({
            "requested_code": f.get("requested_code"),
            "fund_code": f.get("fund_code"),
            "fund_name": f.get("fund_name"),
            "share_code": f.get("share_code"),
            "share_name": f.get("share_name"),
            "confidence": f.get("confidence"),
        })
    posture_counts = {k: len(posture_groups.get(k, [])) for k in POSTURE_ORDER}

    return {
        "phase": PHASE,
        "query": {"codes": codes_norm},
        "status": "ok",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "notice": BATCH_NOTE,
        "gates": gate_module.report_gate_dict(),
        "peer_key": peer_key,
        "same_peer_group": True,
        "ranking_generated": False,
        "ordering_note": "按输入代码顺序展示，不按收益或评分排序，不生成正式排名",
        "count": len(funds_out),
        "posture_counts": posture_counts,
        "posture_groups": posture_groups,
        "funds": funds_out,
        "group_summary": _group_summary(funds_out),
        "limitations": [
            "仅允许同一可验证 peer_key 同类组，不同组不可横向比较",
            "按输入顺序展示，不按收益、评分或规模排序",
            "判断只基于历史数据完整性与证据等级，不预测未来收益",
            "不依赖用户持仓，不写数据库，不填 0",
        ],
    }


def _fmt_flag_line(flags: list[dict[str, Any]]) -> str:
    if not flags:
        return "无"
    return "；".join(
        f"[{f.get('severity')}] `{f.get('code')}` {f.get('message')}"
        for f in flags)


def render_batch_decision_markdown(doc: dict[str, Any]) -> str:
    """把批量研究判断摘要渲染为 Markdown。"""
    L: list[str] = []
    L.append("# 批量研究判断摘要")
    L.append("")
    L.append(f"> 生成时间 {doc.get('generated_at')}　阶段 {doc.get('phase')}")
    L.append(f"> {doc.get('notice')}")
    L.append("")
    if doc.get("status") != "ok":
        L.append(f"- 状态：`{doc.get('status')}`")
        L.append(f"- 原因：{doc.get('reason')}")
        funds = doc.get("funds") or []
        if funds:
            L.append("")
            L.append("| 请求代码 | 基金 | 份额 | 同类组 | 说明 |")
            L.append("| --- | --- | --- | --- | --- |")
            for f in funds:
                L.append(f"| {f.get('requested_code')} | {f.get('fund_name') or '—'} | "
                         f"{f.get('share_code') or '—'} | {f.get('peer_key') or '—'} | "
                         f"{f.get('reason') or f.get('status') or '—'} |")
        L.append("")
        return "\n".join(L)

    pe = doc.get("peer_key")
    pc = doc.get("posture_counts") or {}
    L.append(f"- 同类组：`{pe}`")
    L.append(f"- 基金数量：{doc.get('count')}")
    L.append(
        f"- 判断分布：可进入常规研究 {pc.get(POSTURE_RESEARCH_READY, 0)} / "
        f"有条件研究 {pc.get(POSTURE_CONDITIONAL, 0)} / "
        f"证据不足 {pc.get(POSTURE_INSUFFICIENT, 0)}")
    L.append(f"- 排序：{doc.get('ordering_note')}")
    L.append("")

    L.append("## 1. 判断分布")
    L.append("")
    L.append("| 判断档位 | 数量 | 基金 |")
    L.append("| --- | --- | --- |")
    for posture in POSTURE_ORDER:
        group = (doc.get("posture_groups") or {}).get(posture) or []
        names = "、".join(
            f"{g.get('requested_code')} {g.get('fund_name') or ''}".strip()
            for g in group) or "—"
        L.append(f"| {POSTURE_LABELS.get(posture, posture)} | {len(group)} | {names} |")
    L.append("")

    L.append("## 2. 批量判断明细")
    L.append("")
    L.append("| 代码 | 基金 | 份额 | 判断 | 置信度 | 高/中/低限制 | 缺失核心指标 |")
    L.append("| --- | --- | --- | --- | --- | --- | --- |")
    for f in doc.get("funds") or []:
        fc = f.get("flag_counts") or {}
        missing = ", ".join(f.get("missing_core_indicators") or []) or "无"
        L.append(
            f"| {f.get('requested_code')} | {f.get('fund_name')} | "
            f"{f.get('share_code')} | {f.get('posture_label')} | "
            f"{f.get('confidence')} | "
            f"{fc.get('high', 0)}/{fc.get('medium', 0)}/{fc.get('low', 0)} | "
            f"{missing} |")
    L.append("")

    L.append("## 3. 每只基金摘要")
    L.append("")
    for idx, f in enumerate(doc.get("funds") or [], 1):
        dec = f.get("decision") or {}
        L.append(f"### 3.{idx} {f.get('requested_code')} "
                 f"{f.get('fund_name')}（{f.get('share_code')}）")
        L.append("")
        L.append(f"- 判断：**{dec.get('posture_label')}**（`{dec.get('posture')}`），"
                 f"置信度 {dec.get('confidence')}")
        L.append(f"- 关键理由：")
        for r in dec.get("key_reasons") or []:
            L.append(f"  - {r}")
        L.append(f"- 风险标记：{_fmt_flag_line(dec.get('risk_flags') or [])}")
        L.append(f"- 缺失核心指标：{', '.join(f.get('missing_core_indicators') or []) or '无'}")
        L.append("- 判断改变条件：")
        for x in dec.get("what_would_change_judgment") or []:
            L.append(f"  - {x}")
        L.append("")

    gs = doc.get("group_summary") or {}
    L.append("## 4. 组内共性限制与下一步核查")
    L.append("")
    shared = gs.get("shared_flags") or []
    if shared:
        for f in shared:
            L.append(f"- 共有风险标记：[{f.get('severity')}] `{f.get('code')}` "
                     f"{f.get('message')}（{f.get('fund_count')}/{doc.get('count')}）")
    else:
        L.append("- 共有风险标记：无")
    frequent = gs.get("frequent_flags") or []
    if frequent:
        L.append("- 高频风险标记：")
        for f in frequent:
            L.append(f"  - [{f.get('severity')}] `{f.get('code')}` "
                     f"{f.get('message')}（{f.get('fund_count')} 只）")
    missing_counts = gs.get("missing_core_counts") or []
    if missing_counts:
        L.append("- 缺失核心指标统计：")
        for m in missing_counts:
            L.append(f"  - `{m.get('indicator')}`：{m.get('fund_count')} 只")
    L.append("- 下一步核查：")
    for x in gs.get("next_checks") or []:
        L.append(f"  - {x}")
    L.append("")

    L.append("## 5. 结论边界")
    L.append("")
    L.append("- 可用于：同类组内按证据充分性分组的研究筛查")
    L.append("- 不可用于：正式排名、收益预测、交易指令或跨组比较")
    for x in doc.get("limitations") or []:
        L.append(f"- {x}")
    L.append("")
    return "\n".join(L)


def batch_decision_to_json(doc: dict[str, Any]) -> str:
    return json.dumps(doc, ensure_ascii=False, indent=2, default=str)
