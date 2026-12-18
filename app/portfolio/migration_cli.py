"""阶段 3B-9.19 组合表迁移显式人工 CLI。

  python -m app.portfolio.migration_cli --check [--db PATH]
  python -m app.portfolio.migration_cli --apply [--db PATH] [--backup-dir DIR]

--check 只读；--apply 必须显式给出，先复制数据库备份，再执行只增表 SQL。
不提供隐式迁移；不修改正式库除非操作者明确指定并自行承担授权责任。
"""
from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path

from app.config import settings
from app.portfolio.migration import (
    ensure_portfolio_schema, inspect_portfolio_schema,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="3B-9.19 portfolio tables migration (explicit apply)")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--db", default=str(settings.database_path))
    parser.add_argument("--backup-dir", default=None)
    args = parser.parse_args(argv)
    db = Path(args.db)
    if not args.check and not args.apply:
        parser.print_help()
        return 0
    if args.check:
        print(json.dumps(inspect_portfolio_schema(db), ensure_ascii=False, indent=2))
        return 0
    backup = None
    if db.exists():
        bdir = Path(args.backup_dir) if args.backup_dir else db.parent
        bdir.mkdir(parents=True, exist_ok=True)
        backup = bdir / (db.name + ".portfolio_backup_" +
                         datetime.now().strftime("%Y%m%d_%H%M%S"))
        shutil.copy2(db, backup)
    result = ensure_portfolio_schema(db)
    print(json.dumps({"db": str(db), "backup": None if backup is None else str(backup),
                      **result}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
