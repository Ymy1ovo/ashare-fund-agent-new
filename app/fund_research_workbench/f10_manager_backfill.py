"""W4 维护：按 F10 基金经理变动页（jjjl）证据补录经理任职起止区间（第三方 C 级）。

- 解析 F10 经理变动一览表（起始期/截止期/基金经理/任职期间/任职回报）；
- 同一经理在连续区间内合并为一段任职（起始=最早区间起始，截止=最新区间截止；“至今”→None）；
- 仅按 fund_code→fund_master.fund_id 映射；按自然键 (fund_id, manager_name, start_date)
  跳过已有记录（保留 A-/既有来源，不覆盖），冲突/未知基金 fail-closed；
- 备份并校验后方事务写入 fund_manager_history。
"""
from __future__ import annotations

import hashlib
import html as html_lib
import json
import re
import shutil
import sqlite3
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

PHASE = "W4"
F10_MANAGER_URL = "http://fundf10.eastmoney.com/jjjl_{code}.html"
F10_SOURCE = "fundf10.eastmoney.com/jjjl"
F10_SOURCE_NAME = "天天基金F10基金经理变动页"
F10_EVIDENCE_LEVEL = "C"
F10_MANAGER_DISCLAIMER = (
    "基金经理任职区间取自天天基金 F10 基金经理变动一览页（第三方平台，"
    "非基金管理人公告原件）；证据等级 C（third_party_platform），不代表官方证据；"
    "同一经理连续出现的相邻区间合并为一段，任职期间/任职回报仅供核对。"
)
_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clean(fragment: str) -> str:
    t = re.sub(r"<[^>]+>", " ", fragment)
    t = html_lib.unescape(t).replace("\xa0", " ")
    return re.sub(r"\s+", " ", t).strip()


def _valid_date(text: str) -> bool:
    if not _DATE_RE.match(text):
        return False
    try:
        date.fromisoformat(text)
        return True
    except ValueError:
        return False


def _manager_table_rows(html: str) -> list[list[str]]:
    for tm in re.finditer(r"<table[^>]*>(.*?)</table>", html, re.S | re.I):
        before = html[max(0, tm.start() - 1200):tm.start()]
        if "起始期" not in before and "起始期" not in tm.group(1):
            continue
        rows: list[list[str]] = []
        for rm in re.finditer(r"<tr[^>]*>(.*?)</tr>", tm.group(1), re.S | re.I):
            cells = [_clean(c) for c in re.findall(
                r"<t[dh][^>]*>(.*?)</t[dh]>", rm.group(1), re.S | re.I)]
            if cells:
                rows.append(cells)
        if rows:
            return rows
    return []


def parse_f10_manager_history(html: str, fund_code: str) -> dict[str, Any]:
    """解析 F10 经理变动表并合并连续任职区间；不合法行记录到 skipped。"""
    if not isinstance(html, str) or not html.strip():
        raise ValueError("F10 经理页内容为空")
    rows = _manager_table_rows(html)
    periods: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    header_seen = False
    for cells in rows:
        if len(cells) < 4:
            skipped.append({"cells": cells, "reason": "列数不足"})
            continue
        if not header_seen and "起始期" in cells[0]:
            header_seen = True
            continue
        start_text, end_text, mgr_text = cells[0].strip(), cells[1].strip(), cells[2].strip()
        if not _valid_date(start_text):
            skipped.append({"cells": cells, "reason": "起始期无法解析"})
            continue
        if end_text in ("至今", "今", ""):
            end_date = None
        elif _valid_date(end_text):
            end_date = end_text
        else:
            skipped.append({"cells": cells, "reason": "截止期无法解析"})
            continue
        if end_date is not None and date.fromisoformat(end_date) < date.fromisoformat(start_text):
            skipped.append({"cells": cells, "reason": "截止期早于起始期"})
            continue
        names = [n for n in re.split(r"\s+", mgr_text) if n]
        if not names:
            skipped.append({"cells": cells, "reason": "基金经理为空"})
            continue
        periods.append({
            "start_date": start_text, "end_date": end_date, "managers": names,
            "period_text": cells[3].strip() if len(cells) > 3 else "",
            "return_text": cells[4].strip() if len(cells) > 4 else "",
        })
    periods.sort(key=lambda p: p["start_date"])
    # 同一经理的连续区间合并
    blocks: dict[str, list[dict[str, Any]]] = {}
    for p in periods:
        pstart = date.fromisoformat(p["start_date"])
        pend = date.fromisoformat(p["end_date"]) if p["end_date"] else None
        for name in p["managers"]:
            mgr_blocks = blocks.setdefault(name, [])
            merged = False
            if mgr_blocks:
                last = mgr_blocks[-1]
                last_end = date.fromisoformat(last["end_date"]) if last["end_date"] else None
                contiguous = last_end is None or pstart <= last_end + timedelta(days=1)
                if contiguous and last_end is not None:
                    last["end_date"] = p["end_date"]
                    last["periods"].append({"start_date": p["start_date"],
                                            "end_date": p["end_date"],
                                            "period_text": p["period_text"]})
                    merged = True
                elif contiguous:
                    merged = True
            if not merged:
                mgr_blocks.append({
                    "manager_name": name, "start_date": p["start_date"],
                    "end_date": p["end_date"],
                    "periods": [{"start_date": p["start_date"],
                                 "end_date": p["end_date"],
                                 "period_text": p["period_text"]}],
                })
    tenures: list[dict[str, Any]] = []
    for name in sorted(blocks):
        for b in blocks[name]:
            tenures.append({
                "fund_code": fund_code, "manager_name": b["manager_name"],
                "start_date": b["start_date"], "end_date": b["end_date"],
                "period_count": len(b["periods"]), "periods": b["periods"],
            })
    tenures.sort(key=lambda x: (x["start_date"], x["manager_name"]))
    return {"fund_code": fund_code, "tenures": tenures, "skipped": skipped,
            "labels": ["经理变动一览"] if rows else []}


def fetch_f10_manager_page(fund_code: str, *, transport: Callable | None = None,
                           timeout: int = 20) -> dict[str, Any]:
    url = F10_MANAGER_URL.format(code=fund_code)
    fetched_at = _now_iso()
    try:
        if transport is not None:
            raw, status = transport(url, timeout)
        else:
            req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw, status = resp.read(), int(getattr(resp, "status", 200))
        if status != 200:
            return {"ok": False, "url": url, "fetched_at": fetched_at,
                    "error": f"HTTP status {status}"}
        html = raw.decode("utf-8", errors="replace") if isinstance(raw, (bytes, bytearray)) else str(raw)
        return {"ok": True, "url": url, "fetched_at": fetched_at,
                "page_sha256": hashlib.sha256(html.encode("utf-8")).hexdigest(),
                "html": html}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "url": url, "fetched_at": fetched_at,
                "error": f"{type(exc).__name__}: {exc}"}


def collect_f10_manager_evidence(fund_codes: Iterable[str], *,
                                 transport: Callable | None = None,
                                 timeout: int = 20) -> dict[str, Any]:
    codes = sorted({str(c).strip() for c in fund_codes})
    items: list[dict[str, Any]] = []
    pages: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for code in codes:
        page = fetch_f10_manager_page(code, transport=transport, timeout=timeout)
        meta = {k: v for k, v in page.items() if k != "html"}
        pages.append(meta)
        if not page.get("ok"):
            errors.append({"fund_code": code, "error": page.get("error")})
            continue
        try:
            parsed = parse_f10_manager_history(page["html"], code)
        except ValueError as exc:
            errors.append({"fund_code": code, "error": f"parse: {exc}"})
            continue
        if not parsed["tenures"]:
            errors.append({"fund_code": code, "error": "未解析到经理任职区间"})
        for sk in parsed["skipped"]:
            skipped.append({"fund_code": code, **sk})
        for t in parsed["tenures"]:
            items.append({
                **t,
                "source_name": F10_SOURCE_NAME,
                "source_url": page["url"],
                "evidence_level": F10_EVIDENCE_LEVEL,
                "fetched_at": page["fetched_at"],
                "page_sha256": page["page_sha256"],
            })
    return {
        "phase": PHASE, "generated_at": _now_iso(),
        "research_only": True, "is_formal_advice": False,
        "source": F10_SOURCE, "source_name": F10_SOURCE_NAME,
        "evidence_level": F10_EVIDENCE_LEVEL, "disclaimer": F10_MANAGER_DISCLAIMER,
        "requested_codes": codes, "items": items, "errors": errors,
        "skipped": skipped, "pages": pages,
    }


def validate_manager_manifest(manifest: Any) -> dict[str, Any]:
    raw = manifest.get("items") if isinstance(manifest, Mapping) else manifest
    errors: list[str] = []
    normalized: list[dict[str, Any]] = []
    if not isinstance(raw, list):
        return {"valid": False, "error_count": 1,
                "errors": ["manifest 必须包含 items 列表"], "items": []}
    seen: set[tuple[str, str, str]] = set()
    for idx, it in enumerate(raw):
        prefix = f"items[{idx}]"
        if not isinstance(it, Mapping):
            errors.append(f"{prefix}: 必须是对象")
            continue
        code = str(it.get("fund_code") or "").strip()
        if not (len(code) == 6 and code.isdigit()):
            errors.append(f"{prefix}: fund_code 非法")
        name = str(it.get("manager_name") or "").strip()
        if not name:
            errors.append(f"{prefix}: manager_name 为空")
        start = str(it.get("start_date") or "").strip()
        if not _valid_date(start):
            errors.append(f"{prefix}: start_date 非法")
        end_raw = it.get("end_date")
        end = None if end_raw in (None, "") else str(end_raw).strip()
        if end is not None:
            if not _valid_date(end):
                errors.append(f"{prefix}: end_date 非法")
            elif _valid_date(start) and date.fromisoformat(end) < date.fromisoformat(start):
                errors.append(f"{prefix}: end_date 早于 start_date")
        source_url = str(it.get("source_url") or "").strip()
        if not source_url.startswith(("http://", "https://")):
            errors.append(f"{prefix}: source_url 非法")
        if not str(it.get("page_sha256") or "").strip():
            errors.append(f"{prefix}: 缺少 page_sha256")
        if str(it.get("evidence_level") or "") not in ("A", "A-", "B", "C"):
            errors.append(f"{prefix}: evidence_level 非法")
        if not str(it.get("fetched_at") or "").strip():
            errors.append(f"{prefix}: fetched_at 为空")
        key = (code, name, start)
        if key in seen:
            errors.append(f"{prefix}: 重复自然键 fund_code+manager_name+start_date {key}")
        seen.add(key)
        normalized.append({
            "fund_code": code, "manager_name": name,
            "start_date": start, "end_date": end,
            "period_count": int(it.get("period_count") or 1),
            "periods": it.get("periods") or [],
            "source_name": str(it.get("source_name") or F10_SOURCE_NAME),
            "source_url": source_url,
            "evidence_level": str(it.get("evidence_level") or F10_EVIDENCE_LEVEL),
            "fetched_at": str(it.get("fetched_at") or ""),
            "page_sha256": str(it.get("page_sha256") or ""),
        })
    return {"valid": not errors, "error_count": len(errors),
            "errors": errors, "items": normalized}


def plan_manager_backfill(db_path: Path | str, manifest: Any) -> dict[str, Any]:
    validated = validate_manager_manifest(manifest)
    base = {"phase": PHASE, "research_only": True, "is_formal_advice": False,
            "valid": validated["valid"], "errors": validated["errors"]}
    if not validated["valid"]:
        return {**base, "status": "invalid",
                "summary": {"planned_insert": 0, "skip_existing": 0, "conflict": 0},
                "actions": []}
    items = validated["items"]
    codes = sorted({i["fund_code"] for i in items})
    con = sqlite3.connect("file:" + Path(db_path).as_posix() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        code_to_id: dict[str, int] = {}
        if codes:
            for r in con.execute(
                    "SELECT fund_id, fund_code_primary FROM fund_master WHERE fund_code_primary IN ("
                    + ",".join("?" for _ in codes) + ")", tuple(codes)):
                code_to_id[str(r["fund_code_primary"])] = int(r["fund_id"])
        existing: set[tuple[int, str, str]] = set()
        for r in con.execute(
                "SELECT fund_id, manager_name, COALESCE(start_date,'__unknown__') AS sd "
                "FROM fund_manager_history"):
            existing.add((int(r["fund_id"]), str(r["manager_name"]), str(r["sd"])))
    finally:
        con.close()
    actions: list[dict[str, Any]] = []
    counts = {"planned_insert": 0, "skip_existing": 0, "conflict": 0}
    for it in items:
        fid = code_to_id.get(it["fund_code"])
        if fid is None:
            counts["conflict"] += 1
            actions.append({**it, "action": "conflict", "reason": "fund_not_found"})
            continue
        key = (fid, it["manager_name"], it["start_date"])
        if key in existing:
            counts["skip_existing"] += 1
            actions.append({**it, "action": "skip_existing", "fund_id": fid,
                            "reason": "natural_key_exists"})
        else:
            counts["planned_insert"] += 1
            actions.append({**it, "action": "insert", "fund_id": fid})
    return {**base, "status": "ok" if counts["conflict"] == 0 else "conflict",
            "summary": counts, "actions": actions}


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _integrity(path: Path) -> str:
    c = sqlite3.connect("file:" + path.as_posix() + "?mode=ro", uri=True)
    try:
        return str(c.execute("PRAGMA integrity_check").fetchone()[0])
    finally:
        c.close()


def apply_manager_backfill(db_path: Path | str, manifest: Any, *,
                           backup_dir: Path | str, apply: bool = False,
                           backup_prefix: str = "fund_agent.backup_w4_manager_tenure"
                           ) -> dict[str, Any]:
    db = Path(db_path)
    plan = plan_manager_backfill(db, manifest)
    if not apply:
        return {**plan, "applied": False, "inserted_count": 0,
                "backup_path": None, "backup_sha256": None,
                "backup_integrity_check": None}
    if plan["status"] != "ok":
        return {**plan, "applied": False, "inserted_count": 0,
                "backup_path": None, "backup_sha256": None,
                "backup_integrity_check": None}
    inserts = [a for a in plan["actions"] if a["action"] == "insert"]
    if not inserts:
        return {**plan, "applied": True, "inserted_count": 0,
                "backup_path": None, "backup_sha256": None,
                "backup_integrity_check": None,
                "db_after": {"sha256": _sha256_file(db), "size": db.stat().st_size,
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
        raise RuntimeError(
            f"备份校验失败: sha_match={backup_sha == before_sha} integrity={backup_integrity}")
    now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    con = sqlite3.connect(db, timeout=10)
    try:
        con.execute("PRAGMA busy_timeout = 5000")
        con.execute("BEGIN")
        for a in inserts:
            detail = json.dumps({
                "disclaimer": F10_MANAGER_DISCLAIMER,
                "source_url": a["source_url"],
                "fetched_at": a["fetched_at"],
                "page_sha256": a["page_sha256"],
                "period_count": a["period_count"],
                "periods": a["periods"],
            }, ensure_ascii=False)
            con.execute(
                "INSERT INTO fund_manager_history "
                "(fund_id, manager_name, company, start_date, end_date, tenure_days, "
                "source, ingested_at, announcement_id, announcement_url, evidence_level, "
                "change_type, detail) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (int(a["fund_id"]), a["manager_name"], None,
                 a["start_date"], a["end_date"], None,
                 F10_SOURCE, now, None, a["source_url"], a["evidence_level"],
                 "tenure_history", detail))
        con.commit()
    except Exception as exc:  # noqa: BLE001
        con.rollback()
        raise RuntimeError(
            f"经理任职写入失败，已回滚: {type(exc).__name__}: {exc}") from exc
    finally:
        con.close()
    after_plan = plan_manager_backfill(db, manifest)
    return {
        **plan, "applied": True, "inserted_count": len(inserts),
        "backup_path": str(backup_path), "backup_sha256": backup_sha,
        "backup_integrity_check": backup_integrity,
        "after_summary": after_plan["summary"],
        "db_after": {"sha256": _sha256_file(db), "size": db.stat().st_size,
                     "integrity_check": _integrity(db)},
    }
