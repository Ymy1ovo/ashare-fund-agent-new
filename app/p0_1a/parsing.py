"""Parsing and normalization of raw source payloads (P0-1A Stage 1).

Raw payloads are preserved verbatim (as strings/lists) by collectors; this
module converts them into normalized Decimal bars and records parse errors and
duplicate dates instead of silently repairing data.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from app.p0_1a.models import DailyBar, FetchOutcome, ParsedSourceData, decimal_str

BAOSTOCK_REQUIRED_COLUMNS = ("date", "open", "high", "low", "close", "volume", "amount", "tradestatus")
SINA_REQUIRED_COLUMNS = ("date", "open", "high", "low", "close", "volume", "amount")


def required_columns_for(source: str) -> tuple[str, ...]:
    if source == "baostock":
        return BAOSTOCK_REQUIRED_COLUMNS
    if source == "sina":
        return SINA_REQUIRED_COLUMNS
    raise ValueError(f"未知来源: {source}")


def normalize_trade_date(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    if not text or text.lower() in {"nan", "none", "null", "nat"}:
        return None
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        try:
            return date.fromisoformat(text[:10]).isoformat()
        except ValueError:
            return None
    return None


def _parse_decimal(value: Any, field: str) -> Decimal:
    if value is None:
        raise ValueError(f"{field} 为空")
    if isinstance(value, Decimal):
        parsed = value
    else:
        text = str(value).strip()
        if not text or text.lower() in {"nan", "none", "null", "nat"}:
            raise ValueError(f"{field} 为空")
        try:
            parsed = Decimal(text)
        except InvalidOperation as exc:
            raise ValueError(f"{field} 不是合法数字: {value!r}") from exc
    if not parsed.is_finite():
        raise ValueError(f"{field} 不是有限数字: {value!r}")
    return parsed


def canonical_content_sha256(source: str, code: str, rows_by_date: dict[str, DailyBar]) -> str:
    items = []
    for trade_date in sorted(rows_by_date):
        bar = rows_by_date[trade_date]
        items.append(
            {
                "date": trade_date,
                "open": decimal_str(bar.open),
                "high": decimal_str(bar.high),
                "low": decimal_str(bar.low),
                "close": decimal_str(bar.close),
                "volume_shares": decimal_str(bar.volume_shares),
                "amount": decimal_str(bar.amount),
                "tradestatus": bar.tradestatus,
            }
        )
    payload = {"source": source, "code": code, "rows": items}
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _parse_payload(outcome: FetchOutcome) -> ParsedSourceData:
    source = outcome.source
    data = ParsedSourceData(
        source=source,
        code=outcome.code,
        status=outcome.status,
        raw_sha256=outcome.raw_sha256,
        columns=list(outcome.columns),
    )
    if outcome.status not in {"OK", "EMPTY"}:
        if outcome.status == "CONTRACT_ERROR":
            data.contract_error = outcome.error or "contract_error"
        return data

    payload = outcome.raw_payload or {}
    columns = [str(c) for c in (payload.get("columns") or payload.get("fields") or [])]
    rows = payload.get("rows") or []
    data.columns = columns
    data.raw_row_count = len(rows)

    if outcome.status == "EMPTY" or len(rows) == 0:
        if outcome.status == "EMPTY":
            data.status = "EMPTY"
            return data

    required = required_columns_for(source)
    missing = [c for c in required if c not in columns]
    if missing:
        data.status = "CONTRACT_ERROR"
        data.contract_error = "缺少必需列: " + ",".join(missing)
        return data

    index = {col: idx for idx, col in enumerate(columns)}
    rows_by_date: dict[str, DailyBar] = {}
    duplicate_counts: dict[str, int] = {}
    parse_errors: list[dict[str, Any]] = []

    for row_index, row in enumerate(rows):
        if not isinstance(row, (list, tuple)) or len(row) < len(columns):
            parse_errors.append(
                {
                    "row_index": row_index,
                    "trade_date": None,
                    "error": "row_length_mismatch",
                    "raw_row": list(row) if isinstance(row, (list, tuple)) else row,
                }
            )
            continue
        trade_date = normalize_trade_date(row[index["date"]])
        if trade_date is None:
            parse_errors.append(
                {
                    "row_index": row_index,
                    "trade_date": None,
                    "error": "invalid_date",
                    "raw_date": row[index["date"]],
                }
            )
            continue
        try:
            open_p = _parse_decimal(row[index["open"]], "open")
            high_p = _parse_decimal(row[index["high"]], "high")
            low_p = _parse_decimal(row[index["low"]], "low")
            close_p = _parse_decimal(row[index["close"]], "close")
            volume_p = _parse_decimal(row[index["volume"]], "volume")
            amount_p = _parse_decimal(row[index["amount"]], "amount")
        except ValueError as exc:
            parse_errors.append(
                {
                    "row_index": row_index,
                    "trade_date": trade_date,
                    "error": f"invalid_numeric:{exc}",
                }
            )
            continue

        tradestatus: str | None = None
        if "tradestatus" in index:
            ts_raw = row[index["tradestatus"]]
            if ts_raw is not None:
                ts_text = str(ts_raw).strip()
                if ts_text and ts_text.lower() not in {"nan", "none", "null"}:
                    tradestatus = ts_text

        bar = DailyBar(
            trade_date=trade_date,
            open=open_p,
            high=high_p,
            low=low_p,
            close=close_p,
            volume_shares=volume_p,
            amount=amount_p,
            tradestatus=tradestatus,
        )
        if trade_date in rows_by_date:
            duplicate_counts[trade_date] = duplicate_counts.get(trade_date, 1) + 1
        else:
            rows_by_date[trade_date] = bar

    data.rows = rows_by_date
    data.duplicate_dates = duplicate_counts
    data.parse_errors = parse_errors
    dates = sorted(rows_by_date)
    data.first_date = dates[0] if dates else None
    data.last_date = dates[-1] if dates else None
    if not rows_by_date and parse_errors:
        data.status = "PARSE_ERROR"
    elif not rows_by_date:
        data.status = "EMPTY"
    else:
        data.status = "OK"
    if rows_by_date:
        data.content_sha256 = canonical_content_sha256(source, outcome.code, rows_by_date)
    return data


def parse_outcome(outcome: FetchOutcome) -> ParsedSourceData:
    if outcome.source == "baostock":
        return _parse_payload(outcome)
    if outcome.source == "sina":
        return _parse_payload(outcome)
    raise ValueError(f"未知来源: {outcome.source}")
