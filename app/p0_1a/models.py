"""Shared data models for P0-1A Stage 1 dry-run."""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

RULE_CUT = "CUT-01"
RULE_OHLC = "OHLC-01"
RULE_SUSP = "SUSP-01"
RULE_DATE = "DATE-01"
RULE_PRICE = "PRICE-01"
RULE_VOL = "VOL-01"
RULE_AMT = "AMT-01"


def decimal_str(value: Decimal | None) -> str | None:
    """Stable plain-decimal text (no scientific notation, no trailing zeros)."""
    if value is None:
        return None
    if value == 0:
        return "0"
    return format(value.normalize(), "f")


def json_safe(value: Any) -> Any:
    """Recursively convert Decimal/dataclass-like values for JSON output."""
    if isinstance(value, Decimal):
        return decimal_str(value)
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    return value


@dataclass(frozen=True)
class Sample:
    code: str
    exchange: str
    name: str
    category: str


@dataclass(frozen=True)
class Thresholds:
    price_abs_yuan: Decimal
    price_rel_pct: Decimal
    volume_abs_floor_shares: Decimal
    volume_rel_pct: Decimal
    amount_abs_floor_yuan: Decimal
    amount_rel_pct: Decimal

    def as_dict(self) -> dict[str, str]:
        return {
            "price_abs_yuan": decimal_str(self.price_abs_yuan),
            "price_rel_pct": decimal_str(self.price_rel_pct),
            "volume_abs_floor_shares": decimal_str(self.volume_abs_floor_shares),
            "volume_rel_pct": decimal_str(self.volume_rel_pct),
            "amount_abs_floor_yuan": decimal_str(self.amount_abs_floor_yuan),
            "amount_rel_pct": decimal_str(self.amount_rel_pct),
        }


@dataclass(frozen=True)
class DailyBar:
    trade_date: str
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume_shares: Decimal
    amount: Decimal
    tradestatus: str | None = None


@dataclass
class ParsedSourceData:
    source: str
    code: str
    status: str
    rows: dict[str, DailyBar] = field(default_factory=dict)
    duplicate_dates: dict[str, int] = field(default_factory=dict)
    parse_errors: list[dict[str, Any]] = field(default_factory=list)
    contract_error: str | None = None
    raw_row_count: int = 0
    first_date: str | None = None
    last_date: str | None = None
    content_sha256: str | None = None
    columns: list[str] = field(default_factory=list)
    raw_sha256: str | None = None


@dataclass
class FetchOutcome:
    batch_id: str
    source: str
    interface: str
    code: str
    exchange: str
    group: str
    params: dict[str, Any]
    started_at: str
    finished_at: str
    elapsed_s: float
    status: str
    rows: int
    columns: list[str] = field(default_factory=list)
    error: str | None = None
    raw_payload: dict[str, Any] | None = None
    raw_sha256: str | None = None
    raw_bytes: int = 0
    raw_path: str | None = None
    rate_limited: bool = False


@dataclass(frozen=True)
class QuarantineEntry:
    code: str
    exchange: str
    name: str
    trade_date: str
    rule_id: str
    reason_code: str
    detail: dict[str, Any] = field(default_factory=dict)

    def to_row(self) -> dict[str, str]:
        import json

        return {
            "code": self.code,
            "exchange": self.exchange,
            "name": self.name,
            "trade_date": self.trade_date,
            "rule_id": self.rule_id,
            "reason_code": self.reason_code,
            "detail_json": json.dumps(json_safe(self.detail), ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        }
