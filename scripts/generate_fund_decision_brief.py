"""阶段 3B-38：生成单基金研究判断卡（只读 DB，不依赖用户持仓）。"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_research_workbench.decision_brief import (  # noqa: E402
    build_decision_brief, decision_to_json, render_decision_brief_markdown,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="生成场外基金研究判断卡（研究沙盒，不依赖持仓）")
    parser.add_argument("code", help="6 位基金/份额代码")
    parser.add_argument("--db", default=str(ROOT / "data" / "fund_agent.db"),
                        help="只读 SQLite 数据库路径")
    parser.add_argument("--out-dir", default=None,
                        help="可选输出目录；提供时写入 JSON 与 Markdown（拒绝覆盖）")
    parser.add_argument("--format", choices=("json", "markdown"), default="markdown",
                        help="输出到 stdout 的格式（提供 --out-dir 时忽略）")
    args = parser.parse_args(argv)
    try:
        doc = build_decision_brief(args.code, Path(args.db))
    except Exception as exc:  # noqa: BLE001 - CLI 需要清晰报错
        print(f"研究判断卡生成失败: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    md = render_decision_brief_markdown(doc)
    js = decision_to_json(doc)
    if args.out_dir:
        out = Path(args.out_dir)
        md_path = out / f"decision_brief_{args.code}.md"
        js_path = out / f"decision_brief_{args.code}.json"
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
    return 0 if doc.get("status") == "found" else 1


if __name__ == "__main__":
    raise SystemExit(main())
