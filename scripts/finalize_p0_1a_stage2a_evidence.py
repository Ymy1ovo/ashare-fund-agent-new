"""Copy Stage 2A run outputs into the committed evidence directory.

Compresses raw responses and qualified dataset; writes a recursive SHA256SUMS
file covering all evidence files (including sample_selection/).
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import shutil
import tarfile
from pathlib import Path

COPY_FILES = [
    "dry_run_summary.json", "batch_manifest.json", "coverage_summary.csv",
    "quarantine_manifest.csv", "quarantine_reason_summary.csv", "request_log.csv",
    "raw_manifest.csv", "raw_manifest.json", "per_etf_metrics.csv",
    "category_summary.csv", "category_summary.json", "request_timing_summary.csv",
    "focus_bond_price_conflicts.csv", "focus_crossborder_missing.csv",
    "focus_szse_zero_anomalies.csv", "stage1_comparison.csv",
    "samples_50.csv", "samples_50.json", "stage2a_analysis_summary.json",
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
    ev.mkdir(parents=True, exist_ok=True)
    for name in COPY_FILES:
        src = run_dir / name
        if src.exists():
            shutil.copy2(src, ev / name)
    # qualified daily gzip
    with (run_dir / "qualified_daily.csv").open("rb") as fi, gzip.open(ev / "qualified_daily.csv.gz", "wb", compresslevel=9) as fo:
        shutil.copyfileobj(fi, fo)
    # raw responses tar.gz preserving relative raw_path
    raw_root = run_dir / "raw"
    with tarfile.open(ev / "raw_responses.tar.gz", "w:gz", compresslevel=9) as tf:
        for p in sorted(raw_root.rglob("*")):
            if p.is_file():
                tf.add(p, arcname=p.relative_to(run_dir).as_posix())
    # recursive SHA256SUMS
    lines = []
    for p in sorted(ev.rglob("*")):
        if p.is_file() and p.name != "SHA256SUMS.txt":
            lines.append(f"{_sha256_bytes(p.read_bytes())}  {p.relative_to(ev).as_posix()}")
    (ev / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"evidence_dir": str(ev), "files": len(lines), "total_bytes": sum(p.stat().st_size for p in ev.rglob('*') if p.is_file())}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
