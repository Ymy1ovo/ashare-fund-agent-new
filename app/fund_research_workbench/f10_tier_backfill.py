"""阶段 3B-35：F10 申购/赎回费率阶梯补录（第三方 C 级，备份后事务写入）。

解析天天基金 F10 费率页的申购（前端）/赎回阶梯表；严格校验；只读预演；
独立备份后事务写入 fund_fee_rules。固定费用行、后端申购、特殊条款不硬填。
"""
from __future__ import annotations

import hashlib
import html as html_lib
import json
import math
import re
import shutil
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from app.fund_research_workbench.data_access_ro import (
    WorkbenchDataError, query, ro_session, table_exists,
)
from app.fund_research_workbench.f10_fee_backfill import (
    F10_DISCLAIMER, F10_EVIDENCE_LEVEL, F10_SOURCE, F10_SOURCE_NAME,
    fetch_f10_page,
)

PHASE = "3B-35"
TIER_FEE_TYPES = ("purchase", "redemption")
_ALLOWED_EVIDENCE = ("A", "A-", "B", "C")
_CODE_RE = re.compile(r"^[0-9]{6}$")
_AMOUNT_UNITS = {"元": 1.0, "万": 10000.0, "万元": 10000.0,
                 "亿": 100000000.0, "亿元": 100000000.0}
_DAY_UNITS = {"天": 1.0, "日": 1.0, "月": 30.0, "个月": 30.0, "年": 365.0}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clean_text(fragment: str) -> str:
    text = re.sub(r"<[^>]+>", " ", fragment)
    text = html_lib.unescape(text).replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def _labeled_tables(html: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for tm in re.finditer(r"<table[^>]*>(.*?)</table>", html, re.S | re.I):
        before = html[max(0, tm.start() - 1600):tm.start()]
        labels = list(re.finditer(r"<h4[^>]*>(.*?)</h4>", before, re.S | re.I))
        if not labels:
            labels = list(re.finditer(
                r'<label[^>]*class="[^"]*left[^"]*"[^>]*>(.*?)</label>',
                before, re.S | re.I))
        if not labels:
            continue
        out.append((_clean_text(labels[-1].group(1)), tm.group(1)))
    return out


def _table_rows(table_html: str) -> list[list[str]]:
    rows: list[list[str]] = []
    for rm in re.finditer(r"<tr[^>]*>(.*?)</tr>", table_html, re.S | re.I):
        cells = [_clean_text(c) for c in re.findall(
            r"<t[dh][^>]*>(.*?)</t[dh]>", rm.group(1), re.S | re.I)]
        if cells:
            rows.append(cells)
    return rows


def _parse_percent(text: str) -> float | None:
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*%", text)
    if not m:
        return None
    return round(float(m.group(1)) / 100.0, 8)


def _is_explicit_zero_text(text: str) -> bool:
    """F10 表格中的显式零费表述（不收取/不收费/--- 且费率列 0.00%）。"""
    s = str(text or "").strip()
    if s in {"---", "--", "-", "—", "——", "–"}:
        return True
    return any(k in s for k in ("不收取", "不收费", "免收", "不收赎回", "不收申购"))


def _parse_amount(text: str) -> float | None:
    s = text.replace(",", "").replace(" ", "")
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)(亿元|万元|亿|万|元)", s)
    if not m:
        return None
    return float(m.group(1)) * _AMOUNT_UNITS[m.group(2)]


def _parse_purchase_range(text: str) -> tuple[float, float | None] | None:
    s = text.replace(" ", "").replace("，", ",")
    if "小于等于" in s or "以内" in s:
        return None
    m = re.match(r"^小于(.+)$", s)
    if m:
        upper = _parse_amount(m.group(1))
        return (0.0, upper) if upper is not None else None
    m = re.match(r"^大于等于(.+?),小于(.+)$", s)
    if m:
        lo, hi = _parse_amount(m.group(1)), _parse_amount(m.group(2))
        return (lo, hi) if lo is not None and hi is not None else None
    m = re.match(r"^大于等于(.+)$", s)
    if m:
        lo = _parse_amount(m.group(1))
        return (lo, None) if lo is not None else None
    m = re.match(r"^(.+?)以上$", s)
    if m:
        lo = _parse_amount(m.group(1))
        return (lo, None) if lo is not None else None
    m = re.match(r"^(.+?)以下$", s)
    if m:
        hi = _parse_amount(m.group(1))
        return (0.0, hi) if hi is not None else None
    return None


def _parse_days(text: str) -> int | None:
    s = text.replace(" ", "")
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)(个月|月|年|天|日)", s)
    if not m:
        return None
    days = float(m.group(1)) * _DAY_UNITS[m.group(2)]
    if abs(days - round(days)) > 1e-6:
        return None
    return int(round(days))


def _parse_holding_range(text: str) -> tuple[int, int | None, bool] | None:
    s = text.replace(" ", "").replace("，", ",")
    if "不收取" in s or "不收费" in s:
        return None
    m = re.match(r"^小于等于(.+)$", s)
    if m:
        hi = _parse_days(m.group(1))
        return (0, hi, True) if hi is not None else None
    m = re.match(r"^小于(.+)$", s)
    if m:
        hi = _parse_days(m.group(1))
        return (0, hi, False) if hi is not None else None
    m = re.match(r"^大于等于(.+?),小于等于(.+)$", s)
    if m:
        lo, hi = _parse_days(m.group(1)), _parse_days(m.group(2))
        return (lo, hi, True) if lo is not None and hi is not None else None
    m = re.match(r"^大于等于(.+?),小于(.+)$", s)
    if m:
        lo, hi = _parse_days(m.group(1)), _parse_days(m.group(2))
        return (lo, hi, False) if lo is not None and hi is not None else None
    m = re.match(r"^大于(.+?),小于等于(.+)$", s)
    if m:
        lo, hi = _parse_days(m.group(1)), _parse_days(m.group(2))
        return (lo + 1, hi, True) if lo is not None and hi is not None else None
    m = re.match(r"^大于(.+?),小于(.+)$", s)
    if m:
        lo, hi = _parse_days(m.group(1)), _parse_days(m.group(2))
        return (lo + 1, hi, False) if lo is not None and hi is not None else None
    m = re.match(r"^大于等于(.+)$", s)
    if m:
        lo = _parse_days(m.group(1))
        return (lo, None, False) if lo is not None else None
    m = re.match(r"^大于(.+)$", s)
    if m:
        lo = _parse_days(m.group(1))
        return (lo + 1, None, False) if lo is not None else None
    m = re.match(r"^(.+?)(?:天|日)以内$", s)
    if m:
        hi = _parse_days(m.group(1) + "天")
        return (0, hi, True) if hi is not None else None
    m = re.match(r"^(.+?)(?:天|日)以上$", s)
    if m:
        lo = _parse_days(m.group(1) + "天")
        return (lo, None, False) if lo is not None else None
    return None


def parse_f10_jjfl_tiers(html: str, share_code: str) -> dict[str, Any]:
    """解析 F10 费率页申购（前端）与赎回阶梯表；不支持的格式记录到 skipped。"""
    if not isinstance(html, str) or not html.strip():
        raise ValueError("F10 页面内容为空")
    tables = _labeled_tables(html)
    purchase_rows: list[dict[str, Any]] = []
    redemption_rows: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    labels: list[str] = []
    for label, table_html in tables:
        labels.append(label)
        if "申购费率" in label and "后端" not in label:
            rows = _table_rows(table_html)
            order = 0
            for idx, cells in enumerate(rows):
                if idx == 0 and any("适用" in c or "费率" in c for c in cells):
                    continue
                if len(cells) < 2:
                    skipped.append({"fee_type": "purchase", "detail": " | ".join(cells),
                                    "reason": "列数不足"})
                    continue
                range_text, rate_text = cells[0], cells[1]
                if "每笔" in rate_text or "每笔" in range_text or "%" not in rate_text:
                    skipped.append({"fee_type": "purchase", "detail": range_text,
                                    "reason": "固定费用/无百分比费率"})
                    continue
                bounds = _parse_purchase_range(range_text)
                parts = [p.strip() for p in re.split(r"\|", rate_text) if p.strip()]
                rate = _parse_percent(parts[0]) if parts else None
                platform = _parse_percent(parts[1]) if len(parts) > 1 else None
                if rate == 0.0 and _is_explicit_zero_text(range_text):
                    purchase_rows.append({
                        "share_code": share_code, "fee_type": "purchase",
                        "tier_order": order,
                        "lower_bound": 0.0, "upper_bound": None,
                        "rate": 0.0, "rate_platform": platform,
                        "detail_text": f"{range_text} | {rate_text}",
                        "zero_fee_evidence": (
                            f"F10费率页申购费率表显示「{range_text}」/「{rate_text}」"),
                    })
                    order += 1
                    continue
                if bounds is None or rate is None:
                    skipped.append({"fee_type": "purchase", "detail": range_text,
                                    "reason": "区间或费率无法解析"})
                    continue
                if not (0 <= rate <= 0.10) or (
                        platform is not None and not (0 <= platform <= 0.10)):
                    skipped.append({"fee_type": "purchase", "detail": range_text,
                                    "reason": "费率越界"})
                    continue
                purchase_rows.append({
                    "share_code": share_code, "fee_type": "purchase",
                    "tier_order": order,
                    "lower_bound": bounds[0], "upper_bound": bounds[1],
                    "rate": rate, "rate_platform": platform,
                    "detail_text": range_text,
                })
                order += 1
        elif "赎回费率" in label and "后端" not in label:
            rows = _table_rows(table_html)
            order = 0
            for idx, cells in enumerate(rows):
                if idx == 0 and any("适用" in c or "费率" in c for c in cells):
                    continue
                if len(cells) < 2:
                    skipped.append({"fee_type": "redemption", "detail": " | ".join(cells),
                                    "reason": "列数不足"})
                    continue
                holding_text, rate_text = cells[0], cells[1]
                bounds = _parse_holding_range(holding_text)
                rate = _parse_percent(rate_text)
                if rate == 0.0 and _is_explicit_zero_text(holding_text):
                    redemption_rows.append({
                        "share_code": share_code, "fee_type": "redemption",
                        "tier_order": order,
                        "holding_days_min": 0, "holding_days_max": None,
                        "holding_days_max_inclusive": 0,
                        "rate": 0.0,
                        "detail_text": f"{holding_text} | {rate_text}",
                        "zero_fee_evidence": (
                            f"F10费率页赎回费率表显示「{holding_text[:160]}」/「{rate_text}」"),
                    })
                    order += 1
                    continue
                if bounds is None or rate is None:
                    skipped.append({"fee_type": "redemption", "detail": holding_text,
                                    "reason": "期限或费率无法解析/特殊条款"})
                    continue
                if not (0 <= rate <= 0.10):
                    skipped.append({"fee_type": "redemption", "detail": holding_text,
                                    "reason": "费率越界"})
                    continue
                redemption_rows.append({
                    "share_code": share_code, "fee_type": "redemption",
                    "tier_order": order,
                    "holding_days_min": bounds[0],
                    "holding_days_max": bounds[1],
                    "holding_days_max_inclusive": 1 if bounds[2] else 0,
                    "rate": rate,
                    "detail_text": holding_text,
                })
                order += 1
    return {
        "share_code": share_code,
        "purchase": purchase_rows,
        "redemption": redemption_rows,
        "skipped": skipped,
        "labels": labels,
    }


def list_tier_gap_codes(db_path: Path | str, *,
                        include_terminated: bool = False) -> list[str]:
    """只读列出缺 purchase 或 redemption 阶梯的份额代码（默认排除 terminated）。"""
    with ro_session(db_path) as conn:
        rows = [dict(r) for r in query(
            conn,
            "SELECT sc.share_class_code, COALESCE(m.lifecycle_status,'unknown') AS status, "
            "EXISTS(SELECT 1 FROM fund_fee_rules f WHERE f.share_class_id=sc.share_class_id "
            "AND f.fee_type='purchase') AS has_purchase, "
            "EXISTS(SELECT 1 FROM fund_fee_rules f WHERE f.share_class_id=sc.share_class_id "
            "AND f.fee_type='redemption') AS has_redemption "
            "FROM fund_share_classes sc JOIN fund_master m ON m.fund_id=sc.fund_id "
            "ORDER BY sc.share_class_code",
            what="交易费率缺口份额查询")]
    out = []
    for r in rows:
        if not include_terminated and str(r["status"]) == "terminated":
            continue
        if not r["has_purchase"] or not r["has_redemption"]:
            out.append(str(r["share_class_code"]))
    return sorted(set(out))


def collect_f10_tier_evidence(share_codes: Iterable[str], *,
                              transport: Callable | None = None,
                              timeout: int = 20,
                              delay_seconds: float = 0.1,
                              progress: Callable[[int, int, str], None] | None = None
                              ) -> dict[str, Any]:
    codes = sorted({str(c).strip() for c in share_codes})
    items: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    pages: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for idx, code in enumerate(codes, 1):
        page = fetch_f10_page(code, transport=transport, timeout=timeout, page="jjfl")
        pages.append({k: v for k, v in page.items() if k != "html"})
        if not page.get("ok"):
            errors.append({"share_code": code, "error": page.get("error")})
            if progress:
                progress(idx, len(codes), code)
            if delay_seconds and idx < len(codes):
                time.sleep(delay_seconds)
            continue
        try:
            parsed = parse_f10_jjfl_tiers(page["html"], code)
        except ValueError as exc:
            errors.append({"share_code": code, "error": f"parse: {exc}"})
            if progress:
                progress(idx, len(codes), code)
            if delay_seconds and idx < len(codes):
                time.sleep(delay_seconds)
            continue
        for sk in parsed["skipped"]:
            skipped.append({"share_code": code, **sk})
        for fee_type in TIER_FEE_TYPES:
            for row in parsed[fee_type]:
                item = {
                    **row,
                    "source_name": F10_SOURCE_NAME,
                    "source_url": page["url"],
                    "evidence_level": F10_EVIDENCE_LEVEL,
                    "fetched_at": page["fetched_at"],
                    "page_sha256": page["page_sha256"],
                    "zero_fee_evidence": (
                        row.get("zero_fee_evidence")
                        or ("F10费率页显示 0.00%" if float(row["rate"]) == 0 else "")),
                    "note": (
                        f"F10第三方费率页快照 fetched_at={page['fetched_at']} "
                        f"sha256={page['page_sha256'][:16]}…；未回源官方公告"),
                }
                items.append(item)
        if not parsed["purchase"] and not parsed["redemption"]:
            errors.append({"share_code": code, "error": "未解析到申购/赎回阶梯表"})
        if progress:
            progress(idx, len(codes), code)
        if delay_seconds and idx < len(codes):
            time.sleep(delay_seconds)
    return {
        "phase": PHASE,
        "generated_at": _now_iso(),
        "research_only": True,
        "is_formal_advice": False,
        "source": F10_SOURCE,
        "evidence_level": F10_EVIDENCE_LEVEL,
        "disclaimer": F10_DISCLAIMER,
        "requested_codes": codes,
        "items": items,
        "errors": errors,
        "skipped": skipped,
        "pages": pages,
    }


def validate_tier_manifest(manifest: Any) -> dict[str, Any]:
    raw = manifest.get("items") if isinstance(manifest, Mapping) else manifest
    errors: list[str] = []
    normalized: list[dict[str, Any]] = []
    if not isinstance(raw, list):
        return {"valid": False, "error_count": 1,
                "errors": ["manifest 必须为 items 列表或包含 items 列表的对象"],
                "items": []}
    seen: set[tuple[str, str, int]] = set()
    for idx, item in enumerate(raw):
        prefix = f"items[{idx}]"
        if not isinstance(item, Mapping):
            errors.append(f"{prefix}: 必须是对象")
            continue
        code = str(item.get("share_code") or "").strip()
        if not _CODE_RE.match(code):
            errors.append(f"{prefix}: share_code 必须为 6 位 ASCII 数字")
        fee_type = str(item.get("fee_type") or "").strip()
        if fee_type not in TIER_FEE_TYPES:
            errors.append(f"{prefix}: fee_type 必须为 purchase/redemption")
        order_raw = item.get("tier_order")
        order: int | None = None
        if isinstance(order_raw, bool) or not isinstance(order_raw, int) or order_raw < 0:
            errors.append(f"{prefix}: tier_order 必须为非负整数")
        else:
            order = order_raw
        rate_raw = item.get("rate")
        rate: float | None = None
        if isinstance(rate_raw, bool) or rate_raw is None or str(rate_raw).strip() == "":
            errors.append(f"{prefix}: rate 缺失或非法")
        else:
            try:
                rate = float(rate_raw)
            except (TypeError, ValueError):
                errors.append(f"{prefix}: rate 必须为数值")
            else:
                if not math.isfinite(rate) or rate < 0 or rate > 0.10:
                    errors.append(f"{prefix}: rate 必须在 [0,0.10] 内")
        source_name = str(item.get("source_name") or "").strip()
        if not source_name:
            errors.append(f"{prefix}: source_name 不能为空")
        source_url = str(item.get("source_url") or "").strip()
        if not (source_url.startswith("http://") or source_url.startswith("https://")):
            errors.append(f"{prefix}: source_url 必须为 http(s) 链接")
        evidence_level = str(item.get("evidence_level") or "").strip()
        if evidence_level not in _ALLOWED_EVIDENCE:
            errors.append(f"{prefix}: evidence_level 非法")
        fetched_at = str(item.get("fetched_at") or "").strip()
        if not fetched_at:
            errors.append(f"{prefix}: fetched_at 不能为空")
        zero_ev = str(item.get("zero_fee_evidence") or "").strip()
        if rate is not None and rate == 0 and not zero_ev:
            errors.append(f"{prefix}: rate=0 必须提供显式 zero_fee_evidence")
        lower = item.get("lower_bound")
        upper = item.get("upper_bound")
        hmin = item.get("holding_days_min")
        hmax = item.get("holding_days_max")
        max_incl = item.get("holding_days_max_inclusive", 0)
        if fee_type == "purchase":
            for name, val in (("lower_bound", lower), ("upper_bound", upper)):
                if val is not None and (isinstance(val, bool) or not isinstance(val, (int, float))
                                        or not math.isfinite(float(val)) or float(val) < 0):
                    errors.append(f"{prefix}: {name} 必须为非负数或 None")
            if lower is not None and upper is not None and float(lower) >= float(upper):
                errors.append(f"{prefix}: lower_bound 必须小于 upper_bound")
            if hmin is not None or hmax is not None:
                errors.append(f"{prefix}: purchase 不应有持有天数边界")
        elif fee_type == "redemption":
            if lower is not None or upper is not None:
                errors.append(f"{prefix}: redemption 不应有金额边界")
            for name, val in (("holding_days_min", hmin), ("holding_days_max", hmax)):
                if val is not None and (isinstance(val, bool) or not isinstance(val, int) or val < 0):
                    errors.append(f"{prefix}: {name} 必须为非负整数或 None")
            if hmin is not None and hmax is not None and int(hmin) > int(hmax):
                errors.append(f"{prefix}: holding_days_min 不能大于 holding_days_max")
            if isinstance(max_incl, bool):
                max_incl = 1 if max_incl else 0
            if max_incl not in (0, 1):
                errors.append(f"{prefix}: holding_days_max_inclusive 必须为 0/1")
        key = (code, fee_type, order if order is not None else -1)
        if key in seen:
            errors.append(f"{prefix}: 重复键 share_code+fee_type+tier_order={key}")
        seen.add(key)
        normalized.append({
            "share_code": code, "fee_type": fee_type,
            "tier_order": order, "rate": rate,
            "lower_bound": None if lower is None else float(lower),
            "upper_bound": None if upper is None else float(upper),
            "holding_days_min": hmin, "holding_days_max": hmax,
            "holding_days_max_inclusive": int(max_incl) if max_incl is not None else 0,
            "rate_platform": item.get("rate_platform"),
            "detail_text": str(item.get("detail_text") or ""),
            "source_name": source_name, "source_url": source_url,
            "evidence_level": evidence_level, "fetched_at": fetched_at,
            "page_sha256": item.get("page_sha256"),
            "zero_fee_evidence": zero_ev or None,
            "note": str(item.get("note") or "").strip() or None,
        })
    return {"valid": not errors, "error_count": len(errors),
            "errors": errors, "items": normalized}


def plan_tier_backfill(db_path: Path | str, manifest: Any) -> dict[str, Any]:
    validated = validate_tier_manifest(manifest)
    base = {
        "phase": PHASE, "research_only": True, "is_formal_advice": False,
        "valid": validated["valid"], "errors": validated["errors"],
    }
    if not validated["valid"]:
        return {**base, "status": "invalid",
                "summary": {"planned_insert": 0, "skip_existing": 0, "conflict": 0},
                "actions": []}
    items = validated["items"]
    if not items:
        return {**base, "status": "ok",
                "summary": {"planned_insert": 0, "skip_existing": 0, "conflict": 0},
                "actions": []}
    codes = sorted({i["share_code"] for i in items})
    with ro_session(db_path) as conn:
        if not table_exists(conn, "fund_share_classes") or not table_exists(conn, "fund_fee_rules"):
            raise WorkbenchDataError("数据库缺少 fund_share_classes/fund_fee_rules（fail-closed）")
        rows = [dict(r) for r in query(
            conn,
            "SELECT share_class_id, share_class_code FROM fund_share_classes "
            "WHERE share_class_code IN (" + ",".join("?" for _ in codes) + ")",
            tuple(codes), what="阶梯补录份额核对")]
        code_to_sid = {str(r["share_class_code"]): int(r["share_class_id"]) for r in rows}
        sids = sorted(set(code_to_sid.values()))
        existing_counts: dict[tuple[int, str], int] = {}
        if sids:
            fee_rows = [dict(r) for r in query(
                conn,
                "SELECT share_class_id, fee_type, COUNT(*) AS n FROM fund_fee_rules "
                "WHERE fee_type IN ('purchase','redemption') AND share_class_id IN ("
                + ",".join("?" for _ in sids) + ") GROUP BY share_class_id, fee_type",
                tuple(sids), what="已有交易费率核对")]
            for r in fee_rows:
                existing_counts[(int(r["share_class_id"]), str(r["fee_type"]))] = int(r["n"])
    actions: list[dict[str, Any]] = []
    counts = {"planned_insert": 0, "skip_existing": 0, "conflict": 0}
    for item in items:
        sid = code_to_sid.get(item["share_code"])
        if sid is None:
            counts["conflict"] += 1
            actions.append({**item, "action": "conflict", "reason": "share_not_found"})
            continue
        if existing_counts.get((sid, item["fee_type"]), 0) > 0:
            counts["skip_existing"] += 1
            actions.append({**item, "action": "skip_existing",
                            "reason": "existing_tiers_present", "share_class_id": sid})
        else:
            counts["planned_insert"] += 1
            actions.append({**item, "action": "insert", "share_class_id": sid})
    return {**base, "status": "ok" if counts["conflict"] == 0 else "conflict",
            "summary": counts, "actions": actions}


def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _integrity(path: Path) -> str:
    c = sqlite3.connect("file:" + path.as_posix() + "?mode=ro", uri=True)
    try:
        return str(c.execute("pragma integrity_check").fetchone()[0])
    finally:
        c.close()


def apply_tier_backfill(db_path: Path | str, manifest: Mapping[str, Any], *,
                        backup_dir: Path | str, apply: bool = False,
                        backup_prefix: str = "fund_agent.backup_3b35"
                        ) -> dict[str, Any]:
    db = Path(db_path)
    plan = plan_tier_backfill(db, manifest)
    if not apply:
        return {**plan, "applied": False, "backup_path": None, "inserted_count": 0}
    if plan["status"] != "ok":
        return {**plan, "applied": False, "backup_path": None, "inserted_count": 0}
    inserts = [a for a in plan["actions"] if a.get("action") == "insert"]
    if not inserts:
        return {**plan, "applied": True, "inserted_count": 0,
                "backup_path": None,
                "db_after": {
                    "sha256": _sha256_file(db), "size": db.stat().st_size,
                    "mtime_ns": db.stat().st_mtime_ns,
                    "integrity_check": _integrity(db)}}
    bdir = Path(backup_dir)
    bdir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = bdir / f"{backup_prefix}_{ts}.db"
    suffix = 1
    while backup_path.exists():
        backup_path = bdir / f"{backup_prefix}_{ts}_{suffix}.db"
        suffix += 1
    before_sha = _sha256_file(db)
    shutil.copy2(db, backup_path)
    backup_sha = _sha256_file(backup_path)
    backup_integrity = _integrity(backup_path)
    if backup_sha != before_sha or backup_integrity != "ok":
        raise WorkbenchDataError(
            f"备份校验失败: sha_match={backup_sha == before_sha} integrity={backup_integrity}")
    raw_items = manifest.get("items") if isinstance(manifest, Mapping) else manifest
    extras = {}
    for it in (raw_items or []):
        if isinstance(it, Mapping):
            extras[(str(it.get("share_code")), str(it.get("fee_type")),
                    int(it.get("tier_order", -1)))] = it
    now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    conn = sqlite3.connect(db, timeout=10)
    try:
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("BEGIN")
        for a in inserts:
            key = (str(a["share_code"]), str(a["fee_type"]), int(a["tier_order"]))
            extra = extras.get(key, {})
            page_sha = extra.get("page_sha256") or a.get("page_sha256")
            detail = json.dumps({
                "disclaimer": F10_DISCLAIMER,
                "source_url": a["source_url"],
                "fetched_at": a["fetched_at"],
                "page_sha256": page_sha,
                "detail_text": a.get("detail_text"),
                "zero_fee_evidence": a.get("zero_fee_evidence"),
                "note": a.get("note"),
            }, ensure_ascii=False)
            rate = float(a["rate"])
            rate_platform = a.get("rate_platform")
            if rate_platform is not None:
                rate_platform = float(rate_platform)
            conn.execute(
                "INSERT INTO fund_fee_rules "
                "(share_class_id, fee_type, tier_order, lower_bound, upper_bound, "
                "lower_inclusive, upper_inclusive, lower_inferred, rate, rate_original, "
                "rate_platform, platform_name, holding_days_min, holding_days_max, "
                "holding_days_min_inclusive, holding_days_max_inclusive, "
                "holding_days_min_inferred, is_annual, source, evidence_level, "
                "source_name, source_url, fetched_at, ingested_at, detail) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (int(a["share_class_id"]), a["fee_type"], int(a["tier_order"]),
                 a.get("lower_bound"), a.get("upper_bound"),
                 1 if a["fee_type"] == "purchase" else None,
                 0 if a["fee_type"] == "purchase" else None,
                 1 if (a["fee_type"] == "purchase" and a.get("lower_bound") == 0) else 0,
                 rate, rate, rate_platform,
                 "eastmoney" if rate_platform is not None else None,
                 a.get("holding_days_min"), a.get("holding_days_max"),
                 1 if a["fee_type"] == "redemption" else None,
                 a.get("holding_days_max_inclusive") if a["fee_type"] == "redemption" else None,
                 1 if (a["fee_type"] == "redemption" and a.get("holding_days_min") == 0) else 0,
                 0, F10_SOURCE, F10_EVIDENCE_LEVEL, F10_SOURCE_NAME,
                 a["source_url"], a["fetched_at"], now, detail))
        conn.commit()
    except Exception as exc:
        conn.rollback()
        raise WorkbenchDataError(
            f"交易费率阶梯写入失败，已回滚: {type(exc).__name__}: {exc}") from exc
    finally:
        conn.close()
    return {
        **plan, "applied": True, "inserted_count": len(inserts),
        "backup_path": str(backup_path), "backup_sha256": backup_sha,
        "backup_integrity_check": backup_integrity,
        "db_after": {
            "sha256": _sha256_file(db), "size": db.stat().st_size,
            "mtime_ns": db.stat().st_mtime_ns,
            "integrity_check": _integrity(db),
        },
    }
