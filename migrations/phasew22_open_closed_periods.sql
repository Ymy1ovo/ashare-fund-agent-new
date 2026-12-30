-- 阶段 W22：定期开放基金开放/封闭期日历表（幂等迁移）
-- 仅记录来自官方公告/招募说明书的逐期日历；封闭期推导须在 detail 中写明依据与公式。
-- 注：fund_fee_rules.closed_period_full INTEGER 由 app/fund/migration_w22.py 先查 PRAGMA 再
-- ALTER TABLE ADD COLUMN 幂等补列（SQLite 的 ALTER TABLE ADD COLUMN 不支持 IF NOT EXISTS）。
CREATE TABLE IF NOT EXISTS fund_open_closed_periods (
    period_id INTEGER PRIMARY KEY AUTOINCREMENT,
    share_class_id INTEGER NOT NULL
        REFERENCES fund_share_classes(share_class_id) ON DELETE CASCADE,
    period_kind TEXT NOT NULL CHECK (period_kind IN ('closed', 'open')),
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    announcement_id TEXT,
    announcement_date TEXT,
    source TEXT NOT NULL,
    source_name TEXT,
    source_url TEXT,
    evidence_level TEXT NOT NULL CHECK (evidence_level IN ('A', 'A-', 'B', 'C')),
    evidence_sha256 TEXT,
    clause_quote TEXT NOT NULL,
    detail TEXT,
    ingested_at TEXT NOT NULL,
    CHECK (start_date <= end_date),
    UNIQUE (share_class_id, period_kind, start_date, end_date)
);
CREATE INDEX IF NOT EXISTS idx_fund_ocp_share_kind
    ON fund_open_closed_periods(share_class_id, period_kind);
CREATE INDEX IF NOT EXISTS idx_fund_ocp_dates
    ON fund_open_closed_periods(share_class_id, start_date, end_date);
