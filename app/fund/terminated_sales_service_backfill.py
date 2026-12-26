"""W10 终止份额销售服务费官方证据补录（CSRC EID 官方 PDF，研究沙盒，不构成正式投资建议）。

- 仅补录 W8 后仍缺 sales_service 规则的终止份额，且限定单一份额基金（未分级）；
- 校验官方 CSRC EID PDF 证据清单（PDF/文本 SHA256、EID instance 与 URL 一致性、逐页条款存在性）；
- 按 share_class_code 映射 share_class_id 并校验主基金代码、terminated 状态与单一份额；
- 幂等：已有相同 sales_service 规则跳过；已有冲突规则/缺份额/非终止/多份额 fail-closed；
- --apply 先独立备份并校验 SHA256 + integrity_check + foreign_key_check，再事务写入 fund_fee_rules；
- 禁止无证据填 0：只写清单中带官方 PDF 排除性/明示零费率证据的规则，不推断历史生效区间。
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

PHASE = "W10"
FEE_TYPE = "sales_service"
TARGET_SOURCE = "csrc.eid.official_pdf"
EID_URL_PREFIX = "http://eid.csrc.gov.cn/fund/disclose/instance_show_pdf_id.do?instanceid="
VALID_LEVELS = ("A",)
ALLOWED_KINDS = (
    "csrc_eid_prospectus_update",
    "csrc_eid_fund_contract",
    "csrc_eid_product_brief",
)
DISCLAIMER = (
    "官方证据取自中国证监会资本市场统一信息披露平台（CSRC EID）公开披露 PDF"
    "（保存 PDF SHA256、提取全文 SHA256 并逐页校验条款）；仅用于研究沙盒数据覆盖与"
    "回测费用口径，不推断历史生效区间，不构成正式投资建议。"
)
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _integrity(path: Path) -> str:
    con = sqlite3.connect("file:" + path.resolve().as_posix() + "?mode=ro", uri=True)
    try:
        return str(con.execute("PRAGMA integrity_check").fetchone()[0])
    finally:
        con.close()


def _fk_violations(path: Path) -> int:
    con = sqlite3.connect("file:" + path.resolve().as_posix() + "?mode=ro", uri=True)
    try:
        return len(con.execute("PRAGMA foreign_key_check").fetchall())
    finally:
        con.close()


def _flat(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def _valid_code(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 6 and value.isdigit()


def _valid_date(value: Any) -> bool:
    if not isinstance(value, str) or len(value) != 10:
        return False
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False


def _page_sections(text: str) -> dict[int, str]:
    parts = re.split(r"=== PAGE (\d+) ===\n?", text)
    sections: dict[int, str] = {}
    for i in range(1, len(parts), 2):
        sections[int(parts[i])] = parts[i + 1]
    return sections


def _parse_eid_url(url: str) -> int | None:
    if not isinstance(url, str) or not url.startswith(EID_URL_PREFIX):
        return None
    tail = url[len(EID_URL_PREFIX):].strip()
    if not tail.isdigit():
        return None
    val = int(tail)
    return val if val > 0 else None


def _normalize_docs(rule: Mapping[str, Any], idx: int, fund_code: str,
                    base_dir: Path | None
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
        doc_date = str(doc.get("doc_date") or "").strip()
        if not _valid_date(doc_date):
            errors.append(f"{dp}: doc_date 非法")
        kind = str(doc.get("kind") or "").strip()
        if kind not in ALLOWED_KINDS:
            errors.append(f"{dp}: kind 非法: {kind!r}")
        eid_id = doc.get("eid_instance_id")
        if isinstance(eid_id, bool) or not isinstance(eid_id, int) or eid_id <= 0:
            errors.append(f"{dp}: eid_instance_id 非法")
            eid_id = None
        url = str(doc.get("source_url") or "").strip()
        url_id = _parse_eid_url(url)
        if url_id is None:
            errors.append(f"{dp}: source_url 非 CSRC EID 官方 PDF 链接")
        elif eid_id is not None and url_id != eid_id:
            errors.append(f"{dp}: source_url 与 eid_instance_id 不一致")
        doc_fund_code = str(doc.get("fund_code") or "").strip()
        if doc_fund_code:
            if not _valid_code(doc_fund_code):
                errors.append(f"{dp}: fund_code 非法")
            elif doc_fund_code != fund_code:
                errors.append(f"{dp}: 文档 fund_code 与规则不一致")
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
        sections: dict[int, str] | None = None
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
                    raw_text = tf_path.read_bytes()
                    if hashlib.sha256(raw_text).hexdigest() != text_sha:
                        errors.append(f"{dp}: text_sha256 与文件不一致")
                    try:
                        sections = _page_sections(raw_text.decode("utf-8"))
                    except UnicodeDecodeError:
                        errors.append(f"{dp}: text_file 非 UTF-8")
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
            if valid_page and isinstance(page_no, int) and sections is not None:
                if page_no not in sections:
                    errors.append(f"{qp}: 提取文本缺少第 {page_no} 页标记")
                elif qf not in _flat(sections[page_no]):
                    errors.append(f"{qp}: quote_flat 未出现在第 {page_no} 页提取文本")
            quotes.append({"page": page_no, "quote_flat": qf})
        note = str(doc.get("note") or "").strip()
        nd = {
            "label": label, "title": title, "doc_date": doc_date, "kind": kind,
            "eid_instance_id": eid_id, "fund_code": fund_code,
            "source_url": url, "pdf_bytes": pdf_bytes, "page_count": pages,
            "pdf_sha256": pdf_sha, "text_file": text_file,
            "text_sha256": text_sha, "quotes": quotes,
        }
        if note:
            nd["note"] = note
        norm.append(nd)
    return errors, norm


def validate_terminated_sales_service_manifest(
        manifest: Any, *, base_dir: Path | str | None = None
) -> dict[str, Any]:
    errors: list[str] = []
    items: list[dict[str, Any]] = []
    if not isinstance(manifest, Mapping):
        return {"valid": False, "error_count": 1,
                "errors": ["manifest 必须是 JSON 对象"], "items": []}
    if manifest.get("research_only") is not True \
            or manifest.get("is_formal_advice") is not False:
        errors.append("manifest 研究沙盒标识非法（research_only/is_formal_advice）")
    if not str(manifest.get("phase") or "").strip():
        errors.append("manifest phase 为空")
    generated_at = str(manifest.get("generated_at") or "").strip()
    if not generated_at:
        errors.append("manifest generated_at 为空")
    raw_rules = manifest.get("rules")
    if not isinstance(raw_rules, list) or not raw_rules:
        return {"valid": False, "error_count": 1,
                "errors": errors + ["rules 必须是非空列表"], "items": []}
    bdir = Path(base_dir) if base_dir is not None else None
    seen: set[str] = set()
    for idx, rule in enumerate(raw_rules):
        prefix = f"rules[{idx}]"
        if not isinstance(rule, Mapping):
            errors.append(f"{prefix}: 必须是对象")
            continue
        share_code = str(rule.get("share_class_code") or "").strip()
        if not _valid_code(share_code):
            errors.append(f"{prefix}: share_class_code 非法")
        elif share_code in seen:
            errors.append(f"{prefix}: 重复 share_class_code {share_code}")
        seen.add(share_code)
        fund_code = str(rule.get("fund_code") or "").strip()
        if not _valid_code(fund_code):
            errors.append(f"{prefix}: fund_code 非法")
        if not str(rule.get("fund_name") or "").strip():
            errors.append(f"{prefix}: fund_name 为空")
        if str(rule.get("fee_type") or "") != FEE_TYPE:
            errors.append(f"{prefix}: fee_type 必须为 {FEE_TYPE}")
        is_annual = rule.get("is_annual")
        if isinstance(is_annual, bool) or is_annual != 1:
            errors.append(f"{prefix}: is_annual 必须为 1")
        rate = rule.get("rate")
        if isinstance(rate, bool) or not isinstance(rate, (int, float)) \
                or not math.isfinite(float(rate)) or float(rate) < 0 \
                or float(rate) >= 1:
            errors.append(f"{prefix}: rate 非法（需满足 0 <= rate < 1）")
        level = str(rule.get("evidence_level") or "").strip()
        if level not in VALID_LEVELS:
            errors.append(f"{prefix}: evidence_level 必须为 A（CSRC EID 官方 PDF）")
        source = str(rule.get("source") or "").strip()
        if source != TARGET_SOURCE:
            errors.append(f"{prefix}: source 必须为 {TARGET_SOURCE}")
        source_name = str(rule.get("source_name") or "").strip()
        if not source_name:
            errors.append(f"{prefix}: source_name 为空")
        source_url = str(rule.get("source_url") or "").strip()
        if _parse_eid_url(source_url) is None:
            errors.append(f"{prefix}: source_url 非 CSRC EID 官方 PDF 链接")
        announcement_id = str(rule.get("announcement_id") or "").strip()
        if not announcement_id.startswith("CSRC-EID-"):
            errors.append(f"{prefix}: announcement_id 必须为 CSRC-EID-<instanceid>")
        if not str(rule.get("evidence_basis") or "").strip():
            errors.append(f"{prefix}: evidence_basis 为空")
        if not str(rule.get("share_class_label") or "").strip():
            errors.append(f"{prefix}: share_class_label 为空")
        detail_raw = rule.get("detail")
        detail_obj: dict[str, Any] = {}
        if not isinstance(detail_raw, Mapping):
            errors.append(f"{prefix}: detail 必须是对象")
        else:
            detail_obj = dict(detail_raw)
            disclaimer = str(detail_obj.get("disclaimer") or "").strip()
            if not disclaimer:
                errors.append(f"{prefix}: detail.disclaimer 为空")
            elif "不构成正式投资建议" not in disclaimer:
                errors.append(f"{prefix}: detail.disclaimer 必须含“不构成正式投资建议”")
            for field in ("effective_from", "effective_to"):
                if detail_obj.get(field) is not None:
                    errors.append(f"{prefix}: detail.{field} 必须为 null（不推断历史生效区间）")
            if not str(detail_obj.get("basis") or "").strip():
                errors.append(f"{prefix}: detail.basis 为空")
            if not str(detail_obj.get("basis_note") or "").strip():
                errors.append(f"{prefix}: detail.basis_note 为空")
            if not str(detail_obj.get("class_scope_note") or "").strip():
                errors.append(f"{prefix}: detail.class_scope_note 为空")
        doc_errors, docs = _normalize_docs(rule, idx, fund_code, bdir)
        errors.extend(doc_errors)
        if docs:
            first = docs[0]
            if first["source_url"] != source_url:
                errors.append(f"{prefix}: source_url 与主文档 source_url 不一致")
            if announcement_id != f"CSRC-EID-{first['eid_instance_id']}":
                errors.append(f"{prefix}: announcement_id 与主文档 eid_instance_id 不一致")
        detail_obj.update({
            "phase": PHASE,
            "fee_type": FEE_TYPE,
            "source_type": "official_csrc_eid_pdf",
            "disclaimer": str(detail_obj.get("disclaimer") or "").strip() or DISCLAIMER,
            "share_class_label": str(rule.get("share_class_label") or ""),
            "evidence_basis": str(rule.get("evidence_basis") or ""),
            "documents": docs,
            "clause_quote": docs[0]["quotes"][0]["quote_flat"] if docs and docs[0]["quotes"] else "",
            "pdf_sha256": docs[0]["pdf_sha256"] if docs else "",
            "text_sha256": docs[0]["text_sha256"] if docs else "",
            "eid_instance_id": docs[0]["eid_instance_id"] if docs else None,
            "effective_from": None,
            "effective_to": None,
        })
        rate_val = float(rate) if isinstance(rate, (int, float)) and not isinstance(rate, bool) \
            and math.isfinite(float(rate)) else None
        items.append({
            "share_class_code": share_code,
            "fund_code": fund_code,
            "fund_name": str(rule.get("fund_name") or "").strip(),
            "fee_type": FEE_TYPE,
            "is_annual": 1,
            "tier_order": 0,
            "lower_bound": None,
            "upper_bound": None,
            "holding_days_min": None,
            "holding_days_max": None,
            "rate": rate_val,
            "rate_original": rate_val,
            "source": source,
            "source_name": source_name,
            "source_url": source_url,
            "announcement_id": announcement_id,
            "evidence_level": level,
            "fetched_at": generated_at,
            "detail": json.dumps(detail_obj, ensure_ascii=False, sort_keys=True),
        })
    return {"valid": not errors, "error_count": len(errors),
            "errors": errors, "items": items}


_COMPARE_KEYS = (
    "fee_type", "tier_order", "lower_bound", "upper_bound", "rate",
    "holding_days_min", "holding_days_max", "rate_original", "is_annual",
    "source", "source_name", "source_url", "fetched_at", "evidence_level",
    "detail", "announcement_id",
)


def _row_matches(existing: Mapping[str, Any], expected: Mapping[str, Any]) -> bool:
    return all(existing.get(k) == expected.get(k) for k in _COMPARE_KEYS)


def plan_terminated_sales_service_backfill(
        db_path: Path | str, manifest: Any, *,
        evidence_base_dir: Path | str | None = None) -> dict[str, Any]:
    db = Path(db_path)
    validated = validate_terminated_sales_service_manifest(
        manifest, base_dir=evidence_base_dir)
    base = {"phase": PHASE, "research_only": True, "is_formal_advice": False,
            "valid": validated["valid"], "errors": validated["errors"]}
    empty_summary = {"planned_insert": 0, "skip_existing": 0, "conflict": 0}
    if not validated["valid"]:
        return {**base, "status": "invalid",
                "summary": dict(empty_summary), "actions": []}
    if not db.is_file():
        return {**base, "status": "invalid", "valid": False,
                "errors": [f"数据库文件不存在: {db}"],
                "summary": dict(empty_summary), "actions": []}
    items = validated["items"]
    con = sqlite3.connect("file:" + db.resolve().as_posix() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        share_map: dict[str, dict[str, Any]] = {}
        for r in con.execute(
                "SELECT sc.share_class_id, sc.share_class_code, sc.fund_id, "
                "m.fund_code_primary, m.lifecycle_status, "
                "(SELECT COUNT(*) FROM fund_share_classes sc2 "
                " WHERE sc2.fund_id = sc.fund_id) AS share_count "
                "FROM fund_share_classes sc "
                "JOIN fund_master m ON m.fund_id = sc.fund_id"):
            share_map[str(r["share_class_code"])] = dict(r)
        existing: dict[int, list[dict[str, Any]]] = {}
        for r in con.execute(
                "SELECT fee_rule_id, share_class_id, fee_type, tier_order, "
                "lower_bound, upper_bound, rate, holding_days_min, holding_days_max, "
                "rate_original, is_annual, source, source_name, source_url, fetched_at, "
                "evidence_level, detail, announcement_id FROM fund_fee_rules "
                "WHERE fee_type=?", (FEE_TYPE,)):
            existing.setdefault(int(r["share_class_id"]), []).append(dict(r))
    finally:
        con.close()
    actions: list[dict[str, Any]] = []
    counts = {"planned_insert": 0, "skip_existing": 0, "conflict": 0}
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
        if str(row.get("lifecycle_status") or "") != "terminated":
            counts["conflict"] += 1
            actions.append({"share_class_code": code, "action": "conflict",
                            "reason": "fund_not_terminated",
                            "lifecycle_status": row.get("lifecycle_status"),
                            "share_class_id": int(row["share_class_id"])})
            continue
        if int(row.get("share_count") or 0) != 1:
            counts["conflict"] += 1
            actions.append({"share_class_code": code, "action": "conflict",
                            "reason": "multi_share_fund_requires_class_mapping",
                            "share_count": int(row.get("share_count") or 0),
                            "share_class_id": int(row["share_class_id"])})
            continue
        sid = int(row["share_class_id"])
        cur = existing.get(sid) or []
        if cur:
            if len(cur) == 1 and _row_matches(cur[0], it):
                counts["skip_existing"] += 1
                actions.append({"share_class_code": code, "action": "skip_existing",
                                "share_class_id": sid,
                                "reason": "identical_rule_exists"})
            else:
                counts["conflict"] += 1
                actions.append({"share_class_code": code, "action": "conflict",
                                "share_class_id": sid,
                                "reason": "conflicting_rule_exists",
                                "existing_rule_ids": [int(r["fee_rule_id"]) for r in cur]})
            continue
        counts["planned_insert"] += 1
        actions.append({"share_class_code": code, "action": "insert",
                        "share_class_id": sid, "rule": it})
    return {**base, "status": "ok" if counts["conflict"] == 0 else "conflict",
            "summary": counts, "actions": actions}


def apply_terminated_sales_service_backfill(
        db_path: Path | str, manifest: Any, *,
        evidence_base_dir: Path | str | None = None,
        backup_dir: Path | str | None = None,
        apply: bool = False,
        backup_prefix: str = "fund_agent.backup_w10_terminated_sales_service"
) -> dict[str, Any]:
    db = Path(db_path)
    plan = plan_terminated_sales_service_backfill(
        db, manifest, evidence_base_dir=evidence_base_dir)
    empty = {"applied": False, "inserted_count": 0,
             "backup_path": None, "backup_sha256": None,
             "backup_integrity_check": None}
    if not apply:
        return {**plan, **empty}
    if plan["status"] != "ok":
        return {**plan, **empty}
    inserts = [a for a in plan["actions"] if a["action"] == "insert"]
    before = {"sha256": _sha256_file(db), "size": db.stat().st_size,
              "integrity_check": _integrity(db),
              "foreign_key_violations": _fk_violations(db)}
    if before["integrity_check"] != "ok":
        raise RuntimeError(f"写入前正式库 integrity_check 非 ok: {before['integrity_check']}")
    if before["foreign_key_violations"] != 0:
        raise RuntimeError(
            f"写入前正式库存在外键违例: {before['foreign_key_violations']}")
    if not inserts:
        after = {"sha256": _sha256_file(db), "size": db.stat().st_size,
                 "integrity_check": _integrity(db),
                 "foreign_key_violations": _fk_violations(db)}
        return {**plan, "applied": True, "inserted_count": 0,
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
    backup_fk = _fk_violations(backup_path)
    if backup_sha != before["sha256"] or backup_integrity != "ok" or backup_fk != 0:
        raise RuntimeError(
            f"备份校验失败: sha_match={backup_sha == before['sha256']} "
            f"integrity={backup_integrity} fk={backup_fk}")
    now = _now_iso()
    con = sqlite3.connect(db, timeout=10)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA busy_timeout = 5000")
        con.execute("BEGIN IMMEDIATE")
        for a in inserts:
            sid = int(a["share_class_id"])
            r = a["rule"]
            cur = con.execute(
                "SELECT fee_rule_id, share_class_id, fee_type, tier_order, "
                "lower_bound, upper_bound, rate, holding_days_min, holding_days_max, "
                "rate_original, is_annual, source, source_name, source_url, fetched_at, "
                "evidence_level, detail, announcement_id FROM fund_fee_rules "
                "WHERE share_class_id=? AND fee_type=?", (sid, FEE_TYPE)).fetchall()
            if cur:
                if len(cur) == 1 and _row_matches(dict(cur[0]), r):
                    continue
                raise RuntimeError(
                    f"份额 {a['share_class_code']} 已存在冲突 sales_service 规则，拒绝覆盖")
            con.execute(
                "INSERT INTO fund_fee_rules "
                "(share_class_id, fee_type, tier_order, lower_bound, upper_bound, rate, "
                "holding_days_min, holding_days_max, effective_from, effective_to, "
                "source, evidence_level, ingested_at, rate_original, is_annual, "
                "source_name, source_url, fetched_at, detail, announcement_id) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (sid, FEE_TYPE, 0, None, None, r["rate"], None, None, None, None,
                 r["source"], r["evidence_level"], now, r["rate_original"], 1,
                 r["source_name"], r["source_url"], r["fetched_at"], r["detail"],
                 r["announcement_id"]))
        con.commit()
    except Exception as exc:  # noqa: BLE001
        con.rollback()
        raise RuntimeError(
            f"终止份额销售服务费写入失败，已回滚: {type(exc).__name__}: {exc}") from exc
    finally:
        con.close()
    after_plan = plan_terminated_sales_service_backfill(
        db, manifest, evidence_base_dir=evidence_base_dir)
    after = {"sha256": _sha256_file(db), "size": db.stat().st_size,
             "integrity_check": _integrity(db),
             "foreign_key_violations": _fk_violations(db)}
    return {**plan, "applied": True, "inserted_count": len(inserts),
            "backup_path": str(backup_path), "backup_sha256": backup_sha,
            "backup_integrity_check": backup_integrity,
            "db_before": before, "db_after": after,
            "after_summary": after_plan["summary"], "applied_at": now}
