"""Repair Stage 2B analysis summary request statistics from existing evidence.

No network calls; never modifies request logs, raw manifests, raw responses,
sample lists, qualified/quarantine data, or quality rules. It derives the
canonical top-level request_summary directly from request_log_new50.csv,
cross-checks raw_manifest_new50.csv / new50_collection_dry_run_summary.json /
repeat_consistency_new50.json, updates stage2b_analysis_summary.json in both
run dir and evidence dir, and regenerates stage2b_run_manifest.json hashes.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.p0_1a.stage2b_analysis import summarize_request_log, validate_request_consistency  # noqa: E402

DEFAULT_RUN_DIR = PROJECT_ROOT / "data" / "experiments" / "p0_1a_stage2b" / "p0_1a_stage2b_20261231_142508"
DEFAULT_EVIDENCE_DIR = PROJECT_ROOT / "reports" / "evidence" / "p0_1a_stage2b_100_shadow"
KEY_FILES = [
    "stage2b_analysis_summary.json", "per_etf_metrics_100.csv", "coverage_summary_100.csv",
    "category_summary_100.csv", "category_summary_100.json", "category_summary_stage2a_50.csv",
    "category_summary_stage2b_new50.csv", "request_timing_summary_new50.csv",
    "stage2a_baseline_preservation.csv", "qualified_daily_100.csv", "quarantine_manifest_100.csv",
    "quarantine_reason_summary_100.csv", "raw_manifest_100.csv", "raw_manifest_100.json",
    "focus_zero_anomalies_100.csv", "focus_suspension_100.csv", "focus_price_conflicts_100.csv",
    "focus_date_gaps_100.csv", "repeat_consistency_new50.json", "stage2a_baseline_verification.json",
    "request_log_new50.csv", "raw_manifest_new50.csv", "raw_manifest_new50.json",
]
NEW50_FILES = (
    "dry_run_summary.json", "batch_manifest.json", "qualified_daily.csv",
    "quarantine_manifest.csv", "request_log.csv", "raw_manifest.csv",
)


def _file_stat(path: Path) -> dict:
    return {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "bytes": path.stat().st_size}


def _write_json(path: Path, obj) -> None:
    text = json.dumps(obj, ensure_ascii=False, indent=2) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", default=str(DEFAULT_RUN_DIR))
    parser.add_argument("--evidence-dir", default=str(DEFAULT_EVIDENCE_DIR))
    args = parser.parse_args()
    run_dir = Path(args.run_dir).resolve()
    ev = Path(args.evidence_dir).resolve()

    request_rows = _read_csv(ev / "request_log_new50.csv")
    raw_rows = _read_csv(ev / "raw_manifest_new50.csv")
    collection_summary = json.loads((ev / "new50_collection_dry_run_summary.json").read_text(encoding="utf-8"))
    repeat_payload = json.loads((ev / "repeat_consistency_new50.json").read_text(encoding="utf-8"))
    run_summary_path = run_dir / "stage2b_analysis_summary.json"
    ev_summary_path = ev / "stage2b_analysis_summary.json"
    old_bytes = ev_summary_path.read_bytes()
    if run_summary_path.exists() and run_summary_path.read_bytes() != old_bytes:
        raise RuntimeError("run-dir 与 evidence-dir 的 stage2b_analysis_summary.json 不一致，拒绝覆盖")
    summary = json.loads(old_bytes.decode("utf-8"))

    derived = summarize_request_log(request_rows)
    validation = validate_request_consistency(
        request_rows, raw_rows, collection_summary,
        repeat_consistency=repeat_payload,
    )
    if not validation["all_consistent"]:
        raise RuntimeError(f"修复前一致性校验失败: {validation['errors']}")

    before = {
        "top_level_request_summary": summary.get("request_summary"),
        "new50_collection_request_summary": (summary.get("new50_collection") or {}).get("request_summary"),
        "baseline_stage2a_request_summary": (summary.get("baseline_stage2a") or {}).get("request_summary"),
        "baseline_stage2a_baseline_request_summary": (summary.get("baseline_stage2a") or {}).get("baseline_request_summary"),
    }
    baseline = summary.setdefault("baseline_stage2a", {})
    if "request_summary" in baseline:
        baseline["baseline_request_summary"] = baseline.pop("request_summary")
    new50 = summary.setdefault("new50_collection", {})
    new50["request_summary"] = derived

    # Rebuild ordered top-level dict so canonical request_summary appears near the top.
    ordered: dict = {}
    for key, value in list(summary.items()):
        if key in {"request_summary", "request_summary_validation"}:
            continue
        ordered[key] = value
        if key == "finished_at":
            ordered["request_summary"] = derived
            ordered["request_summary_validation"] = validation
    if "request_summary" not in ordered:
        ordered["request_summary"] = derived
        ordered["request_summary_validation"] = validation
    final_validation = validate_request_consistency(
        request_rows, raw_rows, collection_summary,
        repeat_consistency=repeat_payload, analysis_summary=ordered,
    )
    if not final_validation["all_consistent"]:
        raise RuntimeError(f"修复后一致性校验失败: {final_validation['errors']}")
    ordered["request_summary_validation"] = final_validation

    _write_json(run_summary_path, ordered)
    _write_json(ev_summary_path, ordered)

    run_manifest = {
        "batch_id": ordered.get("batch_id"),
        "files": {name: _file_stat(run_dir / name) for name in KEY_FILES if (run_dir / name).exists()},
        "new50_collection_files": {
            name: _file_stat(run_dir / "new50_collection" / name)
            for name in NEW50_FILES if (run_dir / "new50_collection" / name).exists()
        },
    }
    _write_json(run_dir / "stage2b_run_manifest.json", run_manifest)
    shutil.copy2(run_dir / "stage2b_run_manifest.json", ev / "stage2b_run_manifest.json")

    print(json.dumps({
        "before": before,
        "after": {
            "top_level_request_summary": derived,
            "new50_collection_request_summary": ordered["new50_collection"]["request_summary"],
            "baseline_stage2a_baseline_request_summary": ordered["baseline_stage2a"].get("baseline_request_summary"),
            "baseline_stage2a_has_request_summary_key": "request_summary" in ordered["baseline_stage2a"],
        },
        "validation": final_validation,
        "summary_sha256": _file_stat(ev_summary_path)["sha256"],
        "run_manifest_sha256": _file_stat(ev / "stage2b_run_manifest.json")["sha256"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())