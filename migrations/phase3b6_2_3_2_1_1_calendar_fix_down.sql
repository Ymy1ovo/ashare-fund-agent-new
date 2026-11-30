-- ============================================================================
-- 阶段3B-6.2.3.2.1.1 回滚（仅撤销边界修复，保留数据）
-- ============================================================================

CREATE TABLE IF NOT EXISTS cal_source_old (
    source_id TEXT PRIMARY KEY,
    market TEXT NOT NULL CHECK (market IN ('stock', 'bond', 'hk')),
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

INSERT OR IGNORE INTO cal_source_old
SELECT source_id, market, exchange, source_type, official_url, source_title,
       retrieval_time, file_path, file_sha256, file_bytes, coverage_start,
       coverage_end, evidence_level, usable_for_history, limitation, created_at
FROM cal_source WHERE market IN ('stock','bond','hk');

DROP TABLE IF EXISTS cal_source;
ALTER TABLE cal_source_old RENAME TO cal_source;
