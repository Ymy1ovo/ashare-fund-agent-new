"""CLI: P0-1A Stage 2B 100-ETF shadow validation (offline experiment).

Retains all 50 Stage 2A samples and their committed baseline artifacts unchanged,
collects only the 50 newly authorized active ETFs with the unchanged Baostock +
Sina serial collectors/quality gate, runs repeat hash checks on 12 new samples
covering all 6 categories, and writes combined 100-ETF analysis artifacts plus
Stage 2A baseline comparison. No production DB write, no rule/threshold change,
no Eastmoney push2 / Tushare.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import sqlite3
import sys
from collections import Counter
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.p0_1a.collectors import CST, ensure_aware, now_cst  # noqa: E402
from app.p0_1a.config import DEFAULT_STAGE2B_CONFIG_PATH, load_stage2b_config  # noqa: E402
from app.p0_1a.pipeline import (  # noqa: E402
    COVERAGE_COLUMNS,
    QUALIFIED_COLUMNS,
    QUARANTINE_COLUMNS,
    QUARANTINE_SUMMARY_COLUMNS,
    RAW_MANIFEST_COLUMNS,
    run_dry_run,
)
from app.p0_1a.quality import resolve_latest_complete_trading_day  # noqa: E402
from app.p0_1a.stage2a_analysis import (  # noqa: E402
    build_category_summary_with_requests,
    build_per_etf_metrics,
    build_request_timing_summary,
    write_csv,
    write_json,
)
from app.p0_1a.stage2b_analysis import (  # noqa: E402
    aggregate_totals,
    build_baseline_preservation,
    split_zero_anomalies,
    summarize_date_gaps,
    summarize_price_conflicts,
    summarize_request_log,
    summarize_suspension,
    validate_request_consistency,
)

DEFAULT_STAGE2A_EVIDENCE = PROJECT_ROOT / "reports" / "evidence" / "p0_1a_stage2a_50_shadow"
DEFAULT_STAGE2B_SELECTION = PROJECT_ROOT / "reports" / "evidence" / "p0_1a_stage2b_100_shadow" / "sample_selection" / "samples_100_selection.json"
DEFAULT_REPEAT_CODES = "510310,159919,512500,512000,159865,515790,513330,159632,518850,511090,511180,159981"
BASELINE_COMPARE_FIELDS = (
    "etf_count", "baostock_success_count", "sina_success_count",
    "total_common_dates", "total_union_dates", "total_qualified_days",
    "total_quarantined_scope_dates", "total_quarantine_entries",
    "total_cutoff_violation_dates", "total_historical_start_gap_dates",
    "total_missing_trading_days_baostock", "total_missing_trading_days_sina",
    "total_missing_in_both_dates", "reason_totals",
)


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _file_stat(path: Path) -> dict[str, Any]:
    return {"sha256": _file_sha256(path), "bytes": path.stat().st_size}


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _read_csv_gz(path: Path) -> list[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _parse_run_time(raw: str | None) -> datetime:
    if not raw:
        return now_cst()
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    return ensure_aware(datetime.fromisoformat(text)).astimezone(CST)


def load_calendar_readonly(database_path: Path) -> tuple[list[str], dict[str, Any]]:
    resolved = database_path.resolve()
    if not resolved.exists():
        raise FileNotFoundError(f"交易日历数据库不存在: {resolved}")
    stat_before = resolved.stat()
    conn = sqlite3.connect("file:" + resolved.as_posix() + "?mode=ro", uri=True)
    try:
        rows = conn.execute("SELECT trade_date FROM trade_calendar ORDER BY trade_date").fetchall()
    finally:
        conn.close()
    stat_after = resolved.stat()
    dates = sorted({str(row[0]) for row in rows if row and row[0]})
    return dates, {
        "database_path": resolved.as_posix(), "table": "trade_calendar",
        "sqlite_mode": "ro", "row_count": len(dates),
        "stat_before": {"size": stat_before.st_size, "mtime_ns": stat_before.st_mtime_ns},
        "stat_after": {"size": stat_after.st_size, "mtime_ns": stat_after.st_mtime_ns},
        "mtime_unchanged": stat_before.st_mtime_ns == stat_after.st_mtime_ns,
    }


def verify_sha256sums(directory: Path) -> dict[str, Any]:
    sums_path = directory / "SHA256SUMS.txt"
    if not sums_path.exists():
        raise FileNotFoundError(f"缺少 SHA256SUMS.txt: {sums_path}")
    checked = 0
    matched = 0
    mismatches: list[dict[str, str]] = []
    for line in sums_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        expected, rel = line.split("  ", 1)
        checked += 1
        p = directory / rel
        if not p.exists():
            mismatches.append({"path": rel, "expected": expected, "actual": "MISSING"})
            continue
        actual = _file_sha256(p)
        if actual == expected:
            matched += 1
        else:
            mismatches.append({"path": rel, "expected": expected, "actual": actual})
    if mismatches:
        raise RuntimeError(f"SHA256SUMS 校验失败: {mismatches[:5]}")
    return {"sums_file": sums_path.as_posix(), "checked_files": checked, "matched_files": matched, "mismatches": mismatches, "all_match": checked == matched}


def _write_focus_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    write_csv(path, rows)


def main() -> int:
    parser = argparse.ArgumentParser(description="P0-1A Stage 2B 100-ETF shadow validation")
    parser.add_argument("--config", default=str(DEFAULT_STAGE2B_CONFIG_PATH))
    parser.add_argument("--stage2a-evidence", default=str(DEFAULT_STAGE2A_EVIDENCE))
    parser.add_argument("--sample-selection-json", default=str(DEFAULT_STAGE2B_SELECTION))
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--database", default=str(PROJECT_ROOT / "data" / "fund_agent.db"))
    parser.add_argument("--run-at", default=None)
    parser.add_argument("--batch-id", default=None)
    parser.add_argument("--baostock-pkg-path", default=None)
    parser.add_argument("--repeat-codes", default=DEFAULT_REPEAT_CODES)
    args = parser.parse_args()

    config = load_stage2b_config(args.config)
    old_codes = [s.code for s in config.samples[:50]]
    new_codes = [s.code for s in config.samples[50:]]
    new_samples = config.samples[50:]
    old_codes_set = set(old_codes)
    new_codes_set = set(new_codes)

    baseline_dir = Path(args.stage2a_evidence).resolve()
    baseline_verification = verify_sha256sums(baseline_dir)
    baseline_summary = json.loads((baseline_dir / "dry_run_summary.json").read_text(encoding="utf-8"))
    baseline_per_etf_map = {str(p["code"]): p for p in baseline_summary.get("per_etf", [])}
    if set(baseline_per_etf_map) != old_codes_set:
        raise RuntimeError("Stage 2A 基准样本与 Stage 2B 保留名单不一致")
    baseline_per_etf = [baseline_per_etf_map[c] for c in old_codes]
    baseline_quarantine_rows = _read_csv(baseline_dir / "quarantine_manifest.csv")
    baseline_qualified_rows = _read_csv_gz(baseline_dir / "qualified_daily.csv.gz")
    baseline_request_rows = _read_csv(baseline_dir / "request_log.csv")
    baseline_raw_manifest_rows = _read_csv(baseline_dir / "raw_manifest.csv")
    baseline_coverage_rows = _read_csv(baseline_dir / "coverage_summary.csv")

    selection_payload = json.loads(Path(args.sample_selection_json).read_text(encoding="utf-8"))
    selection_samples = selection_payload.get("samples", [])
    if len(selection_samples) != 100:
        raise RuntimeError("样本选择 JSON 不是 100 只")
    selection_by_code = {str(s["code"]): s for s in selection_samples}
    if set(selection_by_code) != old_codes_set | new_codes_set:
        raise RuntimeError("样本选择名单与 Stage 2B 配置不一致")
    ipo_map = {
        str(s["code"]): str(s.get("baostock_ipo_date") or s.get("listing_date_hint") or "")
        for s in selection_samples
    }

    calendar_dates, calendar_metadata = load_calendar_readonly(Path(args.database))
    run_time = _parse_run_time(args.run_at)
    resolved_cutoff, cutoff_check = resolve_latest_complete_trading_day(
        run_time, calendar_dates, close_time=config.cutoff.market_close_time
    )
    if resolved_cutoff is None:
        raise RuntimeError("无法解析最新完整交易日")
    baseline_cutoff = str(baseline_summary["cutoff"])
    if resolved_cutoff != baseline_cutoff:
        raise RuntimeError(
            f"Stage 2B 解析 cutoff={resolved_cutoff} 与 Stage 2A 基准 cutoff={baseline_cutoff} 不一致；"
            "请勿混用不同截止日，需先明确跨 cutoff 处理方案"
        )
    batch_id = args.batch_id or f"p0_1a_stage2b_{run_time.strftime('%Y%m%d_%H%M%S')}"
    run_dir = Path(args.output_dir) if args.output_dir else PROJECT_ROOT / "data" / "experiments" / "p0_1a_stage2b" / batch_id
    run_dir.mkdir(parents=True, exist_ok=True)
    new_collection_dir = run_dir / "new50_collection"
    repeat_codes = [c.strip() for c in args.repeat_codes.split(",") if c.strip()]
    if len(repeat_codes) < 10:
        raise RuntimeError("repeat_codes 至少需要 10 只")
    unknown_repeat = [c for c in repeat_codes if c not in new_codes_set]
    if unknown_repeat:
        raise RuntimeError(f"repeat_codes 含非新增样本: {unknown_repeat}")

    new_config = replace(config, samples=tuple(new_samples))
    new_summary = run_dry_run(
        new_config,
        new_collection_dir,
        calendar_dates=calendar_dates,
        run_time=run_time,
        batch_id=batch_id,
        calendar_source=f"{Path(args.database).resolve().as_posix()}::trade_calendar (sqlite mode=ro)",
        calendar_metadata=calendar_metadata,
        baostock_pkg_path=args.baostock_pkg_path,
        repeat_check_codes=repeat_codes,
    )
    if str(new_summary["cutoff"]) != baseline_cutoff:
        raise RuntimeError(f"新批次 cutoff={new_summary['cutoff']} 与基准 {baseline_cutoff} 不一致")

    new_per_etf_map = {str(p["code"]): p for p in new_summary.get("per_etf", [])}
    if set(new_per_etf_map) != new_codes_set:
        raise RuntimeError("Stage 2B 新采集样本与配置不一致")
    new_per_etf = [new_per_etf_map[c] for c in new_codes]
    new_quarantine_rows = _read_csv(new_collection_dir / "quarantine_manifest.csv")
    new_qualified_rows = _read_csv(new_collection_dir / "qualified_daily.csv")
    new_request_rows = _read_csv(new_collection_dir / "request_log.csv")
    new_raw_manifest_rows = _read_csv(new_collection_dir / "raw_manifest.csv")
    new_coverage_rows = _read_csv(new_collection_dir / "coverage_summary.csv")

    request_summary_new50 = summarize_request_log(new_request_rows)
    request_validation = validate_request_consistency(
        new_request_rows,
        new_raw_manifest_rows,
        new_summary,
        repeat_consistency=new_summary.get("repeat_consistency"),
    )
    if not request_validation["all_consistent"]:
        raise AssertionError(f"Stage 2B 请求统计不一致: {request_validation['errors']}")
    baseline_agg = aggregate_totals(baseline_per_etf)
    baseline_mismatches = {
        k: {"aggregated": baseline_agg.get(k), "pipeline_totals": baseline_summary["totals"].get(k)}
        for k in BASELINE_COMPARE_FIELDS if baseline_agg.get(k) != baseline_summary["totals"].get(k)
    }
    if baseline_mismatches:
        raise AssertionError(f"Stage 2A 基准聚合与原始 totals 不一致: {baseline_mismatches}")
    new_agg = aggregate_totals(new_per_etf)
    new_mismatches = {
        k: {"aggregated": new_agg.get(k), "pipeline_totals": new_summary["totals"].get(k)}
        for k in BASELINE_COMPARE_FIELDS if new_agg.get(k) != new_summary["totals"].get(k)
    }
    if new_mismatches:
        raise AssertionError(f"Stage 2B 新批次聚合与原始 totals 不一致: {new_mismatches}")

    combined_per_etf = baseline_per_etf + new_per_etf
    combined_totals = aggregate_totals(combined_per_etf)
    combined_quarantine_rows = baseline_quarantine_rows + new_quarantine_rows
    combined_qualified_rows = sorted(
        baseline_qualified_rows + new_qualified_rows,
        key=lambda r: (str(r["code"]), str(r["trade_date"])),
    )
    # Invariants: unique code-date, disjoint qualified vs quarantine, date accounting.
    qkeys = [(r["code"], r["trade_date"]) for r in combined_qualified_rows]
    if len(set(qkeys)) != len(qkeys):
        raise AssertionError("合并合格集存在重复 code+trade_date")
    quar_keys = {(r["code"], r["trade_date"]) for r in combined_quarantine_rows if r.get("code") and r.get("trade_date")}
    overlap = set(qkeys) & quar_keys
    if overlap:
        raise AssertionError(f"合并后合格与隔离重叠: {sorted(overlap)[:5]}")
    for p in combined_per_etf:
        if int(p["qualified_days"]) + int(p["quarantined_scope_dates"]) != int(p["union_dates"]):
            raise AssertionError(f"日期账目不守恒: {p['code']}")
    # Verify new raw files against new raw manifest.
    new_raw_files_checked = 0
    for row in new_raw_manifest_rows:
        full = new_collection_dir / row["raw_path"]
        if not full.exists() or _file_sha256(full) != row["raw_sha256"]:
            raise AssertionError(f"新批次原始响应缺失或哈希不一致: {row['raw_path']}")
        new_raw_files_checked += 1
    if not new_summary.get("repeat_consistency", {}).get("all_content_hash_consistent"):
        raise AssertionError("Stage 2B 重复采集一致性未全部通过")

    stage1_codes = [s.code for s in config.samples if getattr(s, "code") in {
        "510300", "510500", "159915", "512480", "512880", "515030", "513100", "513050", "518880", "159934", "511010", "511260"
    }]
    all_request_rows = baseline_request_rows + new_request_rows
    per_etf_metrics = build_per_etf_metrics({"per_etf": combined_per_etf}, all_request_rows, stage1_codes)
    seq_by_code = {s.code: idx + 1 for idx, s in enumerate(config.samples)}
    for row in per_etf_metrics:
        code = str(row["code"])
        row["seq"] = seq_by_code[code]
        row["sample_group"] = "stage2a_retained" if code in old_codes_set else "stage2b_new"
        row["is_stage2a_retained"] = code in old_codes_set
        row["is_stage2b_new"] = code in new_codes_set
        row["selection_reason"] = str(selection_by_code[code].get("selection_reason", ""))
    per_etf_metrics.sort(key=lambda r: int(r["seq"]))
    old_metrics = [r for r in per_etf_metrics if r["sample_group"] == "stage2a_retained"]
    new_metrics = [r for r in per_etf_metrics if r["sample_group"] == "stage2b_new"]

    category_100 = build_category_summary_with_requests(per_etf_metrics, all_request_rows)
    category_stage2a = build_category_summary_with_requests(old_metrics, baseline_request_rows)
    category_new50 = build_category_summary_with_requests(new_metrics, new_request_rows)
    request_timing_baseline = build_request_timing_summary(baseline_request_rows)
    request_timing_new = build_request_timing_summary(new_request_rows)

    baseline_preservation = build_baseline_preservation(baseline_per_etf, combined_per_etf)
    if not baseline_preservation or not all(r.get("identical_core_metrics") for r in baseline_preservation):
        raise AssertionError("Stage 2A 50 只基准保留校验未全部一致")

    zero_base = split_zero_anomalies(baseline_quarantine_rows)
    zero_new = split_zero_anomalies(new_quarantine_rows)
    zero_combined = split_zero_anomalies(combined_quarantine_rows)
    susp_base = summarize_suspension(baseline_quarantine_rows)
    susp_new = summarize_suspension(new_quarantine_rows)
    susp_combined = summarize_suspension(combined_quarantine_rows)
    price_base = summarize_price_conflicts(baseline_quarantine_rows)
    price_new = summarize_price_conflicts(new_quarantine_rows)
    price_combined = summarize_price_conflicts(combined_quarantine_rows)
    gaps_base = summarize_date_gaps(baseline_quarantine_rows, baseline_per_etf, ipo_map)
    gaps_new = summarize_date_gaps(new_quarantine_rows, new_per_etf, ipo_map)
    gaps_combined = summarize_date_gaps(combined_quarantine_rows, combined_per_etf, ipo_map)

    # Combined manifests / summaries.
    combined_coverage_rows = []
    for row in baseline_coverage_rows + new_coverage_rows:
        item = dict(row)
        item["sample_group"] = "stage2a_retained" if item["code"] in old_codes_set else "stage2b_new"
        item["seq"] = seq_by_code.get(item["code"], 0)
        combined_coverage_rows.append(item)
    combined_coverage_rows.sort(key=lambda r: int(r.get("seq") or 0))
    combined_coverage_columns = COVERAGE_COLUMNS + ["seq", "sample_group"]
    combined_raw_manifest = []
    for row in baseline_raw_manifest_rows:
        item = dict(row)
        item["archive_stage"] = "stage2a_50_baseline"
        item["archive_file"] = "reports/evidence/p0_1a_stage2a_50_shadow/raw_responses.tar.gz"
        combined_raw_manifest.append(item)
    for row in new_raw_manifest_rows:
        item = dict(row)
        item["archive_stage"] = "stage2b_new50_collection"
        item["archive_file"] = "reports/evidence/p0_1a_stage2b_100_shadow/raw_responses_new50.tar.gz"
        combined_raw_manifest.append(item)
    combined_raw_manifest.sort(key=lambda r: (str(r.get("archive_stage")), str(r.get("source")), str(r.get("code")), str(r.get("group")), str(r.get("raw_path"))))
    raw_100_columns = RAW_MANIFEST_COLUMNS + ["archive_stage", "archive_file"]
    quarantine_summary_counter: Counter[tuple[str, str, str, str, str]] = Counter()
    for row in combined_quarantine_rows:
        quarantine_summary_counter[(row["code"], row["exchange"], row["name"], row["rule_id"], row["reason_code"])] += 1
    quarantine_summary_100 = [
        {"code": code, "exchange": exchange, "name": name, "rule_id": rule_id, "reason_code": reason_code, "count": count}
        for (code, exchange, name, rule_id, reason_code), count in sorted(quarantine_summary_counter.items())
    ]

    # Detail focus CSV files.
    zero_focus_rows = []
    for label, payload in (("known_szse_supplier_pattern", zero_combined["known_szse_supplier_pattern"]), ("new_zero_anomaly", zero_combined["new_zero_anomalies"])):
        for item in payload["items"]:
            zero_focus_rows.append({
                "classification": label, "code": item["code"], "exchange": item["exchange"],
                "name": item["name"], "trade_date": item["trade_date"],
                "reasons_json": json.dumps(item["reasons"], ensure_ascii=False, sort_keys=True, separators=(",", ":")),
                "details_json": json.dumps(item["details"], ensure_ascii=False, sort_keys=True, separators=(",", ":")),
            })
    zero_focus_rows.sort(key=lambda r: (r["classification"], r["code"], r["trade_date"]))
    susp_focus_rows = []
    for key in ("suspended_status_conflict", "suspended_no_trade_isolated"):
        for item in susp_combined[key]["items"]:
            susp_focus_rows.append({
                "reason_code": key.upper(), "code": item["code"], "exchange": item["exchange"],
                "name": item["name"], "trade_date": item["trade_date"], "rule_id": item["rule_id"],
                "details_json": json.dumps(item["details"], ensure_ascii=False, sort_keys=True, separators=(",", ":")),
            })
    price_focus_rows = [{
        "code": item["code"], "exchange": item["exchange"], "name": item["name"],
        "trade_date": item["trade_date"], "fields_json": json.dumps(item["fields"], ensure_ascii=False),
        "field_details_json": json.dumps(item["field_details"], ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        "thresholds_json": json.dumps(item["thresholds"], ensure_ascii=False, sort_keys=True, separators=(",", ":")),
    } for item in price_combined["items"]]
    date_gap_focus_rows = []
    for category, items, sub in (
        ("pre_listing", gaps_combined["pre_listing"]["items"], "pre_listing"),
        ("vendor_historical_coverage_shortfall", gaps_combined["vendor_historical_coverage_shortfall"]["items"], "vendor_coverage"),
        ("window_sina_zero_missing", gaps_combined["window_intermediate_missing"]["single_source_missing_in_sina"]["zero_volume_linked"]["items"], "window_zero_missing_sina"),
        ("window_sina_trading_missing", gaps_combined["window_intermediate_missing"]["single_source_missing_in_sina"]["nonzero_trading_missing"]["items"], "window_trading_missing_sina"),
        ("window_baostock_zero_missing", gaps_combined["window_intermediate_missing"]["single_source_missing_in_baostock"]["zero_volume_linked"]["items"], "window_zero_missing_baostock"),
        ("window_baostock_trading_missing", gaps_combined["window_intermediate_missing"]["single_source_missing_in_baostock"]["nonzero_trading_missing"]["items"], "window_trading_missing_baostock"),
        ("window_missing_in_both", gaps_combined["window_intermediate_missing"]["missing_in_both"]["items"], "window_missing_both"),
    ):
        for item in items:
            date_gap_focus_rows.append({
                "category": category, "subcategory": sub, "code": item["code"],
                "exchange": item["exchange"], "name": item["name"], "trade_date": item["trade_date"],
                "reason_code": item["reason_code"], "detail_json": json.dumps(item["detail"], ensure_ascii=False, sort_keys=True, separators=(",", ":")),
            })

    # Write all combined artifacts.
    write_csv(run_dir / "per_etf_metrics_100.csv", per_etf_metrics)
    write_csv(run_dir / "coverage_summary_100.csv", combined_coverage_rows, combined_coverage_columns)
    write_csv(run_dir / "category_summary_100.csv", category_100)
    write_json(run_dir / "category_summary_100.json", category_100)
    write_csv(run_dir / "category_summary_stage2a_50.csv", category_stage2a)
    write_json(run_dir / "category_summary_stage2a_50.json", category_stage2a)
    write_csv(run_dir / "category_summary_stage2b_new50.csv", category_new50)
    write_json(run_dir / "category_summary_stage2b_new50.json", category_new50)
    write_csv(run_dir / "request_timing_summary_baseline.csv", request_timing_baseline)
    write_csv(run_dir / "request_timing_summary_new50.csv", request_timing_new)
    write_csv(run_dir / "stage2a_baseline_preservation.csv", baseline_preservation)
    write_csv(run_dir / "qualified_daily_100.csv", combined_qualified_rows, QUALIFIED_COLUMNS)
    write_csv(run_dir / "quarantine_manifest_100.csv", combined_quarantine_rows, QUARANTINE_COLUMNS)
    write_csv(run_dir / "quarantine_reason_summary_100.csv", quarantine_summary_100, QUARANTINE_SUMMARY_COLUMNS)
    write_csv(run_dir / "raw_manifest_100.csv", combined_raw_manifest, raw_100_columns)
    write_json(run_dir / "raw_manifest_100.json", combined_raw_manifest)
    write_csv(run_dir / "focus_zero_anomalies_100.csv", zero_focus_rows)
    write_csv(run_dir / "focus_suspension_100.csv", susp_focus_rows)
    write_csv(run_dir / "focus_price_conflicts_100.csv", price_focus_rows)
    write_csv(run_dir / "focus_date_gaps_100.csv", date_gap_focus_rows)
    write_json(run_dir / "repeat_consistency_new50.json", new_summary.get("repeat_consistency"))
    write_json(run_dir / "stage2a_baseline_verification.json", baseline_verification)
    # Copy new50 collection raw manifest/request log aliases into run_dir root for convenient evidence copying.
    write_csv(run_dir / "request_log_new50.csv", new_request_rows)
    write_csv(run_dir / "raw_manifest_new50.csv", new_raw_manifest_rows)
    write_json(run_dir / "raw_manifest_new50.json", new_raw_manifest_rows)
    write_csv(run_dir / "quarantine_manifest_new50.csv", new_quarantine_rows, QUARANTINE_COLUMNS)

    group_totals = {
        "stage2a_50": baseline_agg,
        "stage2b_new_50": new_agg,
        "combined_100": combined_totals,
    }
    summary_json: dict[str, Any] = {
        "stage": config.stage,
        "batch_id": batch_id,
        "new_collection_batch_id": new_summary["batch_id"],
        "config_version": config.config_version,
        "rule_version": config.rule_version,
        "started_at": new_summary["started_at"],
        "finished_at": new_summary["finished_at"],
        "request_summary": request_summary_new50,
        "request_summary_validation": request_validation,
        "cutoff": baseline_cutoff,
        "cutoff_resolution": cutoff_check,
        "calendar": {
            "source": f"{Path(args.database).resolve().as_posix()}::trade_calendar (sqlite mode=ro)",
            "min_date": calendar_dates[0], "max_date": calendar_dates[-1],
            "date_count": len(calendar_dates), "metadata": calendar_metadata,
        },
        "baseline_stage2a": {
            "evidence_dir": baseline_dir.as_posix(),
            "batch_id": baseline_summary["batch_id"],
            "cutoff": baseline_cutoff,
            "verification": baseline_verification,
            "totals": baseline_agg,
            "baseline_request_summary": baseline_summary.get("request_summary"),
            "request_timing": request_timing_baseline,
            "repeat_consistency": baseline_summary.get("repeat_consistency"),
        },
        "new50_collection": {
            "output_dir": new_collection_dir.as_posix(),
            "batch_id": new_summary["batch_id"],
            "totals": new_agg,
            "request_summary": request_summary_new50,
            "request_timing": request_timing_new,
            "repeat_consistency": new_summary.get("repeat_consistency"),
            "invariants": new_summary.get("invariants"),
            "constraints": new_summary.get("constraints"),
            "raw_files_verified": new_raw_files_checked,
            "raw_total_bytes": sum(int(r.get("raw_bytes") or 0) for r in new_raw_manifest_rows),
        },
        "combined_100": {
            "totals": combined_totals,
            "group_totals": group_totals,
            "baseline_preservation_all_identical": all(r.get("identical_core_metrics") for r in baseline_preservation),
            "baseline_preservation_rows": len(baseline_preservation),
            "qualified_rows": len(combined_qualified_rows),
            "quarantine_entries": len(combined_quarantine_rows),
            "quarantine_scope_dates": combined_totals["total_quarantined_scope_dates"],
            "raw_manifest_rows": len(combined_raw_manifest),
            "category_summary": category_100,
        },
        "zero_anomalies": {
            "stage2a_50": zero_base, "stage2b_new_50": zero_new, "combined_100": zero_combined,
        },
        "suspension": {
            "stage2a_50": susp_base, "stage2b_new_50": susp_new, "combined_100": susp_combined,
        },
        "price_conflicts": {
            "stage2a_50": price_base, "stage2b_new_50": price_new, "combined_100": price_combined,
        },
        "date_gaps": {
            "stage2a_50": gaps_base, "stage2b_new_50": gaps_new, "combined_100": gaps_combined,
        },
        "sample_selection": {
            "selection_batch_id": selection_payload.get("batch_id"),
            "stage2a_retained_count": 50,
            "stage2b_new_count": 50,
            "category_counts": config.raw.get("sample_selection", {}).get("category_counts"),
        },
        "invariants": {
            "combined_qualified_unique_code_date": True,
            "combined_qualified_and_quarantine_disjoint": True,
            "date_accounting_equal": True,
            "new_raw_files_sha256_verified": new_raw_files_checked,
            "stage2a_baseline_sha256sums_all_match": baseline_verification["all_match"],
            "stage2a_baseline_50_preserved_identical": all(r.get("identical_core_metrics") for r in baseline_preservation),
            "no_forward_fill": combined_totals["forward_filled_rows"] == 0,
            "no_imputed_zero": combined_totals["imputed_zero_rows"] == 0,
            "no_silent_source_selection": combined_totals["silent_source_selected_rows"] == 0,
            "invariants_passed": True,
        },
        "constraints": {
            "production_database_written": False,
            "production_code_modified": False,
            "quality_rules_or_thresholds_modified": False,
            "eastmoney_push2_called": False,
            "tushare_called": False,
            "aux_adjusted_qfq_hfq_collected": False,
            "delisted_etf_collected": False,
            "full_market_collected": False,
            "production_dependencies_installed": False,
            "stage2a_baseline_reused_not_recollected": True,
            "new50_only_collected": True,
        },
    }
    final_validation = validate_request_consistency(
        new_request_rows,
        new_raw_manifest_rows,
        new_summary,
        repeat_consistency=new_summary.get("repeat_consistency"),
        analysis_summary=summary_json,
    )
    if not final_validation["all_consistent"]:
        raise AssertionError(f"Stage 2B 最终请求统计不一致: {final_validation['errors']}")
    summary_json["request_summary_validation"] = final_validation
    write_json(run_dir / "stage2b_analysis_summary.json", summary_json)
    key_files = [
        "stage2b_analysis_summary.json", "per_etf_metrics_100.csv", "coverage_summary_100.csv",
        "category_summary_100.csv", "category_summary_100.json", "category_summary_stage2a_50.csv",
        "category_summary_stage2b_new50.csv", "request_timing_summary_new50.csv",
        "stage2a_baseline_preservation.csv", "qualified_daily_100.csv", "quarantine_manifest_100.csv",
        "quarantine_reason_summary_100.csv", "raw_manifest_100.csv", "raw_manifest_100.json",
        "focus_zero_anomalies_100.csv", "focus_suspension_100.csv", "focus_price_conflicts_100.csv",
        "focus_date_gaps_100.csv", "repeat_consistency_new50.json", "stage2a_baseline_verification.json",
        "request_log_new50.csv", "raw_manifest_new50.csv", "raw_manifest_new50.json",
    ]
    manifest = {
        "batch_id": batch_id,
        "files": {name: _file_stat(run_dir / name) for name in key_files if (run_dir / name).exists()},
        "new50_collection_files": {name: _file_stat(new_collection_dir / name) for name in ("dry_run_summary.json", "batch_manifest.json", "qualified_daily.csv", "quarantine_manifest.csv", "request_log.csv", "raw_manifest.csv")},
    }
    write_json(run_dir / "stage2b_run_manifest.json", manifest)
    print(json.dumps({
        "batch_id": batch_id,
        "output_dir": str(run_dir),
        "new_collection_dir": str(new_collection_dir),
        "cutoff": baseline_cutoff,
        "etf_count": combined_totals["etf_count"],
        "combined_union_dates": combined_totals["total_union_dates"],
        "combined_common_dates": combined_totals["total_common_dates"],
        "combined_qualified_days": combined_totals["total_qualified_days"],
        "combined_quarantined_scope_dates": combined_totals["total_quarantined_scope_dates"],
        "combined_quarantine_entries": combined_totals["total_quarantine_entries"],
        "new50_request_summary": request_summary_new50,
        "request_summary_validation_all_consistent": final_validation["all_consistent"],
        "repeat_all_consistent": new_summary.get("repeat_consistency", {}).get("all_content_hash_consistent"),
        "new_raw_files_verified": new_raw_files_checked,
        "new_zero_known": zero_new["known_szse_supplier_pattern"]["code_date_count"],
        "new_zero_new": zero_new["new_zero_anomalies"]["code_date_count"],
        "new_susp_status_conflict": susp_new["suspended_status_conflict"]["code_date_count"],
        "new_price_conflict": price_new["code_date_count"],
        "new_hist_start_gap": gaps_new["vendor_historical_coverage_shortfall"]["count"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())