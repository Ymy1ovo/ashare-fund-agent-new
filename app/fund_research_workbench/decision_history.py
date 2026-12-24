"""阶段 3B-44：研究判断历史留档、读取与变化对比（文件只追加，不写数据库）。

- 快照文件存放在独立目录（默认 reports/decision_snapshots），只追加不覆盖；
- 列表/读取/对比仅读文件，不写数据库、不修改快照；
- 对比重点检查判断档位/置信度/风险限制/缺失指标变化，变化显式标出，
  不做预测、不做排名、不依赖持仓。
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any, Mapping

from app import gates as gate_module
from app.fund_research_workbench.data_access_ro import WorkbenchDataError

PHASE = "3B-44"
RESEARCH_ONLY = True
IS_FORMAL_ADVICE = False
SNAPSHOT_PREFIX = "decision_snapshot_"
SCHEMA_VERSION = 1
SNAPSHOT_TYPES = ("single", "batch", "peer_group")
SNAPSHOT_NOTE = (
    "研究沙盒研究判断历史留档：只追加不覆盖；对比只展示判断/证据变化，"
    "不构成正式投资建议或交易指令；不依赖用户持仓。"
)
_ID_RE = re.compile(
    r"^decision_snapshot_(\d{4}-\d{2}-\d{2})_(single|batch|peer_group)_([0-9a-f]{12})$")


def _validate_date(value: Any, label: str = "snapshot_date") -> str:
    if not isinstance(value, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise WorkbenchDataError(f"{label} 非法: {value!r}")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise WorkbenchDataError(f"{label} 非法: {value!r}") from exc


def validate_snapshot_id(snapshot_id: Any) -> str:
    if not isinstance(snapshot_id, str) or not _ID_RE.match(snapshot_id):
        raise WorkbenchDataError(f"历史判断快照 ID 非法: {snapshot_id!r}")
    return snapshot_id


def _gates() -> dict[str, Any]:
    return gate_module.report_gate_dict()


def make_snapshot_payload(
    doc: Mapping[str, Any], snapshot_type: str, snapshot_date: Any,
) -> dict[str, Any]:
    """把单基金/批量/整组判断结果封装为可归档快照 payload。"""
    day = _validate_date(snapshot_date)
    if snapshot_type not in SNAPSHOT_TYPES:
        raise WorkbenchDataError(f"snapshot_type 非法: {snapshot_type!r}")
    if not isinstance(doc, Mapping):
        raise WorkbenchDataError("decision doc 必须是 Mapping")
    if doc.get("research_only") is not True or doc.get("is_formal_advice") is not False:
        raise WorkbenchDataError("decision doc 研究沙盒标识非法")
    expected_status = "found" if snapshot_type == "single" else "ok"
    if doc.get("status") != expected_status:
        raise WorkbenchDataError(
            f"decision doc 状态为 {doc.get('status')!r}，"
            f"无法归档（需 {expected_status}）")
    if snapshot_type == "single":
        basic = doc.get("basic_info") or {}
        key = str(basic.get("share_code") or basic.get("fund_code")
                  or doc.get("query") or "").strip()
    elif snapshot_type == "batch":
        funds = doc.get("funds") or []
        codes = sorted(
            str(f.get("requested_code") or f.get("share_code") or "")
            for f in funds if (f.get("requested_code") or f.get("share_code")))
        key = ",".join(codes)
    else:
        key = str(doc.get("peer_key") or "").strip()
    if not key:
        raise WorkbenchDataError("无法确定历史判断快照 key")
    digest = hashlib.sha256(
        f"{snapshot_type}|{key}".encode("utf-8")).hexdigest()[:12]
    snapshot_id = f"{SNAPSHOT_PREFIX}{day}_{snapshot_type}_{digest}"
    return {
        "phase": PHASE,
        "schema_version": SCHEMA_VERSION,
        "snapshot_id": snapshot_id,
        "snapshot_date": day,
        "snapshot_type": snapshot_type,
        "snapshot_key": key,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "notice": SNAPSHOT_NOTE,
        "gates": _gates(),
        "decision_summary": dict(doc),
    }


def _validate_snapshot_payload(
    payload: Any, expected_id: str | None = None,
) -> dict[str, Any]:
    if not isinstance(payload, Mapping):
        raise WorkbenchDataError("历史判断快照顶层必须是对象")
    if payload.get("schema_version") != SCHEMA_VERSION:
        raise WorkbenchDataError("历史判断快照 schema_version 非法")
    sid = validate_snapshot_id(payload.get("snapshot_id"))
    if expected_id is not None and sid != expected_id:
        raise WorkbenchDataError(
            f"快照 ID 与文件名不一致: {sid} != {expected_id}")
    day = _validate_date(payload.get("snapshot_date"))
    if sid.split("_")[2] != day:
        raise WorkbenchDataError("快照 ID 日期与 snapshot_date 不一致")
    typ = payload.get("snapshot_type")
    if typ not in SNAPSHOT_TYPES:
        raise WorkbenchDataError(f"snapshot_type 非法: {typ!r}")
    if not isinstance(payload.get("snapshot_key"), str) or not payload["snapshot_key"].strip():
        raise WorkbenchDataError("snapshot_key 缺失")
    if payload.get("research_only") is not True or payload.get("is_formal_advice") is not False:
        raise WorkbenchDataError("历史判断快照研究沙盒标识非法")
    gates = payload.get("gates")
    if not isinstance(gates, Mapping) or any(
            not isinstance(gates.get(k), bool) for k in gate_module.GATE_KEYS):
        raise WorkbenchDataError("历史判断快照门禁字段缺失或非布尔")
    doc = payload.get("decision_summary")
    if not isinstance(doc, Mapping):
        raise WorkbenchDataError("历史判断快照缺少 decision_summary")
    expected_status = "found" if typ == "single" else "ok"
    if doc.get("status") != expected_status:
        raise WorkbenchDataError(
            f"decision_summary 状态非法: {doc.get('status')!r}")
    return dict(payload)


def archive_decision_snapshot(
    doc: Mapping[str, Any], history_dir: Path | str,
    snapshot_type: str, snapshot_date: Any,
) -> dict[str, Any]:
    """归档一份判断快照（JSON 只追加，拒绝覆盖）。"""
    if not isinstance(history_dir, (str, Path)) or not str(history_dir).strip():
        raise WorkbenchDataError(f"history_dir 非法: {history_dir!r}")
    payload = make_snapshot_payload(doc, snapshot_type, snapshot_date)
    out = Path(history_dir)
    if out.exists() and not out.is_dir():
        raise WorkbenchDataError(f"history_dir 不是目录: {out}")
    path = out / f"{payload['snapshot_id']}.json"
    if path.exists():
        raise FileExistsError(f"拒绝覆盖既有历史判断快照: {path.name}")
    out.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8")
    return {"snapshot_id": payload["snapshot_id"], "path": path, "snapshot": payload}


def _summary_entry(payload: dict[str, Any]) -> dict[str, Any]:
    doc = payload.get("decision_summary") or {}
    typ = payload.get("snapshot_type")
    entry: dict[str, Any] = {
        "snapshot_id": payload.get("snapshot_id"),
        "snapshot_date": payload.get("snapshot_date"),
        "snapshot_type": typ,
        "snapshot_key": payload.get("snapshot_key"),
        "created_at": payload.get("created_at"),
        "research_only": payload.get("research_only"),
        "is_formal_advice": payload.get("is_formal_advice"),
        "decision_status": doc.get("status"),
    }
    if typ == "single":
        dec = doc.get("decision") or {}
        basic = doc.get("basic_info") or {}
        entry["summary"] = {
            "fund_name": basic.get("fund_name"),
            "share_code": basic.get("share_code"),
            "posture": dec.get("posture"),
            "posture_label": dec.get("posture_label"),
            "confidence": dec.get("confidence"),
        }
    else:
        entry["summary"] = {
            "peer_key": doc.get("peer_key"),
            "count": doc.get("count"),
            "posture_counts": doc.get("posture_counts"),
        }
    return entry


def list_decision_snapshots(
    history_dir: Path | str, *, allow_missing: bool = False,
) -> list[dict[str, Any]]:
    """只读扫描历史判断快照目录，按日期倒序返回条目；损坏项标 valid=False。"""
    if not isinstance(history_dir, (str, Path)) or not str(history_dir).strip():
        raise WorkbenchDataError(f"history_dir 非法: {history_dir!r}")
    root = Path(history_dir)
    if not root.exists():
        if allow_missing:
            return []
        raise WorkbenchDataError(f"历史判断快照目录不存在: {root}")
    if not root.is_dir():
        raise WorkbenchDataError(f"history_dir 不是目录: {root}")
    entries: list[dict[str, Any]] = []
    for p in sorted(root.iterdir()):
        if not p.is_file() or not p.name.startswith(SNAPSHOT_PREFIX):
            continue
        if p.suffix != ".json" or not _ID_RE.match(p.stem):
            raise WorkbenchDataError(
                f"历史判断快照文件名非法: {p.name}（fail-closed）")
        try:
            payload = json.loads(p.read_text(encoding="utf-8"))
            payload = _validate_snapshot_payload(payload, expected_id=p.stem)
        except Exception as exc:
            entries.append({
                "snapshot_id": p.stem,
                "snapshot_date": None,
                "snapshot_type": None,
                "snapshot_key": None,
                "created_at": None,
                "valid": False,
                "error": str(exc),
                "research_only": None,
                "is_formal_advice": None,
                "decision_status": None,
                "summary": None,
            })
            continue
        entry = _summary_entry(payload)
        entry["valid"] = True
        entry["error"] = None
        entries.append(entry)
    entries.sort(
        key=lambda e: (str(e.get("snapshot_date") or ""), str(e.get("snapshot_id") or "")),
        reverse=True)
    return entries


def load_decision_snapshot(history_dir: Path | str,
                           snapshot_id: Any) -> dict[str, Any]:
    """只读加载指定历史判断快照；非法 ID/缺失/损坏 fail-closed。"""
    sid = validate_snapshot_id(snapshot_id)
    root = Path(history_dir)
    path = root / f"{sid}.json"
    if not path.is_file():
        raise WorkbenchDataError(f"历史判断快照不存在: {sid}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise WorkbenchDataError(f"历史判断快照 JSON 读取失败: {sid}: {exc}") from exc
    return _validate_snapshot_payload(payload, expected_id=sid)


def snapshot_file_exists(history_dir: Path | str, snapshot_id: Any) -> bool:
    try:
        sid = validate_snapshot_id(snapshot_id)
    except WorkbenchDataError:
        return False
    return (Path(history_dir) / f"{sid}.json").is_file()


def _entity_record(dec: Mapping[str, Any], basic: Mapping[str, Any]) -> dict[str, Any]:
    flags = dec.get("risk_flags") or []
    flag_map: dict[str, dict[str, Any]] = {}
    for rf in flags:
        code = rf.get("code")
        if code:
            flag_map[str(code)] = {
                "severity": rf.get("severity"),
                "message": rf.get("message"),
            }
    missing = basic.get("missing_core_indicators")
    return {
        "fund_name": basic.get("fund_name"),
        "share_code": basic.get("share_code"),
        "posture": dec.get("posture"),
        "posture_label": dec.get("posture_label"),
        "confidence": dec.get("confidence"),
        "flags": flag_map,
        "missing_core_indicators": sorted(set(missing or [])),
        "key_reasons": list(dec.get("key_reasons") or []),
    }


def entities_from_snapshot(payload: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    doc = payload.get("decision_summary") or {}
    typ = payload.get("snapshot_type")
    out: dict[str, dict[str, Any]] = {}
    if typ == "single":
        basic = dict(doc.get("basic_info") or {})
        gaps = doc.get("data_gaps") or {}
        if not basic.get("missing_core_indicators"):
            basic["missing_core_indicators"] = (
                gaps.get("missing_core_indicators") or [])
        dec = doc.get("decision") or {}
        key = str(basic.get("share_code") or basic.get("fund_code")
                  or doc.get("query") or "single")
        out[key] = _entity_record(dec, basic)
        return out
    for f in doc.get("funds") or []:
        key = str(f.get("requested_code") or f.get("share_code") or f.get("fund_code"))
        dec = f.get("decision") or {}
        basic = {
            "fund_name": f.get("fund_name"),
            "share_code": f.get("share_code"),
            "missing_core_indicators": f.get("missing_core_indicators") or [],
        }
        out[key] = _entity_record(dec, basic)
    return out


def compare_decision_snapshots(
    history_dir: Path | str, left_id: Any, right_id: Any,
) -> dict[str, Any]:
    """只读对比两份历史判断快照的档位/置信度/风险标记/缺失指标变化。"""
    left = load_decision_snapshot(history_dir, left_id)
    right = load_decision_snapshot(history_dir, right_id)
    base = {
        "phase": PHASE,
        "left": {
            "snapshot_id": left.get("snapshot_id"),
            "snapshot_date": left.get("snapshot_date"),
            "snapshot_type": left.get("snapshot_type"),
            "snapshot_key": left.get("snapshot_key"),
        },
        "right": {
            "snapshot_id": right.get("snapshot_id"),
            "snapshot_date": right.get("snapshot_date"),
            "snapshot_type": right.get("snapshot_type"),
            "snapshot_key": right.get("snapshot_key"),
        },
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
        "notice": SNAPSHOT_NOTE,
        "gates": _gates(),
    }
    if left["snapshot_id"] == right["snapshot_id"]:
        return {**base, "status": "invalid_request",
                "reason": "对比快照不能相同", "entities": [], "summary": None}
    if left["snapshot_type"] != right["snapshot_type"]:
        return {**base, "status": "not_comparable",
                "reason": "快照类型不同（single/batch/peer_group），不可直接对比",
                "entities": [], "summary": None}
    ea = entities_from_snapshot(left)
    eb = entities_from_snapshot(right)
    keys = sorted(set(ea) | set(eb))
    changes: list[dict[str, Any]] = []
    stable = posture_changed = confidence_changed = evidence_changed = 0
    added = removed = 0
    for key in keys:
        if key not in ea:
            added += 1
            changes.append({
                "entity_key": key, "change": "added",
                "posture_after": eb[key].get("posture"),
                "confidence_after": eb[key].get("confidence"),
                "stable": False, "explanation_required": False,
            })
            continue
        if key not in eb:
            removed += 1
            changes.append({
                "entity_key": key, "change": "removed",
                "posture_before": ea[key].get("posture"),
                "confidence_before": ea[key].get("confidence"),
                "stable": False, "explanation_required": False,
            })
            continue
        a, b = ea[key], eb[key]
        fa, fb = a.get("flags") or {}, b.get("flags") or {}
        flags_added = [
            {"code": c, **(fb[c] or {})} for c in sorted(set(fb) - set(fa))]
        flags_removed = [
            {"code": c, **(fa[c] or {})} for c in sorted(set(fa) - set(fb))]
        miss_a = set(a.get("missing_core_indicators") or [])
        miss_b = set(b.get("missing_core_indicators") or [])
        missing_added = sorted(miss_b - miss_a)
        missing_removed = sorted(miss_a - miss_b)
        p_changed = a.get("posture") != b.get("posture")
        c_changed = a.get("confidence") != b.get("confidence")
        e_changed = bool(flags_added or flags_removed or missing_added or missing_removed)
        reasons_changed = (a.get("key_reasons") or []) != (b.get("key_reasons") or [])
        ent_stable = not (p_changed or c_changed or e_changed)
        if ent_stable:
            stable += 1
        if p_changed:
            posture_changed += 1
        if c_changed:
            confidence_changed += 1
        if e_changed:
            evidence_changed += 1
        changes.append({
            "entity_key": key,
            "change": "compared",
            "fund_name": b.get("fund_name") or a.get("fund_name"),
            "share_code": b.get("share_code") or a.get("share_code"),
            "posture_before": a.get("posture"),
            "posture_after": b.get("posture"),
            "posture_changed": p_changed,
            "confidence_before": a.get("confidence"),
            "confidence_after": b.get("confidence"),
            "confidence_changed": c_changed,
            "flags_added": flags_added,
            "flags_removed": flags_removed,
            "missing_added": missing_added,
            "missing_removed": missing_removed,
            "reasons_changed": reasons_changed,
            "evidence_changed": e_changed,
            "stable": ent_stable,
            "explanation_required": bool(p_changed or c_changed),
        })
    overall = "stable" if (stable == len(keys) and added == 0 and removed == 0) else "changed"
    summary = {
        "entity_count": len(keys),
        "stable_count": stable,
        "posture_changed_count": posture_changed,
        "confidence_changed_count": confidence_changed,
        "evidence_changed_count": evidence_changed,
        "added_count": added,
        "removed_count": removed,
        "overall_stability": overall,
        "explanation_required": bool(
            posture_changed or confidence_changed or added or removed),
    }
    return {**base, "status": "ok", "reason": None,
            "entities": changes, "summary": summary}
