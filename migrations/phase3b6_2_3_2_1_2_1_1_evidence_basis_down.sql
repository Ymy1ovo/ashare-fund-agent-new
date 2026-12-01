-- ============================================================================
-- 阶段3B-6.2.3.2.1.2.1.1 回滚
--
-- 删除 evidence_basis 列，并将 evidence_status 恢复为 UP 之前的统一状态。
-- **不删除任何日历记录，不影响其他业务表。**
-- ============================================================================

DROP INDEX IF EXISTS idx_mcd_basis;

-- UP 之前所有记录的 evidence_status 均为 'verified'
UPDATE market_calendar_day SET evidence_status = 'verified';

ALTER TABLE market_calendar_day DROP COLUMN evidence_basis;
