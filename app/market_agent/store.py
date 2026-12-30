"""W25 全市场基金快照库（data/market_agent.db）读写层。

独立于正式库 data/fund_agent.db：本模块所有写入只落到市场快照库；
正式库始终以 SQLite URI ``?mode=ro`` + ``PRAGMA query_only=ON`` 只读访问。
"""
from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import statistics
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence
from urllib.parse import quote

from app.market_agent.utils import (
    IS_FORMAL_ADVICE,
    RESEARCH_ONLY,
    MarketAgentError,
    classify_trade_state,
    clean_text,
    compute_total_return_index,
    normalize_code,
    normalize_date,
    now_iso,
    parse_dividend_text,
    parse_fee_rate,
    parse_number,
    parse_percent_fraction,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MARKET_DB = PROJECT_ROOT / "data" / "market_agent.db"
DEFAULT_FORMAL_DB = PROJECT_ROOT / "data" / "fund_agent.db"
LATEST_DATE_COL_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})-(单位净值|累计净值)$")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS market_universe_snapshots (
    snapshot_date TEXT PRIMARY KEY,
    fetched_at TEXT NOT NULL,
    source TEXT NOT NULL,
    universe_total INTEGER NOT NULL,
    snapshot_total INTEGER NOT NULL,
    valid_nav_total INTEGER NOT NULL,
    purchase_allowed_total INTEGER NOT NULL,
    redeem_allowed_total INTEGER NOT NULL,
    stats_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS market_universe (
    fund_code TEXT PRIMARY KEY,
    fund_name TEXT NOT NULL DEFAULT '',
    pinyin_abbr TEXT,
    fund_type TEXT NOT NULL DEFAULT 'unknown',
    pinyin_full TEXT,
    in_snapshot INTEGER NOT NULL DEFAULT 0,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS market_nav_snapshot (
    snapshot_date TEXT NOT NULL,
    fund_code TEXT NOT NULL,
    fund_name TEXT NOT NULL DEFAULT '',
    fund_type TEXT NOT NULL DEFAULT 'unknown',
    unit_nav REAL,
    acc_nav REAL,
    prev_unit_nav REAL,
    prev_acc_nav REAL,
    daily_change REAL,
    daily_return REAL,
    purchase_status TEXT,
    purchase_state TEXT NOT NULL DEFAULT 'unknown',
    redeem_status TEXT,
    redeem_state TEXT NOT NULL DEFAULT 'unknown',
    fee TEXT,
    fee_rate REAL,
    snapshot_id TEXT,
    PRIMARY KEY (snapshot_date, fund_code)
);
CREATE INDEX IF NOT EXISTS idx_market_nav_snapshot_date
    ON market_nav_snapshot(snapshot_date);
CREATE INDEX IF NOT EXISTS idx_market_nav_snapshot_name
    ON market_nav_snapshot(fund_name);
CREATE TABLE IF NOT EXISTS market_type_summary (
    snapshot_date TEXT NOT NULL,
    fund_type TEXT NOT NULL,
    fund_count INTEGER NOT NULL,
    valid_nav_count INTEGER NOT NULL,
    up_count INTEGER NOT NULL,
    down_count INTEGER NOT NULL,
    flat_count INTEGER NOT NULL,
    return_count INTEGER NOT NULL,
    median_return REAL,
    avg_return REAL,
    purchase_open_count INTEGER NOT NULL,
    purchase_limited_count INTEGER NOT NULL,
    purchase_suspended_count INTEGER NOT NULL,
    purchase_unknown_count INTEGER NOT NULL,
    redeem_open_count INTEGER NOT NULL,
    redeem_limited_count INTEGER NOT NULL,
    redeem_suspended_count INTEGER NOT NULL,
    redeem_unknown_count INTEGER NOT NULL,
    PRIMARY KEY (snapshot_date, fund_type)
);
CREATE TABLE IF NOT EXISTS strategy_nav_history (
    fund_code TEXT NOT NULL,
    trade_date TEXT NOT NULL,
    unit_nav REAL NOT NULL,
    acc_nav REAL,
    dividend_per_share REAL NOT NULL DEFAULT 0,
    total_return_index REAL NOT NULL,
    source TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (fund_code, trade_date)
);
CREATE TABLE IF NOT EXISTS strategy_candidate_meta (
    fund_code TEXT PRIMARY KEY,
    fund_name TEXT NOT NULL,
    asset_class TEXT NOT NULL,
    role TEXT,
    base_weight REAL,
    source TEXT NOT NULL,
    note TEXT,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS strategy_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_date TEXT NOT NULL,
    strategy_id TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    metrics_json TEXT NOT NULL,
    target_json TEXT NOT NULL,
    yearly_json TEXT NOT NULL,
    rules_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(run_date, strategy_id)
);
CREATE TABLE IF NOT EXISTS agent_briefs (
    brief_date TEXT PRIMARY KEY,
    generated_at TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    markdown TEXT NOT NULL
);
"""


# ---------------------------------------------------------------------------
# 路径与连接
# ---------------------------------------------------------------------------

def default_market_db_path() -> Path:
    env = os.environ.get("MARKET_AGENT_DB_PATH") or os.environ.get("MARKET_AGENT_DB")
    return Path(env).expanduser() if env else DEFAULT_MARKET_DB


def default_formal_db_path() -> Path:
    env = os.environ.get("FUND_AGENT_DB_PATH")
    return Path(env).expanduser() if env else DEFAULT_FORMAL_DB


def _resolve_path(path: Path | str | None, default: Path) -> Path:
    return Path(path).expanduser().resolve() if path else default.expanduser().resolve()


def _guard_market_write(path: Path, formal_db_path: Path | str | None = None) -> None:
    formal = _resolve_path(formal_db_path, default_formal_db_path())
    if path == formal or path.name == "fund_agent.db":
        raise MarketAgentError(f"拒绝写入正式库路径: {path}（市场数据必须写入独立市场库）")


def connect_market_db(path: Path | str | None = None, *, read_only: bool = False,
                      formal_db_path: Path | str | None = None) -> sqlite3.Connection:
    db_path = _resolve_path(path, default_market_db_path())
    if read_only:
        if not db_path.exists():
            raise MarketAgentError(f"市场快照库不存在: {db_path}")
        uri = "file:" + quote(db_path.as_posix(), safe="/:") + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA temp_store = MEMORY")
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("PRAGMA query_only = ON")
        return conn
    _guard_market_write(db_path, formal_db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA temp_store = MEMORY")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def _connect_formal_ro(formal_db_path: Path | str | None = None) -> sqlite3.Connection:
    path = _resolve_path(formal_db_path, default_formal_db_path())
    if not path.exists():
        raise MarketAgentError(f"正式库不存在: {path}")
    uri = "file:" + quote(path.as_posix(), safe="/:") + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA temp_store = MEMORY")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA query_only = ON")
    return conn


@contextmanager
def market_session(path: Path | str | None = None, *, read_only: bool = False):
    conn = connect_market_db(path, read_only=read_only)
    try:
        yield conn
    finally:
        conn.close()


def ensure_market_schema(db_path: Path | str | None = None, *,
                         formal_db_path: Path | str | None = None) -> Path:
    conn = connect_market_db(db_path, read_only=False, formal_db_path=formal_db_path)
    try:
        _ensure_schema_on_conn(conn)
        conn.commit()
    finally:
        conn.close()
    return _resolve_path(db_path, default_market_db_path())


def _ensure_schema_on_conn(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)
    from app.market_agent.schema_w26 import W26_SCHEMA_SQL
    conn.executescript(W26_SCHEMA_SQL)
    # 幂等补列（已有市场库升级）
    try:
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(market_fund_metrics)")}
        if cols:
            if "outlier_days" not in cols:
                conn.execute("ALTER TABLE market_fund_metrics ADD COLUMN outlier_days INTEGER NOT NULL DEFAULT 0")
            if "quality_flag" not in cols:
                conn.execute("ALTER TABLE market_fund_metrics ADD COLUMN quality_flag TEXT")
    except sqlite3.Error:
        pass


# ---------------------------------------------------------------------------
# AKShare / DataFrame 行规范化
# ---------------------------------------------------------------------------

def _records_from_df(df: Any) -> list[dict[str, Any]]:
    if df is None:
        return []
    if hasattr(df, "to_dict"):
        try:
            rows = df.to_dict("records")
            return [{(str(k).strip() if k is not None else ""): v for k, v in dict(r).items()}
                    for r in rows]
        except Exception as exc:
            raise MarketAgentError(f"DataFrame 转换失败: {exc}") from exc
    if isinstance(df, Sequence) and not isinstance(df, (str, bytes)):
        out = []
        for item in df:
            if not isinstance(item, Mapping):
                raise MarketAgentError("输入行必须是字典/映射")
            out.append({(str(k).strip() if k is not None else ""): v for k, v in item.items()})
        return out
    raise MarketAgentError("无法识别的表格输入类型")


def _first(record: Mapping[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in record:
            return record[key]
    return None


def normalize_universe_rows(df: Any) -> list[dict[str, Any]]:
    records = _records_from_df(df)
    by_code: dict[str, dict[str, Any]] = {}
    for rec in records:
        code = normalize_code(_first(rec, "基金代码", "代码", "fund_code"))
        if code is None:
            continue
        row = {
            "fund_code": code,
            "fund_name": clean_text(_first(rec, "基金简称", "基金名称", "名称")) or code,
            "pinyin_abbr": clean_text(_first(rec, "拼音缩写")),
            "fund_type": clean_text(_first(rec, "基金类型", "类型")) or "unknown",
            "pinyin_full": clean_text(_first(rec, "拼音全称")),
        }
        by_code[code] = row
    return [by_code[k] for k in sorted(by_code)]


def normalize_snapshot_df(df: Any, snapshot_date: str | None = None) -> dict[str, Any]:
    records = _records_from_df(df)
    if not records:
        raise MarketAgentError("全市场净值快照为空")
    keys = {k for rec in records[:50] for k in rec.keys()}
    detected_dates: set[str] = set()
    for key in keys:
        m = LATEST_DATE_COL_RE.match(key)
        if m:
            d = normalize_date(m.group(1))
            if d:
                detected_dates.add(d)
    detected_sorted = sorted(detected_dates)
    latest_date = detected_sorted[-1] if detected_sorted else normalize_date(snapshot_date)
    if latest_date is None:
        raise MarketAgentError("快照缺少 YYYY-MM-DD-单位净值 日期列且未提供 snapshot_date")
    prev_date = None
    if len(detected_sorted) >= 2:
        prev_date = max((d for d in detected_sorted if d < latest_date), default=None)
    unit_col = f"{latest_date}-单位净值"
    acc_col = f"{latest_date}-累计净值"
    prev_unit_col = f"{prev_date}-单位净值" if prev_date else None
    prev_acc_col = f"{prev_date}-累计净值" if prev_date else None
    has_dynamic = latest_date in detected_dates

    by_code: dict[str, dict[str, Any]] = {}
    priority: dict[str, int] = {}
    invalid_code_count = 0
    duplicates_dropped = 0
    for rec in records:
        code = normalize_code(_first(rec, "基金代码", "代码", "fund_code"))
        if code is None:
            invalid_code_count += 1
            continue
        name = clean_text(_first(rec, "基金简称", "基金名称", "名称")) or code
        fund_type = clean_text(_first(rec, "基金类型", "类型")) or "unknown"
        if has_dynamic:
            unit_nav = parse_number(rec.get(unit_col))
            acc_nav = parse_number(rec.get(acc_col))
            prev_unit_nav = parse_number(rec.get(prev_unit_col)) if prev_unit_col else None
            prev_acc_nav = parse_number(rec.get(prev_acc_col)) if prev_acc_col else None
        else:
            unit_nav = parse_number(_first(rec, "单位净值"))
            acc_nav = parse_number(_first(rec, "累计净值"))
            prev_unit_nav = None
            prev_acc_nav = None
        daily_change = parse_number(_first(rec, "增长值", "日增长值"))
        daily_return = parse_percent_fraction(_first(rec, "增长率", "日增长率"))
        if daily_return is None and unit_nav is not None and prev_unit_nav and prev_unit_nav > 0:
            daily_return = unit_nav / prev_unit_nav - 1.0
        if daily_change is None and unit_nav is not None and prev_unit_nav is not None:
            daily_change = unit_nav - prev_unit_nav
        purchase_status = clean_text(_first(rec, "申购状态"))
        redeem_status = clean_text(_first(rec, "赎回状态"))
        fee = clean_text(_first(rec, "手续费", "申购手续费"))
        fee_rate = parse_fee_rate(fee)
        row = {
            "snapshot_date": latest_date,
            "fund_code": code,
            "fund_name": name,
            "fund_type": fund_type,
            "unit_nav": unit_nav,
            "acc_nav": acc_nav,
            "prev_unit_nav": prev_unit_nav,
            "prev_acc_nav": prev_acc_nav,
            "daily_change": daily_change,
            "daily_return": daily_return,
            "purchase_status": purchase_status,
            "purchase_state": classify_trade_state(purchase_status),
            "redeem_status": redeem_status,
            "redeem_state": classify_trade_state(redeem_status),
            "fee": fee,
            "fee_rate": fee_rate,
        }
        score = (
            (4 if unit_nav is not None else 0)
            + (1 if acc_nav is not None else 0)
            + (2 if purchase_status is not None else 0)
            + (2 if redeem_status is not None else 0)
            + (1 if fee is not None else 0)
        )
        if code in by_code:
            duplicates_dropped += 1
            if score > priority[code]:
                by_code[code] = row
                priority[code] = score
        else:
            by_code[code] = row
            priority[code] = score
    rows = [by_code[k] for k in sorted(by_code)]
    if not rows:
        raise MarketAgentError("快照中没有合法基金代码行")
    return {
        "snapshot_date": latest_date,
        "prev_date": prev_date,
        "rows": rows,
        "meta": {
            "raw_count": len(records),
            "normalized_count": len(rows),
            "duplicates_dropped": duplicates_dropped,
            "invalid_code_count": invalid_code_count,
            "date_columns_found": sorted(detected_dates),
            "latest_date_column": unit_col if has_dynamic else None,
            "prev_date_column": prev_unit_col,
        },
    }


def _empty_state_counts() -> dict[str, int]:
    return {"open": 0, "limited": 0, "suspended": 0, "unknown": 0}


def build_snapshot_stats(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    total = len(rows)
    returns: list[float] = []
    up = down = flat = 0
    valid_nav = 0
    fee_known = 0
    fee_zero = 0
    purchase_counts = _empty_state_counts()
    redeem_counts = _empty_state_counts()
    for row in rows:
        if row.get("unit_nav") is not None:
            valid_nav += 1
        if row.get("fee") is not None:
            fee_known += 1
            if row.get("fee_rate") == 0:
                fee_zero += 1
        purchase_counts[row.get("purchase_state") or "unknown"] = (
            purchase_counts.get(row.get("purchase_state") or "unknown", 0) + 1)
        redeem_counts[row.get("redeem_state") or "unknown"] = (
            redeem_counts.get(row.get("redeem_state") or "unknown", 0) + 1)
        ret = row.get("daily_return")
        if ret is not None and math.isfinite(float(ret)):
            val = float(ret)
            returns.append(val)
            if val > 1e-12:
                up += 1
            elif val < -1e-12:
                down += 1
            else:
                flat += 1
    return_count = len(returns)
    up_ratio = round(up / return_count, 6) if return_count else None
    avg_return = round(statistics.fmean(returns), 8) if returns else None
    median_return = round(statistics.median(returns), 8) if returns else None

    groups: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows:
        groups.setdefault(str(row.get("fund_type") or "unknown"), []).append(row)
    type_summary: list[dict[str, Any]] = []
    for fund_type, items in groups.items():
        g_returns = [float(r["daily_return"]) for r in items
                     if r.get("daily_return") is not None and math.isfinite(float(r["daily_return"]))]
        g_up = sum(1 for v in g_returns if v > 1e-12)
        g_down = sum(1 for v in g_returns if v < -1e-12)
        g_flat = len(g_returns) - g_up - g_down
        p_count = _empty_state_counts()
        r_count = _empty_state_counts()
        for r in items:
            ps = r.get("purchase_state") or "unknown"
            rs = r.get("redeem_state") or "unknown"
            p_count[ps] = p_count.get(ps, 0) + 1
            r_count[rs] = r_count.get(rs, 0) + 1
        type_summary.append({
            "fund_type": fund_type,
            "fund_count": len(items),
            "valid_nav_count": sum(1 for r in items if r.get("unit_nav") is not None),
            "up_count": g_up,
            "down_count": g_down,
            "flat_count": g_flat,
            "return_count": len(g_returns),
            "median_return": round(statistics.median(g_returns), 8) if g_returns else None,
            "avg_return": round(statistics.fmean(g_returns), 8) if g_returns else None,
            "purchase_state_counts": p_count,
            "redeem_state_counts": r_count,
            "purchase_allowed_count": p_count["open"] + p_count["limited"],
            "redeem_allowed_count": r_count["open"] + r_count["limited"],
        })
    type_summary.sort(key=lambda x: (-int(x["fund_count"]), str(x["fund_type"])))

    valid_rows = [r for r in rows if r.get("daily_return") is not None]
    top_gainers = [
        {
            "fund_code": r["fund_code"], "fund_name": r["fund_name"],
            "fund_type": r["fund_type"], "daily_return": round(float(r["daily_return"]), 8),
            "unit_nav": r.get("unit_nav"),
        }
        for r in sorted(valid_rows, key=lambda r: float(r["daily_return"]), reverse=True)[:10]
    ]
    top_losers = [
        {
            "fund_code": r["fund_code"], "fund_name": r["fund_name"],
            "fund_type": r["fund_type"], "daily_return": round(float(r["daily_return"]), 8),
            "unit_nav": r.get("unit_nav"),
        }
        for r in sorted(valid_rows, key=lambda r: float(r["daily_return"]))[:10]
    ]
    return {
        "total": total,
        "valid_nav_count": valid_nav,
        "missing_nav_count": total - valid_nav,
        "return_count": return_count,
        "up_count": up,
        "down_count": down,
        "flat_count": flat,
        "unknown_return_count": total - return_count,
        "up_ratio": up_ratio,
        "avg_return": avg_return,
        "median_return": median_return,
        "purchase_state_counts": purchase_counts,
        "redeem_state_counts": redeem_counts,
        "purchase_allowed_count": purchase_counts["open"] + purchase_counts["limited"],
        "redeem_allowed_count": redeem_counts["open"] + redeem_counts["limited"],
        "fee_known_count": fee_known,
        "fee_zero_count": fee_zero,
        "type_summary": type_summary,
        "top_gainers": top_gainers,
        "top_losers": top_losers,
    }


def _fetch_market_live() -> dict[str, Any]:
    try:
        import akshare as ak
    except Exception as exc:  # pragma: no cover - 环境缺少依赖时
        raise MarketAgentError(f"AKShare 不可用: {exc}") from exc
    try:
        universe_df = ak.fund_name_em()
        snapshot_df = ak.fund_open_fund_daily_em()
    except Exception as exc:
        raise MarketAgentError(f"全市场基金列表/净值快照抓取失败: {type(exc).__name__}: {exc}") from exc
    return {"universe": universe_df, "snapshot": snapshot_df}


def refresh_market_universe(
    market_db_path: Path | str | None = None,
    *,
    formal_db_path: Path | str | None = None,
    fetch_fn: Callable[[], Any] | None = None,
    snapshot_date: str | None = None,
    fetched_at: str | None = None,
) -> dict[str, Any]:
    """抓取并落库全市场基金清单 + 最新净值/申赎状态快照（幂等）。"""
    db_path = _resolve_path(market_db_path, default_market_db_path())
    _guard_market_write(db_path, formal_db_path)
    payload = (fetch_fn or _fetch_market_live)()
    if isinstance(payload, Mapping):
        universe_df = payload.get("universe")
        snapshot_df = payload.get("snapshot")
    elif isinstance(payload, (tuple, list)) and len(payload) == 2:
        universe_df, snapshot_df = payload
    else:
        raise MarketAgentError("fetch_fn 必须返回 (universe_df, snapshot_df) 或含 universe/snapshot 的映射")
    universe_rows = normalize_universe_rows(universe_df)
    snapshot_payload = normalize_snapshot_df(snapshot_df, snapshot_date=snapshot_date)
    snap_date = snapshot_payload["snapshot_date"]
    snap_rows = snapshot_payload["rows"]
    # 快照表（fund_open_fund_daily_em）可能不含基金类型列：按代码从全市场清单补齐
    universe_by_code = {r["fund_code"]: r for r in universe_rows}
    for row in snap_rows:
        u = universe_by_code.get(row["fund_code"])
        if not u:
            continue
        if not row.get("fund_type") or row["fund_type"] == "unknown":
            row["fund_type"] = u.get("fund_type") or "unknown"
        if (not row.get("fund_name") or row["fund_name"] == row["fund_code"]) and u.get("fund_name"):
            row["fund_name"] = u["fund_name"]
    stats = build_snapshot_stats(snap_rows)
    meta = snapshot_payload["meta"]
    ts = fetched_at or now_iso()
    snapshot_id = f"{snap_date}@{ts}"
    snapshot_codes = {r["fund_code"] for r in snap_rows}

    # universe 中补充仅出现在快照里的代码
    universe_codes = {r["fund_code"] for r in universe_rows}
    extra_universe = [
        {
            "fund_code": r["fund_code"],
            "fund_name": r["fund_name"],
            "pinyin_abbr": None,
            "fund_type": r["fund_type"],
            "pinyin_full": None,
        }
        for r in snap_rows if r["fund_code"] not in universe_codes
    ]
    all_universe = sorted(universe_rows + extra_universe, key=lambda x: x["fund_code"])
    universe_total = len(universe_rows) if universe_rows else len(all_universe)

    conn = connect_market_db(db_path, read_only=False, formal_db_path=formal_db_path)
    try:
        _ensure_schema_on_conn(conn)
        with conn:
            conn.execute(
                "UPDATE market_universe SET in_snapshot = 0 WHERE in_snapshot <> 0"
            )
            conn.executemany(
                """
                INSERT INTO market_universe (
                    fund_code, fund_name, pinyin_abbr, fund_type, pinyin_full,
                    in_snapshot, first_seen_at, last_seen_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(fund_code) DO UPDATE SET
                    fund_name = excluded.fund_name,
                    pinyin_abbr = COALESCE(excluded.pinyin_abbr, market_universe.pinyin_abbr),
                    fund_type = excluded.fund_type,
                    pinyin_full = COALESCE(excluded.pinyin_full, market_universe.pinyin_full),
                    in_snapshot = excluded.in_snapshot,
                    last_seen_at = excluded.last_seen_at,
                    updated_at = excluded.updated_at
                """,
                [
                    (
                        r["fund_code"], r["fund_name"], r.get("pinyin_abbr"),
                        r["fund_type"], r.get("pinyin_full"),
                        1 if r["fund_code"] in snapshot_codes else 0,
                        ts, ts, ts,
                    )
                    for r in all_universe
                ],
            )
            conn.execute("DELETE FROM market_nav_snapshot WHERE snapshot_date = ?", (snap_date,))
            conn.executemany(
                """
                INSERT INTO market_nav_snapshot (
                    snapshot_date, fund_code, fund_name, fund_type,
                    unit_nav, acc_nav, prev_unit_nav, prev_acc_nav,
                    daily_change, daily_return,
                    purchase_status, purchase_state, redeem_status, redeem_state,
                    fee, fee_rate, snapshot_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        snap_date, r["fund_code"], r["fund_name"], r["fund_type"],
                        r["unit_nav"], r["acc_nav"], r["prev_unit_nav"], r["prev_acc_nav"],
                        r["daily_change"], r["daily_return"],
                        r["purchase_status"], r["purchase_state"],
                        r["redeem_status"], r["redeem_state"],
                        r["fee"], r["fee_rate"], snapshot_id,
                    )
                    for r in snap_rows
                ],
            )
            conn.execute("DELETE FROM market_type_summary WHERE snapshot_date = ?", (snap_date,))
            type_rows = []
            for item in stats["type_summary"]:
                pc = item["purchase_state_counts"]
                rc = item["redeem_state_counts"]
                type_rows.append((
                    snap_date, item["fund_type"], item["fund_count"],
                    item["valid_nav_count"], item["up_count"], item["down_count"],
                    item["flat_count"], item["return_count"],
                    item["median_return"], item["avg_return"],
                    pc["open"], pc["limited"], pc["suspended"], pc["unknown"],
                    rc["open"], rc["limited"], rc["suspended"], rc["unknown"],
                ))
            conn.executemany(
                """
                INSERT INTO market_type_summary (
                    snapshot_date, fund_type, fund_count, valid_nav_count,
                    up_count, down_count, flat_count, return_count,
                    median_return, avg_return,
                    purchase_open_count, purchase_limited_count,
                    purchase_suspended_count, purchase_unknown_count,
                    redeem_open_count, redeem_limited_count,
                    redeem_suspended_count, redeem_unknown_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                type_rows,
            )
            conn.execute(
                """
                INSERT INTO market_universe_snapshots (
                    snapshot_date, fetched_at, source, universe_total,
                    snapshot_total, valid_nav_total,
                    purchase_allowed_total, redeem_allowed_total, stats_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(snapshot_date) DO UPDATE SET
                    fetched_at = excluded.fetched_at,
                    source = excluded.source,
                    universe_total = excluded.universe_total,
                    snapshot_total = excluded.snapshot_total,
                    valid_nav_total = excluded.valid_nav_total,
                    purchase_allowed_total = excluded.purchase_allowed_total,
                    redeem_allowed_total = excluded.redeem_allowed_total,
                    stats_json = excluded.stats_json
                """,
                (
                    snap_date, ts, "akshare.fund_name_em+fund_open_fund_daily_em",
                    universe_total, len(snap_rows), stats["valid_nav_count"],
                    stats["purchase_allowed_count"], stats["redeem_allowed_count"],
                    json.dumps(stats, ensure_ascii=False, allow_nan=False),
                ),
            )
    finally:
        conn.close()
    return {
        "market_db_path": str(db_path),
        "snapshot_date": snap_date,
        "prev_date": snapshot_payload["prev_date"],
        "fetched_at": ts,
        "universe_total": universe_total,
        "snapshot_total": len(snap_rows),
        "valid_nav_total": stats["valid_nav_count"],
        "meta": meta,
        "stats": stats,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
    }


# ---------------------------------------------------------------------------
# 查询接口（只读）
# ---------------------------------------------------------------------------

def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone()
    return row is not None


def get_latest_snapshot(market_db_path: Path | str | None = None,
                        snapshot_date: str | None = None) -> dict[str, Any] | None:
    path = _resolve_path(market_db_path, default_market_db_path())
    if not path.exists():
        return None
    try:
        conn = connect_market_db(path, read_only=True)
    except (MarketAgentError, sqlite3.Error):
        return None
    try:
        if not _table_exists(conn, "market_universe_snapshots"):
            return None
        if snapshot_date:
            row = conn.execute(
                "SELECT * FROM market_universe_snapshots WHERE snapshot_date = ?",
                (normalize_date(snapshot_date) or snapshot_date,),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM market_universe_snapshots ORDER BY snapshot_date DESC LIMIT 1"
            ).fetchone()
        if row is None:
            return None
        stats = json.loads(row["stats_json"])
        type_rows = conn.execute(
            "SELECT * FROM market_type_summary WHERE snapshot_date = ? ORDER BY fund_count DESC",
            (row["snapshot_date"],),
        ).fetchall()
        return {
            "snapshot_date": row["snapshot_date"],
            "fetched_at": row["fetched_at"],
            "source": row["source"],
            "universe_total": int(row["universe_total"]),
            "snapshot_total": int(row["snapshot_total"]),
            "valid_nav_total": int(row["valid_nav_total"]),
            "purchase_allowed_total": int(row["purchase_allowed_total"]),
            "redeem_allowed_total": int(row["redeem_allowed_total"]),
            "stats": stats,
            "type_summary_rows": [dict(r) for r in type_rows],
        }
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def get_market_db_status(market_db_path: Path | str | None = None) -> dict[str, Any]:
    path = _resolve_path(market_db_path, default_market_db_path())
    if not path.exists():
        return {
            "exists": False, "market_db_path": str(path),
            "has_snapshot": False, "history_funds": 0, "history_rows": 0,
            "research_only": RESEARCH_ONLY, "is_formal_advice": IS_FORMAL_ADVICE,
        }
    latest = get_latest_snapshot(path)
    conn = connect_market_db(path, read_only=True)
    try:
        universe_count = int(conn.execute(
            "SELECT COUNT(*) FROM market_universe"
        ).fetchone()[0]) if _table_exists(conn, "market_universe") else 0
        history_rows = int(conn.execute(
            "SELECT COUNT(*) FROM strategy_nav_history"
        ).fetchone()[0]) if _table_exists(conn, "strategy_nav_history") else 0
        history_funds = int(conn.execute(
            "SELECT COUNT(DISTINCT fund_code) FROM strategy_nav_history"
        ).fetchone()[0]) if _table_exists(conn, "strategy_nav_history") else 0
        run_row = conn.execute(
            "SELECT run_id, run_date, strategy_id FROM strategy_runs ORDER BY run_id DESC LIMIT 1"
        ).fetchone() if _table_exists(conn, "strategy_runs") else None
    finally:
        conn.close()
    return {
        "exists": True,
        "market_db_path": str(path),
        "has_snapshot": latest is not None,
        "latest_snapshot": latest,
        "universe_count": universe_count,
        "history_funds": history_funds,
        "history_rows": history_rows,
        "latest_strategy_run": dict(run_row) if run_row else None,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
    }


def search_funds(
    market_db_path: Path | str | None = None,
    *,
    query: str | None = None,
    fund_type: str | None = None,
    purchase_state: str | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    path = _resolve_path(market_db_path, default_market_db_path())
    if not path.exists():
        return []
    limit = max(1, min(int(limit), 200))
    conn = connect_market_db(path, read_only=True)
    try:
        if not _table_exists(conn, "market_universe"):
            return []
        has_snapshot = _table_exists(conn, "market_nav_snapshot")
        latest = None
        if has_snapshot:
            row = conn.execute(
                "SELECT MAX(snapshot_date) FROM market_nav_snapshot"
            ).fetchone()
            latest = row[0] if row else None
        q_code = normalize_code(query) if query else None
        q_text = clean_text(query)
        params: list[Any] = []
        where: list[str] = []
        if has_snapshot and latest:
            sql = """
                SELECT u.fund_code, u.fund_name AS universe_name, u.fund_type AS universe_type,
                       u.pinyin_abbr, u.pinyin_full, u.in_snapshot,
                       s.snapshot_date, s.fund_name, s.fund_type, s.unit_nav, s.acc_nav,
                       s.prev_unit_nav, s.daily_change, s.daily_return,
                       s.purchase_status, s.purchase_state,
                       s.redeem_status, s.redeem_state, s.fee, s.fee_rate
                FROM market_universe u
                LEFT JOIN market_nav_snapshot s
                  ON s.fund_code = u.fund_code AND s.snapshot_date = ?
            """
            params.append(latest)
            if q_text:
                like = f"%{q_text}%"
                conds = ["u.fund_code LIKE ?", "u.fund_name LIKE ?",
                         "COALESCE(u.pinyin_abbr,'') LIKE ?", "COALESCE(u.pinyin_full,'') LIKE ?"]
                params.extend([like, like, like, like])
                if q_code:
                    conds.insert(0, "u.fund_code = ?")
                    params.append(q_code)
                where.append("(" + " OR ".join(conds) + ")")
            if fund_type:
                where.append("u.fund_type = ?")
                params.append(fund_type)
            if purchase_state:
                where.append("s.purchase_state = ?")
                params.append(purchase_state)
            if where:
                sql += " WHERE " + " AND ".join(where)
            sql += " ORDER BY CASE WHEN u.fund_code = ? THEN 0 ELSE 1 END, u.fund_code LIMIT ?"
            params.append(q_code or "")
            params.append(limit)
            rows = conn.execute(sql, tuple(params)).fetchall()
            out = []
            for r in rows:
                item = dict(r)
                item["fund_name"] = item.get("fund_name") or item.get("universe_name") or item["fund_code"]
                item["fund_type"] = item.get("fund_type") or item.get("universe_type") or "unknown"
                for key in ("universe_name", "universe_type", "in_snapshot"):
                    item.pop(key, None)
                out.append(item)
            return out
        # 无快照时退回 universe 元数据
        sql = "SELECT fund_code, fund_name, fund_type, pinyin_abbr, pinyin_full FROM market_universe"
        params = []
        conds = []
        if q_text:
            like = f"%{q_text}%"
            conds.extend(["fund_code LIKE ?", "fund_name LIKE ?", "COALESCE(pinyin_abbr,'') LIKE ?"])
            params.extend([like, like, like])
            if q_code:
                conds.insert(0, "fund_code = ?")
                params.append(q_code)
        if fund_type:
            conds.append("fund_type = ?")
            params.append(fund_type)
        if conds:
            sql += " WHERE " + " AND ".join(conds)
        sql += " ORDER BY fund_code LIMIT ?"
        params.append(limit)
        return [dict(r) for r in conn.execute(sql, tuple(params)).fetchall()]
    finally:
        conn.close()


def get_fund_by_code(market_db_path: Path | str | None = None,
                     code: Any = None) -> dict[str, Any] | None:
    normalized = normalize_code(code)
    if normalized is None:
        return None
    matches = search_funds(market_db_path, query=normalized, limit=10)
    for item in matches:
        if item.get("fund_code") == normalized:
            return item
    return None


# ---------------------------------------------------------------------------
# 策略历史与运行结果存取
# ---------------------------------------------------------------------------

def save_strategy_history(
    market_db_path: Path | str | None,
    histories: Mapping[str, Sequence[Mapping[str, Any]]],
    meta_rows: Iterable[Mapping[str, Any]],
    *,
    formal_db_path: Path | str | None = None,
    fetched_at: str | None = None,
) -> dict[str, Any]:
    db_path = _resolve_path(market_db_path, default_market_db_path())
    _guard_market_write(db_path, formal_db_path)
    ts = fetched_at or now_iso()
    conn = connect_market_db(db_path, read_only=False, formal_db_path=formal_db_path)
    try:
        _ensure_schema_on_conn(conn)
        total_rows = 0
        with conn:
            for code, rows in histories.items():
                norm_code = normalize_code(code)
                if norm_code is None:
                    raise MarketAgentError(f"策略历史基金代码非法: {code!r}")
                conn.execute("DELETE FROM strategy_nav_history WHERE fund_code = ?", (norm_code,))
                values = []
                for row in rows:
                    day = normalize_date(row.get("trade_date") or row.get("nav_date"))
                    unit_nav = parse_number(row.get("unit_nav"))
                    tri = parse_number(row.get("total_return_index"))
                    if day is None or unit_nav is None or tri is None:
                        raise MarketAgentError(f"{norm_code} 策略历史行缺少有效日期/净值/总收益指数")
                    values.append((
                        norm_code, day, unit_nav,
                        parse_number(row.get("acc_nav")),
                        parse_number(row.get("dividend_per_share")) or 0.0,
                        tri, str(row.get("source") or "unknown"), ts,
                    ))
                conn.executemany(
                    """
                    INSERT INTO strategy_nav_history (
                        fund_code, trade_date, unit_nav, acc_nav,
                        dividend_per_share, total_return_index, source, fetched_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    values,
                )
                total_rows += len(values)
            meta_list = []
            for m in meta_rows:
                code = normalize_code(m.get("fund_code"))
                if code is None:
                    raise MarketAgentError(f"策略元数据基金代码非法: {m!r}")
                meta_list.append((
                    code, str(m.get("fund_name") or code),
                    str(m.get("asset_class") or "unknown"),
                    m.get("role"), parse_number(m.get("base_weight")),
                    str(m.get("source") or "unknown"), m.get("note"), ts,
                ))
            conn.executemany(
                """
                INSERT INTO strategy_candidate_meta (
                    fund_code, fund_name, asset_class, role, base_weight,
                    source, note, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(fund_code) DO UPDATE SET
                    fund_name = excluded.fund_name,
                    asset_class = excluded.asset_class,
                    role = excluded.role,
                    base_weight = excluded.base_weight,
                    source = excluded.source,
                    note = excluded.note,
                    updated_at = excluded.updated_at
                """,
                meta_list,
            )
    finally:
        conn.close()
    return {
        "market_db_path": str(db_path),
        "fund_codes": len(histories),
        "total_rows": total_rows,
        "updated_at": ts,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
    }


def load_strategy_history(market_db_path: Path | str | None = None) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    path = _resolve_path(market_db_path, default_market_db_path())
    if not path.exists():
        return [], {}
    conn = connect_market_db(path, read_only=True)
    try:
        if not _table_exists(conn, "strategy_nav_history"):
            return [], {}
        meta_rows = []
        if _table_exists(conn, "strategy_candidate_meta"):
            meta_rows = [dict(r) for r in conn.execute(
                "SELECT * FROM strategy_candidate_meta ORDER BY fund_code"
            ).fetchall()]
        rows = conn.execute(
            """
            SELECT fund_code, trade_date, unit_nav, acc_nav, dividend_per_share,
                   total_return_index, source, fetched_at
            FROM strategy_nav_history ORDER BY fund_code, trade_date
            """
        ).fetchall()
        histories: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            histories.setdefault(r["fund_code"], []).append(dict(r))
        return meta_rows, histories
    finally:
        conn.close()


def save_strategy_run(
    market_db_path: Path | str | None,
    result: Mapping[str, Any],
    *,
    run_date: str | None = None,
    formal_db_path: Path | str | None = None,
    created_at: str | None = None,
) -> dict[str, Any]:
    db_path = _resolve_path(market_db_path, default_market_db_path())
    _guard_market_write(db_path, formal_db_path)
    day = normalize_date(run_date or result.get("run_date") or result.get("end_date")) or date.today().isoformat()
    ts = created_at or now_iso()
    strategy_id = str(result.get("strategy_id") or "unknown")
    conn = connect_market_db(db_path, read_only=False, formal_db_path=formal_db_path)
    try:
        _ensure_schema_on_conn(conn)
        with conn:
            conn.execute(
                """
                INSERT INTO strategy_runs (
                    run_date, strategy_id, start_date, end_date,
                    metrics_json, target_json, yearly_json, rules_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_date, strategy_id) DO UPDATE SET
                    start_date = excluded.start_date,
                    end_date = excluded.end_date,
                    metrics_json = excluded.metrics_json,
                    target_json = excluded.target_json,
                    yearly_json = excluded.yearly_json,
                    rules_json = excluded.rules_json,
                    created_at = excluded.created_at
                """,
                (
                    day, strategy_id,
                    str(result.get("start_date") or ""),
                    str(result.get("end_date") or ""),
                    json.dumps(result.get("metrics") or {}, ensure_ascii=False, allow_nan=False),
                    json.dumps(result.get("target_portfolio") or result.get("target_weights") or {},
                               ensure_ascii=False, allow_nan=False),
                    json.dumps((result.get("metrics") or {}).get("yearly_returns") or {},
                               ensure_ascii=False, allow_nan=False),
                    json.dumps(result.get("rules") or {}, ensure_ascii=False, allow_nan=False),
                    ts,
                ),
            )
    finally:
        conn.close()
    return {"saved": True, "run_date": day, "strategy_id": strategy_id, "created_at": ts}


def load_latest_strategy_run(market_db_path: Path | str | None = None,
                             strategy_id: str | None = None) -> dict[str, Any] | None:
    path = _resolve_path(market_db_path, default_market_db_path())
    if not path.exists():
        return None
    conn = connect_market_db(path, read_only=True)
    try:
        if not _table_exists(conn, "strategy_runs"):
            return None
        if strategy_id:
            row = conn.execute(
                "SELECT * FROM strategy_runs WHERE strategy_id = ? ORDER BY run_date DESC, run_id DESC LIMIT 1",
                (strategy_id,),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM strategy_runs ORDER BY run_date DESC, run_id DESC LIMIT 1"
            ).fetchone()
        if row is None:
            return None
        out = dict(row)
        out["metrics"] = json.loads(out.pop("metrics_json"))
        out["target_portfolio"] = json.loads(out.pop("target_json"))
        out["yearly_returns"] = json.loads(out.pop("yearly_json"))
        out["rules"] = json.loads(out.pop("rules_json"))
        return out
    finally:
        conn.close()


def save_agent_brief(
    market_db_path: Path | str | None,
    brief_date: str,
    payload: Mapping[str, Any],
    markdown: str,
    *,
    generated_at: str | None = None,
    formal_db_path: Path | str | None = None,
) -> dict[str, Any]:
    db_path = _resolve_path(market_db_path, default_market_db_path())
    _guard_market_write(db_path, formal_db_path)
    day = normalize_date(brief_date) or date.today().isoformat()
    ts = generated_at or now_iso()
    conn = connect_market_db(db_path, read_only=False, formal_db_path=formal_db_path)
    try:
        _ensure_schema_on_conn(conn)
        with conn:
            conn.execute(
                """
                INSERT INTO agent_briefs (brief_date, generated_at, payload_json, markdown)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(brief_date) DO UPDATE SET
                    generated_at = excluded.generated_at,
                    payload_json = excluded.payload_json,
                    markdown = excluded.markdown
                """,
                (day, ts, json.dumps(payload, ensure_ascii=False, allow_nan=False), markdown),
            )
    finally:
        conn.close()
    return {"saved": True, "brief_date": day, "generated_at": ts}


def load_latest_agent_brief(market_db_path: Path | str | None = None) -> dict[str, Any] | None:
    path = _resolve_path(market_db_path, default_market_db_path())
    if not path.exists():
        return None
    conn = connect_market_db(path, read_only=True)
    try:
        if not _table_exists(conn, "agent_briefs"):
            return None
        row = conn.execute(
            "SELECT * FROM agent_briefs ORDER BY brief_date DESC LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        out = dict(row)
        out["payload"] = json.loads(out.pop("payload_json"))
        return out
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 策略候选基金深度历史种子（正式库优先，缺失候选按需抓取）
# ---------------------------------------------------------------------------

def _query_formal_fund_history(formal_db_path: Path | str | None,
                               code: str) -> tuple[dict[str, float], dict[str, float], str | None] | None:
    try:
        conn = _connect_formal_ro(formal_db_path)
    except (MarketAgentError, sqlite3.Error):
        return None
    try:
        if not (_table_exists(conn, "fund_nav_daily") and _table_exists(conn, "fund_share_classes")):
            return None
        row = conn.execute(
            "SELECT share_class_id, share_class_name FROM fund_share_classes "
            "WHERE share_class_code = ? ORDER BY is_primary DESC, share_class_id LIMIT 1",
            (code,),
        ).fetchone()
        if row is None:
            return None
        share_id = int(row["share_class_id"])
        name = clean_text(row["share_class_name"])
        try:
            mrow = conn.execute(
                "SELECT m.fund_name FROM fund_share_classes sc "
                "JOIN fund_master m ON m.fund_id = sc.fund_id "
                "WHERE sc.share_class_id = ?", (share_id,),
            ).fetchone()
            if mrow and clean_text(mrow["fund_name"]):
                name = clean_text(mrow["fund_name"])
        except sqlite3.Error:
            pass
        nav_rows = conn.execute(
            "SELECT nav_date, unit_nav, acc_nav FROM fund_nav_daily "
            "WHERE share_class_id = ? AND nav_kind = 'net_value' "
            "AND nav_status = 'normal' AND unit_nav IS NOT NULL ORDER BY nav_date",
            (share_id,),
        ).fetchall()
        if not nav_rows:
            return None
        navs = {r["nav_date"]: float(r["unit_nav"]) for r in nav_rows}
        divs: dict[str, float] = {}
        if _table_exists(conn, "fund_dividends"):
            try:
                div_rows = conn.execute(
                    "SELECT ex_date, cash_per_share FROM fund_dividends "
                    "WHERE share_class_id = ? AND cash_per_share IS NOT NULL",
                    (share_id,),
                ).fetchall()
                for r in div_rows:
                    amt = parse_number(r["cash_per_share"])
                    day = normalize_date(r["ex_date"])
                    if day and amt and amt > 0:
                        divs[day] = divs.get(day, 0.0) + amt
            except sqlite3.Error:
                pass
        return navs, divs, name
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def _normalize_fetched_history(payload: Any) -> tuple[dict[str, float], dict[str, float]]:
    """解析 fetch_fn 返回：dict(nav=..., dividends=...) 或 (nav_df, div_df) 或映射。"""
    nav_obj = None
    div_obj = None
    if isinstance(payload, Mapping):
        nav_obj = payload.get("nav") or payload.get("nav_rows") or payload.get("nav_history")
        div_obj = payload.get("dividends") or payload.get("div_rows") or payload.get("dividends_history")
    elif isinstance(payload, (tuple, list)) and len(payload) == 2:
        nav_obj, div_obj = payload
    if nav_obj is None:
        raise MarketAgentError("抓取函数未返回净值数据")

    navs: dict[str, float] = {}
    if isinstance(nav_obj, Mapping):
        for raw_d, raw_v in nav_obj.items():
            day = normalize_date(raw_d)
            val = parse_number(raw_v)
            if day and val and val > 0:
                navs[day] = val
    else:
        for rec in _records_from_df(nav_obj):
            day = normalize_date(_first(rec, "净值日期", "日期", "trade_date", "nav_date"))
            val = parse_number(_first(rec, "单位净值", "unit_nav", "nav"))
            if day and val and val > 0:
                navs[day] = val

    divs: dict[str, float] = {}
    if div_obj is not None:
        if isinstance(div_obj, Mapping):
            for raw_d, raw_v in div_obj.items():
                day = normalize_date(raw_d)
                amt = parse_number(raw_v)
                if day and amt and amt > 0:
                    divs[day] = divs.get(day, 0.0) + amt
        else:
            for rec in _records_from_df(div_obj):
                day = normalize_date(_first(rec, "除息日", "权益登记日", "ex_date", "date"))
                if day is None:
                    continue
                raw_amt = _first(rec, "每10份分红", "分红", "cash_per_share")
                if isinstance(raw_amt, str) and "每" in raw_amt:
                    amt = parse_dividend_text(raw_amt)
                else:
                    num = parse_number(raw_amt)
                    # 列名为“每10份分红”时按每10份换算；其他列按每份
                    if "每10份" in rec and num is not None:
                        amt = num / 10.0
                    else:
                        amt = parse_dividend_text(raw_amt) if isinstance(raw_amt, str) else (num or 0.0)
                if amt > 0:
                    divs[day] = divs.get(day, 0.0) + amt
    return navs, divs


def _fetch_otc_history_live(code: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    try:
        import akshare as ak
    except Exception as exc:  # pragma: no cover
        raise MarketAgentError(f"AKShare 不可用: {exc}") from exc
    try:
        nav_df = ak.fund_open_fund_info_em(symbol=code, indicator="单位净值走势")
    except Exception as exc:
        raise MarketAgentError(f"{code} 净值历史抓取失败: {type(exc).__name__}: {exc}") from exc
    div_df: Any = []
    try:
        div_df = ak.fund_open_fund_info_em(symbol=code, indicator="分红送配详情")
    except Exception:
        div_df = []
    return nav_df, div_df


def seed_strategy_history(
    market_db_path: Path | str | None = None,
    formal_db_path: Path | str | None = None,
    *,
    fetch_fn: Callable[[str], Any] | None = None,
    fetch_missing: bool = True,
    now: str | None = None,
) -> dict[str, Any]:
    """为 8% 目标策略候选基金准备深度总收益历史并写入市场库。

    正式库存在该基金净值/分红时优先只读复用；否则通过 AKShare 或外部注入
    fetch_fn 抓取。正式库全程只读，不写入。
    """
    from app.market_agent.strategy import CANDIDATES

    ts = now or now_iso()
    histories: dict[str, list[dict[str, Any]]] = {}
    meta_rows: list[dict[str, Any]] = []
    errors: list[str] = []
    summary_codes: dict[str, dict[str, Any]] = {}
    for cand in CANDIDATES:
        code = cand["fund_code"]
        payload = _query_formal_fund_history(formal_db_path, code)
        source = "formal_fund_agent_db"
        name = cand.get("fund_name") or code
        if payload is not None:
            navs, divs, formal_name = payload
            if len(navs) < 200:
                payload = None
            elif formal_name:
                name = formal_name
        if payload is None:
            if not fetch_missing and fetch_fn is None:
                errors.append(f"{code}: 正式库无可用长历史且未允许抓取")
                continue
            source = "akshare.fund_open_fund_info_em" if fetch_fn is None else "injected_fetch_fn"
            try:
                raw = (fetch_fn or _fetch_otc_history_live)(code)
                navs, divs = _normalize_fetched_history(raw)
            except Exception as exc:
                errors.append(f"{code}: {exc}")
                continue
            if len(navs) < 200:
                errors.append(f"{code}: 抓取净值历史不足 200 条（{len(navs)}）")
                continue
        try:
            tri_rows = compute_total_return_index(navs, divs)
        except MarketAgentError as exc:
            errors.append(f"{code}: {exc}")
            continue
        source_rows = [
            {
                "trade_date": r["trade_date"],
                "unit_nav": r["unit_nav"],
                "acc_nav": None,
                "dividend_per_share": r["dividend_per_share"],
                "total_return_index": r["total_return_index"],
                "source": source,
            }
            for r in tri_rows
        ]
        histories[code] = source_rows
        meta_rows.append({
            "fund_code": code,
            "fund_name": name,
            "asset_class": cand.get("asset_class"),
            "role": cand.get("role"),
            "base_weight": cand.get("base_weight"),
            "source": source,
            "note": cand.get("note"),
        })
        summary_codes[code] = {
            "rows": len(source_rows),
            "start_date": source_rows[0]["trade_date"],
            "end_date": source_rows[-1]["trade_date"],
            "source": source,
            "name": name,
        }
    if errors and not histories:
        raise MarketAgentError("策略候选历史准备失败: " + "; ".join(errors))
    save_result = save_strategy_history(
        market_db_path, histories, meta_rows, formal_db_path=formal_db_path, fetched_at=ts,
    )
    return {
        **save_result,
        "codes": summary_codes,
        "errors": errors,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
    }


def rebuild_strategy_history_from_market(
    market_db_path: Path | str | None = None,
    *,
    formal_db_path: Path | str | None = None,
    now: str | None = None,
) -> dict[str, Any]:
    """用独立市场库的全市场历史净值（含分红再投日增长率）重建 6 只策略候选历史。

    统一口径，避免正式库个别历史分红记录与公开净值序列不一致；不写正式库。
    """
    from app.market_agent.strategy import CANDIDATES

    db_path = _resolve_path(market_db_path, default_market_db_path())
    ts = now or now_iso()
    if not db_path.exists():
        raise MarketAgentError(f"市场库不存在: {db_path}")
    conn = connect_market_db(db_path, read_only=True)
    histories: dict[str, list[dict[str, Any]]] = {}
    meta_rows: list[dict[str, Any]] = []
    summary_codes: dict[str, Any] = {}
    try:
        if not _table_exists(conn, "market_fund_nav_history"):
            raise MarketAgentError("market_fund_nav_history 表不存在，请先运行 ingest-history")
        for cand in CANDIDATES:
            code = cand["fund_code"]
            rows = conn.execute(
                """
                SELECT n.nav_date, n.unit_nav, n.acc_nav, n.daily_return
                FROM market_fund_nav_history n
                WHERE n.fund_code=? AND n.unit_nav IS NOT NULL
                ORDER BY n.nav_date
                """,
                (code,),
            ).fetchall()
            if len(rows) < 200:
                raise MarketAgentError(f"候选 {code} 在全市场历史中不足 200 条（{len(rows)}）")
            tri = 1.0
            prev_unit = None
            out_rows = []
            for i, r in enumerate(rows):
                day, unit, acc, dr = r["nav_date"], r["unit_nav"], r["acc_nav"], r["daily_return"]
                ret = dr
                if ret is None and i > 0 and unit is not None and prev_unit and prev_unit > 0:
                    ret = float(unit) / prev_unit - 1.0
                if i > 0:
                    tri *= (1.0 + (float(ret) if ret is not None else 0.0))
                if unit is not None:
                    prev_unit = float(unit)
                out_rows.append({
                    "trade_date": day,
                    "unit_nav": float(unit),
                    "acc_nav": float(acc) if acc is not None else None,
                    "dividend_per_share": 0.0,
                    "total_return_index": round(tri, 10),
                    "source": "market_fund_nav_history",
                })
            histories[code] = out_rows
            meta_rows.append({
                "fund_code": code,
                "fund_name": cand.get("fund_name") or code,
                "asset_class": cand.get("asset_class"),
                "role": cand.get("role"),
                "base_weight": cand.get("base_weight"),
                "source": "market_fund_nav_history",
                "note": "由独立市场库全市场历史净值与分红再投日增长率统一重建",
            })
            summary_codes[code] = {
                "rows": len(out_rows),
                "start_date": out_rows[0]["trade_date"],
                "end_date": out_rows[-1]["trade_date"],
                "source": "market_fund_nav_history",
            }
    finally:
        conn.close()
    save_result = save_strategy_history(
        db_path, histories, meta_rows, formal_db_path=formal_db_path, fetched_at=ts,
    )
    return {
        **save_result,
        "codes": summary_codes,
        "errors": [],
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
    }
