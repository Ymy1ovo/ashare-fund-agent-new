"""W11 终止份额申购/赎回费官方证据补录 CLI（默认干跑；--apply 备份校验后事务写入）。

用法：
  python scripts/backfill_terminated_purchase_redeem_fees.py [--db PATH] [--manifest JSON]
  python scripts/backfill_terminated_purchase_redeem_fees.py --apply [--out result.json]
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

from app.fund.terminated_purchase_redeem_backfill import (  # noqa: E402
    apply_terminated_purchase_redeem_backfill,
)

DEFAULT_MANIFEST = (
    ROOT / "reports" / "evidence" / "w11_terminated_purchase_redeem_2026-12-28"
    / "terminated_purchase_redeem_evidence_2026-12-28.json"
)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="W11 终止份额申购/赎回费官方证据补录")
    ap.add_argument("--db", default=str(ROOT / "data" / "fund_agent.db"))
    ap.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    ap.add_argument("--backup-dir", default=str(ROOT / "data" / "backups"))
    ap.add_argument("--backup-prefix",
                    default="fund_agent.backup_w11_terminated_purchase_redeem")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    try:
        manifest_path = Path(args.manifest)
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        res = apply_terminated_purchase_redeem_backfill(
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
            "status": res.get("status"),
            "valid": res.get("valid"),
            "applied": res.get("applied"),
            "error_count": len(res.get("errors") or []),
            "errors": (res.get("errors") or [])[:5],
            "summary": res.get("summary"),
            "inserted_shares": res.get("inserted_shares"),
            "inserted_rows": res.get("inserted_rows"),
            "after_summary": res.get("after_summary"),
            "backup_path": res.get("backup_path"),
            "backup_sha256": res.get("backup_sha256"),
            "backup_integrity_check": res.get("backup_integrity_check"),
            "db_before": res.get("db_before"),
            "db_after": res.get("db_after"),
        }, ensure_ascii=False, indent=2))
        if res.get("status") != "ok":
            return 1
        if args.apply and not res.get("applied"):
            return 1
        return 0
    except (FileExistsError, ValueError, OSError, RuntimeError, sqlite3.Error) as exc:
        print(f"W11 终止份额申购/赎回费补录失败: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
