-- ============================================================================
-- 阶段3B-6.2.3.2.1.2.1.2 回滚（语义修复版）
--
-- **核心原则：回滚只降级，不提升证据等级。**
--
-- 旧版缺陷：无条件 `UPDATE ... SET evidence_status = 'verified'`，
--           会把 derived（推导）和 unknown 记录一并升级为 verified，
--           属于证据等级错误。
--
-- 新版：先按 evidence_basis → evidence_status 映射恢复粗粒度状态，
--       再删除 evidence_basis 列。
--
-- 映射规则（与 UP 严格一致）：
--   officially_announced_closed -> verified
--   official_daily_verified      -> verified
--   derived_weekend              -> unverified
--   derived_open                 -> unverified
--   unknown                      -> unknown
--
-- **不删除任何日历记录，不修改 is_open / calendar_date / source_id / note，
--   不影响其他业务表。**
--
-- 注意：本脚本假定 evidence_basis 列存在。列不存在时请通过
--       `calendar_layer.rollback_evidence_basis_migration()` 调用（内置幂等检查）。
-- ============================================================================

-- ---------------------------------------------------------------- 1. 状态降级映射
-- 官方明确公告休市 → verified
UPDATE market_calendar_day
SET evidence_status = 'verified'
WHERE evidence_basis = 'officially_announced_closed';

-- 官方逐日确认 → verified
UPDATE market_calendar_day
SET evidence_status = 'verified'
WHERE evidence_basis = 'official_daily_verified';

-- 周末推导 → unverified（**不得升级**）
UPDATE market_calendar_day
SET evidence_status = 'unverified'
WHERE evidence_basis = 'derived_weekend';

-- 普通开市推导 → unverified（**不得升级**）
UPDATE market_calendar_day
SET evidence_status = 'unverified'
WHERE evidence_basis = 'derived_open';

-- 无证据 → unknown（**不得升级为 verified 或 unverified**）
UPDATE market_calendar_day
SET evidence_status = 'unknown'
WHERE evidence_basis = 'unknown';

-- ---------------------------------------------------------------- 2. 删除细粒度字段
DROP INDEX IF EXISTS idx_mcd_basis;

ALTER TABLE market_calendar_day DROP COLUMN evidence_basis;
