"""阶段 W22：定期开放基金开放/封闭期日历与封闭期赎回费口径迁移。

独立于 ETF 表的基金层迁移，全部语句 IF NOT EXISTS / 查 PRAGMA 补列，可重复执行：
- 新增 fund_open_closed_periods 逐期日历表（近相邻开/闭期，外键到份额）；
- 给 fund_fee_rules 幂等补列 closed_period_full（仅 closed_period 赎回基准使用，0/1）；
- 不修改既有基金表列与历史数据（新增列旧行均为 NULL）。
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from app.database.db import get_connection

MIGRATION_FILE = (Path(__file__).resolve().parents[2]
                  / "migrations" / "phasew22_open_closed_periods.sql")

TABLE = "fund_open_closed_periods"
FEE_COLUMN = "closed_period_full"


def read_migration_sql() -> str:
    return MIGRATION_FILE.read_text(encoding="utf-8")


def ensure_w22_schema(db_path: Path | str | None = None) -> dict:
    """幂等创建日历表并为 fund_fee_rules 补 closed_period_full 列。"""
    sql = read_migration_sql()
    with get_connection(Path(db_path) if db_path is not None else None) as conn:
        existed = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (TABLE,)).fetchone() is not None
        conn.executescript(sql)
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (TABLE,)).fetchone() is not None
        added: list[str] = []
        fee_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='fund_fee_rules'"
        ).fetchone() is not None
        if fee_exists:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(fund_fee_rules)")}
            if FEE_COLUMN not in cols:
                conn.execute(
                    f"ALTER TABLE fund_fee_rules ADD COLUMN {FEE_COLUMN} INTEGER")
                added.append(FEE_COLUMN)
        rows = int(conn.execute(f"SELECT COUNT(*) FROM {TABLE}").fetchone()[0]) if exists else 0
    return {
        "table": TABLE,
        "created": bool(not existed and exists),
        "exists": exists,
        "rows": rows,
        "fund_fee_rules_added_columns": added,
    }


def table_columns(conn: sqlite3.Connection) -> list[str]:
    return [str(r[1]) for r in conn.execute(f"PRAGMA table_info({TABLE})").fetchall()]
