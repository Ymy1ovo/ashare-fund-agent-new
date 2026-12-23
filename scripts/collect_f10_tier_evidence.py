"""阶段 3B-35：采集缺失的 F10 申购/赎回费率阶梯证据（只读 DB，不写正式库）。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_research_workbench.data_access_ro import WorkbenchDataError  # noqa: E402
from app.fund_research_workbench.f10_tier_backfill import (  # noqa: E402
    collect_f10_tier_evidence, list_tier_gap_codes, validate_tier_manifest,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="采集 F10 申购/赎回费率阶梯证据（只读 DB，不写正式库）")
    parser.add_argument("--db", default=str(ROOT / "data" / "fund_agent.db"))
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--prefix", default="f10_tier_evidence")
    parser.add_argument("--delay", type=float, default=0.2)
    parser.add_argument("--timeout", type=int, default=20)
    parser.add_argument("--include-terminated", action="store_true")
    args = parser.parse_args(argv)
    try:
        codes = list_tier_gap_codes(
            Path(args.db), include_terminated=args.include_terminated)
        evidence = collect_f10_tier_evidence(
            codes, timeout=args.timeout, delay_seconds=args.delay)
        validated = validate_tier_manifest(evidence)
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
            "skipped_count": len(evidence.get("skipped") or []),
            "validation_valid": validated["valid"],
        }, ensure_ascii=False))
    except (WorkbenchDataError, FileExistsError, OSError, ValueError) as exc:
        print(f"F10 阶梯证据采集失败: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
