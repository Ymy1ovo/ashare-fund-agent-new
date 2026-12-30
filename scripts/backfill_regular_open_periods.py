"""W22 定期开放基金开放/封闭期与封闭期赎回费补录 CLI（默认干跑；--apply 备份校验后事务写入）。"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund.regular_open_backfill import apply_regular_open_backfill  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="W22 定期开放基金开放/封闭期日历与封闭期赎回费补录")
    ap.add_argument("--db", default=str(ROOT / "data" / "fund_agent.db"))
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--backup-dir", default=str(ROOT / "data" / "backups"))
    ap.add_argument("--backup-prefix", default="fund_agent.backup_w22_open_closed")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    try:
        manifest_path = Path(args.manifest)
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        res = apply_regular_open_backfill(
            Path(args.db), manifest,
            evidence_base_dir=manifest_path.parent,
            backup_dir=Path(args.backup_dir),
            backup_prefix=args.backup_prefix, apply=args.apply)
        if args.out:
            out = Path(args.out)
            if out.exists():
                raise FileExistsError(f"拒绝覆盖已有文件: {out}")
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8", newline="\n")
        print(json.dumps({
            "phase": res.get("phase"),
            "research_only": res.get("research_only"),
            "is_formal_advice": res.get("is_formal_advice"),
            "status": res.get("status"), "validated": res.get("validated"),
            "applied": res.get("applied"), "error_count": len(res.get("errors") or []),
            "errors": (res.get("errors") or [])[:5], "summary": res.get("summary"),
            "inserted_periods": res.get("inserted_periods"),
            "inserted_fee_rows": res.get("inserted_fee_rows"),
            "after_summary": res.get("after_summary"),
            "backup_path": res.get("backup_path"),
            "backup_sha256": res.get("backup_sha256"),
            "db_before": res.get("db_before"), "db_after": res.get("db_after"),
        }, ensure_ascii=False, indent=2))
        if res.get("status") != "ok":
            return 1
        if args.apply and not res.get("applied"):
            return 1
        return 0
    except (FileExistsError, ValueError, OSError, RuntimeError, sqlite3.Error) as exc:
        print(f"W22 定期开放日历补录失败: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
