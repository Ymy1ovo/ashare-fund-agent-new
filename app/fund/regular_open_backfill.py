"""W22 定期开放基金开放/封闭期日历与封闭期赎回费补录（研究沙盒）。

- 证据清单须含官方 PDF 逐页引文（PDF/文本 SHA256 与 page_count 校验）；
- 日历逐期记录 closed/open（闭区间、连续、交替），open 期须有公告引文；
- 赎回费仅支持 closed_period 基准（满/不满一个封闭期两档），不折算固定天数；
- 按 share_class_code 映射并校验主基金代码一致；
- 幂等：已有完全相同则跳过，部分/冲突 fail-closed，不覆盖历史值；
- --apply 先独立备份并校验 SHA256 + integrity_check + foreign_key_check，再事务写入。
"""
from __future__ import annotations

import hashlib
import json
import math
import shutil
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Any, Mapping

PHASE = "W22"
VALID_PHASES = ("W22",)
VALID_LEVELS = ("A",)
VALID_KINDS = ("closed", "open")
KNOWN_SOURCES: dict[str, dict[str, Any]] = {
    "csrc.eid.official_pdf": {
        "domains": ("eid.csrc.gov.cn",),
        "source_name": "中国证监会资本市场统一信息披露平台（CSRC EID）官方 PDF",
    },
}
DISCLAIMER = (
    "定期开放日历与封闭期赎回费口径来自官方披露 PDF（保存 PDF/文本 SHA256 与逐页引文），"
    "仅用于研究沙盒数据覆盖与回测口径；不折算固定持有天数、不推断历史生效区间，"
    "不构成正式投资建议。"
)
_HEX64 = set("0123456789abcdef")


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _valid_date(v: Any) -> bool:
    if not isinstance(v, str) or len(v) != 10:
        return False
    try:
        date.fromisoformat(v)
        return True
    except ValueError:
        return False


def _is_hex64(v: Any) -> bool:
    return isinstance(v, str) and len(v) == 64 and all(c in _HEX64 for c in v.lower())


def _flat(s: str) -> str:
    import re
    return re.sub(r"\s+", "", s or "")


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


def _fk_count(path: Path) -> int:
    con = sqlite3.connect("file:" + path.as_posix() + "?mode=ro", uri=True)
    try:
        return len(con.execute("PRAGMA foreign_key_check").fetchall())
    finally:
        con.close()


def _host_ok(url: str, domains: tuple[str, ...]) -> bool:
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        return False
    from urllib.parse import urlparse
    host = (urlparse(url).hostname or "").lower()
    return any(host == d.lower() for d in domains)


def _split_pages(text: str) -> dict[int, str]:
    import re
    parts = re.split(r"=== PAGE (\d+) ===\n?", text)
    out: dict[int, str] = {}
    for i in range(1, len(parts), 2):
        out[int(parts[i])] = parts[i + 1]
    return out


def _validate_documents(rule: Mapping[str, Any], prefix: str, domains: tuple[str, ...],
                        base_dir: Path | None, errors: list[str]
                        ) -> tuple[list[dict[str, Any]], dict[str, str]]:
    raw = rule.get("documents")
    if not isinstance(raw, list) or not raw:
        errors.append(f"{prefix}: documents 必须是非空列表")
        return [], {}
    docs: list[dict[str, Any]] = []
    labels: dict[str, str] = {}
    for i, d in enumerate(raw):
        dp = f"{prefix}.documents[{i}]"
        if not isinstance(d, Mapping):
            errors.append(f"{dp}: 必须是对象")
            continue
        label = str(d.get("label") or "").strip()
        if not label:
            errors.append(f"{dp}: label 为空")
        elif label in labels:
            errors.append(f"{dp}: label 重复: {label}")
        title = str(d.get("title") or "").strip()
        if not title:
            errors.append(f"{dp}: title 为空")
        doc_date = str(d.get("doc_date") or "").strip()
        if not _valid_date(doc_date):
            errors.append(f"{dp}: doc_date 非法")
        kind = str(d.get("kind") or "").strip()
        if not kind:
            errors.append(f"{dp}: kind 为空")
        url = str(d.get("source_url") or "").strip()
        if not _host_ok(url, domains):
            errors.append(f"{dp}: source_url 非官方域名 {domains}")
        nbytes = d.get("pdf_bytes")
        pages = d.get("page_count")
        if not _is_int(nbytes) or nbytes <= 0:
            errors.append(f"{dp}: pdf_bytes 必须为正整数")
        if not _is_int(pages) or pages <= 0:
            errors.append(f"{dp}: page_count 必须为正整数")
        pdf_sha = str(d.get("pdf_sha256") or "").strip().lower()
        if not _is_hex64(pdf_sha):
            errors.append(f"{dp}: pdf_sha256 非法")
        text_file = str(d.get("text_file") or "").strip()
        text_sha = str(d.get("text_sha256") or "").strip().lower()
        if not _is_hex64(text_sha):
            errors.append(f"{dp}: text_sha256 非法")
        sections: dict[int, str] | None = None
        raw_text = ""
        if not text_file or base_dir is None:
            errors.append(f"{dp}: text_file/base_dir 缺失")
        else:
            tp = (base_dir / text_file).resolve()
            try:
                tp.relative_to(base_dir.resolve())
            except ValueError:
                errors.append(f"{dp}: text_file 越界")
            else:
                if not tp.is_file():
                    errors.append(f"{dp}: text_file 不存在: {text_file}")
                else:
                    raw_bytes = tp.read_bytes()
                    if hashlib.sha256(raw_bytes).hexdigest() != text_sha:
                        errors.append(f"{dp}: text_sha256 与文件不一致")
                    try:
                        raw_text = raw_bytes.decode("utf-8")
                    except UnicodeDecodeError:
                        errors.append(f"{dp}: text_file 非 UTF-8")
                    else:
                        sections = _split_pages(raw_text)
                        if _is_int(pages) and len(sections) != pages:
                            errors.append(
                                f"{dp}: 提取文本页标记数 {len(sections)} 与 page_count {pages} 不一致")
        quotes_raw = d.get("quotes")
        quotes: list[dict[str, Any]] = []
        if not isinstance(quotes_raw, list) or not quotes_raw:
            errors.append(f"{dp}: quotes 必须是非空列表")
        else:
            for k, q in enumerate(quotes_raw):
                qp = f"{dp}.quotes[{k}]"
                if not isinstance(q, Mapping):
                    errors.append(f"{qp}: 必须是对象")
                    continue
                qf = str(q.get("quote_flat") or "").strip()
                if not qf:
                    errors.append(f"{qp}: quote_flat 为空")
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
                    elif _flat(qf) not in _flat(sections[page_no]):
                        errors.append(f"{qp}: quote_flat 未出现在第 {page_no} 页提取文本")
                quotes.append({"page": page_no, "quote_flat": qf})
        if label:
            labels[label] = _flat(raw_text)
        docs.append({
            "label": label, "title": title, "doc_date": doc_date, "kind": kind,
            "source_url": url, "pdf_bytes": nbytes, "page_count": pages,
            "pdf_sha256": pdf_sha, "text_file": text_file,
            "text_sha256": text_sha, "quotes": quotes,
        })
    return docs, labels


def _validate_purchase_tiers(raw: Any, detail: Mapping[str, Any], prefix: str,
                             errors: list[str]) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or not raw:
        errors.append(f"{prefix}: purchase_tiers 必须是非空列表")
        return []
    out: list[dict[str, Any]] = []
    for i, t in enumerate(raw):
        tp = f"{prefix}.purchase_tiers[{i}]"
        if not isinstance(t, Mapping):
            errors.append(f"{tp}: 必须是对象")
            continue
        order = t.get("tier_order")
        if order != i:
            errors.append(f"{tp}: tier_order 必须从 0 连续递增")
        lo, hi, rate = t.get("lower_bound"), t.get("upper_bound"), t.get("rate")
        if not _is_num(lo) or float(lo) < 0:
            errors.append(f"{tp}: lower_bound 非法")
            continue
        if hi is not None and (not _is_num(hi) or float(hi) <= 0):
            errors.append(f"{tp}: upper_bound 非法")
            continue
        if _is_num(hi) and float(lo) >= float(hi):
            errors.append(f"{tp}: lower_bound 必须小于 upper_bound")
        if not _is_num(rate) or not (0 <= float(rate) <= 0.10):
            errors.append(f"{tp}: rate 非法")
            continue
        out.append({"tier_order": i, "lower_bound": float(lo),
                    "upper_bound": float(hi) if hi is not None else None,
                    "rate": float(rate),
                    "note": str(t.get("note") or "")})
    if out:
        if out[0]["lower_bound"] != 0.0:
            errors.append(f"{prefix}: 首档 lower_bound 必须为 0")
        for prev, cur in zip(out, out[1:]):
            if prev["upper_bound"] is None:
                errors.append(f"{prefix}: 非末档 upper_bound 不得为空")
            elif cur["lower_bound"] != prev["upper_bound"]:
                errors.append(f"{prefix}: 申购档位未衔接 {prev['upper_bound']} vs {cur['lower_bound']}")
        if out[-1]["upper_bound"] is None and len(out) > 1 and out[-2]["upper_bound"] is None:
            errors.append(f"{prefix}: 仅末档允许 upper_bound 为空")
        # 固定金额尾档校验（如 M>=500万 1000元/笔仅存 detail）
        if out[-1]["upper_bound"] is not None:
            fixed = detail.get("fixed_fee_tiers")
            ok = False
            if isinstance(fixed, list):
                for f in fixed:
                    if isinstance(f, Mapping) and _is_num(f.get("lower_bound")) \
                            and float(f["lower_bound"]) == out[-1]["upper_bound"] \
                            and _is_num(f.get("amount_yuan")) and float(f["amount_yuan"]) > 0:
                        ok = True
            if not ok:
                errors.append(
                    f"{prefix}: 申购末档 upper_bound 有限但 detail.fixed_fee_tiers 缺少对应固定金额档")
    return out


def _validate_redemption_tiers(raw: Any, prefix: str,
                               errors: list[str]) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or not raw:
        errors.append(f"{prefix}: redemption_tiers 必须是非空列表")
        return []
    if len(raw) != 2:
        errors.append(f"{prefix}: closed_period 赎回档必须恰为 2 档")
    out: list[dict[str, Any]] = []
    flags: list[bool] = []
    for i, t in enumerate(raw):
        tp = f"{prefix}.redemption_tiers[{i}]"
        if not isinstance(t, Mapping):
            errors.append(f"{tp}: 必须是对象")
            continue
        if t.get("tier_order") != i:
            errors.append(f"{tp}: tier_order 必须从 0 连续递增")
        if t.get("holding_days_min") is not None or t.get("holding_days_max") is not None:
            errors.append(f"{tp}: closed_period 基准不得设置 holding_days_min/max")
        flag = t.get("closed_period_full")
        if not isinstance(flag, bool):
            errors.append(f"{tp}: closed_period_full 必须是 bool")
        rate = t.get("rate")
        if not _is_num(rate) or not (0 <= float(rate) <= 0.10):
            errors.append(f"{tp}: rate 非法")
            continue
        if isinstance(flag, bool):
            flags.append(flag)
            out.append({"tier_order": i, "rate": float(rate),
                        "closed_period_full": flag,
                        "note": str(t.get("note") or "")})
    if len(flags) == 2 and set(flags) != {False, True}:
        errors.append(f"{prefix}: 赎回档必须恰含 closed_period_full=false 与 true 各一档")
    return out


def validate_regular_open_manifest(manifest: Any, *, base_dir: Path | str | None = None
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
    if not str(manifest.get("generated_at") or "").strip():
        errors.append("manifest generated_at 为空")
    allowed = manifest.get("allowed_sources")
    if not isinstance(allowed, Mapping) or not allowed:
        errors.append("manifest allowed_sources 必须是非空对象")
        allowed = {}
    for key, cfg in allowed.items():
        if key not in KNOWN_SOURCES:
            errors.append(f"allowed_sources 含未知来源: {key!r}")
            continue
        if not isinstance(cfg, Mapping):
            errors.append(f"allowed_sources[{key}] 必须是对象")
            continue
        known = KNOWN_SOURCES[key]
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
        fund_code = str(rule.get("fund_code") or "").strip()
        for field, val in (("share_class_code", share_code), ("fund_code", fund_code)):
            if not (len(val) == 6 and val.isdigit()):
                errors.append(f"{prefix}: {field} 非法: {val!r}")
        if share_code in seen:
            errors.append(f"{prefix}: 重复份额规则 {share_code}")
        seen.add(share_code)
        source = str(rule.get("source") or "").strip()
        if source not in allowed:
            errors.append(f"{prefix}: source 未在 allowed_sources 白名单: {source!r}")
            domains: tuple[str, ...] = ()
        else:
            domains = KNOWN_SOURCES[source]["domains"]
            if str(rule.get("source_name") or "") != KNOWN_SOURCES[source]["source_name"]:
                errors.append(f"{prefix}: source_name 与白名单不一致")
        source_url = str(rule.get("source_url") or "").strip()
        if not _host_ok(source_url, domains):
            errors.append(f"{prefix}: source_url 非官方域名 {domains}")
        if not str(rule.get("announcement_id") or "").strip():
            errors.append(f"{prefix}: announcement_id 为空")
        level = str(rule.get("evidence_level") or "").strip()
        if level not in VALID_LEVELS:
            errors.append(f"{prefix}: evidence_level 必须为 A")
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
        docs, doc_labels = _validate_documents(rule, prefix, domains, bdir, errors)
        primary_sha = docs[0]["text_sha256"] if docs else ""
        raw_periods = rule.get("periods")
        periods: list[dict[str, Any]] = []
        if not isinstance(raw_periods, list) or not raw_periods:
            errors.append(f"{prefix}: periods 必须是非空列表")
        else:
            for j, p in enumerate(raw_periods):
                pp = f"{prefix}.periods[{j}]"
                if not isinstance(p, Mapping):
                    errors.append(f"{pp}: 必须是对象")
                    continue
                kind = str(p.get("period_kind") or "").strip()
                if kind not in VALID_KINDS:
                    errors.append(f"{pp}: period_kind 非法: {kind!r}")
                s, e = p.get("start_date"), p.get("end_date")
                if not _valid_date(s) or not _valid_date(e):
                    errors.append(f"{pp}: start_date/end_date 非法")
                elif s > e:
                    errors.append(f"{pp}: start_date 晚于 end_date")
                ann_id = str(p.get("announcement_id") or "").strip()
                ann_date = str(p.get("announcement_date") or "").strip()
                if not ann_id:
                    errors.append(f"{pp}: announcement_id 为空")
                if not _valid_date(ann_date):
                    errors.append(f"{pp}: announcement_date 非法")
                clause = str(p.get("clause_quote") or "").strip()
                if not clause:
                    errors.append(f"{pp}: clause_quote 为空")
                p_source = str(p.get("source") or source).strip()
                p_source_name = str(p.get("source_name") or rule.get("source_name") or "").strip()
                p_source_url = str(p.get("source_url") or source_url).strip()
                p_level = str(p.get("evidence_level") or level).strip()
                p_sha = str(p.get("evidence_sha256") or primary_sha).strip().lower()
                if p_source not in allowed:
                    errors.append(f"{pp}: source 未在白名单: {p_source!r}")
                    p_domains: tuple[str, ...] = ()
                else:
                    p_domains = KNOWN_SOURCES[p_source]["domains"]
                    if p_source_name != KNOWN_SOURCES[p_source]["source_name"]:
                        errors.append(f"{pp}: source_name 与白名单不一致")
                if not _host_ok(p_source_url, p_domains):
                    errors.append(f"{pp}: source_url 非官方域名 {p_domains}")
                if p_level not in VALID_LEVELS:
                    errors.append(f"{pp}: evidence_level 必须为 A")
                if p_sha and not _is_hex64(p_sha):
                    errors.append(f"{pp}: evidence_sha256 非法")
                doc_label = str(p.get("doc_label") or "").strip()
                if kind == "open" and not doc_label:
                    errors.append(f"{pp}: open 期必须提供 doc_label 指向官方公告文档")
                if doc_label:
                    if doc_label not in doc_labels:
                        errors.append(f"{pp}: doc_label 不存在: {doc_label}")
                    elif clause and _flat(clause) not in doc_labels[doc_label]:
                        errors.append(f"{pp}: clause_quote 未出现在文档 {doc_label} 全文中")
                elif not str(p.get("derivation_note") or "").strip():
                    errors.append(f"{pp}: 非 open 期缺 doc_label 时必须提供 derivation_note")
                periods.append({
                    "period_kind": kind, "start_date": s, "end_date": e,
                    "announcement_id": ann_id, "announcement_date": ann_date,
                    "source": p_source, "source_name": p_source_name,
                    "source_url": p_source_url, "evidence_level": p_level,
                    "evidence_sha256": p_sha, "clause_quote": clause,
                    "doc_label": doc_label or None,
                    "derivation_note": str(p.get("derivation_note") or ""),
                })
            if periods and not errors:
                kinds = {p["period_kind"] for p in periods}
                if not {"closed", "open"} <= kinds:
                    errors.append(f"{prefix}: periods 必须同时包含 closed 与 open 期")
                try:
                    from app.fund_backtest.models import normalize_open_closed_periods
                    normalize_open_closed_periods(periods)
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{prefix}: periods 非法: {exc}")
        purchase = _validate_purchase_tiers(rule.get("purchase_tiers"), detail_obj, prefix, errors)
        redemption = _validate_redemption_tiers(rule.get("redemption_tiers"), prefix, errors)
        if errors:
            continue
        detail_obj.update({
            "phase": phase_val, "disclaimer": str(detail_obj.get("disclaimer") or DISCLAIMER).strip(),
            "source_type": "official_eid_pdf", "documents": docs,
            "purchase_tier_count": len(purchase),
            "redemption_tier_count": len(redemption),
            "redemption_fee_basis": "closed_period",
            "effective_from": None, "effective_to": None,
        })
        detail_json = json.dumps(detail_obj, ensure_ascii=False, sort_keys=True)
        fee_rows: list[dict[str, Any]] = []
        for t in purchase:
            rd = dict(detail_obj)
            rd.update({"fee_type": "purchase", "tier_order": t["tier_order"],
                       "tier_note": t["note"]})
            fee_rows.append({
                "fee_type": "purchase", "tier_order": t["tier_order"],
                "lower_bound": t["lower_bound"], "upper_bound": t["upper_bound"],
                "rate": t["rate"], "holding_days_min": None, "holding_days_max": None,
                "holding_days_basis": None, "closed_period_full": None,
                "effective_from": None, "effective_to": None,
                "source": source, "source_name": KNOWN_SOURCES[source]["source_name"],
                "source_url": source_url, "evidence_level": level,
                "announcement_id": str(rule.get("announcement_id") or "").strip(),
                "detail": json.dumps(rd, ensure_ascii=False, sort_keys=True),
            })
        for t in redemption:
            rd = dict(detail_obj)
            rd.update({"fee_type": "redemption", "tier_order": t["tier_order"],
                       "tier_note": t["note"],
                       "closed_period_full": t["closed_period_full"]})
            fee_rows.append({
                "fee_type": "redemption", "tier_order": t["tier_order"],
                "lower_bound": None, "upper_bound": None, "rate": t["rate"],
                "holding_days_min": None, "holding_days_max": None,
                "holding_days_basis": "closed_period",
                "closed_period_full": 1 if t["closed_period_full"] else 0,
                "effective_from": None, "effective_to": None,
                "source": source, "source_name": KNOWN_SOURCES[source]["source_name"],
                "source_url": source_url, "evidence_level": level,
                "announcement_id": str(rule.get("announcement_id") or "").strip(),
                "detail": json.dumps(rd, ensure_ascii=False, sort_keys=True),
            })
        period_rows: list[dict[str, Any]] = []
        for p in periods:
            pd = {"phase": phase_val, "documents": docs, "disclaimer": detail_obj["disclaimer"],
                  "doc_label": p["doc_label"], "derivation_note": p["derivation_note"],
                  "effective_from": None, "effective_to": None}
            period_rows.append({
                "period_kind": p["period_kind"], "start_date": p["start_date"],
                "end_date": p["end_date"], "announcement_id": p["announcement_id"],
                "announcement_date": p["announcement_date"], "source": p["source"],
                "source_name": p["source_name"], "source_url": p["source_url"],
                "evidence_level": p["evidence_level"],
                "evidence_sha256": p["evidence_sha256"],
                "clause_quote": p["clause_quote"],
                "detail": json.dumps(pd, ensure_ascii=False, sort_keys=True),
            })
        items.append({
            "share_class_code": share_code, "fund_code": fund_code,
            "periods": period_rows, "fee_rows": fee_rows,
        })
    return {"valid": not errors, "error_count": len(errors),
            "errors": errors, "items": items}


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone() is not None


def _row_matches(existing: Mapping[str, Any], expected: Mapping[str, Any],
                 keys: tuple[str, ...]) -> bool:
    for k in keys:
        a, b = existing.get(k), expected.get(k)
        if isinstance(a, (int, float)) and not isinstance(a, bool) \
                and isinstance(b, (int, float)) and not isinstance(b, bool):
            if abs(float(a) - float(b)) > 1e-12:
                return False
        elif a != b:
            return False
    return True


_PERIOD_KEYS = ("period_kind", "start_date", "end_date", "announcement_id",
                "announcement_date", "source", "source_name", "source_url",
                "evidence_level", "evidence_sha256", "clause_quote", "detail")
_FEE_KEYS = ("fee_type", "tier_order", "lower_bound", "upper_bound", "rate",
             "holding_days_min", "holding_days_max", "holding_days_basis",
             "closed_period_full", "effective_from", "effective_to", "source",
             "source_name", "source_url", "evidence_level", "announcement_id", "detail")


def plan_regular_open_backfill(db_path: Path | str, manifest: Any, *,
                               evidence_base_dir: Path | str | None = None
                               ) -> dict[str, Any]:
    db = Path(db_path)
    validated = validate_regular_open_manifest(manifest, base_dir=evidence_base_dir)
    base = {"phase": PHASE, "research_only": True, "is_formal_advice": False,
            "validated": validated["valid"],
            "errors": validated["errors"], "actions": []}
    if not validated["valid"]:
        return {**base, "status": "invalid",
                "summary": {"planned_insert_periods": 0, "planned_insert_fee_rows": 0,
                            "skip_existing_periods": 0, "skip_existing_fee_rows": 0,
                            "conflict": 0}}
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    actions: list[dict[str, Any]] = []
    summary = {"planned_insert_periods": 0, "planned_insert_fee_rows": 0,
               "skip_existing_periods": 0, "skip_existing_fee_rows": 0, "conflict": 0}
    try:
        con.execute("PRAGMA foreign_keys = ON")
        for item in validated["items"]:
            code = item["share_class_code"]
            sc_rows = con.execute(
                "SELECT sc.share_class_id, sc.share_class_code, m.fund_code_primary "
                "FROM fund_share_classes sc JOIN fund_master m ON m.fund_id=sc.fund_id "
                "WHERE sc.share_class_code=?", (code,)).fetchall()
            if not sc_rows:
                summary["conflict"] += 1
                actions.append({"share_class_code": code, "action": "conflict",
                                "reason": "share_class_not_found"})
                continue
            if len(sc_rows) > 1:
                summary["conflict"] += 1
                actions.append({"share_class_code": code, "action": "conflict",
                                "reason": "multiple_share_classes"})
                continue
            sid = int(sc_rows[0]["share_class_id"])
            if str(sc_rows[0]["fund_code_primary"]) != item["fund_code"]:
                summary["conflict"] += 1
                actions.append({"share_class_code": code, "action": "conflict",
                                "reason": "fund_code_mismatch"})
                continue
            exp_periods = item["periods"]
            existing_periods: list[dict[str, Any]] = []
            if _table_exists(con, "fund_open_closed_periods"):
                existing_periods = [dict(r) for r in con.execute(
                    "SELECT period_kind, start_date, end_date, announcement_id, "
                    "announcement_date, source, source_name, source_url, evidence_level, "
                    "evidence_sha256, clause_quote, detail FROM fund_open_closed_periods "
                    "WHERE share_class_id=? ORDER BY start_date, end_date", (sid,)).fetchall()]
            if existing_periods:
                if len(existing_periods) == len(exp_periods) and all(
                        _row_matches(a, b, _PERIOD_KEYS)
                        for a, b in zip(existing_periods, exp_periods)):
                    summary["skip_existing_periods"] += len(exp_periods)
                    period_action = "skip_periods"
                else:
                    summary["conflict"] += 1
                    period_action = "conflict_periods"
            else:
                summary["planned_insert_periods"] += len(exp_periods)
                period_action = "insert_periods"

            fee_cols = {str(r[1]) for r in con.execute("PRAGMA table_info(fund_fee_rules)")}
            if not fee_cols:
                summary["conflict"] += 1
                actions.append({"share_class_code": code, "action": "conflict",
                                "reason": "fund_fee_rules_missing"})
                continue
            select_fee = [
                "fee_type", "tier_order", "lower_bound", "upper_bound", "rate",
                "holding_days_min", "holding_days_max", "effective_from", "effective_to",
                "source", "source_name", "source_url", "evidence_level",
                "announcement_id", "detail",
                "holding_days_basis" if "holding_days_basis" in fee_cols
                else "NULL AS holding_days_basis",
                "closed_period_full" if "closed_period_full" in fee_cols
                else "NULL AS closed_period_full",
            ]
            existing_fees = [dict(r) for r in con.execute(
                f"SELECT {', '.join(select_fee)} FROM fund_fee_rules "
                "WHERE share_class_id=? AND fee_type IN ('purchase','redemption') "
                "ORDER BY CASE fee_type WHEN 'purchase' THEN 0 ELSE 1 END, tier_order",
                (sid,)).fetchall()]
            exp_fees = item["fee_rows"]
            if existing_fees:
                if len(existing_fees) == len(exp_fees) and all(
                        _row_matches(a, b, _FEE_KEYS)
                        for a, b in zip(existing_fees, exp_fees)):
                    summary["skip_existing_fee_rows"] += len(exp_fees)
                    fee_action = "skip_fee_rows"
                else:
                    summary["conflict"] += 1
                    fee_action = "conflict_fee_rows"
            else:
                summary["planned_insert_fee_rows"] += len(exp_fees)
                fee_action = "insert_fee_rows"
            actions.append({
                "share_class_code": code, "share_class_id": sid,
                "period_action": period_action, "fee_action": fee_action,
                "periods_expected": len(exp_periods), "fee_rows_expected": len(exp_fees),
            })
    finally:
        con.close()
    status = "conflict" if summary["conflict"] else "ok"
    return {**base, "status": status, "summary": summary, "actions": actions,
            "items": validated["items"]}


def apply_regular_open_backfill(
        db_path: Path | str, manifest: Any, *,
        evidence_base_dir: Path | str | None = None,
        backup_dir: Path | str | None = None,
        apply: bool = False,
        backup_prefix: str = "fund_agent.backup_w22_open_closed",
) -> dict[str, Any]:
    db = Path(db_path)
    plan = plan_regular_open_backfill(db, manifest, evidence_base_dir=evidence_base_dir)
    if not apply:
        return {**plan, "applied": False, "inserted_periods": 0,
                "inserted_fee_rows": 0, "backup_path": None,
                "backup_sha256": None, "backup_integrity_check": None}
    if plan["status"] != "ok":
        return {**plan, "applied": False, "inserted_periods": 0,
                "inserted_fee_rows": 0, "backup_path": None,
                "backup_sha256": None, "backup_integrity_check": None}
    before = {"sha256": _sha256_file(db), "size": db.stat().st_size,
              "integrity_check": _integrity(db), "fk_violations": _fk_count(db)}
    if before["integrity_check"] != "ok" or before["fk_violations"] != 0:
        raise RuntimeError(
            f"写入前正式库校验失败: integrity={before['integrity_check']} "
            f"fk={before['fk_violations']}")
    insert_items = [a for a in plan["actions"]
                    if a.get("period_action") == "insert_periods"
                    or a.get("fee_action") == "insert_fee_rows"]
    if not insert_items:
        after = {"sha256": _sha256_file(db), "size": db.stat().st_size,
                 "integrity_check": _integrity(db), "fk_violations": _fk_count(db)}
        return {**plan, "applied": True, "inserted_periods": 0,
                "inserted_fee_rows": 0, "backup_path": None,
                "backup_sha256": None, "backup_integrity_check": None,
                "db_before": before, "db_after": after, "applied_at": _now_iso()}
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
    from app.fund.migration_w22 import ensure_w22_schema
    ensure_w22_schema(db)
    now = _now_iso()
    inserted_periods = inserted_fee = 0
    item_by_code = {it["share_class_code"]: it for it in plan["items"]}
    con = sqlite3.connect(db, timeout=10)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA busy_timeout = 5000")
        con.execute("PRAGMA foreign_keys = ON")
        con.execute("BEGIN IMMEDIATE")
        for a in insert_items:
            sid = int(a["share_class_id"])
            item = item_by_code[a["share_class_code"]]
            if a.get("period_action") == "insert_periods":
                if con.execute(
                        "SELECT 1 FROM fund_open_closed_periods WHERE share_class_id=? LIMIT 1",
                        (sid,)).fetchone() is not None:
                    raise RuntimeError(f"份额 {a['share_class_code']} 已存在日历行，拒绝覆盖")
                for p in item["periods"]:
                    con.execute(
                        "INSERT INTO fund_open_closed_periods "
                        "(share_class_id, period_kind, start_date, end_date, announcement_id, "
                        "announcement_date, source, source_name, source_url, evidence_level, "
                        "evidence_sha256, clause_quote, detail, ingested_at) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (sid, p["period_kind"], p["start_date"], p["end_date"],
                         p["announcement_id"], p["announcement_date"], p["source"],
                         p["source_name"], p["source_url"], p["evidence_level"],
                         p["evidence_sha256"], p["clause_quote"], p["detail"], now))
                    inserted_periods += 1
            if a.get("fee_action") == "insert_fee_rows":
                if con.execute(
                        "SELECT 1 FROM fund_fee_rules WHERE share_class_id=? "
                        "AND fee_type IN ('purchase','redemption') LIMIT 1",
                        (sid,)).fetchone() is not None:
                    raise RuntimeError(f"份额 {a['share_class_code']} 已存在申赎费率行，拒绝覆盖")
                for f in item["fee_rows"]:
                    con.execute(
                        "INSERT INTO fund_fee_rules "
                        "(share_class_id, fee_type, tier_order, lower_bound, upper_bound, "
                        "rate, holding_days_min, holding_days_max, effective_from, effective_to, "
                        "source, evidence_level, ingested_at, holding_days_basis, "
                        "closed_period_full, source_name, source_url, detail, announcement_id) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (sid, f["fee_type"], f["tier_order"], f["lower_bound"],
                         f["upper_bound"], f["rate"], f["holding_days_min"],
                         f["holding_days_max"], f["effective_from"], f["effective_to"],
                         f["source"], f["evidence_level"], now, f["holding_days_basis"],
                         f["closed_period_full"], f["source_name"], f["source_url"],
                         f["detail"], f["announcement_id"]))
                    inserted_fee += 1
        con.commit()
    except Exception as exc:  # noqa: BLE001
        con.rollback()
        raise RuntimeError(
            f"开放/封闭期补录写入失败，已回滚: {type(exc).__name__}: {exc}") from exc
    finally:
        con.close()
    after = {"sha256": _sha256_file(db), "size": db.stat().st_size,
             "integrity_check": _integrity(db), "fk_violations": _fk_count(db)}
    if after["integrity_check"] != "ok" or after["fk_violations"] != 0:
        raise RuntimeError(f"写入后校验失败: {after}")
    after_plan = plan_regular_open_backfill(db, manifest, evidence_base_dir=evidence_base_dir)
    return {**plan, "applied": True, "inserted_periods": inserted_periods,
            "inserted_fee_rows": inserted_fee, "backup_path": str(backup_path),
            "backup_sha256": backup_sha, "backup_integrity_check": backup_integrity,
            "db_before": before, "db_after": after, "applied_at": _now_iso(),
            "after_summary": after_plan["summary"]}
