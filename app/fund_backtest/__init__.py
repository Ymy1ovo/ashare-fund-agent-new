"""独立场外基金回测模块（3B-10.1 MVP 研究沙盒，不作为正式投资建议）。"""
from app.fund_backtest.adapter import (
    build_rule_from_db, load_fund_fee_tiers, load_fund_nav_map,
    list_funds_for_backtest, load_fund_dividends, load_open_closed_periods,
    run_fund_backtest_from_db,
)
from app.fund_backtest.annual_fees import (
    ANNUAL_FEE_NOTE, ANNUAL_FEE_TYPES, REQUIRED_ANNUAL_FEE_TYPES,
    AnnualFeeRates, load_annual_fee_rates, reconcile_annual_fees,
)
from app.fund_backtest.engine import (
    DailyEquityPoint, FundBacktestConfig, FundBacktestEngine,
    FundBacktestResult, build_dca_orders, build_lump_sum_order,
    nav_records_to_map,
)
from app.fund_backtest.fees import (
    calc_holding_days, resolve_purchase_fee, resolve_redeem_fee,
)
from app.fund_backtest.ledger import FundLedger
from app.fund_backtest.holding import (
    VALID_HOLDING_PERIOD_MODES, detect_holding_period_hint, holding_period_state,
    normalize_holding_period, summarize_redeemable,
)
from app.fund_backtest.metrics import (
    FundPerformanceSummary, calc_daily_returns, calc_max_drawdown,
    format_summary_dict, summarize_fund_backtest,
)
from app.fund_backtest.models import (
    DividendEvent, DividendEventReceipt, DividendRecord, FeeBreakdown, FeeTier,
    FundBacktestError, FundRuleError, FundRuleSpec,
    InsufficientBalanceError, InsufficientSharesError, OpenClosedPeriod,
    OrderRequest, PendingOrder, ShareLot, TradeConfirmation,
    closed_period_full_held, ensure_open_period_for_trade,
    normalize_open_closed_periods, open_closed_period_for_date,
)
from app.fund_backtest.portfolio import (
    PortfolioFundPlan, build_portfolio_orders, format_portfolio_summary_dict,
    portfolio_breakdown, run_portfolio_backtest, run_portfolio_backtest_from_db,
)
from app.fund_backtest.report_export import (
    build_breakdown_csv, build_confirmations_csv, build_dividends_csv,
    build_equity_curve_csv, build_rejected_orders_csv, build_summary_csv,
    export_backtest_report, render_backtest_report_html,
    render_backtest_report_markdown, validate_report_inputs,
)

__all__ = [
    "DailyEquityPoint", "FeeBreakdown", "FeeTier", "FundBacktestConfig",
    "FundBacktestEngine", "FundBacktestError", "FundBacktestResult",
    "FundLedger", "FundPerformanceSummary",
    "FundRuleError", "FundRuleSpec", "InsufficientBalanceError",
    "InsufficientSharesError", "OpenClosedPeriod", "OrderRequest", "PendingOrder",
    "ShareLot", "TradeConfirmation", "build_dca_orders",
    "closed_period_full_held", "ensure_open_period_for_trade",
    "normalize_open_closed_periods", "open_closed_period_for_date",
    "DividendEvent", "DividendEventReceipt", "DividendRecord",
    "build_lump_sum_order", "calc_daily_returns", "calc_holding_days",
    "calc_max_drawdown", "format_summary_dict", "nav_records_to_map",
    "resolve_purchase_fee", "resolve_redeem_fee",
    "summarize_fund_backtest",
    "build_rule_from_db", "list_funds_for_backtest", "load_fund_fee_tiers",
    "load_fund_dividends", "load_fund_nav_map", "load_open_closed_periods",
    "run_fund_backtest_from_db",
    "PortfolioFundPlan", "build_portfolio_orders", "format_portfolio_summary_dict",
    "portfolio_breakdown", "run_portfolio_backtest", "run_portfolio_backtest_from_db",
    "render_backtest_report_markdown", "render_backtest_report_html",
    "build_summary_csv", "build_equity_curve_csv", "build_confirmations_csv",
    "build_dividends_csv", "build_rejected_orders_csv", "build_breakdown_csv",
    "export_backtest_report", "validate_report_inputs",
    "VALID_HOLDING_PERIOD_MODES", "detect_holding_period_hint",
    "holding_period_state", "normalize_holding_period", "summarize_redeemable",
    "AnnualFeeRates", "ANNUAL_FEE_TYPES", "REQUIRED_ANNUAL_FEE_TYPES",
    "ANNUAL_FEE_NOTE", "load_annual_fee_rates", "reconcile_annual_fees",
]
