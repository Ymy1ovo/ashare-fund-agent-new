"""W26 全市场历史净值/收益/评分与市场宽度表结构（独立市场库）。"""
from __future__ import annotations

W26_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS market_fund_nav_history (
    fund_code TEXT NOT NULL,
    nav_date TEXT NOT NULL,
    unit_nav REAL,
    acc_nav REAL,
    daily_return REAL,
    per_10k_yield REAL,
    seven_day_annual REAL,
    PRIMARY KEY (fund_code, nav_date)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS market_history_fund_status (
    fund_code TEXT PRIMARY KEY,
    fund_name TEXT,
    fund_type TEXT,
    status TEXT NOT NULL,
    nav_kind TEXT,
    row_count INTEGER NOT NULL DEFAULT 0,
    min_date TEXT,
    max_date TEXT,
    source TEXT,
    attempts INTEGER NOT NULL DEFAULT 1,
    last_error TEXT,
    fetched_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS market_history_ingest_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_mode TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    total_codes INTEGER NOT NULL DEFAULT 0,
    processed_codes INTEGER NOT NULL DEFAULT 0,
    ok_codes INTEGER NOT NULL DEFAULT 0,
    empty_codes INTEGER NOT NULL DEFAULT 0,
    failed_codes INTEGER NOT NULL DEFAULT 0,
    rows_written INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS market_fund_metrics (
    fund_code TEXT PRIMARY KEY,
    fund_name TEXT,
    fund_type TEXT,
    nav_kind TEXT,
    history_start TEXT,
    history_end TEXT,
    history_rows INTEGER,
    latest_unit_nav REAL,
    latest_acc_nav REAL,
    latest_daily_return REAL,
    latest_seven_day_annual REAL,
    return_1m REAL,
    return_3m REAL,
    return_6m REAL,
    return_1y REAL,
    return_3y REAL,
    return_5y REAL,
    cagr_3y REAL,
    cagr_5y REAL,
    cagr_since_inception REAL,
    vol_1y REAL,
    vol_3y REAL,
    max_drawdown_1y REAL,
    max_drawdown_3y REAL,
    max_drawdown_5y REAL,
    max_drawdown_since REAL,
    sharpe_1y REAL,
    sharpe_3y REAL,
    calmar_3y REAL,
    positive_days_ratio_1y REAL,
    above_ma200 INTEGER,
    ma200_rising INTEGER,
    momentum_12m REAL,
    momentum_6m REAL,
    trend_state TEXT,
    score_composite REAL,
    outlier_days INTEGER NOT NULL DEFAULT 0,
    quality_flag TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS market_breadth_daily (
    trade_date TEXT PRIMARY KEY,
    fund_count INTEGER NOT NULL,
    return_count INTEGER NOT NULL,
    up_count INTEGER NOT NULL,
    down_count INTEGER NOT NULL,
    flat_count INTEGER NOT NULL,
    up_ratio REAL,
    median_return REAL,
    avg_return REAL,
    composite_index REAL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS market_type_metrics (
    as_of_date TEXT NOT NULL,
    fund_type TEXT NOT NULL,
    fund_count INTEGER NOT NULL,
    with_1y_count INTEGER,
    median_return_1m REAL,
    median_return_3m REAL,
    median_return_6m REAL,
    median_return_1y REAL,
    median_return_3y REAL,
    median_max_drawdown_1y REAL,
    median_max_drawdown_3y REAL,
    median_sharpe_1y REAL,
    median_sharpe_3y REAL,
    up_ratio_1m REAL,
    best_return_1y REAL,
    worst_return_1y REAL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (as_of_date, fund_type)
);

CREATE INDEX IF NOT EXISTS idx_market_nav_snapshot_fund_date
    ON market_nav_snapshot(fund_code, snapshot_date);
CREATE INDEX IF NOT EXISTS idx_market_nav_snapshot_type_date
    ON market_nav_snapshot(fund_type, snapshot_date);
CREATE INDEX IF NOT EXISTS idx_market_fund_metrics_type
    ON market_fund_metrics(fund_type);
CREATE INDEX IF NOT EXISTS idx_market_fund_metrics_score
    ON market_fund_metrics(score_composite);
"""
