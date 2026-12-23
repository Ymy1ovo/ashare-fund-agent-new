"""阶段 3B-30：场外基金数据补录准备清单 CLI（只读 DB，写出指定目录）。"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_research_workbench.backfill_prep import (  # noqa: E402
    build_backfill_gap_manifest, export_backfill_manifest,
)
from app.fund_research_workbench.data_access_ro import WorkbenchDataError  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="场外基金数据补录准备清单（只读，不写正式库）")
    parser.add_argument("--db", default=str(ROOT / "data" / "fund_agent.db"))
    parser.add_argument("--out-dir", default=str(ROOT / "reports" / "data_backfill"))
    parser.add_argument("--prefix", default="fund_data_backfill_manifest")
    args = parser.parse_args(argv)
    try:
        manifest = build_backfill_gap_manifest(Path(args.db))
        paths = export_backfill_manifest(
            manifest, Path(args.out_dir), prefix=args.prefix)
    except (WorkbenchDataError, FileExistsError, OSError, ValueError) as exc:
        print(f"数据补录准备清单生成失败: {type(exc).__name__}: {exc}",
              file=sys.stderr)
        return 1
    for key, path in paths.items():
        print(f"{key}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
