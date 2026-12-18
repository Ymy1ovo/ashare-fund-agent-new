"""阶段 3B-9.19 独立组合表迁移（只增表，显式执行，不在应用启动时自动跑）。"""
from __future__ import annotations

import sqlite3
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


def read_migration_sql() -> str:
    return MIGRATION_FILE.read_text(encoding="utf-8")


def inspect_portfolio_schema(db_path: Path | str | None = None) -> dict:
    """只读检查组合表是否存在，不创建/修改任何表。"""
    path = Path(db_path) if isinstance(db_path, (str, Path)) else db_path
    if path is not None and not Path(path).exists():
        return {"initialized": False, "tables": {}, "reasons": ["database_missing"]}
    out = {"initialized": True, "tables": {}, "reasons": []}
    with get_connection(path) as conn:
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
    return out


def ensure_portfolio_schema(db_path: Path | str | None = None) -> dict:
    """幂等创建组合表；调用方必须先明确 db_path（临时库/副本），绝不由本函数猜测或写正式库。"""
    path = Path(db_path) if isinstance(db_path, (str, Path)) else db_path
    with get_connection(path) as conn:
        conn.executescript(read_migration_sql())
        out = {}
        for table in PORTFOLIO_TABLES:
            out[table] = int(conn.execute(
                f"SELECT COUNT(*) FROM {table}").fetchone()[0])
    return {"changed": True, "tables": out,
            "migration_file": str(MIGRATION_FILE.name)}
