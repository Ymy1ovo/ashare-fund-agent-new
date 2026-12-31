from __future__ import annotations

import csv
import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from app.p0_1a.collectors import SerialRateLimiter
from app.p0_1a.config import load_rule_config
from app.p0_1a.pipeline import run_dry_run

CST = timezone(timedelta(hours=8))
NOW = datetime(2026, 12, 31, 11, 0, 0, tzinfo=CST)
FIELDS = ["date", "code", "open", "high", "low", "close", "preclose", "volume", "amount", "adjustflag", "tradestatus"]


class FakeClock:
    def __init__(self) -> None:
        self.t = 0.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(float(seconds))
        self.t += float(seconds)


class FakeBaostockResult:
    def __init__(self, fields: list[str], rows: list[list[str]]) -> None:
        self.fields = fields
        self._rows = rows
        self.error_code = "0"
        self.error_msg = "success"
        self._idx = 0

    def next(self) -> bool:
        if self._idx < len(self._rows):
            self._idx += 1
            return True
        return False

    def get_row_data(self) -> list[str]:
        return self._rows[self._idx - 1]


class FakeBaostockAPI:
    def __init__(self, by_code: dict) -> None:
        self.by_code = by_code
        self.calls: list[dict] = []
        self.login_calls = 0
        self.logout_calls = 0

    def login(self):
        self.login_calls += 1
        return SimpleNamespace(error_code="0", error_msg="success")

    def logout(self):
        self.logout_calls += 1
        return SimpleNamespace(error_code="0", error_msg="success")

    def query_history_k_data_plus(self, **params):
        self.calls.append(dict(params))
        item = self.by_code.get(params["code"])
        if isinstance(item, Exception):
            raise item
        if callable(item):
            item = item(params)
        if isinstance(item, FakeBaostockResult):
            return FakeBaostockResult(item.fields, item._rows)
        return FakeBaostockResult(FIELDS, [])


def _bs_result(code: str, dates: list[str], *, closes: dict[str, str] | None = None, volumes: dict[str, str] | None = None, amounts: dict[str, str] | None = None, statuses: dict[str, str] | None = None) -> FakeBaostockResult:
    closes = closes or {}
    volumes = volumes or {}
    amounts = amounts or {}
    statuses = statuses or {}
    rows = []
    for d in dates:
        rows.append([
            d,
            code,
            "4.000",
            "4.100",
            "3.900",
            closes.get(d, "4.000"),
            "4.000",
            volumes.get(d, "1000000"),
            amounts.get(d, "4050000"),
            "3",
            statuses.get(d, "1"),
        ])
    return FakeBaostockResult(FIELDS, rows)


def _sina_df(dates: list[str], *, closes: dict[str, float] | None = None, volumes: dict[str, float] | None = None, amounts: dict[str, float] | None = None) -> pd.DataFrame:
    closes = closes or {}
    volumes = volumes or {}
    amounts = amounts or {}
    return pd.DataFrame(
        [
            {
                "date": d,
                "open": 4.0,
                "high": 4.1,
                "low": 3.9,
                "close": closes.get(d, 4.0),
                "volume": volumes.get(d, 1000000),
                "amount": amounts.get(d, 4050000),
            }
            for d in dates
        ]
    )


def _run(config, out_dir: Path, *, baostock_api, sina_fetch_fn, run_time=NOW, repeat_check_code=None):
    clock = FakeClock()
    limiter = SerialRateLimiter(config.request.min_interval_seconds, clock=clock.monotonic, sleeper=clock.sleep)
    return run_dry_run(
        config,
        out_dir,
        calendar_dates=["2026-12-27", "2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31"],
        run_time=run_time,
        batch_id="test_batch_001",
        baostock_api=baostock_api,
        sina_fetch_fn=sina_fetch_fn,
        limiter=limiter,
        now_fn=lambda: run_time,
        monotonic_fn=clock.monotonic,
        sleeper=clock.sleep,
        repeat_check_code=repeat_check_code,
    )


def test_pipeline_end_to_end_outputs_invariants_repeat_and_cutoff(tmp_path):
    config = load_rule_config()
    config = replace(config, samples=(config.samples[0],))
    dates_bs = ["2026-12-28", "2026-12-29", "2026-12-30"]
    dates_sina = ["2026-12-28", "2026-12-30", "2026-12-31"]  # missing 12-29, intraday 12-31
    api = FakeBaostockAPI({"sh.510300": _bs_result("sh.510300", dates_bs)})
    sina_calls: list[str] = []

    def sina_fetch(symbol: str):
        sina_calls.append(symbol)
        return _sina_df(dates_sina)

    out_dir = tmp_path / "run1"
    summary = _run(config, out_dir, baostock_api=api, sina_fetch_fn=sina_fetch, repeat_check_code="510300")

    assert summary["batch_id"] == "test_batch_001"
    assert summary["cutoff"] == "2026-12-30"
    assert summary["cutoff_resolution"]["cutoff"] == "2026-12-30"
    assert summary["cutoff_resolution"]["today_complete"] is False
    totals = summary["totals"]
    assert totals["etf_count"] == 1
    assert totals["baostock_success_count"] == 1
    assert totals["sina_success_count"] == 1
    assert totals["total_qualified_days"] == 2
    assert totals["total_quarantined_scope_dates"] == 1
    assert totals["total_cutoff_violation_dates"] == 1
    assert totals["forward_filled_rows"] == 0
    assert totals["imputed_zero_rows"] == 0
    assert totals["silent_source_selected_rows"] == 0
    assert "SINGLE_SOURCE_DATE_MISSING_IN_SINA" in totals["reason_totals"]
    assert "CUT_INTRADAY_OR_FUTURE_DATE" in totals["reason_totals"]
    assert summary["invariants"]["invariants_passed"] is True
    assert summary["invariants"]["date_accounting_by_etf"]["510300"]["equal"] is True
    assert summary["invariants"]["raw_files_sha256_all_match"] is True
    assert summary["constraints"]["eastmoney_push2_called"] is False
    assert summary["constraints"]["tushare_called"] is False
    assert summary["constraints"]["aux_adjusted_qfq_hfq_collected"] is False
    assert summary["repeat_consistency"]["content_hash_consistent_both_sources"] is True
    assert summary["request_summary"]["eastmoney_push2_calls"] == 0
    assert summary["request_summary"]["tushare_calls"] == 0
    assert sina_calls == ["sh510300", "sh510300"]

    per = summary["per_etf"][0]
    assert per["common_dates"] == 2
    assert per["union_dates"] == 3
    assert per["qualified_days"] == 2
    assert per["quarantined_scope_dates"] == 1
    assert per["missing_trading_days_sina"]["dates"] == ["2026-12-29"]
    assert per["sina_cutoff_violation_dates"] == ["2026-12-31"]

    expected_files = [
        "dry_run_summary.json", "batch_manifest.json", "qualified_daily.csv",
        "quarantine_manifest.csv", "quarantine_reason_summary.csv", "coverage_summary.csv",
        "request_log.csv", "raw_manifest.csv", "raw_manifest.json",
    ]
    for name in expected_files:
        assert (out_dir / name).exists(), name
    manifest = json.loads((out_dir / "batch_manifest.json").read_text(encoding="utf-8"))
    assert manifest["batch_id"] == "test_batch_001"
    assert manifest["raw_summary"]["raw_object_count"] == 4  # main 2 + repeat 2
    assert manifest["raw_summary"]["raw_files_integrity_verified"] == 4
    for name, stat in manifest["files"].items():
        assert (out_dir / name).exists()
        assert stat["bytes"] == (out_dir / name).stat().st_size

    qualified = list(csv.DictReader((out_dir / "qualified_daily.csv").open(encoding="utf-8")))
    assert [r["trade_date"] for r in qualified] == ["2026-12-28", "2026-12-30"]
    assert all(r["dual_source_validated"] == "true" for r in qualified)
    assert all(r["canonical_policy"] == "dual_source_pair_preserved_no_implicit_selection" for r in qualified)
    assert all(r["baostock_close"] == r["sina_close"] for r in qualified)

    quarantine_rows = list(csv.DictReader((out_dir / "quarantine_manifest.csv").open(encoding="utf-8")))
    reasons = {(r["trade_date"], r["reason_code"]) for r in quarantine_rows}
    assert ("2026-12-29", "SINGLE_SOURCE_DATE_MISSING_IN_SINA") in reasons
    assert ("2026-12-31", "CUT_INTRADAY_OR_FUTURE_DATE") in reasons
    assert all(r["trade_date"] not in {"2026-12-29", "2026-12-31"} for r in qualified)

    requests = list(csv.DictReader((out_dir / "request_log.csv").open(encoding="utf-8")))
    assert any(r["group"] == "repeat_check" for r in requests)
    assert {r["source"] for r in requests} <= {"baostock", "sina"}

    raw_rows = json.loads((out_dir / "raw_manifest.json").read_text(encoding="utf-8"))
    assert len(raw_rows) == 4
    for row in raw_rows:
        full = out_dir / row["raw_path"]
        assert full.exists()
        import hashlib
        assert hashlib.sha256(full.read_bytes()).hexdigest() == row["raw_sha256"]


def test_pipeline_quarantines_price_conflict_zero_anomaly_and_status_conflict(tmp_path):
    config = load_rule_config()
    config = replace(config, samples=(config.samples[0],))
    dates = ["2026-12-27", "2026-12-28", "2026-12-29", "2026-12-30"]
    api = FakeBaostockAPI({
        "sh.510300": _bs_result(
            "sh.510300",
            dates,
            closes={"2026-12-28": "4.000"},
            volumes={"2026-12-29": "0", "2026-12-30": "1000000"},
            amounts={"2026-12-29": "0", "2026-12-30": "4050000"},
            statuses={"2026-12-29": "1", "2026-12-30": "1"},
        )
    })

    def sina_fetch(symbol: str):
        return _sina_df(
            dates,
            closes={"2026-12-28": 4.002},  # abs diff 0.002 >= 0.001 -> PRICE_CONFLICT
            volumes={"2026-12-29": 0, "2026-12-30": 0},  # 29 both zero/status conflict; 30 ZERO_VOLUME_ANOMALY
            amounts={"2026-12-29": 0, "2026-12-30": 0},
        )

    out_dir = tmp_path / "run2"
    summary = _run(config, out_dir, baostock_api=api, sina_fetch_fn=sina_fetch)
    totals = summary["totals"]
    assert totals["total_qualified_days"] == 1  # only 12-27 clean
    assert totals["total_quarantined_scope_dates"] == 3
    assert summary["invariants"]["invariants_passed"] is True
    reasons = totals["reason_totals"]
    assert reasons["PRICE_CONFLICT"] == 1
    assert "ZERO_VOLUME_ANOMALY" in reasons
    assert "ZERO_AMOUNT_ANOMALY" in reasons
    assert "SUSPENDED_STATUS_CONFLICT" in reasons

    qualified = list(csv.DictReader((out_dir / "qualified_daily.csv").open(encoding="utf-8")))
    assert [r["trade_date"] for r in qualified] == ["2026-12-27"]
    quarantine_rows = list(csv.DictReader((out_dir / "quarantine_manifest.csv").open(encoding="utf-8")))
    by_date: dict[str, set[str]] = {}
    for row in quarantine_rows:
        by_date.setdefault(row["trade_date"], set()).add(row["reason_code"])
    assert by_date["2026-12-28"] == {"PRICE_CONFLICT"}
    assert "SUSPENDED_STATUS_CONFLICT" in by_date["2026-12-29"]
    assert {"ZERO_VOLUME_ANOMALY", "ZERO_AMOUNT_ANOMALY"} <= by_date["2026-12-30"]
    price_row = next(r for r in quarantine_rows if r["trade_date"] == "2026-12-28")
    detail = json.loads(price_row["detail_json"])
    assert detail["fields"]["close"]["baostock"] == "4"
    assert detail["fields"]["close"]["sina"] == "4.002"


def test_pipeline_handles_network_failure_and_empty_response(tmp_path):
    config = load_rule_config()
    config = replace(config, samples=(config.samples[0],))

    # Baostock network failure; Sina valid -> all Sina dates single-source quarantined, qualified 0.
    api_fail = FakeBaostockAPI({"sh.510300": TimeoutError("network timeout")})
    out1 = tmp_path / "fail"
    summary1 = _run(config, out1, baostock_api=api_fail, sina_fetch_fn=lambda s: _sina_df(["2026-12-29", "2026-12-30"]))
    per1 = summary1["per_etf"][0]
    assert per1["baostock_status"] == "ERROR"
    assert per1["sina_status"] == "OK"
    assert per1["qualified_days"] == 0
    assert per1["quarantined_scope_dates"] == 2
    assert summary1["totals"]["reason_totals"]["SINGLE_SOURCE_DATE_MISSING_IN_BAOSTOCK"] == 2
    assert summary1["invariants"]["invariants_passed"] is True
    assert len(api_fail.calls) == 2  # one transient retry
    requests1 = list(csv.DictReader((out1 / "request_log.csv").open(encoding="utf-8")))
    assert [r["status"] for r in requests1 if r["interface"] == "query_history_k_data_plus"] == ["ERROR", "ERROR"]

    # Sina returns empty DataFrame; Baostock valid -> empty raw saved, no qualified rows.
    api_ok = FakeBaostockAPI({"sh.510300": _bs_result("sh.510300", ["2026-12-29", "2026-12-30"])})
    out2 = tmp_path / "empty"
    summary2 = _run(config, out2, baostock_api=api_ok, sina_fetch_fn=lambda s: pd.DataFrame())
    per2 = summary2["per_etf"][0]
    assert per2["baostock_status"] == "OK"
    assert per2["sina_status"] == "EMPTY"
    assert per2["qualified_days"] == 0
    assert per2["quarantined_scope_dates"] == 2
    assert summary2["totals"]["reason_totals"]["SINGLE_SOURCE_DATE_MISSING_IN_SINA"] == 2
    assert summary2["invariants"]["invariants_passed"] is True
    requests2 = list(csv.DictReader((out2 / "request_log.csv").open(encoding="utf-8")))
    assert any(r["source"] == "sina" and r["status"] == "EMPTY" for r in requests2)


def test_pipeline_rate_limit_skips_remaining_samples_and_keeps_other_source(tmp_path):
    config = load_rule_config()
    config = replace(config, samples=(config.samples[0], config.samples[2]))
    api = FakeBaostockAPI({
        "sh.510300": RuntimeError("HTTP 429 Too Many Requests"),
        "sz.159915": _bs_result("sz.159915", ["2026-12-29", "2026-12-30"]),
    })

    def sina_fetch(symbol: str):
        return _sina_df(["2026-12-29", "2026-12-30"])

    out_dir = tmp_path / "rl"
    summary = _run(config, out_dir, baostock_api=api, sina_fetch_fn=sina_fetch)
    assert summary["totals"]["baostock_success_count"] == 0
    assert summary["totals"]["sina_success_count"] == 2
    assert summary["totals"]["total_qualified_days"] == 0
    assert summary["request_summary"]["rate_limit_events"] == 1
    assert summary["request_summary"]["skipped_after_rate_limit"] == 1
    # second Baostock query never executed after the first rate limit
    assert [c["code"] for c in api.calls] == ["sh.510300"]
    statuses = [r["status"] for r in csv.DictReader((out_dir / "request_log.csv").open(encoding="utf-8"))
                if r["interface"] == "query_history_k_data_plus"]
    assert statuses == ["RATE_LIMITED", "SKIPPED_RATE_LIMITED"]
    assert summary["invariants"]["invariants_passed"] is True
    assert summary["totals"]["reason_totals"]["SINGLE_SOURCE_DATE_MISSING_IN_BAOSTOCK"] == 4
