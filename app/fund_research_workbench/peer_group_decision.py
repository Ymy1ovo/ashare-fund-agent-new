"""阶段 3B-41：同类组发现与整组研究判断（只读，不排名，不依赖持仓）。

- 只读展示可验证 peer_key 同类组及成员数量，不按收益/评分排序；
- 按 peer_key 自动选择同组成员（每个基金取主份额，按 fund_code 升序），
  复用 3B-39 批量研究判断摘要，不依赖用户手动提供代码；
- 跨组/unknown/成员不足 2 只/超过单次上限均 fail-closed，不写数据库、不填 0。
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from app import gates as gate_module
from app.fund_research_workbench.batch_decision import (
    MAX_BATCH_CODES, POSTURE_ORDER, build_batch_decision_summary,
)
from app.fund_research_workbench.data_access_ro import (
    load_universe_ro, ro_session,
)

PHASE = "3B-41"
RESEARCH_ONLY = True
IS_FORMAL_ADVICE = False
PEER_GROUP_NOTE = (
    "研究沙盒同类组发现与整组研究判断：只读展示可验证同类组及成员，"
    "按 fund_code 升序生成批量判断摘要；不按收益/评分排序，不生成正式排名，"
    "不构成任何正式投资建议或交易指令；不依赖用户持仓。"
)


def _valid_peer_key(peer_key: Any) -> bool:
    if not isinstance(peer_key, str) or not peer_key.strip():
        return False
    key = peer_key.strip()
    if key.startswith("unknown") or key.endswith("|unknown"):
        return False
    return True


def _members_from_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_fund: dict[int, list[dict[str, Any]]] = {}
    for r in rows:
        by_fund.setdefault(int(r["fund_id"]), []).append(r)
    members: list[dict[str, Any]] = []
    for fund_id in sorted(
            by_fund,
            key=lambda fid: min(str(x.get("fund_code") or "") for x in by_fund[fid])):
        shares = sorted(
            by_fund[fund_id],
            key=lambda x: (not bool(x.get("is_primary")), str(x.get("share_code") or "")))
        rep = shares[0]
        members.append({
            "fund_id": fund_id,
            "fund_code": rep.get("fund_code"),
            "fund_name": rep.get("fund_name"),
            "share_code": rep.get("share_code"),
            "share_name": rep.get("share_name"),
            "share_count": len(shares),
        })
    return members


def _group_reliability(
    peer_key: str, rows: list[dict[str, Any]], meta: dict[str, Any],
) -> tuple[str, list[str]]:
    pg = ((rows[0] if rows else {}).get("peer_group") or {})
    reasons: list[str] = []
    key_ok = _valid_peer_key(peer_key)
    if not key_ok:
        reasons.append("peer_key 缺失或基准/指数族为 unknown")
    verifiable = pg.get("verifiable_group")
    if verifiable is False:
        reasons.append("verifiable_group=False")
    src = pg.get("grouping_source")
    conf = pg.get("grouping_confidence") or pg.get("benchmark_confidence")
    n = int(meta.get("member_count") or 0)
    if src in (None, "", "unknown"):
        reasons.append(f"分组来源未知（{src!r}）")
    if conf in (None, "", "none", "low"):
        reasons.append(f"分组/基准置信度不足（{conf!r}）")
    if n < 2:
        reasons.append(f"成员仅 {n} 只")
    if not key_ok or verifiable is False:
        return "blocked", reasons
    if src in (None, "", "unknown") or conf in (None, "", "none", "low") or n < 2:
        return "low", reasons
    if (conf == "high" and n >= 5
            and src in ("benchmark", "tracking_index", "product_type")):
        return "high", reasons
    if conf != "high":
        reasons.append(f"分组/基准置信度 {conf!r} 未达 high")
    if n < 5:
        reasons.append(f"成员数 {n} < 5，仅适合描述性对照")
    if src not in ("benchmark", "tracking_index", "product_type"):
        reasons.append(f"分组来源 {src!r} 非跟踪指数/基准")
    return "medium", reasons


def _group_meta(peer_key: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    head = rows[0] if rows else {}
    pg = head.get("peer_group") or {}
    members = _members_from_rows(rows)
    meta = {
        "peer_key": peer_key,
        "member_count": len(members),
        "share_count": len(rows),
        "product_class": head.get("product_class"),
        "investment_subtype": head.get("investment_subtype"),
        "grouping_source": pg.get("grouping_source"),
        "grouping_confidence": pg.get("grouping_confidence"),
        "grouping_note": pg.get("grouping_note"),
        "benchmark_confidence": pg.get("benchmark_confidence"),
        "verifiable_group": pg.get("verifiable_group"),
        "index_scope": pg.get("index_scope"),
        "benchmark_family": pg.get("benchmark_family"),
        "members": members,
    }
    level, reasons = _group_reliability(peer_key, rows, meta)
    meta["reliability_level"] = level
    meta["reliability_reasons"] = reasons
    return meta


def list_peer_groups(db_path: Path | str) -> dict[str, Any]:
    """只读列出研究池中的同类组（按 peer_key 字典序，不按收益/评分排序）。"""
    path = Path(db_path)
    with ro_session(path) as conn:
        entries = load_universe_ro(conn)
    grouped: dict[str, list[dict[str, Any]]] = {}
    for e in entries:
        pk = (e.get("peer_group") or {}).get("peer_key")
        key = str(pk) if pk is not None else "unknown"
        grouped.setdefault(key, []).append(e)
    groups: list[dict[str, Any]] = []
    for peer_key in sorted(grouped):
        rows = grouped[peer_key]
        meta = _group_meta(peer_key, rows)
        valid_key = _valid_peer_key(peer_key)
        n = meta["member_count"]
        if not valid_key:
            valid_batch = False
            reason = "同类组键缺失或基准/指数族未知，不可验证"
        elif n < 2:
            valid_batch = False
            reason = "同类组不足 2 只基金，无法生成批量摘要"
        elif n > MAX_BATCH_CODES:
            valid_batch = False
            reason = f"同类组成员 {n} 只，超过单次批量上限 {MAX_BATCH_CODES} 只"
        else:
            valid_batch = True
            reason = None
        groups.append({
            **meta,
            "valid_peer_key": valid_key,
            "valid_for_batch_decision": valid_batch,
            "batch_block_reason": reason,
        })
    return {
        "phase": PHASE,
        "status": "ok",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "notice": PEER_GROUP_NOTE,
        "gates": gate_module.report_gate_dict(),
        "ranking_generated": False,
        "ordering_note": "同类组按 peer_key 字典序展示，成员按 fund_code 升序展示；不按收益/评分排序",
        "group_count": len(groups),
        "groups": groups,
    }


def _blocked(peer_key: Any, status: str, reason: str,
             meta: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "phase": PHASE,
        "query": {"peer_key": peer_key, "codes": []},
        "status": status,
        "reason": reason,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "notice": PEER_GROUP_NOTE,
        "gates": gate_module.report_gate_dict(),
        "peer_key": peer_key,
        "same_peer_group": None,
        "ranking_generated": False,
        "count": (meta or {}).get("member_count", 0),
        "posture_counts": {k: 0 for k in POSTURE_ORDER},
        "posture_groups": {k: [] for k in POSTURE_ORDER},
        "funds": [],
        "group_summary": {
            "shared_flags": [], "frequent_flags": [],
            "missing_core_counts": [], "next_checks": [],
        },
        "group_meta": meta,
        "limitations": [
            "只允许同一可验证 peer_key 同类组",
            "不按收益/评分排序，不生成正式排名或申赎指令",
            "不依赖用户持仓，不写数据库，不填 0",
        ],
    }


def build_peer_group_decision(db_path: Path | str,
                              peer_key: Any) -> dict[str, Any]:
    """按 peer_key 自动选组成员并生成整组批量研究判断摘要（只读）。"""
    if not isinstance(peer_key, str) or not peer_key.strip():
        return _blocked(peer_key, "invalid_request", "peer_key 不能为空")
    key = peer_key.strip()
    path = Path(db_path)
    with ro_session(path) as conn:
        entries = load_universe_ro(conn)
    rows = [
        e for e in entries
        if str((e.get("peer_group") or {}).get("peer_key") or "") == key
    ]
    if not rows:
        return _blocked(peer_key, "not_found", f"同类组不存在: {key}")
    meta = _group_meta(key, rows)
    if not _valid_peer_key(key):
        return _blocked(
            peer_key, "not_comparable",
            "该同类组基准/指数族未知或不可验证，拒绝生成整组判断", meta)
    if meta["member_count"] < 2:
        return _blocked(
            peer_key, "invalid_request",
            "该同类组不足 2 只基金，无法生成批量判断摘要", meta)
    if meta["member_count"] > MAX_BATCH_CODES:
        return _blocked(
            peer_key, "invalid_request",
            f"同类组成员 {meta['member_count']} 只，超过单次批量上限 {MAX_BATCH_CODES} 只",
            meta)
    codes = [str(m["share_code"]) for m in meta["members"]]
    batch = build_batch_decision_summary(path, codes)
    if batch.get("status") != "ok":
        out = dict(batch)
        out["phase"] = PHASE
        out["peer_key"] = key
        out["group_meta"] = meta
        out["query"] = {"peer_key": key, "codes": codes}
        out["notice"] = PEER_GROUP_NOTE
        return out
    return {
        **batch,
        "phase": PHASE,
        "query": {"peer_key": key, "codes": codes},
        "notice": PEER_GROUP_NOTE,
        "group_meta": meta,
        "selection_note": "同组成员按 fund_code 升序自动选择主份额，不按收益/评分排序",
    }
