"""阶段 3B-9.14 迁移：fund_aum_history.report_date 允许 NULL（未知报告期）。

- 旧表 report_date 为 NOT NULL，无法表达“报告期未知”。
- 迁移重建表：保留全部列与行（含 aum_id），仅把 report_date 改为可空，
  并把自然键唯一索引中的 report_date 改为 COALESCE(report_date, '__UNKNOWN__')，
  使未知报告期同样幂等（同一基金/份额/来源只允许一条 NULL 报告期记录）。
- 幂等：已是可空且索引已更新时直接返回 changed=False，不做任何写入。
- 事务：显式 BEGIN，全部 DDL/DML 在同一事务内；异常由调用方回滚。
- 回滚方案：迁移前备份数据库文件；失败自动回滚；如需手工回滚且表中无
  NULL report_date，可反向重建为 NOT NULL，或直接恢复备份。
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from app.database.db import get_connection

TABLE = "fund_aum_history"
_OLD_SUFFIX = "__0b2_old"

_EXTRA_COLUMNS = (
    ("announcement_id", "TEXT"),
    ("announcement_url", "TEXT"),
    ("evidence_level", "TEXT"),
    ("disclosed_at", "TEXT"),
    ("detail", "TEXT"),
)

_NEW_TABLE_SQL = """
CREATE TABLE fund_aum_history (
    aum_id INTEGER PRIMARY KEY AUTOINCREMENT,
    fund_id INTEGER REFERENCES fund_master(fund_id) ON DELETE CASCADE,
    share_class_id INTEGER
        REFERENCES fund_share_classes(share_class_id) ON DELETE CASCADE,
    report_date TEXT,
    aum_total REAL,
    shares_total REAL,
    aum_unit TEXT,
    source TEXT NOT NULL,
    ingested_at TEXT NOT NULL,
    announcement_id TEXT,
    announcement_url TEXT,
    evidence_level TEXT,
    disclosed_at TEXT,
    detail TEXT,
    CHECK (fund_id IS NOT NULL OR share_class_id IS NOT NULL)
)
"""

_COLUMNS = (
    "aum_id", "fund_id", "share_class_id", "report_date", "aum_total",
    "shares_total", "aum_unit", "source", "ingested_at",
    "announcement_id", "announcement_url", "evidence_level", "disclosed_at", "detail",
)

_INDEX_SQL = (
    "CREATE INDEX IF NOT EXISTS idx_fund_aum_report ON fund_aum_history(report_date)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_fund_aum_natural "
    "ON fund_aum_history(COALESCE(fund_id, -1), COALESCE(share_class_id, -1), "
    "COALESCE(report_date, '__UNKNOWN__'), source)",
    "CREATE INDEX IF NOT EXISTS idx_fund_aum_evidence ON fund_aum_history(evidence_level)",
)


def _table_info(conn: sqlite3.Connection) -> dict[str, tuple]:
    return {r[1]: tuple(r) for r in conn.execute(f"PRAGMA table_info({TABLE})").fetchall()}


def _index_sql(conn: sqlite3.Connection) -> dict[str, str]:
    return {
        r[0]: r[1] or ""
        for r in conn.execute(
            "SELECT name, sql FROM sqlite_master WHERE type='index' AND tbl_name=?", (TABLE,)
        ).fetchall()
    }


def _migrate(conn: sqlite3.Connection) -> dict:
    info = _table_info(conn)
    if not info:
        return {"table": TABLE, "changed": False, "exists": False, "rows": 0}
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    for name, sqltype in _EXTRA_COLUMNS:
        if name not in info:
            conn.execute(f"ALTER TABLE {TABLE} ADD COLUMN {name} {sqltype}")
    info = _table_info(conn)
    indexes = _index_sql(conn)
    already = (
        int(info["report_date"][3]) == 0
        and "COALESCE(report_date" in indexes.get("uq_fund_aum_natural", "")
        and "idx_fund_aum_report" in indexes
        and "idx_fund_aum_evidence" in indexes
    )
    row_count = int(conn.execute(f"SELECT COUNT(*) FROM {TABLE}").fetchone()[0])
    if already:
        return {"table": TABLE, "changed": False, "exists": True, "rows": row_count,
                "report_date_notnull": False}

    old_name = TABLE + _OLD_SUFFIX
    # 上一次失败若留下临时表，先清掉（同一事务内不会留下，但防御性处理）
    conn.execute(f"DROP TABLE IF EXISTS {old_name}")
    conn.execute(f"ALTER TABLE {TABLE} RENAME TO {old_name}")
    for idx in ("uq_fund_aum_natural", "idx_fund_aum_report", "idx_fund_aum_evidence"):
        conn.execute(f"DROP INDEX IF EXISTS {idx}")
    conn.execute(_NEW_TABLE_SQL)
    cols = ", ".join(_COLUMNS)
    conn.execute(
        f"INSERT INTO {TABLE} ({cols}) SELECT {cols} FROM {old_name} ORDER BY aum_id"
    )
    conn.execute(f"DROP TABLE {old_name}")
    for sql in _INDEX_SQL:
        conn.execute(sql)
    new_count = int(conn.execute(f"SELECT COUNT(*) FROM {TABLE}").fetchone()[0])
    if new_count != row_count:
        raise RuntimeError(
            f"迁移行数不一致：before={row_count}, after={new_count}，已回滚"
        )
    return {"table": TABLE, "changed": True, "exists": True, "rows": new_count,
            "report_date_notnull": False}


def ensure_aum_report_date_nullable(conn_or_path=None) -> dict:
    """幂等迁移入口：可传 sqlite3.Connection（由调用方提交/回滚）或 db 路径/None。"""
    if isinstance(conn_or_path, sqlite3.Connection):
        return _migrate(conn_or_path)
    with get_connection(conn_or_path) as conn:
        return _migrate(conn)


def ensure_temporal_schema(db_path: Path | None = None) -> dict:
    """按数据库路径执行幂等迁移。"""
    return ensure_aum_report_date_nullable(db_path)
