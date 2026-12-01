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

MARKETS = ("stock", "bond", "hk", "exchange_common")
EVIDENCE_LEVELS = ("A", "B", "C", "D")
SESSION_TYPES = ("normal", "half_day", "closed", "special")
# 细粒度证据基准（3B-6.2.3.2.1.2.1.1）
EVIDENCE_BASIS_VALUES = (
    "officially_announced_closed",
    "derived_weekend",
    "derived_open",
    "official_daily_verified",
    "unknown",
)
# basis -> 粗粒度 evidence_status 的强制映射
BASIS_TO_STATUS = {
    "officially_announced_closed": "verified",
    "official_daily_verified": "verified",
    "derived_weekend": "unverified",
    "derived_open": "unverified",
    "unknown": "unknown",
}
MIGRATION_BASIS_UP = (ROOT / "migrations"
                      / "phase3b6_2_3_2_1_2_1_1_evidence_basis.sql")
MIGRATION_BASIS_DOWN = (ROOT / "migrations"
                        / "phase3b6_2_3_2_1_2_1_1_evidence_basis_down.sql")
FIX_MIGRATION_UP = (ROOT / "migrations"
                    / "phase3b6_2_3_2_1_1_calendar_fix.sql")
FIX_MIGRATION_DOWN = (ROOT / "migrations"
                      / "phase3b6_2_3_2_1_1_calendar_fix_down.sql")


def validate_date(value) -> str:
    """严格校验 YYYY-MM-DD。非法即抛 ValueError。

    接受：合法日历日（含闰年 2-29）
    拒绝：2023-02-29、2024-13-01、2024-00-10、2024-1-1、空值、None
    """
    import re as _re
    from datetime import datetime as _dt
    if value is None:
        raise ValueError("日期不得为 None")
    if not isinstance(value, str):
        raise ValueError(f"日期必须为字符串，实际 {type(value).__name__}")
    if not _re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError(f"日期格式非法（须 YYYY-MM-DD）：{value!r}")
    try:
        _dt.strptime(value, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError(f"非法日历日期：{value!r}（{exc}）") from exc
    return value


def validate_is_open(value) -> int:
    """严格校验 is_open。**None/缺失/非法类型一律拒绝，不得转为休市。**"""
    if value is None:
        raise ValueError("is_open 不得为 None（未知状态不得当作休市）")
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, int) and value in (0, 1):
        return value
    raise ValueError(f"is_open 非法类型/值：{value!r}（仅接受 True/False/1/0）")


def validate_evidence_basis(value) -> str:
    """严格校验 evidence_basis。"""
    if value is None:
        return "unknown"
    if value not in EVIDENCE_BASIS_VALUES:
        raise ValueError(
            f"evidence_basis 非法：{value!r}"
            f"（仅允许 {EVIDENCE_BASIS_VALUES}）")
    return value


def basis_to_status(basis: str) -> str:
    """由 evidence_basis 推导粗粒度 evidence_status。"""
    validate_evidence_basis(basis)
    return BASIS_TO_STATUS[basis]


def validate_session_type(value) -> str:
    """严格校验 session_type。"""
    if value is None:
        return "normal"
    if value not in SESSION_TYPES:
        raise ValueError(
            f"session_type 非法：{value!r}（仅允许 {SESSION_TYPES}）")
    return value


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def get_cal_connection(db_path: Path | None = None):
    from app.database.db import get_connection
    return get_connection(db_path)


def enable_foreign_keys(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA foreign_keys = ON")


def init_cal_layer(conn: sqlite3.Connection) -> dict:
    """建表（幂等）。

    建表后自动应用 ``evidence_basis`` 增量迁移，保证新建库与
    已迁移库结构一致（迁移本身幂等，重复调用无副作用）。
    """
    enable_foreign_keys(conn)
    conn.executescript(MIGRATION_UP.read_text(encoding="utf-8"))
    # 新库需要补齐 3B-6.2.3.2.1.2.1.1 新增列
    cols = [r[1] for r in conn.execute(
        "pragma table_info(market_calendar_day)")]
    if cols and "evidence_basis" not in cols:
        conn.executescript(MIGRATION_BASIS_UP.read_text(encoding="utf-8"))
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
        if "is_open" not in d:
            raise ValueError("缺少 is_open 字段（不得默认为休市）")
        if "date" not in d:
            raise ValueError("缺少 date 字段")
        date_v = validate_date(d["date"])
        open_v = validate_is_open(d["is_open"])
        sess_v = validate_session_type(d.get("session_type"))
        basis_v = validate_evidence_basis(d.get("evidence_basis"))
        # 粗粒度状态由 basis 强制决定，**不允许调用方自行声明**
        status_v = basis_to_status(basis_v)
        cur = conn.execute(
            "insert or ignore into market_calendar_day "
            "(market, exchange, calendar_date, is_open, session_type, "
            "holiday_name, source_id, evidence_status, note, evidence_basis) "
            "values (?,?,?,?,?,?,?,?,?,?)",
            (market, exchange, date_v, open_v, sess_v, d.get("holiday_name"),
             source_id, status_v, d.get("note"), basis_v))
        if cur.rowcount:
            inserted += 1
        else:
            skipped += 1
    return {"inserted": inserted, "skipped": skipped}


def insert_publication(conn: sqlite3.Connection, index_code: str,
                       rows: list[dict], source_id: str) -> dict:
    """插入指数发布日历。**source_id 必填且必须存在。**"""
    if not source_id:
        raise ValueError("source_id 不得为空（发布记录必须有来源）")
    exists = conn.execute(
        "select count(*) from cal_source where source_id=?",
        (source_id,)).fetchone()[0]
    if not exists:
        raise ValueError(f"source_id 不存在：{source_id}")
    inserted = skipped = 0
    for r in rows:
        if "date" not in r:
            raise ValueError("缺少 date 字段")
        date_v = validate_date(r["date"])
        cur = conn.execute(
            "insert or ignore into index_publication_calendar "
            "(index_code, calendar_date, publication_status, "
            "publication_evidence, source_id, note) values (?,?,?,?,?,?)",
            (index_code, date_v,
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


def apply_boundary_fix(conn: sqlite3.Connection) -> dict:
    """应用 3B-6.2.3.2.1.1 边界修复（幂等）。"""
    enable_foreign_keys(conn)
    cols = {r[1] for r in conn.execute(
        "pragma table_info(index_publication_calendar)")}
    if not cols:
        return {"applied": False, "reason": "表不存在"}
    # 检查 source_id 是否已 NOT NULL
    info = {r[1]: r for r in conn.execute(
        "pragma table_info(index_publication_calendar)")}
    notnull = info["source_id"][3] if "source_id" in info else 0
    if notnull:
        return {"applied": False, "reason": "已修复（source_id NOT NULL）"}
    conn.executescript(FIX_MIGRATION_UP.read_text(encoding="utf-8"))
    return {"applied": True}


def rollback_boundary_fix(conn: sqlite3.Connection) -> dict:
    enable_foreign_keys(conn)
    conn.executescript(FIX_MIGRATION_DOWN.read_text(encoding="utf-8"))
    return {"rolled_back": True}


def _run_atomic_script(conn: sqlite3.Connection, sql: str) -> None:
    """在单一事务内执行 DDL+DML 脚本，失败整体回滚。

    SQLite 支持事务性 DDL，因此 ``ALTER TABLE`` 与 ``UPDATE`` 可同事务。
    失败时不会留下半迁移状态。
    """
    # DROP COLUMN 需要重建表，走临时文件；本机临时目录偶发不可写，
    # 强制使用内存临时存储（PRAGMA 不影响持久化数据）。
    conn.execute("PRAGMA temp_store = MEMORY")
    conn.execute("SAVEPOINT mig_atomic")
    try:
        for stmt in _split_sql(sql):
            conn.execute(stmt)
    except Exception:
        conn.execute("ROLLBACK TO mig_atomic")
        conn.execute("RELEASE mig_atomic")
        raise
    conn.execute("RELEASE mig_atomic")


def _split_sql(sql: str) -> list[str]:
    """按分号切分 SQL，跳过纯注释块与空语句。"""
    import re as _re
    # 去掉整行注释
    lines = [ln for ln in sql.splitlines()
             if not ln.strip().startswith("--")]
    body = "\n".join(lines)
    out = []
    for chunk in body.split(";"):
        s = chunk.strip()
        if s:
            out.append(s)
    return out


def apply_evidence_basis_migration(conn: sqlite3.Connection) -> dict:
    """应用 evidence_basis 迁移（幂等 + 原子）。"""
    enable_foreign_keys(conn)
    cols = [r[1] for r in conn.execute(
        "pragma table_info(market_calendar_day)")]
    if not cols:
        return {"applied": False, "reason": "表不存在"}
    if "evidence_basis" in cols:
        return {"applied": False, "reason": "已迁移"}
    _run_atomic_script(conn, MIGRATION_BASIS_UP.read_text(encoding="utf-8"))
    return {"applied": True}


def rollback_evidence_basis_migration(conn: sqlite3.Connection) -> dict:
    """回滚 evidence_basis 迁移（幂等 + 原子）。

    **只按 evidence_basis → evidence_status 映射降级，不做无条件升级。**
    列不存在时直接返回，连续调用两次不抛异常。
    """
    enable_foreign_keys(conn)
    cols = [r[1] for r in conn.execute(
        "pragma table_info(market_calendar_day)")]
    if not cols:
        return {"rolled_back": False, "reason": "表不存在"}
    if "evidence_basis" not in cols:
        return {"rolled_back": False, "reason": "无需回滚（列已不存在）"}
    _run_atomic_script(conn, MIGRATION_BASIS_DOWN.read_text(encoding="utf-8"))
    return {"rolled_back": True}


def basis_distribution(conn: sqlite3.Connection) -> dict:
    """返回 (exchange, basis, status) -> count 的分布。"""
    rows = conn.execute(
        "select exchange, evidence_basis, evidence_status, count(*) "
        "from market_calendar_day "
        "group by exchange, evidence_basis, evidence_status "
        "order by exchange, evidence_basis").fetchall()
    return [{"exchange": r[0], "evidence_basis": r[1],
             "evidence_status": r[2], "count": r[3]} for r in rows]
