"""阶段 3B-23：数据覆盖只读审计 CLI（只读 DB，写出指定目录）。"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_research_workbench.data_access_ro import WorkbenchDataError  # noqa: E402
from app.fund_research_workbench.data_gap_audit import (  # noqa: E402
    audit_data_coverage, export_data_gap_audit,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="场外基金数据覆盖只读审计（研究沙盒）")
    parser.add_argument("--db", default=str(ROOT / "data" / "fund_agent.db"))
    parser.add_argument("--out-dir", default=str(ROOT / "reports" / "data_audit"))
    parser.add_argument("--prefix", default="fund_data_gap_audit")
    args = parser.parse_args(argv)
    try:
        payload = audit_data_coverage(Path(args.db))
        paths = export_data_gap_audit(payload, Path(args.out_dir),
                                      prefix=args.prefix)
    except (WorkbenchDataError, FileExistsError, OSError, ValueError) as exc:
        print(f"数据覆盖审计失败: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    for key, path in paths.items():
        print(f"{key}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
