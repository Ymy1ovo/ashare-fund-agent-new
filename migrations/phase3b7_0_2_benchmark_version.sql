-- 阶段3B-7.0.2 基准版本表扩展方案
-- 状态：**设计稿，本轮不执行**。正式数据库不得在验收前写入。
-- 目的：让「一个基金存在多个基准版本」可以被结构化表达，
--       使版本公式、成分、权重、指数代码、收益口径各自绑定到版本。

-- ---------------------------------------------------------------------------
-- 1. 版本主表
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS benchmark_version (
    version_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    composite_id        INTEGER NOT NULL,
    version_seq         INTEGER NOT NULL,      -- 同一基金内的版本序号
    formula_text        TEXT    NOT NULL,      -- 该版本**自己的**完整公式
    effective_from      TEXT,                  -- 允许 NULL：真实生效日未知
    effective_to        TEXT,                  -- 允许 NULL：结束日无独立证据
    status              TEXT    NOT NULL,      -- active / closed / unknown
    evidence_source     TEXT,                  -- 官方文件标识（含页码）
    evidence_level      TEXT,                  -- official_contract 等
    evidence_page       TEXT,
    created_at          TEXT    NOT NULL,
    updated_at          TEXT    NOT NULL,
    FOREIGN KEY (composite_id) REFERENCES benchmark_composite(composite_id)
);

-- 一个基金内版本序号唯一
CREATE UNIQUE INDEX IF NOT EXISTS ux_benchmark_version_seq
    ON benchmark_version(composite_id, version_seq);

-- ---------------------------------------------------------------------------
-- 2. 成分表增加 version_id 外键（可空，保持对旧数据的兼容）
-- ---------------------------------------------------------------------------
-- SQLite 不支持直接 ADD COLUMN ... REFERENCES 的完整约束回填，
-- 采用「加列 + 建索引」的兼容做法；旧行 version_id 保持 NULL，
-- 表示「尚未归属到具体版本」——读取时按 unknown 处理并阻断，
-- **不自动猜测归属**。
ALTER TABLE benchmark_composite_component
    ADD COLUMN version_id INTEGER;

CREATE INDEX IF NOT EXISTS ix_component_version
    ON benchmark_composite_component(version_id);

-- ---------------------------------------------------------------------------
-- 3. 成分表增加合同口径与序列口径字段（可空）
-- ---------------------------------------------------------------------------
ALTER TABLE benchmark_composite_component ADD COLUMN contract_basis TEXT;
ALTER TABLE benchmark_composite_component ADD COLUMN basis_evidence TEXT;
ALTER TABLE benchmark_composite_component ADD COLUMN basis_evidence_level TEXT;
ALTER TABLE benchmark_composite_component ADD COLUMN weight_evidence_level TEXT;

-- ===========================================================================
-- 回滚方案
-- ===========================================================================
-- DROP INDEX  IF EXISTS ix_component_version;
-- DROP INDEX  IF EXISTS ux_benchmark_version_seq;
-- DROP TABLE  IF EXISTS benchmark_version;
-- SQLite 3.35+ 支持 DROP COLUMN：
-- ALTER TABLE benchmark_composite_component DROP COLUMN version_id;
-- ALTER TABLE benchmark_composite_component DROP COLUMN contract_basis;
-- ALTER TABLE benchmark_composite_component DROP COLUMN basis_evidence;
-- ALTER TABLE benchmark_composite_component DROP COLUMN basis_evidence_level;
-- ALTER TABLE benchmark_composite_component DROP COLUMN weight_evidence_level;
--
-- 回滚前置：先备份 fund_agent.db；回滚后跑 PRAGMA integrity_check 与
-- foreign_key_check 确认无残留。
