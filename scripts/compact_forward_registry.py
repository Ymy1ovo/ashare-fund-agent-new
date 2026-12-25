"""维护脚本：前瞻观察 registry.json 存储瘦身（历史基线重复观察去重，幂等）。

用法：
    PYTHONUTF8=1 .venv/Scripts/python.exe scripts/compact_forward_registry.py --dry-run
    PYTHONUTF8=1 .venv/Scripts/python.exe scripts/compact_forward_registry.py
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fund.forward_observation.store import compact_registry  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="前瞻观察 registry 存储瘦身（仅去重历史基线重复观察）")
    parser.add_argument(
        "--root", default=str(ROOT / "data" / "forward_observation"),
        help="前瞻观察证据根目录（默认 data/forward_observation）")
    parser.add_argument("--dry-run", action="store_true",
                        help="只统计不写回 registry.json")
    args = parser.parse_args(argv)
    try:
        stats = compact_registry(Path(args.root), dry_run=args.dry_run)
    except Exception as exc:  # noqa: BLE001 - CLI 需要清晰报错
        print(f"registry 瘦身失败: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
