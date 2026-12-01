-- ============================================================================
-- 阶段3B-6.2.3.2.1.2.1.1 交易日历证据状态字段语义修复
--
-- 问题：market_calendar_day 的 evidence_status 全为 'verified'，
--       但 SSE 的 derived_open / derived_weekend 只是**推导**结果，
--       不是官方逐日确认，语义不准确。
--
-- 方案：新增细粒度字段 evidence_basis，保持 evidence_status 为粗粒度，
--       两者语义严格对应：
--         officially_announced_closed -> verified
--         official_daily_verified      -> verified
--         derived_weekend              -> unverified
--         derived_open                 -> unverified
--         unknown                      -> unknown
--
-- 幂等：全部语句可重复执行。
-- ============================================================================

-- ---------------------------------------------------------------- 1. 加列
ALTER TABLE market_calendar_day
    ADD COLUMN evidence_basis TEXT NOT NULL DEFAULT 'unknown'
    CHECK (evidence_basis IN (
        'officially_announced_closed',
        'derived_weekend',
        'derived_open',
        'official_daily_verified',
        'unknown'
    ));

-- ---------------------------------------------------------------- 2. SSE 回填
-- 官方年度通知明确列出的休市日
UPDATE market_calendar_day
SET evidence_basis = 'officially_announced_closed'
WHERE exchange = 'SSE'
  AND note = 'officially_announced_closed'
  AND evidence_basis = 'unknown';

-- 按周末规则推导的休市
UPDATE market_calendar_day
SET evidence_basis = 'derived_weekend'
WHERE exchange = 'SSE'
  AND note = 'derived_weekend'
  AND evidence_basis = 'unknown';

-- 按年度安排与周末规则推导的普通开市
UPDATE market_calendar_day
SET evidence_basis = 'derived_open'
WHERE exchange = 'SSE'
  AND note = 'derived_open'
  AND evidence_basis = 'unknown';

-- ---------------------------------------------------------------- 3. SZSE 回填
-- 深交所官方逐日接口（monthList 返回每天 jybz）→ 逐日官方确认
UPDATE market_calendar_day
SET evidence_basis = 'official_daily_verified'
WHERE exchange = 'SZSE'
  AND note LIKE 'szse jybz=%'
  AND evidence_basis = 'unknown';

-- ---------------------------------------------------------------- 4. 修正粗粒度状态
-- 推导类一律降为 unverified
UPDATE market_calendar_day
SET evidence_status = 'unverified'
WHERE evidence_basis IN ('derived_weekend', 'derived_open');

-- 官方确认类必须为 verified
UPDATE market_calendar_day
SET evidence_status = 'verified'
WHERE evidence_basis IN (
    'officially_announced_closed', 'official_daily_verified');

-- 无证据保持 unknown
UPDATE market_calendar_day
SET evidence_status = 'unknown'
WHERE evidence_basis = 'unknown';

CREATE INDEX IF NOT EXISTS idx_mcd_basis
    ON market_calendar_day(evidence_basis);
