-- 阶段 W7：持有期/定期开放结构化规则表（幂等迁移）
-- 仅结构化记录来自官方公告/招募说明书的规则；不填默认值、不推断天数。
CREATE TABLE IF NOT EXISTS fund_holding_period_rules (
    rule_id INTEGER PRIMARY KEY AUTOINCREMENT,
    share_class_id INTEGER NOT NULL UNIQUE
        REFERENCES fund_share_classes(share_class_id) ON DELETE CASCADE,
    holding_period_mode TEXT NOT NULL
        CHECK (holding_period_mode IN ('none', 'lock', 'rolling')),
    holding_period_days INTEGER NOT NULL
        CHECK (holding_period_days >= 0),
    rule_kind TEXT NOT NULL DEFAULT 'holding_period'
        CHECK (rule_kind IN ('holding_period', 'regular_open')),
    holding_period_basis TEXT,
    closed_period_months INTEGER
        CHECK (closed_period_months IS NULL OR closed_period_months > 0),
    open_window_min_business_days INTEGER
        CHECK (open_window_min_business_days IS NULL OR open_window_min_business_days > 0),
    open_window_max_business_days INTEGER
        CHECK (open_window_max_business_days IS NULL OR open_window_max_business_days > 0),
    effective_from TEXT,
    effective_to TEXT,
    source TEXT NOT NULL,
    source_name TEXT,
    source_url TEXT,
    announcement_id TEXT,
    evidence_level TEXT NOT NULL
        CHECK (evidence_level IN ('A', 'A-', 'B', 'C')),
    clause_quote TEXT NOT NULL,
    evidence_sha256 TEXT,
    detail TEXT,
    ingested_at TEXT NOT NULL,
    CHECK (
        (holding_period_mode = 'none' AND holding_period_days = 0)
        OR (holding_period_mode IN ('lock', 'rolling') AND holding_period_days > 0)
    ),
    CHECK (
        rule_kind <> 'regular_open'
        OR (holding_period_mode = 'none' AND holding_period_days = 0)
    )
);
CREATE INDEX IF NOT EXISTS idx_fund_hp_rules_mode
    ON fund_holding_period_rules(holding_period_mode);
CREATE INDEX IF NOT EXISTS idx_fund_hp_rules_kind
    ON fund_holding_period_rules(rule_kind);