# 阶段3B-6.2.3.2.1.2.1.1 交易日历证据状态字段语义修复

> **新增 `evidence_basis` 细粒度字段；推导数据不再伪装成官方逐日确认。**

**本轮任务基线 HEAD**：`b5236b3a2eb30db43e08691c82aa20c4c3f15a23`

---

## 1. 问题

`market_calendar_day` 的 `evidence_status` **全部为 `verified`**（9,130 条无一例外），
但其中：

| 来源 | 真实证据强度 |
| --- | --- |
| SSE `derived_open`（727 条） | **只是按周末+假期规则推导**，非官方逐日确认 |
| SSE `derived_weekend`（267 条） | **只是按星期规则推导** |
| SSE `officially_announced_closed`（102 条） | 官方通知明确列出 |
| SZSE（8,034 条） | 官方逐日接口返回 `jybz` |

**问题**：`evidence_status='verified'` 无法区分「官方明确」与「规则推导」。

---

## 2. 方案：新增 `evidence_basis` 字段

### 2.1 字段定义

```sql
ALTER TABLE market_calendar_day
    ADD COLUMN evidence_basis TEXT NOT NULL DEFAULT 'unknown'
    CHECK (evidence_basis IN (
        'officially_announced_closed',
        'derived_weekend',
        'derived_open',
        'official_daily_verified',
        'unknown'
    ));
```

### 2.2 双层语义映射（强制）

| `evidence_basis` | `evidence_status` | 含义 |
| --- | --- | --- |
| `officially_announced_closed` | **`verified`** | 官方通知明确列出休市 |
| `official_daily_verified` | **`verified`** | 官方逐日接口确认 |
| `derived_weekend` | **`unverified`** | 按星期规则推导 |
| `derived_open` | **`unverified`** | 按年度安排+周末推导 |
| `unknown` | **`unknown`** | 无证据 |

**设计理由**：

- 保留 `evidence_status` 作为**粗粒度**状态，兼容既有查询
- 新增 `evidence_basis` 作为**细粒度**溯源依据
- **两个字段语义强制绑定**，由代码层 `basis_to_status()` 决定，不允许调用方自行声明

---

## 3. 四种 `evidence_basis` 数据库实际数量

| `evidence_basis` | SSE | SZSE | 合计 | `evidence_status` |
| --- | ---: | ---: | ---: | --- |
| `officially_announced_closed` | **102** | 0 | **102** | `verified` |
| `official_daily_verified` | **0** | **8,034** | **8,034** | `verified` |
| `derived_weekend` | **267** | 0 | **267** | `unverified` |
| `derived_open` | **727** | 0 | **727** | `unverified` |
| `unknown` | 0 | 0 | **0** | `unknown` |
| **合计** | **1,096** | **8,034** | **9,130** | — |

### 3.1 关键验证

| 断言 | 结果 |
| --- | --- |
| SSE `official_daily_verified` 数量 | **0** ✅（年度通知无逐日明细） |
| SZSE 全部 `official_daily_verified` | **8,034** ✅（逐日 API） |
| `derived_*` 出现 `verified` | **0** ✅ |
| `officially_announced_closed` 非 `verified` | **0** ✅ |

---

## 4. 迁移设计

| 文件 | 用途 |
| --- | --- |
| `migrations/phase3b6_2_3_2_1_2_1_1_evidence_basis.sql` | UP |
| `migrations/phase3b6_2_3_2_1_2_1_1_evidence_basis_down.sql` | DOWN |

### 4.1 UP 逻辑

1. `ALTER TABLE ADD COLUMN evidence_basis`（带 CHECK 约束）
2. 按 `exchange` + `note` 回填 SSE 三类 basis
3. 按 `exchange` + `note LIKE 'szse jybz=%'` 回填 SZSE 为 `official_daily_verified`
4. 强制同步 `evidence_status`（推导→`unverified`，官方→`verified`）
5. 建索引 `idx_mcd_basis`

### 4.2 DOWN 逻辑

1. 删索引
2. `evidence_status` 恢复为 `verified`（UP 前状态）
3. `ALTER TABLE DROP COLUMN evidence_basis`

### 4.3 幂等与完整性验证

| 验证 | 结果 |
| --- | --- |
| UP 后 9,130 条 | ✅ |
| DOWN 后 9,130 条（列已删） | ✅ |
| 再次 UP 后 9,130 条 | ✅ |
| SSE 1,096 / SZSE 8,034 全程不变 | ✅ |
| SSE 开市 727 / SZSE 开市 5,343 全程不变 | ✅ |
| 其他业务表（`tr_index_daily_raw`/`index_daily`/`cal_source`）受影响 | **0** ✅ |

**未删除数据库、未重建整个数据库。**

---

## 5. 代码修复

### 5.1 `app/fund/calendar_layer.py`

新增：

| 函数/常量 | 用途 |
| --- | --- |
| `EVIDENCE_BASIS_VALUES` | 5 个合法值 |
| `BASIS_TO_STATUS` | basis → status 强制映射 |
| `validate_evidence_basis()` | 严格校验 |
| `basis_to_status()` | 由 basis 推导 status |
| `apply_evidence_basis_migration()` | UP（幂等） |
| `rollback_evidence_basis_migration()` | DOWN |
| `basis_distribution()` | 分布统计 |

**关键改动**：`insert_calendar_days()` 不再接受调用方传入 `evidence_status`，
而是由 `evidence_basis` **强制推导**：

```python
basis_v = validate_evidence_basis(d.get("evidence_basis"))
status_v = basis_to_status(basis_v)   # 不允许调用方自行声明
```

### 5.2 `scripts/build_3b6_2_3_2_1_2_1_sse.py`

- `build_year_calendar()` 为每天写入对应 `evidence_basis`
- 启动时调用 `apply_evidence_basis_migration()`
- 审计输出新增 `evidence_basis_distribution`

### 5.3 `scripts/build_3b6_2_3_2_1_1_calendar_import.py`

SZSE 导入改为写 `evidence_basis='official_daily_verified'`。

### 5.4 旧脚本标记废弃

`scripts/build_3b6_2_3_2_1_2_sse.py`（1.2 首版）在 docstring 中标注：
**已废弃，含跨年解析错误与 `evidence_status` 统一写 `verified` 两个缺陷，不得执行。**

---

## 6. 下游代码检查

**检查范围**：`app/`、`scripts/` 全部引用 `evidence_status` 的位置。

| 结论 | 说明 |
| --- | --- |
| **无下游代码把 `evidence_status='verified'` 用于收益/回测判定** | 仅 `corporate_actions.py` 使用同名但**独立**的字段（不同表），与日历层无关 |
| 日历层 `evidence_status` 目前只被测试与审计读取 | 无业务逻辑依赖 |
| **未发现将 derived 数据当作 verified 使用的下游代码** | ✅ |

---

## 7. 数据保护

| 项 | 值 | 结果 |
| --- | --- | --- |
| SSE 日历 | **1,096 条** | ✅ |
| SZSE 日历 | **8,034 条** | ✅ |
| `market_calendar_day` | **9,130 条** | ✅ |
| `cal_source` | **7 条** | ✅ |
| `index_publication_calendar` | **0 条** | ✅ |
| `tr_index_daily_raw` | **55,942 条** | ✅ |
| `index_daily` | **50,603 条** | ✅ |
| `index_daily` 指纹 | `dbbd07c1…` | ✅ |
| `H20184` 零值 | **`0.0`** | ✅ |
| 深交所 264 份原始响应 SHA | **不变** | ✅ |
| 原有 34 份证据 SHA | **不变** | ✅ |
| `integrity_check` | **ok** | ✅ |
| `foreign_key_check` | **0** | ✅ |

---

## 8. 测试结果

| 项目 | 命令 | 结果 |
| --- | --- | --- |
| 专项 | 5 个日历测试文件 | **140 passed / 0 failed / 0 skipped / 30.03s** |
| 全量 | `pytest` | **3,321 passed / 0 failed / 0 skipped / 1,111.09s** |

**`collected 3321 items` 与 `3321 passed` 一致；两份日志来自同一最终 HEAD。**

---

## 9. 新增测试（28 项）

| 类别 | 测试 |
| --- | --- |
| 三类 basis 正确性 | `test_announced_closed_basis`、`test_derived_weekend_basis`、`test_derived_open_basis` |
| 语义约束 | `test_sse_no_daily_verified`、`test_derived_open_not_verified`、`test_derived_weekend_not_verified`、`test_announced_must_be_verified`、`test_status_basis_mapping_consistent` |
| SZSE | `test_szse_daily_verified`、`test_szse_source_is_daily_api` |
| 校验 | `test_unknown_not_upgraded`、`test_invalid_basis_rejected`、`test_valid_basis_accepted`、`test_insert_rejects_invalid_basis`、`test_db_check_constraint` |
| 迁移 | `test_migration_idempotent`、`test_up_down_up_preserves_data`、`test_migration_does_not_touch_other_tables` |
| 数据不变 | `test_sse_dates_and_status_unchanged`、`test_szse_dates_and_status_unchanged`、`test_daily_cross_validation_still_zero` |
| 保护与门禁 | `test_protected_counts`、`test_raw_data_protected`、`test_index_daily_fingerprint`、`test_szse_raw_sha_unchanged`、`test_gates_closed`、`test_audit_distribution`、`test_no_vacuous_assertion` |

---

## 10. 门禁（不变）

| 门禁 | 值 |
| --- | --- |
| `ready_for_research_analysis` | **true** |
| `ready_for_backtest` | **false** |
| `ready_for_formal_ranking` | **false** |
| `ready_for_3b6_2_3_1_series_build` | **false** |

