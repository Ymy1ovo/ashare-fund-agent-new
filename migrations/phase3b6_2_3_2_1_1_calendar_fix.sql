-- ============================================================================
-- 阶段3B-6.2.3.2.1.1 日历数据层边界修复
--
-- 1. index_publication_calendar.source_id 改为 NOT NULL
-- 2. cal_source.market 扩展支持 'exchange_common'（交易所通用来源）
--
-- SQLite 不支持直接 ALTER COLUMN，采用重建表方式（安全迁移）：
--   建新表 → 复制数据 → 删旧表 → 改名
-- 本阶段两表均为空（0 行），迁移无数据风险。
-- ============================================================================

-- ---------------------------------------------------------------- 1. 扩展 market 枚举
-- 通过重建 cal_source 实现（SQLite 无 ALTER CHECK）
CREATE TABLE IF NOT EXISTS cal_source_new (
    source_id TEXT PRIMARY KEY,
    market TEXT NOT NULL
        CHECK (market IN ('stock', 'bond', 'hk', 'exchange_common')),
    exchange TEXT NOT NULL,
    source_type TEXT NOT NULL,
    official_url TEXT NOT NULL,
    source_title TEXT,
    retrieval_time TEXT NOT NULL,
    file_path TEXT,
    file_sha256 TEXT,
    file_bytes INTEGER,
    coverage_start TEXT,
    coverage_end TEXT,
    evidence_level TEXT NOT NULL CHECK (evidence_level IN ('A','B','C','D')),
    usable_for_history INTEGER NOT NULL DEFAULT 0,
    limitation TEXT,
    created_at TEXT NOT NULL
);

INSERT OR IGNORE INTO cal_source_new
SELECT source_id, market, exchange, source_type, official_url, source_title,
       retrieval_time, file_path, file_sha256, file_bytes, coverage_start,
       coverage_end, evidence_level, usable_for_history, limitation, created_at
FROM cal_source;

DROP TABLE IF EXISTS cal_source;
ALTER TABLE cal_source_new RENAME TO cal_source;

CREATE INDEX IF NOT EXISTS idx_cal_source_market
    ON cal_source(market, exchange);

-- ---------------------------------------------------------------- 2. source_id NOT NULL
CREATE TABLE IF NOT EXISTS index_publication_calendar_new (
    index_code TEXT NOT NULL,
    calendar_date TEXT NOT NULL,
    publication_status TEXT NOT NULL DEFAULT 'unknown'
        CHECK (publication_status IN ('published', 'not_published', 'unknown')),
    publication_evidence TEXT,
    source_id TEXT NOT NULL REFERENCES cal_source(source_id),
    note TEXT,
    PRIMARY KEY (index_code, calendar_date)
);

INSERT OR IGNORE INTO index_publication_calendar_new
SELECT index_code, calendar_date, publication_status, publication_evidence,
       source_id, note
FROM index_publication_calendar
WHERE source_id IS NOT NULL;

DROP TABLE IF EXISTS index_publication_calendar;
ALTER TABLE index_publication_calendar_new RENAME TO index_publication_calendar;

CREATE INDEX IF NOT EXISTS idx_ipc_date
    ON index_publication_calendar(calendar_date);
