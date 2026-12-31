"""CLI entrypoint: P0-1A Stage 1 offline dry-run (12 active ETF samples).

Example:
  .venv/Scripts/python.exe scripts/run_p0_1a_stage1_dry_run.py \
      --baostock-pkg-path _p0_1a_tmp/pkg \
      --output-dir data/experiments/p0_1a_stage1/run1 \
      --repeat-code 510300

The production database is opened with SQLite mode=ro solely to read the
official trade calendar; nothing is written to it. Baostock is imported lazily
from the temporary --target directory when --baostock-pkg-path is supplied.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.p0_1a.collectors import CST, now_cst, ensure_aware  # noqa: E402
from app.p0_1a.config import DEFAULT_CONFIG_PATH, load_rule_config  # noqa: E402
from app.p0_1a.pipeline import run_dry_run  # noqa: E402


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
    parsed = datetime.fromisoformat(text)
    return ensure_aware(parsed).astimezone(CST)


def main() -> int:
    parser = argparse.ArgumentParser(description="P0-1A Stage 1 存续 ETF 双源行情离线 Dry-run")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH))
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--database", default=str(PROJECT_ROOT / "data" / "fund_agent.db"))
    parser.add_argument("--run-at", default=None, help="ISO datetime; default now Asia/Shanghai")
    parser.add_argument("--cutoff", default=None, help="Explicit cutoff YYYY-MM-DD; default latest complete trading day")
    parser.add_argument("--batch-id", default=None)
    parser.add_argument("--baostock-pkg-path", default=None, help="Temporary --target dir containing baostock only")
    parser.add_argument("--repeat-code", default="510300", help="Code for repeat-collection hash consistency check; empty disables")
    parser.add_argument("--no-repeat", action="store_true")
    args = parser.parse_args()

    config = load_rule_config(args.config)
    run_time = _parse_run_time(args.run_at)
    calendar_dates, calendar_metadata = load_calendar_readonly(Path(args.database))
    batch_id = args.batch_id or f"p0_1a_stage1_{run_time.strftime('%Y%m%d_%H%M%S')}"
    output_dir = Path(args.output_dir) if args.output_dir else PROJECT_ROOT / "data" / "experiments" / "p0_1a_stage1" / batch_id
    repeat_code = None if args.no_repeat else (args.repeat_code.strip() or None)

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
        repeat_check_code=repeat_code,
    )

    totals = summary["totals"]
    print(json.dumps({
        "batch_id": summary["batch_id"],
        "output_dir": str(output_dir),
        "cutoff": summary["cutoff"],
        "rule_version": summary["rule_version"],
        "baostock_success": f"{totals['baostock_success_count']}/{totals['etf_count']}",
        "sina_success": f"{totals['sina_success_count']}/{totals['etf_count']}",
        "qualified_days": totals["total_qualified_days"],
        "quarantined_scope_dates": totals["total_quarantined_scope_dates"],
        "quarantine_entries": totals["total_quarantine_entries"],
        "cutoff_violation_dates": totals["total_cutoff_violation_dates"],
        "reason_totals": totals["reason_totals"],
        "invariants_passed": summary["invariants"]["invariants_passed"],
        "repeat_consistency": summary.get("repeat_consistency"),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
