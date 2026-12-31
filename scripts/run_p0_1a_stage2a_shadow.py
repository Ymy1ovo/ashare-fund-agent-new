"""CLI entrypoint: P0-1A Stage 2A 50-ETF shadow validation (offline experiment).

Reuses the Stage 1 quality engine and collectors unchanged; only extends the
sample config to the authorized 50 active ETFs, supports multiple repeat-check
codes, and writes Stage 2A per-ETF / category / focus / Stage 1 comparison
tables. Production database is opened with SQLite mode=ro solely to read the
trade calendar.
"""
from __future__ import annotations

import argparse
import csv
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.p0_1a.collectors import CST, ensure_aware, now_cst  # noqa: E402
from app.p0_1a.config import DEFAULT_STAGE2A_CONFIG_PATH, load_stage2a_config  # noqa: E402
from app.p0_1a.pipeline import run_dry_run  # noqa: E402
from app.p0_1a.stage2a_analysis import (  # noqa: E402
    build_category_summary_with_requests,
    build_focus_bond_price_conflicts,
    build_focus_crossborder_missing,
    build_focus_szse_zero_anomalies,
    build_per_etf_metrics,
    build_request_timing_summary,
    build_stage1_comparison,
    write_csv,
    write_json,
)

DEFAULT_REPEAT_CODES = "510300,512480,513100,159934,511260,159980"
DEFAULT_STAGE1_SUMMARY = PROJECT_ROOT / "reports" / "evidence" / "p0_1a_stage1_dry_run" / "dry_run_summary.json"
DEFAULT_SAMPLE_SELECTION_JSON = PROJECT_ROOT / "reports" / "evidence" / "p0_1a_stage2a_50_shadow" / "sample_selection" / "samples_50_selection.json"


def load_calendar_readonly(database_path: Path) -> tuple[list[str], dict]:
    resolved = database_path.resolve()
    if not resolved.exists():
        raise FileNotFoundError(f"交易日历数据库不存在: {resolved}")
    stat_before = resolved.stat()
    uri = "file:" + resolved.as_posix() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        rows = conn.execute("SELECT trade_date FROM trade_calendar ORDER BY trade_date").fetchall()
    finally:
        conn.close()
    stat_after = resolved.stat()
    dates = sorted({str(row[0]) for row in rows if row and row[0]})
    metadata = {
        "database_path": resolved.as_posix(),
        "table": "trade_calendar",
        "sqlite_mode": "ro",
        "row_count": len(dates),
        "stat_before": {"size": stat_before.st_size, "mtime_ns": stat_before.st_mtime_ns},
        "stat_after": {"size": stat_after.st_size, "mtime_ns": stat_after.st_mtime_ns},
        "mtime_unchanged": stat_before.st_mtime_ns == stat_after.st_mtime_ns,
    }
    return dates, metadata


def _parse_run_time(raw: str | None) -> datetime:
    if not raw:
        return now_cst()
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    return ensure_aware(datetime.fromisoformat(text)).astimezone(CST)


def _read_request_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _read_quarantine_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _build_samples_manifest(config, selection_index: dict[str, dict]) -> list[dict]:
    rows = []
    for idx, item in enumerate(config.raw["scope"]["samples"], start=1):
        code = str(item["code"])
        meta = selection_index.get(code, {})
        rows.append(
            {
                "seq": idx,
                "code": code,
                "exchange": str(item["exchange"]),
                "name": str(item["name"]),
                "category": str(item["category"]),
                "pool_category": str(item.get("pool_category", "")),
                "listing_date_hint": str(item.get("listing_date_hint", "")),
                "is_stage1_retained": bool(item.get("is_stage1_retained", False)),
                "selection_source": str(item.get("selection_source", "")),
                "current_status": meta.get("current_status", "active"),
                "status_verified_at": meta.get("status_verified_at", ""),
                "status_evidence": meta.get("status_evidence", "config active sample policy"),
                "baostock_code_name": meta.get("baostock_code_name", ""),
                "baostock_type": meta.get("baostock_type", ""),
                "baostock_status": meta.get("baostock_status", ""),
                "baostock_ipo_date": meta.get("baostock_ipo_date", ""),
            }
        )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description="P0-1A Stage 2A 50-ETF shadow validation")
    parser.add_argument("--config", default=str(DEFAULT_STAGE2A_CONFIG_PATH))
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--database", default=str(PROJECT_ROOT / "data" / "fund_agent.db"))
    parser.add_argument("--run-at", default=None, help="ISO datetime; default now Asia/Shanghai")
    parser.add_argument("--cutoff", default=None, help="Explicit cutoff YYYY-MM-DD; default latest complete trading day")
    parser.add_argument("--batch-id", default=None)
    parser.add_argument("--baostock-pkg-path", default=None, help="Temporary --target dir containing baostock only")
    parser.add_argument("--repeat-codes", default=DEFAULT_REPEAT_CODES, help="Comma-separated repeat-check codes (>=5 expected)")
    parser.add_argument("--stage1-summary", default=str(DEFAULT_STAGE1_SUMMARY))
    parser.add_argument("--sample-selection-json", default=str(DEFAULT_SAMPLE_SELECTION_JSON))
    args = parser.parse_args()

    config = load_stage2a_config(args.config)
    run_time = _parse_run_time(args.run_at)
    calendar_dates, calendar_metadata = load_calendar_readonly(Path(args.database))
    batch_id = args.batch_id or f"p0_1a_stage2a_{run_time.strftime('%Y%m%d_%H%M%S')}"
    output_dir = Path(args.output_dir) if args.output_dir else PROJECT_ROOT / "data" / "experiments" / "p0_1a_stage2a" / batch_id
    repeat_codes = [c.strip() for c in args.repeat_codes.split(",") if c.strip()]

    summary = run_dry_run(
        config,
        output_dir,
        calendar_dates=calendar_dates,
        run_time=run_time,
        cutoff=args.cutoff,
        batch_id=batch_id,
        calendar_source=f"{Path(args.database).resolve().as_posix()}::trade_calendar (sqlite mode=ro)",
        calendar_metadata=calendar_metadata,
        baostock_pkg_path=args.baostock_pkg_path,
        repeat_check_codes=repeat_codes,
    )

    request_rows = _read_request_rows(output_dir / "request_log.csv")
    quarantine_rows = _read_quarantine_rows(output_dir / "quarantine_manifest.csv")
    stage1_retained = [
        str(item["code"]) for item in config.raw["scope"]["samples"] if item.get("is_stage1_retained")
    ]
    per_etf_metrics = build_per_etf_metrics(summary, request_rows, stage1_retained)
    category_summary = build_category_summary_with_requests(per_etf_metrics, request_rows)
    request_timing = build_request_timing_summary(request_rows)
    focus_bond = build_focus_bond_price_conflicts(per_etf_metrics, quarantine_rows)
    focus_cross = build_focus_crossborder_missing(per_etf_metrics)
    focus_szse = build_focus_szse_zero_anomalies(quarantine_rows)

    stage1_summary_path = Path(args.stage1_summary)
    stage1_summary = json.loads(stage1_summary_path.read_text(encoding="utf-8")) if stage1_summary_path.exists() else None
    stage1_comparison = build_stage1_comparison(stage1_summary, summary) if stage1_summary else []

    selection_index: dict[str, dict] = {}
    selection_path = Path(args.sample_selection_json)
    if selection_path.exists():
        selection_payload = json.loads(selection_path.read_text(encoding="utf-8"))
        for item in selection_payload.get("samples", []):
            selection_index[str(item["code"])] = item
    samples_manifest = _build_samples_manifest(config, selection_index)

    write_csv(output_dir / "per_etf_metrics.csv", per_etf_metrics)
    write_csv(output_dir / "category_summary.csv", category_summary)
    write_json(output_dir / "category_summary.json", category_summary)
    write_csv(output_dir / "request_timing_summary.csv", request_timing)
    write_csv(output_dir / "focus_bond_price_conflicts.csv", focus_bond)
    write_csv(output_dir / "focus_crossborder_missing.csv", focus_cross)
    write_csv(output_dir / "focus_szse_zero_anomalies.csv", focus_szse)
    write_csv(output_dir / "stage1_comparison.csv", stage1_comparison)
    write_csv(output_dir / "samples_50.csv", samples_manifest)
    write_json(output_dir / "samples_50.json", {"batch_id": batch_id, "sample_count": len(samples_manifest), "samples": samples_manifest})

    analysis_summary = {
        "batch_id": batch_id,
        "stage": config.stage,
        "config_version": config.config_version,
        "rule_version": config.rule_version,
        "cutoff": summary["cutoff"],
        "run_time": summary["cutoff_resolution"]["now_local"],
        "totals": summary["totals"],
        "category_summary": category_summary,
        "request_timing_summary": request_timing,
        "repeat_consistency": summary.get("repeat_consistency"),
        "invariants": summary["invariants"],
        "constraints": summary["constraints"],
        "focus_counts": {
            "bond_price_conflicts": len(focus_bond),
            "crossborder_etfs": len(focus_cross),
            "szse_zero_anomaly_entries": len(focus_szse),
        },
        "stage1_comparison_all_identical": bool(stage1_comparison) and all(
            row.get("identical_core_metrics") for row in stage1_comparison
        ),
        "stage1_comparison": stage1_comparison,
    }
    write_json(output_dir / "stage2a_analysis_summary.json", analysis_summary)

    print(json.dumps({
        "batch_id": batch_id,
        "output_dir": str(output_dir),
        "cutoff": summary["cutoff"],
        "config_version": config.config_version,
        "etf_count": summary["totals"]["etf_count"],
        "baostock_success": f"{summary['totals']['baostock_success_count']}/{summary['totals']['etf_count']}",
        "sina_success": f"{summary['totals']['sina_success_count']}/{summary['totals']['etf_count']}",
        "qualified_days": summary["totals"]["total_qualified_days"],
        "quarantined_scope_dates": summary["totals"]["total_quarantined_scope_dates"],
        "reason_totals": summary["totals"]["reason_totals"],
        "repeat_all_consistent": summary.get("repeat_consistency", {}).get("all_content_hash_consistent"),
        "stage1_comparison_all_identical": analysis_summary["stage1_comparison_all_identical"],
        "invariants_passed": summary["invariants"]["invariants_passed"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
