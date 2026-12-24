"""阶段 3B-44：归档单基金/批量/同类组研究判断历史快照（只追加文件，不写数据库）。"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_research_workbench.batch_decision import (  # noqa: E402
    build_batch_decision_summary,
)
from app.fund_research_workbench.decision_brief import (  # noqa: E402
    build_decision_brief,
)
from app.fund_research_workbench.decision_history import (  # noqa: E402
    archive_decision_snapshot,
)
from app.fund_research_workbench.peer_group_decision import (  # noqa: E402
    build_peer_group_decision,
)


def _parse_codes(raw: str) -> list[str]:
    return [
        x.strip() for x in raw.replace("，", " ").replace(",", " ").split()
        if x.strip()
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="归档研究判断历史快照（只追加不覆盖，不写数据库）")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--code", help="单基金 6 位代码")
    group.add_argument("--codes", help="批量研究判断代码（逗号或空格分隔，2-10 只同组）")
    group.add_argument("--peer-key", help="同类组 peer_key（如 active_equity|中证800）")
    parser.add_argument("--date", default=date.today().isoformat(),
                        help="快照日期 YYYY-MM-DD")
    parser.add_argument("--db", default=str(ROOT / "data" / "fund_agent.db"),
                        help="只读 SQLite 数据库路径")
    parser.add_argument("--out-dir", default=str(ROOT / "reports" / "decision_snapshots"),
                        help="历史判断快照目录（只追加不覆盖）")
    args = parser.parse_args(argv)
    db = Path(args.db)
    try:
        if args.code:
            doc = build_decision_brief(args.code, db)
            typ, expected = "single", "found"
        elif args.codes:
            doc = build_batch_decision_summary(db, _parse_codes(args.codes))
            typ, expected = "batch", "ok"
        else:
            doc = build_peer_group_decision(db, args.peer_key)
            typ, expected = "peer_group", "ok"
        if doc.get("status") != expected:
            print(
                f"研究判断生成失败: status={doc.get('status')}; reason={doc.get('reason')}",
                file=sys.stderr)
            return 1
        saved = archive_decision_snapshot(doc, Path(args.out_dir), typ, args.date)
    except FileExistsError as exc:
        print(f"历史判断快照已存在，拒绝覆盖: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - CLI 需要清晰报错
        print(f"研究判断历史快照归档失败: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(f"snapshot_id: {saved['snapshot_id']}")
    print(f"path: {saved['path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
