"""阶段 3B-31：年度费率数据补录（天天基金 F10 第三方 C 级，备份后事务写入）。

流程：只读生成缺失份额清单 → 抓取 F10 费率页 → 解析管理费/托管费/销售服务费 →
严格校验（复用 3B-30）→ 只读预演 → 独立备份 → 事务插入 fund_fee_rules。
不伪造数据、不填 0；证据等级如实标为 C（第三方平台，非官方原件）。
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import sqlite3
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from app.fund_research_workbench.backfill_prep import (
    BACKFILL_NOTE, plan_backfill, validate_backfill_manifest,
)
from app.fund_research_workbench.data_access_ro import (
    WorkbenchDataError, query, ro_session,
)

PHASE = "3B-31"
F10_SOURCE = "fundf10.eastmoney.com"
F10_SOURCE_NAME = "天天基金F10费率页"
F10_EVIDENCE_LEVEL = "C"
F10_DISCLAIMER = (
    "第三方平台天天基金 F10 费率页快照，未回源基金管理人官网或公告原件；"
    "证据等级 C（third_party_platform），不代表官方证据；不用于推断历史生效区间。"
)
F10_ANNUAL_TYPES = ("management", "custody", "sales_service")
_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
_URL_TMPL = "http://fundf10.eastmoney.com/jjfl_{code}.html"
_URL_JBGK_TMPL = "http://fundf10.eastmoney.com/jbgk_{code}.html"
_CODE_RE = re.compile(r"^[0-9]{6}$")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _strip_html(html: str) -> str:
    text = re.sub(r"<script\b.*?</script>", " ", html, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<style\b.*?</style>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text)


def parse_f10_jjfl_page(html: str, share_code: str) -> dict[str, Any]:
    """解析 F10 费率页中的管理费/托管费/销售服务费率；`---` 返回 None（不填 0）。"""
    if not isinstance(html, str) or not html.strip():
        raise ValueError("F10 页面内容为空")
    plain = _strip_html(html)

    def grab(label: str) -> float | None:
        m = re.search(
            re.escape(label) + r"\s+([0-9]+(?:\.[0-9]+)?)\s*%\s*(?:（每年）)?",
            plain)
        if m:
            rate = float(m.group(1)) / 100.0
            if not math.isfinite(rate) or rate < 0 or rate > 1:
                raise ValueError(f"{label} 费率越界: {m.group(1)}%")
            return rate
        if re.search(re.escape(label) + r"\s+---", plain):
            return None
        return None

    result = {
        "share_code": share_code,
        "management": grab("管理费率"),
        "custody": grab("托管费率"),
        "sales_service": grab("销售服务费率"),
    }
    idx = plain.find("管理费率")
    result["raw_snippet"] = plain[max(0, idx - 80):idx + 220] if idx >= 0 else ""
    return result


def fetch_f10_page(share_code: str, *, transport: Callable | None = None,
                   timeout: int = 15, page: str = "jjfl") -> dict[str, Any]:
    """抓取单个份额 F10 费率页/基本概况页（每只一次请求，无重试）。"""
    if not _CODE_RE.match(share_code):
        raise WorkbenchDataError(f"非法份额代码: {share_code!r}")
    if page not in ("jjfl", "jbgk"):
        raise WorkbenchDataError(f"非法 F10 页面类型: {page!r}")
    url = (_URL_TMPL if page == "jjfl" else _URL_JBGK_TMPL).format(code=share_code)
    fetched_at = _now_iso()
    try:
        if transport is not None:
            body, status = transport(url, timeout)
        else:
            req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read()
                status = getattr(resp, "status", 200)
        if status != 200:
            return {"share_code": share_code, "url": url, "ok": False,
                    "page": page, "error": f"HTTP {status}",
                    "fetched_at": fetched_at}
        raw = body if isinstance(body, bytes) else str(body).encode("utf-8")
        html = raw.decode("utf-8", errors="replace")
        return {
            "share_code": share_code, "url": url, "ok": True, "html": html,
            "page": page,
            "page_sha256": hashlib.sha256(raw).hexdigest(),
            "fetched_at": fetched_at,
        }
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        return {"share_code": share_code, "url": url, "ok": False,
                "page": page,
                "error": f"{type(exc).__name__}: {exc}"[:300],
                "fetched_at": fetched_at}


def collect_f10_fee_evidence(share_codes: Iterable[str], *,
                             transport: Callable | None = None,
                             timeout: int = 15,
                             delay_seconds: float = 0.0,
                             progress: Callable[[int, int, str], None] | None = None
                             ) -> dict[str, Any]:
    """抓取并解析一批份额的年度费率证据；失败逐只记录，不伪造、不重试放大。"""
    codes = sorted({str(c).strip() for c in share_codes})
    items: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    pages: list[dict[str, Any]] = []
    for idx, code in enumerate(codes, 1):
        page = fetch_f10_page(code, transport=transport, timeout=timeout, page="jjfl")
        pages.append({k: v for k, v in page.items() if k != "html"})
        parsed: dict[str, Any] | None = None
        chosen_page = page
        if page.get("ok"):
            try:
                parsed = parse_f10_jjfl_page(page["html"], code)
            except ValueError as exc:
                parsed = None
                page_error = f"parse: {exc}"
            else:
                page_error = None
        else:
            page_error = page.get("error")
        found_any = bool(parsed) and any(
            parsed.get(ft) is not None for ft in F10_ANNUAL_TYPES)
        if not found_any:
            # 终止份额 jjfl 费率页可能不再提供数据，回退 jbgk 基本概况页
            fb = fetch_f10_page(code, transport=transport, timeout=timeout, page="jbgk")
            pages.append({k: v for k, v in fb.items() if k != "html"})
            if fb.get("ok"):
                try:
                    fb_parsed = parse_f10_jjfl_page(fb["html"], code)
                except ValueError as exc:
                    fb_parsed = None
                    page_error = f"parse: {exc}"
                else:
                    page_error = None
                    if any(fb_parsed.get(ft) is not None for ft in F10_ANNUAL_TYPES):
                        parsed = fb_parsed
                        chosen_page = fb
                        found_any = True
            else:
                if not page_error:
                    page_error = fb.get("error")
        if not found_any or parsed is None:
            errors.append({"share_code": code,
                           "error": page_error or "未解析到年度费率字段"})
            if progress:
                progress(idx, len(codes), code)
            if delay_seconds and idx < len(codes):
                time.sleep(delay_seconds)
            continue
        for fee_type in F10_ANNUAL_TYPES:
            rate = parsed.get(fee_type)
            if rate is None:
                continue
            item = {
                "share_code": code,
                "fee_type": fee_type,
                "rate": rate,
                "source_name": F10_SOURCE_NAME,
                "source_url": chosen_page["url"],
                "evidence_level": F10_EVIDENCE_LEVEL,
                "effective_from": None,
                "zero_fee_evidence": (
                    "F10费率页显示 0.00%（每年）" if rate == 0 else ""),
                "note": (
                    f"F10第三方页面快照 page={chosen_page.get('page')} "
                    f"fetched_at={chosen_page['fetched_at']} "
                    f"sha256={chosen_page['page_sha256'][:16]}…；未回源官方公告"),
                "fetched_at": chosen_page["fetched_at"],
                "page_sha256": chosen_page["page_sha256"],
                "page_type": chosen_page.get("page"),
                "raw_snippet": parsed.get("raw_snippet", ""),
            }
            items.append(item)
        if progress:
            progress(idx, len(codes), code)
        if delay_seconds and idx < len(codes):
            time.sleep(delay_seconds)
    return {
        "phase": PHASE,
        "generated_at": _now_iso(),
        "research_only": True,
        "is_formal_advice": False,
        "notice": BACKFILL_NOTE,
        "source": F10_SOURCE,
        "evidence_level": F10_EVIDENCE_LEVEL,
        "disclaimer": F10_DISCLAIMER,
        "requested_codes": codes,
        "items": items,
        "errors": errors,
        "pages": pages,
    }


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


def apply_backfill(db_path: Path | str, manifest: Mapping[str, Any], *,
                   backup_dir: Path | str,
                   apply: bool = False,
                   backup_prefix: str = "fund_agent.backup_3b31") -> dict[str, Any]:
    """校验+只读预演；apply=True 时先独立备份再事务写入 fund_fee_rules。"""
    db = Path(db_path)
    validated = validate_backfill_manifest(manifest)
    if not validated["valid"]:
        return {
            "phase": PHASE, "applied": False, "status": "invalid",
            "errors": validated["errors"], "backup_path": None,
            "inserted_count": 0,
        }
    plan = plan_backfill(db, manifest)
    if not apply:
        return {**plan, "applied": False, "backup_path": None,
                "inserted_count": 0}
    if plan["status"] != "ok":
        return {**plan, "applied": False, "backup_path": None,
                "inserted_count": 0}
    inserts = [a for a in plan["actions"] if a.get("action") == "insert"]
    if not inserts:
        return {
            **plan, "applied": True, "inserted_count": 0,
            "backup_path": None,
            "db_after": {
                "sha256": _sha256_file(db),
                "size": db.stat().st_size,
                "mtime_ns": db.stat().st_mtime_ns,
                "integrity_check": _integrity(db),
            },
        }

    bdir = Path(backup_dir)
    bdir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = bdir / f"{backup_prefix}_{ts}.db"
    suffix = 1
    while backup_path.exists():
        backup_path = bdir / f"{backup_prefix}_{ts}_{suffix}.db"
        suffix += 1
    src_sha_before = _sha256_file(db)
    shutil.copy2(db, backup_path)
    backup_sha = _sha256_file(backup_path)
    backup_integrity = _integrity(backup_path)
    if backup_sha != src_sha_before or backup_integrity != "ok":
        raise WorkbenchDataError(
            f"备份校验失败: sha_match={backup_sha == src_sha_before} integrity={backup_integrity}")

    raw_items = manifest.get("items") if isinstance(manifest, Mapping) else manifest
    extras = {(str(it.get("share_code")), str(it.get("fee_type"))): it
              for it in (raw_items or []) if isinstance(it, Mapping)}
    now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    conn = sqlite3.connect(db, timeout=10)
    try:
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("BEGIN")
        for a in inserts:
            key = (str(a["share_code"]), str(a["fee_type"]))
            extra = extras.get(key, {})
            fetched_at = str(extra.get("fetched_at") or now)
            page_sha = extra.get("page_sha256")
            detail = json.dumps({
                "disclaimer": F10_DISCLAIMER,
                "source_url": a["source_url"],
                "fetched_at": fetched_at,
                "page_sha256": page_sha,
                "zero_fee_evidence": a.get("zero_fee_evidence"),
                "note": a.get("note"),
            }, ensure_ascii=False)
            conn.execute(
                "INSERT INTO fund_fee_rules "
                "(share_class_id, fee_type, tier_order, rate, rate_original, "
                "is_annual, source, evidence_level, source_name, source_url, "
                "fetched_at, ingested_at, detail) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (int(a["share_class_id"]), a["fee_type"], 0, float(a["rate"]),
                 float(a["rate"]), 1, F10_SOURCE, F10_EVIDENCE_LEVEL,
                 F10_SOURCE_NAME, a["source_url"], fetched_at, now, detail))
        conn.commit()
    except Exception as exc:
        conn.rollback()
        raise WorkbenchDataError(
            f"费率补录写入失败，已回滚: {type(exc).__name__}: {exc}") from exc
    finally:
        conn.close()

    return {
        **plan,
        "applied": True,
        "inserted_count": len(inserts),
        "backup_path": str(backup_path),
        "backup_sha256": backup_sha,
        "backup_integrity_check": backup_integrity,
        "db_after": {
            "sha256": _sha256_file(db),
            "size": db.stat().st_size,
            "mtime_ns": db.stat().st_mtime_ns,
            "integrity_check": _integrity(db),
        },
    }


ANNUAL_COLUMN_MAP = {
    "management": "management_fee",
    "custody": "custody_fee",
    "sales_service": "sales_service_fee",
}


def plan_annual_fee_columns(db_path: Path | str) -> dict[str, Any]:
    """只读生成 fund_share_classes 年度费率冗余列回填计划（源自 fund_fee_rules）。"""
    db = Path(db_path)
    with ro_session(db) as conn:
        cols = {r[1] for r in query(
            conn, "PRAGMA table_info(fund_share_classes)", what="份额表列检查")}
        missing = [c for c in ANNUAL_COLUMN_MAP.values() if c not in cols]
        if missing:
            raise WorkbenchDataError(f"fund_share_classes 缺少年度费率列: {missing}")
        fee_rows = [dict(r) for r in query(
            conn,
            "SELECT share_class_id, fee_type, rate FROM fund_fee_rules "
            "WHERE fee_type IN ('management','custody','sales_service')",
            what="年度费率查询")]
        fees: dict[int, dict[str, float]] = {}
        for r in fee_rows:
            sid = int(r["share_class_id"])
            ft = str(r["fee_type"])
            raw = r.get("rate")
            if raw is None:
                # 明确 NULL 保持 NULL，不填 0
                continue
            val = float(raw)
            if not math.isfinite(val) or val < 0 or val > 1:
                raise WorkbenchDataError(f"份额 {sid} {ft} 费率越界: {raw!r}")
            bucket = fees.setdefault(sid, {})
            if ft in bucket and not math.isclose(bucket[ft], val, abs_tol=1e-12):
                raise WorkbenchDataError(
                    f"份额 {sid} {ft} 存在多个不同费率，拒绝自动回填冗余列")
            bucket[ft] = val
        current_rows = [dict(r) for r in query(
            conn,
            "SELECT share_class_id, management_fee, custody_fee, sales_service_fee "
            "FROM fund_share_classes ORDER BY share_class_id",
            what="现有年度费率列查询")]
    updates: list[dict[str, Any]] = []
    for cur in current_rows:
        sid = int(cur["share_class_id"])
        bucket = fees.get(sid, {})
        new_vals: dict[str, float | None] = {}
        changed: dict[str, float] = {}
        for ft, col in ANNUAL_COLUMN_MAP.items():
            target = bucket.get(ft)
            existing = cur.get(col)
            if target is None:
                new_vals[col] = existing
            else:
                new_vals[col] = target
                if existing is None or not math.isclose(
                        float(existing), target, abs_tol=1e-12):
                    changed[col] = target
        if changed:
            updates.append({
                "share_class_id": sid,
                "management_fee": new_vals.get("management_fee"),
                "custody_fee": new_vals.get("custody_fee"),
                "sales_service_fee": new_vals.get("sales_service_fee"),
                "changed_fields": sorted(changed),
            })
    return {
        "phase": PHASE,
        "research_only": True,
        "is_formal_advice": False,
        "notice": BACKFILL_NOTE,
        "summary": {
            "share_class_total": len(current_rows),
            "share_classes_with_any_update": len(updates),
            "update_field_count": sum(len(u["changed_fields"]) for u in updates),
        },
        "updates": updates,
    }


def apply_annual_fee_columns(db_path: Path | str, *, backup_dir: Path | str,
                             apply: bool = False,
                             backup_prefix: str = "fund_agent.backup_3b34"
                             ) -> dict[str, Any]:
    """回填 fund_share_classes 年度费率冗余列；默认 dry-run，apply=True 先备份再事务写入。"""
    db = Path(db_path)
    plan = plan_annual_fee_columns(db)
    if not apply:
        return {**plan, "status": "ok", "applied": False,
                "backup_path": None, "updated_rows": 0}
    updates = plan["updates"]
    if not updates:
        return {
            **plan, "status": "ok", "applied": True, "backup_path": None,
            "updated_rows": 0,
            "db_after": {
                "sha256": _sha256_file(db),
                "size": db.stat().st_size,
                "mtime_ns": db.stat().st_mtime_ns,
                "integrity_check": _integrity(db),
            },
        }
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
    conn = sqlite3.connect(db, timeout=10)
    try:
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("BEGIN")
        for u in updates:
            conn.execute(
                "UPDATE fund_share_classes SET management_fee=?, custody_fee=?, "
                "sales_service_fee=? WHERE share_class_id=?",
                (u.get("management_fee"), u.get("custody_fee"),
                 u.get("sales_service_fee"), int(u["share_class_id"])))
        conn.commit()
    except Exception as exc:
        conn.rollback()
        raise WorkbenchDataError(
            f"年度费率冗余列回填失败，已回滚: {type(exc).__name__}: {exc}") from exc
    finally:
        conn.close()
    return {
        **plan,
        "status": "ok",
        "applied": True,
        "updated_rows": len(updates),
        "backup_path": str(backup_path),
        "backup_sha256": backup_sha,
        "backup_integrity_check": backup_integrity,
        "db_after": {
            "sha256": _sha256_file(db),
            "size": db.stat().st_size,
            "mtime_ns": db.stat().st_mtime_ns,
            "integrity_check": _integrity(db),
        },
    }
