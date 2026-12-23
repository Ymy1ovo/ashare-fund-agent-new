"""阶段 3B-35：应用申购/赎回费率阶梯补录清单（默认 dry-run；--apply 先备份再事务写入）。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_research_workbench.data_access_ro import WorkbenchDataError  # noqa: E402
from app.fund_research_workbench.f10_tier_backfill import apply_tier_backfill  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="应用 F10 申购/赎回费率阶梯补录清单（dry-run 或备份后事务写入）")
    parser.add_argument("--db", default=str(ROOT / "data" / "fund_agent.db"))
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--backup-dir", default=str(ROOT / "data" / "backups"))
    parser.add_argument("--backup-prefix", default="fund_agent.backup_3b35")
    parser.add_argument("--out", default=None)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    try:
        manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
        result = apply_tier_backfill(
            Path(args.db), manifest, backup_dir=Path(args.backup_dir),
            apply=args.apply, backup_prefix=args.backup_prefix)
        if args.out:
            out = Path(args.out)
            if out.exists():
                raise FileExistsError(f"拒绝覆盖已有文件: {out}")
            out.write_text(json.dumps(result, ensure_ascii=False, indent=2),
                           encoding="utf-8")
        print(json.dumps({
            "status": result.get("status"),
            "applied": result.get("applied"),
            "summary": result.get("summary"),
            "inserted_count": result.get("inserted_count"),
            "backup_path": result.get("backup_path"),
            "db_after": result.get("db_after"),
        }, ensure_ascii=False, indent=2))
        if result.get("status") != "ok" or (args.apply and not result.get("applied")):
            return 1
    except (WorkbenchDataError, FileExistsError, OSError, ValueError) as exc:
        print(f"交易费率阶梯补录失败: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
