"""W26 全市场基金历史净值/收益摄取。

- 全量：一次性抓取 pingzhongdata/{code}.js（含单位净值走势/累计净值/现金分红后的
  日增长率 equityReturn、货币基金每万份收益与 7 日年化），按基金代码幂等写入
  ``market_fund_nav_history``；支持断点续跑、失败重试与礼貌限速/退避。
- 增量：把每日全市场快照（已含最新单位净值/累计净值/日增长率）追加进历史表，
  无需对 2 万+基金逐个发请求。
- 正式库始终只读，写入只发生在独立市场库 data/market_agent.db。
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from app.market_agent.store import (
    _guard_market_write,
    _resolve_path,
    connect_market_db,
    default_formal_db_path,
    default_market_db_path,
    ensure_market_schema,
)
from app.market_agent.utils import (
    IS_FORMAL_ADVICE,
    RESEARCH_ONLY,
    MarketAgentError,
    normalize_code,
    normalize_date,
    now_iso,
    parse_number,
)

PZD_URL = "https://fund.eastmoney.com/pingzhongdata/{code}.js"
PZD_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    ),
    "Referer": "https://fund.eastmoney.com/",
}
_EPOCH_ORDINAL = date(1970, 1, 1).toordinal()
_RE_NAME = re.compile(r'var\s+fS_name\s*=\s*"((?:\\.|[^"\\])*)"')


def _ms_to_day(ms: Any) -> str | None:
    val = parse_number(ms)
    if val is None:
        return None
    try:
        days = (int(val) + 8 * 3600 * 1000) // 86400000
        return date.fromordinal(_EPOCH_ORDINAL + days).isoformat()
    except (ValueError, OverflowError):
        return None


def _extract_json_var(text: str, var_name: str) -> Any:
    m = re.search(
        rf"var\s+{re.escape(var_name)}\s*=\s*(\[.*?\])\s*;", text, re.S
    )
    if not m:
        return None
    raw = m.group(1)
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return None


def _extract_name(text: str) -> str | None:
    m = _RE_NAME.search(text)
    if not m:
        return None
    raw = m.group(1)
    try:
        return json.loads(f'"{raw}"')
    except Exception:
        return raw


def parse_pingzhongdata(text: str, fund_code: str) -> dict[str, Any]:
    """解析 pingzhongdata JS 文本，返回规范化历史行。

    返回 ``rows`` 为元组列表：
    ``(nav_date, unit_nav, acc_nav, daily_return, per_10k_yield, seven_day_annual)``。
    """
    code = normalize_code(fund_code) or str(fund_code)
    if not isinstance(text, str) or not text.strip():
        return {"fund_code": code, "name": None, "nav_kind": "empty",
                "rows": [], "nav_rows": [], "yield_rows": []}
    name = _extract_name(text)
    nav_raw = _extract_json_var(text, "Data_netWorthTrend") or []
    nav_map: dict[str, dict[str, Any]] = {}
    for item in nav_raw:
        if not isinstance(item, Mapping):
            continue
        day = _ms_to_day(item.get("x"))
        nav = parse_number(item.get("y"))
        if day is None or nav is None or nav <= 0:
            continue
        ret = parse_number(item.get("equityReturn"))
        if ret is not None:
            ret = ret / 100.0
            if not math.isfinite(ret):
                ret = None
        nav_map[day] = {"unit_nav": nav, "acc_nav": None, "daily_return": ret}
    ac_raw = _extract_json_var(text, "Data_ACWorthTrend") or []
    for item in ac_raw:
        if isinstance(item, Sequence) and not isinstance(item, (str, bytes)) and len(item) >= 2:
            day = _ms_to_day(item[0])
            acc = parse_number(item[1])
            if day is None or acc is None or acc <= 0:
                continue
            if day in nav_map:
                nav_map[day]["acc_nav"] = acc
            else:
                nav_map[day] = {"unit_nav": None, "acc_nav": acc, "daily_return": None}
    nav_rows: list[tuple[Any, ...]] = []
    if nav_map:
        prev_nav: float | None = None
        for day in sorted(nav_map):
            rec = nav_map[day]
            unit = rec["unit_nav"]
            acc = rec["acc_nav"]
            ret = rec["daily_return"]
            if unit is None and acc is None:
                continue
            if ret is None and unit is not None and prev_nav and prev_nav > 0:
                ret = unit / prev_nav - 1.0
            nav_rows.append((day, unit, acc, ret, None, None))
            if unit is not None and unit > 0:
                prev_nav = unit
    inc_raw = _extract_json_var(text, "Data_millionCopiesIncome") or []
    seven_raw = _extract_json_var(text, "Data_sevenDaysYearIncome") or []
    yield_map: dict[str, dict[str, float | None]] = {}
    for item in inc_raw:
        if isinstance(item, Sequence) and not isinstance(item, (str, bytes)) and len(item) >= 2:
            day = _ms_to_day(item[0])
            val = parse_number(item[1])
            if day is not None and val is not None:
                yield_map.setdefault(day, {"per_10k": None, "seven": None})["per_10k"] = val
    for item in seven_raw:
        if isinstance(item, Sequence) and not isinstance(item, (str, bytes)) and len(item) >= 2:
            day = _ms_to_day(item[0])
            val = parse_number(item[1])
            if day is not None and val is not None:
                yield_map.setdefault(day, {"per_10k": None, "seven": None})["seven"] = val
    yield_rows: list[tuple[Any, ...]] = []
    for day in sorted(yield_map):
        inc = yield_map[day]["per_10k"]
        seven = yield_map[day]["seven"]
        if inc is None and seven is None:
            continue
        ret = inc / 10000.0 if inc is not None else None
        yield_rows.append((day, None, None, ret, inc, seven))
    if nav_rows:
        return {"fund_code": code, "name": name, "nav_kind": "net_value",
                "rows": nav_rows, "nav_rows": nav_rows, "yield_rows": []}
    if yield_rows:
        return {"fund_code": code, "name": name, "nav_kind": "money_yield",
                "rows": yield_rows, "nav_rows": [], "yield_rows": yield_rows}
    return {"fund_code": code, "name": name, "nav_kind": "empty",
            "rows": [], "nav_rows": [], "yield_rows": []}


class _RateLimiter:
    def __init__(self, rate_per_sec: float) -> None:
        self.interval = 1.0 / rate_per_sec if rate_per_sec and rate_per_sec > 0 else 0.0
        self.lock = threading.Lock()
        self.next_time = 0.0

    def wait(self) -> None:
        if self.interval <= 0:
            return
        with self.lock:
            now = time.monotonic()
            scheduled = max(now, self.next_time)
            self.next_time = scheduled + self.interval
        delay = scheduled - time.monotonic()
        if delay > 0:
            time.sleep(delay)


class _CooldownState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.cooldown_until = 0.0

    def wait(self) -> None:
        while True:
            with self.lock:
                delay = self.cooldown_until - time.monotonic()
            if delay <= 0:
                return
            time.sleep(min(delay, 1.0))

    def trigger(self, seconds: float) -> None:
        with self.lock:
            self.cooldown_until = max(self.cooldown_until, time.monotonic() + seconds)


def _make_session() -> Any:
    import requests

    sess = requests.Session()
    sess.headers.update(PZD_HEADERS)
    return sess


def _fetch_pzd_live(code: str, timeout: float = 20.0) -> tuple[str, str | None, str | None]:
    thread_local = threading.local()
    sess = getattr(thread_local, "session", None)
    if sess is None:
        sess = _make_session()
        thread_local.session = sess
    try:
        resp = sess.get(PZD_URL.format(code=code), timeout=timeout)
    except Exception as exc:
        return "failed", None, f"{type(exc).__name__}: {exc}"
    if resp.status_code == 200:
        return "ok", resp.text, None
    if resp.status_code in (429, 514, 503):
        return "rate_limited", None, f"http_{resp.status_code}"
    return "failed", None, f"http_{resp.status_code}"


def _list_codes(conn: sqlite3.Connection, scope: str = "universe") -> list[str]:
    if scope == "snapshot":
        row = conn.execute(
            "SELECT MAX(snapshot_date) FROM market_nav_snapshot"
        ).fetchone()
        if row and row[0]:
            rows = conn.execute(
                "SELECT fund_code FROM market_nav_snapshot WHERE snapshot_date=? ORDER BY fund_code",
                (row[0],),
            ).fetchall()
            if rows:
                return [r[0] for r in rows]
    rows = conn.execute("SELECT fund_code FROM market_universe ORDER BY fund_code").fetchall()
    return [r[0] for r in rows]


def _metadata_map(conn: sqlite3.Connection) -> dict[str, tuple[str | None, str | None]]:
    meta: dict[str, tuple[str | None, str | None]] = {}
    try:
        for r in conn.execute("SELECT fund_code, fund_name, fund_type FROM market_universe"):
            meta[r[0]] = (r[1], r[2])
    except sqlite3.Error:
        pass
    try:
        latest = conn.execute(
            "SELECT MAX(snapshot_date) FROM market_nav_snapshot"
        ).fetchone()
        if latest and latest[0]:
            for r in conn.execute(
                "SELECT fund_code, fund_name, fund_type FROM market_nav_snapshot WHERE snapshot_date=?",
                (latest[0],),
            ):
                name, ftype = meta.get(r[0], (None, None))
                meta[r[0]] = (r[1] or name, r[2] or ftype)
    except sqlite3.Error:
        pass
    return meta


def _fetch_one(
    code: str,
    *,
    fetch_fn: Callable[[str], Any] | None,
    state: _RateLimiter,
    cooldown: _CooldownState,
    timeout: float,
    max_retries: int = 3,
) -> dict[str, Any]:
    attempts = 0
    last_error = None
    while attempts < max_retries:
        attempts += 1
        cooldown.wait()
        state.wait()
        try:
            if fetch_fn is not None:
                raw = fetch_fn(code)
                if isinstance(raw, Mapping):
                    if "rows" in raw:
                        rows = list(raw.get("rows") or [])
                        nav_kind = raw.get("nav_kind") or ("net_value" if rows else "empty")
                        return {
                            "code": code, "status": "ok" if rows else "empty",
                            "name": raw.get("name"), "nav_kind": nav_kind,
                            "rows": rows, "error": None, "attempts": attempts,
                        }
                    raw_text = raw.get("text") if "text" in raw else None
                    status = raw.get("status", "ok")
                    if status == "rate_limited":
                        cooldown.trigger(2.0 * attempts)
                        last_error = "rate_limited"
                        continue
                    if status != "ok":
                        return {
                            "code": code, "status": "failed", "name": None,
                            "nav_kind": "empty", "rows": [],
                            "error": str(raw.get("error") or status), "attempts": attempts,
                        }
                else:
                    raw_text = raw
                if not isinstance(raw_text, str):
                    raise MarketAgentError("fetch_fn 返回类型非法")
                parsed = parse_pingzhongdata(raw_text, code)
                return {
                    "code": code,
                    "status": "ok" if parsed["rows"] else "empty",
                    "name": parsed["name"], "nav_kind": parsed["nav_kind"],
                    "rows": parsed["rows"], "error": None, "attempts": attempts,
                }
            status, text, err = _fetch_pzd_live(code, timeout=timeout)
            if status == "rate_limited":
                last_error = err or "rate_limited"
                cooldown.trigger(min(30.0, 10.0 * attempts))
                continue
            if status != "ok":
                return {"code": code, "status": "failed", "name": None,
                        "nav_kind": "empty", "rows": [], "error": err,
                        "attempts": attempts}
            parsed = parse_pingzhongdata(text or "", code)
            return {
                "code": code,
                "status": "ok" if parsed["rows"] else "empty",
                "name": parsed["name"], "nav_kind": parsed["nav_kind"],
                "rows": parsed["rows"], "error": None, "attempts": attempts,
            }
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            break
    return {"code": code, "status": "failed", "name": None, "nav_kind": "empty",
            "rows": [], "error": last_error or "failed", "attempts": attempts}


def _write_result_batch(
    conn: sqlite3.Connection,
    records: Sequence[Mapping[str, Any]],
    meta: Mapping[str, tuple[str | None, str | None]],
    *,
    ts: str,
    source: str,
) -> int:
    rows_written = 0
    for rec in records:
        code = rec["code"]
        status = rec["status"]
        rows = rec.get("rows") or []
        name = rec.get("name") or meta.get(code, (None, None))[0]
        ftype = meta.get(code, (None, None))[1]
        existing = conn.execute(
            "SELECT status, row_count, min_date, max_date FROM market_history_fund_status WHERE fund_code=?",
            (code,),
        ).fetchone()
        existing_status = existing[0] if existing else None
        if status == "ok" and rows:
            conn.execute("DELETE FROM market_fund_nav_history WHERE fund_code=?", (code,))
            conn.executemany(
                """
                INSERT INTO market_fund_nav_history (
                    fund_code, nav_date, unit_nav, acc_nav, daily_return,
                    per_10k_yield, seven_day_annual
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (code, r[0], r[1], r[2], r[3], r[4], r[5])
                    for r in rows
                ],
            )
            rows_written += len(rows)
            dates = [r[0] for r in rows if r[0]]
            min_date, max_date = (min(dates), max(dates)) if dates else (None, None)
            conn.execute(
                """
                INSERT INTO market_history_fund_status (
                    fund_code, fund_name, fund_type, status, nav_kind,
                    row_count, min_date, max_date, source, attempts, last_error, fetched_at
                ) VALUES (?, ?, ?, 'ok', ?, ?, ?, ?, ?, ?, NULL, ?)
                ON CONFLICT(fund_code) DO UPDATE SET
                    fund_name=COALESCE(excluded.fund_name, market_history_fund_status.fund_name),
                    fund_type=COALESCE(excluded.fund_type, market_history_fund_status.fund_type),
                    status='ok', nav_kind=excluded.nav_kind,
                    row_count=excluded.row_count, min_date=excluded.min_date,
                    max_date=excluded.max_date, source=excluded.source,
                    attempts=market_history_fund_status.attempts + 1,
                    last_error=NULL, fetched_at=excluded.fetched_at
                """,
                (
                    code, name, ftype, rec.get("nav_kind"), len(rows),
                    min_date, max_date, source, rec.get("attempts") or 1, ts,
                ),
            )
        elif status == "empty":
            # 空结果不覆盖已有良好历史，但记录状态
            if existing_status == "ok":
                conn.execute(
                    "UPDATE market_history_fund_status SET attempts=attempts+1, fetched_at=? WHERE fund_code=?",
                    (ts, code),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO market_history_fund_status (
                        fund_code, fund_name, fund_type, status, nav_kind,
                        row_count, min_date, max_date, source, attempts, last_error, fetched_at
                    ) VALUES (?, ?, ?, 'empty', 'empty', 0, NULL, NULL, ?, ?, NULL, ?)
                    ON CONFLICT(fund_code) DO UPDATE SET
                        fund_name=COALESCE(excluded.fund_name, market_history_fund_status.fund_name),
                        fund_type=COALESCE(excluded.fund_type, market_history_fund_status.fund_type),
                        status='empty', nav_kind='empty', row_count=0,
                        min_date=NULL, max_date=NULL, source=excluded.source,
                        attempts=market_history_fund_status.attempts + 1,
                        last_error=NULL, fetched_at=excluded.fetched_at
                    """,
                    (code, name, ftype, source, rec.get("attempts") or 1, ts),
                )
        else:
            err = str(rec.get("error") or "failed")[:300]
            if existing_status == "ok":
                conn.execute(
                    "UPDATE market_history_fund_status SET attempts=attempts+1, last_error=?, fetched_at=? WHERE fund_code=?",
                    (err, ts, code),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO market_history_fund_status (
                        fund_code, fund_name, fund_type, status, nav_kind,
                        row_count, min_date, max_date, source, attempts, last_error, fetched_at
                    ) VALUES (?, ?, ?, 'failed', 'empty', 0, NULL, NULL, ?, ?, ?, ?)
                    ON CONFLICT(fund_code) DO UPDATE SET
                        fund_name=COALESCE(excluded.fund_name, market_history_fund_status.fund_name),
                        fund_type=COALESCE(excluded.fund_type, market_history_fund_status.fund_type),
                        status='failed', nav_kind='empty', row_count=0,
                        min_date=NULL, max_date=NULL, source=excluded.source,
                        attempts=market_history_fund_status.attempts + 1,
                        last_error=excluded.last_error, fetched_at=excluded.fetched_at
                    """,
                    (code, name, ftype, source, rec.get("attempts") or 1, err, ts),
                )
    return rows_written


def ingest_fund_history(
    market_db_path: Path | str | None = None,
    *,
    formal_db_path: Path | str | None = None,
    codes: Sequence[str] | None = None,
    scope: str = "universe",
    limit: int | None = None,
    max_workers: int = 4,
    rate_per_sec: float = 10.0,
    timeout: float = 20.0,
    fetch_fn: Callable[[str], Any] | None = None,
    force: bool = False,
    retry_failed: bool = True,
    batch_commit: int = 40,
    stop_event: threading.Event | None = None,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
    print_progress: bool = True,
) -> dict[str, Any]:
    """全量抓取基金历史净值并落库（可断点续跑；测试可注入 fetch_fn 离线运行）。"""
    db_path = _resolve_path(market_db_path, default_market_db_path())
    _guard_market_write(db_path, formal_db_path)
    ensure_market_schema(db_path, formal_db_path=formal_db_path)
    conn = connect_market_db(db_path, read_only=False, formal_db_path=formal_db_path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    started_at = now_iso()
    t0 = time.monotonic()
    try:
        if codes is None:
            all_codes = _list_codes(conn, scope=scope)
        else:
            all_codes = [normalize_code(c) or str(c) for c in codes]
        meta = _metadata_map(conn)
        status_rows = conn.execute(
            "SELECT fund_code, status FROM market_history_fund_status"
        ).fetchall()
        status_map = {r[0]: r[1] for r in status_rows}
        pending: list[str] = []
        for c in all_codes:
            st = status_map.get(c)
            if not force and st in ("ok", "empty"):
                continue
            if not retry_failed and not force and st in ("failed", "rate_limited"):
                continue
            pending.append(c)
        if limit is not None:
            pending = pending[: max(0, int(limit))]
        total = len(pending)
        with conn:
            cur = conn.execute(
                """
                INSERT INTO market_history_ingest_runs (
                    run_mode, started_at, total_codes, status
                ) VALUES (?, ?, ?, 'running')
                """,
                ("full" if fetch_fn is None else "full_injected", started_at, total),
            )
            run_id = int(cur.lastrowid)
        if total == 0:
            with conn:
                conn.execute(
                    "UPDATE market_history_ingest_runs SET finished_at=?, status='completed' WHERE run_id=?",
                    (now_iso(), run_id),
                )
            return {
                "run_id": run_id, "total_codes": 0, "processed_codes": 0,
                "ok_codes": 0, "empty_codes": 0, "failed_codes": 0,
                "rows_written": 0, "elapsed_seconds": 0.0,
                "market_db_path": str(db_path), "status": "completed",
                "research_only": RESEARCH_ONLY, "is_formal_advice": IS_FORMAL_ADVICE,
            }
        limiter = _RateLimiter(rate_per_sec)
        cooldown = _CooldownState()
        processed = ok = empty = failed = 0
        rows_written = 0
        buffer: list[dict[str, Any]] = []
        last_log = time.monotonic()
        with ThreadPoolExecutor(max_workers=max(1, int(max_workers))) as executor:
            futures = {
                executor.submit(
                    _fetch_one, code, fetch_fn=fetch_fn, state=limiter,
                    cooldown=cooldown, timeout=timeout,
                ): code
                for code in pending
            }
            try:
                for fut in as_completed(futures):
                    if stop_event is not None and stop_event.is_set():
                        break
                    try:
                        rec = fut.result()
                    except Exception as exc:
                        code = futures[fut]
                        rec = {"code": code, "status": "failed", "name": None,
                               "nav_kind": "empty", "rows": [],
                               "error": f"{type(exc).__name__}: {exc}", "attempts": 1}
                    buffer.append(rec)
                    processed += 1
                    if rec["status"] == "ok":
                        ok += 1
                    elif rec["status"] == "empty":
                        empty += 1
                    else:
                        failed += 1
                    if len(buffer) >= batch_commit:
                        with conn:
                            rows_written += _write_result_batch(
                                conn, buffer, meta, ts=now_iso(), source="eastmoney.pingzhongdata"
                            )
                            conn.execute(
                                """
                                UPDATE market_history_ingest_runs SET
                                    processed_codes=?, ok_codes=?, empty_codes=?,
                                    failed_codes=?, rows_written=?
                                WHERE run_id=?
                                """,
                                (processed, ok, empty, failed, rows_written, run_id),
                            )
                        buffer.clear()
                    now = time.monotonic()
                    if now - last_log >= 5.0 or processed == total:
                        last_log = now
                        pct = processed / total * 100 if total else 0
                        msg = (
                            f"[ingest] {processed}/{total} ({pct:.1f}%) ok={ok} "
                            f"empty={empty} failed={failed} rows={rows_written:,} "
                            f"elapsed={now - t0:.0f}s rate={processed / max(now - t0, 0.1):.1f}/s"
                        )
                        if print_progress:
                            print(msg, flush=True)
                        if progress_callback is not None:
                            progress_callback({
                                "run_id": run_id, "processed": processed, "total": total,
                                "ok": ok, "empty": empty, "failed": failed,
                                "rows_written": rows_written,
                            })
            except KeyboardInterrupt:
                if stop_event is not None:
                    stop_event.set()
        if buffer:
            with conn:
                rows_written += _write_result_batch(
                    conn, buffer, meta, ts=now_iso(), source="eastmoney.pingzhongdata"
                )
                buffer.clear()
        final_status = "stopped" if (stop_event is not None and stop_event.is_set()) else (
            "completed_with_errors" if failed > 0 else "completed"
        )
        with conn:
            conn.execute(
                """
                UPDATE market_history_ingest_runs SET
                    finished_at=?, processed_codes=?, ok_codes=?, empty_codes=?,
                    failed_codes=?, rows_written=?, status=?
                WHERE run_id=?
                """,
                (now_iso(), processed, ok, empty, failed, rows_written, final_status, run_id),
            )
    finally:
        conn.close()
    return {
        "run_id": run_id,
        "total_codes": total,
        "processed_codes": processed,
        "ok_codes": ok,
        "empty_codes": empty,
        "failed_codes": failed,
        "rows_written": rows_written,
        "elapsed_seconds": round(time.monotonic() - t0, 2),
        "status": final_status,
        "market_db_path": str(db_path),
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
    }


def update_history_from_snapshot(
    market_db_path: Path | str | None = None,
    *,
    snapshot_date: str | None = None,
    formal_db_path: Path | str | None = None,
    now: str | None = None,
) -> dict[str, Any]:
    """把最新全市场快照（单位净值/累计净值/日增长率）追加进历史表（每日增量）。"""
    db_path = _resolve_path(market_db_path, default_market_db_path())
    _guard_market_write(db_path, formal_db_path)
    ensure_market_schema(db_path, formal_db_path=formal_db_path)
    ts = now or now_iso()
    conn = connect_market_db(db_path, read_only=False, formal_db_path=formal_db_path)
    conn.execute("PRAGMA journal_mode=WAL")
    try:
        if snapshot_date:
            snap_date = normalize_date(snapshot_date)
            exists = conn.execute(
                "SELECT 1 FROM market_universe_snapshots WHERE snapshot_date=?",
                (snap_date,),
            ).fetchone()
            if not exists:
                snap_date = None
        else:
            snap_date = None
        if not snap_date:
            row = conn.execute(
                "SELECT MAX(snapshot_date) FROM market_universe_snapshots"
            ).fetchone()
            snap_date = row[0] if row else None
        if not snap_date:
            raise MarketAgentError("市场库尚无全市场快照，请先运行 refresh-universe")
        snap_rows = conn.execute(
            """
            SELECT fund_code, fund_name, fund_type, unit_nav, acc_nav, daily_return
            FROM market_nav_snapshot
            WHERE snapshot_date=? AND unit_nav IS NOT NULL
            """,
            (snap_date,),
        ).fetchall()
        if not snap_rows:
            raise MarketAgentError(f"快照日 {snap_date} 无有效单位净值行")
        status_rows = conn.execute(
            "SELECT fund_code, status, row_count, min_date, max_date FROM market_history_fund_status"
        ).fetchall()
        existing = {r[0]: {"status": r[1], "row_count": r[2], "min_date": r[3], "max_date": r[4]}
                    for r in status_rows}
        history_rows = []
        new_status_rows = []
        update_status_args = []
        new_rows = 0
        for code, name, ftype, unit_nav, acc_nav, daily_return in snap_rows:
            history_rows.append((code, snap_date, unit_nav, acc_nav, daily_return, None, None))
            st = existing.get(code)
            if st is None:
                new_rows += 1
                new_status_rows.append((code, name, ftype, "partial", "net_value", 1, snap_date, snap_date, "snapshot_daily", 1, ts))
            else:
                prev_max = st["max_date"]
                is_new = prev_max is None or snap_date > prev_max
                if is_new:
                    new_rows += 1
                new_count = int(st["row_count"] or 0) + (1 if is_new else 0)
                new_min = st["min_date"] or snap_date
                new_max = snap_date if (prev_max is None or snap_date > prev_max) else prev_max
                keep_status = "ok" if st["status"] == "ok" else "partial"
                update_status_args.append((new_count, new_min, new_max, keep_status, ts, code))
        with conn:
            conn.executemany(
                """
                INSERT INTO market_fund_nav_history (
                    fund_code, nav_date, unit_nav, acc_nav, daily_return,
                    per_10k_yield, seven_day_annual
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(fund_code, nav_date) DO UPDATE SET
                    unit_nav=excluded.unit_nav,
                    acc_nav=COALESCE(excluded.acc_nav, market_fund_nav_history.acc_nav),
                    daily_return=COALESCE(excluded.daily_return, market_fund_nav_history.daily_return)
                """,
                history_rows,
            )
            if update_status_args:
                conn.executemany(
                    """
                    UPDATE market_history_fund_status SET
                        row_count=?, min_date=?, max_date=?, status=?, fetched_at=?
                    WHERE fund_code=?
                    """,
                    update_status_args,
                )
            if new_status_rows:
                conn.executemany(
                    """
                    INSERT INTO market_history_fund_status (
                        fund_code, fund_name, fund_type, status, nav_kind,
                        row_count, min_date, max_date, source, attempts, fetched_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(fund_code) DO NOTHING
                    """,
                    new_status_rows,
                )
    finally:
        conn.close()
    return {
        "snapshot_date": snap_date,
        "snapshot_rows": len(snap_rows),
        "new_rows": new_rows,
        "total_upserted": len(history_rows),
        "status_inserted": len(new_status_rows),
        "status_updated": len(update_status_args),
        "market_db_path": str(db_path),
        "updated_at": ts,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
    }
