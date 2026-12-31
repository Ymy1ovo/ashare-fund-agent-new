from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pandas as pd
import pytest

from app.p0_1a.collectors import (
    BaostockCollector,
    RawStore,
    RequestLog,
    SerialRateLimiter,
    SinaCollector,
    detect_rate_limit,
)
from app.p0_1a.config import load_rule_config
from app.p0_1a.models import Sample
from app.p0_1a.parsing import parse_outcome

CST = timezone(timedelta(hours=8))
NOW = datetime(2026, 12, 31, 11, 0, 0, tzinfo=CST)
SAMPLE = Sample("510300", "SSE", "华泰柏瑞沪深300ETF", "A股宽基")
SAMPLE2 = Sample("159915", "SZSE", "易方达创业板ETF", "A股宽基")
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

    def advance(self, seconds: float) -> None:
        self.t += float(seconds)


class FakeBaostockResult:
    def __init__(self, fields: list[str], rows: list[list[str]], error_code: str = "0", error_msg: str = "success") -> None:
        self.fields = fields
        self._rows = rows
        self.error_code = error_code
        self.error_msg = error_msg
        self._idx = 0

    def next(self) -> bool:
        if self._idx < len(self._rows):
            self._idx += 1
            return True
        return False

    def get_row_data(self) -> list[str]:
        return self._rows[self._idx - 1]


class FakeBaostockAPI:
    def __init__(self, results_by_code=None, login_error=None) -> None:
        self.results_by_code = results_by_code or {}
        self.login_error = login_error
        self.calls: list[dict] = []
        self.login_calls = 0
        self.logout_calls = 0

    def login(self):
        self.login_calls += 1
        if self.login_error:
            return SimpleNamespace(error_code="1", error_msg=str(self.login_error))
        return SimpleNamespace(error_code="0", error_msg="success")

    def logout(self):
        self.logout_calls += 1
        return SimpleNamespace(error_code="0", error_msg="success")

    def query_history_k_data_plus(self, **params):
        self.calls.append(dict(params))
        result = self.results_by_code.get(params["code"])
        if isinstance(result, Exception):
            raise result
        if isinstance(result, FakeBaostockResult):
            return FakeBaostockResult(result.fields, result._rows, result.error_code, result.error_msg)
        if callable(result):
            return result(len(self.calls))
        if result is not None:
            return result
        return FakeBaostockResult(FIELDS, [])


def _rows(dates: list[str], *, code: str = "sh.510300", close: str = "4.000") -> list[list[str]]:
    return [
        [d, code, "4.000", "4.100", "3.900", close, "4.000", "1000000", "4050000", "3", "1"]
        for d in dates
    ]


def _collectors(tmp_path, *, baostock_api=None, sina_fetch_fn=None):
    config = load_rule_config()
    clock = FakeClock()
    raw_store = RawStore(tmp_path)
    log = RequestLog()
    limiter = SerialRateLimiter(config.request.min_interval_seconds, clock=clock.monotonic, sleeper=clock.sleep)
    bs = BaostockCollector(
        config,
        raw_store,
        log,
        limiter,
        api=baostock_api if baostock_api is not None else FakeBaostockAPI(),
        now_fn=lambda: NOW,
        monotonic_fn=clock.monotonic,
        sleeper=clock.sleep,
    )
    sina = SinaCollector(
        config,
        raw_store,
        log,
        limiter,
        fetch_fn=sina_fetch_fn if sina_fetch_fn is not None else (lambda symbol: pd.DataFrame()),
        now_fn=lambda: NOW,
        monotonic_fn=clock.monotonic,
        sleeper=clock.sleep,
    )
    return config, clock, log, limiter, bs, sina


def _sina_df(dates: list[str], *, close: float = 4.0) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "date": d,
                "open": 4.0,
                "high": 4.1,
                "low": 3.9,
                "close": close,
                "volume": 1000000,
                "amount": 4050000,
                "postVol": float("nan"),
                "postAmt": float("nan"),
            }
            for d in dates
        ]
    )


def test_serial_rate_limiter_enforces_idle_gap_between_requests():
    clock = FakeClock()
    limiter = SerialRateLimiter(0.35, clock=clock.monotonic, sleeper=clock.sleep)
    limiter.before_request()
    limiter.after_request()
    first_finished = clock.t
    clock.advance(0.1)
    limiter.before_request()
    assert clock.t - first_finished >= 0.35 - 1e-9
    assert pytest.approx(clock.sleeps[0], abs=1e-9) == 0.25
    limiter.after_request()
    limiter.before_request()
    assert pytest.approx(clock.sleeps[1], abs=1e-9) == 0.35
    assert all(0.0 <= s <= 0.5 for s in clock.sleeps)


def test_baostock_success_traceability_raw_hash_and_repeat_consistency(tmp_path):
    api = FakeBaostockAPI({"sh.510300": FakeBaostockResult(FIELDS, _rows(["2026-12-29", "2026-12-30"]))})
    config, clock, log, limiter, bs, _ = _collectors(tmp_path, baostock_api=api)
    assert bs.connect("batch_test") is True
    outcome = bs.fetch_history(SAMPLE, start_date="2010-01-01", end_date="2026-12-30", batch_id="batch_test")
    assert outcome.status == "OK"
    assert outcome.rows == 2
    assert outcome.raw_path is not None
    raw_file = tmp_path / outcome.raw_path
    assert raw_file.exists()
    assert hashlib.sha256(raw_file.read_bytes()).hexdigest() == outcome.raw_sha256
    parsed = parse_outcome(outcome)
    assert parsed.status == "OK"
    assert sorted(parsed.rows) == ["2026-12-29", "2026-12-30"]
    assert parsed.content_sha256 is not None

    query_records = [r for r in log.records if r["interface"] == "query_history_k_data_plus"]
    assert len(query_records) == 1
    rec = query_records[0]
    assert rec["source"] == "baostock"
    assert rec["batch_id"] == "batch_test"
    assert rec["params"]["adjustflag"] == "3"
    assert rec["params"]["code"] == "sh.510300"
    assert rec["params"]["end_date"] == "2026-12-30"
    assert rec["rows"] == 2
    assert rec["raw_sha256"] == outcome.raw_sha256
    assert rec["raw_path"] == outcome.raw_path
    assert rec["started_at"].endswith("+08:00") and rec["finished_at"].endswith("+08:00")
    assert any(r["interface"] == "login" for r in log.records)

    repeat_outcome = bs.fetch_history(
        SAMPLE, start_date="2010-01-01", end_date="2026-12-30", batch_id="batch_test", group="repeat_check"
    )
    assert repeat_outcome.status == "OK"
    assert repeat_outcome.raw_sha256 == outcome.raw_sha256
    assert repeat_outcome.raw_path != outcome.raw_path
    assert "repeat_check" in repeat_outcome.raw_path
    assert parse_outcome(repeat_outcome).content_sha256 == parsed.content_sha256
    assert (tmp_path / repeat_outcome.raw_path).exists()

    # canonical raw bytes independent of dict insertion order
    store = RawStore(tmp_path)
    p1, sha1, _ = store.save(batch_id="b", source="sina", code="510300", interface="i", payload={"a": 1, "b": [2, 3]}, group="g1")
    p2, sha2, _ = store.save(batch_id="b", source="sina", code="510300", interface="i", payload={"b": [2, 3], "a": 1}, group="g2")
    assert sha1 == sha2
    assert (tmp_path / p1).read_bytes() == (tmp_path / p2).read_bytes()
    assert len(limiter.sleep_calls) >= 1

    bs.close("batch_test")
    assert api.logout_calls == 1
    assert any(r["interface"] == "logout" for r in log.records)


def test_baostock_empty_response_contract_error_and_network_failure(tmp_path):
    # empty response: raw must still be saved and status EMPTY
    api_empty = FakeBaostockAPI({"sh.510300": FakeBaostockResult(FIELDS, [])})
    _, _, log, _, bs, _ = _collectors(tmp_path / "empty", baostock_api=api_empty)
    bs.connect("b_empty")
    out = bs.fetch_history(SAMPLE, start_date="2010-01-01", end_date="2026-12-30", batch_id="b_empty")
    assert out.status == "EMPTY"
    assert out.rows == 0
    assert out.raw_sha256 is not None and (tmp_path / "empty" / out.raw_path).exists()
    assert parse_outcome(out).status == "EMPTY"

    # missing field -> CONTRACT_ERROR, raw saved, no retry
    fields_bad = [f for f in FIELDS if f != "close"]
    api_bad = FakeBaostockAPI({"sh.510300": FakeBaostockResult(fields_bad, [["2026-12-30", "sh.510300", "4.0", "4.1", "3.9", "1000000", "4050000", "3", "1"]])})
    _, _, _, _, bs_bad, _ = _collectors(tmp_path / "contract", baostock_api=api_bad)
    bs_bad.connect("b_bad")
    out_bad = bs_bad.fetch_history(SAMPLE, start_date="2010-01-01", end_date="2026-12-30", batch_id="b_bad")
    assert out_bad.status == "CONTRACT_ERROR"
    assert len(api_bad.calls) == 1
    assert out_bad.raw_sha256 is not None
    assert parse_outcome(out_bad).status == "CONTRACT_ERROR"
    assert "close" in parse_outcome(out_bad).contract_error

    # network failure -> retried once (max_transient_retries=1), then ERROR
    api_err = FakeBaostockAPI({"sh.510300": TimeoutError("network timeout")})
    config, clock, log_err, _, bs_err, _ = _collectors(tmp_path / "error", baostock_api=api_err)
    bs_err.connect("b_err")
    out_err = bs_err.fetch_history(SAMPLE, start_date="2010-01-01", end_date="2026-12-30", batch_id="b_err")
    assert out_err.status == "ERROR"
    assert len(api_err.calls) == 2
    query_records = [r for r in log_err.records if r["interface"] == "query_history_k_data_plus"]
    assert [r["attempt"] for r in query_records] == [1, 2]
    assert all(r["status"] == "ERROR" for r in query_records)
    assert all(r["raw_sha256"] is None for r in query_records)
    assert config.request.transient_retry_backoff_seconds in clock.sleeps


def test_rate_limit_stops_source_immediately_without_fast_retry(tmp_path):
    api = FakeBaostockAPI({"sh.510300": RuntimeError("HTTP 429 Too Many Requests")})
    config, clock, log, _, bs, _ = _collectors(tmp_path, baostock_api=api)
    bs.connect("b_rl")
    first = bs.fetch_history(SAMPLE, start_date="2010-01-01", end_date="2026-12-30", batch_id="b_rl")
    assert first.status == "RATE_LIMITED"
    assert first.rate_limited is True
    assert len(api.calls) == 1
    # only possible sleep is the pre-request limiter gap (if any); no backoff retry sleep
    assert config.request.transient_retry_backoff_seconds not in clock.sleeps
    assert bs.breaker_open is True
    second = bs.fetch_history(SAMPLE2, start_date="2010-01-01", end_date="2026-12-30", batch_id="b_rl")
    assert second.status == "SKIPPED_RATE_LIMITED"
    assert len(api.calls) == 1
    statuses = [r["status"] for r in log.records if r["interface"] == "query_history_k_data_plus"]
    assert statuses == ["RATE_LIMITED", "SKIPPED_RATE_LIMITED"]
    assert detect_rate_limit("访问频繁，请稍后再试", config.request.rate_limit_patterns) is True


def test_sina_success_empty_contract_and_rate_limit(tmp_path):
    fetched_symbols: list[str] = []

    def fetch(symbol: str):
        fetched_symbols.append(symbol)
        return _sina_df(["2026-12-29", "2026-12-30"])

    _, _, log, _, _, sina = _collectors(tmp_path / "ok", sina_fetch_fn=fetch)
    out = sina.fetch_history(SAMPLE, start_date="2010-01-01", end_date="2026-12-30", batch_id="b_sina")
    assert out.status == "OK"
    assert fetched_symbols == ["sh510300"]
    assert out.rows == 2
    raw_file = tmp_path / "ok" / out.raw_path
    assert raw_file.exists() and hashlib.sha256(raw_file.read_bytes()).hexdigest() == out.raw_sha256
    parsed = parse_outcome(out)
    assert sorted(parsed.rows) == ["2026-12-29", "2026-12-30"]
    assert parsed.rows["2026-12-30"].volume_shares == 1000000
    assert parsed.rows["2026-12-30"].tradestatus is None
    rec = [r for r in log.records if r["interface"] == "fund_etf_hist_sina"][0]
    assert rec["params"]["symbol"] == "sh510300"
    assert rec["columns"] == ["date", "open", "high", "low", "close", "volume", "amount", "postVol", "postAmt"]

    repeat = sina.fetch_history(
        SAMPLE, start_date="2010-01-01", end_date="2026-12-30", batch_id="b_sina", group="repeat_check"
    )
    assert repeat.raw_sha256 == out.raw_sha256
    assert parse_outcome(repeat).content_sha256 == parsed.content_sha256

    # empty DataFrame -> EMPTY with raw saved
    _, _, _, _, _, sina_empty = _collectors(tmp_path / "empty", sina_fetch_fn=lambda symbol: pd.DataFrame())
    out_empty = sina_empty.fetch_history(SAMPLE, start_date="2010-01-01", end_date="2026-12-30", batch_id="b_empty")
    assert out_empty.status == "EMPTY"
    assert parse_outcome(out_empty).status == "EMPTY"

    # missing required column -> CONTRACT_ERROR with raw saved
    bad_df = _sina_df(["2026-12-30"]).drop(columns=["close"])
    _, _, _, _, _, sina_bad = _collectors(tmp_path / "bad", sina_fetch_fn=lambda symbol: bad_df)
    out_bad = sina_bad.fetch_history(SAMPLE, start_date="2010-01-01", end_date="2026-12-30", batch_id="b_bad")
    assert out_bad.status == "CONTRACT_ERROR"
    assert "close" in (out_bad.error or "")
    assert parse_outcome(out_bad).status == "CONTRACT_ERROR"

    # network failure retried once
    calls = {"n": 0}

    def failing(symbol: str):
        calls["n"] += 1
        raise TimeoutError("sina timeout")

    _, _, log_fail, _, _, sina_fail = _collectors(tmp_path / "fail", sina_fetch_fn=failing)
    out_fail = sina_fail.fetch_history(SAMPLE, start_date="2010-01-01", end_date="2026-12-30", batch_id="b_fail")
    assert out_fail.status == "ERROR"
    assert calls["n"] == 2
    assert [r["status"] for r in log_fail.records if r["interface"] == "fund_etf_hist_sina"] == ["ERROR", "ERROR"]

    # rate limit stops this source immediately, no retry, next symbol skipped
    calls2 = {"n": 0}

    def limited(symbol: str):
        calls2["n"] += 1
        raise RuntimeError("429 too many requests")

    _, _, log_rl, _, _, sina_rl = _collectors(tmp_path / "rl", sina_fetch_fn=limited)
    out_rl = sina_rl.fetch_history(SAMPLE, start_date="2010-01-01", end_date="2026-12-30", batch_id="b_rl")
    assert out_rl.status == "RATE_LIMITED"
    assert calls2["n"] == 1
    out_skip = sina_rl.fetch_history(SAMPLE2, start_date="2010-01-01", end_date="2026-12-30", batch_id="b_rl")
    assert out_skip.status == "SKIPPED_RATE_LIMITED"
    assert calls2["n"] == 1
    assert [r["status"] for r in log_rl.records if r["interface"] == "fund_etf_hist_sina"] == ["RATE_LIMITED", "SKIPPED_RATE_LIMITED"]
