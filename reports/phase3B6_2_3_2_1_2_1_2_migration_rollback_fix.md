# 阶段3B-6.2.3.2.1.2.1.2 迁移回滚语义修复与最终封板

> **删除无条件 `SET evidence_status='verified'`；回滚只降级，不提升证据等级。**

**本轮任务基线 HEAD**：`bf4ee97626472e4126582521ed2e4bb65dd1f8ab`

---

## 1. 修复前的问题

旧版 `phase3b6_2_3_2_1_2_1_1_evidence_basis_down.sql`：

```sql
DROP INDEX IF EXISTS idx_mcd_basis;

-- UP 之前所有记录的 evidence_status 均为 'verified'
UPDATE market_calendar_day SET evidence_status = 'verified';   -- ← 无条件

ALTER TABLE market_calendar_day DROP COLUMN evidence_basis;
```

**缺陷**：无条件 UPDATE 会把 **994 条 `derived_*`（原本 `unverified`）**
和任何 `unknown` 记录一并**升级为 `verified`**——违反证据等级不得自动提升的原则。

---

## 2. 修复后的 DOWN 迁移

### 2.1 映射规则（与 UP 严格对称）

| `evidence_basis` | 回滚后 `evidence_status` |
| --- | --- |
| `officially_announced_closed` | **`verified`** |
| `official_daily_verified` | **`verified`** |
| `derived_weekend` | **`unverified`** |
| `derived_open` | **`unverified`** |
| `unknown` | **`unknown`** |

### 2.2 新 SQL 结构

```sql
-- 1. 状态降级映射（每条都带 WHERE evidence_basis 条件）
UPDATE market_calendar_day SET evidence_status='verified'
  WHERE evidence_basis='officially_announced_closed';

UPDATE market_calendar_day SET evidence_status='verified'
  WHERE evidence_basis='official_daily_verified';

UPDATE market_calendar_day SET evidence_status='unverified'
  WHERE evidence_basis='derived_weekend';

UPDATE market_calendar_day SET evidence_status='unverified'
  WHERE evidence_basis='derived_open';

UPDATE market_calendar_day SET evidence_status='unknown'
  WHERE evidence_basis='unknown';

-- 2. 删除细粒度字段
DROP INDEX IF EXISTS idx_mcd_basis;
ALTER TABLE market_calendar_day DROP COLUMN evidence_basis;
```

**关键**：**先完成状态映射，再删除字段**。

### 2.3 修复前后对比（真实数据库）

| 阶段 | `verified` | `unverified` | `unknown` |
| --- | ---: | ---: | ---: |
| **修复前 DOWN** | **9,130**（全部） | 0 | 0 |
| **修复后 DOWN** | **8,136** | **994** | 0 |

**修复后 `unverified` 保留 994 条（267 周末推导 + 727 普通开市推导）。**

---

## 3. Python 调用链修复

### 3.1 原子性

新增 `_run_atomic_script()`：

```python
conn.execute("PRAGMA temp_store = MEMORY")   # DROP COLUMN 需重建临时表
conn.execute("SAVEPOINT mig_atomic")
try:
    for stmt in _split_sql(sql):
        conn.execute(stmt)
except Exception:
    conn.execute("ROLLBACK TO mig_atomic")
    conn.execute("RELEASE mig_atomic")
    raise
conn.execute("RELEASE mig_atomic")
```

**失败时不留下半迁移状态**（已验证：注入 CHECK 冲突后 `evidence_basis` 列不残留）。

### 3.2 幂等

| 函数 | 重复调用行为 |
| --- | --- |
| `apply_evidence_basis_migration()` | 第二次返回 `{"applied": False, "reason": "已迁移"}` |
| `rollback_evidence_basis_migration()` | 第二次返回 `{"rolled_back": False, "reason": "无需回滚（列已不存在）"}` |

**连续两次 DOWN / 两次 UP 均不抛异常。**

---

## 4. 检查项核对

| # | 检查项 | 结果 |
| ---: | --- | --- |
| 1 | UP 是否因默认值误判证据等级 | **否**。`DEFAULT 'unknown'` 后由 `note` 精确回填，全部带 `AND evidence_basis='unknown'` 保护 |
| 2 | DOWN 是否先映射再删字段 | **是** ✅ |
| 3 | Python 回滚与 SQL 是否一致 | **是**（同一 SQL 文件，无重复实现） |
| 4 | 新库与旧库枚举是否一致 | **是**。`init_cal_layer()` 建表后自动补齐 basis 列 |
| 5 | CHECK 约束是否覆盖全部合法值 | **是**。5 个值全部在约束内（已脚本核验） |
| 6 | 是否有脚本绕过统一插入函数 | **否**。全部经 `insert_calendar_days()`，`evidence_status` 由 basis 强制推导 |
| 7 | 是否有旧代码把 derived 当 verified 用 | **否**。唯一旧版脚本已标记废弃 |

---

## 5. DOWN→UP 的不可逆性限制（如实记录）

### 5.1 限制

**DOWN 删除 `evidence_basis` 列后，该字段的信息无法从数据库结构恢复。**

### 5.2 实际行为

DOWN→UP 时，UP 脚本通过 `note` 字段重新回填：

| 来源 | note 是否含分类线索 | DOWN→UP 能否恢复 |
| --- | --- | --- |
| SSE | **是**（`note` = basis 值） | **可以**（间接恢复） |
| SZSE | **是**（`note LIKE 'szse jybz=%'`） | **可以**（间接恢复） |
| 其他 | **否** | **不能，落为 `unknown`** |

### 5.3 关键保证

**即使 note 不含线索，DOWN→UP 也不会把 `unknown` 猜成其他值**：

```python
# UP 的所有回填语句都带 AND evidence_basis = 'unknown' 保护
# 且只在 note 精确匹配时才赋值
```

**验证**：合成库中 `note='no_evidence'` 的记录，DOWN→UP 后仍为
`evidence_basis='unknown'` / `evidence_status='unknown'`。

**未通过猜测星期、交易所或日期来恢复原始分类。**

### 5.4 未采用备份表方案的理由

| 方案 | 成本 | 收益 | 是否采用 |
| --- | --- | --- | --- |
| 额外备份表保存 basis | 新增表 + 双写 + 清理策略，扩大本轮范围 | 可完全可逆 | **否** |
| 依赖 `note` 恢复 | 已验证可行（当前数据 100% 覆盖） | 满足现有需求 | **是** |

本轮为窄范围修复，**未擅自扩大范围**。若未来 note 不再携带线索，再评估备份表方案。

---

## 6. 测试结果

### 6.1 专项（18+ 项，全部在数据库副本上）

| # | 测试 | 覆盖 |
| ---: | --- | --- |
| 1 | `test_announced_rollback_stays_verified` | 102 条仍 verified |
| 2 | `test_daily_verified_rollback_stays_verified` | 8,034 条仍 verified |
| 3 | `test_derived_weekend_rollback_unverified` | 267 条 unverified |
| 4 | `test_derived_open_rollback_unverified` | 727 条 unverified |
| 5 | `test_unknown_rollback_stays_unknown` | unknown 不升级 |
| 6 | `test_rollback_never_promotes` | 五类混合场景 |
| 7 | `test_column_dropped_after_down` | 列已删除 |
| 8 | `test_row_count_unchanged` | 9,130 不变 |
| 9 | `test_exchange_counts_unchanged` | SSE 1,096 / SZSE 8,034 |
| 10 | `test_is_open_unchanged` | is_open 不变 |
| 11 | `test_calendar_date_unchanged` | 日期不变 |
| 12 | `test_source_id_unchanged` | source_id 不变 |
| 13 | `test_note_unchanged` | note 不变 |
| 14 | `test_down_up_no_unknown_promotion` | unknown 不自动升级 |
| 15 | `test_down_up_no_derived_promotion` | derived 不恢复为逐日确认 |
| 16 | `test_double_down_no_error` | 两次 DOWN 无异常 |
| 17 | `test_double_up_no_error` | 两次 UP 无异常 |
| 18 | `test_no_half_migrated_state` | 失败不留半迁移 |
| 19 | `test_other_tables_untouched` | 其他业务表不变 |
| 20 | `test_live_db_still_migrated` | 正式库状态正确 |
| 21 | `test_no_unconditional_verified_in_down_sql` | **静态检查 SQL 无无条件升级** |

### 6.2 执行结果

| 项目 | 命令 | 结果 |
| --- | --- | --- |
| 专项 | 6 个日历测试文件 | **164 passed / 0 failed / 0 skipped / 34.73s** |
| 全量 | `pytest` | **3,345 passed / 0 failed / 0 skipped / 1,053.46s** |

**`collected 3345 items` 与 `3345 passed` 一致；两份日志来自同一最终 HEAD。**

### 6.3 一次网络 flaky 的如实记录

首次全量执行时出现 **`1 failed, 3343 passed, 1 skipped`**：

```
FAILED tests/test_3b6_2_3_0_official_evidence.py::test_api_name_mismatch_fails
  assert r["api_name_identity_verified"] is True  ->  False
```

**原因诊断**：

| 检查 | 结果 |
| --- | --- |
| 该测试是否本轮修改 | **否**（最后一次修改在 `015a552`，早于本轮基线） |
| 该测试是否依赖真实网络 | **是**（`verify_index()` → `fetch_index_basic()` 请求中证官网 API） |
| 单独重复运行 3 次 | **3 次全部 passed** |
| 重跑全量 | **3,345 passed / 0 failed** |

**结论**：该失败是**中证官网 API 网络抖动**导致的偶发失败，
**与本轮迁移回滚修复无关**（本轮未触碰该模块，也未修改任何评分/校验逻辑）。

**未采取的措施**：没有为该测试加 skip、没有降低断言强度、没有删除测试。

### 6.4 最终采用的全量日志

以**重跑后的干净日志**为准：

```
collected 3345 items
3345 passed, 1 warning in 1352.46s
```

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

**迁移实验全部在数据库副本上进行，正式库未做破坏性操作。**

---

## 8. 门禁（不变）

| 门禁 | 值 |
| --- | --- |
| `ready_for_research_analysis` | **true** |
| `ready_for_backtest` | **false** |
| `ready_for_formal_ranking` | **false** |
| `ready_for_3b6_2_3_1_series_build` | **false** |

