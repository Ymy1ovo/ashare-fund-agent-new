"""W4 维护：F10 经理任职区间证据采集与补录（默认只读/干跑，--apply 备份后事务写入）。

采集：--collect --out manifest.json [--codes 000051,110020 | --from-quality]
应用：--manifest manifest.json [--apply] [--out result.json]
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_research_workbench.f10_manager_backfill import (  # noqa: E402
    apply_manager_backfill, collect_f10_manager_evidence, validate_manager_manifest,
)


def _quality_fund_codes(db_path: Path) -> list[str]:
    con = sqlite3.connect("file:" + db_path.as_posix() + "?mode=ro", uri=True)
    try:
        rows = con.execute(
            "SELECT DISTINCT sc.share_class_code, f.fund_code_primary "
            "FROM fund_data_quality q "
            "JOIN fund_share_classes sc ON q.record_key = sc.share_class_code || ':tenure' "
            "JOIN fund_master f ON f.fund_id = sc.fund_id "
            "WHERE q.check_name='manager_tenure_unknown' AND q.status!='ok' "
            "ORDER BY f.fund_code_primary").fetchall()
    finally:
        con.close()
    return sorted({str(r[1]) for r in rows})


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="F10 基金经理任职区间证据采集与补录")
    ap.add_argument("--db", default=str(ROOT / "data" / "fund_agent.db"))
    ap.add_argument("--collect", action="store_true")
    ap.add_argument("--from-quality", action="store_true")
    ap.add_argument("--codes", default=None)
    ap.add_argument("--manifest", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--backup-dir", default=str(ROOT / "data" / "backups"))
    ap.add_argument("--backup-prefix", default="fund_agent.backup_w4_manager_tenure")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)
    try:
        if args.collect:
            if args.codes:
                codes = [c.strip() for c in args.codes.split(",") if c.strip()]
            elif args.from_quality:
                codes = _quality_fund_codes(Path(args.db))
            else:
                raise ValueError("采集需要 --codes 或 --from-quality")
            ev = collect_f10_manager_evidence(codes)
            v = validate_manager_manifest(ev)
            ev["validation"] = {"valid": v["valid"], "error_count": v["error_count"],
                                "errors": v["errors"]}
            if args.out:
                out = Path(args.out)
                if out.exists():
                    raise FileExistsError(f"拒绝覆盖已有文件: {out}")
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(json.dumps(ev, ensure_ascii=False, indent=2) + "\n",
                               encoding="utf-8", newline="\n")
                print(f"manifest: {out}")
            print(json.dumps({
                "requested_codes": len(codes), "item_count": len(ev["items"]),
                "error_count": len(ev["errors"]), "skipped_count": len(ev["skipped"]),
                "validation_valid": v["valid"],
            }, ensure_ascii=False))
            return 0 if v["valid"] else 1
        if not args.manifest:
            raise ValueError("应用模式需要 --manifest")
        manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
        res = apply_manager_backfill(
            Path(args.db), manifest, backup_dir=Path(args.backup_dir),
            backup_prefix=args.backup_prefix, apply=args.apply)
        if args.out:
            out = Path(args.out)
            if out.exists():
                raise FileExistsError(f"拒绝覆盖已有文件: {out}")
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8", newline="\n")
        print(json.dumps({
            "status": res.get("status"), "applied": res.get("applied"),
            "errors_count": len(res.get("errors") or []),
            "summary": res.get("summary"),
            "inserted_count": res.get("inserted_count"),
            "after_summary": res.get("after_summary"),
            "backup_path": res.get("backup_path"),
            "backup_sha256": res.get("backup_sha256"),
            "backup_integrity_check": res.get("backup_integrity_check"),
            "db_after": res.get("db_after"),
        }, ensure_ascii=False, indent=2))
        if res.get("status") != "ok" or (args.apply and not res.get("applied")):
            return 1
        return 0
    except (ValueError, FileExistsError, OSError, RuntimeError) as exc:
        print(f"经理任职补录失败: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
