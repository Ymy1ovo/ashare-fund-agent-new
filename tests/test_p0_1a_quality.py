from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.p0_1a.config import ConfigError, load_rule_config
from app.p0_1a.models import DailyBar, ParsedSourceData, Sample
from app.p0_1a.quality import evaluate_quality, resolve_latest_complete_trading_day

CST = timezone(timedelta(hours=8))
SAMPLE = Sample(code="510300", exchange="SSE", name="华泰柏瑞沪深300ETF", category="A股宽基")
CALENDAR = ["2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31"]
RUN_TIME = datetime(2026, 12, 31, 11, 0, 0, tzinfo=CST)


def _bar(
    trade_date: str,
    *,
    open_: str = "4.000",
    high: str = "4.100",
    low: str = "3.900",
    close: str = "4.050",
    volume: str = "1000000",
    amount: str = "4050000",
    tradestatus: str | None = "1",
) -> DailyBar:
    return DailyBar(
        trade_date=trade_date,
        open=Decimal(open_),
        high=Decimal(high),
        low=Decimal(low),
        close=Decimal(close),
        volume_shares=Decimal(volume),
        amount=Decimal(amount),
        tradestatus=tradestatus,
    )


def _parsed(
    source: str,
    rows: list[DailyBar],
    *,
    duplicate_dates: dict[str, int] | None = None,
    parse_errors: list[dict] | None = None,
    status: str = "OK",
    contract_error: str | None = None,
) -> ParsedSourceData:
    rows_by_date = {bar.trade_date: bar for bar in rows}
    dates = sorted(rows_by_date)
    return ParsedSourceData(
        source=source,
        code=SAMPLE.code,
        status=status,
        rows=rows_by_date,
        duplicate_dates=duplicate_dates or {},
        parse_errors=parse_errors or [],
        contract_error=contract_error,
        raw_row_count=len(rows),
        first_date=dates[0] if dates else None,
        last_date=dates[-1] if dates else None,
        content_sha256=f"sha-{source}-{len(rows)}" if rows_by_date else None,
        raw_sha256=f"raw-{source}",
    )


def _sina_bar(trade_date: str, **kwargs) -> DailyBar:
    params = {"tradestatus": None}
    params.update(kwargs)
    return _bar(trade_date, **params)


def _evaluate(
    bs_rows: list[DailyBar],
    sina_rows: list[DailyBar],
    *,
    cutoff: str = "2026-12-30",
    run_time: datetime = RUN_TIME,
    calendar: list[str] | None = None,
    bs_parsed: ParsedSourceData | None = None,
    sina_parsed: ParsedSourceData | None = None,
):
    config = load_rule_config()
    bs = bs_parsed or _parsed("baostock", bs_rows)
    sina = sina_parsed or _parsed("sina", sina_rows)
    return evaluate_quality(
        SAMPLE,
        bs,
        sina,
        calendar_dates=calendar or CALENDAR,
        cutoff=cutoff,
        run_time=run_time,
        thresholds=config.thresholds,
        close_time=config.cutoff.market_close_time,
    )


def _reasons(result, trade_date: str) -> set[str]:
    return {entry.reason_code for entry in result.quarantine_entries if entry.trade_date == trade_date}


def test_rule_config_versions_thresholds_and_scope_guard(tmp_path):
    config = load_rule_config()
    assert config.rule_version == "p0_1a_stage1_rules_v1"
    assert config.config_version == "p0_1a_stage1_config_v1.0.0"
    assert len(config.samples) == 12
    assert config.thresholds.as_dict() == {
        "price_abs_yuan": "0.001",
        "price_rel_pct": "0.05",
        "volume_abs_floor_shares": "100",
        "volume_rel_pct": "0.01",
        "amount_abs_floor_yuan": "1",
        "amount_rel_pct": "0.01",
    }
    assert config.sources["eastmoney_push2"]["enabled"] is False
    assert config.sources["tushare"]["enabled"] is False
    assert config.scope["collect_baostock_aux_adjusted"] is False
    assert 0.3 <= config.request.min_interval_seconds <= 0.5

    raw = json.loads(json.dumps(config.raw, ensure_ascii=False))
    raw["scope"]["samples"].append({"code": "159895", "exchange": "SZSE", "name": "退市样本", "category": "已终止"})
    bad = tmp_path / "bad_config.json"
    bad.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ConfigError):
        load_rule_config(bad)

    raw2 = json.loads(json.dumps(config.raw, ensure_ascii=False))
    raw2["sources"]["eastmoney_push2"]["enabled"] = True
    bad2 = tmp_path / "bad_config2.json"
    bad2.write_text(json.dumps(raw2, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ConfigError):
        load_rule_config(bad2)


def test_normal_dual_source_row_qualifies_and_preserves_both_sources():
    bs = _bar("2026-12-30", volume="1000000", amount="4050000")
    # trivial vendor rounding diff: 49 shares, 120 yuan on ~4M (both within allowed bounds)
    sina = _sina_bar("2026-12-30", volume="999951", amount="4050120")
    result = _evaluate([bs], [sina])
    assert result.summary["qualified_days"] == 1
    assert result.quarantine_entries == []
    row = result.qualified_rows[0]
    assert row["trade_date"] == "2026-12-30"
    assert row["baostock_close"] == "4.05"
    assert row["sina_close"] == "4.05"
    assert row["baostock_volume_shares"] == "1000000"
    assert row["sina_volume_shares"] == "999951"
    assert row["dual_source_validated"] is True
    assert row["canonical_policy"] == "dual_source_pair_preserved_no_implicit_selection"
    assert result.summary["common_dates"] == 1
    assert result.summary["quarantined_scope_dates"] == 0


def test_price_conflict_absolute_relative_and_within_tolerance():
    # day1: absolute 0.001 exactly -> conflict (>= threshold)
    # day2: absolute 0.0005 < 0.001 but rel ~0.0999% >= 0.05% -> conflict
    # day3: absolute 0.0002 on 4.0 (rel 0.005%) -> within tolerance, qualifies
    bs = [
        _bar("2026-12-28", open_="2.000", high="2.100", low="1.900", close="2.000"),
        _bar("2026-12-29", open_="0.500", high="0.510", low="0.490", close="0.500"),
        _bar("2026-12-30", open_="4.000", high="4.100", low="3.900", close="4.000"),
    ]
    sina = [
        _sina_bar("2026-12-28", open_="2.000", high="2.100", low="1.900", close="2.001"),
        _sina_bar("2026-12-29", open_="0.500", high="0.510", low="0.490", close="0.5005"),
        _sina_bar("2026-12-30", open_="4.000", high="4.100", low="3.900", close="4.0002"),
    ]
    result = _evaluate(bs, sina)
    assert [r["trade_date"] for r in result.qualified_rows] == ["2026-12-30"]
    assert _reasons(result, "2026-12-28") == {"PRICE_CONFLICT"}
    assert _reasons(result, "2026-12-29") == {"PRICE_CONFLICT"}
    conflict = next(e for e in result.quarantine_entries if e.trade_date == "2026-12-28")
    close_detail = conflict.detail["fields"]["close"]
    assert close_detail["baostock"] == "2"
    assert close_detail["sina"] == "2.001"
    assert close_detail["abs_diff"] == "0.001"
    assert result.summary["quarantined_scope_dates"] == 2


def test_volume_amount_conflict_and_zero_anomaly():
    # day1 volume conflict: diff 500 > max(100, 0.01% * 1,000,500 = 100.005)
    # day2 amount conflict: diff 200 > max(1, 0.01% * 1,000,200 = 100.002)
    # day3 zero volume/amount in Sina vs nonzero Baostock -> ZERO_*_ANOMALY
    # day4 within tolerance rounding -> qualifies
    bs = [
        _bar("2026-12-27", volume="1000000", amount="4000000"),
        _bar("2026-12-28", volume="1000000", amount="1000000"),
        _bar("2026-12-29", volume="1000000", amount="4000000"),
        _bar("2026-12-30", volume="1000000", amount="4000000000"),
    ]
    sina = [
        _sina_bar("2026-12-27", volume="1000500", amount="4000000"),
        _sina_bar("2026-12-28", volume="1000000", amount="1000200"),
        _sina_bar("2026-12-29", volume="0", amount="0"),
        _sina_bar("2026-12-30", volume="999951", amount="3999999880"),
    ]
    result = _evaluate(bs, sina, calendar=["2026-12-27", "2026-12-28", "2026-12-29", "2026-12-30"])
    assert [r["trade_date"] for r in result.qualified_rows] == ["2026-12-30"]
    assert "VOLUME_CONFLICT" in _reasons(result, "2026-12-27")
    assert "AMOUNT_CONFLICT" in _reasons(result, "2026-12-28")
    assert {"ZERO_VOLUME_ANOMALY", "ZERO_AMOUNT_ANOMALY"} <= _reasons(result, "2026-12-29")
    assert "ZERO_VOLUME_ANOMALY" in result.summary["quarantine_reason_counts"]
    assert "ZERO_AMOUNT_ANOMALY" in result.summary["quarantine_reason_counts"]


def test_date_missing_single_source_historical_start_and_no_forward_fill():
    # Historical start gap: Baostock starts 12-28, Sina starts 12-29.
    bs = [_bar("2026-12-28"), _bar("2026-12-29"), _bar("2026-12-30")]
    sina = [_sina_bar("2026-12-29"), _sina_bar("2026-12-30")]
    result = _evaluate(bs, sina)
    assert [r["trade_date"] for r in result.qualified_rows] == ["2026-12-29", "2026-12-30"]
    assert _reasons(result, "2026-12-28") == {"HISTORICAL_START_GAP"}
    assert result.summary["historical_start_gap"]["count"] == 1
    # Pre-Sina-start dates are historical_start_gap, not missing_trading_days_sina.
    assert result.summary["missing_trading_days_sina"]["dates"] == []
    assert result.summary["single_source_missing_in_sina"]["count"] == 0

    # Inside-window single-source missing day: Sina missing 12-29; no forward fill.
    sina2 = [_sina_bar("2026-12-28"), _sina_bar("2026-12-30")]
    result2 = _evaluate(bs, sina2)
    assert [r["trade_date"] for r in result2.qualified_rows] == ["2026-12-28", "2026-12-30"]
    assert _reasons(result2, "2026-12-29") == {"SINGLE_SOURCE_DATE_MISSING_IN_SINA"}
    assert result2.summary["missing_trading_days_sina"]["dates"] == ["2026-12-29"]
    assert all(r["trade_date"] != "2026-12-29" for r in result2.qualified_rows)

    # Missing in both sources on a calendar trading day -> isolated, no synthetic row.
    bs3 = [_bar("2026-12-28"), _bar("2026-12-30")]
    sina3 = [_sina_bar("2026-12-28"), _sina_bar("2026-12-30")]
    result3 = _evaluate(bs3, sina3)
    assert [r["trade_date"] for r in result3.qualified_rows] == ["2026-12-28", "2026-12-30"]
    assert _reasons(result3, "2026-12-29") == {"MISSING_TRADING_DAY_IN_BOTH_SOURCES"}
    assert result3.summary["missing_in_both_dates"]["count"] == 1
    assert len(result3.qualified_rows) == 2


def test_cutoff_resolver_and_intraday_or_future_rejection():
    cutoff, meta = resolve_latest_complete_trading_day(RUN_TIME, CALENDAR, close_time="15:00:00")
    assert cutoff == "2026-12-30"
    assert meta["today_is_trading_day"] is True
    assert meta["today_complete"] is False
    cutoff_after, meta_after = resolve_latest_complete_trading_day(
        datetime(2026, 12, 31, 15, 1, 0, tzinfo=CST), CALENDAR, close_time="15:00:00"
    )
    assert cutoff_after == "2026-12-31"
    assert meta_after["today_complete"] is True

    bs = [_bar("2026-12-30"), _bar("2026-12-31")]
    sina = [_sina_bar("2026-12-30"), _sina_bar("2026-12-31")]
    result = _evaluate(bs, sina)
    assert [r["trade_date"] for r in result.qualified_rows] == ["2026-12-30"]
    assert _reasons(result, "2026-12-31") == {"CUT_INTRADAY_OR_FUTURE_DATE"}
    assert result.summary["cutoff_violation_count"] == 1
    assert result.summary["scope_dates_baostock"] == 1

    # If cutoff day itself is not closed at run_time, reject cutoff-day rows too.
    result_before_close = _evaluate(bs, sina, cutoff="2026-12-31", run_time=RUN_TIME)
    assert [r["trade_date"] for r in result_before_close.qualified_rows] == ["2026-12-30"]
    assert _reasons(result_before_close, "2026-12-31") == {"CUT_INTRADAY_OR_FUTURE_DATE"}


def test_ohlc_structural_duplicate_and_parse_error_isolation():
    bs = [
        _bar("2026-12-27", open_="4.0", high="3.9", low="4.0", close="4.0"),  # relation invalid
        _bar("2026-12-28", open_="0", high="4.1", low="0", close="4.0"),  # nonpositive
        _bar("2026-12-29", volume="-1"),  # negative volume
        _bar("2026-12-30"),
    ]
    sino = [_sina_bar(d.trade_date) for d in bs]
    parsed_bs = _parsed(
        "baostock",
        bs,
        parse_errors=[{"row_index": 99, "trade_date": "2026-12-27", "error": "invalid_numeric:test"}],
        duplicate_dates={"2026-12-28": 2},
    )
    parsed_sina = _parsed("sina", sino)
    result = _evaluate([], [], bs_parsed=parsed_bs, sina_parsed=parsed_sina, calendar=CALENDAR + ["2026-12-27"])
    assert [r["trade_date"] for r in result.qualified_rows] == ["2026-12-30"]
    assert "OHLC_RELATION_INVALID" in _reasons(result, "2026-12-27")
    assert "INVALID_RAW_ROW" in _reasons(result, "2026-12-27")
    assert "PRICE_NONPOSITIVE" in _reasons(result, "2026-12-28")
    assert "DUPLICATE_DATE" in _reasons(result, "2026-12-28")
    assert "NEGATIVE_VOLUME_OR_AMOUNT" in _reasons(result, "2026-12-29")

    # Duplicate date in Sina alone is enough to quarantine that date.
    parsed_sina_dup = _parsed("sina", [_sina_bar("2026-12-30")], duplicate_dates={"2026-12-30": 2})
    result2 = _evaluate([], [], bs_parsed=_parsed("baostock", [_bar("2026-12-30")]), sina_parsed=parsed_sina_dup)
    assert result2.qualified_rows == []
    assert _reasons(result2, "2026-12-30") == {"DUPLICATE_DATE"}


def test_suspension_zero_volume_and_status_conflict_isolation():
    # day1: Baostock tradestatus=1 but zero volume -> status conflict; Sina zero too
    # day2: consistent suspension (tradestatus=0, zero volume/amount) both zero -> isolated
    # day3: tradestatus=0 but nonzero volume -> conflict
    # day4: tragestatus=0 zero volume, Sina missing -> isolation + single-source
    # day5: clean normal day -> qualifies
    bs = [
        _bar("2026-12-26", volume="0", amount="0", tradestatus="1"),
        _bar("2026-12-27", volume="0", amount="0", tradestatus="0"),
        _bar("2026-12-28", volume="1000000", amount="4050000", tradestatus="0"),
        _bar("2026-12-29", volume="0", amount="0", tradestatus="0"),
        _bar("2026-12-30"),
    ]
    sina = [
        _sina_bar("2026-12-26", volume="0", amount="0"),
        _sina_bar("2026-12-27", volume="0", amount="0"),
        _sina_bar("2026-12-28"),
        # 2026-12-29 intentionally absent in Sina
        _sina_bar("2026-12-30"),
    ]
    calendar = ["2026-12-26", "2026-12-27", "2026-12-28", "2026-12-29", "2026-12-30"]
    result = _evaluate(bs, sina, calendar=calendar)
    assert [r["trade_date"] for r in result.qualified_rows] == ["2026-12-30"]
    assert "SUSPENDED_STATUS_CONFLICT" in _reasons(result, "2026-12-26")
    assert "ZERO_VOLUME_BOTH_UNVERIFIED" in _reasons(result, "2026-12-26")
    assert "SUSPENDED_NO_TRADE_ISOLATED" in _reasons(result, "2026-12-27")
    assert "SUSPENDED_STATUS_CONFLICT" in _reasons(result, "2026-12-28")
    assert "SUSPENDED_NO_TRADE_ISOLATED" in _reasons(result, "2026-12-29")
    assert "SINGLE_SOURCE_DATE_MISSING_IN_SINA" in _reasons(result, "2026-12-29")


def test_quarantine_rows_never_enter_qualified_and_accounting_balances():
    bs = [
        _bar("2026-12-28"),
        _bar("2026-12-29", close="4.050"),
        _bar("2026-12-30", volume="0", amount="0", tradestatus="1"),
    ]
    sina = [
        _sina_bar("2026-12-28"),
        _sina_bar("2026-12-29", close="4.100"),  # conflict
        _sina_bar("2026-12-30", volume="0", amount="0"),
    ]
    result = _evaluate(bs, sina)
    assert [r["trade_date"] for r in result.qualified_rows] == ["2026-12-28"]
    qualified_dates = {r["trade_date"] for r in result.qualified_rows}
    quarantine_dates = {e.trade_date for e in result.quarantine_entries if e.trade_date}
    assert qualified_dates.isdisjoint(quarantine_dates)
    assert result.summary["qualified_days"] + result.summary["quarantined_scope_dates"] == result.summary["union_dates"]
    assert result.summary["quarantined_scope_dates"] == 2
