"""阶段 3B-9.15：fund_aum_history 时间语义迁移的显式人工 CLI。

用法（必须显式指定动作；默认只打印帮助，绝不执行迁移）：
  python -m app.fund.migration_cli --check   [--db PATH]
  python -m app.fund.migration_cli --dry-run [--db PATH]
  python -m app.fund.migration_cli --apply   [--db PATH]
  python -m app.fund.migration_cli --verify  [--db PATH]
  python -m app.fund.migration_cli --restore BACKUP_DB [--db PATH]

安全规则：
- --check / --dry-run / --verify 只以只读方式打开数据库，不写任何字节。
- --apply 必须先备份；备份先验证可读与 integrity_check；迁移在单事务内完成，
  失败自动回滚并恢复备份。
- 不提供隐式迁移；程序启动与 ensure_3b4_4_schema 不会自动执行本迁移。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.config import settings
from app.database.db import get_connection
from app.fund.migration_3b9_14 import (
    TABLE, ensure_aum_report_date_nullable, inspect_aum_report_date,
)

DEFAULT_DB = Path(settings.database_path)


def _print(obj: dict) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def _ro_conn(db_path: Path | str) -> sqlite3.Connection:
    path = Path(db_path).resolve()
    conn = sqlite3.connect("file:" + path.as_posix() + "?mode=ro", uri=True)
    conn.execute("PRAGMA temp_store = MEMORY")
    return conn


def db_fingerprint(db_path: Path | str) -> dict:
    """只读记录数据库 SHA256、大小、mtime_ns、integrity_check。"""
    path = Path(db_path)
    if not path.is_file():
        return {"exists": False, "sha256": None, "size": None,
                "mtime_ns": None, "integrity_check": None}
    st = path.stat()
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    conn = _ro_conn(path)
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        conn.close()
    return {"exists": True, "sha256": digest.hexdigest(), "size": st.st_size,
            "mtime_ns": st.st_mtime_ns, "integrity_check": integrity}


def _inspect(db_path: Path | str) -> dict:
    conn = _ro_conn(db_path)
    try:
        return inspect_aum_report_date(conn)
    finally:
        conn.close()


def _snapshot(db_path: Path | str) -> tuple[list[str], list[tuple]]:
    conn = _ro_conn(db_path)
    try:
        cols = [r[1] for r in conn.execute(f"PRAGMA table_info({TABLE})").fetchall()]
        rows = [tuple(r) for r in conn.execute(
            f"SELECT * FROM {TABLE} ORDER BY aum_id").fetchall()]
        return cols, rows
    finally:
        conn.close()


def _plan_steps() -> list[str]:
    return [
        "ALTER TABLE fund_aum_history RENAME TO fund_aum_history__0b2_old",
        "DROP INDEX IF EXISTS uq_fund_aum_natural / idx_fund_aum_report / idx_fund_aum_evidence",
        "CREATE TABLE fund_aum_history (... report_date TEXT  -- nullable; 其余列与约束不变 ...)",
        "INSERT INTO fund_aum_history (全部列) SELECT 全部列 FROM fund_aum_history__0b2_old ORDER BY aum_id",
        "DROP TABLE fund_aum_history__0b2_old",
        "CREATE INDEX idx_fund_aum_report ON fund_aum_history(report_date)",
        "CREATE UNIQUE INDEX uq_fund_aum_natural ON fund_aum_history("
        "COALESCE(fund_id, -1), COALESCE(share_class_id, -1), "
        "COALESCE(report_date, '__UNKNOWN__'), source)",
        "CREATE INDEX idx_fund_aum_evidence ON fund_aum_history(evidence_level)",
    ]


def _verify_connection(conn: sqlite3.Connection, *, cols_before: list[str],
                       rows_before: list[tuple]) -> dict:
    status = inspect_aum_report_date(conn)
    integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    cols_after = [r[1] for r in conn.execute(f"PRAGMA table_info({TABLE})").fetchall()]
    rows_after = [tuple(r) for r in conn.execute(
        f"SELECT * FROM {TABLE} ORDER BY aum_id").fetchall()]
    idx_after = {c: i for i, c in enumerate(cols_after)}
    idx_before = {c: i for i, c in enumerate(cols_before)}
    common = [c for c in cols_before if c in idx_after]
    projected = [tuple(r[idx_after[c]] for c in common) for r in rows_after]
    projected_before = [tuple(r[idx_before[c]] for c in common) for r in rows_before]
    extra_cols = [c for c in cols_after if c not in idx_before]
    extra_null = all(
        r[idx_after[c]] is None for r in rows_after for c in extra_cols
    )
    aum_ids_after = [r[idx_after["aum_id"]] for r in rows_after] if "aum_id" in idx_after else []
    aum_ids_before = [r[idx_before["aum_id"]] for r in rows_before] if "aum_id" in idx_before else []
    checks = {
        "table_exists": bool(status["table_exists"]),
        "report_date_nullable": status["table_exists"] and status["report_date_notnull"] is False,
        "unique_index_ok": "COALESCE(report_date" in status["indexes"].get("uq_fund_aum_natural", ""),
        "report_index_ok": "idx_fund_aum_report" in status["indexes"],
        "evidence_index_ok": "idx_fund_aum_evidence" in status["indexes"],
        "needs_migration_false": not status["needs_migration"],
        "rows_count_before": len(rows_before),
        "rows_count_after": len(rows_after),
        "rows_count_ok": len(rows_after) == len(rows_before),
        "columns_before": cols_before,
        "columns_after": cols_after,
        "rows_preserved": projected == projected_before and extra_null,
        "aum_ids_preserved": aum_ids_after == aum_ids_before,
        "integrity_check": integrity,
    }
    checks["schema_ok"] = (
        checks["table_exists"] and checks["report_date_nullable"]
        and checks["needs_migration_false"]
    )
    checks["indexes_ok"] = (
        checks["unique_index_ok"] and checks["report_index_ok"]
        and checks["evidence_index_ok"]
    )
    required = ("table_exists", "report_date_nullable", "unique_index_ok",
                "report_index_ok", "evidence_index_ok", "needs_migration_false",
                "rows_count_ok", "rows_preserved", "aum_ids_preserved")
    checks["passed"] = all(bool(checks[k]) for k in required) and integrity == "ok"
    return checks


def create_backup(db_path: Path | str, backup_dir: Path | str | None = None) -> Path:
    """--apply 前的强制备份；返回备份路径并验证备份可读、完整。"""
    path = Path(db_path).resolve()
    bdir = Path(backup_dir) if backup_dir else path.parent / "backups"
    bdir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    cand = bdir / f"{path.stem}_before_3b9_15_{stamp}.db"
    n = 1
    while cand.exists():
        cand = bdir / f"{path.stem}_before_3b9_15_{stamp}_{n}.db"
        n += 1
    conn = _ro_conn(path)
    try:
        journal_mode = str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower()
        expected_rows = int(conn.execute(f"SELECT COUNT(*) FROM {TABLE}").fetchone()[0])
    finally:
        conn.close()
    wal_sidecar = Path(str(path) + "-wal").exists()
    if journal_mode == "wal" or wal_sidecar:
        # WAL 模式下裸拷贝可能漏掉 -wal 内容，改用 SQLite 在线备份 API
        src = _ro_conn(path)
        dst = sqlite3.connect(str(cand))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
    else:
        shutil.copy2(path, cand)
    # 验证备份可读且完整
    bconn = _ro_conn(cand)
    try:
        integrity = bconn.execute("PRAGMA integrity_check").fetchone()[0]
        rows = int(bconn.execute(f"SELECT COUNT(*) FROM {TABLE}").fetchone()[0])
    finally:
        bconn.close()
    if integrity != "ok" or rows != expected_rows:
        raise RuntimeError(
            f"备份校验失败：integrity={integrity}, rows={rows}, expected={expected_rows}, backup={cand}"
        )
    return cand


def restore_backup(db_path: Path | str, backup_path: Path | str) -> dict:
    """从备份文件恢复数据库（仅显式 --restore 使用）；恢复前验证备份可读完整。"""
    path = Path(db_path).resolve()
    backup = Path(backup_path).resolve()
    if not backup.is_file():
        raise FileNotFoundError(f"备份文件不存在：{backup}")
    bconn = _ro_conn(backup)
    try:
        integrity = bconn.execute("PRAGMA integrity_check").fetchone()[0]
        exists = bconn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)
        ).fetchone() is not None
    finally:
        bconn.close()
    if integrity != "ok" or not exists:
        raise RuntimeError(f"备份不可用：integrity={integrity}, table_exists={exists}")
    for suffix in ("-wal", "-shm", "-journal"):
        side = Path(str(path) + suffix)
        if side.exists():
            side.unlink()
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(backup, path)
    fp = db_fingerprint(path)
    return {"restored": True, "backup": str(backup), "fingerprint": fp}


def _cmd_apply(db_path: Path) -> tuple[int, dict]:
    before = db_fingerprint(db_path)
    status = _inspect(db_path)
    base = {"action": "apply", "db": str(db_path), "before": before}
    if not status["table_exists"]:
        return 1, {**base, "changed": False, "failed": True,
                   "error": "fund_aum_history 表不存在，拒绝迁移；请先执行基础 schema 初始化"}
    if not status["needs_migration"]:
        return 0, {**base, "changed": False, "already_migrated": True,
                   "after": before, "message": "数据库已是目标 schema，无需迁移"}
    if status["unknown_columns"] or "report_date_column_missing" in status["reasons"]:
        return 1, {**base, "changed": False, "failed": True,
                   "error": "schema 不兼容（未知列或缺少 report_date），拒绝自动重建："
                            + "; ".join(status["reasons"])}
    cols_before, rows_before = _snapshot(db_path)
    try:
        backup = create_backup(db_path)
    except Exception as exc:  # noqa: BLE001
        return 1, {**base, "changed": False, "failed": True,
                   "error": f"备份失败，未执行迁移：{type(exc).__name__}: {exc}"}
    try:
        with get_connection(db_path) as conn:
            result = ensure_aum_report_date_nullable(conn)
            checks = _verify_connection(conn, cols_before=cols_before, rows_before=rows_before)
            if not checks["passed"]:
                raise RuntimeError(f"迁移后事务内验证失败：{checks}")
        after = db_fingerprint(db_path)
        vconn = _ro_conn(db_path)
        try:
            post_checks = _verify_connection(
                vconn, cols_before=cols_before, rows_before=rows_before)
        finally:
            vconn.close()
        if not post_checks["passed"]:
            raise RuntimeError(f"迁移后只读验证失败：{post_checks}")
        return 0, {**base, "changed": bool(result.get("changed")),
                   "already_migrated": not bool(result.get("changed")),
                   "after": after, "backup": str(backup),
                   "rows_before": len(rows_before), "rows_after": post_checks["rows_count_after"],
                   "migration_result": result, "verification": post_checks}
    except Exception as exc:  # noqa: BLE001
        restored = False
        restore_error = None
        try:
            restore_backup(db_path, backup)
            restored = True
        except Exception as rexc:  # noqa: BLE001
            restore_error = f"{type(rexc).__name__}: {rexc}"
        after = db_fingerprint(db_path)
        return 1, {**base, "changed": False, "failed": True,
                   "error": f"{type(exc).__name__}: {exc}", "backup": str(backup),
                   "restored": restored, "restore_error": restore_error,
                   "after": after}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.fund.migration_cli",
        description=(
            "场外基金 AUM 表时间语义迁移（fund_aum_history.report_date 允许 NULL）"
            "的显式人工迁移工具。默认不带动作时只打印帮助，不执行任何迁移。"
        ),
        epilog=(
            "动作说明：\n"
            "  --check    只读检查当前 schema，判断是否需要迁移（不写数据库）。\n"
            "  --dry-run  只读展示迁移将执行的步骤与前后指纹，不修改任何数据库字节。\n"
            "  --apply    显式执行迁移：先备份（--backups 或数据库同目录 backups/），"
            "单事务重建 fund_aum_history，失败自动回滚并恢复备份；输出备份路径与前后指纹。\n"
            "  --verify   只读验证 schema、行数、索引、aum_id 与 integrity_check。\n"
            "  --restore BACKUP_DB  从指定备份文件显式恢复数据库（先验证备份完整）。\n"
            "\n风险提示：\n"
            "  * 生产库升级必须人工确认并先备份；本工具不会在程序启动时自动迁移。\n"
            "  * --apply 会重建 fund_aum_history（保留全部列、行与 aum_id），"
            "并重建索引；不改动其他表。\n"
            "  * 旧 schema 在迁移前写入 report_date=NULL 会被拒绝并提示先迁移，"
            "不会自动改库，也不会用当天日期顶替。\n"
            "  * 测试请始终使用 --db 指向临时数据库；不要对正式库运行 --apply 除非已获授权。"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true",
                       help="只读检查当前数据库是否需要迁移")
    group.add_argument("--dry-run", action="store_true",
                       help="只读展示迁移计划，不修改数据库")
    group.add_argument("--apply", action="store_true",
                       help="明确执行迁移（先备份；单事务；失败回滚/恢复备份）")
    group.add_argument("--verify", action="store_true",
                       help="只读验证迁移后的 schema、行数、索引与 integrity_check")
    group.add_argument("--restore", metavar="BACKUP_DB",
                       help="从指定备份文件恢复数据库（显式恢复）")
    parser.add_argument("--db", default=str(DEFAULT_DB),
                        help="目标 SQLite 数据库路径（默认 settings.database_path；测试请显式传临时库）")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if not (args.check or args.dry_run or args.apply or args.verify or args.restore):
        parser.print_help()
        return 0
    db_path = Path(args.db)
    try:
        if args.check:
            status = _inspect(db_path)
            _print({"action": "check", "db": str(db_path), **status,
                    "fingerprint": db_fingerprint(db_path)})
            return 0
        if args.dry_run:
            status = _inspect(db_path)
            fp = db_fingerprint(db_path)
            needs = bool(status["needs_migration"])
            _print({
                "action": "dry_run", "db": str(db_path), "changed": False,
                "needs_migration": needs, "before": fp,
                "plan": _plan_steps() if needs else [],
                "note": ("将执行以下迁移步骤（仅展示，未写入任何字节）" if needs
                         else "数据库已是目标 schema，无需迁移"),
                "status": status,
            })
            return 0
        if args.verify:
            status = _inspect(db_path)
            fp = db_fingerprint(db_path)
            checks = {
                "table_exists": bool(status["table_exists"]),
                "report_date_nullable": status["table_exists"] and status["report_date_notnull"] is False,
                "unique_index_ok": "COALESCE(report_date" in status["indexes"].get("uq_fund_aum_natural", ""),
                "report_index_ok": "idx_fund_aum_report" in status["indexes"],
                "evidence_index_ok": "idx_fund_aum_evidence" in status["indexes"],
                "needs_migration_false": not status["needs_migration"],
                "integrity_check": fp["integrity_check"],
            }
            verified = all(bool(checks[k]) for k in (
                "table_exists", "report_date_nullable", "unique_index_ok",
                "report_index_ok", "evidence_index_ok", "needs_migration_false",
            )) and checks["integrity_check"] == "ok"
            _print({"action": "verify", "db": str(db_path), "verified": verified,
                    "checks": checks, "needs_migration": status["needs_migration"],
                    "rows": status["rows"], "fingerprint": fp})
            return 0 if verified else 1
        if args.apply:
            code, doc = _cmd_apply(db_path)
            _print(doc)
            return code
        if args.restore:
            doc = restore_backup(db_path, Path(args.restore))
            _print({"action": "restore", "db": str(db_path), **doc})
            return 0
    except Exception as exc:  # noqa: BLE001
        _print({"action": "error", "db": str(db_path),
                "failed": True, "error": f"{type(exc).__name__}: {exc}"})
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
