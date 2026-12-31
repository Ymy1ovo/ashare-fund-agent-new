"""Offline dry-run orchestrator for P0-1A Stage 1.

Runs the authorized 12 active ETF samples through Baostock + Sina serial
collectors, parses raw responses, applies quality gates, writes traceable
experiment artifacts and verifies invariants. It never touches the production
database and never calls Eastmoney push2 or Tushare.
"""
from __future__ import annotations

import csv
import hashlib
import json
import time
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Iterable

from app.p0_1a.collectors import (
    CST,
    BaostockCollector,
    RawStore,
    RequestLog,
    SerialRateLimiter,
    SinaCollector,
    ensure_aware,
    iso_time,
    now_cst,
)
from app.p0_1a.config import RuleConfig
from app.p0_1a.models import FetchOutcome, QuarantineEntry, json_safe
from app.p0_1a.parsing import parse_outcome
from app.p0_1a.quality import evaluate_quality, resolve_latest_complete_trading_day

QUALIFIED_COLUMNS = [
    "code", "exchange", "name", "category", "trade_date",
    "baostock_open", "baostock_high", "baostock_low", "baostock_close",
    "baostock_volume_shares", "baostock_amount", "baostock_tradestatus",
    "sina_open", "sina_high", "sina_low", "sina_close",
    "sina_volume_shares", "sina_amount",
    "price_max_abs_diff", "price_max_rel_pct", "volume_abs_diff", "amount_abs_diff",
    "dual_source_validated", "canonical_policy",
]
QUARANTINE_COLUMNS = ["code", "exchange", "name", "trade_date", "rule_id", "reason_code", "detail_json"]
QUARANTINE_SUMMARY_COLUMNS = ["code", "exchange", "name", "rule_id", "reason_code", "count"]
REQUEST_LOG_COLUMNS = [
    "seq", "batch_id", "source", "interface", "code", "exchange", "group", "attempt",
    "params_json", "started_at", "finished_at", "elapsed_s", "status", "rows",
    "columns_json", "error", "raw_sha256", "raw_bytes", "raw_path", "rate_limited",
]
RAW_MANIFEST_COLUMNS = [
    "batch_id", "source", "interface", "code", "exchange", "group",
    "params_json", "started_at", "finished_at", "rows", "raw_sha256", "raw_bytes", "raw_path",
]
COVERAGE_COLUMNS = [
    "code", "exchange", "name", "category", "baostock_status", "sina_status",
    "baostock_raw_rows", "sina_raw_rows", "baostock_parsed_rows", "sina_parsed_rows",
    "baostock_first_date", "baostock_last_date", "sina_first_date", "sina_last_date",
    "scope_dates_baostock", "scope_dates_sina", "union_dates", "common_dates",
    "only_baostock_dates", "only_sina_dates",
    "common_coverage_over_union_pct", "common_coverage_over_longer_source_pct",
    "common_coverage_over_baostock_pct", "common_coverage_over_sina_pct",
    "historical_start_gap_count", "missing_trading_days_baostock", "missing_trading_days_sina",
    "single_source_missing_in_sina", "single_source_missing_in_baostock", "missing_in_both_dates",
    "qualified_days", "qualified_rate_of_common_pct", "quarantined_scope_dates",
    "quarantine_entries", "cutoff_violation_count", "quarantine_reason_counts_json",
]


def _write_csv(path: Path, rows: list[dict[str, Any]], columns: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            clean = {}
            for key in columns:
                value = row.get(key)
                if value is None:
                    clean[key] = ""
                elif isinstance(value, bool):
                    clean[key] = "true" if value else "false"
                elif isinstance(value, (dict, list)):
                    clean[key] = json.dumps(json_safe(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                else:
                    clean[key] = value
            writer.writerow(clean)


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(json_safe(obj), ensure_ascii=False, indent=2)
    path.write_text(text + "\n", encoding="utf-8")


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _file_stat(path: Path) -> dict[str, Any]:
    return {"sha256": _file_sha256(path), "bytes": path.stat().st_size}


def _raw_manifest_row(outcome: FetchOutcome) -> dict[str, Any] | None:
    if not outcome.raw_path:
        return None
    return {
        "batch_id": outcome.batch_id,
        "source": outcome.source,
        "interface": outcome.interface,
        "code": outcome.code,
        "exchange": outcome.exchange,
        "group": outcome.group,
        "params": dict(outcome.params),
        "params_json": json.dumps(outcome.params, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        "started_at": outcome.started_at,
        "finished_at": outcome.finished_at,
        "rows": outcome.rows,
        "raw_sha256": outcome.raw_sha256,
        "raw_bytes": outcome.raw_bytes,
        "raw_path": outcome.raw_path,
    }


def _request_csv_row(record: dict[str, Any]) -> dict[str, Any]:
    row = dict(record)
    row["params_json"] = json.dumps(record.get("params") or {}, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    row["columns_json"] = json.dumps(record.get("columns") or [], ensure_ascii=False, separators=(",", ":"))
    row["rate_limited"] = bool(record.get("rate_limited", False))
    return row


def _request_summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    status_by_source: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    interface_counts: Counter[str] = Counter()
    source_counts: Counter[str] = Counter()
    group_counts: Counter[str] = Counter()
    for rec in records:
        source = str(rec.get("source"))
        status = str(rec.get("status"))
        status_by_source[source][status] += 1
        source_counts[source] += 1
        interface_counts[f"{source}:{rec.get('interface')}"] += 1
        group_counts[str(rec.get("group"))] += 1
    return {
        "total_requests": len(records),
        "by_source": dict(sorted(source_counts.items())),
        "by_source_status": {src: dict(sorted(counts.items())) for src, counts in sorted(status_by_source.items())},
        "by_interface": dict(sorted(interface_counts.items())),
        "by_group": dict(sorted(group_counts.items())),
        "rate_limit_events": sum(1 for r in records if r.get("status") == "RATE_LIMITED"),
        "skipped_after_rate_limit": sum(1 for r in records if r.get("status") == "SKIPPED_RATE_LIMITED"),
        "retry_attempts": sum(max(0, int(r.get("attempt") or 0) - 1) for r in records),
        "eastmoney_push2_calls": sum(1 for r in records if "eastmoney" in str(r.get("source", "")).lower()),
        "tushare_calls": sum(1 for r in records if "tushare" in str(r.get("source", "")).lower()),
    }


def _coverage_row(summary: dict[str, Any]) -> dict[str, Any]:
    return {
        "code": summary["code"],
        "exchange": summary["exchange"],
        "name": summary["name"],
        "category": summary["category"],
        "baostock_status": summary["baostock_status"],
        "sina_status": summary["sina_status"],
        "baostock_raw_rows": summary["baostock_raw_rows"],
        "sina_raw_rows": summary["sina_raw_rows"],
        "baostock_parsed_rows": summary["baostock_parsed_rows"],
        "sina_parsed_rows": summary["sina_parsed_rows"],
        "baostock_first_date": summary["baostock_first_date"],
        "baostock_last_date": summary["baostock_last_date"],
        "sina_first_date": summary["sina_first_date"],
        "sina_last_date": summary["sina_last_date"],
        "scope_dates_baostock": summary["scope_dates_baostock"],
        "scope_dates_sina": summary["scope_dates_sina"],
        "union_dates": summary["union_dates"],
        "common_dates": summary["common_dates"],
        "only_baostock_dates": summary["only_baostock_dates"],
        "only_sina_dates": summary["only_sina_dates"],
        "common_coverage_over_union_pct": summary["common_coverage_over_union_pct"],
        "common_coverage_over_longer_source_pct": summary["common_coverage_over_longer_source_pct"],
        "common_coverage_over_baostock_pct": summary["common_coverage_over_baostock_pct"],
        "common_coverage_over_sina_pct": summary["common_coverage_over_sina_pct"],
        "historical_start_gap_count": summary["historical_start_gap"]["count"],
        "missing_trading_days_baostock": summary["missing_trading_days_baostock"]["count"],
        "missing_trading_days_sina": summary["missing_trading_days_sina"]["count"],
        "single_source_missing_in_sina": summary["single_source_missing_in_sina"]["count"],
        "single_source_missing_in_baostock": summary["single_source_missing_in_baostock"]["count"],
        "missing_in_both_dates": summary["missing_in_both_dates"]["count"],
        "qualified_days": summary["qualified_days"],
        "qualified_rate_of_common_pct": summary["qualified_rate_of_common_pct"],
        "quarantined_scope_dates": summary["quarantined_scope_dates"],
        "quarantine_entries": summary["quarantine_entries"],
        "cutoff_violation_count": summary["cutoff_violation_count"],
        "quarantine_reason_counts_json": json.dumps(
            summary["quarantine_reason_counts"], ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ),
    }


def run_dry_run(
    config: RuleConfig,
    output_dir: Path | str,
    *,
    calendar_dates: Iterable[str],
    run_time: datetime | None = None,
    cutoff: str | None = None,
    batch_id: str | None = None,
    calendar_source: str = "provided",
    calendar_metadata: dict[str, Any] | None = None,
    baostock_api: Any | None = None,
    baostock_pkg_path: str | Path | None = None,
    sina_fetch_fn: Callable[[str], Any] | None = None,
    limiter: SerialRateLimiter | None = None,
    now_fn: Callable[[], datetime] | None = None,
    monotonic_fn: Callable[[], float] | None = None,
    sleeper: Callable[[float], None] | None = None,
    repeat_check_code: str | None = None,
    repeat_check_codes: Iterable[str] | None = None,
) -> dict[str, Any]:
    now_fn = now_fn or now_cst
    monotonic_fn = monotonic_fn or time.monotonic
    sleeper = sleeper or time.sleep
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    calendar_list = sorted({str(d) for d in calendar_dates})
    if not calendar_list:
        raise ValueError("交易日历为空，无法执行 Dry-run")
    calendar_set = set(calendar_list)

    run_time_local = ensure_aware(run_time if run_time is not None else now_fn()).astimezone(CST)
    if cutoff is None:
        resolved_cutoff, cutoff_resolution = resolve_latest_complete_trading_day(
            run_time_local, calendar_list, close_time=config.cutoff.market_close_time
        )
        if resolved_cutoff is None:
            raise ValueError("无法根据交易日历解析最新完整交易日")
        cutoff = resolved_cutoff
    else:
        date.fromisoformat(cutoff)  # validate ISO date
        cutoff_resolution = {
            "cutoff": cutoff,
            "resolution_rule": "explicit_cutoff_argument",
            "run_time": run_time_local.isoformat(timespec="seconds"),
            "close_time": config.cutoff.market_close_time,
            "cutoff_in_calendar": cutoff in calendar_set,
        }
    if batch_id is None:
        batch_id = f"p0_1a_stage1_{run_time_local.strftime('%Y%m%d_%H%M%S')}"

    batch_started_at = iso_time(now_fn())
    raw_store = RawStore(out_dir)
    request_log = RequestLog()
    if limiter is None:
        limiter = SerialRateLimiter(config.request.min_interval_seconds, clock=monotonic_fn, sleeper=sleeper)
    baostock_collector = BaostockCollector(
        config,
        raw_store,
        request_log,
        limiter,
        api=baostock_api,
        baostock_pkg_path=baostock_pkg_path,
        now_fn=now_fn,
        monotonic_fn=monotonic_fn,
        sleeper=sleeper,
    )
    sina_collector = SinaCollector(
        config,
        raw_store,
        request_log,
        limiter,
        fetch_fn=sina_fetch_fn,
        now_fn=now_fn,
        monotonic_fn=monotonic_fn,
        sleeper=sleeper,
    )

    qualified_rows: list[dict[str, Any]] = []
    quarantine_entries: list[QuarantineEntry] = []
    per_etf: list[dict[str, Any]] = []
    raw_manifest_rows: list[dict[str, Any]] = []
    main_parsed: dict[str, tuple[Any, Any]] = {}
    repeat_result: dict[str, Any] | None = None

    def _run_repeat_sample(repeat_sample: Any) -> dict[str, Any]:
        nonlocal raw_manifest_rows
        bs_repeat_out = baostock_collector.fetch_history(
            repeat_sample,
            start_date=config.history_start_date,
            end_date=cutoff,
            batch_id=batch_id,
            group="repeat_check",
        )
        bs_repeat = parse_outcome(bs_repeat_out)
        raw_row = _raw_manifest_row(bs_repeat_out)
        if raw_row:
            raw_manifest_rows.append(raw_row)

        sina_repeat_out = sina_collector.fetch_history(
            repeat_sample,
            start_date=config.history_start_date,
            end_date=cutoff,
            batch_id=batch_id,
            group="repeat_check",
        )
        sina_repeat = parse_outcome(sina_repeat_out)
        raw_row = _raw_manifest_row(sina_repeat_out)
        if raw_row:
            raw_manifest_rows.append(raw_row)

        main_bs, main_sina = main_parsed[repeat_sample.code]
        source_comparison: dict[str, Any] = {}
        for source_name, main_data, repeat_data, repeat_outcome in (
            ("baostock", main_bs, bs_repeat, bs_repeat_out),
            ("sina", main_sina, sina_repeat, sina_repeat_out),
        ):
            same_content = bool(
                main_data.content_sha256
                and repeat_data.content_sha256
                and main_data.content_sha256 == repeat_data.content_sha256
            )
            same_raw = bool(main_data.raw_sha256 and repeat_data.raw_sha256 and main_data.raw_sha256 == repeat_data.raw_sha256)
            source_comparison[source_name] = {
                "main_status": main_data.status,
                "repeat_status": repeat_data.status,
                "repeat_request_status": repeat_outcome.status,
                "main_content_sha256": main_data.content_sha256,
                "repeat_content_sha256": repeat_data.content_sha256,
                "same_content_sha256": same_content,
                "main_raw_sha256": main_data.raw_sha256,
                "repeat_raw_sha256": repeat_data.raw_sha256,
                "same_raw_sha256": same_raw,
                "repeat_raw_path": repeat_outcome.raw_path,
            }
        return {
            "code": repeat_sample.code,
            "sources": source_comparison,
            "content_hash_consistent_both_sources": all(
                source_comparison[s]["same_content_sha256"] for s in ("baostock", "sina")
            ),
        }

    try:
        baostock_collector.connect(batch_id)
        for sample in config.samples:
            bs_outcome = baostock_collector.fetch_history(
                sample,
                start_date=config.history_start_date,
                end_date=cutoff,
                batch_id=batch_id,
                group="main",
            )
            bs_parsed = parse_outcome(bs_outcome)
            raw_row = _raw_manifest_row(bs_outcome)
            if raw_row:
                raw_manifest_rows.append(raw_row)

            sina_outcome = sina_collector.fetch_history(
                sample,
                start_date=config.history_start_date,
                end_date=cutoff,
                batch_id=batch_id,
                group="main",
            )
            sina_parsed = parse_outcome(sina_outcome)
            raw_row = _raw_manifest_row(sina_outcome)
            if raw_row:
                raw_manifest_rows.append(raw_row)

            main_parsed[sample.code] = (bs_parsed, sina_parsed)
            result = evaluate_quality(
                sample,
                bs_parsed,
                sina_parsed,
                calendar_dates=calendar_list,
                cutoff=cutoff,
                run_time=run_time_local,
                thresholds=config.thresholds,
                close_time=config.cutoff.market_close_time,
            )
            qualified_rows.extend(result.qualified_rows)
            quarantine_entries.extend(result.quarantine_entries)
            per_etf.append(result.summary)

        if repeat_check_codes is not None:
            repeat_codes = [str(c).strip() for c in repeat_check_codes if str(c).strip()]
            repeat_results: dict[str, Any] = {}
            for repeat_code in repeat_codes:
                repeat_sample = next((s for s in config.samples if s.code == repeat_code), None)
                if repeat_sample is None:
                    repeat_results[repeat_code] = {
                        "code": repeat_code,
                        "error": "repeat_check_code not in authorized samples",
                        "content_hash_consistent_both_sources": False,
                    }
                else:
                    repeat_results[repeat_code] = _run_repeat_sample(repeat_sample)
            repeat_result = {
                "codes": repeat_codes,
                "results": repeat_results,
                "all_content_hash_consistent": bool(repeat_codes) and all(
                    item.get("content_hash_consistent_both_sources") is True for item in repeat_results.values()
                ),
            }
        elif repeat_check_code:
            repeat_sample = next((s for s in config.samples if s.code == repeat_check_code), None)
            if repeat_sample is None:
                repeat_result = {
                    "code": repeat_check_code,
                    "error": "repeat_check_code not in authorized samples",
                    "content_hash_consistent_both_sources": False,
                }
            else:
                repeat_result = _run_repeat_sample(repeat_sample)
    finally:
        baostock_collector.close(batch_id)

    batch_finished_at = iso_time(now_fn())
    qualified_rows.sort(key=lambda r: (str(r["code"]), str(r["trade_date"])))
    quarantine_entries.sort(key=lambda e: (e.code, e.trade_date, e.rule_id, e.reason_code))
    raw_manifest_rows.sort(key=lambda r: (r["source"], r["code"], r["group"], r["raw_path"]))
    request_records = sorted(request_log.records, key=lambda r: int(r.get("seq", 0)))

    # ----- Invariant checks (fail loudly rather than silently publishing bad data) -----
    qualified_keys = [(str(r["code"]), str(r["trade_date"])) for r in qualified_rows]
    if len(set(qualified_keys)) != len(qualified_keys):
        raise AssertionError("合格数据集存在重复 (code, trade_date)")
    quarantine_keys = {(e.code, e.trade_date) for e in quarantine_entries if e.code and e.trade_date}
    overlap = set(qualified_keys) & quarantine_keys
    if overlap:
        raise AssertionError(f"隔离数据进入合格数据集: {sorted(overlap)[:5]}")
    for row in qualified_rows:
        if row.get("dual_source_validated") is not True:
            raise AssertionError("合格行缺少双源验证标记")
        if str(row["trade_date"]) > cutoff:
            raise AssertionError(f"合格行超过 cutoff: {row['code']} {row['trade_date']}")
        for prefix in ("baostock", "sina"):
            if str(row[f"{prefix}_volume_shares"]) in {"0", "-0"} or str(row[f"{prefix}_amount"]) in {"0", "-0"}:
                raise AssertionError(f"合格行包含零量/零额: {row['code']} {row['trade_date']}")
    accounting: dict[str, dict[str, Any]] = {}
    for summary in per_etf:
        lhs = int(summary["qualified_days"]) + int(summary["quarantined_scope_dates"])
        rhs = int(summary["union_dates"])
        accounting[summary["code"]] = {"qualified_plus_quarantined": lhs, "union_dates": rhs, "equal": lhs == rhs}
        if lhs != rhs:
            raise AssertionError(f"日期账目不守恒: {summary['code']} {lhs} != {rhs}")
    raw_integrity_checked = 0
    for row in raw_manifest_rows:
        full_path = out_dir / row["raw_path"]
        if not full_path.exists():
            raise AssertionError(f"原始响应文件缺失: {row['raw_path']}")
        if _file_sha256(full_path) != row["raw_sha256"]:
            raise AssertionError(f"原始响应 SHA256 不一致: {row['raw_path']}")
        raw_integrity_checked += 1
    for rec in request_records:
        if rec.get("source") not in {"baostock", "sina"}:
            raise AssertionError(f"出现未授权来源请求: {rec.get('source')}")

    # ----- Aggregate totals and summaries -----
    reason_totals: Counter[str] = Counter()
    reason_by_etf: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for summary in per_etf:
        for reason, count in summary["quarantine_reason_counts"].items():
            reason_totals[reason] += int(count)
            reason_by_etf[reason].append({"code": summary["code"], "count": int(count)})

    total_common = sum(int(s["common_dates"]) for s in per_etf)
    total_union = sum(int(s["union_dates"]) for s in per_etf)
    baostock_success = sum(1 for s in per_etf if s["baostock_status"] == "OK" and int(s["baostock_parsed_rows"]) > 0)
    sina_success = sum(1 for s in per_etf if s["sina_status"] == "OK" and int(s["sina_parsed_rows"]) > 0)
    totals = {
        "etf_count": len(per_etf),
        "baostock_success_count": baostock_success,
        "sina_success_count": sina_success,
        "baostock_success_rate_pct": round(baostock_success / len(per_etf) * 100.0, 4) if per_etf else None,
        "sina_success_rate_pct": round(sina_success / len(per_etf) * 100.0, 4) if per_etf else None,
        "total_common_dates": total_common,
        "total_union_dates": total_union,
        "overall_common_coverage_over_union_pct": round(total_common / total_union * 100.0, 4) if total_union else None,
        "total_qualified_days": len(qualified_rows),
        "total_quarantined_scope_dates": sum(int(s["quarantined_scope_dates"]) for s in per_etf),
        "total_quarantine_entries": len(quarantine_entries),
        "total_cutoff_violation_dates": sum(int(s["cutoff_violation_count"]) for s in per_etf),
        "total_historical_start_gap_dates": sum(int(s["historical_start_gap"]["count"]) for s in per_etf),
        "total_missing_trading_days_baostock": sum(int(s["missing_trading_days_baostock"]["count"]) for s in per_etf),
        "total_missing_trading_days_sina": sum(int(s["missing_trading_days_sina"]["count"]) for s in per_etf),
        "total_missing_in_both_dates": sum(int(s["missing_in_both_dates"]["count"]) for s in per_etf),
        "reason_totals": dict(sorted(reason_totals.items())),
        "reason_by_etf": {k: sorted(v, key=lambda x: x["code"]) for k, v in sorted(reason_by_etf.items())},
        "forward_filled_rows": 0,
        "imputed_zero_rows": 0,
        "silent_source_selected_rows": 0,
    }

    quarantine_csv_rows = [e.to_row() for e in quarantine_entries]
    quarantine_summary_counter: Counter[tuple[str, str, str, str, str]] = Counter()
    for entry in quarantine_entries:
        quarantine_summary_counter[(entry.code, entry.exchange, entry.name, entry.rule_id, entry.reason_code)] += 1
    quarantine_summary_rows = [
        {"code": code, "exchange": exchange, "name": name, "rule_id": rule_id, "reason_code": reason_code, "count": count}
        for (code, exchange, name, rule_id, reason_code), count in sorted(quarantine_summary_counter.items())
    ]
    coverage_rows = [_coverage_row(s) for s in per_etf]
    request_csv_rows = [_request_csv_row(r) for r in request_records]
    request_summary = _request_summary(request_records)
    invariants = {
        "qualified_and_quarantine_disjoint": True,
        "qualified_unique_code_date": True,
        "qualified_rows_dual_source": True,
        "qualified_rows_within_cutoff": True,
        "qualified_rows_no_zero_volume_or_amount": True,
        "date_accounting_equal": all(v["equal"] for v in accounting.values()),
        "date_accounting_by_etf": accounting,
        "raw_files_sha256_verified_count": raw_integrity_checked,
        "raw_files_sha256_all_match": True,
        "forward_filled_rows": 0,
        "imputed_zero_rows": 0,
        "silent_source_selected_rows": 0,
        "invariants_passed": True,
    }
    constraints = {
        "production_database_written": False,
        "production_code_modified": False,
        "eastmoney_push2_called": False,
        "tushare_called": False,
        "aux_adjusted_qfq_hfq_collected": False,
        "delisted_etf_collected": False,
        "full_market_collected": False,
        "production_dependencies_installed": False,
    }

    # ----- Write data artifacts -----
    artifact_paths: dict[str, Path] = {
        "qualified_daily.csv": out_dir / "qualified_daily.csv",
        "quarantine_manifest.csv": out_dir / "quarantine_manifest.csv",
        "quarantine_reason_summary.csv": out_dir / "quarantine_reason_summary.csv",
        "coverage_summary.csv": out_dir / "coverage_summary.csv",
        "request_log.csv": out_dir / "request_log.csv",
        "raw_manifest.csv": out_dir / "raw_manifest.csv",
        "raw_manifest.json": out_dir / "raw_manifest.json",
    }
    _write_csv(artifact_paths["qualified_daily.csv"], qualified_rows, QUALIFIED_COLUMNS)
    _write_csv(artifact_paths["quarantine_manifest.csv"], quarantine_csv_rows, QUARANTINE_COLUMNS)
    _write_csv(artifact_paths["quarantine_reason_summary.csv"], quarantine_summary_rows, QUARANTINE_SUMMARY_COLUMNS)
    _write_csv(artifact_paths["coverage_summary.csv"], coverage_rows, COVERAGE_COLUMNS)
    _write_csv(artifact_paths["request_log.csv"], request_csv_rows, REQUEST_LOG_COLUMNS)
    _write_csv(artifact_paths["raw_manifest.csv"], raw_manifest_rows, RAW_MANIFEST_COLUMNS)
    _write_json(artifact_paths["raw_manifest.json"], raw_manifest_rows)
    file_hashes = {name: _file_stat(path) for name, path in artifact_paths.items()}
    raw_total_bytes = sum(int(r.get("raw_bytes") or 0) for r in raw_manifest_rows)

    summary: dict[str, Any] = {
        "stage": config.stage,
        "batch_id": batch_id,
        "config_version": config.config_version,
        "rule_version": config.rule_version,
        "started_at": batch_started_at,
        "finished_at": batch_finished_at,
        "cutoff": cutoff,
        "cutoff_resolution": cutoff_resolution,
        "calendar": {
            "source": calendar_source,
            "min_date": calendar_list[0],
            "max_date": calendar_list[-1],
            "date_count": len(calendar_list),
            "metadata": calendar_metadata or {},
        },
        "request_limiter": {
            "min_interval_seconds": limiter.min_interval_seconds,
            "serial": True,
            "wait_count": len(limiter.sleep_calls),
            "total_slept_seconds": round(float(limiter.total_slept), 4),
            "sleep_calls": [round(float(x), 4) for x in limiter.sleep_calls],
        },
        "config": config.metadata(),
        "totals": totals,
        "per_etf": per_etf,
        "repeat_consistency": repeat_result,
        "request_summary": request_summary,
        "invariants": invariants,
        "constraints": constraints,
        "data_quality_gate": {
            "qualified_dataset_rule": "both sources present, structurally valid, non-zero volume/amount, all PRICE/VOL/AMT/DATE/SUSP/CUT/OHLC gates passed",
            "quarantine_dataset_rule": "any failed rule -> isolated; never forward-filled, never zero-imputed, never silently source-selected",
            "canonical_policy": config.quality["canonical_policy"],
        },
        "output_files": file_hashes,
        "raw_paths_note": "raw_path in raw_manifest is relative to this output directory; raw_sha256 is SHA256 of canonical uncompressed raw JSON bytes",
    }
    summary_path = out_dir / "dry_run_summary.json"
    _write_json(summary_path, summary)
    summary_stat = _file_stat(summary_path)
    all_file_stats = dict(file_hashes)
    all_file_stats["dry_run_summary.json"] = summary_stat
    batch_manifest = {
        "batch_id": batch_id,
        "stage": config.stage,
        "started_at": batch_started_at,
        "finished_at": batch_finished_at,
        "config_version": config.config_version,
        "rule_version": config.rule_version,
        "cutoff": cutoff,
        "cutoff_resolution": cutoff_resolution,
        "calendar_source": calendar_source,
        "samples": [
            {"code": s.code, "exchange": s.exchange, "name": s.name, "category": s.category}
            for s in config.samples
        ],
        "sources": {
            "baostock": {
                "role": "primary", "interface": config.sources["baostock"]["interface"],
                "adjustflag_core": config.sources["baostock"]["adjustflag_core"],
                "aux_adjusted": False,
            },
            "sina": {"role": "secondary", "interface": config.sources["sina"]["interface"]},
            "eastmoney_push2": {"enabled": False},
            "tushare": {"enabled": False},
        },
        "request_summary": request_summary,
        "raw_summary": {
            "raw_object_count": len(raw_manifest_rows),
            "raw_total_bytes": raw_total_bytes,
            "raw_manifest_sha256": file_hashes["raw_manifest.csv"]["sha256"],
            "raw_manifest_json_sha256": file_hashes["raw_manifest.json"]["sha256"],
            "raw_files_integrity_verified": raw_integrity_checked,
            "raw_files_sha256_all_match": True,
        },
        "dataset_summary": {
            "qualified_days": len(qualified_rows),
            "quarantined_scope_dates": sum(int(s["quarantined_scope_dates"]) for s in per_etf),
            "quarantine_entries": len(quarantine_entries),
            "quarantine_manifest_sha256": file_hashes["quarantine_manifest.csv"]["sha256"],
            "qualified_dataset_sha256": file_hashes["qualified_daily.csv"]["sha256"],
        },
        "invariants": invariants,
        "files": all_file_stats,
        "batch_manifest_note": "batch_manifest.json itself is excluded from files to avoid recursive self-hash",
    }
    _write_json(out_dir / "batch_manifest.json", batch_manifest)
    summary["batch_manifest_path"] = "batch_manifest.json"
    return summary
