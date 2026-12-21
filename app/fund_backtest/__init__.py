"""独立场外基金回测模块（3B-10.1 MVP 研究沙盒，不作为正式投资建议）。"""
from app.fund_backtest.engine import (
    DailyEquityPoint, FundBacktestConfig, FundBacktestEngine,
    FundBacktestResult, build_dca_orders, build_lump_sum_order,
    nav_records_to_map,
)
from app.fund_backtest.fees import (
    calc_holding_days, resolve_purchase_fee, resolve_redeem_fee,
)
from app.fund_backtest.ledger import FundLedger
from app.fund_backtest.models import (
    FeeBreakdown, FeeTier, FundBacktestError, FundRuleError, FundRuleSpec,
    InsufficientBalanceError, InsufficientSharesError, OrderRequest,
    PendingOrder, ShareLot, TradeConfirmation,
)

__all__ = [
    "DailyEquityPoint", "FeeBreakdown", "FeeTier", "FundBacktestConfig",
    "FundBacktestEngine", "FundBacktestError", "FundBacktestResult",
    "FundLedger",
    "FundRuleError", "FundRuleSpec", "InsufficientBalanceError",
    "InsufficientSharesError", "OrderRequest", "PendingOrder",
    "ShareLot", "TradeConfirmation", "build_dca_orders",
    "build_lump_sum_order", "calc_holding_days", "nav_records_to_map",
    "resolve_purchase_fee", "resolve_redeem_fee",
]
