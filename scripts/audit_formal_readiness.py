"""阶段 3B-47：输出正式决策就绪度只读审计（不打开门禁、不写库）。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund_research_workbench.formal_readiness import (  # noqa: E402
    build_formal_readiness, render_formal_readiness_markdown,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="正式决策就绪度只读审计（不打开门禁、不写库）")
    parser.add_argument("--db", default=str(ROOT / "data" / "fund_agent.db"),
                        help="只读 SQLite 数据库路径")
    parser.add_argument(
        "--snapshot-dir",
        default=str(ROOT / "reports" / "decision_snapshots"),
        help="历史判断快照目录（只读）")
    parser.add_argument("--as-of", default=None,
                        help="可选 as_of_date YYYY-MM-DD")
    parser.add_argument("--format", choices=("json", "markdown"), default="markdown",
                        help="stdout 输出格式（提供 --out-dir 时忽略）")
    parser.add_argument("--out-dir", default=None,
                        help="可选输出目录；写入 Markdown/JSON（拒绝覆盖）")
    args = parser.parse_args(argv)
    try:
        payload = build_formal_readiness(
            Path(args.db), Path(args.snapshot_dir), as_of_date=args.as_of)
    except Exception as exc:  # noqa: BLE001 - CLI 需要清晰报错
        print(f"正式决策就绪度审计生成失败: {type(exc).__name__}: {exc}",
              file=sys.stderr)
        return 1
    md = render_formal_readiness_markdown(payload)
    js = json.dumps(payload, ensure_ascii=False, indent=2, default=str)
    if args.out_dir:
        out = Path(args.out_dir)
        md_path = out / "formal_readiness.md"
        js_path = out / "formal_readiness.json"
        if md_path.exists() or js_path.exists():
            print(f"输出文件已存在，拒绝覆盖: {out}", file=sys.stderr)
            return 1
        out.mkdir(parents=True, exist_ok=True)
        try:
            with open(md_path, "x", encoding="utf-8", newline="\n") as f:
                f.write(md + "\n")
            with open(js_path, "x", encoding="utf-8", newline="\n") as f:
                f.write(js + "\n")
        except FileExistsError as exc:
            print(f"输出文件已存在，拒绝覆盖: {exc}", file=sys.stderr)
            return 1
        print(f"markdown: {md_path}")
        print(f"json: {js_path}")
    else:
        print(md if args.format == "markdown" else js)
    return 0 if payload.get("status") in ("ready", "blocked") else 1


if __name__ == "__main__":
    raise SystemExit(main())
