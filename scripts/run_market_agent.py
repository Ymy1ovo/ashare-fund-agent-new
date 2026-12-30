"""W25 全市场基金研究与 8% 目标决策 Agent 命令行入口。

用法示例：
  python scripts/run_market_agent.py refresh-strategy
  python scripts/run_market_agent.py refresh-universe
  python scripts/run_market_agent.py backtest-8pct
  python scripts/run_market_agent.py brief
  python scripts/run_market_agent.py ask "今天市场什么状态？"
  python scripts/run_market_agent.py holdings-check '{"110020":0.5,"000015":0.5}'
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.market_agent.agent import (  # noqa: E402
    answer_question,
    diagnose_holdings,
    render_holdings_markdown,
)
from app.market_agent.market_analysis import (  # noqa: E402
    build_daily_brief,
    save_brief_files,
)
from app.market_agent.store import (  # noqa: E402
    default_formal_db_path,
    default_market_db_path,
    load_strategy_history,
    refresh_market_universe,
    save_strategy_run,
    seed_strategy_history,
)
from app.market_agent.strategy import (  # noqa: E402
    STRATEGY_ID,
    run_backtest_8pct,
)
from app.market_agent.utils import (  # noqa: E402
    IS_FORMAL_ADVICE,
    RESEARCH_ONLY,
    MarketAgentError,
    dumps_json_safe,
    format_pct,
)


def _common_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--market-db", default=str(default_market_db_path()),
                        help="独立市场快照库路径（默认 data/market_agent.db）")
    parser.add_argument("--formal-db", default=str(default_formal_db_path()),
                        help="正式研究库路径（只读，默认 data/fund_agent.db）")


def _print_json(payload: Any) -> None:
    print(dumps_json_safe(payload))


def cmd_refresh_universe(args: argparse.Namespace) -> int:
    summary = refresh_market_universe(
        args.market_db, formal_db_path=args.formal_db,
    )
    stats = summary["stats"]
    out = {
        "snapshot_date": summary["snapshot_date"],
        "universe_total": summary["universe_total"],
        "snapshot_total": summary["snapshot_total"],
        "valid_nav_total": summary["valid_nav_total"],
        "up_count": stats["up_count"],
        "down_count": stats["down_count"],
        "flat_count": stats["flat_count"],
        "up_ratio": stats["up_ratio"],
        "median_return": stats["median_return"],
        "purchase_allowed_count": stats["purchase_allowed_count"],
        "redeem_allowed_count": stats["redeem_allowed_count"],
        "market_db_path": summary["market_db_path"],
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
    }
    _print_json(out)
    return 0


def cmd_refresh_strategy(args: argparse.Namespace) -> int:
    summary = seed_strategy_history(
        args.market_db, args.formal_db, fetch_missing=True,
    )
    _print_json({
        "market_db_path": summary["market_db_path"],
        "fund_codes": summary["fund_codes"],
        "total_rows": summary["total_rows"],
        "codes": summary["codes"],
        "errors": summary["errors"],
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
    })
    return 0


def _ensure_history(args: argparse.Namespace) -> dict[str, list[dict[str, Any]]]:
    _meta, histories = load_strategy_history(args.market_db)
    if histories:
        return histories
    raise MarketAgentError(
        "市场库尚无策略候选历史；请先运行 refresh-strategy 准备候选基金总收益历史。")


def cmd_backtest(args: argparse.Namespace) -> int:
    histories = _ensure_history(args)
    result = run_backtest_8pct(
        histories=histories,
        market_db_path=args.market_db,
        formal_db_path=args.formal_db,
        include_curve=args.include_curve,
        with_cost_sensitivity=True,
        with_benchmarks=True,
    )
    save_strategy_run(
        args.market_db, result, formal_db_path=args.formal_db,
    )
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    summary_result = dict(result)
    summary_result.pop("equity_curve", None)
    json_path = out_dir / "strategy_backtest_8pct.json"
    json_path.write_text(dumps_json_safe(summary_result), encoding="utf-8")
    m = result["metrics"]
    print(dumps_json_safe({
        "strategy_id": STRATEGY_ID,
        "start_date": result["start_date"],
        "end_date": result["end_date"],
        "metrics": m,
        "benchmarks": result["benchmarks"],
        "cost_sensitivity": result["cost_sensitivity"],
        "target_weights": result["target_weights"],
        "output_json": str(json_path),
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
    }))
    return 0


def cmd_brief(args: argparse.Namespace) -> int:
    strategy_result = None
    _meta, histories = load_strategy_history(args.market_db)
    if histories:
        strategy_result = run_backtest_8pct(
            histories=histories, market_db_path=args.market_db,
            formal_db_path=args.formal_db, include_curve=False,
        )
    brief = build_daily_brief(
        args.market_db, formal_db_path=args.formal_db,
        strategy_result=strategy_result, save_to_db=True,
    )
    files = save_brief_files(brief, args.output_dir)
    m = ((brief["payload"].get("strategy_summary") or {}).get("metrics") or {})
    print(dumps_json_safe({
        "brief_date": brief["brief_date"],
        "files": files,
        "strategy_cagr": m.get("cagr"),
        "strategy_max_drawdown": m.get("max_drawdown"),
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
    }))
    return 0


def cmd_ask(args: argparse.Namespace) -> int:
    result = answer_question(
        args.question,
        market_db_path=args.market_db,
        formal_db_path=args.formal_db,
        holdings=args.holdings,
    )
    if args.json:
        print(dumps_json_safe(result))
    else:
        print(result.get("answer") or "")
    return 0


def cmd_holdings_check(args: argparse.Namespace) -> int:
    payload: Any = args.holdings
    if args.file:
        payload = Path(args.file).read_text(encoding="utf-8")
    diag = diagnose_holdings(
        payload, market_db_path=args.market_db, formal_db_path=args.formal_db,
    )
    if args.json:
        print(dumps_json_safe(diag))
    else:
        print(render_holdings_markdown(diag))
    return 0


def cmd_all(args: argparse.Namespace) -> int:
    hist = seed_strategy_history(args.market_db, args.formal_db, fetch_missing=True)
    ref = refresh_market_universe(args.market_db, formal_db_path=args.formal_db)
    _meta, histories = load_strategy_history(args.market_db)
    result = run_backtest_8pct(
        histories=histories, market_db_path=args.market_db,
        formal_db_path=args.formal_db, include_curve=False,
    )
    save_strategy_run(args.market_db, result, formal_db_path=args.formal_db)
    brief = build_daily_brief(
        args.market_db, formal_db_path=args.formal_db,
        strategy_result=result, save_to_db=True,
    )
    files = save_brief_files(brief, args.output_dir)
    print(dumps_json_safe({
        "history": {"fund_codes": hist["fund_codes"], "total_rows": hist["total_rows"]},
        "snapshot": {"snapshot_date": ref["snapshot_date"],
                     "universe_total": ref["universe_total"],
                     "snapshot_total": ref["snapshot_total"]},
        "strategy_cagr": result["metrics"]["cagr"],
        "strategy_max_drawdown": result["metrics"]["max_drawdown"],
        "formatted_cagr": format_pct(result["metrics"]["cagr"]),
        "files": files,
        "research_only": RESEARCH_ONLY,
        "is_formal_advice": IS_FORMAL_ADVICE,
    }))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="W25 全市场基金研究 / 8% 目标决策 Agent（研究沙盒，不构成正式投资建议）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("refresh-universe", help="抓取全市场基金清单与最新净值/申赎快照")
    _common_args(p)
    p.set_defaults(func=cmd_refresh_universe)

    p = sub.add_parser("refresh-strategy", help="准备 8% 策略候选基金总收益历史")
    _common_args(p)
    p.set_defaults(func=cmd_refresh_strategy)

    p = sub.add_parser("backtest-8pct", help="运行 8% 目标策略回测并保存结果")
    _common_args(p)
    p.add_argument("--output-dir", default=str(ROOT / "reports" / "market_agent"))
    p.add_argument("--include-curve", action="store_true", help="在内存结果中包含每日净值曲线（不写入精简JSON）")
    p.set_defaults(func=cmd_backtest)

    p = sub.add_parser("brief", help="生成每日市场研究简报")
    _common_args(p)
    p.add_argument("--output-dir", default=str(ROOT / "reports" / "market_agent"))
    p.set_defaults(func=cmd_brief)

    p = sub.add_parser("ask", help="向决策 Agent 提问")
    _common_args(p)
    p.add_argument("question")
    p.add_argument("--holdings", default=None, help="可选持仓 JSON / code->weight 映射")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_ask)

    p = sub.add_parser("holdings-check", help="持仓偏离诊断")
    _common_args(p)
    p.add_argument("holdings", nargs="?", default=None, help="持仓 JSON 字符串")
    p.add_argument("--file", default=None, help="持仓 JSON 文件")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_holdings_check)

    p = sub.add_parser("all", help="刷新策略历史 + 全市场快照 + 回测 + 简报")
    _common_args(p)
    p.add_argument("--output-dir", default=str(ROOT / "reports" / "market_agent"))
    p.set_defaults(func=cmd_all)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except MarketAgentError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
