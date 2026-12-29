"""W8 销售服务费官方证据补录（研究沙盒，不构成正式投资建议）。

- 校验官方 PDF 证据清单（PDF 元数据、提取文本 SHA256、条款页逐条存在性）；
- 按 share_class_code 映射 share_class_id 并校验主基金代码一致；
- 幂等：已有相同 sales_service 规则跳过；已有冲突规则/缺份额 fail-closed，不覆盖历史值；
- --apply 先独立备份并校验 SHA256 + PRAGMA integrity_check，再事务写入 fund_fee_rules；
- 禁止无证据填 0：本脚本只写清单中带官方 PDF 证据的销售服务费规则。
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

PHASE = "W8"
VALID_PHASES = ("W8", "W16", "W19")
FEE_TYPE = "sales_service"
VALID_LEVELS = ("A", "A-", "B", "C")
DISCLAIMER = (
    "销售服务费规则取自基金管理人官网原始披露 PDF（含费用种类/费用表未列示的排除性证据），"
    "仅用于研究沙盒数据覆盖与回测费用口径；不构成正式投资建议，不推断历史生效区间。"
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


def _valid_code(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 6 and value.isdigit()


def validate_sales_service_manifest(manifest: Any, *,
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
    generated_at = str(manifest.get("generated_at") or "")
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
            errors.append(f"{prefix}: evidence_level 非法: {level!r}")
        for field in ("source", "source_name", "source_url"):
            if not str(rule.get(field) or "").strip():
                errors.append(f"{prefix}: {field} 为空")
        source_url = str(rule.get("source_url") or "").strip()
        if source_url and not source_url.startswith(("http://", "https://")):
            errors.append(f"{prefix}: source_url 非法")
        docs = rule.get("documents")
        norm_docs: list[dict[str, Any]] = []
        if not isinstance(docs, list) or not docs:
            errors.append(f"{prefix}: documents 必须是非空列表")
        else:
            for j, doc in enumerate(docs):
                dp = f"{prefix}.documents[{j}]"
                if not isinstance(doc, Mapping):
                    errors.append(f"{dp}: 必须是对象")
                    continue
                label = str(doc.get("label") or "").strip()
                title = str(doc.get("title") or "").strip()
                if not label:
                    errors.append(f"{dp}: label 为空")
                if not title:
                    errors.append(f"{dp}: title 为空")
                url = str(doc.get("source_url") or "").strip()
                if not url.startswith(("http://", "https://")):
                    errors.append(f"{dp}: source_url 非法")
                file_format = str(doc.get("file_format") or "pdf").strip()
                if file_format not in ("pdf", "docx_ooxml"):
                    errors.append(f"{dp}: file_format 非法: {file_format!r}")
                pdf_bytes = doc.get("pdf_bytes")
                pages = doc.get("page_count")
                pdf_sha = str(doc.get("pdf_sha256") or "").strip().lower()
                file_extension = str(doc.get("file_extension") or "").strip().lower()
                file_bytes = doc.get("file_bytes")
                file_sha = str(doc.get("file_sha256") or "").strip().lower()
                if file_format == "pdf":
                    if isinstance(pdf_bytes, bool) or not isinstance(pdf_bytes, int) \
                            or pdf_bytes <= 0:
                        errors.append(f"{dp}: pdf_bytes 非法")
                    if isinstance(pages, bool) or not isinstance(pages, int) \
                            or pages <= 0:
                        errors.append(f"{dp}: page_count 非法")
                    if not _HEX64.match(pdf_sha):
                        errors.append(f"{dp}: pdf_sha256 非法")
                else:
                    if isinstance(file_bytes, bool) or not isinstance(file_bytes, int) \
                            or file_bytes <= 0:
                        errors.append(f"{dp}: file_bytes 非法")
                    if not _HEX64.match(file_sha):
                        errors.append(f"{dp}: file_sha256 非法")
                    if file_extension not in ("doc", "docx"):
                        errors.append(f"{dp}: file_extension 非法: {file_extension!r}")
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
                else:
                    if bdir is None:
                        errors.append(f"{dp}: 缺少证据基准目录")
                    else:
                        tf_path = (bdir / text_file).resolve()
                        try:
                            tf_path.relative_to(bdir.resolve())
                        except ValueError:
                            errors.append(f"{dp}: text_file 越界")
                        else:
                            if not tf_path.is_file():
                                errors.append(f"{dp}: text_file 不存在: {text_file}")
                            else:
                                raw_text = tf_path.read_bytes()
                                got_sha = hashlib.sha256(raw_text).hexdigest()
                                if got_sha != text_sha:
                                    errors.append(f"{dp}: text_sha256 与文件不一致")
                                try:
                                    text_content = raw_text.decode("utf-8")
                                except UnicodeDecodeError:
                                    errors.append(f"{dp}: text_file 非 UTF-8")
                blocks = (text_content.splitlines()
                          if file_format == "docx_ooxml" and text_content is not None
                          else None)
                quotes: list[dict[str, Any]] = []
                for k, q in enumerate(quotes_raw):
                    qp = f"{dp}.quotes[{k}]"
                    if not isinstance(q, Mapping):
                        errors.append(f"{qp}: 必须是对象")
                        continue
                    qf = str(q.get("quote_flat") or "").strip()
                    if not qf:
                        errors.append(f"{qp}: quote_flat 为空")
                    if file_format == "docx_ooxml":
                        bs = q.get("block_start")
                        be = q.get("block_end")
                        valid_range = (isinstance(bs, int) and not isinstance(bs, bool)
                                       and isinstance(be, int) and not isinstance(be, bool)
                                       and bs >= 0 and be >= bs)
                        if not valid_range:
                            errors.append(f"{qp}: block_start/block_end 非法")
                        elif blocks is not None:
                            if be >= len(blocks):
                                errors.append(f"{qp}: block_end 超出提取文本块范围")
                            elif qf and qf not in _flat("".join(blocks[bs:be + 1])):
                                errors.append(f"{qp}: quote_flat 未出现在 blocks[{bs}..{be}] 提取文本")
                        quotes.append({"block_start": bs, "block_end": be, "quote_flat": qf})
                    else:
                        page_no = q.get("page")
                        if isinstance(page_no, bool) or not isinstance(page_no, int) \
                                or page_no <= 0:
                            errors.append(f"{qp}: page 非法")
                            valid_page = False
                        else:
                            valid_page = not isinstance(pages, int) or page_no <= pages
                            if not valid_page:
                                errors.append(f"{qp}: page 超出 page_count")
                        if valid_page and isinstance(pages, int) and text_content is not None:
                            marker = re.search(
                                r"=== PAGE " + str(page_no) + r" ===\n?(.*?)(?=\n=== PAGE |\Z)",
                                text_content, re.S)
                            section = marker.group(1) if marker else text_content
                            if qf not in _flat(section):
                                errors.append(f"{qp}: quote_flat 未出现在第 {page_no} 页提取文本")
                        quotes.append({"page": page_no, "quote_flat": qf})
                nd = {
                    "label": label, "title": title,
                    "doc_date": str(doc.get("doc_date") or ""),
                    "kind": str(doc.get("kind") or ""),
                    "source_url": url, "file_format": file_format,
                    "text_file": text_file, "text_sha256": text_sha,
                    "quotes": quotes,
                }
                if file_format == "docx_ooxml":
                    nd.update({"file_extension": file_extension,
                               "file_bytes": file_bytes, "file_sha256": file_sha})
                else:
                    nd.update({"pdf_bytes": pdf_bytes, "page_count": pages,
                               "pdf_sha256": pdf_sha})
                norm_docs.append(nd)
        phase_val = str(manifest.get("phase") or PHASE).strip()
        if phase_val not in VALID_PHASES:
            phase_val = PHASE
        detail_obj = dict(rule.get("detail") or {}) if isinstance(
            rule.get("detail"), Mapping) else {}
        detail_obj.update({
            "phase": phase_val,
            "fee_type": FEE_TYPE,
            "disclaimer": str(detail_obj.get("disclaimer") or DISCLAIMER),
            "share_class_label": str(rule.get("share_class_label") or ""),
            "evidence_basis": str(rule.get("evidence_basis") or ""),
            "documents": norm_docs,
            "clause_quote": norm_docs[0]["quotes"][0]["quote_flat"] if norm_docs and norm_docs[0]["quotes"] else "",
            "text_sha256": norm_docs[0]["text_sha256"] if norm_docs else "",
        })
        if norm_docs and norm_docs[0].get("file_format") == "docx_ooxml":
            detail_obj.update({
                "source_type": "official_manager_docx_ooxml",
                "file_format": "docx_ooxml",
                "file_extension": norm_docs[0]["file_extension"],
                "file_bytes": norm_docs[0]["file_bytes"],
                "file_sha256": norm_docs[0]["file_sha256"],
            })
        else:
            detail_obj["pdf_sha256"] = norm_docs[0]["pdf_sha256"] if norm_docs else ""
        items.append({
            "share_class_code": share_code,
            "fund_code": fund_code,
            "fund_name": str(rule.get("fund_name") or ""),
            "fee_type": FEE_TYPE,
            "is_annual": 1,
            "tier_order": 0,
            "rate": float(rate) if isinstance(rate, (int, float))
            and not isinstance(rate, bool) and math.isfinite(float(rate)) else None,
            "rate_original": float(rate) if isinstance(rate, (int, float))
            and not isinstance(rate, bool) and math.isfinite(float(rate)) else None,
            "source": str(rule.get("source") or "").strip(),
            "source_name": str(rule.get("source_name") or "").strip(),
            "source_url": source_url,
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
    "detail",
)


def _row_matches(existing: Mapping[str, Any], expected: Mapping[str, Any]) -> bool:
    return all(existing.get(k) == expected.get(k) for k in _COMPARE_KEYS)


def plan_sales_service_backfill(db_path: Path | str, manifest: Any, *,
                                evidence_base_dir: Path | str | None = None
                                ) -> dict[str, Any]:
    db = Path(db_path)
    validated = validate_sales_service_manifest(manifest, base_dir=evidence_base_dir)
    phase_val = (str(manifest.get("phase") or PHASE).strip()
                 if isinstance(manifest, Mapping) else PHASE)
    if phase_val not in VALID_PHASES:
        phase_val = PHASE
    base = {"phase": phase_val, "research_only": True, "is_formal_advice": False,
            "valid": validated["valid"], "errors": validated["errors"]}
    if not validated["valid"]:
        return {**base, "status": "invalid",
                "summary": {"planned_insert": 0, "skip_existing": 0, "conflict": 0},
                "actions": []}
    if not db.is_file():
        return {**base, "status": "invalid", "valid": False,
                "errors": [f"数据库文件不存在: {db}"],
                "summary": {"planned_insert": 0, "skip_existing": 0, "conflict": 0},
                "actions": []}
    items = validated["items"]
    codes = sorted({it["share_class_code"] for it in items})
    con = sqlite3.connect("file:" + db.resolve().as_posix() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        share_map: dict[str, dict[str, Any]] = {}
        for r in con.execute(
                "SELECT sc.share_class_id, sc.share_class_code, sc.fund_id, "
                "m.fund_code_primary FROM fund_share_classes sc "
                "JOIN fund_master m ON m.fund_id = sc.fund_id"):
            share_map[str(r["share_class_code"])] = dict(r)
        existing: dict[int, list[dict[str, Any]]] = {}
        for r in con.execute(
                "SELECT fee_rule_id, share_class_id, fee_type, tier_order, "
                "lower_bound, upper_bound, rate, holding_days_min, holding_days_max, "
                "rate_original, is_annual, source, source_name, source_url, fetched_at, "
                "evidence_level, detail FROM fund_fee_rules WHERE fee_type=?",
                (FEE_TYPE,)):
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
        sid = int(row["share_class_id"])
        cur = existing.get(sid) or []
        if cur:
            if len(cur) == 1 and _row_matches(cur[0], it):
                counts["skip_existing"] += 1
                actions.append({"share_class_code": code, "action": "skip_existing",
                                "share_class_id": sid, "reason": "identical_rule_exists"})
            else:
                counts["conflict"] += 1
                actions.append({"share_class_code": code, "action": "conflict",
                                "share_class_id": sid, "reason": "conflicting_rule_exists",
                                "existing_rule_ids": [int(r["fee_rule_id"]) for r in cur]})
            continue
        counts["planned_insert"] += 1
        actions.append({"share_class_code": code, "action": "insert",
                        "share_class_id": sid, "rule": it})
    return {**base, "status": "ok" if counts["conflict"] == 0 else "conflict",
            "summary": counts, "actions": actions}


def apply_sales_service_backfill(db_path: Path | str, manifest: Any, *,
                                 evidence_base_dir: Path | str | None = None,
                                 backup_dir: Path | str | None = None,
                                 apply: bool = False,
                                 backup_prefix: str = "fund_agent.backup_w8_sales_service"
                                 ) -> dict[str, Any]:
    db = Path(db_path)
    plan = plan_sales_service_backfill(db, manifest, evidence_base_dir=evidence_base_dir)
    if not apply:
        return {**plan, "applied": False, "inserted_count": 0,
                "backup_path": None, "backup_sha256": None,
                "backup_integrity_check": None}
    if plan["status"] != "ok":
        return {**plan, "applied": False, "inserted_count": 0,
                "backup_path": None, "backup_sha256": None,
                "backup_integrity_check": None}
    inserts = [a for a in plan["actions"] if a["action"] == "insert"]
    before = {"sha256": _sha256_file(db), "size": db.stat().st_size,
              "integrity_check": _integrity(db),
              "foreign_key_violations": _fk_violations(db)}
    if before["integrity_check"] != "ok":
        raise RuntimeError(f"写入前正式库 integrity_check 非 ok: {before['integrity_check']}")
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
        for a in inserts:
            sid = int(a["share_class_id"])
            r = a["rule"]
            cur = con.execute(
                "SELECT fee_rule_id, share_class_id, fee_type, tier_order, "
                "lower_bound, upper_bound, rate, holding_days_min, holding_days_max, "
                "rate_original, is_annual, source, source_name, source_url, fetched_at, "
                "evidence_level, detail FROM fund_fee_rules "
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
                 r["source_name"], r["source_url"], r["fetched_at"], r["detail"], None))
        con.commit()
    except Exception as exc:  # noqa: BLE001
        con.rollback()
        raise RuntimeError(
            f"销售服务费规则写入失败，已回滚: {type(exc).__name__}: {exc}") from exc
    finally:
        con.close()
    after_plan = plan_sales_service_backfill(
        db, manifest, evidence_base_dir=evidence_base_dir)
    after = {"sha256": _sha256_file(db), "size": db.stat().st_size,
             "integrity_check": _integrity(db),
             "foreign_key_violations": _fk_violations(db)}
    return {**plan, "applied": True, "inserted_count": len(inserts),
            "backup_path": str(backup_path), "backup_sha256": backup_sha,
            "backup_integrity_check": backup_integrity,
            "db_before": before, "db_after": after,
            "after_summary": after_plan["summary"], "applied_at": now}