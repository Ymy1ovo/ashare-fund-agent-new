"""阶段 3B-9.19 组合表迁移显式人工 CLI。

  python -m app.portfolio.migration_cli --check [--db PATH]
  python -m app.portfolio.migration_cli --apply --db PATH [--backup-dir DIR]

--check 只读；--apply 必须显式给出 --db，先复制并验证数据库备份，再执行只增表 SQL。
本阶段禁止对配置的正式数据库执行迁移；不提供绕过参数。
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import shutil
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import app.config as config_module
from app.config import settings
from app.portfolio.migration import (
    PortfolioMigrationError, ensure_portfolio_schema,
    inspect_portfolio_schema, paths_equivalent,
)


def _configured_database_paths() -> list[Path]:
    paths: list[Path] = []
    for candidate in (settings, getattr(config_module, "settings", None)):
        raw = getattr(candidate, "database_path", None)
        if raw:
            paths.append(Path(raw))
    return paths


def validate_apply_target(raw_db: str | None) -> Path:
    if raw_db is None or not str(raw_db).strip():
        raise PortfolioMigrationError(
            "--apply 必须显式提供 --db <数据库路径>；禁止默认/回退使用正式数据库")
    db = Path(raw_db).expanduser()
    for configured in _configured_database_paths():
        if paths_equivalent(db, configured):
            raise PortfolioMigrationError(
                "本阶段禁止通过 CLI 对正式数据库执行组合表迁移；"
                "请复制到临时数据库后显式指定 --db")
    return db


def verify_backup_file(backup: Path | str) -> dict:
    """备份必须存在、是 SQLite 文件、可只读打开且 integrity_check=ok。"""
    path = Path(backup)
    if not path.exists() or not path.is_file():
        return {"ok": False, "reason": "backup_missing"}
    try:
        if path.stat().st_size <= 0:
            return {"ok": False, "reason": "backup_empty"}
        with path.open("rb") as handle:
            header = handle.read(16)
        if header != b"SQLite format 3\x00":
            return {"ok": False, "reason": "backup_not_sqlite_header"}
        uri = "file:" + quote(path.resolve().as_posix(), safe="/:") + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        try:
            result = conn.execute("PRAGMA integrity_check").fetchone()
        finally:
            conn.close()
    except (OSError, sqlite3.Error) as exc:
        return {"ok": False, "reason": f"backup_unreadable: {exc}"}
    if not result or result[0] != "ok":
        return {"ok": False, "reason": f"backup_integrity_check_failed: {result}"}
    return {"ok": True, "integrity_check": "ok"}


def create_verified_backup(db: Path, backup_dir: Path | None = None) -> tuple[Path, dict]:
    if not db.exists() or not db.is_file():
        raise PortfolioMigrationError("目标数据库不存在或不是文件，无法创建/验证备份，拒绝迁移")
    bdir = backup_dir if backup_dir is not None else db.parent
    try:
        bdir.mkdir(parents=True, exist_ok=True)
        backup = bdir / (
            db.name + ".portfolio_backup_" +
            datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
        shutil.copy2(db, backup)
    except OSError as exc:
        raise PortfolioMigrationError(f"备份创建失败，拒绝迁移：{exc}") from exc
    verification = verify_backup_file(backup)
    if not verification.get("ok"):
        raise PortfolioMigrationError(
            "备份验证失败，拒绝迁移：" + str(verification.get("reason")))
    return backup, verification


def restore_verified_backup(db: Path, backup: Path) -> dict:
    """把已验证备份恢复为目标库，并再次校验恢复结果（仅用于失败回滚）。"""
    verification = verify_backup_file(backup)
    if not verification.get("ok"):
        raise PortfolioMigrationError(
            "回滚失败：备份验证不通过：" + str(verification.get("reason")))
    try:
        shutil.copy2(backup, db)
    except OSError as exc:
        raise PortfolioMigrationError(f"回滚失败：无法恢复备份：{exc}") from exc
    restored = verify_backup_file(db)
    if not restored.get("ok"):
        raise PortfolioMigrationError(
            "回滚失败：恢复后的数据库校验不通过：" + str(restored.get("reason")))
    return {"restored": True, "integrity_check": restored.get("integrity_check"),
            "backup": str(backup)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="3B-9.19 portfolio tables migration (explicit apply)")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--db", default=None)
    parser.add_argument("--backup-dir", default=None)
    args = parser.parse_args(argv)
    if not args.check and not args.apply:
        parser.print_help()
        return 0
    if args.check:
        raw = args.db if args.db is not None else getattr(settings, "database_path", None)
        if raw is None or not str(raw).strip():
            print(json.dumps({"error": "没有可检查的数据库路径"}, ensure_ascii=False))
            return 2
        print(json.dumps(inspect_portfolio_schema(Path(raw)), ensure_ascii=False, indent=2))
        return 0
    try:
        db = validate_apply_target(args.db)
        backup, verification = create_verified_backup(
            db, Path(args.backup_dir) if args.backup_dir else None)
        try:
            result = ensure_portfolio_schema(db)
        except (OSError, sqlite3.Error) as exc:
            # 迁移函数用显式事务保证失败回滚；这里再以已验证备份兜底恢复，
            # 确保目标库保持迁移前状态（不留下半成品表）。
            rollback = restore_verified_backup(db, backup)
            print(json.dumps({
                "error": f"迁移失败：{exc}",
                "rollback": rollback,
            }, ensure_ascii=False, indent=2))
            return 2
    except PortfolioMigrationError as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2))
        return 2
    except (OSError, sqlite3.Error) as exc:
        print(json.dumps({"error": f"迁移失败：{exc}"}, ensure_ascii=False, indent=2))
        return 2
    print(json.dumps({
        "db": str(db), "backup": str(backup),
        "backup_verified": True,
        "backup_integrity_check": verification.get("integrity_check"),
        **result,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
