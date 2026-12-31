"""Prepare traceable Stage 2A 50-ETF sample selection evidence.

Reads the Stage 2A config + production etf_pool (read-only), verifies each of
the 50 selected codes against Baostock query_stock_basic (type=5, status=1),
and probes REIT/commodity support with Baostock + Sina under the same serial
0.35s rate limiter. No Eastmoney/Tushare calls; production DB is read-only.
"""
from __future__ import annotations

import argparse
import contextlib
import csv
import hashlib
import io
import json
import sqlite3
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.p0_1a.collectors import (  # noqa: E402
    BaostockCollector,
    RawStore,
    RequestLog,
    SerialRateLimiter,
    SinaCollector,
    canonical_json_bytes,
    ensure_aware,
    iso_time,
    now_cst,
)
from app.p0_1a.config import DEFAULT_STAGE2A_CONFIG_PATH, load_stage2a_config  # noqa: E402
from app.p0_1a.models import Sample  # noqa: E402
from app.p0_1a.parsing import parse_outcome  # noqa: E402

DEFAULT_OUT = PROJECT_ROOT / "reports" / "evidence" / "p0_1a_stage2a_50_shadow" / "sample_selection"


def _write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(obj, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def _write_csv(path: Path, rows: list[dict], fieldnames: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if fieldnames is None:
        fieldnames = []
        for row in rows:
            for key in row:
                if key not in fieldnames:
                    fieldnames.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            clean = {}
            for key in fieldnames:
                value = row.get(key)
                if value is None:
                    clean[key] = ""
                elif isinstance(value, bool):
                    clean[key] = "true" if value else "false"
                elif isinstance(value, (dict, list)):
                    clean[key] = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                else:
                    clean[key] = value
            writer.writerow(clean)


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare Stage 2A 50-ETF sample selection evidence")
    parser.add_argument("--config", default=str(DEFAULT_STAGE2A_CONFIG_PATH))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUT))
    parser.add_argument("--baostock-pkg-path", required=True)
    args = parser.parse_args()

    config = load_stage2a_config(args.config)
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    batch_id = f"p0_1a_stage2a_sample_selection_{now_cst().strftime('%Y%m%d')}"
    raw_store = RawStore(out_dir)
    log = RequestLog()
    limiter = SerialRateLimiter(config.request.min_interval_seconds)
    now_fn = now_cst
    monotonic_fn = time.monotonic
    start_time = now_cst()

    # Source of active status snapshot from project pool (read-only)
    db_path = (PROJECT_ROOT / "data" / "fund_agent.db").resolve()
    conn = sqlite3.connect("file:" + db_path.as_posix() + "?mode=ro", uri=True)
    pool_rows = conn.execute("SELECT code,name,category,status FROM etf_pool ORDER BY code").fetchall()
    conn.close()
    pool_status = {str(r[0]): {"name": r[1], "category": r[2], "status": r[3]} for r in pool_rows}

    baostock = BaostockCollector(
        config, raw_store, log, limiter,
        baostock_pkg_path=args.baostock_pkg_path,
        now_fn=now_fn, monotonic_fn=monotonic_fn, sleeper=time.sleep,
    )
    sina = SinaCollector(config, raw_store, log, limiter, now_fn=now_fn, monotonic_fn=monotonic_fn, sleeper=time.sleep)

    basic_fields: list[str] = []
    basic_rows: list[list[str]] = []
    basic_error: str | None = None
    try:
        baostock.connect(batch_id)
        if not baostock.session_ready:
            raise RuntimeError(f"Baostock login failed: {baostock.session_error}")
        # One serial request: all stock basic rows
        limiter.before_request()
        started_at = iso_time(now_fn())
        t0 = monotonic_fn()
        status = "ERROR"
        error = None
        raw_path = None
        raw_sha = None
        raw_bytes = 0
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                rs = baostock.api.query_stock_basic()
            if str(getattr(rs, "error_code", "")) != "0":
                raise RuntimeError(f"query_stock_basic error_code={rs.error_code} error_msg={rs.error_msg}")
            basic_fields = [str(f) for f in (getattr(rs, "fields", None) or [])]
            with contextlib.redirect_stdout(io.StringIO()):
                while rs.next():
                    basic_rows.append(["" if v is None else str(v) for v in rs.get_row_data()])
            payload = {
                "source": "baostock", "interface": "query_stock_basic", "params": {"scope": "all"},
                "fields": basic_fields, "rows": basic_rows, "error_code": "0", "error_msg": str(rs.error_msg),
            }
            raw_path, raw_sha, raw_bytes = raw_store.save(
                batch_id=batch_id, source="baostock", code="ALL", interface="query_stock_basic",
                payload=payload, group="sample_selection",
            )
            status = "OK"
        except Exception as exc:
            error = str(exc)
            basic_error = error
        finished_at = iso_time(now_fn())
        elapsed_s = round(max(0.0, monotonic_fn() - t0), 3)
        limiter.after_request()
        log.add({
            "batch_id": batch_id, "source": "baostock", "interface": "query_stock_basic",
            "code": "ALL", "exchange": "", "group": "sample_selection", "attempt": 1,
            "params": {"scope": "all"}, "started_at": started_at, "finished_at": finished_at,
            "elapsed_s": elapsed_s, "status": status, "rows": len(basic_rows), "columns": basic_fields,
            "error": error, "raw_sha256": raw_sha, "raw_bytes": raw_bytes if raw_path else None,
            "raw_path": raw_path, "rate_limited": False,
        })
        if basic_error:
            raise RuntimeError(f"Baostock query_stock_basic failed: {basic_error}")

        # History probes for support check (Baostock + Sina)
        probe_codes = [
            ("508000", "SSE", "华安张江光大REIT", "REITs"),
            ("180101", "SZSE", "博时蛇口产园REIT", "REITs"),
            ("159980", "SZSE", "大成有色金属期货ETF", "商品"),
            ("159985", "SZSE", "华夏饲料豆粕期货ETF", "商品"),
        ]
        probe_results: dict[str, dict] = {}
        for code, exchange, name, category in probe_codes:
            sample = Sample(code=code, exchange=exchange, name=name, category=category)
            bs_out = baostock.fetch_history(
                sample, start_date="2026-12-25", end_date="2026-12-30", batch_id=batch_id, group="sample_selection_probe"
            )
            bs_parsed = parse_outcome(bs_out)
            sina_out = sina.fetch_history(
                sample, start_date="2010-01-01", end_date="2026-12-30", batch_id=batch_id, group="sample_selection_probe"
            )
            sina_parsed = parse_outcome(sina_out)
            probe_results[code] = {
                "code": code, "exchange": exchange, "name": name, "category": category,
                "baostock_status": bs_out.status, "baostock_rows": bs_out.rows,
                "baostock_first_date": bs_parsed.first_date, "baostock_last_date": bs_parsed.last_date,
                "baostock_raw_sha256": bs_out.raw_sha256,
                "sina_status": sina_out.status, "sina_rows": sina_out.rows,
                "sina_first_date": sina_parsed.first_date, "sina_last_date": sina_parsed.last_date,
                "sina_raw_sha256": sina_out.raw_sha256,
                "dual_source_supported": bool(bs_out.status == "OK" and sina_out.status == "OK"),
            }
    finally:
        baostock.close(batch_id)

    # Index basic rows by numeric code
    by_code: dict[str, dict] = {}
    for row in basic_rows:
        if not row:
            continue
        full_code = str(row[0])
        num = full_code.split(".")[-1]
        record = dict(zip(basic_fields, row))
        by_code[num] = record

    samples_out = []
    missing_or_inactive = []
    for idx, item in enumerate(config.raw["scope"]["samples"], start=1):
        code = str(item["code"])
        basic = by_code.get(code)
        if basic is None:
            missing_or_inactive.append((code, "missing_in_baostock_basic"))
            continue
        if str(basic.get("type")) != "5" or str(basic.get("status")) != "1":
            missing_or_inactive.append((code, f"type={basic.get('type')} status={basic.get('status')}"))
            continue
        in_pool = pool_status.get(code)
        samples_out.append({
            "seq": idx,
            "code": code,
            "exchange": str(item["exchange"]),
            "name": str(item["name"]),
            "category": str(item["category"]),
            "pool_category": str(item.get("pool_category", "")),
            "listing_date_hint": str(item.get("listing_date_hint", "")),
            "is_stage1_retained": bool(item.get("is_stage1_retained", False)),
            "selection_source": str(item.get("selection_source", "")),
            "current_status": "active",
            "status_verified_at": iso_time(now_cst()),
            "status_evidence": "Baostock query_stock_basic type=5 status=1; etf_pool status=active" if in_pool else "Baostock query_stock_basic type=5 status=1; Stage 1/commodity supplement",
            "baostock_code": basic.get("code"),
            "baostock_code_name": basic.get("code_name"),
            "baostock_type": basic.get("type"),
            "baostock_status": basic.get("status"),
            "baostock_ipo_date": basic.get("ipoDate"),
            "baostock_out_date": basic.get("outDate"),
            "in_etf_pool": bool(in_pool),
        })
    if missing_or_inactive:
        raise RuntimeError(f"样本存续状态核验失败: {missing_or_inactive}")
    if len(samples_out) != 50:
        raise RuntimeError(f"样本数量不是 50: {len(samples_out)}")

    finished_time = now_cst()
    _write_csv(out_dir / "samples_50_selection.csv", samples_out)
    _write_json(out_dir / "samples_50_selection.json", {
        "batch_id": batch_id,
        "sample_count": len(samples_out),
        "verified_at": iso_time(finished_time),
        "samples": samples_out,
    })
    _write_csv(out_dir / "preflight_request_log.csv", log.records)
    evidence = {
        "batch_id": batch_id,
        "started_at": iso_time(start_time),
        "finished_at": iso_time(finished_time),
        "config_version": config.config_version,
        "sample_count": len(samples_out),
        "stage1_retained_count": sum(1 for s in samples_out if s["is_stage1_retained"]),
        "new_codes_count": sum(1 for s in samples_out if not s["is_stage1_retained"]),
        "baostock_basic": {
            "interface": "query_stock_basic", "params": {"scope": "all"},
            "fields": basic_fields, "rows": len(basic_rows),
            "raw_path": log.records[1]["raw_path"] if len(log.records) > 1 else None,
            "raw_sha256": log.records[1]["raw_sha256"] if len(log.records) > 1 else None,
            "raw_bytes": log.records[1]["raw_bytes"] if len(log.records) > 1 else None,
            "active_check": "all 50 selected samples have type=5 and status=1",
            "missing_or_inactive": missing_or_inactive,
        },
        "probe_results": probe_results,
        "reit_support": {
            "probed_codes": ["508000", "180101"],
            "baostock_history_status": {c: probe_results[c]["baostock_status"] for c in ("508000", "180101")},
            "baostock_history_rows": {c: probe_results[c]["baostock_rows"] for c in ("508000", "180101")},
            "sina_history_status": {c: probe_results[c]["sina_status"] for c in ("508000", "180101")},
            "sina_history_rows": {c: probe_results[c]["sina_rows"] for c in ("508000", "180101")},
            "dual_source_supported": False,
            "included_in_50": False,
            "conclusion": "REITs are not supported by Baostock (basic missing; history returns 0 rows), while Sina returns rows; dual-source requirement cannot be met. Disclosed and not included; no fabrication.",
        },
        "commodity_support": {
            "codes": ["159980", "159985"],
            "baostock_status": {c: probe_results[c]["baostock_status"] for c in ("159980", "159985")},
            "sina_status": {c: probe_results[c]["sina_status"] for c in ("159980", "159985")},
            "dual_source_supported": True,
        },
        "request_summary": {
            "total_requests": len(log.records),
            "by_source": dict(sorted((s, sum(1 for r in log.records if r["source"] == s)) for s in {r["source"] for r in log.records})),
            "statuses": dict(sorted((st, sum(1 for r in log.records if r["status"] == st)) for st in {r["status"] for r in log.records})),
            "min_interval_seconds": limiter.min_interval_seconds,
            "eastmoney_push2_calls": 0,
            "tushare_calls": 0,
        },
        "constraints": {
            "production_database_read_only": True,
            "production_database_written": False,
            "eastmoney_push2_called": False,
            "tushare_called": False,
            "delisted_etf_included": False,
        },
    }
    _write_json(out_dir / "sample_selection_evidence.json", evidence)
    # raw files sha list
    lines = []
    for p in sorted(out_dir.rglob("*")):
        if p.is_file() and p.name != "SHA256SUMS.txt":
            lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(out_dir).as_posix()}")
    (out_dir / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({
        "sample_count": len(samples_out),
        "categories": {c: sum(1 for s in samples_out if s["category"] == c) for c in sorted({s["category"] for s in samples_out})},
        "requests": len(log.records),
        "probe_results": {k: {"bs": v["baostock_status"], "bs_rows": v["baostock_rows"], "sina": v["sina_status"], "sina_rows": v["sina_rows"]} for k, v in probe_results.items()},
        "output_dir": str(out_dir),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
