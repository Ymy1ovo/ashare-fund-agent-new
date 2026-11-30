"""阶段3B-6.2.3.2.1 官方交易日历数据层。

**与行情表完全隔离**：只操作 ``cal_*`` 前缀的表。

三条硬约束：

1. ``market_calendar_day``（交易所开市）与
   ``index_publication_calendar``（指数实际发布）**必须分离**
2. 每条日历记录必须关联 ``source_id``
3. 未取得的日期保持 ``unknown``，**不得无证据补全**
"""
from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIGRATION_UP = ROOT / "migrations" / "phase3b6_2_3_2_1_calendar.sql"
MIGRATION_DOWN = (ROOT / "migrations"
                  / "phase3b6_2_3_2_1_calendar_down.sql")

CAL_TABLES = ("cal_source", "market_calendar_day",
              "index_publication_calendar")

MARKETS = ("stock", "bond", "hk")
EVIDENCE_LEVELS = ("A", "B", "C", "D")


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def get_cal_connection(db_path: Path | None = None):
    from app.database.db import get_connection
    return get_connection(db_path)


def enable_foreign_keys(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA foreign_keys = ON")


def init_cal_layer(conn: sqlite3.Connection) -> dict:
    """建表（幂等）。"""
    enable_foreign_keys(conn)
    conn.executescript(MIGRATION_UP.read_text(encoding="utf-8"))
    return cal_table_counts(conn)


def rollback_cal_layer(conn: sqlite3.Connection) -> dict:
    """回滚：只删 cal_* 表。"""
    enable_foreign_keys(conn)
    before = cal_table_counts(conn)
    conn.executescript(MIGRATION_DOWN.read_text(encoding="utf-8"))
    return {"before": before, "after": cal_table_counts(conn)}


def cal_table_counts(conn: sqlite3.Connection) -> dict:
    out = {}
    for t in CAL_TABLES:
        exists = conn.execute(
            "select count(*) from sqlite_master where type='table' and name=?",
            (t,)).fetchone()[0]
        out[t] = (conn.execute(f"select count(*) from {t}").fetchone()[0]
                  if exists else None)
    return out


def file_sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def upsert_source(conn: sqlite3.Connection, src: dict) -> str:
    """幂等写入来源。"""
    sid = src["source_id"]
    exists = conn.execute(
        "select count(*) from cal_source where source_id=?",
        (sid,)).fetchone()[0]
    cols = ("source_id", "market", "exchange", "source_type",
            "official_url", "source_title", "retrieval_time", "file_path",
            "file_sha256", "file_bytes", "coverage_start", "coverage_end",
            "evidence_level", "usable_for_history", "limitation")
    vals = [src.get(c) for c in cols]
    if exists:
        sets = ", ".join(f"{c}=?" for c in cols if c != "source_id")
        conn.execute(
            f"update cal_source set {sets} where source_id=?",
            [v for c, v in zip(cols, vals) if c != "source_id"] + [sid])
        return "updated"
    ph = ", ".join("?" for _ in cols)
    conn.execute(
        f"insert into cal_source ({', '.join(cols)}, created_at) "
        f"values ({ph}, ?)", vals + [now_iso()])
    return "inserted"


def insert_calendar_days(conn: sqlite3.Connection, market: str,
                         exchange: str, days: list[dict],
                         source_id: str) -> dict:
    """插入市场日历（幂等：主键冲突跳过）。"""
    inserted = skipped = 0
    for d in days:
        cur = conn.execute(
            "insert or ignore into market_calendar_day "
            "(market, exchange, calendar_date, is_open, session_type, "
            "holiday_name, source_id, evidence_status, note) "
            "values (?,?,?,?,?,?,?,?,?)",
            (market, exchange, d["date"], 1 if d.get("is_open") else 0,
             d.get("session_type", "normal"), d.get("holiday_name"),
             source_id, d.get("evidence_status", "unknown"),
             d.get("note")))
        if cur.rowcount:
            inserted += 1
        else:
            skipped += 1
    return {"inserted": inserted, "skipped": skipped}


def insert_publication(conn: sqlite3.Connection, index_code: str,
                       rows: list[dict], source_id: str | None) -> dict:
    """插入指数发布日历。"""
    inserted = skipped = 0
    for r in rows:
        cur = conn.execute(
            "insert or ignore into index_publication_calendar "
            "(index_code, calendar_date, publication_status, "
            "publication_evidence, source_id, note) values (?,?,?,?,?,?)",
            (index_code, r["date"],
             r.get("publication_status", "unknown"),
             r.get("publication_evidence"), source_id, r.get("note")))
        if cur.rowcount:
            inserted += 1
        else:
            skipped += 1
    return {"inserted": inserted, "skipped": skipped}


def coverage_report(conn: sqlite3.Connection, market: str,
                    exchange: str) -> dict:
    """按年度检查覆盖缺口。"""
    rows = conn.execute(
        "select calendar_date from market_calendar_day "
        "where market=? and exchange=? order by calendar_date",
        (market, exchange)).fetchall()
    dates = [r[0] for r in rows]
    if not dates:
        return {"market": market, "exchange": exchange, "days": 0,
                "coverage_start": None, "coverage_end": None,
                "years_covered": [], "years_missing": []}
    years = sorted({d[:4] for d in dates})
    y0, y1 = int(years[0]), int(years[-1])
    all_years = [str(y) for y in range(y0, y1 + 1)]
    missing = [y for y in all_years if y not in years]
    return {
        "market": market, "exchange": exchange, "days": len(dates),
        "coverage_start": dates[0], "coverage_end": dates[-1],
        "years_covered": years, "years_missing": missing,
        "is_continuous": not missing,
    }


def assert_cal_isolated(conn: sqlite3.Connection) -> dict:
    """证明日历层与行情表隔离。"""
    names = [r[0] for r in conn.execute(
        "select name from sqlite_master where type='table' "
        "and name in ({}) order by name".format(
            ",".join("?" * len(CAL_TABLES))), CAL_TABLES)]
    # 日历表不得写入行情表
    leaked = conn.execute(
        "select count(*) from index_daily where index_code like 'CAL_%'"
    ).fetchone()[0]
    return {"cal_tables": names, "cal_table_count": len(names),
            "leaked_into_index_daily": leaked,
            "isolated": len(names) == len(CAL_TABLES) and leaked == 0}
