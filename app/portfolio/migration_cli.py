"""阶段 3B-9.19/9.22 组合表迁移显式人工 CLI。

普通迁移:
  python -m app.portfolio.migration_cli --check [--db PATH]
  python -m app.portfolio.migration_cli --apply --db PATH [--backup-dir DIR]

正式迁移（3B-9.22，用户已明确授权后才可使用）:
  python -m app.portfolio.migration_cli --apply-production \
      --db <正式数据库路径> --backup-file <备份文件路径> \
      --audit-log <独立审计日志路径> \
      --confirm-production-migration MIGRATE_PORTFOLIO_SCHEMA_TO_PRODUCTION

普通 `--apply` 永远拒绝配置的正式数据库。正式入口必须同时给出显式
目标/备份/审计/确认字符串；备份经 SQLite backup API 生成且必须验证。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import shutil
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import app.config as config_module
from app.config import settings
from app.portfolio.migration import (
    PORTFOLIO_TABLES, PortfolioMigrationError, ensure_portfolio_schema,
    inspect_portfolio_schema, paths_equivalent,
)

PRODUCTION_CONFIRMATION = "MIGRATE_PORTFOLIO_SCHEMA_TO_PRODUCTION"

_EXPECTED_COLUMNS = {
    "portfolio": ["portfolio_id", "portfolio_name", "currency",
                  "created_at", "updated_at"],
    "portfolio_holding": [
        "holding_id", "portfolio_id", "fund_code", "fund_name", "share_code",
        "shares", "market_value", "cost_amount", "cost_nav", "purchase_date",
        "redeem_fee_rate", "recorded_at", "fund_id", "share_class_id",
        "match_status", "match_reason"],
    "portfolio_snapshot": ["snapshot_id", "portfolio_id", "snapshot_date",
                           "note", "created_at"],
    "portfolio_snapshot_holding": [
        "snapshot_holding_id", "snapshot_id", "original_holding_id",
        "fund_code", "fund_name", "share_code", "shares", "market_value",
        "cost_amount", "cost_nav", "purchase_date", "redeem_fee_rate",
        "recorded_at", "fund_id", "share_class_id", "match_status",
        "match_reason"],
}
_EXPECTED_INDEXES = {
    "idx_portfolio_holding_portfolio": "portfolio_holding",
    "idx_portfolio_holding_fund": "portfolio_holding",
    "idx_portfolio_snapshot_portfolio": "portfolio_snapshot",
    "idx_portfolio_snapshot_holding_snapshot": "portfolio_snapshot_holding",
}
_EXPECTED_FOREIGN_KEYS = {
    "portfolio": [],
    "portfolio_holding": [("portfolio", "portfolio_id", "portfolio_id", "CASCADE")],
    "portfolio_snapshot": [("portfolio", "portfolio_id", "portfolio_id", "CASCADE")],
    "portfolio_snapshot_holding": [
        ("portfolio_snapshot", "snapshot_id", "snapshot_id", "CASCADE")],
}
_EXPECTED_CHECK_FRAGMENTS = {
    "portfolio_holding": [
        "LENGTH(FUND_CODE) = 6", "SHARES >= 0", "MARKET_VALUE >= 0",
        "COST_AMOUNT >= 0", "COST_NAV > 0", "REDEEM_FEE_RATE >= 0",
        "SHARES IS NOT NULL OR MARKET_VALUE IS NOT NULL"],
    "portfolio_snapshot_holding": [
        "SHARES >= 0", "MARKET_VALUE >= 0", "COST_AMOUNT >= 0",
        "COST_NAV > 0", "REDEEM_FEE_RATE >= 0",
        "SHARES IS NOT NULL OR MARKET_VALUE IS NOT NULL"],
}


def _configured_database_paths() -> list[Path]:
    paths: list[Path] = []
    for candidate in (settings, getattr(config_module, "settings", None)):
        raw = getattr(candidate, "database_path", None)
        if raw:
            paths.append(Path(raw))
    return paths


def _is_configured_formal(db: Path) -> bool:
    return any(paths_equivalent(db, configured)
               for configured in _configured_database_paths())


def validate_apply_target(raw_db: str | None) -> Path:
    if raw_db is None or not str(raw_db).strip():
        raise PortfolioMigrationError(
            "--apply 必须显式提供 --db <数据库路径>；禁止默认/回退使用正式数据库")
    db = Path(raw_db).expanduser()
    if _is_configured_formal(db):
        raise PortfolioMigrationError(
            "本阶段禁止通过普通 --apply 对正式数据库执行组合表迁移；"
            "正式迁移必须使用 --apply-production 并提供独立确认、备份与审计日志")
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


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _ro_connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(
        "file:" + quote(path.resolve().as_posix(), safe="/:") + "?mode=ro", uri=True)
    conn.execute("PRAGMA temp_store = MEMORY")
    return conn


def _database_snapshot(path: Path) -> dict:
    conn = _ro_connect(path)
    try:
        tables = {}
        for name, sql in conn.execute(
                "SELECT name, sql FROM sqlite_master WHERE type='table' ORDER BY name"):
            columns = [[r[1], r[2], r[3], r[4], r[5]]
                       for r in conn.execute(f"PRAGMA table_info({name})").fetchall()]
            row_count = int(conn.execute(
                f'SELECT COUNT(*) FROM "{name}"').fetchone()[0])
            tables[name] = {"sql": sql, "columns": columns, "row_count": row_count}
        indexes = [[r[0], r[1], r[2]] for r in conn.execute(
            "SELECT name, tbl_name, sql FROM sqlite_master "
            "WHERE type='index' ORDER BY name").fetchall()]
        integrity_row = conn.execute("PRAGMA integrity_check").fetchone()
        return {"integrity_check": integrity_row[0] if integrity_row else None,
                "tables": tables, "indexes": indexes}
    finally:
        conn.close()


def _snapshot_preserves_original(after: dict, before: dict) -> bool:
    if after.get("integrity_check") != "ok":
        return False
    for name, info in (before.get("tables") or {}).items():
        current = (after.get("tables") or {}).get(name)
        if current is None:
            return False
        if current.get("sql") != info.get("sql"):
            return False
        if current.get("columns") != info.get("columns"):
            return False
        if current.get("row_count") != info.get("row_count"):
            return False
    after_indexes = {tuple(x) for x in after.get("indexes") or []}
    return all(tuple(x) in after_indexes for x in before.get("indexes") or [])


def create_production_backup(source: Path, backup_file: Path,
                             before_snapshot: dict | None = None) -> tuple[Path, dict]:
    """用 SQLite backup API 生成显式备份；目标已存在/与源相同/校验失败时拒绝。"""
    source = Path(source).expanduser()
    backup_file = Path(backup_file).expanduser()
    if paths_equivalent(source, backup_file):
        raise PortfolioMigrationError("备份路径不能与目标数据库路径相同")
    if backup_file.exists():
        raise PortfolioMigrationError("备份文件已存在，拒绝静默覆盖")
    if not source.exists() or not source.is_file():
        raise PortfolioMigrationError("目标数据库不存在或不是文件，无法创建备份")
    if before_snapshot is None:
        before_snapshot = _database_snapshot(source)
        if before_snapshot.get("integrity_check") != "ok":
            raise PortfolioMigrationError("目标数据库 integrity_check 不是 ok，拒绝迁移")
    backup_file.parent.mkdir(parents=True, exist_ok=True)
    src = dst = None
    try:
        src = _ro_connect(source)
        dst = sqlite3.connect(backup_file)
        src.backup(dst)
    except (OSError, sqlite3.Error) as exc:
        for conn in (dst, src):
            if conn is not None:
                conn.close()
        if backup_file.exists():
            backup_file.unlink()
        raise PortfolioMigrationError(f"SQLite backup API 创建备份失败：{exc}") from exc
    finally:
        for conn in (dst, src):
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass
    verification = verify_backup_file(backup_file)
    if verification.get("ok"):
        backup_snapshot = _database_snapshot(backup_file)
        if not _snapshot_preserves_original(backup_snapshot, before_snapshot) \
                or set(before_snapshot.get("tables") or {}) != set(
                    backup_snapshot.get("tables") or {}):
            verification = {"ok": False, "reason": "backup_snapshot_mismatch"}
    if not verification.get("ok"):
        raise PortfolioMigrationError(
            "备份验证失败，拒绝迁移：" + str(verification.get("reason")))
    try:
        verification["sha256"] = _file_sha256(backup_file)
        verification["size"] = backup_file.stat().st_size
    except OSError as exc:
        raise PortfolioMigrationError(f"备份校验失败：{exc}") from exc
    return backup_file, verification


def create_verified_backup(db: Path, backup_dir: Path | None = None) -> tuple[Path, dict]:
    if not db.exists() or not db.is_file():
        raise PortfolioMigrationError("目标数据库不存在或不是文件，无法创建/验证备份，拒绝迁移")
    bdir = backup_dir if backup_dir is not None else db.parent
    try:
        bdir.mkdir(parents=True, exist_ok=True)
        backup = bdir / (
            db.name + ".portfolio_backup_" +
            datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f"))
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
        for suffix in ("-wal", "-shm", "-journal"):
            sidecar = Path(str(db) + suffix)
            if sidecar.exists():
                sidecar.unlink()
        shutil.copy2(backup, db)
    except OSError as exc:
        raise PortfolioMigrationError(f"回滚失败：无法恢复备份：{exc}") from exc
    restored = verify_backup_file(db)
    if not restored.get("ok"):
        raise PortfolioMigrationError(
            "回滚失败：恢复后的数据库校验不通过：" + str(restored.get("reason")))
    return {"restored": True, "integrity_check": restored.get("integrity_check"),
            "backup": str(backup)}


def _verify_migrated_database(db: Path, before_snapshot: dict) -> dict:
    after = _database_snapshot(db)
    checks: dict[str, bool] = {}
    reasons: list[str] = []
    checks["integrity_ok"] = after.get("integrity_check") == "ok"
    if not checks["integrity_ok"]:
        reasons.append("integrity_check_not_ok")
    expected_tables = set(before_snapshot.get("tables") or {}) | set(PORTFOLIO_TABLES)
    actual_tables = set(after.get("tables") or {})
    checks["tables_exact"] = actual_tables == expected_tables
    if not checks["tables_exact"]:
        reasons.append(f"tables_mismatch: missing={sorted(expected_tables - actual_tables)} "
                       f"extra={sorted(actual_tables - expected_tables)}")
    checks["original_tables_preserved"] = _snapshot_preserves_original(
        after, before_snapshot)
    if not checks["original_tables_preserved"]:
        reasons.append("original_tables_not_preserved")
    checks["columns_exact"] = True
    for table, expected in _EXPECTED_COLUMNS.items():
        actual = [c[0] for c in (after.get("tables") or {}).get(table, {}).get("columns") or []]
        if actual != expected:
            checks["columns_exact"] = False
            reasons.append(f"columns_mismatch:{table}")
    index_map = {row[0]: row[1] for row in after.get("indexes") or []}
    checks["indexes_present"] = all(
        index_map.get(name) == tbl for name, tbl in _EXPECTED_INDEXES.items())
    if not checks["indexes_present"]:
        reasons.append("portfolio_indexes_missing")
    conn = _ro_connect(db)
    try:
        fk_ok = True
        for table, expected in _EXPECTED_FOREIGN_KEYS.items():
            actual = [(r[2], r[3], r[4], r[6]) for r in conn.execute(
                f"PRAGMA foreign_key_list({table})").fetchall()]
            if actual != expected:
                fk_ok = False
                reasons.append(f"foreign_key_mismatch:{table}")
        checks["foreign_keys_exact"] = fk_ok
        checks["foreign_key_check_empty"] = not conn.execute(
            "PRAGMA foreign_key_check").fetchall()
        if not checks["foreign_key_check_empty"]:
            reasons.append("foreign_key_check_failed")
        checks_ok = True
        for table, fragments in _EXPECTED_CHECK_FRAGMENTS.items():
            sql = ((after.get("tables") or {}).get(table) or {}).get("sql") or ""
            normalized = " ".join(sql.upper().split())
            actual_fragments = [f for f in fragments if f in normalized]
            if len(actual_fragments) != len(fragments):
                checks_ok = False
                reasons.append(f"check_constraints_mismatch:{table}")
        checks["check_constraints_present"] = checks_ok
    finally:
        conn.close()
    passed = all(checks.values())
    return {"passed": passed, "checks": checks, "reasons": reasons}


def _append_audit(path: Path, record: dict) -> None:
    record = dict(record)
    record.setdefault("timestamp", datetime.now(timezone.utc).isoformat(timespec="seconds"))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def _restore_if_needed(db: Path, backup: Path, before_snapshot: dict) -> dict:
    current = _database_snapshot(db)
    if _snapshot_preserves_original(current, before_snapshot) and \
            set(current.get("tables") or {}) == set(before_snapshot.get("tables") or {}):
        return {"restored": False, "reason": "target_unchanged_by_logical_snapshot"}
    result = restore_verified_backup(db, backup)
    restored = _database_snapshot(db)
    result["snapshot_matches_before"] = _snapshot_preserves_original(
        restored, before_snapshot) and \
        set(restored.get("tables") or {}) == set(before_snapshot.get("tables") or {})
    return result


def _run_production_apply(args) -> int:
    raw_db = args.db
    backup_raw = args.backup_file
    audit_raw = args.audit_log
    audit_path = Path(audit_raw).expanduser() if audit_raw else None
    target = Path(raw_db).expanduser() if raw_db else None
    backup = Path(backup_raw).expanduser() if backup_raw else None
    is_production = bool(target is not None and _is_configured_formal(target))

    def audit(result: str, **extra) -> None:
        if audit_path is None:
            return
        record = {
            "action": "apply_production",
            "result": result,
            "is_production_target": is_production,
            "database": str(target) if target is not None else None,
            "backup_file": str(backup) if backup is not None else None,
            "confirmation_present": bool(args.confirm_production_migration),
        }
        record.update(extra)
        _append_audit(audit_path, record)

    # 审计日志必须先可写：写不进去时不得开始迁移。
    if audit_path is None:
        print(json.dumps({"error": "--apply-production 必须显式提供 --audit-log <独立审计日志路径>"},
                         ensure_ascii=False, indent=2))
        return 2
    try:
        audit("started")
    except OSError as exc:
        print(json.dumps({"error": f"审计日志不可写，拒绝迁移：{exc}"},
                         ensure_ascii=False, indent=2))
        return 2
    created_backup: Path | None = None
    before_snapshot: dict | None = None
    try:
        if args.confirm_production_migration != PRODUCTION_CONFIRMATION:
            raise PortfolioMigrationError(
                "正式迁移确认字符串缺失或错误：必须提供 "
                "--confirm-production-migration " + PRODUCTION_CONFIRMATION)
        if target is None or not str(raw_db).strip():
            raise PortfolioMigrationError(
                "--apply-production 必须显式提供 --db <正式数据库路径>")
        if backup is None or not str(backup_raw).strip():
            raise PortfolioMigrationError(
                "--apply-production 必须显式提供 --backup-file <备份文件路径>")
        if paths_equivalent(target, backup):
            raise PortfolioMigrationError("备份路径不能与目标数据库路径相同")
        if audit_path is not None and paths_equivalent(audit_path, backup):
            raise PortfolioMigrationError("审计日志路径不能与备份文件路径相同")
        if backup.exists():
            raise PortfolioMigrationError("备份文件已存在，拒绝静默覆盖")
        if not target.exists() or not target.is_file():
            raise PortfolioMigrationError("目标数据库不存在或不是文件，拒绝迁移")
        before_snapshot = _database_snapshot(target)
        if before_snapshot.get("integrity_check") != "ok":
            raise PortfolioMigrationError("目标数据库 integrity_check 不是 ok，拒绝迁移")
        created_backup, backup_verification = create_production_backup(
            target, backup, before_snapshot)
        try:
            result = ensure_portfolio_schema(target)
        except (OSError, sqlite3.Error) as exc:
            rollback = _restore_if_needed(target, created_backup, before_snapshot)
            audit("failed", error=str(exc), rollback=rollback,
                  backup_sha256=backup_verification.get("sha256"))
            print(json.dumps({"error": f"迁移失败：{exc}", "rollback": rollback},
                             ensure_ascii=False, indent=2))
            return 2
        verification = _verify_migrated_database(target, before_snapshot)
        if not verification.get("passed"):
            rollback = _restore_if_needed(target, created_backup, before_snapshot)
            audit("failed", error="post_migration_verification_failed",
                  verification=verification, rollback=rollback,
                  backup_sha256=backup_verification.get("sha256"))
            print(json.dumps({
                "error": "迁移后结构/数据验证失败，已回滚且未报告成功",
                "verification": verification, "rollback": rollback,
            }, ensure_ascii=False, indent=2))
            return 2
        audit("success", changed=result.get("changed"),
              already_initialized=result.get("already_initialized"),
              backup_verified=True,
              backup_sha256=backup_verification.get("sha256"),
              verification_passed=True)
        print(json.dumps({
            "db": str(target), "backup": str(created_backup),
            "backup_verified": True,
            "backup_integrity_check": backup_verification.get("integrity_check"),
            "backup_sha256": backup_verification.get("sha256"),
            "is_production_target": is_production,
            "verification": verification,
            **result,
        }, ensure_ascii=False, indent=2))
        return 0
    except PortfolioMigrationError as exc:
        try:
            audit("failed", error=str(exc))
        except OSError:
            pass
        print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2))
        return 2
    except (OSError, sqlite3.Error) as exc:
        rollback = None
        if created_backup is not None and before_snapshot is not None:
            try:
                rollback = _restore_if_needed(target, created_backup, before_snapshot)
            except Exception as rollback_exc:  # noqa: BLE001
                rollback = {"restored": False, "error": str(rollback_exc)}
        try:
            audit("failed", error=str(exc), rollback=rollback)
        except OSError:
            pass
        print(json.dumps({"error": f"迁移失败：{exc}", "rollback": rollback},
                         ensure_ascii=False, indent=2))
        return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="3B-9.19 portfolio tables migration (explicit apply)")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--apply-production", action="store_true")
    parser.add_argument("--db", default=None)
    parser.add_argument("--backup-dir", default=None)
    parser.add_argument("--backup-file", default=None)
    parser.add_argument("--audit-log", default=None)
    parser.add_argument("--confirm-production-migration", default=None)
    args = parser.parse_args(argv)
    if args.apply_production and (args.check or args.apply):
        print(json.dumps({"error": "--apply-production 不能与 --check/--apply 同时使用"},
                         ensure_ascii=False, indent=2))
        return 2
    if args.apply_production:
        return _run_production_apply(args)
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
