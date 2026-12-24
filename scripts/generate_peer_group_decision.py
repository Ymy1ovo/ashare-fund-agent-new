"""阶段 3B-41：同类组发现与按 peer_key 的整组研究判断（只读 DB）。"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_research_workbench.batch_decision import (  # noqa: E402
    batch_decision_to_json, render_batch_decision_markdown,
)
from app.fund_research_workbench.peer_group_decision import (  # noqa: E402
    build_peer_group_decision, list_peer_groups,
)


def _safe_name(peer_key: str) -> str:
    name = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff._-]+", "_", peer_key).strip("_")
    return name or "peer_group"


def _render_groups_markdown(doc: dict) -> str:
    lines = [
        "# 同类组发现列表（只读，不排名）", "",
        f"> {doc.get('notice')}", "",
        f"- 同类组数量：{doc.get('group_count')}",
        f"- 排序：{doc.get('ordering_note')}", "",
        "| peer_key | 成员数 | 份额数 | 可整组判断 | 说明 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for g in doc.get("groups") or []:
        lines.append(
            f"| `{g.get('peer_key')}` | {g.get('member_count')} | "
            f"{g.get('share_count')} | "
            f"{'是' if g.get('valid_for_batch_decision') else '否'} | "
            f"{g.get('batch_block_reason') or '—'} |")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="同类组发现与整组研究判断摘要（研究沙盒，不排名、不依赖持仓）")
    parser.add_argument("peer_key", nargs="?", default=None,
                        help="同类组 peer_key；与 --list 二选一")
    parser.add_argument("--list", action="store_true",
                        help="只读列出同类组（不生成判断摘要）")
    parser.add_argument("--db", default=str(ROOT / "data" / "fund_agent.db"),
                        help="只读 SQLite 数据库路径")
    parser.add_argument("--out-dir", default=None,
                        help="整组判断可选输出目录；写入 JSON/Markdown（拒绝覆盖）")
    parser.add_argument("--format", choices=("json", "markdown"), default="markdown",
                        help="stdout 输出格式（提供 --out-dir 时忽略）")
    args = parser.parse_args(argv)
    if args.list:
        if args.peer_key:
            print("--list 与 peer_key 不能同时使用", file=sys.stderr)
            return 1
        try:
            doc = list_peer_groups(Path(args.db))
        except Exception as exc:  # noqa: BLE001 - CLI 需要清晰报错
            print(f"同类组列表读取失败: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
        print(_render_groups_markdown(doc) if args.format == "markdown"
              else json.dumps(doc, ensure_ascii=False, indent=2, default=str))
        return 0
    if not args.peer_key:
        print("请提供 peer_key 或 --list", file=sys.stderr)
        return 1
    try:
        doc = build_peer_group_decision(Path(args.db), args.peer_key)
    except Exception as exc:  # noqa: BLE001 - CLI 需要清晰报错
        print(f"整组研究判断生成失败: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    md = render_batch_decision_markdown(doc)
    js = batch_decision_to_json(doc)
    if args.out_dir:
        out = Path(args.out_dir)
        base = f"peer_group_decision_{_safe_name(args.peer_key)}"
        md_path = out / f"{base}.md"
        js_path = out / f"{base}.json"
        if md_path.exists() or js_path.exists():
            print(f"输出文件已存在，拒绝覆盖: {out}", file=sys.stderr)
            return 1
        out.mkdir(parents=True, exist_ok=True)
        try:
            with open(md_path, "x", encoding="utf-8", newline="\n") as f:
                f.write(md)
            with open(js_path, "x", encoding="utf-8", newline="\n") as f:
                f.write(js)
        except FileExistsError as exc:
            print(f"输出文件已存在，拒绝覆盖: {exc}", file=sys.stderr)
            return 1
        print(f"markdown: {md_path}")
        print(f"json: {js_path}")
    else:
        print(md if args.format == "markdown" else js)
    return 0 if doc.get("status") == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
