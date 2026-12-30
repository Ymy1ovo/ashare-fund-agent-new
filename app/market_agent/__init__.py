"""W25 全市场基金研究/决策 Agent 包。"""
from app.market_agent.agent import (
    answer_question,
    diagnose_holdings,
    lookup_fund,
    render_holdings_markdown,
)
from app.market_agent.analytics import (
    compute_all_market_metrics,
    get_full_market_overview,
    get_fund_full_profile,
    get_market_regime,
    get_metrics_status,
    get_type_rotation,
    screen_funds,
)
from app.market_agent.backtest_universe import run_full_universe_backtest
from app.market_agent.decision import (
    build_decision,
    build_full_universe_target,
    render_decision_markdown,
)
from app.market_agent.history_ingest import (
    ingest_fund_history,
    parse_pingzhongdata,
    update_history_from_snapshot,
)
from app.market_agent.market_analysis import (
    analyze_market,
    build_daily_brief,
    render_brief_markdown,
)
from app.market_agent.store import (
    default_market_db_path,
    ensure_market_schema,
    get_latest_snapshot,
    load_strategy_history,
    refresh_market_universe,
    seed_strategy_history,
)
from app.market_agent.strategy import (
    BACKTEST_START_DATE,
    CANDIDATES,
    STRATEGY_ID,
    build_target_portfolio,
    run_backtest_8pct,
)
from app.market_agent.utils import (
    IS_FORMAL_ADVICE,
    RESEARCH_DISCLAIMER,
    RESEARCH_ONLY,
    MarketAgentError,
)

__all__ = [
    "BACKTEST_START_DATE", "CANDIDATES", "IS_FORMAL_ADVICE",
    "MarketAgentError", "RESEARCH_DISCLAIMER", "RESEARCH_ONLY",
    "STRATEGY_ID", "analyze_market", "answer_question",
    "build_daily_brief", "build_decision", "build_full_universe_target",
    "build_target_portfolio", "compute_all_market_metrics",
    "default_market_db_path", "diagnose_holdings", "ensure_market_schema",
    "get_full_market_overview", "get_fund_full_profile", "get_latest_snapshot",
    "get_market_regime", "get_metrics_status", "get_type_rotation",
    "ingest_fund_history", "load_strategy_history", "lookup_fund",
    "parse_pingzhongdata", "refresh_market_universe", "render_brief_markdown",
    "render_decision_markdown", "render_holdings_markdown",
    "run_backtest_8pct", "run_full_universe_backtest", "screen_funds",
    "seed_strategy_history", "update_history_from_snapshot",
]
