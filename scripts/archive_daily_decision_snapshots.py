"""阶段 3B-45：手动批量归档历史研究判断快照（只追加、重复跳过，不写数据库）。"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path
from typing import Any, Callable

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
    build_peer_group_decision, list_peer_groups,
)


def _split_codes(raw: str) -> list[str]:
    return [
        x.strip() for x in raw.replace("，", " ").replace(",", " ").split()
        if x.strip()
    ]


def collect_targets(
    args: argparse.Namespace, db: Path,
) -> list[tuple[str, str, Callable[[], dict[str, Any]]]]:
    targets: list[tuple[str, str, Callable[[], dict[str, Any]]]] = []
    seen: set[tuple[str, str]] = set()

    def add(label: str, typ: str, key: str,
            builder: Callable[[], dict[str, Any]]) -> None:
        if (typ, key) in seen:
            return
        seen.add((typ, key))
        targets.append((label, typ, builder))

    for code in args.code:
        c = str(code).strip()
        add(f"single:{c}", "single", c,
            lambda c=c: build_decision_brief(c, db))
    for raw in args.codes:
        codes = _split_codes(str(raw))
        key = ",".join(sorted(codes))
        add(f"batch:{key}", "batch", key,
            lambda codes=codes: build_batch_decision_summary(db, codes))
    for pk in args.peer_key:
        k = str(pk).strip()
        add(f"peer_group:{k}", "peer_group", k,
            lambda k=k: build_peer_group_decision(db, k))
    if args.peer_groups:
        listing = list_peer_groups(db)
        for g in listing.get("groups") or []:
            if g.get("valid_for_batch_decision") is True:
                k = str(g.get("peer_key"))
                add(f"peer_group:{k}", "peer_group", k,
                    lambda k=k: build_peer_group_decision(db, k))
    return targets


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="手动批量归档研究判断历史快照（只追加、重复跳过、不写数据库）")
    parser.add_argument("--date", default=date.today().isoformat(),
                        help="快照日期 YYYY-MM-DD")
    parser.add_argument("--db", default=str(ROOT / "data" / "fund_agent.db"),
                        help="只读 SQLite 数据库路径")
    parser.add_argument("--out-dir",
                        default=str(ROOT / "reports" / "decision_snapshots"),
                        help="历史判断快照目录（只追加，重复跳过）")
    parser.add_argument("--code", action="append", default=[],
                        help="单基金 6 位代码，可重复提供")
    parser.add_argument("--codes", action="append", default=[],
                        help="批量判断代码（逗号或空格分隔，2-10 只同组），可重复提供")
    parser.add_argument("--peer-key", action="append", default=[],
                        help="同类组 peer_key，可重复提供")
    parser.add_argument("--peer-groups", action="store_true",
                        help="归档所有可整组判断的同类组（peer_key 字典序）")
    args = parser.parse_args(argv)
    db = Path(args.db)
    out_dir = Path(args.out_dir)
    try:
        targets = collect_targets(args, db)
    except Exception as exc:  # noqa: BLE001 - CLI 需要清晰报错
        print(f"目标收集失败: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    if not targets:
        print("请至少提供 --code / --codes / --peer-key / --peer-groups 之一",
              file=sys.stderr)
        return 1
    archived = skipped = errors = 0
    for label, typ, builder in targets:
        expected = "found" if typ == "single" else "ok"
        try:
            doc = builder()
            if doc.get("status") != expected:
                errors += 1
                print(
                    f"[error] {label}: status={doc.get('status')}; "
                    f"reason={doc.get('reason')}", file=sys.stderr)
                continue
            saved = archive_decision_snapshot(doc, out_dir, typ, args.date)
        except FileExistsError as exc:
            skipped += 1
            print(f"[skipped-exists] {label}: {exc}")
            continue
        except Exception as exc:  # noqa: BLE001 - CLI 需要清晰报错
            errors += 1
            print(
                f"[error] {label}: {type(exc).__name__}: {exc}",
                file=sys.stderr)
            continue
        archived += 1
        print(f"[archived] {label}: {saved['snapshot_id']}")
    print(f"summary: archived={archived} skipped={skipped} errors={errors}")
    return 0 if errors == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
