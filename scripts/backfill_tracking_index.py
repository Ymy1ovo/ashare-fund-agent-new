"""W3 维护：按 F10 jbgk 跟踪标的证据系统回填 fund_master.tracking_index（默认 dry-run，--apply 先备份再事务更新）。

- 仅按 manifest（reports/evidence/.../tracking_index_evidence_*.json）中的 fund_code 更新
  fund_master.tracking_index；只填空值，不覆盖已有不同值（冲突 fail-closed）。
- 值须可被 normalize_benchmark 识别为已知指数族（如科创50 别名）；未知族拒绝写入。
- 备份并校验 SHA/integrity 后再事务写入，输出可追溯结果 JSON。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund.research.classification import normalize_benchmark  # noqa: E402


def _sha256(path: Path) -> str:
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


def _load_manifest(manifest_path: Path | str) -> dict[str, Any]:
    raw = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    items = raw.get("items") if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        raise ValueError("manifest 必须包含 items 列表")
    return {"raw": raw, "items": items}


def plan_tracking_index_backfill(db_path: Path | str,
                                 manifest_path: Path | str) -> dict[str, Any]:
    db = Path(db_path)
    manifest = _load_manifest(manifest_path)
    errors: list[str] = []
    by_fund: dict[str, dict[str, Any]] = {}
    for idx, it in enumerate(manifest["items"]):
        if not isinstance(it, dict):
            errors.append(f"items[{idx}]: 必须是对象")
            continue
        code = str(it.get("fund_code") or "").strip()
        val = str(it.get("f10_tracking_index") or "").strip()
        if not (len(code) == 6 and code.isdigit()):
            errors.append(f"items[{idx}]: fund_code 非法: {code!r}")
            continue
        if not val:
            errors.append(f"items[{idx}]: f10_tracking_index 为空")
            continue
        norm = normalize_benchmark(val)
        if norm.get("family") == "unknown":
            errors.append(f"items[{idx}]: 跟踪标的无法识别指数族: {code} {val!r}")
            continue
        if not str(it.get("source_url") or "").startswith(("http://", "https://")):
            errors.append(f"items[{idx}]: source_url 非法")
            continue
        if not str(it.get("page_sha256") or "").strip():
            errors.append(f"items[{idx}]: 缺少 page_sha256")
            continue
        prev = by_fund.get(code)
        if prev and prev["value"] != val:
            errors.append(f"items[{idx}]: 同一基金出现冲突跟踪标的: {code} {prev['value']!r} vs {val!r}")
            continue
        if not prev:
            by_fund[code] = {
                "fund_code": code, "value": val,
                "family": norm.get("family"), "confidence": norm.get("confidence"),
                "source_url": it.get("source_url"),
                "page_sha256": it.get("page_sha256"),
                "fetched_at": it.get("fetched_at"),
            }
    con = sqlite3.connect("file:" + db.as_posix() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    actions: list[dict[str, Any]] = []
    counts = {"planned_update": 0, "skip_existing": 0, "conflict": 0}
    try:
        for code in sorted(by_fund):
            e = by_fund[code]
            row = con.execute(
                "SELECT fund_id, tracking_index FROM fund_master WHERE fund_code_primary=?",
                (code,)).fetchone()
            if row is None:
                counts["conflict"] += 1
                actions.append({**e, "action": "conflict", "reason": "fund_not_found"})
                continue
            cur = "" if row["tracking_index"] is None else str(row["tracking_index"]).strip()
            if not cur:
                counts["planned_update"] += 1
                actions.append({**e, "action": "update", "fund_id": int(row["fund_id"])})
            elif cur == e["value"]:
                counts["skip_existing"] += 1
                actions.append({**e, "action": "skip_existing",
                                "fund_id": int(row["fund_id"])})
            else:
                counts["conflict"] += 1
                actions.append({**e, "action": "conflict", "fund_id": int(row["fund_id"]),
                                "reason": f"existing_value_differs: {cur!r}"})
    finally:
        con.close()
    status = "invalid" if errors else ("conflict" if counts["conflict"] else "ok")
    return {
        "status": status, "errors": errors, "summary": counts, "actions": actions,
        "manifest_items": len(manifest["items"]),
        "unique_funds": len(by_fund),
        "unknown_family_count": sum(1 for e in by_fund.values() if e["family"] == "unknown"),
    }


def apply_tracking_index_backfill(db_path: Path | str, manifest_path: Path | str, *,
                                  backup_dir: Path | str, apply: bool = False,
                                  backup_prefix: str = "fund_agent.backup_w3_tracking_index"
                                  ) -> dict[str, Any]:
    db = Path(db_path)
    plan = plan_tracking_index_backfill(db, manifest_path)
    base = {**plan, "applied": False, "updated_count": 0, "backup_path": None}
    if not apply:
        return base
    if plan["status"] != "ok":
        return {**base, "applied": False}
    updates = [a for a in plan["actions"] if a["action"] == "update"]
    if not updates:
        return {**base, "applied": True,
                "db_after": {"sha256": _sha256(db), "size": db.stat().st_size,
                             "integrity_check": _integrity(db)}}
    bdir = Path(backup_dir)
    bdir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = bdir / f"{backup_prefix}_{ts}.db"
    suffix = 1
    while backup_path.exists():
        backup_path = bdir / f"{backup_prefix}_{ts}_{suffix}.db"
        suffix += 1
    before_sha = _sha256(db)
    shutil.copy2(db, backup_path)
    backup_sha = _sha256(backup_path)
    backup_integrity = _integrity(backup_path)
    if backup_sha != before_sha or backup_integrity != "ok":
        raise RuntimeError(
            f"备份校验失败: sha_match={backup_sha == before_sha} integrity={backup_integrity}")
    con = sqlite3.connect(db, timeout=10)
    try:
        con.execute("PRAGMA busy_timeout = 5000")
        con.execute("BEGIN")
        updated = 0
        for a in updates:
            cur = con.execute(
                "UPDATE fund_master SET tracking_index=? "
                "WHERE fund_id=? AND (tracking_index IS NULL OR TRIM(tracking_index)='')",
                (a["value"], int(a["fund_id"])))
            updated += cur.rowcount
        if updated != len(updates):
            raise RuntimeError(f"更新行数不一致: expected={len(updates)} actual={updated}")
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    after_plan = plan_tracking_index_backfill(db, manifest_path)
    return {
        **plan, "applied": True, "updated_count": updated,
        "backup_path": str(backup_path), "backup_sha256": backup_sha,
        "backup_integrity_check": backup_integrity,
        "db_after": {"sha256": _sha256(db), "size": db.stat().st_size,
                     "integrity_check": _integrity(db)},
        "after_summary": after_plan["summary"],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="按 F10 跟踪标的证据回填 fund_master.tracking_index")
    ap.add_argument("--db", default=str(ROOT / "data" / "fund_agent.db"))
    ap.add_argument("--manifest", default=str(
        ROOT / "reports" / "evidence" / "w2_peer_tracking_index_2026-12-25"
        / "tracking_index_evidence_2026-12-25.json"))
    ap.add_argument("--backup-dir", default=str(ROOT / "data" / "backups"))
    ap.add_argument("--backup-prefix", default="fund_agent.backup_w3_tracking_index")
    ap.add_argument("--out", default=None)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)
    try:
        result = apply_tracking_index_backfill(
            Path(args.db), Path(args.manifest), backup_dir=Path(args.backup_dir),
            backup_prefix=args.backup_prefix, apply=args.apply)
        if args.out:
            out = Path(args.out)
            if out.exists():
                raise FileExistsError(f"拒绝覆盖已有文件: {out}")
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8", newline="\n")
        print(json.dumps({
            "status": result["status"], "applied": result["applied"],
            "errors_count": len(result.get("errors") or []),
            "summary": result.get("summary"), "updated_count": result["updated_count"],
            "after_summary": result.get("after_summary"),
            "backup_path": result.get("backup_path"),
            "db_after": result.get("db_after"),
        }, ensure_ascii=False, indent=2))
        return 0 if result["status"] == "ok" and (not args.apply or result["applied"]) else 1
    except Exception as exc:  # noqa: BLE001
        print(f"跟踪标的回填失败: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
