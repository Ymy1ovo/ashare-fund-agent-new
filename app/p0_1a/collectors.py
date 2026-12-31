"""Serial collectors for Baostock and AKShare/Sina ETF raw daily data.

Design guarantees:
- One shared SerialRateLimiter enforces serial requests with idle gap >= 0.3-0.5s.
- Every request is recorded with timestamp, source, interface, params, rows,
  status, error, raw path and SHA256.
- Rate-limit errors open a per-source circuit breaker immediately: no retry,
  no IP switching, subsequent calls for that source are skipped and logged.
- Eastmoney push2 and Tushare are never called.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import math
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from app.p0_1a.models import FetchOutcome, Sample
from app.p0_1a.parsing import required_columns_for

CST = timezone(timedelta(hours=8))


def now_cst() -> datetime:
    return datetime.now(CST)


def ensure_aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=CST)


def iso_time(value: datetime) -> str:
    return ensure_aware(value).isoformat(timespec="seconds")


def canonical_json_bytes(obj: Any) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")


def detect_rate_limit(text: str | None, patterns: tuple[str, ...]) -> bool:
    if not text:
        return False
    lowered = text.lower()
    return any(pattern.lower() in lowered for pattern in patterns)


class RateLimitDetected(RuntimeError):
    """Explicitly classified rate-limit/block error."""


class RawStore:
    def __init__(self, root: Path | str):
        self.root = Path(root)

    def save(
        self,
        *,
        batch_id: str,
        source: str,
        code: str,
        interface: str,
        payload: dict[str, Any],
        group: str = "main",
    ) -> tuple[str, str, int]:
        data = canonical_json_bytes(payload)
        sha256 = hashlib.sha256(data).hexdigest()
        safe_interface = interface.replace("/", "_")
        suffix = "" if group == "main" else f"__{group}"
        rel_path = Path("raw") / batch_id / source / f"{code}_{safe_interface}{suffix}.json"
        full_path = self.root / rel_path
        full_path.parent.mkdir(parents=True, exist_ok=True)
        full_path.write_bytes(data)
        return rel_path.as_posix(), sha256, len(data)


class RequestLog:
    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []

    def add(self, record: dict[str, Any]) -> dict[str, Any]:
        entry = dict(record)
        entry["seq"] = len(self.records) + 1
        self.records.append(entry)
        return entry


class SerialRateLimiter:
    """Enforces serial requests with at least min_interval_seconds between end and next start."""

    def __init__(
        self,
        min_interval_seconds: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self.min_interval_seconds = float(min_interval_seconds)
        self.clock = clock
        self.sleeper = sleeper
        self._last_finished_monotonic: float | None = None
        self.sleep_calls: list[float] = []
        self.total_slept = 0.0

    def before_request(self) -> None:
        if self._last_finished_monotonic is not None:
            elapsed = self.clock() - self._last_finished_monotonic
            remaining = self.min_interval_seconds - elapsed
            if remaining > 0:
                self.sleeper(remaining)
                self.sleep_calls.append(remaining)
                self.total_slept += remaining

    def after_request(self) -> None:
        self._last_finished_monotonic = self.clock()


def load_baostock_module(pkg_path: str | Path | None = None):
    if pkg_path:
        path_text = str(Path(pkg_path).resolve())
        if path_text not in sys.path:
            sys.path.insert(0, path_text)
    try:
        import baostock  # type: ignore
    except Exception as exc:  # pragma: no cover - environment error path
        raise RuntimeError(
            "baostock 未安装；请仅安装到临时 --target 目录（不要修改生产依赖），并通过 --baostock-pkg-path 指定"
        ) from exc
    return baostock


def _raw_cell(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (datetime, date)):
        return value.isoformat()[:10]
    if isinstance(value, float):
        if math.isnan(value):
            return None
        return str(value)
    try:
        if hasattr(value, "item"):
            value = value.item()
    except Exception:
        pass
    if isinstance(value, float) and math.isnan(value):
        return None
    if value is None:
        return None
    return str(value)


class _BaseCollector:
    def __init__(
        self,
        config,
        raw_store: RawStore,
        request_log: RequestLog,
        limiter: SerialRateLimiter,
        *,
        now_fn: Callable[[], datetime] = now_cst,
        monotonic_fn: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config
        self.raw_store = raw_store
        self.request_log = request_log
        self.limiter = limiter
        self.now_fn = now_fn
        self.monotonic_fn = monotonic_fn
        self.sleeper = sleeper
        self.breaker_open = False
        self.breaker_reason: str | None = None

    def _is_rate_limit(self, text: str | None) -> bool:
        return detect_rate_limit(text, self.config.request.rate_limit_patterns)

    def _open_breaker(self, reason: str) -> None:
        self.breaker_open = True
        self.breaker_reason = reason

    def _log_record(
        self,
        *,
        batch_id: str,
        source: str,
        interface: str,
        code: str,
        exchange: str,
        group: str,
        attempt: int,
        params: dict[str, Any],
        started_at: str,
        finished_at: str,
        elapsed_s: float,
        status: str,
        rows: int | None,
        columns: list[str],
        error: str | None,
        raw_sha256: str | None = None,
        raw_bytes: int | None = None,
        raw_path: str | None = None,
        rate_limited: bool = False,
    ) -> None:
        self.request_log.add(
            {
                "batch_id": batch_id,
                "source": source,
                "interface": interface,
                "code": code,
                "exchange": exchange,
                "group": group,
                "attempt": attempt,
                "params": params,
                "started_at": started_at,
                "finished_at": finished_at,
                "elapsed_s": elapsed_s,
                "status": status,
                "rows": rows,
                "columns": columns,
                "error": error,
                "raw_sha256": raw_sha256,
                "raw_bytes": raw_bytes,
                "raw_path": raw_path,
                "rate_limited": rate_limited,
            }
        )

    def _skipped_outcome(
        self,
        *,
        source: str,
        interface: str,
        sample: Sample,
        group: str,
        batch_id: str,
        params: dict[str, Any],
        status: str,
        error: str,
    ) -> FetchOutcome:
        started_at = iso_time(self.now_fn())
        self._log_record(
            batch_id=batch_id,
            source=source,
            interface=interface,
            code=sample.code,
            exchange=sample.exchange,
            group=group,
            attempt=0,
            params=params,
            started_at=started_at,
            finished_at=started_at,
            elapsed_s=0.0,
            status=status,
            rows=0,
            columns=[],
            error=error,
            rate_limited=status == "SKIPPED_RATE_LIMITED",
        )
        return FetchOutcome(
            batch_id=batch_id,
            source=source,
            interface=interface,
            code=sample.code,
            exchange=sample.exchange,
            group=group,
            params=params,
            started_at=started_at,
            finished_at=started_at,
            elapsed_s=0.0,
            status=status,
            rows=0,
            error=error,
            rate_limited=status == "SKIPPED_RATE_LIMITED",
        )


class BaostockCollector(_BaseCollector):
    source = "baostock"

    def __init__(
        self,
        config,
        raw_store: RawStore,
        request_log: RequestLog,
        limiter: SerialRateLimiter,
        *,
        api: Any | None = None,
        baostock_pkg_path: str | Path | None = None,
        now_fn: Callable[[], datetime] = now_cst,
        monotonic_fn: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        super().__init__(config, raw_store, request_log, limiter, now_fn=now_fn, monotonic_fn=monotonic_fn, sleeper=sleeper)
        self.api = api
        self.baostock_pkg_path = baostock_pkg_path
        self.interface = config.sources["baostock"]["interface"]
        self.fields = config.sources["baostock"]["fields"]
        self._connect_attempted = False
        self.session_ready = False
        self.session_error: str | None = None

    def connect(self, batch_id: str = "") -> bool:
        if self._connect_attempted:
            return self.session_ready
        self._connect_attempted = True
        if self.api is None:
            try:
                self.api = load_baostock_module(self.baostock_pkg_path)
            except Exception as exc:
                self.session_error = str(exc)
                self.session_ready = False
                return False
        self.limiter.before_request()
        started_at = iso_time(self.now_fn())
        t0 = self.monotonic_fn()
        status = "ERROR"
        error: str | None = None
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                result = self.api.login()
            error_code = str(getattr(result, "error_code", "0"))
            error_msg = str(getattr(result, "error_msg", "") or "")
            if error_code != "0":
                raise RuntimeError(f"baostock login error_code={error_code} error_msg={error_msg}")
            status = "OK"
        except Exception as exc:
            message = str(exc)
            if self._is_rate_limit(message):
                status = "RATE_LIMITED"
                self._open_breaker(message)
            error = message
            self.session_error = message
        finished_at = iso_time(self.now_fn())
        elapsed_s = round(max(0.0, self.monotonic_fn() - t0), 3)
        self.limiter.after_request()
        self._log_record(
            batch_id=batch_id,
            source=self.source,
            interface="login",
            code="",
            exchange="",
            group="session",
            attempt=1,
            params={"anonymous_login": True},
            started_at=started_at,
            finished_at=finished_at,
            elapsed_s=elapsed_s,
            status=status,
            rows=None,
            columns=[],
            error=error,
            rate_limited=status == "RATE_LIMITED",
        )
        self.session_ready = status == "OK"
        if not self.session_ready and error is None:
            self.session_error = "baostock login failed"
        return self.session_ready

    def close(self, batch_id: str = "") -> None:
        if not self.session_ready or self.api is None:
            return
        started_at = iso_time(self.now_fn())
        t0 = self.monotonic_fn()
        status = "OK"
        error: str | None = None
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                self.api.logout()
        except Exception as exc:
            status = "ERROR"
            error = str(exc)
        finished_at = iso_time(self.now_fn())
        elapsed_s = round(max(0.0, self.monotonic_fn() - t0), 3)
        self._log_record(
            batch_id=batch_id,
            source=self.source,
            interface="logout",
            code="",
            exchange="",
            group="session",
            attempt=1,
            params={},
            started_at=started_at,
            finished_at=finished_at,
            elapsed_s=elapsed_s,
            status=status,
            rows=None,
            columns=[],
            error=error,
        )
        self.session_ready = False

    def fetch_history(
        self,
        sample: Sample,
        *,
        start_date: str,
        end_date: str,
        batch_id: str,
        group: str = "main",
    ) -> FetchOutcome:
        if not self._connect_attempted:
            self.connect(batch_id)
        prefix = self.config.sources["baostock"]["symbol_prefix"][sample.exchange]
        symbol = f"{prefix}.{sample.code}"
        params = {
            "code": symbol,
            "fields": self.fields,
            "start_date": start_date,
            "end_date": end_date,
            "frequency": self.config.sources["baostock"]["frequency"],
            "adjustflag": self.config.sources["baostock"]["adjustflag_core"],
        }
        if not self.session_ready:
            return self._skipped_outcome(
                source=self.source,
                interface=self.interface,
                sample=sample,
                group=group,
                batch_id=batch_id,
                params=params,
                status="SKIPPED_SESSION_ERROR",
                error=self.session_error or "baostock session unavailable",
            )
        if self.breaker_open:
            return self._skipped_outcome(
                source=self.source,
                interface=self.interface,
                sample=sample,
                group=group,
                batch_id=batch_id,
                params=params,
                status="SKIPPED_RATE_LIMITED",
                error=f"source stopped after rate limit: {self.breaker_reason}",
            )
        max_attempts = 1 + max(0, int(self.config.request.max_transient_retries))
        attempt = 0
        while attempt < max_attempts:
            attempt += 1
            self.limiter.before_request()
            started_at = iso_time(self.now_fn())
            t0 = self.monotonic_fn()
            status = "ERROR"
            error: str | None = None
            fields: list[str] = []
            rows: list[list[str]] = []
            payload: dict[str, Any] | None = None
            raw_sha256: str | None = None
            raw_bytes: int = 0
            raw_path: str | None = None
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    result = self.api.query_history_k_data_plus(**params)
                error_code = str(getattr(result, "error_code", "0"))
                error_msg = str(getattr(result, "error_msg", "") or "")
                if error_code != "0":
                    raise RuntimeError(f"baostock error_code={error_code} error_msg={error_msg}")
                fields = [str(f) for f in (getattr(result, "fields", None) or [])]
                with contextlib.redirect_stdout(io.StringIO()):
                    while result.next():
                        rows.append(["" if value is None else str(value) for value in result.get_row_data()])
                payload = {
                    "source": self.source,
                    "interface": self.interface,
                    "params": dict(params),
                    "fields": fields,
                    "rows": rows,
                    "error_code": error_code,
                    "error_msg": error_msg,
                }
                raw_path, raw_sha256, raw_bytes = self.raw_store.save(
                    batch_id=batch_id,
                    source=self.source,
                    code=sample.code,
                    interface=self.interface,
                    payload=payload,
                    group=group,
                )
                missing = [col for col in required_columns_for(self.source) if col not in fields]
                if missing:
                    status = "CONTRACT_ERROR"
                    error = "缺少必需字段: " + ",".join(missing)
                elif not rows:
                    status = "EMPTY"
                else:
                    status = "OK"
            except Exception as exc:
                message = str(exc)
                if isinstance(exc, RateLimitDetected) or self._is_rate_limit(message):
                    status = "RATE_LIMITED"
                    error = message
                    self._open_breaker(message)
                else:
                    status = "ERROR"
                    error = message
            finished_at = iso_time(self.now_fn())
            elapsed_s = round(max(0.0, self.monotonic_fn() - t0), 3)
            self.limiter.after_request()
            self._log_record(
                batch_id=batch_id,
                source=self.source,
                interface=self.interface,
                code=sample.code,
                exchange=sample.exchange,
                group=group,
                attempt=attempt,
                params=params,
                started_at=started_at,
                finished_at=finished_at,
                elapsed_s=elapsed_s,
                status=status,
                rows=len(rows) if status in {"OK", "EMPTY", "CONTRACT_ERROR"} else 0,
                columns=fields,
                error=error,
                raw_sha256=raw_sha256,
                raw_bytes=raw_bytes if raw_path else None,
                raw_path=raw_path,
                rate_limited=status == "RATE_LIMITED",
            )
            if status in {"OK", "EMPTY", "CONTRACT_ERROR"}:
                return FetchOutcome(
                    batch_id=batch_id,
                    source=self.source,
                    interface=self.interface,
                    code=sample.code,
                    exchange=sample.exchange,
                    group=group,
                    params=params,
                    started_at=started_at,
                    finished_at=finished_at,
                    elapsed_s=elapsed_s,
                    status=status,
                    rows=len(rows),
                    columns=fields,
                    error=error,
                    raw_payload=payload,
                    raw_sha256=raw_sha256,
                    raw_bytes=raw_bytes,
                    raw_path=raw_path,
                )
            if status == "RATE_LIMITED":
                return FetchOutcome(
                    batch_id=batch_id,
                    source=self.source,
                    interface=self.interface,
                    code=sample.code,
                    exchange=sample.exchange,
                    group=group,
                    params=params,
                    started_at=started_at,
                    finished_at=finished_at,
                    elapsed_s=elapsed_s,
                    status=status,
                    rows=0,
                    columns=[],
                    error=error,
                    rate_limited=True,
                )
            if attempt < max_attempts:
                self.sleeper(self.config.request.transient_retry_backoff_seconds)
                continue
            return FetchOutcome(
                batch_id=batch_id,
                source=self.source,
                interface=self.interface,
                code=sample.code,
                exchange=sample.exchange,
                group=group,
                params=params,
                started_at=started_at,
                finished_at=finished_at,
                elapsed_s=elapsed_s,
                status=status,
                rows=0,
                columns=[],
                error=error,
            )
        raise RuntimeError("unreachable")


class SinaCollector(_BaseCollector):
    source = "sina"

    def __init__(
        self,
        config,
        raw_store: RawStore,
        request_log: RequestLog,
        limiter: SerialRateLimiter,
        *,
        fetch_fn: Callable[[str], Any] | None = None,
        now_fn: Callable[[], datetime] = now_cst,
        monotonic_fn: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        super().__init__(config, raw_store, request_log, limiter, now_fn=now_fn, monotonic_fn=monotonic_fn, sleeper=sleeper)
        self._fetch_fn = fetch_fn
        self.interface = config.sources["sina"]["interface"]

    def _get_fetch_fn(self) -> Callable[[str], Any]:
        if self._fetch_fn is None:
            try:
                import akshare as ak  # type: ignore
            except Exception as exc:  # pragma: no cover
                raise RuntimeError("akshare 未安装") from exc
            self._fetch_fn = lambda symbol: ak.fund_etf_hist_sina(symbol=symbol)
        return self._fetch_fn

    def _frame_to_raw(self, frame: Any) -> tuple[list[str], list[list[str | None]]]:
        if frame is None:
            raise ValueError("新浪接口返回 None")
        columns = [str(col) for col in list(getattr(frame, "columns", []))]
        if not columns:
            return [], []
        try:
            records = frame.to_dict(orient="records")
        except Exception as exc:
            raise ValueError(f"新浪返回对象无法解析为记录: {exc}") from exc
        rows = [[_raw_cell(record.get(col)) for col in columns] for record in records]
        return columns, rows

    def fetch_history(
        self,
        sample: Sample,
        *,
        start_date: str,
        end_date: str,
        batch_id: str,
        group: str = "main",
    ) -> FetchOutcome:
        del start_date, end_date  # Sina endpoint returns full history; cutoff is applied by quality gate
        prefix = self.config.sources["sina"]["symbol_prefix"][sample.exchange]
        symbol = f"{prefix}{sample.code}"
        params = {"symbol": symbol}
        if self.breaker_open:
            return self._skipped_outcome(
                source=self.source,
                interface=self.interface,
                sample=sample,
                group=group,
                batch_id=batch_id,
                params=params,
                status="SKIPPED_RATE_LIMITED",
                error=f"source stopped after rate limit: {self.breaker_reason}",
            )
        max_attempts = 1 + max(0, int(self.config.request.max_transient_retries))
        attempt = 0
        while attempt < max_attempts:
            attempt += 1
            self.limiter.before_request()
            started_at = iso_time(self.now_fn())
            t0 = self.monotonic_fn()
            status = "ERROR"
            error: str | None = None
            columns: list[str] = []
            rows: list[list[str | None]] = []
            payload: dict[str, Any] | None = None
            raw_sha256: str | None = None
            raw_bytes: int = 0
            raw_path: str | None = None
            try:
                columns, rows = self._frame_to_raw(self._get_fetch_fn()(symbol))
                payload = {
                    "source": self.source,
                    "interface": self.interface,
                    "params": dict(params),
                    "columns": columns,
                    "rows": rows,
                    "row_count": len(rows),
                }
                raw_path, raw_sha256, raw_bytes = self.raw_store.save(
                    batch_id=batch_id,
                    source=self.source,
                    code=sample.code,
                    interface=self.interface,
                    payload=payload,
                    group=group,
                )
                if not columns and not rows:
                    status = "EMPTY"
                else:
                    missing = [col for col in required_columns_for(self.source) if col not in columns]
                    if missing:
                        status = "CONTRACT_ERROR"
                        error = "缺少必需列: " + ",".join(missing)
                    elif not rows:
                        status = "EMPTY"
                    else:
                        status = "OK"
            except Exception as exc:
                message = str(exc)
                if isinstance(exc, RateLimitDetected) or self._is_rate_limit(message):
                    status = "RATE_LIMITED"
                    error = message
                    self._open_breaker(message)
                else:
                    status = "ERROR"
                    error = message
            finished_at = iso_time(self.now_fn())
            elapsed_s = round(max(0.0, self.monotonic_fn() - t0), 3)
            self.limiter.after_request()
            self._log_record(
                batch_id=batch_id,
                source=self.source,
                interface=self.interface,
                code=sample.code,
                exchange=sample.exchange,
                group=group,
                attempt=attempt,
                params=params,
                started_at=started_at,
                finished_at=finished_at,
                elapsed_s=elapsed_s,
                status=status,
                rows=len(rows) if status in {"OK", "EMPTY", "CONTRACT_ERROR"} else 0,
                columns=columns,
                error=error,
                raw_sha256=raw_sha256,
                raw_bytes=raw_bytes if raw_path else None,
                raw_path=raw_path,
                rate_limited=status == "RATE_LIMITED",
            )
            if status in {"OK", "EMPTY", "CONTRACT_ERROR"}:
                return FetchOutcome(
                    batch_id=batch_id,
                    source=self.source,
                    interface=self.interface,
                    code=sample.code,
                    exchange=sample.exchange,
                    group=group,
                    params=params,
                    started_at=started_at,
                    finished_at=finished_at,
                    elapsed_s=elapsed_s,
                    status=status,
                    rows=len(rows),
                    columns=columns,
                    error=error,
                    raw_payload=payload,
                    raw_sha256=raw_sha256,
                    raw_bytes=raw_bytes,
                    raw_path=raw_path,
                )
            if status == "RATE_LIMITED":
                return FetchOutcome(
                    batch_id=batch_id,
                    source=self.source,
                    interface=self.interface,
                    code=sample.code,
                    exchange=sample.exchange,
                    group=group,
                    params=params,
                    started_at=started_at,
                    finished_at=finished_at,
                    elapsed_s=elapsed_s,
                    status=status,
                    rows=0,
                    columns=[],
                    error=error,
                    rate_limited=True,
                )
            if attempt < max_attempts:
                self.sleeper(self.config.request.transient_retry_backoff_seconds)
                continue
            return FetchOutcome(
                batch_id=batch_id,
                source=self.source,
                interface=self.interface,
                code=sample.code,
                exchange=sample.exchange,
                group=group,
                params=params,
                started_at=started_at,
                finished_at=finished_at,
                elapsed_s=elapsed_s,
                status=status,
                rows=0,
                columns=[],
                error=error,
            )
        raise RuntimeError("unreachable")
