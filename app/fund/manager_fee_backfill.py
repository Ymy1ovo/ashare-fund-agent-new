"""W12 管理人官网历史法律文件费用补录（官方 PDF，研究沙盒，不构成正式投资建议）。

- 仅接受白名单内的基金管理人官网 PDF（域名与来源强绑定），拒绝第三方站点；
- 复用 W11 的档位连续性/固定金额档位/类别映射校验与行语义；
- 每条规则需同时含 purchase/redemption 双侧档位（原子写入），幂等跳过、冲突/部分已有/fail-closed；
- 固定金额档位（如每笔1000元）因 schema 无固定金额字段，只保存在 detail；
- --apply 先独立备份并校验 SHA256 + integrity_check + foreign_key_check，再事务写入 fund_fee_rules。
"""
from __future__ import annotations

import json
import re
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlparse

from app.fund.terminated_purchase_redeem_backfill import (
    _ROW_COLUMNS, _flat, _fk_violations, _integrity, _is_int, _is_num,
    _page_sections, _row_matches, _rows_match_expected, _sha256_file,
    _valid_code, _valid_date, _validate_class_mapping, _validate_fixed_fees,
    _validate_purchase_tiers, _validate_redemption_tiers,
)

PHASE = "W12"
VALID_PHASES = ("W12", "W16", "W19")
VALID_LEVELS = ("A",)
_ALLOWED_KINDS = (
    "manager_prospectus_update",
    "manager_fund_contract",
    "manager_product_brief",
    "manager_annual_report",
    "manager_fund_contract_summary",
)
# 白名单：只允许已知基金管理人官网域名；不含任何第三方平台
KNOWN_OFFICIAL_SOURCES: dict[str, dict[str, object]] = {
    "csfunds.com.cn.official_pdf": {
        "domains": ("www.csfunds.com.cn",),
        "source_name": "长盛基金管理有限公司官网披露 PDF",
    },
    "phfund.com.cn.official_pdf": {
        "domains": ("www.phfund.com.cn",),
        "source_name": "鹏华基金管理有限公司官网披露 PDF",
    },
    "cpicfunds.com.official_pdf": {
        "domains": ("www.cpicfunds.com",),
        "source_name": "国联安基金管理有限公司官网披露 PDF",
    },
    "gtfund.com.official_pdf": {
        "domains": ("www.gtfund.com", "st.gtfund.com"),
        "source_name": "国泰基金管理有限公司官网披露 PDF",
    },
    "fsfund.com.official_pdf": {
        "domains": ("www.fsfund.com",),
        "source_name": "华宝基金管理有限公司官网披露 PDF",
    },
    "cjhxfund.com.official_docx": {
        "domains": ("www.cjhxfund.com",),
        "source_name": "创金合信基金管理有限公司官网披露 DOC/DOCX",
    },
    "cxfund.com.cn.official_pdf": {
        "domains": ("www.cxfund.com.cn",),
        "source_name": "长信基金管理有限责任公司官网披露 PDF",
    },
}
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _host_ok(url: str, domain: str) -> bool:
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        return False
    host = (urlparse(url).hostname or "").lower()
    return host == domain.lower()


def _host_ok_any(url: str, domains: tuple[str, ...]) -> bool:
    return any(_host_ok(url, d) for d in domains)


def _normalize_docs(rule: Mapping[str, Any], idx: int, fund_code: str,
                    domains: tuple[str, ...], base_dir: Path | None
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
        if kind not in _ALLOWED_KINDS:
            errors.append(f"{dp}: kind 非法: {kind!r}")
        url = str(doc.get("source_url") or "").strip()
        if not _host_ok_any(url, domains):
            errors.append(f"{dp}: source_url 非官方域名 {domains}")
        article_url = str(doc.get("article_url") or "").strip()
        if article_url and not _host_ok_any(article_url, domains):
            errors.append(f"{dp}: article_url 非官方域名 {domains}")
        doc_fund_code = str(doc.get("fund_code") or "").strip()
        if doc_fund_code:
            if not _valid_code(doc_fund_code):
                errors.append(f"{dp}: fund_code 非法")
            elif doc_fund_code != fund_code:
                errors.append(f"{dp}: 文档 fund_code 与规则不一致")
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
            if not _is_int(pdf_bytes) or pdf_bytes <= 0:
                errors.append(f"{dp}: pdf_bytes 非法")
            if not _is_int(pages) or pages <= 0:
                errors.append(f"{dp}: page_count 非法")
            if not _HEX64.match(pdf_sha):
                errors.append(f"{dp}: pdf_sha256 非法")
        else:
            if not _is_int(file_bytes) or file_bytes <= 0:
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
        sections: dict[int, str] | None = None
        blocks: list[str] | None = None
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
                    if _sha256_file(tf_path) != text_sha:
                        errors.append(f"{dp}: text_sha256 与文件不一致")
                    try:
                        decoded = raw_text.decode("utf-8")
                        if file_format == "docx_ooxml":
                            blocks = decoded.splitlines()
                        else:
                            sections = _page_sections(decoded)
                    except UnicodeDecodeError:
                        errors.append(f"{dp}: text_file 非 UTF-8")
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
                valid_range = (_is_int(bs) and _is_int(be)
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
                if not _is_int(page_no) or page_no <= 0:
                    errors.append(f"{qp}: page 非法")
                    valid_page = False
                else:
                    valid_page = not _is_int(pages) or page_no <= pages
                    if not valid_page:
                        errors.append(f"{qp}: page 超出 page_count")
                if valid_page and _is_int(page_no) and sections is not None:
                    if page_no not in sections:
                        errors.append(f"{qp}: 提取文本缺少第 {page_no} 页标记")
                    elif qf not in _flat(sections[page_no]):
                        errors.append(f"{qp}: quote_flat 未出现在第 {page_no} 页提取文本")
                quotes.append({"page": page_no, "quote_flat": qf})
        note = str(doc.get("note") or "").strip()
        nd = {
            "label": label, "title": title, "doc_date": doc_date, "kind": kind,
            "source_url": url, "file_format": file_format, "text_file": text_file,
            "text_sha256": text_sha, "fund_code": doc_fund_code or fund_code,
            "quotes": quotes,
        }
        if file_format == "docx_ooxml":
            nd.update({"file_extension": file_extension, "file_bytes": file_bytes,
                       "file_sha256": file_sha})
        else:
            nd.update({"pdf_bytes": pdf_bytes, "page_count": pages,
                       "pdf_sha256": pdf_sha})
        if article_url:
            nd["article_url"] = article_url
        if note:
            nd["note"] = note
        norm.append(nd)
    return errors, norm


def validate_manager_fee_manifest(manifest: Any, *,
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
    phase_val = str(manifest.get("phase") or "").strip()
    if phase_val not in VALID_PHASES:
        errors.append(f"manifest phase 必须为 {VALID_PHASES}")
    generated_at = str(manifest.get("generated_at") or "").strip()
    if not generated_at:
        errors.append("manifest generated_at 为空")
    allowed = manifest.get("allowed_sources")
    if not isinstance(allowed, Mapping) or not allowed:
        errors.append("manifest allowed_sources 必须是非空对象")
        allowed = {}
    for key, cfg in allowed.items():
        if key not in KNOWN_OFFICIAL_SOURCES:
            errors.append(f"allowed_sources 含未知来源: {key!r}")
            continue
        if not isinstance(cfg, Mapping):
            errors.append(f"allowed_sources[{key}] 必须是对象")
            continue
        known = KNOWN_OFFICIAL_SOURCES[key]
        cfg_domains = cfg.get("domains")
        if not isinstance(cfg_domains, list) or not cfg_domains \
                or {str(d).lower() for d in cfg_domains} != {d.lower() for d in known["domains"]}:
            errors.append(f"allowed_sources[{key}].domains 与白名单不一致")
        if str(cfg.get("source_name") or "") != known["source_name"]:
            errors.append(f"allowed_sources[{key}].source_name 与白名单不一致")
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
        if not str(rule.get("share_class_label") or "").strip():
            errors.append(f"{prefix}: share_class_label 为空")
        source = str(rule.get("source") or "").strip()
        if source not in KNOWN_OFFICIAL_SOURCES:
            errors.append(f"{prefix}: source 不在官方管理人白名单: {source!r}")
            domains: tuple[str, ...] = ()
            known_name = ""
        else:
            if source not in allowed:
                errors.append(f"{prefix}: source 未在 manifest.allowed_sources 声明")
            domains = tuple(KNOWN_OFFICIAL_SOURCES[source]["domains"])
            known_name = str(KNOWN_OFFICIAL_SOURCES[source]["source_name"])
        source_name = str(rule.get("source_name") or "").strip()
        if not source_name:
            errors.append(f"{prefix}: source_name 为空")
        elif known_name and source_name != known_name:
            errors.append(f"{prefix}: source_name 与白名单不一致")
        source_url = str(rule.get("source_url") or "").strip()
        if domains and not _host_ok_any(source_url, domains):
            errors.append(f"{prefix}: source_url 非官方域名 {domains}")
        announcement_id = str(rule.get("announcement_id") or "").strip()
        if not announcement_id:
            errors.append(f"{prefix}: announcement_id 为空")
        level = str(rule.get("evidence_level") or "").strip()
        if level not in VALID_LEVELS:
            errors.append(f"{prefix}: evidence_level 必须为 A")
        if not str(rule.get("evidence_basis") or "").strip():
            errors.append(f"{prefix}: evidence_basis 为空")
        detail_raw = rule.get("detail")
        detail_obj: dict[str, Any] = {}
        fixed_fees: list[dict[str, Any]] = []
        if not isinstance(detail_raw, Mapping):
            errors.append(f"{prefix}: detail 必须是对象")
        else:
            detail_obj = dict(detail_raw)
            disclaimer = str(detail_obj.get("disclaimer") or "").strip()
            if not disclaimer:
                errors.append(f"{prefix}: detail.disclaimer 为空")
            elif "不构成正式投资建议" not in disclaimer:
                errors.append(f"{prefix}: detail.disclaimer 必须含“不构成正式投资建议”")
            for field in ("basis", "basis_note", "class_scope_note", "tier_semantics_note"):
                if not str(detail_obj.get(field) or "").strip():
                    errors.append(f"{prefix}: detail.{field} 为空")
            for field in ("effective_from", "effective_to"):
                if detail_obj.get(field) is not None:
                    errors.append(f"{prefix}: detail.{field} 必须为 null（不推断历史生效区间）")
            fixed_fees = _validate_fixed_fees(
                detail_obj.get("fixed_fee_tiers"), prefix, errors)
        doc_errors, docs = _normalize_docs(rule, idx, fund_code, domains, bdir)
        errors.extend(doc_errors)
        if docs:
            first = docs[0]
            if first["source_url"] != source_url:
                errors.append(f"{prefix}: source_url 与主文档 source_url 不一致")
        purchase = _validate_purchase_tiers(
            rule.get("purchase_tiers"), prefix, errors, fixed_fees)
        redemption = _validate_redemption_tiers(
            rule.get("redemption_tiers"), prefix, errors)
        cm_errors, cm = _validate_class_mapping(rule, idx, docs, bdir)
        errors.extend(cm_errors)
        detail_obj.update({
            "phase": phase_val or PHASE,
            "disclaimer": str(detail_obj.get("disclaimer") or "").strip(),
            "share_class_label": str(rule.get("share_class_label") or ""),
            "evidence_basis": str(rule.get("evidence_basis") or ""),
            "documents": docs,
            "clause_quote": docs[0]["quotes"][0]["quote_flat"] if docs and docs[0]["quotes"] else "",
            "text_sha256": docs[0]["text_sha256"] if docs else "",
            "fixed_fee_tiers": fixed_fees,
            "purchase_tier_count": len(purchase),
            "redemption_tier_count": len(redemption),
            "effective_from": None,
            "effective_to": None,
        })
        if docs and docs[0].get("file_format") == "docx_ooxml":
            detail_obj.update({
                "source_type": "official_manager_docx_ooxml",
                "file_format": "docx_ooxml",
                "file_extension": docs[0]["file_extension"],
                "file_bytes": docs[0]["file_bytes"],
                "file_sha256": docs[0]["file_sha256"],
            })
        else:
            detail_obj.update({
                "source_type": "official_manager_pdf",
                "pdf_sha256": docs[0]["pdf_sha256"] if docs else "",
            })
        if cm is not None:
            detail_obj["class_mapping"] = cm
        rows: list[dict[str, Any]] = []
        for t in purchase:
            row_detail = dict(detail_obj)
            row_detail.update({"fee_type": "purchase", "tier_order": t["tier_order"],
                               "tier_note": t["note"]})
            rows.append({
                "fee_type": "purchase", "tier_order": t["tier_order"],
                "lower_bound": t["lower_bound"], "upper_bound": t["upper_bound"],
                "rate": t["rate"], "holding_days_min": None, "holding_days_max": None,
                "effective_from": None, "effective_to": None,
                "lower_inclusive": 1, "upper_inclusive": 0,
                "lower_inferred": 1 if t["tier_order"] == 0 else 0,
                "holding_days_min_inclusive": None,
                "holding_days_max_inclusive": None,
                "holding_days_min_inferred": 0,
                "rate_original": t["rate"], "rate_platform": None, "platform_name": None,
                "is_annual": 0, "holding_days_basis": None,
                "source": source, "source_name": source_name,
                "source_url": source_url, "fetched_at": generated_at,
                "evidence_level": "A", "announcement_id": announcement_id,
                "detail": json.dumps(row_detail, ensure_ascii=False, sort_keys=True),
            })
        for t in redemption:
            row_detail = dict(detail_obj)
            row_detail.update({"fee_type": "redemption", "tier_order": t["tier_order"],
                               "tier_note": t["note"]})
            rows.append({
                "fee_type": "redemption", "tier_order": t["tier_order"],
                "lower_bound": None, "upper_bound": None,
                "rate": t["rate"],
                "holding_days_min": t["holding_days_min"],
                "holding_days_max": t["holding_days_max"],
                "effective_from": None, "effective_to": None,
                "lower_inclusive": None, "upper_inclusive": None,
                "lower_inferred": 0,
                "holding_days_min_inclusive": 1,
                "holding_days_max_inclusive": 0,
                "holding_days_min_inferred": 1 if t["tier_order"] == 0 else 0,
                "rate_original": t["rate"], "rate_platform": None, "platform_name": None,
                "is_annual": 0, "holding_days_basis": None,
                "source": source, "source_name": source_name,
                "source_url": source_url, "fetched_at": generated_at,
                "evidence_level": "A", "announcement_id": announcement_id,
                "detail": json.dumps(row_detail, ensure_ascii=False, sort_keys=True),
            })
        items.append({
            "share_class_code": share_code,
            "fund_code": fund_code,
            "fund_name": str(rule.get("fund_name") or "").strip(),
            "share_class_label": str(rule.get("share_class_label") or "").strip(),
            "has_class_mapping": cm is not None,
            "source": source, "source_name": source_name,
            "source_url": source_url, "announcement_id": announcement_id,
            "evidence_level": "A",
            "detail": json.dumps(detail_obj, ensure_ascii=False, sort_keys=True),
            "rows": rows,
        })
    return {"valid": not errors, "error_count": len(errors),
            "errors": errors, "items": items}


def plan_manager_fee_backfill(db_path: Path | str, manifest: Any, *,
                              evidence_base_dir: Path | str | None = None
                              ) -> dict[str, Any]:
    db = Path(db_path)
    validated = validate_manager_fee_manifest(manifest, base_dir=evidence_base_dir)
    phase_val = (str(manifest.get("phase") or PHASE).strip()
                 if isinstance(manifest, Mapping) else PHASE)
    if phase_val not in VALID_PHASES:
        phase_val = PHASE
    base = {"phase": phase_val, "research_only": True, "is_formal_advice": False,
            "valid": validated["valid"], "errors": validated["errors"]}
    empty_summary = {"planned_insert_shares": 0, "planned_insert_rows": 0,
                     "skip_existing_shares": 0, "skip_existing_rows": 0,
                     "conflict": 0}
    if not validated["valid"]:
        return {**base, "status": "invalid", "summary": dict(empty_summary), "actions": []}
    if not db.is_file():
        return {**base, "status": "invalid", "valid": False,
                "errors": [f"数据库文件不存在: {db}"],
                "summary": dict(empty_summary), "actions": []}
    con = sqlite3.connect("file:" + db.resolve().as_posix() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        share_map: dict[str, dict[str, Any]] = {}
        for r in con.execute(
                "SELECT sc.share_class_id, sc.share_class_code, sc.fund_id, "
                "m.fund_code_primary, m.lifecycle_status, "
                "(SELECT COUNT(*) FROM fund_share_classes sc2 "
                " WHERE sc2.fund_id = sc.fund_id) AS share_count "
                "FROM fund_share_classes sc JOIN fund_master m ON m.fund_id = sc.fund_id"):
            share_map[str(r["share_class_code"])] = dict(r)
        existing: dict[tuple[int, str], list[dict[str, Any]]] = {}
        for r in con.execute(
                "SELECT * FROM fund_fee_rules WHERE fee_type IN ('purchase','redemption')"):
            existing.setdefault((int(r["share_class_id"]), str(r["fee_type"])), []).append(dict(r))
    finally:
        con.close()
    actions: list[dict[str, Any]] = []
    counts = {"planned_insert_shares": 0, "planned_insert_rows": 0,
              "skip_existing_shares": 0, "skip_existing_rows": 0, "conflict": 0}
    for it in validated["items"]:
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
        if int(row.get("share_count") or 0) > 1 and not it["has_class_mapping"]:
            counts["conflict"] += 1
            actions.append({"share_class_code": code, "action": "conflict",
                            "reason": "multi_share_fund_missing_class_mapping",
                            "share_count": int(row.get("share_count") or 0),
                            "share_class_id": int(row["share_class_id"])})
            continue
        sid = int(row["share_class_id"])
        rows = it["rows"]
        expected_by_type = {
            "purchase": [r for r in rows if r["fee_type"] == "purchase"],
            "redemption": [r for r in rows if r["fee_type"] == "redemption"],
        }
        cur_p = existing.get((sid, "purchase")) or []
        cur_r = existing.get((sid, "redemption")) or []
        if not cur_p and not cur_r:
            counts["planned_insert_shares"] += 1
            counts["planned_insert_rows"] += len(rows)
            actions.append({"share_class_code": code, "action": "insert",
                            "share_class_id": sid, "fund_code": it["fund_code"],
                            "share_class_label": it["share_class_label"], "rows": rows})
            continue
        if not cur_p or not cur_r:
            counts["conflict"] += 1
            actions.append({"share_class_code": code, "action": "conflict",
                            "share_class_id": sid, "reason": "partial_existing_rules",
                            "existing_purchase_rows": len(cur_p),
                            "existing_redemption_rows": len(cur_r)})
            continue
        ok_p = _rows_match_expected(cur_p, expected_by_type["purchase"])
        ok_r = _rows_match_expected(cur_r, expected_by_type["redemption"])
        if ok_p and ok_r:
            counts["skip_existing_shares"] += 1
            counts["skip_existing_rows"] += len(rows)
            actions.append({"share_class_code": code, "action": "skip_existing",
                            "share_class_id": sid, "reason": "identical_rules_exist",
                            "existing_row_ids": sorted(int(r["fee_rule_id"]) for r in cur_p + cur_r)})
        else:
            counts["conflict"] += 1
            actions.append({"share_class_code": code, "action": "conflict",
                            "share_class_id": sid, "reason": "conflicting_rules_exist",
                            "purchase_match": ok_p, "redemption_match": ok_r,
                            "existing_rule_ids": sorted(int(r["fee_rule_id"]) for r in cur_p + cur_r)})
    return {**base, "status": "ok" if counts["conflict"] == 0 else "conflict",
            "summary": counts, "actions": actions}


def apply_manager_fee_backfill(
        db_path: Path | str, manifest: Any, *,
        evidence_base_dir: Path | str | None = None,
        backup_dir: Path | str | None = None,
        apply: bool = False,
        backup_prefix: str = "fund_agent.backup_w12_manager_official_fees"
) -> dict[str, Any]:
    db = Path(db_path)
    plan = plan_manager_fee_backfill(db, manifest, evidence_base_dir=evidence_base_dir)
    empty = {"applied": False, "inserted_shares": 0, "inserted_rows": 0,
             "backup_path": None, "backup_sha256": None, "backup_integrity_check": None}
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
        raise RuntimeError(f"写入前正式库存在外键违例: {before['foreign_key_violations']}")
    if not inserts:
        after = {"sha256": _sha256_file(db), "size": db.stat().st_size,
                 "integrity_check": _integrity(db),
                 "foreign_key_violations": _fk_violations(db)}
        return {**plan, "applied": True, "inserted_shares": 0, "inserted_rows": 0,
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
        placeholders = ",".join("?" for _ in _ROW_COLUMNS)
        insert_sql = f"INSERT INTO fund_fee_rules ({', '.join(_ROW_COLUMNS)}) VALUES ({placeholders})"
        for a in inserts:
            sid = int(a["share_class_id"])
            cur = con.execute(
                "SELECT fee_rule_id FROM fund_fee_rules "
                "WHERE share_class_id=? AND fee_type IN ('purchase','redemption')",
                (sid,)).fetchall()
            if cur:
                raise RuntimeError(
                    f"份额 {a['share_class_code']} 已存在申购/赎回规则，拒绝覆盖（回滚）")
            for r in a["rows"]:
                values = []
                for col in _ROW_COLUMNS:
                    if col == "share_class_id":
                        values.append(sid)
                    elif col == "ingested_at":
                        values.append(now)
                    else:
                        values.append(r[col])
                con.execute(insert_sql, values)
        con.commit()
    except Exception as exc:  # noqa: BLE001
        con.rollback()
        raise RuntimeError(
            f"管理人官网上报费率写入失败，已回滚: {type(exc).__name__}: {exc}") from exc
    finally:
        con.close()
    after_plan = plan_manager_fee_backfill(db, manifest, evidence_base_dir=evidence_base_dir)
    after = {"sha256": _sha256_file(db), "size": db.stat().st_size,
             "integrity_check": _integrity(db),
             "foreign_key_violations": _fk_violations(db)}
    return {**plan, "applied": True, "inserted_shares": len(inserts),
            "inserted_rows": sum(len(a["rows"]) for a in inserts),
            "backup_path": str(backup_path), "backup_sha256": backup_sha,
            "backup_integrity_check": backup_integrity,
            "db_before": before, "db_after": after,
            "after_summary": after_plan["summary"], "applied_at": now}
