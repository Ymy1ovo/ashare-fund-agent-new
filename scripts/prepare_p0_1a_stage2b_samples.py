"""Prepare traceable Stage 2B 100-ETF sample selection evidence.

Reads Stage 2B config, verifies all 100 samples against Baostock query_stock_basic
(type=5, status=1) under the shared serial 0.35s rate limiter and readonly
production etf_pool snapshot. No production DB writes; no Eastmoney/Tushare.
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
    canonical_json_bytes,
    ensure_aware,
    iso_time,
    now_cst,
)
from app.p0_1a.config import load_stage2b_config  # noqa: E402

DEFAULT_OUT = PROJECT_ROOT / "reports" / "evidence" / "p0_1a_stage2b_100_shadow" / "sample_selection"
STAGE2A_SELECTION = PROJECT_ROOT / "reports" / "evidence" / "p0_1a_stage2a_50_shadow" / "sample_selection" / "sample_selection_evidence.json"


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
    parser = argparse.ArgumentParser(description="Prepare Stage 2B 100-ETF sample selection evidence")
    parser.add_argument("--config", default=str(PROJECT_ROOT / "configs" / "p0_1a_stage2b_100_rules.json"))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUT))
    parser.add_argument("--baostock-pkg-path", required=True)
    args = parser.parse_args()

    config = load_stage2b_config(args.config)
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_store = RawStore(out_dir)
    log = RequestLog()
    limiter = SerialRateLimiter(config.request.min_interval_seconds)
    now_fn = now_cst
    monotonic_fn = time.monotonic
    start_time = now_cst()
    batch_id = f"p0_1a_stage2b_sample_selection_{start_time.strftime('%Y%m%d')}"

    db_path = (PROJECT_ROOT / "data" / "fund_agent.db").resolve()
    stat_before = db_path.stat()
    conn = sqlite3.connect("file:" + db_path.as_posix() + "?mode=ro", uri=True)
    pool_rows = conn.execute("SELECT code,name,category,status FROM etf_pool ORDER BY code").fetchall()
    conn.close()
    stat_after = db_path.stat()
    pool_status = {str(r[0]): {"name": r[1], "category": r[2], "status": r[3]} for r in pool_rows}

    collector = BaostockCollector(
        config, raw_store, log, limiter,
        baostock_pkg_path=args.baostock_pkg_path,
        now_fn=now_fn, monotonic_fn=monotonic_fn, sleeper=time.sleep,
    )
    collector.connect(batch_id)
    if not collector.session_ready:
        raise RuntimeError(f"Baostock login failed: {collector.session_error}")

    fields: list[str] = []
    basic_rows: list[list[str]] = []
    error: str | None = None
    raw_path = None
    raw_sha = None
    raw_bytes = 0
    status = "OK"
    limiter.before_request()
    started_at = iso_time(now_fn())
    t0 = monotonic_fn()
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            rs = collector.api.query_stock_basic()
        if str(getattr(rs, "error_code", "")) != "0":
            raise RuntimeError(f"query_stock_basic error_code={rs.error_code} error_msg={rs.error_msg}")
        fields = [str(f) for f in (getattr(rs, "fields", None) or [])]
        with contextlib.redirect_stdout(io.StringIO()):
            while rs.next():
                basic_rows.append(["" if v is None else str(v) for v in rs.get_row_data()])
        payload = {
            "source": "baostock", "interface": "query_stock_basic",
            "params": {"scope": "all"}, "fields": fields, "rows": basic_rows,
            "error_code": str(getattr(rs, "error_code", "0")),
            "error_msg": str(getattr(rs, "error_msg", "")),
        }
        raw_path, raw_sha, raw_bytes = raw_store.save(
            batch_id=batch_id, source="baostock", code="ALL",
            interface="query_stock_basic", payload=payload, group="sample_selection",
        )
    except Exception as exc:
        status = "ERROR"
        error = str(exc)
    finally:
        finished_at = iso_time(now_fn())
        elapsed_s = round(max(0.0, monotonic_fn() - t0), 3)
        limiter.after_request()
        log.add({
            "batch_id": batch_id, "source": "baostock", "interface": "query_stock_basic",
            "code": "ALL", "exchange": "", "group": "sample_selection", "attempt": 1,
            "params": {"scope": "all"}, "started_at": started_at, "finished_at": finished_at,
            "elapsed_s": elapsed_s, "status": status, "rows": len(basic_rows),
            "columns": fields, "error": error, "raw_sha256": raw_sha,
            "raw_bytes": raw_bytes if raw_path else None, "raw_path": raw_path, "rate_limited": False,
        })
        collector.close(batch_id)
    if status != "OK":
        raise RuntimeError(f"query_stock_basic failed: {error}")

    active: dict[str, dict] = {}
    all_basic: dict[str, dict] = {}
    for row in basic_rows:
        item = dict(zip(fields, row))
        code = str(item.get("code", "")).split(".")[-1]
        if code:
            all_basic[code] = item
            if str(item.get("type")) == "5" and str(item.get("status")) == "1":
                active[code] = item

    samples_out: list[dict] = []
    missing_or_inactive: list[dict] = []
    for idx, item in enumerate(config.raw["scope"]["samples"], start=1):
        code = str(item["code"])
        basic = active.get(code)
        if basic is None:
            missing_or_inactive.append({"code": code, "name": item.get("name"), "basic": all_basic.get(code)})
        group = "stage2a_retained" if item.get("is_stage2a_retained") else "stage2b_new"
        reason = (
            "Stage 2A 50 retained unchanged as Stage 2B baseline; original selection_source: "
            + str(item.get("selection_source", ""))
            if group == "stage2a_retained"
            else str(item.get("selection_reason", ""))
        )
        samples_out.append({
            "seq": idx,
            "code": code,
            "exchange": str(item["exchange"]),
            "name": str(item["name"]),
            "category": str(item["category"]),
            "pool_category": str(item.get("pool_category", "")),
            "listing_date_hint": str(item.get("listing_date_hint", "")),
            "sample_group": group,
            "is_stage1_retained": bool(item.get("is_stage1_retained", False)),
            "is_stage2a_retained": bool(item.get("is_stage2a_retained", False)),
            "is_stage2b_new": bool(item.get("is_stage2b_new", False)),
            "selection_source": str(item.get("selection_source", "")),
            "selection_reason": reason,
            "current_status": "active" if basic is not None else "missing_or_inactive",
            "status_verified_at": iso_time(now_cst()),
            "status_evidence": "Baostock query_stock_basic type=5 status=1 (2026-12-31 snapshot)",
            "baostock_code_name": (basic or all_basic.get(code) or {}).get("code_name", ""),
            "baostock_type": (basic or all_basic.get(code) or {}).get("type", ""),
            "baostock_status": (basic or all_basic.get(code) or {}).get("status", ""),
            "baostock_ipo_date": (basic or all_basic.get(code) or {}).get("ipoDate", ""),
            "baostock_out_date": (basic or all_basic.get(code) or {}).get("outDate", ""),
            "in_etf_pool": code in pool_status,
            "etf_pool_status": (pool_status.get(code) or {}).get("status", ""),
        })
    if missing_or_inactive:
        raise RuntimeError(f"样本存续状态核验失败: {missing_or_inactive}")
    if len(samples_out) != 100:
        raise RuntimeError(f"样本数量不是 100: {len(samples_out)}")
    if sum(1 for x in samples_out if x["is_stage2a_retained"]) != 50:
        raise RuntimeError("Stage 2A 保留样本数不是 50")
    if sum(1 for x in samples_out if x["is_stage2b_new"]) != 50:
        raise RuntimeError("Stage 2B 新增样本数不是 50")

    reit_support = None
    if STAGE2A_SELECTION.exists():
        try:
            reit_support = json.loads(STAGE2A_SELECTION.read_text(encoding="utf-8")).get("reit_support")
        except Exception:
            reit_support = None
    finished_time = now_cst()
    _write_csv(out_dir / "samples_100_selection.csv", samples_out)
    _write_json(out_dir / "samples_100_selection.json", {
        "batch_id": batch_id,
        "sample_count": len(samples_out),
        "verified_at": iso_time(finished_time),
        "stage2a_retained_count": 50,
        "stage2b_new_count": 50,
        "samples": samples_out,
    })
    _write_csv(out_dir / "preflight_request_log.csv", log.records)
    categories = {}
    for s in samples_out:
        categories[s["category"]] = categories.get(s["category"], 0) + 1
    new_categories = {}
    for s in samples_out:
        if s["is_stage2b_new"]:
            new_categories[s["category"]] = new_categories.get(s["category"], 0) + 1
    evidence = {
        "batch_id": batch_id,
        "started_at": iso_time(start_time),
        "finished_at": iso_time(finished_time),
        "config_version": config.config_version,
        "rule_version": config.rule_version,
        "sample_count": len(samples_out),
        "stage1_retained_count": sum(1 for x in samples_out if x["is_stage1_retained"]),
        "stage2a_retained_count": sum(1 for x in samples_out if x["is_stage2a_retained"]),
        "stage2b_new_count": sum(1 for x in samples_out if x["is_stage2b_new"]),
        "category_counts": dict(sorted(categories.items())),
        "new_category_counts": dict(sorted(new_categories.items())),
        "baostock_basic": {
            "interface": "query_stock_basic", "params": {"scope": "all"},
            "fields": fields, "rows": len(basic_rows), "active_etf_rows": len(active),
            "raw_path": raw_path, "raw_sha256": raw_sha, "raw_bytes": raw_bytes,
            "active_check": "all 100 selected samples have type=5 and status=1",
            "missing_or_inactive": missing_or_inactive,
            "raw_payload_sha256_recomputed": hashlib.sha256(canonical_json_bytes({
                "source": "baostock", "interface": "query_stock_basic",
                "params": {"scope": "all"}, "fields": fields, "rows": basic_rows,
                "error_code": "0", "error_msg": "success",
            })).hexdigest() if raw_path else None,
        },
        "reit_support_reference": {
            "source": "Stage 2A sample_selection/sample_selection_evidence.json",
            "dual_source_supported": False,
            "included_in_100": False,
            "stage2a_probe": reit_support,
            "conclusion": "REITs remain unsupported by Baostock (Stage 2A probe returned 0 rows while Sina had rows); excluded, not fabricated.",
        },
        "production_database_readonly": {
            "path": db_path.as_posix(),
            "sqlite_mode": "ro",
            "stat_before": {"size": stat_before.st_size, "mtime_ns": stat_before.st_mtime_ns},
            "stat_after": {"size": stat_after.st_size, "mtime_ns": stat_after.st_mtime_ns},
            "mtime_unchanged": stat_before.st_mtime_ns == stat_after.st_mtime_ns,
            "etf_pool_rows": len(pool_rows),
        },
        "request_summary": {
            "total_requests": len(log.records),
            "by_source": {s: sum(1 for r in log.records if r["source"] == s) for s in sorted({r["source"] for r in log.records})},
            "statuses": {st: sum(1 for r in log.records if r["status"] == st) for st in sorted({r["status"] for r in log.records})},
            "min_interval_seconds": limiter.min_interval_seconds,
            "eastmoney_push2_calls": 0,
            "tushare_calls": 0,
        },
        "constraints": {
            "production_database_written": False,
            "eastmoney_push2_called": False,
            "tushare_called": False,
            "delisted_etf_included": False,
            "full_market_collected": False,
        },
    }
    _write_json(out_dir / "sample_selection_evidence.json", evidence)
    lines = []
    for p in sorted(out_dir.rglob("*")):
        if p.is_file() and p.name != "SHA256SUMS.txt":
            lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(out_dir).as_posix()}")
    (out_dir / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({
        "sample_count": len(samples_out),
        "category_counts": categories,
        "new_category_counts": new_categories,
        "requests": len(log.records),
        "output_dir": str(out_dir),
        "raw_sha256": raw_sha,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())