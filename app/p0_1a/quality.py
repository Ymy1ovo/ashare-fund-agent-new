"""Quality gate and dual-source reconciliation for P0-1A Stage 1.

Rules implemented with thresholds loaded from RuleConfig (never embedded):
- CUT-01: reject rows after latest complete trading day or incomplete cutoff day
- OHLC-01: positive prices, OHLC bounds, non-negative volume/amount, duplicate dates
- SUSP-01: zero-volume / trading-status contradictions and suspended days
- DATE-01: historical start gaps, single-source dates, missing trading days (no fill)
- PRICE-01 / VOL-01 / AMT-01: dual-source conflict gates

Only code-dates present in BOTH sources and with ZERO quality issues enter the
qualified dataset. Qualified rows keep both source value sets side by side; no
source is silently selected, no missing date is forward-filled, no zero is
imputed.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time as dt_time, timedelta, timezone
from decimal import Decimal
from typing import Any, Iterable

from app.p0_1a.models import (
    DailyBar,
    ParsedSourceData,
    QuarantineEntry,
    RULE_AMT,
    RULE_CUT,
    RULE_DATE,
    RULE_OHLC,
    RULE_PRICE,
    RULE_SUSP,
    RULE_VOL,
    Sample,
    Thresholds,
    decimal_str,
)

CST = timezone(timedelta(hours=8))


def ensure_aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=CST)


def parse_cutoff_close(cutoff: str, close_time: str = "15:00:00") -> datetime:
    day = date.fromisoformat(cutoff)
    hour, minute, second = (int(part) for part in close_time.split(":"))
    return datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=CST)


def resolve_latest_complete_trading_day(
    now: datetime,
    trading_dates: Iterable[str],
    close_time: str = "15:00:00",
) -> tuple[str | None, dict[str, Any]]:
    """Resolve latest completed trading day T.

    A trading day is complete only when now >= T 15:00 Asia/Shanghai. Running
    during a trading day before close therefore selects the previous complete
    trading day and never returns today's intraday bar as cutoff.
    """
    now_local = ensure_aware(now).astimezone(CST)
    dates = sorted({str(d) for d in trading_dates})
    today = now_local.date().isoformat()
    today_close = parse_cutoff_close(today, close_time)
    today_is_trading = today in dates
    today_complete = bool(today_is_trading and now_local >= today_close)
    eligible = [
        d for d in dates
        if d < today or (d == today and today_complete)
    ]
    cutoff = eligible[-1] if eligible else None
    metadata = {
        "now_local": now_local.isoformat(timespec="seconds"),
        "today": today,
        "close_time": close_time,
        "timezone": "Asia/Shanghai",
        "today_is_trading_day": today_is_trading,
        "today_complete": today_complete,
        "cutoff": cutoff,
        "resolution_rule": "latest trading day strictly before today, or today if today is trading day and now >= 15:00:00+08:00",
    }
    return cutoff, metadata


def _rel_pct(a: Decimal, b: Decimal) -> Decimal:
    denom = max(abs(a), abs(b))
    if denom == 0:
        return Decimal(0)
    return abs(a - b) / denom * Decimal(100)


def _bar_detail(bar: DailyBar) -> dict[str, Any]:
    return {
        "open": decimal_str(bar.open),
        "high": decimal_str(bar.high),
        "low": decimal_str(bar.low),
        "close": decimal_str(bar.close),
        "volume_shares": decimal_str(bar.volume_shares),
        "amount": decimal_str(bar.amount),
        "tradestatus": bar.tradestatus,
    }


def _structure_reasons(bar: DailyBar, source: str) -> list[tuple[str, str, dict[str, Any]]]:
    reasons: list[tuple[str, str, dict[str, Any]]] = []
    if bar.open <= 0 or bar.high <= 0 or bar.low <= 0 or bar.close <= 0:
        reasons.append((RULE_OHLC, "PRICE_NONPOSITIVE", {"source": source, "bar": _bar_detail(bar)}))
    if (
        bar.low > bar.high
        or bar.open < bar.low
        or bar.open > bar.high
        or bar.close < bar.low
        or bar.close > bar.high
    ):
        reasons.append((RULE_OHLC, "OHLC_RELATION_INVALID", {"source": source, "bar": _bar_detail(bar)}))
    if bar.volume_shares < 0 or bar.amount < 0:
        reasons.append((RULE_OHLC, "NEGATIVE_VOLUME_OR_AMOUNT", {"source": source, "bar": _bar_detail(bar)}))
    return reasons


class _IssueStore:
    def __init__(self, sample: Sample) -> None:
        self.sample = sample
        self._issues: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)

    def add(self, trade_date: str, rule_id: str, reason_code: str, detail: dict[str, Any]) -> None:
        self._issues[(trade_date, rule_id, reason_code)].append(detail)

    def reasons_for_date(self, trade_date: str) -> list[tuple[str, str]]:
        return [(rule, reason) for (td, rule, reason) in self._issues if td == trade_date]

    def entries(self) -> list[QuarantineEntry]:
        entries: list[QuarantineEntry] = []
        for (trade_date, rule_id, reason_code), details in sorted(self._issues.items()):
            detail: dict[str, Any] = details[0] if len(details) == 1 else {"occurrences": details}
            entries.append(
                QuarantineEntry(
                    code=self.sample.code,
                    exchange=self.sample.exchange,
                    name=self.sample.name,
                    trade_date=trade_date,
                    rule_id=rule_id,
                    reason_code=reason_code,
                    detail=detail,
                )
            )
        return entries


@dataclass
class EvaluationResult:
    code: str
    exchange: str
    name: str
    category: str
    qualified_rows: list[dict[str, Any]]
    quarantine_entries: list[QuarantineEntry]
    summary: dict[str, Any]


def _qualified_row(sample: Sample, trade_date: str, a: DailyBar, b: DailyBar) -> dict[str, Any]:
    price_abs = [abs(getattr(a, f) - getattr(b, f)) for f in ("open", "high", "low", "close")]
    price_rel = [_rel_pct(getattr(a, f), getattr(b, f)) for f in ("open", "high", "low", "close")]
    return {
        "code": sample.code,
        "exchange": sample.exchange,
        "name": sample.name,
        "category": sample.category,
        "trade_date": trade_date,
        "baostock_open": decimal_str(a.open),
        "baostock_high": decimal_str(a.high),
        "baostock_low": decimal_str(a.low),
        "baostock_close": decimal_str(a.close),
        "baostock_volume_shares": decimal_str(a.volume_shares),
        "baostock_amount": decimal_str(a.amount),
        "baostock_tradestatus": a.tradestatus,
        "sina_open": decimal_str(b.open),
        "sina_high": decimal_str(b.high),
        "sina_low": decimal_str(b.low),
        "sina_close": decimal_str(b.close),
        "sina_volume_shares": decimal_str(b.volume_shares),
        "sina_amount": decimal_str(b.amount),
        "price_max_abs_diff": decimal_str(max(price_abs)),
        "price_max_rel_pct": decimal_str(max(price_rel)),
        "volume_abs_diff": decimal_str(abs(a.volume_shares - b.volume_shares)),
        "amount_abs_diff": decimal_str(abs(a.amount - b.amount)),
        "dual_source_validated": True,
        "canonical_policy": "dual_source_pair_preserved_no_implicit_selection",
    }


def evaluate_quality(
    sample: Sample,
    baostock: ParsedSourceData,
    sina: ParsedSourceData,
    *,
    calendar_dates: Iterable[str],
    cutoff: str,
    run_time: datetime,
    thresholds: Thresholds,
    close_time: str = "15:00:00",
) -> EvaluationResult:
    now_local = ensure_aware(run_time).astimezone(CST)
    cutoff_close_dt = parse_cutoff_close(cutoff, close_time)
    calendar_all = sorted({str(d) for d in calendar_dates})
    calendar_scope = [d for d in calendar_all if d <= cutoff]
    calendar_set = set(calendar_all)

    issues = _IssueStore(sample)
    source_data = {"baostock": baostock, "sina": sina}
    dates_by_source: dict[str, set[str]] = {"baostock": set(), "sina": set()}
    cutoff_violations: dict[str, list[str]] = {"baostock": [], "sina": []}
    structurally_invalid: dict[str, set[str]] = {"baostock": set(), "sina": set()}

    # 1) Source-level parse errors, duplicate dates, contract/interface errors.
    for source, data in source_data.items():
        for err in data.parse_errors:
            trade_date = str(err.get("trade_date") or "")
            issues.add(trade_date, RULE_OHLC, "INVALID_RAW_ROW", {"source": source, **err})
        for trade_date, count in data.duplicate_dates.items():
            issues.add(trade_date, RULE_OHLC, "DUPLICATE_DATE", {"source": source, "occurrences": count})

    # 2) Per-source cutoff, structural and SUSP checks.
    for source, data in source_data.items():
        for trade_date in sorted(data.rows):
            bar = data.rows[trade_date]
            if trade_date > cutoff or (trade_date == cutoff and now_local < cutoff_close_dt):
                cutoff_violations[source].append(trade_date)
                issues.add(
                    trade_date,
                    RULE_CUT,
                    "CUT_INTRADAY_OR_FUTURE_DATE",
                    {
                        "source": source,
                        "trade_date": trade_date,
                        "cutoff": cutoff,
                        "run_time": now_local.isoformat(timespec="seconds"),
                        "cutoff_close_time": f"{cutoff} {close_time}+08:00",
                        "reason": "trade_date > cutoff" if trade_date > cutoff else "cutoff trading day not closed at run_time",
                    },
                )
                continue
            dates_by_source[source].add(trade_date)

            structural = _structure_reasons(bar, source)
            if structural:
                structurally_invalid[source].add(trade_date)
                for rule_id, reason_code, detail in structural:
                    issues.add(trade_date, rule_id, reason_code, detail)

            if source == "baostock":
                ts = bar.tradestatus
                if ts == "1":
                    if bar.volume_shares == 0:
                        issues.add(
                            trade_date,
                            RULE_SUSP,
                            "SUSPENDED_STATUS_CONFLICT",
                            {"source": source, "tradestatus": ts, "volume_shares": "0", "bar": _bar_detail(bar)},
                        )
                elif ts == "0":
                    if bar.volume_shares > 0 or bar.amount > 0:
                        issues.add(
                            trade_date,
                            RULE_SUSP,
                            "SUSPENDED_STATUS_CONFLICT",
                            {"source": source, "tradestatus": ts, "bar": _bar_detail(bar)},
                        )
                    else:
                        issues.add(
                            trade_date,
                            RULE_SUSP,
                            "SUSPENDED_NO_TRADE_ISOLATED",
                            {"source": source, "tradestatus": ts, "bar": _bar_detail(bar)},
                        )
                else:
                    issues.add(
                        trade_date,
                        RULE_SUSP,
                        "SUSPENDED_STATUS_UNVERIFIED",
                        {"source": source, "tradestatus": ts, "bar": _bar_detail(bar)},
                    )
                if bar.volume_shares == 0 and bar.amount > 0:
                    issues.add(trade_date, RULE_VOL, "ZERO_VOLUME_ANOMALY", {"source": source, "bar": _bar_detail(bar)})
                if bar.amount == 0 and bar.volume_shares > 0:
                    issues.add(trade_date, RULE_AMT, "ZERO_AMOUNT_ANOMALY", {"source": source, "bar": _bar_detail(bar)})
            else:
                if bar.volume_shares == 0:
                    if bar.amount == 0:
                        issues.add(
                            trade_date,
                            RULE_SUSP,
                            "ZERO_VOLUME_UNVERIFIED",
                            {"source": source, "note": "Sina has no tradestatus; zero volume/amount marked unverified", "bar": _bar_detail(bar)},
                        )
                    else:
                        issues.add(trade_date, RULE_VOL, "ZERO_VOLUME_ANOMALY", {"source": source, "bar": _bar_detail(bar)})
                if bar.amount == 0 and bar.volume_shares > 0:
                    issues.add(trade_date, RULE_AMT, "ZERO_AMOUNT_ANOMALY", {"source": source, "bar": _bar_detail(bar)})

    dates_a = dates_by_source["baostock"]
    dates_b = dates_by_source["sina"]
    common_dates = sorted(dates_a & dates_b)
    only_a = sorted(dates_a - dates_b)
    only_b = sorted(dates_b - dates_a)
    scope_union = sorted(dates_a | dates_b)
    first_a = min(dates_a) if dates_a else None
    first_b = min(dates_b) if dates_b else None

    # 3) DATE-01: historical start gaps vs single-source missing days; no fill.
    historical_start_gap: list[str] = []
    single_source_missing_in_sina: list[str] = []
    single_source_missing_in_baostock: list[str] = []
    for trade_date in only_a:
        bar = baostock.rows[trade_date]
        if first_b is not None and trade_date < first_b:
            historical_start_gap.append(trade_date)
            issues.add(
                trade_date,
                RULE_DATE,
                "HISTORICAL_START_GAP",
                {
                    "present_in": "baostock",
                    "missing_in": "sina",
                    "baostock_first_date": first_a,
                    "sina_first_date": first_b,
                    "bar": _bar_detail(bar),
                },
            )
        else:
            single_source_missing_in_sina.append(trade_date)
            issues.add(
                trade_date,
                RULE_DATE,
                "SINGLE_SOURCE_DATE_MISSING_IN_SINA",
                {"present_in": "baostock", "missing_in": "sina", "bar": _bar_detail(bar)},
            )
    for trade_date in only_b:
        bar = sina.rows[trade_date]
        if first_a is not None and trade_date < first_a:
            historical_start_gap.append(trade_date)
            issues.add(
                trade_date,
                RULE_DATE,
                "HISTORICAL_START_GAP",
                {
                    "present_in": "sina",
                    "missing_in": "baostock",
                    "baostock_first_date": first_a,
                    "sina_first_date": first_b,
                    "bar": _bar_detail(bar),
                },
            )
        else:
            single_source_missing_in_baostock.append(trade_date)
            issues.add(
                trade_date,
                RULE_DATE,
                "SINGLE_SOURCE_DATE_MISSING_IN_BAOSTOCK",
                {"present_in": "sina", "missing_in": "baostock", "bar": _bar_detail(bar)},
            )
    historical_start_gap.sort()

    # Missing trading days within each source's own observed coverage window.
    missing_trading_days_baostock: list[str] = []
    missing_trading_days_sina: list[str] = []
    if first_a is not None:
        missing_trading_days_baostock = [d for d in calendar_scope if d >= first_a and d not in dates_a]
    if first_b is not None:
        missing_trading_days_sina = [d for d in calendar_scope if d >= first_b and d not in dates_b]

    missing_in_both: list[str] = []
    if first_a is not None and first_b is not None:
        common_start = max(first_a, first_b)
        union_set = set(scope_union)
        rejected_cutoff_dates = set(cutoff_violations["baostock"]) | set(cutoff_violations["sina"])
        missing_in_both = [
            d for d in calendar_scope
            if d >= common_start and d not in union_set and d not in rejected_cutoff_dates
        ]
        for trade_date in missing_in_both:
            issues.add(
                trade_date,
                RULE_DATE,
                "MISSING_TRADING_DAY_IN_BOTH_SOURCES",
                {"calendar_date": trade_date, "coverage_start": common_start, "cutoff": cutoff},
            )

    # 4) Dual-source reconciliation on common dates.
    qualified_rows: list[dict[str, Any]] = []
    for trade_date in common_dates:
        a = baostock.rows[trade_date]
        b = sina.rows[trade_date]
        if trade_date not in structurally_invalid["baostock"] and trade_date not in structurally_invalid["sina"]:
            conflicting_fields: dict[str, dict[str, str]] = {}
            for field_name in ("open", "high", "low", "close"):
                av = getattr(a, field_name)
                bv = getattr(b, field_name)
                abs_diff = abs(av - bv)
                rel_pct = _rel_pct(av, bv)
                if abs_diff >= thresholds.price_abs_yuan or rel_pct >= thresholds.price_rel_pct:
                    conflicting_fields[field_name] = {
                        "baostock": decimal_str(av),
                        "sina": decimal_str(bv),
                        "abs_diff": decimal_str(abs_diff),
                        "rel_pct": decimal_str(rel_pct),
                    }
            if conflicting_fields:
                issues.add(
                    trade_date,
                    RULE_PRICE,
                    "PRICE_CONFLICT",
                    {"fields": conflicting_fields, "thresholds": thresholds.as_dict()},
                )

            va, vb = a.volume_shares, b.volume_shares
            if va == 0 and vb == 0:
                issues.add(trade_date, RULE_SUSP, "ZERO_VOLUME_BOTH_UNVERIFIED", {"baostock": "0", "sina": "0"})
            elif (va == 0) != (vb == 0):
                issues.add(
                    trade_date,
                    RULE_VOL,
                    "ZERO_VOLUME_ANOMALY",
                    {"baostock": decimal_str(va), "sina": decimal_str(vb)},
                )
            else:
                vdiff = abs(va - vb)
                vmax = max(va, vb)
                vthreshold = max(thresholds.volume_abs_floor_shares, thresholds.volume_rel_pct / Decimal(100) * vmax)
                if vdiff > vthreshold:
                    issues.add(
                        trade_date,
                        RULE_VOL,
                        "VOLUME_CONFLICT",
                        {
                            "baostock": decimal_str(va),
                            "sina": decimal_str(vb),
                            "abs_diff": decimal_str(vdiff),
                            "threshold": decimal_str(vthreshold),
                        },
                    )

            aa, ab = a.amount, b.amount
            if aa == 0 and ab == 0:
                issues.add(trade_date, RULE_SUSP, "ZERO_AMOUNT_BOTH_UNVERIFIED", {"baostock": "0", "sina": "0"})
            elif (aa == 0) != (ab == 0):
                issues.add(
                    trade_date,
                    RULE_AMT,
                    "ZERO_AMOUNT_ANOMALY",
                    {"baostock": decimal_str(aa), "sina": decimal_str(ab)},
                )
            else:
                adiff = abs(aa - ab)
                amax = max(aa, ab)
                athreshold = max(thresholds.amount_abs_floor_yuan, thresholds.amount_rel_pct / Decimal(100) * amax)
                if adiff > athreshold:
                    issues.add(
                        trade_date,
                        RULE_AMT,
                        "AMOUNT_CONFLICT",
                        {
                            "baostock": decimal_str(aa),
                            "sina": decimal_str(ab),
                            "abs_diff": decimal_str(adiff),
                            "threshold": decimal_str(athreshold),
                        },
                    )

        if not issues.reasons_for_date(trade_date):
            qualified_rows.append(_qualified_row(sample, trade_date, a, b))

    entries = issues.entries()
    reason_counts = Counter(entry.reason_code for entry in entries)
    reason_dates: dict[str, set[str]] = defaultdict(set)
    for entry in entries:
        if entry.trade_date:
            reason_dates[entry.reason_code].add(entry.trade_date)
    scope_union_set = set(scope_union)
    quarantined_scope_dates = sorted({entry.trade_date for entry in entries if entry.trade_date in scope_union_set})
    cutoff_violation_dates = sorted(set(cutoff_violations["baostock"]) | set(cutoff_violations["sina"]))
    non_calendar_dates = sorted(d for d in scope_union if calendar_set and d not in calendar_set)

    def _pct(numerator: int, denominator: int) -> float | None:
        if denominator == 0:
            return None
        return round(numerator / denominator * 100.0, 4)

    union_count = len(scope_union)
    common_count = len(common_dates)
    longer_count = max(len(dates_a), len(dates_b))
    summary: dict[str, Any] = {
        "code": sample.code,
        "exchange": sample.exchange,
        "name": sample.name,
        "category": sample.category,
        "baostock_status": baostock.status,
        "baostock_contract_error": baostock.contract_error,
        "sina_status": sina.status,
        "sina_contract_error": sina.contract_error,
        "baostock_raw_rows": baostock.raw_row_count,
        "sina_raw_rows": sina.raw_row_count,
        "baostock_parsed_rows": len(baostock.rows),
        "sina_parsed_rows": len(sina.rows),
        "baostock_first_date": baostock.first_date,
        "baostock_last_date": baostock.last_date,
        "sina_first_date": sina.first_date,
        "sina_last_date": sina.last_date,
        "baostock_parse_errors": len(baostock.parse_errors),
        "sina_parse_errors": len(sina.parse_errors),
        "baostock_duplicate_dates": dict(sorted(baostock.duplicate_dates.items())),
        "sina_duplicate_dates": dict(sorted(sina.duplicate_dates.items())),
        "baostock_raw_sha256": baostock.raw_sha256,
        "sina_raw_sha256": sina.raw_sha256,
        "baostock_content_sha256": baostock.content_sha256,
        "sina_content_sha256": sina.content_sha256,
        "baostock_cutoff_violation_dates": sorted(cutoff_violations["baostock"]),
        "sina_cutoff_violation_dates": sorted(cutoff_violations["sina"]),
        "scope_dates_baostock": len(dates_a),
        "scope_dates_sina": len(dates_b),
        "union_dates": union_count,
        "common_dates": common_count,
        "only_baostock_dates": len(only_a),
        "only_sina_dates": len(only_b),
        "common_coverage_over_union_pct": _pct(common_count, union_count),
        "common_coverage_over_longer_source_pct": _pct(common_count, longer_count),
        "common_coverage_over_baostock_pct": _pct(common_count, len(dates_a)),
        "common_coverage_over_sina_pct": _pct(common_count, len(dates_b)),
        "historical_start_gap": {
            "count": len(historical_start_gap),
            "dates": historical_start_gap,
            "baostock_first_date": first_a,
            "sina_first_date": first_b,
        },
        "single_source_missing_in_sina": {
            "count": len(single_source_missing_in_sina),
            "dates": single_source_missing_in_sina,
        },
        "single_source_missing_in_baostock": {
            "count": len(single_source_missing_in_baostock),
            "dates": single_source_missing_in_baostock,
        },
        "missing_trading_days_baostock": {
            "count": len(missing_trading_days_baostock),
            "dates": missing_trading_days_baostock,
        },
        "missing_trading_days_sina": {
            "count": len(missing_trading_days_sina),
            "dates": missing_trading_days_sina,
        },
        "missing_in_both_dates": {
            "count": len(missing_in_both),
            "dates": missing_in_both,
        },
        "non_calendar_scope_dates": non_calendar_dates,
        "qualified_days": len(qualified_rows),
        "qualified_rate_of_common_pct": _pct(len(qualified_rows), common_count),
        "quarantined_scope_dates": len(quarantined_scope_dates),
        "quarantine_entries": len(entries),
        "quarantine_reason_counts": dict(sorted(reason_counts.items())),
        "quarantine_reason_distinct_dates": {k: len(v) for k, v in sorted(reason_dates.items())},
        "cutoff_violation_dates": cutoff_violation_dates,
        "cutoff_violation_count": len(cutoff_violation_dates),
    }
    return EvaluationResult(
        code=sample.code,
        exchange=sample.exchange,
        name=sample.name,
        category=sample.category,
        qualified_rows=qualified_rows,
        quarantine_entries=entries,
        summary=summary,
    )
