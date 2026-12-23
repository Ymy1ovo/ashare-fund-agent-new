"""阶段 3B-31：采集缺失年度费率的 F10 第三方 C 级证据（只读 DB，不写正式库）。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_research_workbench.backfill_prep import (  # noqa: E402
    build_backfill_gap_manifest, validate_backfill_manifest,
)
from app.fund_research_workbench.data_access_ro import WorkbenchDataError  # noqa: E402
from app.fund_research_workbench.f10_fee_backfill import (  # noqa: E402
    F10_ANNUAL_TYPES, collect_f10_fee_evidence,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="采集 F10 年度费率证据清单（只读 DB，不写正式库）")
    parser.add_argument("--db", default=str(ROOT / "data" / "fund_agent.db"))
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--prefix", default="f10_fee_evidence")
    parser.add_argument("--delay", type=float, default=0.1)
    parser.add_argument("--timeout", type=int, default=15)
    args = parser.parse_args(argv)
    try:
        gap = build_backfill_gap_manifest(Path(args.db))
        annual = set(F10_ANNUAL_TYPES)
        codes = sorted({
            item["share_code"] for item in gap["missing_fee_items"]
            if annual & set(item["missing_fee_types"])
        })
        evidence = collect_f10_fee_evidence(
            codes, timeout=args.timeout, delay_seconds=args.delay)
        validated = validate_backfill_manifest(evidence)
        evidence["validation"] = {
            "valid": validated["valid"],
            "error_count": validated["error_count"],
            "errors": validated["errors"],
        }
        out_dir = Path(args.out_dir)
        if not out_dir.is_dir():
            raise ValueError(f"输出目录不存在或不是目录: {out_dir}")
        stamp = evidence["generated_at"][:10]
        out = out_dir / f"{args.prefix}_{stamp}.json"
        if out.exists():
            raise FileExistsError(f"拒绝覆盖已有文件: {out}")
        out.write_text(json.dumps(evidence, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        print(f"manifest: {out}")
        print(json.dumps({
            "requested_codes": len(codes),
            "item_count": len(evidence["items"]),
            "error_count": len(evidence["errors"]),
            "validation_valid": validated["valid"],
        }, ensure_ascii=False))
    except (WorkbenchDataError, FileExistsError, OSError, ValueError) as exc:
        print(f"F10 证据采集失败: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
