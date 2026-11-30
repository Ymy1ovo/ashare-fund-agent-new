-- ============================================================================
-- 阶段3B-6.2.3.2.1 官方交易日历数据层
--
-- **与行情表完全隔离**：只新增 cal_* 前缀的独立表。
-- 不触碰 index_daily / tr_index_daily_raw / 任何基金表。
--
-- 核心设计：
--   1. calendar_source      官方日历来源（URL/文件/SHA256/覆盖区间）
--   2. market_calendar_day  市场开市日历（交易所层面）
--   3. index_publication_calendar  指数实际发布日历（指数层面）
--
-- **market_calendar_day 与 index_publication_calendar 必须分离**：
-- 交易所开市 ≠ 该指数一定有行情发布。
--
-- 全部语句 IF NOT EXISTS，可重复执行。
-- ============================================================================

-- ---------------------------------------------------------------- 1. 来源表
CREATE TABLE IF NOT EXISTS cal_source (
    source_id TEXT PRIMARY KEY,
    -- 市场：stock / bond / hk
    market TEXT NOT NULL CHECK (market IN ('stock', 'bond', 'hk')),
    -- 交易所：SSE / SZSE / HKEX / CSI / NAFMII / 其他
    exchange TEXT NOT NULL,
    -- 来源类型：official_web / official_api / official_pdf / official_html
    source_type TEXT NOT NULL,
    official_url TEXT NOT NULL,
    source_title TEXT,
    retrieval_time TEXT NOT NULL,
    file_path TEXT,
    file_sha256 TEXT,
    file_bytes INTEGER,
    -- 覆盖区间（真实取得的范围，不得虚构）
    coverage_start TEXT,
    coverage_end TEXT,
    -- 证据等级：A / B / C / D
    evidence_level TEXT NOT NULL CHECK (evidence_level IN ('A','B','C','D')),
    -- 是否可用于历史核验
    usable_for_history INTEGER NOT NULL DEFAULT 0,
    limitation TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_cal_source_market
    ON cal_source(market, exchange);

-- ---------------------------------------------------------------- 2. 市场日历
CREATE TABLE IF NOT EXISTS market_calendar_day (
    market TEXT NOT NULL,
    exchange TEXT NOT NULL,
    calendar_date TEXT NOT NULL,
    -- 1 = 开市，0 = 休市
    is_open INTEGER NOT NULL CHECK (is_open IN (0, 1)),
    -- normal / half_day / closed / special
    session_type TEXT NOT NULL DEFAULT 'normal',
    holiday_name TEXT,
    source_id TEXT NOT NULL REFERENCES cal_source(source_id),
    -- verified / unverified / unknown
    evidence_status TEXT NOT NULL DEFAULT 'unknown'
        CHECK (evidence_status IN ('verified', 'unverified', 'unknown')),
    note TEXT,
    PRIMARY KEY (market, exchange, calendar_date)
);

CREATE INDEX IF NOT EXISTS idx_mcd_date
    ON market_calendar_day(calendar_date);
CREATE INDEX IF NOT EXISTS idx_mcd_source
    ON market_calendar_day(source_id);

-- ---------------------------------------------------------------- 3. 指数发布日历
CREATE TABLE IF NOT EXISTS index_publication_calendar (
    index_code TEXT NOT NULL,
    calendar_date TEXT NOT NULL,
    -- published / not_published / unknown
    publication_status TEXT NOT NULL DEFAULT 'unknown'
        CHECK (publication_status IN ('published', 'not_published', 'unknown')),
    publication_evidence TEXT,
    source_id TEXT REFERENCES cal_source(source_id),
    note TEXT,
    PRIMARY KEY (index_code, calendar_date)
);

CREATE INDEX IF NOT EXISTS idx_ipc_date
    ON index_publication_calendar(calendar_date);
