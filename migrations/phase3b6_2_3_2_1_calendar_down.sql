-- ============================================================================
-- 阶段3B-6.2.3.2.1 回滚脚本
--
-- 只删本阶段新增的 cal_* 表。**不触碰任何行情表或基金表。**
-- ============================================================================

DROP TABLE IF EXISTS index_publication_calendar;
DROP TABLE IF EXISTS market_calendar_day;
DROP TABLE IF EXISTS cal_source;
