"""阶段 3B-9.19 独立组合表迁移（只增表，显式执行，不在应用启动时自动跑）。"""
from __future__ import annotations

import os
import sqlite3
from urllib.parse import quote
from pathlib import Path

from app.database.db import get_connection

ROOT = Path(__file__).resolve().parents[2]
MIGRATION_FILE = ROOT / "migrations" / "phase3b9_19_portfolio.sql"
PORTFOLIO_TABLES = (
    "portfolio",
    "portfolio_holding",
    "portfolio_snapshot",
    "portfolio_snapshot_holding",
)


class PortfolioSchemaMissingError(RuntimeError):
    """组合表尚未在目标数据库初始化；调用方不得静默绕过。"""


class PortfolioMigrationError(ValueError):
    """迁移目标选择/备份验证失败；不得继续执行 DDL。"""


def _canonical_path(path: Path | str) -> str:
    p = Path(path).expanduser()
    try:
        p = p.resolve(strict=False)
    except OSError:
        p = Path(os.path.abspath(os.fspath(p)))
    return os.path.normcase(str(p))


def paths_equivalent(path_a: Path | str, path_b: Path | str) -> bool:
    """规范化绝对路径 + resolve + samefile，识别相对/别名/链接同一文件。"""
    a, b = Path(path_a), Path(path_b)
    try:
        if a.exists() and b.exists() and os.path.samefile(a, b):
            return True
    except OSError:
        pass
    return _canonical_path(a) == _canonical_path(b)


def require_explicit_migration_path(db_path: Path | str | None) -> Path:
    if db_path is None or (isinstance(db_path, str) and not db_path.strip()):
        raise PortfolioMigrationError(
            "必须显式提供数据库路径 --db；禁止默认/回退使用正式数据库")
    return Path(db_path).expanduser()


def read_migration_sql() -> str:
    return MIGRATION_FILE.read_text(encoding="utf-8")


def inspect_portfolio_schema(db_path: Path | str | None = None) -> dict:
    """只读检查组合表是否存在，不创建/修改任何表（SQLite mode=ro）。"""
    if db_path is None or (isinstance(db_path, str) and not db_path.strip()):
        import app.config as config_module
        configured = getattr(config_module.settings, "database_path", None)
        path = Path(configured) if configured else None
    else:
        path = Path(db_path).expanduser()
    if path is not None and not Path(path).exists():
        return {"initialized": False, "tables": {}, "reasons": ["database_missing"]}
    if path is None:
        return {"initialized": False, "tables": {}, "reasons": ["database_path_missing"]}
    out = {"initialized": True, "tables": {}, "reasons": []}
    conn = None
    try:
        uri = "file:" + quote(path.resolve().as_posix(), safe="/:") + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        conn.execute("PRAGMA temp_store = MEMORY")
        existing = {
            r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        for table in PORTFOLIO_TABLES:
            exists = table in existing
            rows = None
            if exists:
                rows = int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            out["tables"][table] = {"exists": exists, "rows": rows}
            if not exists:
                out["reasons"].append(f"table_missing:{table}")
        out["initialized"] = not out["reasons"]
    except sqlite3.Error as exc:
        return {"initialized": False, "tables": {},
                "reasons": [f"database_unreadable: {exc}"]}
    finally:
        if conn is not None:
            conn.close()
    return out


def ensure_portfolio_schema(db_path: Path | str | None = None) -> dict:
    """幂等创建组合表；调用方必须先明确 db_path（临时库/副本），绝不由本函数猜测或写正式库。"""
    path = require_explicit_migration_path(db_path)
    with get_connection(path) as conn:
        existing = {
            r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        already = all(t in existing for t in PORTFOLIO_TABLES)
        if already:
            out = {}
            for table in PORTFOLIO_TABLES:
                out[table] = int(conn.execute(
                    f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            return {"changed": False, "already_initialized": True,
                    "tables": out, "migration_file": str(MIGRATION_FILE.name)}
        # 显式事务包裹全部 DDL：中途任一语句失败由 get_connection 统一回滚，
        # 不留下半成品表；executescript 自身会先隐式提交，故必须显式 BEGIN/COMMIT。
        sql = read_migration_sql()
        if sql.lstrip().upper().startswith("BEGIN"):
            raise PortfolioMigrationError(
                "迁移 SQL 不应自带事务控制；由迁移函数统一管理 BEGIN/COMMIT")
        conn.executescript("BEGIN IMMEDIATE;\n" + sql + "\nCOMMIT;")
        out = {}
        for table in PORTFOLIO_TABLES:
            out[table] = int(conn.execute(
                f"SELECT COUNT(*) FROM {table}").fetchone()[0])
    return {"changed": True, "already_initialized": False, "tables": out,
            "migration_file": str(MIGRATION_FILE.name)}
