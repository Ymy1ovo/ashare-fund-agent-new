-- 阶段 3B-9.19：场外基金组合、当前持仓与历史持仓快照（只增表，不改既有基金/ETF 表）
-- 迁移由 app.portfolio.migration.ensure_portfolio_schema() 显式执行；
-- 不在 app.main / init_db / DSH 任务中隐式执行；正式库未授权前不得直接执行。

CREATE TABLE IF NOT EXISTS portfolio (
    portfolio_id INTEGER PRIMARY KEY AUTOINCREMENT,
    portfolio_name TEXT NOT NULL,
    currency TEXT NOT NULL DEFAULT 'CNY',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS portfolio_holding (
    holding_id INTEGER PRIMARY KEY AUTOINCREMENT,
    portfolio_id INTEGER NOT NULL,
    fund_code TEXT NOT NULL,
    fund_name TEXT NOT NULL,
    share_code TEXT,
    shares REAL,
    market_value REAL,
    cost_amount REAL,
    cost_nav REAL,
    purchase_date TEXT,
    redeem_fee_rate REAL,
    recorded_at TEXT NOT NULL,
    fund_id INTEGER,
    share_class_id INTEGER,
    match_status TEXT NOT NULL DEFAULT 'unmatched',
    match_reason TEXT,
    CHECK (length(fund_code) = 6 AND fund_code GLOB '[0-9][0-9][0-9][0-9][0-9][0-9]'),
    CHECK (share_code IS NULL OR (length(share_code) = 6 AND share_code GLOB '[0-9][0-9][0-9][0-9][0-9][0-9]')),
    CHECK (shares IS NULL OR shares >= 0),
    CHECK (market_value IS NULL OR market_value >= 0),
    CHECK (cost_amount IS NULL OR cost_amount >= 0),
    CHECK (cost_nav IS NULL OR cost_nav > 0),
    CHECK (redeem_fee_rate IS NULL OR (redeem_fee_rate >= 0 AND redeem_fee_rate <= 1)),
    CHECK (shares IS NOT NULL OR market_value IS NOT NULL),
    FOREIGN KEY (portfolio_id) REFERENCES portfolio(portfolio_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_portfolio_holding_portfolio
    ON portfolio_holding(portfolio_id);
CREATE INDEX IF NOT EXISTS idx_portfolio_holding_fund
    ON portfolio_holding(fund_code, share_code);

-- 历史持仓快照：与当前 portfolio_holding 分离；快照创建后为只读副本。
CREATE TABLE IF NOT EXISTS portfolio_snapshot (
    snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
    portfolio_id INTEGER NOT NULL,
    snapshot_date TEXT NOT NULL,
    note TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (portfolio_id) REFERENCES portfolio(portfolio_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_portfolio_snapshot_portfolio
    ON portfolio_snapshot(portfolio_id, snapshot_date);

CREATE TABLE IF NOT EXISTS portfolio_snapshot_holding (
    snapshot_holding_id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id INTEGER NOT NULL,
    original_holding_id INTEGER,
    fund_code TEXT NOT NULL,
    fund_name TEXT NOT NULL,
    share_code TEXT,
    shares REAL,
    market_value REAL,
    cost_amount REAL,
    cost_nav REAL,
    purchase_date TEXT,
    redeem_fee_rate REAL,
    recorded_at TEXT NOT NULL,
    fund_id INTEGER,
    share_class_id INTEGER,
    match_status TEXT NOT NULL DEFAULT 'unmatched',
    match_reason TEXT,
    CHECK (shares IS NULL OR shares >= 0),
    CHECK (market_value IS NULL OR market_value >= 0),
    CHECK (cost_amount IS NULL OR cost_amount >= 0),
    CHECK (cost_nav IS NULL OR cost_nav > 0),
    CHECK (redeem_fee_rate IS NULL OR (redeem_fee_rate >= 0 AND redeem_fee_rate <= 1)),
    CHECK (shares IS NOT NULL OR market_value IS NOT NULL),
    FOREIGN KEY (snapshot_id) REFERENCES portfolio_snapshot(snapshot_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_portfolio_snapshot_holding_snapshot
    ON portfolio_snapshot_holding(snapshot_id);
