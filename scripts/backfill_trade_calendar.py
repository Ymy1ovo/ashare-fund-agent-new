"""W5 维护：按官方休市安排证据补录指定年度 trade_calendar（默认 dry-run，--apply 先备份再事务插入）。

规则：年内周一至周五，排除 evidence.closure_ranges 休市区间；周六周日一律休市。
只 INSERT OR IGNORE 缺失交易日，不删除/改写既有日期；expected_trading_days 不符时 fail-closed。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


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


def derive_trading_days(year: int, closure_ranges: list[dict[str, Any]]) -> list[str]:
    closed: set[str] = set()
    for cr in closure_ranges:
        a = date.fromisoformat(str(cr.get("start")))
        b = date.fromisoformat(str(cr.get("end")))
        if a.year != year or b.year != year:
            raise ValueError(f"休市区间不在目标年度 {year}: {cr}")
        if b < a:
            raise ValueError(f"休市区间截止早于起始: {cr}")
        d = a
        while d <= b:
            closed.add(d.isoformat())
            d += timedelta(days=1)
    days: list[str] = []
    d = date(year, 1, 1)
    while d.year == year:
        if d.weekday() < 5 and d.isoformat() not in closed:
            days.append(d.isoformat())
        d += timedelta(days=1)
    return days


def plan_calendar_backfill(db_path: Path | str, manifest_path: Path | str) -> dict[str, Any]:
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    errors: list[str] = []
    year = manifest.get("year")
    if isinstance(year, bool) or not isinstance(year, int) or not (1991 <= year <= 2100):
        return {"status": "invalid", "errors": [f"year 非法: {year!r}"],
                "summary": {"planned_insert": 0, "skip_existing": 0}, "dates": []}
    closures = manifest.get("closure_ranges")
    if not isinstance(closures, list):
        return {"status": "invalid", "errors": ["closure_ranges 必须为列表"],
                "summary": {"planned_insert": 0, "skip_existing": 0}, "dates": []}
    try:
        derived = derive_trading_days(year, closures)
    except Exception as exc:  # noqa: BLE001
        return {"status": "invalid", "errors": [f"{type(exc).__name__}: {exc}"],
                "summary": {"planned_insert": 0, "skip_existing": 0}, "dates": []}
    expected = manifest.get("expected_trading_days")
    if expected is not None and int(expected) != len(derived):
        errors.append(f"expected_trading_days={expected} 与推导结果 {len(derived)} 不一致")
    con = sqlite3.connect("file:" + Path(db_path).as_posix() + "?mode=ro", uri=True)
    try:
        existing = {str(r[0]) for r in con.execute(
            "SELECT trade_date FROM trade_calendar WHERE trade_date LIKE ?",
            (f"{year}-%",))}
    finally:
        con.close()
    missing = [d for d in derived if d not in existing]
    extra = sorted(existing - set(derived))
    if errors:
        status = "invalid"
    else:
        status = "ok"
    return {
        "status": status, "errors": errors, "year": year,
        "summary": {"planned_insert": len(missing),
                    "skip_existing": len(derived) - len(missing),
                    "derived_total": len(derived),
                    "existing_in_year": len(existing),
                    "extra_existing_in_year": len(extra)},
        "missing_sample": missing[:5] + missing[-3:] if missing else [],
        "extra_existing": extra[:20],
        "dates": missing,
    }


def apply_calendar_backfill(db_path: Path | str, manifest_path: Path | str, *,
                            backup_dir: Path | str, apply: bool = False,
                            backup_prefix: str = "fund_agent.backup_w5_trade_calendar"
                            ) -> dict[str, Any]:
    db = Path(db_path)
    plan = plan_calendar_backfill(db, manifest_path)
    base = {k: v for k, v in plan.items() if k != "dates"}
    base.update({"applied": False, "inserted_count": 0, "backup_path": None,
                 "backup_sha256": None, "backup_integrity_check": None})
    if not apply:
        return base
    if plan["status"] != "ok":
        return base
    missing = list(plan["dates"])
    if not missing:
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
        for d in missing:
            con.execute("INSERT OR IGNORE INTO trade_calendar (trade_date) VALUES (?)", (d,))
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    after_plan = plan_calendar_backfill(db, manifest_path)
    return {
        **base, "applied": True, "inserted_count": len(missing),
        "backup_path": str(backup_path), "backup_sha256": backup_sha,
        "backup_integrity_check": backup_integrity,
        "after_summary": after_plan["summary"],
        "db_after": {"sha256": _sha256(db), "size": db.stat().st_size,
                     "integrity_check": _integrity(db)},
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="按官方休市安排证据补录年度交易日历")
    ap.add_argument("--db", default=str(ROOT / "data" / "fund_agent.db"))
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--backup-dir", default=str(ROOT / "data" / "backups"))
    ap.add_argument("--backup-prefix", default="fund_agent.backup_w5_trade_calendar")
    ap.add_argument("--out", default=None)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)
    try:
        res = apply_calendar_backfill(
            Path(args.db), Path(args.manifest), backup_dir=Path(args.backup_dir),
            backup_prefix=args.backup_prefix, apply=args.apply)
        if args.out:
            out = Path(args.out)
            if out.exists():
                raise FileExistsError(f"拒绝覆盖已有文件: {out}")
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8", newline="\n")
        print(json.dumps({
            "status": res.get("status"), "errors_count": len(res.get("errors") or []),
            "applied": res.get("applied"), "year": res.get("year"),
            "summary": res.get("summary"), "inserted_count": res.get("inserted_count"),
            "after_summary": res.get("after_summary"),
            "backup_path": res.get("backup_path"),
            "backup_sha256": res.get("backup_sha256"),
            "backup_integrity_check": res.get("backup_integrity_check"),
            "db_after": res.get("db_after"),
        }, ensure_ascii=False, indent=2))
        return 0 if res.get("status") == "ok" and (not args.apply or res.get("applied")) else 1
    except Exception as exc:  # noqa: BLE001
        print(f"交易日历补录失败: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
