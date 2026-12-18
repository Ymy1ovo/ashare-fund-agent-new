"""阶段 3B-9.19 组合/持仓/快照持久化与参数校验（只操作组合表，不写正式库隐含路径）。"""
from __future__ import annotations

import math
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from app.database.db import get_connection
from app.portfolio.migration import PortfolioSchemaMissingError, PORTFOLIO_TABLES

_CODE_RE = re.compile(r"^\d{6}$")
_CURRENCY_RE = re.compile(r"^[A-Za-z]{3}$")

_HOLDING_FIELDS = (
    "fund_code", "fund_name", "share_code", "shares", "market_value",
    "cost_amount", "cost_nav", "purchase_date", "redeem_fee_rate",
    "recorded_at",
)


class PortfolioValidationError(ValueError):
    """组合/持仓输入不合法（API 映射为 400/422）。"""


class PortfolioNotFoundError(LookupError):
    """组合或持仓不存在（API 映射为 404）。"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _path(db_path: Path | str | None) -> Path | None:
    if db_path is None or isinstance(db_path, Path):
        return db_path
    return Path(db_path)


def _has_portfolio_tables(conn: sqlite3.Connection) -> bool:
    existing = {
        r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    return all(t in existing for t in PORTFOLIO_TABLES)


@contextmanager
def _conn(db_path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    with get_connection(_path(db_path)) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        if not _has_portfolio_tables(conn):
            raise PortfolioSchemaMissingError(
                "组合表尚未初始化；请先在临时/副本数据库显式执行 "
                "python -m app.portfolio.migration_cli --apply --db <path>，"
                "不得自动迁移正式库")
        yield conn


def _require_string(value: Any, field: str, *, max_len: int = 200) -> str:
    if not isinstance(value, str) or not value.strip():
        raise PortfolioValidationError(f"{field} 必须是非空字符串")
    value = value.strip()
    if len(value) > max_len:
        raise PortfolioValidationError(f"{field} 长度超过 {max_len}")
    return value


def _validate_code(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _CODE_RE.fullmatch(value.strip()):
        raise PortfolioValidationError(f"{field} 必须是 6 位数字基金代码")
    return value.strip()


def _finite(value: Any, field: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PortfolioValidationError(f"{field} 必须是有限数值或 null")
    value = float(value)
    if not math.isfinite(value):
        raise PortfolioValidationError(f"{field} 必须是有限数值")
    return value


def _nonnegative(value: Any, field: str) -> float | None:
    value = _finite(value, field)
    if value is not None and value < 0:
        raise PortfolioValidationError(f"{field} 不能为负数")
    return value


def _positive(value: Any, field: str) -> float | None:
    value = _finite(value, field)
    if value is not None and value <= 0:
        raise PortfolioValidationError(f"{field} 必须大于 0")
    return value


def _validate_date(value: Any, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise PortfolioValidationError(f"{field} 必须是 YYYY-MM-DD 日期或 null")
    value = value.strip()
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise PortfolioValidationError(f"{field} 必须是 YYYY-MM-DD 日期") from exc
    if parsed.isoformat() != value:
        raise PortfolioValidationError(f"{field} 必须是 YYYY-MM-DD 日期")
    return value


def _validate_recorded_at(value: Any) -> str:
    if value is None:
        return _now()
    if not isinstance(value, str) or not value.strip():
        raise PortfolioValidationError("recorded_at 必须是 ISO 日期时间字符串")
    value = value.strip()
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise PortfolioValidationError("recorded_at 必须是 ISO 日期时间字符串") from exc
    return value


def _validate_fee_rate(value: Any) -> float | None:
    value = _finite(value, "redeem_fee_rate")
    if value is not None and not (0 <= value <= 1):
        raise PortfolioValidationError("redeem_fee_rate 必须在 0 到 1 之间（小数费率）")
    return value


def _resolve_fund(conn: sqlite3.Connection, fund_code: str,
                  share_code: str | None, fund_name: str | None) -> dict:
    """关联主数据；结构合法但主数据找不到时保留持仓并明确标记 unmatched。"""
    master = conn.execute(
        "SELECT fund_id, fund_code_primary, fund_name FROM fund_master "
        "WHERE fund_code_primary=?", (fund_code,)).fetchone()
    if master is None:
        return {
            "fund_id": None, "share_class_id": None, "fund_name": fund_name or fund_code,
            "match_status": "unmatched_fund_code",
            "match_reason": "fund_code 未匹配 fund_master",
        }
    fid = int(master["fund_id"])
    canonical_name = master["fund_name"] or fund_name or fund_code
    if share_code:
        sc = conn.execute(
            "SELECT share_class_id, share_class_code, fund_id, share_class_name "
            "FROM fund_share_classes WHERE share_class_code=?", (share_code,)).fetchone()
        if sc is None:
            return {
                "fund_id": fid, "share_class_id": None, "fund_name": canonical_name,
                "match_status": "unmatched_share_code",
                "match_reason": "share_code 未匹配 fund_share_classes",
            }
        if int(sc["fund_id"]) != fid:
            return {
                "fund_id": fid, "share_class_id": None, "fund_name": canonical_name,
                "match_status": "share_code_fund_mismatch",
                "match_reason": "share_code 属于另一 fund_id，拒绝关联",
            }
        return {
            "fund_id": fid, "share_class_id": int(sc["share_class_id"]),
            "fund_name": canonical_name, "match_status": "matched", "match_reason": None,
        }
    sc = conn.execute(
        "SELECT share_class_id FROM fund_share_classes WHERE fund_id=? "
        "ORDER BY CASE WHEN is_primary=1 THEN 0 ELSE 1 END, share_class_code LIMIT 1",
        (fid,)).fetchone()
    if sc is None:
        return {
            "fund_id": fid, "share_class_id": None, "fund_name": canonical_name,
            "match_status": "matched_fund_only", "match_reason": "基金匹配但无份额记录",
        }
    return {
        "fund_id": fid, "share_class_id": int(sc["share_class_id"]),
        "fund_name": canonical_name, "match_status": "matched",
        "match_reason": "未提供 share_code，关联默认/主份额用于历史分析",
    }


def _normalize_holding(conn: sqlite3.Connection, payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise PortfolioValidationError("holding 必须是对象")
    unknown = [k for k in payload if k not in _HOLDING_FIELDS]
    if unknown:
        raise PortfolioValidationError("holding 含未允许字段: " + ", ".join(unknown))
    if "fund_code" not in payload:
        raise PortfolioValidationError("fund_code 必填")
    fund_code = _validate_code(payload.get("fund_code"), "fund_code")
    share_code = payload.get("share_code")
    if share_code is not None:
        share_code = _validate_code(share_code, "share_code")
    fund_name_raw = payload.get("fund_name")
    if fund_name_raw is not None:
        fund_name_raw = _require_string(fund_name_raw, "fund_name")
    shares = _nonnegative(payload.get("shares"), "shares")
    market_value = _nonnegative(payload.get("market_value"), "market_value")
    if shares is None and market_value is None:
        raise PortfolioValidationError("shares 与 market_value 不能同时为 null")
    cost_amount = _nonnegative(payload.get("cost_amount"), "cost_amount")
    cost_nav = _positive(payload.get("cost_nav"), "cost_nav")
    purchase_date = _validate_date(payload.get("purchase_date"), "purchase_date")
    redeem_fee_rate = _validate_fee_rate(payload.get("redeem_fee_rate"))
    recorded_at = _validate_recorded_at(payload.get("recorded_at"))
    match = _resolve_fund(conn, fund_code, share_code, fund_name_raw)
    return {
        "fund_code": fund_code,
        "fund_name": match["fund_name"],
        "share_code": share_code,
        "shares": shares,
        "market_value": market_value,
        "cost_amount": cost_amount,
        "cost_nav": cost_nav,
        "purchase_date": purchase_date,
        "redeem_fee_rate": redeem_fee_rate,
        "recorded_at": recorded_at,
        "fund_id": match["fund_id"],
        "share_class_id": match["share_class_id"],
        "match_status": match["match_status"],
        "match_reason": match["match_reason"],
    }


def _require_portfolio(conn: sqlite3.Connection, portfolio_id: int) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM portfolio WHERE portfolio_id=?", (portfolio_id,)).fetchone()
    if row is None:
        raise PortfolioNotFoundError(f"portfolio {portfolio_id} 不存在")
    return row


def _holding_dict(row: sqlite3.Row) -> dict:
    return dict(row)


def create_portfolio(payload: dict, db_path: Path | str | None = None) -> dict:
    if not isinstance(payload, dict):
        raise PortfolioValidationError("portfolio 必须是对象")
    unknown = [k for k in payload if k not in ("portfolio_name", "currency")]
    if unknown:
        raise PortfolioValidationError("portfolio 含未允许字段: " + ", ".join(unknown))
    name = _require_string(payload.get("portfolio_name"), "portfolio_name", max_len=120)
    currency = str(payload.get("currency") or "CNY").strip().upper()
    if not _CURRENCY_RE.fullmatch(currency):
        raise PortfolioValidationError("currency 必须是 3 位字母代码，如 CNY")
    now = _now()
    with _conn(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO portfolio (portfolio_name, currency, created_at, updated_at) "
            "VALUES (?,?,?,?)", (name, currency, now, now))
        pid = int(cur.lastrowid)
    return get_portfolio(pid, db_path=db_path)


def list_portfolios(db_path: Path | str | None = None) -> list[dict]:
    with _conn(db_path) as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM portfolio ORDER BY portfolio_id").fetchall()]


def get_portfolio(portfolio_id: int, db_path: Path | str | None = None, *,
                  include_holdings: bool = True) -> dict:
    with _conn(db_path) as conn:
        row = _require_portfolio(conn, portfolio_id)
        out = dict(row)
        if include_holdings:
            out["holdings"] = [dict(r) for r in conn.execute(
                "SELECT * FROM portfolio_holding WHERE portfolio_id=? "
                "ORDER BY holding_id", (portfolio_id,)).fetchall()]
        else:
            out["holding_count"] = int(conn.execute(
                "SELECT COUNT(*) FROM portfolio_holding WHERE portfolio_id=?",
                (portfolio_id,)).fetchone()[0])
        return out


def update_portfolio(portfolio_id: int, payload: dict,
                     db_path: Path | str | None = None) -> dict:
    if not isinstance(payload, dict) or not payload:
        raise PortfolioValidationError("更新组合至少需要一个字段")
    unknown = [k for k in payload if k not in ("portfolio_name", "currency")]
    if unknown:
        raise PortfolioValidationError("portfolio 含未允许字段: " + ", ".join(unknown))
    with _conn(db_path) as conn:
        _require_portfolio(conn, portfolio_id)
        sets, params = [], []
        if "portfolio_name" in payload:
            sets.append("portfolio_name=?")
            params.append(_require_string(payload["portfolio_name"], "portfolio_name", max_len=120))
        if "currency" in payload:
            cur = str(payload["currency"] or "").strip().upper()
            if not _CURRENCY_RE.fullmatch(cur):
                raise PortfolioValidationError("currency 必须是 3 位字母代码，如 CNY")
            sets.append("currency=?")
            params.append(cur)
        sets.append("updated_at=?")
        params.append(_now())
        params.append(portfolio_id)
        conn.execute(f"UPDATE portfolio SET {', '.join(sets)} WHERE portfolio_id=?",
                     params)
    return get_portfolio(portfolio_id, db_path=db_path)


def delete_portfolio(portfolio_id: int, db_path: Path | str | None = None) -> dict:
    with _conn(db_path) as conn:
        _require_portfolio(conn, portfolio_id)
        # 显式级联删除，兼容未开启 foreign_keys 的连接。
        conn.execute(
            "DELETE FROM portfolio_snapshot_holding WHERE snapshot_id IN "
            "(SELECT snapshot_id FROM portfolio_snapshot WHERE portfolio_id=?)",
            (portfolio_id,))
        conn.execute("DELETE FROM portfolio_snapshot WHERE portfolio_id=?", (portfolio_id,))
        conn.execute("DELETE FROM portfolio_holding WHERE portfolio_id=?", (portfolio_id,))
        conn.execute("DELETE FROM portfolio WHERE portfolio_id=?", (portfolio_id,))
    return {"deleted": True, "portfolio_id": portfolio_id}


def list_holdings(portfolio_id: int, db_path: Path | str | None = None) -> list[dict]:
    with _conn(db_path) as conn:
        _require_portfolio(conn, portfolio_id)
        return [dict(r) for r in conn.execute(
            "SELECT * FROM portfolio_holding WHERE portfolio_id=? "
            "ORDER BY holding_id", (portfolio_id,)).fetchall()]


def get_holding(portfolio_id: int, holding_id: int,
                db_path: Path | str | None = None) -> dict:
    with _conn(db_path) as conn:
        _require_portfolio(conn, portfolio_id)
        row = conn.execute(
            "SELECT * FROM portfolio_holding WHERE portfolio_id=? AND holding_id=?",
            (portfolio_id, holding_id)).fetchone()
        if row is None:
            raise PortfolioNotFoundError(f"holding {holding_id} 不存在")
        return dict(row)


def _insert_holding(conn: sqlite3.Connection, portfolio_id: int,
                    payload: dict) -> int:
    h = _normalize_holding(conn, payload)
    cur = conn.execute(
        "INSERT INTO portfolio_holding (portfolio_id, fund_code, fund_name, share_code, "
        "shares, market_value, cost_amount, cost_nav, purchase_date, redeem_fee_rate, "
        "recorded_at, fund_id, share_class_id, match_status, match_reason) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (portfolio_id, h["fund_code"], h["fund_name"], h["share_code"],
         h["shares"], h["market_value"], h["cost_amount"], h["cost_nav"],
         h["purchase_date"], h["redeem_fee_rate"], h["recorded_at"],
         h["fund_id"], h["share_class_id"], h["match_status"], h["match_reason"]))
    return int(cur.lastrowid)


def add_holding(portfolio_id: int, payload: dict,
                db_path: Path | str | None = None) -> dict:
    with _conn(db_path) as conn:
        _require_portfolio(conn, portfolio_id)
        hid = _insert_holding(conn, portfolio_id, payload)
        conn.execute("UPDATE portfolio SET updated_at=? WHERE portfolio_id=?",
                     (_now(), portfolio_id))
    return get_holding(portfolio_id, hid, db_path=db_path)


def update_holding(portfolio_id: int, holding_id: int, payload: dict,
                   db_path: Path | str | None = None) -> dict:
    if not isinstance(payload, dict) or not payload:
        raise PortfolioValidationError("更新持仓至少需要一个字段")
    unknown = [k for k in payload if k not in _HOLDING_FIELDS]
    if unknown:
        raise PortfolioValidationError("holding 含未允许字段: " + ", ".join(unknown))
    with _conn(db_path) as conn:
        _require_portfolio(conn, portfolio_id)
        old_row = conn.execute(
            "SELECT * FROM portfolio_holding WHERE portfolio_id=? AND holding_id=?",
            (portfolio_id, holding_id)).fetchone()
        if old_row is None:
            raise PortfolioNotFoundError(f"holding {holding_id} 不存在")
        merged = {k: old_row[k] for k in _HOLDING_FIELDS}
        merged.update(payload)
        h = _normalize_holding(conn, merged)
        conn.execute(
            "UPDATE portfolio_holding SET fund_code=?, fund_name=?, share_code=?, "
            "shares=?, market_value=?, cost_amount=?, cost_nav=?, purchase_date=?, "
            "redeem_fee_rate=?, recorded_at=?, fund_id=?, share_class_id=?, "
            "match_status=?, match_reason=? WHERE portfolio_id=? AND holding_id=?",
            (h["fund_code"], h["fund_name"], h["share_code"], h["shares"],
             h["market_value"], h["cost_amount"], h["cost_nav"], h["purchase_date"],
             h["redeem_fee_rate"], h["recorded_at"], h["fund_id"],
             h["share_class_id"], h["match_status"], h["match_reason"],
             portfolio_id, holding_id))
        conn.execute("UPDATE portfolio SET updated_at=? WHERE portfolio_id=?",
                     (_now(), portfolio_id))
    return get_holding(portfolio_id, holding_id, db_path=db_path)


def delete_holding(portfolio_id: int, holding_id: int,
                   db_path: Path | str | None = None) -> dict:
    with _conn(db_path) as conn:
        _require_portfolio(conn, portfolio_id)
        cur = conn.execute(
            "DELETE FROM portfolio_holding WHERE portfolio_id=? AND holding_id=?",
            (portfolio_id, holding_id))
        if cur.rowcount == 0:
            raise PortfolioNotFoundError(f"holding {holding_id} 不存在")
        conn.execute("UPDATE portfolio SET updated_at=? WHERE portfolio_id=?",
                     (_now(), portfolio_id))
    return {"deleted": True, "portfolio_id": portfolio_id, "holding_id": holding_id}


def import_holdings(portfolio_id: int, holdings: list[dict],
                    db_path: Path | str | None = None) -> dict:
    if not isinstance(holdings, list) or not holdings:
        raise PortfolioValidationError("holdings 必须是非空数组")
    with _conn(db_path) as conn:
        _require_portfolio(conn, portfolio_id)
        # 先全量校验，再一次性写入，避免批量导入只成功一半。
        normalized = []
        for i, item in enumerate(holdings):
            if not isinstance(item, dict):
                raise PortfolioValidationError(f"holdings[{i}] 必须是对象")
            normalized.append(_normalize_holding(conn, item))
        ids = []
        for i, h in enumerate(normalized):
            payload = {k: h[k] for k in _HOLDING_FIELDS}
            # 这里已含原始校验后的值；解析字段直接沿用 h，避免二次匹配漂移。
            cur = conn.execute(
                "INSERT INTO portfolio_holding (portfolio_id, fund_code, fund_name, "
                "share_code, shares, market_value, cost_amount, cost_nav, purchase_date, "
                "redeem_fee_rate, recorded_at, fund_id, share_class_id, match_status, "
                "match_reason) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (portfolio_id, h["fund_code"], h["fund_name"], h["share_code"],
                 h["shares"], h["market_value"], h["cost_amount"], h["cost_nav"],
                 h["purchase_date"], h["redeem_fee_rate"], h["recorded_at"],
                 h["fund_id"], h["share_class_id"], h["match_status"],
                 h["match_reason"]))
            ids.append(int(cur.lastrowid))
        conn.execute("UPDATE portfolio SET updated_at=? WHERE portfolio_id=?",
                     (_now(), portfolio_id))
    return {"imported_count": len(ids), "holding_ids": ids,
            "holdings": [get_holding(portfolio_id, hid, db_path=db_path) for hid in ids]}


def create_snapshot(portfolio_id: int, payload: dict | None = None,
                    db_path: Path | str | None = None) -> dict:
    payload = payload or {}
    if not isinstance(payload, dict):
        raise PortfolioValidationError("snapshot 必须是对象")
    unknown = [k for k in payload if k not in ("snapshot_date", "note")]
    if unknown:
        raise PortfolioValidationError("snapshot 含未允许字段: " + ", ".join(unknown))
    snap_date = payload.get("snapshot_date") or date.today().isoformat()
    snap_date = _validate_date(snap_date, "snapshot_date")
    note = payload.get("note")
    if note is not None:
        note = _require_string(note, "note", max_len=500)
    with _conn(db_path) as conn:
        _require_portfolio(conn, portfolio_id)
        now = _now()
        cur = conn.execute(
            "INSERT INTO portfolio_snapshot (portfolio_id, snapshot_date, note, created_at) "
            "VALUES (?,?,?,?)", (portfolio_id, snap_date, note, now))
        sid = int(cur.lastrowid)
        rows = conn.execute(
            "SELECT * FROM portfolio_holding WHERE portfolio_id=? ORDER BY holding_id",
            (portfolio_id,)).fetchall()
        for r in rows:
            conn.execute(
                "INSERT INTO portfolio_snapshot_holding (snapshot_id, original_holding_id, "
                "fund_code, fund_name, share_code, shares, market_value, cost_amount, "
                "cost_nav, purchase_date, redeem_fee_rate, recorded_at, fund_id, "
                "share_class_id, match_status, match_reason) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (sid, r["holding_id"], r["fund_code"], r["fund_name"], r["share_code"],
                 r["shares"], r["market_value"], r["cost_amount"], r["cost_nav"],
                 r["purchase_date"], r["redeem_fee_rate"], r["recorded_at"],
                 r["fund_id"], r["share_class_id"], r["match_status"], r["match_reason"]))
    return get_snapshot(sid, db_path=db_path)


def list_snapshots(portfolio_id: int,
                   db_path: Path | str | None = None) -> list[dict]:
    with _conn(db_path) as conn:
        _require_portfolio(conn, portfolio_id)
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM portfolio_snapshot WHERE portfolio_id=? "
            "ORDER BY snapshot_date, snapshot_id", (portfolio_id,)).fetchall()]
        for r in rows:
            r["holding_count"] = int(conn.execute(
                "SELECT COUNT(*) FROM portfolio_snapshot_holding WHERE snapshot_id=?",
                (r["snapshot_id"],)).fetchone()[0])
        return rows


def get_snapshot(snapshot_id: int, db_path: Path | str | None = None) -> dict:
    with _conn(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM portfolio_snapshot WHERE snapshot_id=?",
            (snapshot_id,)).fetchone()
        if row is None:
            raise PortfolioNotFoundError(f"snapshot {snapshot_id} 不存在")
        out = dict(row)
        out["holdings"] = [dict(r) for r in conn.execute(
            "SELECT * FROM portfolio_snapshot_holding WHERE snapshot_id=? "
            "ORDER BY snapshot_holding_id", (snapshot_id,)).fetchall()]
        return out
