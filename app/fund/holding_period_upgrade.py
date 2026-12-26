"""W9 持有期结构化规则官方证据升级（CSRC EID 官方招募说明书 PDF，A 级）。

- 仅升级证据字段，不改结构规则（mode/days/rule_kind/basis/closed/open window）；
- 校验官方 PDF 文档元数据、提取文本 SHA256、逐页 quote_flat 存在性；
- 仅允许从 W7 已知旧来源（Eastmoney 转录 / 检索摘要）升级到 CSRC EID 官方 PDF；
  结构不一致/规则缺失/未知来源/已有冲突证据一律 fail-closed；
- 旧证据完整存入 detail.previous_evidence，不丢失历史；
- --apply 先独立备份并校验 SHA256 + integrity + foreign_key_check，再事务更新。
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Any, Mapping

PHASE = "W9"
TARGET_SOURCE = "csrc.eid.official_pdf"
PREVIOUS_SOURCES = (
    "eastmoney.announcement.official_text",
    "internet_search.summary",
)
VALID_MODES = ("none", "lock", "rolling")
VALID_KINDS = ("holding_period", "regular_open")
VALID_LEVELS = ("A", "A-", "B", "C")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_STRUCT_KEYS = (
    "holding_period_mode", "holding_period_days", "rule_kind",
    "holding_period_basis", "closed_period_months",
    "open_window_min_business_days", "open_window_max_business_days",
    "effective_from", "effective_to",
)


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _integrity(path: Path) -> str:
    con = sqlite3.connect("file:" + path.as_posix() + "?mode=ro", uri=True)
    try:
        return str(con.execute("PRAGMA integrity_check").fetchone()[0])
    finally:
        con.close()


def _fk_violations(path: Path) -> int:
    con = sqlite3.connect("file:" + path.as_posix() + "?mode=ro", uri=True)
    try:
        return len(con.execute("PRAGMA foreign_key_check").fetchall())
    finally:
        con.close()


def _flat(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def _valid_date(value: Any) -> bool:
    if not isinstance(value, str) or len(value) != 10:
        return False
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False


def _valid_code(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 6 and value.isdigit()


def _normalize_docs(rule: Mapping[str, Any], idx: int, base_dir: Path | None
                    ) -> tuple[list[str], list[dict[str, Any]]]:
    errors: list[str] = []
    docs = rule.get("documents")
    norm: list[dict[str, Any]] = []
    if not isinstance(docs, list) or not docs:
        return [f"rules[{idx}]: documents 必须是非空列表"], []
    for j, doc in enumerate(docs):
        dp = f"rules[{idx}].documents[{j}]"
        if not isinstance(doc, Mapping):
            errors.append(f"{dp}: 必须是对象")
            continue
        label = str(doc.get("label") or "").strip()
        title = str(doc.get("title") or "").strip()
        if not label:
            errors.append(f"{dp}: label 为空")
        if not title:
            errors.append(f"{dp}: title 为空")
        eid_id = doc.get("eid_instance_id")
        if isinstance(eid_id, bool) or not isinstance(eid_id, int) or eid_id <= 0:
            errors.append(f"{dp}: eid_instance_id 非法")
        url = str(doc.get("source_url") or "").strip()
        if "eid.csrc.gov.cn" not in url or "instanceid=" not in url:
            errors.append(f"{dp}: source_url 非 CSRC EID 链接")
        if isinstance(eid_id, int) and not isinstance(eid_id, bool) \
                and f"instanceid={eid_id}" not in url:
            errors.append(f"{dp}: source_url 与 eid_instance_id 不一致")
        pdf_bytes = doc.get("pdf_bytes")
        if isinstance(pdf_bytes, bool) or not isinstance(pdf_bytes, int) or pdf_bytes <= 0:
            errors.append(f"{dp}: pdf_bytes 非法")
        pages = doc.get("page_count")
        if isinstance(pages, bool) or not isinstance(pages, int) or pages <= 0:
            errors.append(f"{dp}: page_count 非法")
        pdf_sha = str(doc.get("pdf_sha256") or "").strip().lower()
        if not _HEX64.match(pdf_sha):
            errors.append(f"{dp}: pdf_sha256 非法")
        text_file = str(doc.get("text_file") or "").strip()
        text_sha = str(doc.get("text_sha256") or "").strip().lower()
        if not _HEX64.match(text_sha):
            errors.append(f"{dp}: text_sha256 非法")
        quotes_raw = doc.get("quotes")
        if not isinstance(quotes_raw, list) or not quotes_raw:
            errors.append(f"{dp}: quotes 必须是非空列表")
            quotes_raw = []
        text_content = None
        if not text_file:
            errors.append(f"{dp}: text_file 为空")
        elif base_dir is None:
            errors.append(f"{dp}: 缺少证据基准目录")
        else:
            tf_path = (base_dir / text_file).resolve()
            try:
                tf_path.relative_to(base_dir.resolve())
            except ValueError:
                errors.append(f"{dp}: text_file 越界")
            else:
                if not tf_path.is_file():
                    errors.append(f"{dp}: text_file 不存在: {text_file}")
                else:
                    raw_bytes = tf_path.read_bytes()
                    if hashlib.sha256(raw_bytes).hexdigest() != text_sha:
                        errors.append(f"{dp}: text_sha256 与文件不一致")
                    text_content = raw_bytes.decode("utf-8")
        quotes: list[dict[str, Any]] = []
        for k, q in enumerate(quotes_raw):
            qp = f"{dp}.quotes[{k}]"
            if not isinstance(q, Mapping):
                errors.append(f"{qp}: 必须是对象")
                continue
            page_no = q.get("page")
            qf = str(q.get("quote_flat") or "").strip()
            if isinstance(page_no, bool) or not isinstance(page_no, int) or page_no <= 0:
                errors.append(f"{qp}: page 非法")
                valid_page = False
            else:
                valid_page = not isinstance(pages, int) or page_no <= pages
                if not valid_page:
                    errors.append(f"{qp}: page 超出 page_count")
            if not qf:
                errors.append(f"{qp}: quote_flat 为空")
            if valid_page and isinstance(pages, int) and text_content is not None:
                m = re.search(
                    r"=== PAGE " + str(page_no) + r" ===\n?(.*?)(?=\n=== PAGE |\Z)",
                    text_content, re.S)
                section = m.group(1) if m else text_content
                if qf not in _flat(section):
                    errors.append(f"{qp}: quote_flat 未出现在第 {page_no} 页提取文本")
            quotes.append({"page": page_no, "quote_flat": qf})
        norm.append({
            "label": label, "title": title,
            "doc_date": str(doc.get("doc_date") or ""),
            "kind": str(doc.get("kind") or ""),
            "eid_instance_id": eid_id, "source_url": url,
            "pdf_bytes": pdf_bytes, "page_count": pages,
            "pdf_sha256": pdf_sha, "text_file": text_file,
            "text_sha256": text_sha, "quotes": quotes,
        })
    return errors, norm


def validate_holding_upgrade_manifest(manifest: Any, *,
                                      base_dir: Path | str | None = None
                                      ) -> dict[str, Any]:
    errors: list[str] = []
    items: list[dict[str, Any]] = []
    if not isinstance(manifest, Mapping):
        return {"valid": False, "error_count": 1,
                "errors": ["manifest 必须是 JSON 对象"], "items": []}
    if manifest.get("research_only") is not True \
            or manifest.get("is_formal_advice") is not False:
        errors.append("manifest 研究沙盒标识非法（research_only/is_formal_advice）")
    raw_rules = manifest.get("rules")
    if not isinstance(raw_rules, list) or not raw_rules:
        return {"valid": False, "error_count": 1,
                "errors": errors + ["rules 必须是非空列表"], "items": []}
    bdir = Path(base_dir) if base_dir is not None else None
    upgraded_at = str(manifest.get("generated_at") or "")
    seen: set[str] = set()
    for idx, rule in enumerate(raw_rules):
        prefix = f"rules[{idx}]"
        if not isinstance(rule, Mapping):
            errors.append(f"{prefix}: 必须是对象")
            continue
        fund_code = str(rule.get("fund_code") or "").strip()
        if not _valid_code(fund_code):
            errors.append(f"{prefix}: fund_code 非法")
        raw_codes = rule.get("share_class_codes")
        share_codes: list[str] = []
        if not isinstance(raw_codes, list) or not raw_codes:
            errors.append(f"{prefix}: share_class_codes 必须是非空列表")
        else:
            for c in raw_codes:
                s = str(c or "").strip()
                if not _valid_code(s):
                    errors.append(f"{prefix}: share_class_code 非法: {c!r}")
                elif s in seen:
                    errors.append(f"{prefix}: 重复 share_class_code {s}")
                else:
                    seen.add(s)
                    share_codes.append(s)
        kind = str(rule.get("rule_kind") or "").strip()
        mode = str(rule.get("holding_period_mode") or "").strip()
        days = rule.get("holding_period_days")
        if kind not in VALID_KINDS:
            errors.append(f"{prefix}: rule_kind 非法")
        if mode not in VALID_MODES:
            errors.append(f"{prefix}: holding_period_mode 非法")
        if isinstance(days, bool) or not isinstance(days, int) or days < 0:
            errors.append(f"{prefix}: holding_period_days 必须是非负整数")
        elif mode == "none" and days != 0:
            errors.append(f"{prefix}: mode=none 时 days 必须为 0")
        elif mode in ("lock", "rolling") and days <= 0:
            errors.append(f"{prefix}: mode={mode} 时 days 必须为正整数")
        if kind == "regular_open" and not (mode == "none" and days == 0):
            errors.append(f"{prefix}: regular_open 必须为 none/0")
        basis = str(rule.get("holding_period_basis") or "").strip()
        if not basis:
            errors.append(f"{prefix}: holding_period_basis 为空")
        closed = rule.get("closed_period_months")
        if closed is not None and (isinstance(closed, bool)
                                   or not isinstance(closed, int) or closed <= 0):
            errors.append(f"{prefix}: closed_period_months 非法")
        wmin = rule.get("open_window_min_business_days")
        wmax = rule.get("open_window_max_business_days")
        for name, val in (("open_window_min_business_days", wmin),
                          ("open_window_max_business_days", wmax)):
            if val is not None and (isinstance(val, bool)
                                    or not isinstance(val, int) or val <= 0):
                errors.append(f"{prefix}: {name} 非法")
        if isinstance(wmin, int) and isinstance(wmax, int) \
                and not isinstance(wmin, bool) and not isinstance(wmax, bool) \
                and wmin > wmax:
            errors.append(f"{prefix}: open_window_min 大于 max")
        eff_from, eff_to = rule.get("effective_from"), rule.get("effective_to")
        if eff_from is not None and not _valid_date(eff_from):
            errors.append(f"{prefix}: effective_from 非法")
        if eff_to is not None and not _valid_date(eff_to):
            errors.append(f"{prefix}: effective_to 非法")
        if _valid_date(eff_from) and _valid_date(eff_to) and eff_to < eff_from:
            errors.append(f"{prefix}: effective_to 早于 effective_from")
        source = str(rule.get("source") or "").strip()
        if source != TARGET_SOURCE:
            errors.append(f"{prefix}: source 必须为 {TARGET_SOURCE}")
        source_name = str(rule.get("source_name") or "").strip()
        source_url = str(rule.get("source_url") or "").strip()
        announcement_id = str(rule.get("announcement_id") or "").strip()
        level = str(rule.get("evidence_level") or "").strip()
        for field, val in (("source_name", source_name), ("source_url", source_url),
                           ("announcement_id", announcement_id)):
            if not val:
                errors.append(f"{prefix}: {field} 为空")
        if source_url and "eid.csrc.gov.cn" not in source_url:
            errors.append(f"{prefix}: source_url 非 CSRC EID 链接")
        if level != "A":
            errors.append(f"{prefix}: evidence_level 必须为 A")
        doc_errors, docs = _normalize_docs(rule, idx, bdir)
        errors.extend(doc_errors)
        if docs:
            first = docs[0]
            if first["source_url"] != source_url:
                errors.append(f"{prefix}: source_url 与主文档 source_url 不一致")
            if first["eid_instance_id"] is not None \
                    and announcement_id != f"CSRC-EID-{first['eid_instance_id']}":
                errors.append(f"{prefix}: announcement_id 与 eid_instance_id 不一致")
            for d in docs:
                if _valid_code(fund_code) and d.get("fund_code") \
                        and d["fund_code"] != fund_code:
                    errors.append(f"{prefix}: 文档 fund_code 与规则不一致")
        detail_obj = dict(rule.get("detail") or {}) if isinstance(
            rule.get("detail"), Mapping) else {}
        detail_obj.update({
            "phase": PHASE,
            "source_type": "official_csrc_eid_pdf",
            "disclaimer": str(detail_obj.get("disclaimer") or ""),
            "documents": docs,
            "clause_quote": docs[0]["quotes"][0]["quote_flat"] if docs and docs[0]["quotes"] else "",
            "pdf_sha256": docs[0]["pdf_sha256"] if docs else "",
            "text_sha256": docs[0]["text_sha256"] if docs else "",
            "eid_instance_id": docs[0]["eid_instance_id"] if docs else None,
            "upgraded_at": upgraded_at,
        })
        item = {
            "fund_code": fund_code, "fund_name": str(rule.get("fund_name") or ""),
            "share_class_codes": share_codes,
            "holding_period_mode": mode, "holding_period_days": days,
            "rule_kind": kind, "holding_period_basis": basis,
            "closed_period_months": closed,
            "open_window_min_business_days": wmin,
            "open_window_max_business_days": wmax,
            "effective_from": eff_from, "effective_to": eff_to,
            "source": source, "source_name": source_name,
            "source_url": source_url, "announcement_id": announcement_id,
            "evidence_level": level,
            "clause_quote": detail_obj["clause_quote"],
            "evidence_sha256": docs[0]["pdf_sha256"] if docs else "",
            "detail": json.dumps(detail_obj, ensure_ascii=False, sort_keys=True),
        }
        for code in share_codes:
            items.append({"share_class_code": code, **item})
    return {"valid": not errors, "error_count": len(errors),
            "errors": errors, "items": items}


def _target_equal(existing: Mapping[str, Any], item: Mapping[str, Any]) -> bool:
    keys = ("source", "source_name", "source_url", "announcement_id",
            "evidence_level", "clause_quote", "evidence_sha256")
    if any(existing.get(k) != item.get(k) for k in keys):
        return False
    old_detail = existing.get("detail")
    try:
        obj = json.loads(old_detail) if isinstance(old_detail, str) else None
    except (TypeError, ValueError):
        return False
    if not isinstance(obj, dict):
        return False
    obj.pop("previous_evidence", None)
    candidate = json.dumps(obj, ensure_ascii=False, sort_keys=True)
    return candidate == item.get("detail")


def _previous_snapshot(existing: Mapping[str, Any]) -> dict[str, Any]:
    old_detail = existing.get("detail")
    try:
        parsed = json.loads(old_detail) if isinstance(old_detail, str) else old_detail
    except (TypeError, ValueError):
        parsed = old_detail
    return {
        "evidence_level": existing.get("evidence_level"),
        "source": existing.get("source"),
        "source_name": existing.get("source_name"),
        "source_url": existing.get("source_url"),
        "announcement_id": existing.get("announcement_id"),
        "clause_quote": existing.get("clause_quote"),
        "evidence_sha256": existing.get("evidence_sha256"),
        "detail": parsed,
    }


def _build_upgraded_detail(item: Mapping[str, Any],
                           existing: Mapping[str, Any]) -> str:
    obj = json.loads(item["detail"])
    obj["previous_evidence"] = _previous_snapshot(existing)
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def _struct_matches(existing: Mapping[str, Any], item: Mapping[str, Any]) -> bool:
    return all(existing.get(k) == item.get(k) for k in _STRUCT_KEYS)


def plan_holding_upgrade(db_path: Path | str, manifest: Any, *,
                         evidence_base_dir: Path | str | None = None
                         ) -> dict[str, Any]:
    db = Path(db_path)
    validated = validate_holding_upgrade_manifest(
        manifest, base_dir=evidence_base_dir)
    base = {"phase": PHASE, "research_only": True, "is_formal_advice": False,
            "valid": validated["valid"], "errors": validated["errors"]}
    if not validated["valid"]:
        return {**base, "status": "invalid",
                "summary": {"planned_upgrade": 0, "skip_existing": 0, "conflict": 0},
                "actions": []}
    if not db.is_file():
        return {**base, "status": "invalid", "valid": False,
                "errors": [f"数据库文件不存在: {db}"],
                "summary": {"planned_upgrade": 0, "skip_existing": 0, "conflict": 0},
                "actions": []}
    items = validated["items"]
    con = sqlite3.connect("file:" + db.resolve().as_posix() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        share_map: dict[str, dict[str, Any]] = {}
        for r in con.execute(
                "SELECT sc.share_class_id, sc.share_class_code, sc.fund_id, "
                "m.fund_code_primary FROM fund_share_classes sc "
                "JOIN fund_master m ON m.fund_id = sc.fund_id"):
            share_map[str(r["share_class_code"])] = dict(r)
        rules: dict[int, dict[str, Any]] = {}
        has_table = con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='fund_holding_period_rules'"
        ).fetchone() is not None
        if has_table:
            for r in con.execute("SELECT * FROM fund_holding_period_rules"):
                rules[int(r["share_class_id"])] = dict(r)
    finally:
        con.close()
    actions: list[dict[str, Any]] = []
    counts = {"planned_upgrade": 0, "skip_existing": 0, "conflict": 0}
    for it in items:
        code = it["share_class_code"]
        row = share_map.get(code)
        if row is None:
            counts["conflict"] += 1
            actions.append({"share_class_code": code, "action": "conflict",
                            "reason": "share_class_not_found"})
            continue
        if str(row.get("fund_code_primary") or "") != it["fund_code"]:
            counts["conflict"] += 1
            actions.append({"share_class_code": code, "action": "conflict",
                            "reason": "fund_code_mismatch",
                            "expected_fund_code": it["fund_code"],
                            "actual_fund_code": row.get("fund_code_primary"),
                            "share_class_id": int(row["share_class_id"])})
            continue
        sid = int(row["share_class_id"])
        cur = rules.get(sid)
        if cur is None:
            counts["conflict"] += 1
            actions.append({"share_class_code": code, "action": "conflict",
                            "share_class_id": sid, "reason": "existing_rule_missing"})
            continue
        if not _struct_matches(cur, it):
            counts["conflict"] += 1
            actions.append({"share_class_code": code, "action": "conflict",
                            "share_class_id": sid,
                            "reason": "structural_rule_mismatch",
                            "existing_rule_id": int(cur["rule_id"])})
            continue
        src = str(cur.get("source") or "")
        if src == TARGET_SOURCE:
            if _target_equal(cur, it):
                counts["skip_existing"] += 1
                actions.append({"share_class_code": code, "action": "skip_existing",
                                "share_class_id": sid, "rule_id": int(cur["rule_id"]),
                                "reason": "already_upgraded"})
            else:
                counts["conflict"] += 1
                actions.append({"share_class_code": code, "action": "conflict",
                                "share_class_id": sid,
                                "rule_id": int(cur["rule_id"]),
                                "reason": "conflicting_target_evidence_exists"})
            continue
        if src not in PREVIOUS_SOURCES:
            counts["conflict"] += 1
            actions.append({"share_class_code": code, "action": "conflict",
                            "share_class_id": sid, "rule_id": int(cur["rule_id"]),
                            "reason": "unexpected_existing_source",
                            "existing_source": src})
            continue
        new_detail = _build_upgraded_detail(it, cur)
        counts["planned_upgrade"] += 1
        actions.append({
            "share_class_code": code, "action": "upgrade",
            "share_class_id": sid, "rule_id": int(cur["rule_id"]),
            "old_evidence_level": cur.get("evidence_level"),
            "old_source": src,
            "new": {
                "source": it["source"], "source_name": it["source_name"],
                "source_url": it["source_url"],
                "announcement_id": it["announcement_id"],
                "evidence_level": it["evidence_level"],
                "clause_quote": it["clause_quote"],
                "evidence_sha256": it["evidence_sha256"],
                "detail": new_detail,
            },
            "existing_snapshot": {
                "holding_period_mode": cur.get("holding_period_mode"),
                "holding_period_days": cur.get("holding_period_days"),
                "rule_kind": cur.get("rule_kind"),
                "holding_period_basis": cur.get("holding_period_basis"),
                "closed_period_months": cur.get("closed_period_months"),
                "open_window_min_business_days": cur.get("open_window_min_business_days"),
                "open_window_max_business_days": cur.get("open_window_max_business_days"),
                "effective_from": cur.get("effective_from"),
                "effective_to": cur.get("effective_to"),
                "source": cur.get("source"),
                "evidence_level": cur.get("evidence_level"),
                "source_url": cur.get("source_url"),
                "evidence_sha256": cur.get("evidence_sha256"),
            },
        })
    return {**base, "status": "ok" if counts["conflict"] == 0 else "conflict",
            "summary": counts, "actions": actions}


def apply_holding_upgrade(db_path: Path | str, manifest: Any, *,
                          evidence_base_dir: Path | str | None = None,
                          backup_dir: Path | str | None = None,
                          apply: bool = False,
                          backup_prefix: str = "fund_agent.backup_w9_holding_period_upgrade"
                          ) -> dict[str, Any]:
    db = Path(db_path)
    plan = plan_holding_upgrade(db, manifest, evidence_base_dir=evidence_base_dir)
    if not apply:
        return {**plan, "applied": False, "upgraded_count": 0,
                "backup_path": None, "backup_sha256": None,
                "backup_integrity_check": None}
    if plan["status"] != "ok":
        return {**plan, "applied": False, "upgraded_count": 0,
                "backup_path": None, "backup_sha256": None,
                "backup_integrity_check": None}
    upgrades = [a for a in plan["actions"] if a["action"] == "upgrade"]
    before = {"sha256": _sha256_file(db), "size": db.stat().st_size,
              "integrity_check": _integrity(db),
              "foreign_key_violations": _fk_violations(db)}
    if before["integrity_check"] != "ok":
        raise RuntimeError(f"写入前正式库 integrity_check 非 ok: {before['integrity_check']}")
    if not upgrades:
        after = {"sha256": _sha256_file(db), "size": db.stat().st_size,
                 "integrity_check": _integrity(db),
                 "foreign_key_violations": _fk_violations(db)}
        return {**plan, "applied": True, "upgraded_count": 0,
                "backup_path": None, "backup_sha256": None,
                "backup_integrity_check": None, "db_before": before,
                "db_after": after, "applied_at": _now_iso()}
    bdir = Path(backup_dir) if backup_dir is not None else (db.parent / "backups")
    bdir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = bdir / f"{backup_prefix}_{ts}.db"
    suffix = 1
    while backup_path.exists():
        backup_path = bdir / f"{backup_prefix}_{ts}_{suffix}.db"
        suffix += 1
    shutil.copy2(db, backup_path)
    backup_sha = _sha256_file(backup_path)
    backup_integrity = _integrity(backup_path)
    if backup_sha != before["sha256"] or backup_integrity != "ok":
        raise RuntimeError(
            f"备份校验失败: sha_match={backup_sha == before['sha256']} "
            f"integrity={backup_integrity}")
    now = _now_iso()
    con = sqlite3.connect(db, timeout=10)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA busy_timeout = 5000")
        con.execute("BEGIN IMMEDIATE")
        for a in upgrades:
            rid = int(a["rule_id"])
            cur = con.execute(
                "SELECT * FROM fund_holding_period_rules WHERE rule_id=?", (rid,)).fetchone()
            if cur is None:
                raise RuntimeError(f"规则 {rid} 不存在，回滚")
            cur_d = dict(cur)
            snap = a["existing_snapshot"]
            if any(cur_d.get(k) != snap.get(k) for k in snap):
                raise RuntimeError(f"规则 {rid} 在计划后被修改，拒绝覆盖（回滚）")
            if cur_d.get("source") == TARGET_SOURCE:
                raise RuntimeError(f"规则 {rid} 已是目标官方证据，拒绝重复写入（回滚）")
            new = a["new"]
            con.execute(
                "UPDATE fund_holding_period_rules SET source=?, source_name=?, "
                "source_url=?, announcement_id=?, evidence_level=?, clause_quote=?, "
                "evidence_sha256=?, detail=?, ingested_at=? WHERE rule_id=?",
                (new["source"], new["source_name"], new["source_url"],
                 new["announcement_id"], new["evidence_level"],
                 new["clause_quote"], new["evidence_sha256"], new["detail"],
                 now, rid))
        con.commit()
    except Exception as exc:  # noqa: BLE001
        con.rollback()
        raise RuntimeError(
            f"持有期证据升级失败，已回滚: {type(exc).__name__}: {exc}") from exc
    finally:
        con.close()
    after_plan = plan_holding_upgrade(db, manifest, evidence_base_dir=evidence_base_dir)
    after = {"sha256": _sha256_file(db), "size": db.stat().st_size,
             "integrity_check": _integrity(db),
             "foreign_key_violations": _fk_violations(db)}
    return {**plan, "applied": True, "upgraded_count": len(upgrades),
            "backup_path": str(backup_path), "backup_sha256": backup_sha,
            "backup_integrity_check": backup_integrity,
            "db_before": before, "db_after": after,
            "after_summary": after_plan["summary"], "applied_at": now}