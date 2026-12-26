"""阶段 W7：持有期/定期开放结构化规则迁移。

独立于 ETF 表的基金层迁移，全部语句 IF NOT EXISTS，可重复执行：
- 新增 fund_holding_period_rules 结构化规则表（按 share_class_id 唯一）；
- 不修改既有基金表列与历史数据。
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from app.database.db import get_connection

MIGRATION_FILE = (Path(__file__).resolve().parents[2]
                  / "migrations" / "phasew7_holding_period_rules.sql")

TABLE = "fund_holding_period_rules"


def read_migration_sql() -> str:
    return MIGRATION_FILE.read_text(encoding="utf-8")


def ensure_w7_schema(db_path: Path | str | None = None) -> dict:
    """幂等创建结构化持有期规则表。返回表是否存在与行数。"""
    sql = read_migration_sql()
    with get_connection(Path(db_path) if db_path is not None else None) as conn:
        existed = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (TABLE,)).fetchone() is not None
        conn.executescript(sql)
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (TABLE,)).fetchone() is not None
        rows = int(conn.execute(f"SELECT COUNT(*) FROM {TABLE}").fetchone()[0]) if exists else 0
    return {"table": TABLE, "created": bool(not existed and exists),
            "exists": exists, "rows": rows}


def table_columns(conn: sqlite3.Connection) -> list[str]:
    return [str(r[1]) for r in conn.execute(f"PRAGMA table_info({TABLE})").fetchall()]
