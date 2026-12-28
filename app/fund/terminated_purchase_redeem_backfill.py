"""W11 终止份额申购/赎回费官方证据补录（CSRC EID 官方 PDF，研究沙盒，不构成正式投资建议）。

- 仅补录 W10 后仍缺 purchase+redemption 双覆盖的终止份额，且每条规则同时含申购与赎回档位（原子写入）；
- 校验官方 CSRC EID PDF 证据清单（PDF/文本 SHA256、EID instance 与 URL 一致性、逐页条款存在性）；
- 多份额基金必须提供可校验的类别映射证据（EID 详情页净值日报标签或招募书代码映射）；
- 金额档位下限含上限不含；持有天数档位下限含、上限不含（末档无上限）；
- 固定金额档位（如 M≥500万 每笔1000元）因 schema 无固定金额字段，不写伪造百分比行，只保存在 detail；
- 幂等：已有完全相同的 purchase/redemption 行跳过；冲突/部分已有/缺份额/非终止/多份额缺映射 fail-closed；
- --apply 先独立备份并校验 SHA256 + integrity_check + foreign_key_check，再事务写入 fund_fee_rules。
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

PHASE = "W11"
TARGET_SOURCE = "csrc.eid.official_pdf"
EID_URL_PREFIX = "http://eid.csrc.gov.cn/fund/disclose/instance_show_pdf_id.do?instanceid="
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


def _is_num(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) \
        and math.isfinite(float(value))


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _page_sections(text: str) -> dict[int, str]:
    parts = re.split(r"=== PAGE (\d+) ===\n?", text)
    return {int(parts[i]): parts[i + 1] for i in range(1, len(parts), 2)}


def _parse_eid_url(url: str) -> int | None:
    if not isinstance(url, str) or not url.startswith(EID_URL_PREFIX):
        return None
    tail = url[len(EID_URL_PREFIX):].strip()
    if not tail.isdigit():
        return None
    val = int(tail)
    return val if val > 0 else None


def _normalize_docs(rule: Mapping[str, Any], idx: int, fund_code: str,
                    base_dir: Path | None) -> tuple[list[str], list[dict[str, Any]]]:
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
        if not _is_int(eid_id) or eid_id <= 0:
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
        if not _is_int(pdf_bytes) or pdf_bytes <= 0:
            errors.append(f"{dp}: pdf_bytes 非法")
        pages = doc.get("page_count")
        if not _is_int(pages) or pages <= 0:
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
            if not _is_int(page_no) or page_no <= 0:
                errors.append(f"{qp}: page 非法")
                valid_page = False
            else:
                valid_page = not _is_int(pages) or page_no <= pages
                if not valid_page:
                    errors.append(f"{qp}: page 超出 page_count")
            if not qf:
                errors.append(f"{qp}: quote_flat 为空")
            if valid_page and _is_int(page_no) and sections is not None:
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


def _validate_fixed_fees(raw: Any, prefix: str, errors: list[str]
                         ) -> list[dict[str, Any]]:
    if raw is None:
        errors.append(f"{prefix}: fixed_fee_tiers 必须是列表（可为空）")
        return []
    if not isinstance(raw, list):
        errors.append(f"{prefix}: fixed_fee_tiers 必须是列表")
        return []
    out: list[dict[str, Any]] = []
    for k, item in enumerate(raw):
        ip = f"{prefix}.fixed_fee_tiers[{k}]"
        if not isinstance(item, Mapping):
            errors.append(f"{ip}: 必须是对象")
            continue
        ftype = str(item.get("fee_type") or "").strip()
        if ftype != "purchase":
            errors.append(f"{ip}: 仅支持记录 purchase 固定金额档位")
        low = item.get("lower_bound")
        upd = item.get("upper_bound")
        amt = item.get("amount_yuan")
        unit = str(item.get("unit") or "").strip()
        note = str(item.get("note") or "").strip()
        if not _is_num(low) or float(low) < 0:
            errors.append(f"{ip}: lower_bound 非法")
            low = None
        if upd is not None and (not _is_num(upd) or (low is not None and float(upd) <= float(low))):
            errors.append(f"{ip}: upper_bound 非法")
            upd = None
        if not _is_num(amt) or float(amt) <= 0:
            errors.append(f"{ip}: amount_yuan 非法")
            amt = None
        if unit != "每笔":
            errors.append(f"{ip}: unit 必须为 每笔")
        if not note:
            errors.append(f"{ip}: note 为空")
        out.append({
            "fee_type": ftype,
            "lower_bound": float(low) if low is not None else None,
            "upper_bound": float(upd) if upd is not None else None,
            "amount_yuan": float(amt) if amt is not None else None,
            "unit": unit, "note": note,
        })
    return out


def _validate_purchase_tiers(raw: Any, prefix: str, errors: list[str],
                             fixed_fees: list[dict[str, Any]]
                             ) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or not raw:
        errors.append(f"{prefix}: purchase_tiers 必须是非空列表")
        return []
    out: list[dict[str, Any]] = []
    prev_upper: float | None = None
    for i, t in enumerate(raw):
        tp = f"{prefix}.purchase_tiers[{i}]"
        if not isinstance(t, Mapping):
            errors.append(f"{tp}: 必须是对象")
            continue
        order = t.get("tier_order")
        if not _is_int(order) or order != i:
            errors.append(f"{tp}: tier_order 必须为 {i}")
        low = t.get("lower_bound")
        upd = t.get("upper_bound")
        rate = t.get("rate")
        note = str(t.get("note") or "").strip()
        if not _is_num(low) or float(low) < 0:
            errors.append(f"{tp}: lower_bound 非法")
            low = None
        if upd is not None and (not _is_num(upd) or (low is not None and float(upd) <= float(low))):
            errors.append(f"{tp}: upper_bound 非法")
            upd = None
        if not _is_num(rate) or not (0.0 <= float(rate) <= 0.10):
            errors.append(f"{tp}: rate 非法（需满足 0 <= rate <= 0.10）")
            rate = None
        if not note:
            errors.append(f"{tp}: note 为空")
        if i == 0:
            if low is not None and float(low) != 0.0:
                errors.append(f"{tp}: 首档 lower_bound 必须为 0")
        else:
            if upd is None and i == len(raw) - 1 and prev_upper is None:
                errors.append(f"{tp}: 上一档 upper_bound 非法")
            if prev_upper is not None and low is not None \
                    and float(low) != float(prev_upper):
                errors.append(f"{tp}: lower_bound 必须等于上一档 upper_bound")
        if upd is None and i != len(raw) - 1:
            errors.append(f"{tp}: 仅末档允许 upper_bound=null")
        prev_upper = float(upd) if upd is not None else None
        out.append({
            "tier_order": i,
            "lower_bound": float(low) if low is not None else None,
            "upper_bound": float(upd) if upd is not None else None,
            "rate": float(rate) if rate is not None else None,
            "note": note,
        })
    if out:
        last_upper = out[-1]["upper_bound"]
        purchase_fixed = [f for f in fixed_fees if f.get("fee_type") == "purchase"]
        if last_upper is not None:
            if not any(f.get("lower_bound") == last_upper for f in purchase_fixed):
                errors.append(
                    f"{prefix}: 末档 upper_bound 有限但 fixed_fee_tiers 缺少 lower_bound={last_upper} 的固定档位说明")
        elif purchase_fixed:
            errors.append(f"{prefix}: 末档 upper_bound=null 时不应再有固定金额档位")
    return out


def _validate_redemption_tiers(raw: Any, prefix: str, errors: list[str]
                               ) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or not raw:
        errors.append(f"{prefix}: redemption_tiers 必须是非空列表")
        return []
    out: list[dict[str, Any]] = []
    prev_max: int | None = None
    for i, t in enumerate(raw):
        tp = f"{prefix}.redemption_tiers[{i}]"
        if not isinstance(t, Mapping):
            errors.append(f"{tp}: 必须是对象")
            continue
        order = t.get("tier_order")
        if not _is_int(order) or order != i:
            errors.append(f"{tp}: tier_order 必须为 {i}")
        dmin = t.get("holding_days_min")
        dmax = t.get("holding_days_max")
        rate = t.get("rate")
        note = str(t.get("note") or "").strip()
        if not _is_int(dmin) or dmin < 0:
            errors.append(f"{tp}: holding_days_min 必须是非负整数")
            dmin = None
        if dmax is not None and (not _is_int(dmax) or (dmin is not None and dmax <= dmin)):
            errors.append(f"{tp}: holding_days_max 非法")
            dmax = None
        if not _is_num(rate) or not (0.0 <= float(rate) <= 0.10):
            errors.append(f"{tp}: rate 非法（需满足 0 <= rate <= 0.10）")
            rate = None
        if not note:
            errors.append(f"{tp}: note 为空")
        if i == 0:
            if dmin is not None and dmin != 0:
                errors.append(f"{tp}: 首档 holding_days_min 必须为 0")
        else:
            if prev_max is None:
                errors.append(f"{tp}: 上一档 holding_days_max=null，不能再有后续档位")
            elif dmin is not None and dmin != prev_max:
                errors.append(f"{tp}: holding_days_min 必须等于上一档 holding_days_max")
        if dmax is None and i != len(raw) - 1:
            errors.append(f"{tp}: 仅末档允许 holding_days_max=null")
        prev_max = dmax
        out.append({
            "tier_order": i,
            "holding_days_min": dmin,
            "holding_days_max": dmax,
            "rate": float(rate) if rate is not None else None,
            "note": note,
        })
    return out


def _validate_class_mapping(rule: Mapping[str, Any], idx: int,
                            docs: list[dict[str, Any]], base_dir: Path | None
                            ) -> tuple[list[str], dict[str, Any] | None]:
    errors: list[str] = []
    detail = rule.get("detail")
    if not isinstance(detail, Mapping) or detail.get("class_mapping") is None:
        return errors, None
    cm = detail.get("class_mapping")
    prefix = f"rules[{idx}].detail.class_mapping"
    if not isinstance(cm, Mapping):
        return [f"{prefix}: 必须是对象"], None
    method = str(cm.get("method") or "").strip()
    source_url = str(cm.get("source_url") or "").strip()
    quote = str(cm.get("quote") or "").strip()
    note = str(cm.get("note") or "").strip()
    if method not in ("eid_detail_daily_nav_label", "prospectus_share_code_mapping"):
        errors.append(f"{prefix}: method 非法: {method!r}")
    if "eid.csrc.gov.cn" not in source_url or not source_url.startswith("http"):
        errors.append(f"{prefix}: source_url 必须为 CSRC EID 链接")
    if not quote:
        errors.append(f"{prefix}: quote 为空")
    if not note:
        errors.append(f"{prefix}: note 为空")
    out: dict[str, Any] = {"method": method, "source_url": source_url,
                           "quote": quote, "note": note}
    if method == "eid_detail_daily_nav_label":
        evidence_file = str(cm.get("evidence_file") or "").strip()
        if not evidence_file:
            errors.append(f"{prefix}: evidence_file 为空")
        elif base_dir is None:
            errors.append(f"{prefix}: 缺少证据基准目录")
        else:
            ef = (base_dir / evidence_file).resolve()
            try:
                ef.relative_to(base_dir.resolve())
            except ValueError:
                errors.append(f"{prefix}: evidence_file 越界")
            else:
                if not ef.is_file():
                    errors.append(f"{prefix}: evidence_file 不存在: {evidence_file}")
                else:
                    content = _flat(ef.read_text(encoding="utf-8"))
                    if quote and _flat(quote) not in content:
                        errors.append(f"{prefix}: quote 未出现在 evidence_file")
        out["evidence_file"] = evidence_file
    elif method == "prospectus_share_code_mapping":
        doc_label = str(cm.get("evidence_doc_label") or "").strip()
        if not doc_label:
            errors.append(f"{prefix}: evidence_doc_label 为空")
        else:
            match = [d for d in docs if d["label"] == doc_label]
            if not match:
                errors.append(f"{prefix}: evidence_doc_label 未匹配规则文档: {doc_label}")
            else:
                blob = _flat("".join(q["quote_flat"] for q in match[0]["quotes"]))
                if quote and _flat(quote) not in blob:
                    errors.append(f"{prefix}: quote 未出现在文档 quotes 中")
        out["evidence_doc_label"] = doc_label
    return errors, out


def validate_terminated_purchase_redeem_manifest(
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
        if not str(rule.get("share_class_label") or "").strip():
            errors.append(f"{prefix}: share_class_label 为空")
        if str(rule.get("source") or "").strip() != TARGET_SOURCE:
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
        level = str(rule.get("evidence_level") or "").strip()
        if level != "A":
            errors.append(f"{prefix}: evidence_level 必须为 A（CSRC EID 官方 PDF）")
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
        doc_errors, docs = _normalize_docs(rule, idx, fund_code, bdir)
        errors.extend(doc_errors)
        if docs:
            first = docs[0]
            if first["source_url"] != source_url:
                errors.append(f"{prefix}: source_url 与主文档 source_url 不一致")
            if announcement_id != f"CSRC-EID-{first['eid_instance_id']}":
                errors.append(f"{prefix}: announcement_id 与主文档 eid_instance_id 不一致")
        purchase = _validate_purchase_tiers(
            rule.get("purchase_tiers"), prefix, errors, fixed_fees)
        redemption = _validate_redemption_tiers(
            rule.get("redemption_tiers"), prefix, errors)
        cm_errors, cm = _validate_class_mapping(rule, idx, docs, bdir)
        errors.extend(cm_errors)
        detail_obj.update({
            "phase": PHASE,
            "source_type": "official_csrc_eid_pdf",
            "disclaimer": str(detail_obj.get("disclaimer") or "").strip() or DISCLAIMER,
            "share_class_label": str(rule.get("share_class_label") or ""),
            "evidence_basis": str(rule.get("evidence_basis") or ""),
            "documents": docs,
            "clause_quote": docs[0]["quotes"][0]["quote_flat"] if docs and docs[0]["quotes"] else "",
            "pdf_sha256": docs[0]["pdf_sha256"] if docs else "",
            "text_sha256": docs[0]["text_sha256"] if docs else "",
            "eid_instance_id": docs[0]["eid_instance_id"] if docs else None,
            "fixed_fee_tiers": fixed_fees,
            "purchase_tier_count": len(purchase),
            "redemption_tier_count": len(redemption),
            "effective_from": None,
            "effective_to": None,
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
                "source": TARGET_SOURCE, "source_name": source_name,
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
                "source": TARGET_SOURCE, "source_name": source_name,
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
            "source": TARGET_SOURCE, "source_name": source_name,
            "source_url": source_url, "announcement_id": announcement_id,
            "evidence_level": "A",
            "detail": json.dumps(detail_obj, ensure_ascii=False, sort_keys=True),
            "rows": rows,
        })
    return {"valid": not errors, "error_count": len(errors),
            "errors": errors, "items": items}


_COMPARE_KEYS = (
    "fee_type", "tier_order", "lower_bound", "upper_bound", "rate",
    "holding_days_min", "holding_days_max", "lower_inclusive", "upper_inclusive",
    "lower_inferred", "holding_days_min_inclusive", "holding_days_max_inclusive",
    "holding_days_min_inferred", "rate_original", "rate_platform", "platform_name",
    "is_annual", "holding_days_basis", "source", "source_name", "source_url",
    "fetched_at", "evidence_level", "detail", "announcement_id",
)
_ROW_COLUMNS = (
    "share_class_id", "fee_type", "tier_order", "lower_bound", "upper_bound",
    "rate", "holding_days_min", "holding_days_max", "effective_from", "effective_to",
    "source", "evidence_level", "ingested_at", "lower_inclusive", "upper_inclusive",
    "lower_inferred", "holding_days_min_inclusive", "holding_days_max_inclusive",
    "holding_days_min_inferred", "rate_original", "rate_platform", "platform_name",
    "is_annual", "holding_days_basis", "source_name", "source_url", "fetched_at",
    "detail", "announcement_id",
)


def _row_matches(existing: Mapping[str, Any], expected: Mapping[str, Any]) -> bool:
    return all(existing.get(k) == expected.get(k) for k in _COMPARE_KEYS)


def _rows_match_expected(existing: list[Mapping[str, Any]],
                         expected: list[Mapping[str, Any]]) -> bool:
    if len(existing) != len(expected):
        return False
    ex_sorted = sorted(existing, key=lambda r: int(r.get("tier_order") or 0))
    exp_sorted = sorted(expected, key=lambda r: int(r.get("tier_order") or 0))
    return all(_row_matches(e, x) for e, x in zip(ex_sorted, exp_sorted))


def plan_terminated_purchase_redeem_backfill(
        db_path: Path | str, manifest: Any, *,
        evidence_base_dir: Path | str | None = None) -> dict[str, Any]:
    db = Path(db_path)
    validated = validate_terminated_purchase_redeem_manifest(
        manifest, base_dir=evidence_base_dir)
    base = {"phase": PHASE, "research_only": True, "is_formal_advice": False,
            "valid": validated["valid"], "errors": validated["errors"]}
    empty_summary = {"planned_insert_shares": 0, "planned_insert_rows": 0,
                     "skip_existing_shares": 0, "skip_existing_rows": 0,
                     "conflict": 0}
    if not validated["valid"]:
        return {**base, "status": "invalid", "summary": dict(empty_summary),
                "actions": []}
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
        existing: dict[tuple[int, str], list[dict[str, Any]]] = {}
        for r in con.execute(
                "SELECT * FROM fund_fee_rules WHERE fee_type IN ('purchase','redemption')"):
            key = (int(r["share_class_id"]), str(r["fee_type"]))
            existing.setdefault(key, []).append(dict(r))
    finally:
        con.close()
    actions: list[dict[str, Any]] = []
    counts = {"planned_insert_shares": 0, "planned_insert_rows": 0,
              "skip_existing_shares": 0, "skip_existing_rows": 0, "conflict": 0}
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
                            "share_class_label": it["share_class_label"],
                            "rows": rows})
            continue
        if not cur_p or not cur_r:
            counts["conflict"] += 1
            actions.append({"share_class_code": code, "action": "conflict",
                            "share_class_id": sid,
                            "reason": "partial_existing_rules",
                            "existing_purchase_rows": len(cur_p),
                            "existing_redemption_rows": len(cur_r)})
            continue
        ok_p = _rows_match_expected(cur_p, expected_by_type["purchase"])
        ok_r = _rows_match_expected(cur_r, expected_by_type["redemption"])
        if ok_p and ok_r:
            counts["skip_existing_shares"] += 1
            counts["skip_existing_rows"] += len(rows)
            actions.append({"share_class_code": code, "action": "skip_existing",
                            "share_class_id": sid,
                            "reason": "identical_rules_exist",
                            "existing_row_ids": sorted(
                                int(r["fee_rule_id"]) for r in (cur_p + cur_r))})
        else:
            counts["conflict"] += 1
            actions.append({"share_class_code": code, "action": "conflict",
                            "share_class_id": sid,
                            "reason": "conflicting_rules_exist",
                            "purchase_match": ok_p, "redemption_match": ok_r,
                            "existing_rule_ids": sorted(
                                int(r["fee_rule_id"]) for r in (cur_p + cur_r))})
    return {**base, "status": "ok" if counts["conflict"] == 0 else "conflict",
            "summary": counts, "actions": actions}


def apply_terminated_purchase_redeem_backfill(
        db_path: Path | str, manifest: Any, *,
        evidence_base_dir: Path | str | None = None,
        backup_dir: Path | str | None = None,
        apply: bool = False,
        backup_prefix: str = "fund_agent.backup_w11_terminated_purchase_redeem"
) -> dict[str, Any]:
    db = Path(db_path)
    plan = plan_terminated_purchase_redeem_backfill(
        db, manifest, evidence_base_dir=evidence_base_dir)
    empty = {"applied": False, "inserted_shares": 0, "inserted_rows": 0,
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
        insert_sql = (f"INSERT INTO fund_fee_rules ({', '.join(_ROW_COLUMNS)}) "
                      f"VALUES ({placeholders})")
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
            f"终止份额申购/赎回费写入失败，已回滚: {type(exc).__name__}: {exc}") from exc
    finally:
        con.close()
    after_plan = plan_terminated_purchase_redeem_backfill(
        db, manifest, evidence_base_dir=evidence_base_dir)
    after = {"sha256": _sha256_file(db), "size": db.stat().st_size,
             "integrity_check": _integrity(db),
             "foreign_key_violations": _fk_violations(db)}
    return {**plan, "applied": True, "inserted_shares": len(inserts),
            "inserted_rows": sum(len(a["rows"]) for a in inserts),
            "backup_path": str(backup_path), "backup_sha256": backup_sha,
            "backup_integrity_check": backup_integrity,
            "db_before": before, "db_after": after,
            "after_summary": after_plan["summary"], "applied_at": now}
