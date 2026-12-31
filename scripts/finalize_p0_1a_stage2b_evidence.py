"""Finalize Stage 2B 100-ETF evidence directory.

Copies Stage 2B run outputs into reports/evidence/p0_1a_stage2b_100_shadow,
gzip-compresses the combined 100-ETF qualified dataset, tars the new-50 raw
responses, and writes a recursive SHA256SUMS.txt covering all evidence files
(including sample_selection/ preflight files already present).
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import shutil
import sys
import tarfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.p0_1a.stage2b_analysis import validate_request_consistency  # noqa: E402

COPY_FILES = [
    "stage2b_analysis_summary.json", "stage2b_run_manifest.json",
    "per_etf_metrics_100.csv", "coverage_summary_100.csv",
    "category_summary_100.csv", "category_summary_100.json",
    "category_summary_stage2a_50.csv", "category_summary_stage2a_50.json",
    "category_summary_stage2b_new50.csv", "category_summary_stage2b_new50.json",
    "request_timing_summary_baseline.csv", "request_timing_summary_new50.csv",
    "stage2a_baseline_preservation.csv", "stage2a_baseline_verification.json",
    "quarantine_manifest_100.csv", "quarantine_manifest_new50.csv",
    "quarantine_reason_summary_100.csv", "raw_manifest_100.csv", "raw_manifest_100.json",
    "raw_manifest_new50.csv", "raw_manifest_new50.json", "request_log_new50.csv",
    "focus_zero_anomalies_100.csv", "focus_suspension_100.csv",
    "focus_price_conflicts_100.csv", "focus_date_gaps_100.csv",
    "repeat_consistency_new50.json",
]


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--evidence-dir", required=True)
    args = parser.parse_args()
    run_dir = Path(args.run_dir)
    ev = Path(args.evidence_dir)
    new_dir = run_dir / "new50_collection"
    # Fail-closed request consistency check before copying/archiving evidence.
    with (new_dir / "request_log.csv").open(encoding="utf-8", newline="") as handle:
        request_rows = list(csv.DictReader(handle))
    with (new_dir / "raw_manifest.csv").open(encoding="utf-8", newline="") as handle:
        raw_rows = list(csv.DictReader(handle))
    collection_summary = json.loads((new_dir / "dry_run_summary.json").read_text(encoding="utf-8"))
    analysis_summary = json.loads((run_dir / "stage2b_analysis_summary.json").read_text(encoding="utf-8"))
    repeat_payload = json.loads((run_dir / "repeat_consistency_new50.json").read_text(encoding="utf-8"))
    request_validation = validate_request_consistency(
        request_rows, raw_rows, collection_summary,
        repeat_consistency=repeat_payload, analysis_summary=analysis_summary,
    )
    if not request_validation["all_consistent"]:
        raise RuntimeError(f"Stage 2B 请求统计一致性校验失败: {request_validation['errors']}")
    ev.mkdir(parents=True, exist_ok=True)
    for name in COPY_FILES:
        src = run_dir / name
        if src.exists():
            shutil.copy2(src, ev / name)
    # Enrich combined zero-anomaly focus rows with file-level raw SHA256 from raw_manifest_100.json.
    zero_focus = ev / "focus_zero_anomalies_100.csv"
    raw_manifest = ev / "raw_manifest_100.json"
    if zero_focus.exists() and raw_manifest.exists():
        manifest_rows = json.loads(raw_manifest.read_text(encoding="utf-8"))
        sha_map = {}
        for r in manifest_rows:
            if str(r.get("group")) == "main":
                sha_map[(str(r.get("code")), str(r.get("source")))] = str(r.get("raw_sha256") or "")
        with zero_focus.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        out_fields = [
            "classification", "code", "exchange", "name", "trade_date", "reasons_json", "details_json",
            "baostock_raw_sha256", "sina_raw_sha256",
        ]
        with (ev / "focus_zero_anomalies_100_with_raw_sha.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=out_fields, extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                item = dict(row)
                item["baostock_raw_sha256"] = sha_map.get((str(row.get("code")), "baostock"), "")
                item["sina_raw_sha256"] = sha_map.get((str(row.get("code")), "sina"), "")
                writer.writerow({k: item.get(k, "") for k in out_fields})
    # Stage 2B sample selection root copies (from preflight sample_selection/)
    sel_dir = ev / "sample_selection"
    for src_name, dst_name in (("samples_100_selection.csv", "samples_100.csv"), ("samples_100_selection.json", "samples_100.json")):
        src = sel_dir / src_name
        if src.exists():
            shutil.copy2(src, ev / dst_name)
    # New-50 collection summary copies
    for src_name, dst_name in (
        ("dry_run_summary.json", "new50_collection_dry_run_summary.json"),
        ("batch_manifest.json", "new50_collection_batch_manifest.json"),
        ("coverage_summary.csv", "new50_coverage_summary.csv"),
    ):
        src = new_dir / src_name
        if src.exists():
            shutil.copy2(src, ev / dst_name)
    # Combined qualified 100 csv.gz
    with (run_dir / "qualified_daily_100.csv").open("rb") as fi, gzip.open(ev / "qualified_daily_100.csv.gz", "wb", compresslevel=9) as fo:
        shutil.copyfileobj(fi, fo)
    # New-50 raw responses tar.gz preserving raw_path relative to new50_collection
    raw_root = new_dir / "raw"
    with tarfile.open(ev / "raw_responses_new50.tar.gz", "w:gz", compresslevel=9) as tf:
        for p in sorted(raw_root.rglob("*")):
            if p.is_file():
                tf.add(p, arcname=p.relative_to(new_dir).as_posix())
    # Keep/replace test_results.txt if passed later? SHA covers whatever exists at finalize time.
    lines = []
    for p in sorted(ev.rglob("*")):
        if p.is_file() and p.name != "SHA256SUMS.txt":
            lines.append(f"{_sha256_bytes(p.read_bytes())}  {p.relative_to(ev).as_posix()}")
    (ev / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({
        "evidence_dir": str(ev),
        "files": len(lines),
        "total_bytes": sum(p.stat().st_size for p in ev.rglob("*") if p.is_file()),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())