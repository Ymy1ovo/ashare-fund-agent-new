"""阶段 3B-18：生成每日基金研究日报（只读 DB/前瞻目录，写出指定输出目录）。"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_research_workbench.daily_report import (  # noqa: E402
    build_daily_research_report, export_daily_report,
)
from app.fund_research_workbench.data_access_ro import WorkbenchDataError  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成场外基金每日研究日报（研究沙盒）")
    parser.add_argument("--date", default=date.today().isoformat(),
                        help="报告日期 YYYY-MM-DD（默认本机今天）")
    parser.add_argument("--db", default=str(ROOT / "data" / "fund_agent.db"),
                        help="只读 SQLite 数据库路径")
    parser.add_argument("--forward-root",
                        default=str(ROOT / "data" / "forward_observation"),
                        help="只读前瞻观察目录")
    parser.add_argument("--out-dir", default=str(ROOT / "reports" / "daily_research"),
                        help="日报输出目录")
    parser.add_argument("--require-forward", action="store_true",
                        help="前瞻观察不可用时直接失败")
    parser.add_argument("--decision-codes", default=None,
                        help="可选：研究判断代码，1 只单基金或 2-10 只同组（逗号分隔）")
    parser.add_argument("--decision-peer-key", default=None,
                        help="可选：同类组 peer_key，自动生成整组研究判断摘要")
    args = parser.parse_args(argv)
    try:
        payload = build_daily_research_report(
            Path(args.db), report_date=args.date,
            forward_root=Path(args.forward_root),
            require_forward=bool(args.require_forward),
            decision_codes=args.decision_codes,
            decision_peer_key=args.decision_peer_key)
        ds = payload.get("decision_summary")
        if isinstance(ds, dict) and ds.get("status") not in ("found", "ok"):
            print(
                f"研究判断摘要生成失败: {ds.get('status')}: {ds.get('reason')}",
                file=sys.stderr)
            return 1
        paths = export_daily_report(payload, Path(args.out_dir))
    except (WorkbenchDataError, FileExistsError, OSError, ValueError) as exc:
        print(f"日报生成失败: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    for key, path in paths.items():
        print(f"{key}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
