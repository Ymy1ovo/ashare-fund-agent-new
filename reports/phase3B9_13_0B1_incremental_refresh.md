# 阶段 3B-9.13 第一批 0B-1：场外基金净值增量刷新与历史值保护

- 执行日期：2026-12-17（Asia/Shanghai）
- 基线 HEAD：`d89c5a877fcd79b491ed37b81b94b8addbd2e801`
- 范围：已存在基金的净值增量刷新、历史净值/累计净值保护、写入幂等与单基金事务、对应仓储与测试。
- 结论：**完整 pytest（无 `--deselect`）4609 passed，0 failed，0 skipped，1 warning，exit 0**；正式库 SHA256/大小/mtime/integrity_check 前后完全一致；前瞻 registry 与 52 个响应/元数据文件集合哈希不变；三门禁保持 False。未新增 schema/迁移。

## 1. 修改文件清单

| 文件 | 类型 | 说明 |
|---|---|---|
| `app/fund/repo_nav.py` | 修改 | `upsert_nav_batch` 重写为保守的不可改写历史规则；返回 inserted/updated/unchanged/rejected 与 `reject_details` |
| `app/fund/ingest_user_funds/_impl.py` | 修改 | 已存在基金改为单份额增量刷新 `_refresh_existing`；新增刷新结果结构、解析/质量校验、事务回滚；`IngestResult.refresh` |
| `app/fund/ingest_user_funds/__init__.py` | 修改 | 导出新状态 `ST_REFRESHED`、`ST_REJECTED` |
| `tests/test_3b9_13_incremental_refresh.py` | 新增 | 13 个临时库测试覆盖增量刷新、幂等、NULL 保护、来源冲突、质量拒绝、事务回滚、失败分类、货币基金 |
| `tests/test_fund_data_layer.py` | 修改 | 仅一处：旧测试 `test_nav_repeat_write_is_idempotent` 断言重复写入应记为 `updated`，现按新规则改为 `updated==0, unchanged==1`（行数仍 1，测试目的不变） |
| `reports/phase3B9_13_0B1_incremental_refresh.md` | 新增 | 本报告 |
| `reports/evidence/phase3B9_13_0B1/` | 新增 | 各轮测试日志、正式库/前瞻资产前后指纹 |
| `CHANGELOG.md` | 修改 | 追加 3B-9.13 0B-1 记录 |

未修改：`app/fund/ingest.py`（旧批量入库路径仍可用，只通过仓储获得新的历史保护）、`repo_base.py`（`should_overwrite` 规则保持不变，供 master/share 使用）、`repository.py`、任何迁移 SQL、任何正式数据、前瞻资产、调度任务、样本数量、业务门禁。

## 2. 原有问题与修复方案

### 2.1 已存在基金永久停止更新

**原问题：** `ingest_user_funds/_impl.py::_ingest_impl` 在 `existing = self._existing_fund(code)` 非空时立即返回 `already_present`，`allow_update` 参数从未使用；已存在基金永远不会再取数、无法获得新净值日期。

**修复：**

- 首次导入（库内无该份额代码）流程保持不变。
- 已存在基金进入 `_refresh_existing(code, existing, res, allow_update)`：
  - 保留原 `fund_id`、全部 `share_ids/share_codes`、`product_class` 与分类逻辑；只刷新请求代码对应的那一个份额。
  - `allow_update=False`：不发请求、不写库，返回 `already_present` + `refresh.outcome=unchanged`。
  - 默认 `allow_update=True`：按产品类型（货币基金走 `_money`，其他走 `_nav(unit/acc)`）取数 → 解析与质量校验 → 单事务写入 `fund_nav_daily` → 审计 → 提交。
  - 只写 `fund_nav_daily`；不重建 master/share，不改费率/分红/规模/生命周期/经理等其它表；不触发额外副作用。
  - 新日期 `INSERT`；已有日期交给仓储的不可改写规则。

### 2.2 累计净值/单位净值可被 NULL 覆盖

**原问题：**

- `repo_nav.py::upsert_nav_batch` 对同来源或置信度更高的来源直接 `UPDATE` 整行（`unit_nav=?, acc_nav=?, ...`），新响应某字段为 `None` 会把旧有效值写成 NULL。
- 同源重复写入被记为 `updated`，即使数据完全一致。
- 新旧来源冲突只按“置信度 >= 即覆盖”，等于最后写入者胜出，且无修订记录。

**修复（仓储层统一规则，对所有调用方生效）：**

逐字段比较旧值 `old` 与新值 `new`（字段：`unit_nav`、`acc_nav`、`per_10k_yield`、`seven_day_annual`、`daily_return`）：

1. `new is None` → 忽略该字段，绝不把旧有效值写成 NULL。
2. 已存在非 NULL 的 `old` 且 `new != old` → 该行 `rejected`（历史值冲突），不写入，旧值、来源、时间全部保留。
3. `old is None` 且 `new` 非空：
   - 同来源 → 仅填补该空字段（`updated`），不覆盖其它已有值；
   - 跨来源 → `rejected`（禁止跨来源改写既有行，含仅补空）。
4. 无冲突、无需填补（包括新旧完全一致，或新值全为 None）→ `unchanged`，不执行任何 UPDATE，`ingested_at` 也不变。
5. 新日期 → `INSERT`（`inserted`）。

返回值新增 `unchanged`、`rejected`、`reject_details`（含日期、字段、原因、旧/新来源），保留原 `inserted/updated/skipped/skipped_lower_source` 键以兼容既有调用方统计（`written = inserted + updated` 语义不变）。

说明：本轮采用“拒绝冲突、保留旧值”，因此**不产生历史修订**，也无需修订原因字段；若未来确需接受修订，必须另行设计版本/修订历史表（见第 8 节）。

### 2.3 刷新响应质量与解析错误

**原问题：** 旧路径用 `to_float` 仅过滤 NaN，`inf`、`<=0`、非法日期、非对象响应会被静默跳过或写入；没有区分“解析失败”和“质量拒绝”。

**修复：** `_parse_refresh_records`（仅用于已存在基金刷新；首次导入流程未改）：

- 结构错误（响应不是列表/映射、行不是对象、缺少 `nav_date` 键）→ `_RefreshParseError` → `failed`。
- 质量拒绝（日期格式/日历非法、`unit_nav` 缺失/非有限/非正、`acc_nav` 非有限/非正、`per_10k_yield` 缺失/非有限、`seven_day_annual` 非有限、同日重复且值冲突）→ `rejected`，**整批不写**。
- `acc_nav` 为 None 属正常缺失：忽略该字段（保护旧值；新日期写入 `acc_nav=NULL`）。
- 货币基金走独立口径，不写 `unit_nav`。

### 2.4 事务与失败分类

**原问题：** 已存在基金从不进入写入阶段；若直接改成刷新，需要保证单基金原子性与明确的失败分类。

**修复：**

- 刷新写入在 `_open_tx()`（`PRAGMA foreign_keys=ON` 校验通过后 `BEGIN IMMEDIATE`）内执行，全部写入共用同一连接；`COMMIT` 前在同连接内做质量审计。
- 仓储统计 `rejected > 0` → 立即 `ROLLBACK`，返回 `rejected`，`nav_rows_written=0`，历史值原样保留（即使同一批中更早的新日期已 INSERT，也一并回滚）。
- 写入过程中任意异常 → `ROLLBACK`，返回 `failed`，`nav_rows_written=0`，`fingerprint_after` 重新读取。
- 请求异常 / 响应为空 / 解析失败 / 数据库异常均返回 `failed`，`reason` 明确写出是“请求失败”“解析失败”“写入失败，事务已回滚”。

## 3. 刷新逻辑完整流程

```
ingest_one(code, allow_update=True)
  └─ precheck(code) 格式/场内ETF
  └─ fingerprint_before = db_fingerprint()
  ├─ 库内无该份额代码 → 原首次导入流程（不变）
  └─ 库内有 → _refresh_existing
       ├─ 定位份额 share_id；找不到 → failed
       ├─ allow_update=False → already_present / unchanged（不取数不写库）
       ├─ 取数：货币基金 fetch_money；其他 fetch_nav("unit") + fetch_nav("acc")
       │    异常 → failed（未写入）
       │    无任何记录 → failed（未写入）
       ├─ 解析 + 质量校验
       │    结构错误 → failed（未写入）
       │    质量拒绝 → rejected（未写入，历史值保留）
       │    解析后无可写记录 → failed（未写入）
       ├─ BEGIN IMMEDIATE（外键开启并回读确认）
       ├─ nav.upsert_nav_batch(share_id, recs, conn=tx)
       │    rejected>0 → ROLLBACK → rejected（rejected 计数、inserted/updated 归零）
       ├─ audit_new_nav(conn=tx) → 结果写回 res
       ├─ COMMIT
       └─ fingerprint_after
            inserted+updated>0 → refreshed
            ==0 且无 rejected  → already_present（unchanged）
```

## 4. 刷新结果结构

`IngestResult` 新增 `refresh: dict`（`as_dict()` 一并输出）：

```json
{
  "outcome": "inserted|updated|unchanged|rejected|failed|inserted（含 updated 计数）",
  "inserted": 0, "unchanged": 0, "updated": 0, "rejected": 0, "failed": 0,
  "reasons": ["..."]
}
```

状态映射：

| 场景 | status | refresh.outcome | 写入 |
|---|---|---|---|
| 新基金首次导入 | `ingested` | `inserted` | 写入 |
| 已存在基金出现新日期 | `refreshed` | `inserted` | 写入 |
| 同来源仅补空字段 | `refreshed` | `updated`（或 `inserted` 当同时有新日期） | 写入 |
| 完全一致/无新数据 | `already_present` | `unchanged` | 不写，指纹不变 |
| 质量拒绝或历史/来源冲突 | `rejected` | `rejected` | 整批回滚，指纹不变 |
| 请求/解析/数据库失败 | `failed` | `failed` | 无写入，指纹不变 |

`outcome` 为单一主导值：`failed > rejected > inserted > updated > unchanged`；混合情况以计数为准（例如同时新增 1 条并补空 3 条时 `outcome=inserted`，`inserted=1, updated=3`）。

## 5. 数据冲突处理规则（汇总）

1. 同一自然键 `(share_class_id, nav_date, nav_kind)` 只允许一行。
2. 已存在的非 NULL 数值永不被覆盖：同来源不同值 → 拒绝；不同来源不同值 → 拒绝。
3. 新值为 NULL → 忽略，不写 NULL。
4. 旧值 NULL 且新值非空：仅同来源可补空（更新该字段并记录本次 `ingested_at`）；跨来源拒绝。
5. 无任何差异 → 不执行 UPDATE，不计入写入。
6. 被拒绝的行保留旧来源、旧值、旧时间；不做自动修订，不写修订记录。
7. `should_overwrite`（master/share 等非净值表）保持原规则不变，本轮未改。

## 6. 新增/修改测试清单

新增 `tests/test_3b9_13_incremental_refresh.py`（13 个，全部使用 `tmp_path` 独立 SQLite，不联网）：

1. `test_new_fund_initial_ingest_reports_inserted` — 首次导入计数
2. `test_existing_fund_refresh_inserts_new_dates_then_is_idempotent` — 新日期写入、重复刷新幂等、指纹不变、无重复行/本体/份额
3. `test_refresh_does_not_overwrite_acc_with_null_or_unit_with_null` — 新响应 `acc_nav=None` 不丢旧值；新响应 `unit_nav=None` 被拒绝且历史保留
4. `test_repository_null_incoming_never_erases_existing_values` — 仓储层双 NULL 响应不改历史
5. `test_repository_updates_only_missing_field_from_same_source` — 同源补空 `updated`；随后不同值 `rejected`
6. `test_repository_cross_source_conflict_never_last_write_wins` — 更高置信度来源也不能改写旧值；跨来源补空同样拒绝
7. `test_refresh_fills_missing_same_source_acc_reports_updated` — 已存在基金补空走 `refreshed/updated`
8. `test_refresh_mixed_new_date_and_fill_counts_both_categories` — 同时新增与补空的计数分类
9. `test_refresh_conflict_rolls_back_earlier_new_date_insert` — 新日期已插入后遇冲突整批回滚，指纹与行数不变
10. `test_refresh_rejects_nonpositive_or_nonfinite_nav_before_write` — 0 与 inf 质量拒绝、无写入
11. `test_refresh_distinguishes_request_parse_and_db_failures_with_rollback` — 请求失败/解析失败/写入失败分别返回 failed 并回滚（含半写入注入）
12. `test_money_fund_incremental_refresh_and_null_protection` — 货币基金增量、NULL 保护、幂等、质量拒绝
13. `test_money_fund_repository_null_does_not_erase_existing_values` — 货币基金仓储 NULL 保护

修改：`tests/test_fund_data_layer.py::test_nav_repeat_write_is_idempotent` 重复写入期望从 `updated==1` 改为 `updated==0, unchanged==1`（行数仍为 1）。原有 147 项核心相关测试中仅此一处期望需更新，其余全部通过。

## 7. 测试执行结果

均在 `D:\ymy\jj-agent`，`PYTHONUTF8=1`，`.\.venv\Scripts\python.exe -m pytest ... -q -p no:cacheprovider`。

| 轮次 | 范围 | 结果 | 日志 |
|---|---|---|---|
| RED | `tests\test_3b9_13_incremental_refresh.py`（未实现前） | `1 error in 1.41s`（`ImportError: ST_REJECTED`），exit 2 | `red_new_tests.log` |
| GREEN 新增 | 同上 | `13 passed in 21.08s`，exit 0 | `green_new_tests.log` |
| 核心相关历史 | `test_fund_data_layer`、`test_3b5_3_user_ingest`、`test_3b5_3_1_atomic`、`test_3b5_3_2_fk_serialization`、`test_3b5_4_multi_type` | `147 passed in 210.90s`，exit 0 | `related_core.log` |
| 扩展相关历史 | `test_3b4_3_data_quality`、`test_3b4_4_data_gap`、`test_ingest_3b4_2`、`test_research_3b3_fund_data`、`test_research_3b4_1_critical_sources`、`test_3b5_5_quality_framework` | `465 passed in 108.33s`，exit 0 | `related_extended.log` |
| 完整测试（无 `--deselect`） | 全量 | **`4609 passed, 1 warning in 1531.94s (0:25:31)`**，0 failed，0 skipped，exit 0 | `full_pytest.log` |

唯一 warning 为既有 `StarletteDeprecationWarning`（FastAPI TestClient / httpx），非本轮引入。

## 8. 正式库与前瞻资产前后指纹

前后 JSON（`db_forward_before.json` / `db_forward_after.json`）完全相等：

| 项目 | 前 | 后 |
|---|---|---|
| 正式库 SHA256 | `e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b` | 同左 |
| 大小 | 401,461,248 | 同左 |
| mtime_ns | 1796087364436571000 | 同左 |
| integrity_check | `ok` | 同左 |
| `daily_return` 非空 | 0 | 同左 |
| `acc_nav` 缺失（净值型） | 83 | 同左 |
| `fund_nav_daily` 行数 | 245,656 | 同左 |
| `fund_master` / `fund_share_classes` | 120 / 149 | 同左 |
| 前瞻 `registry.json` SHA256 | `9fa0098eca79d0da55b08c3e73f1f9654e5ee16c84362f616c0d4e483da966b1` | 同左 |
| 前瞻响应/元数据文件数 | 52 | 同左 |
| 响应文件集合哈希 | `c691ba7415b2288ebca48da3abd187a30ee62c9cb92b0c321f9be875c43c111a` | 同左 |

三项业务门禁：`ready_for_backtest=False`、`ready_for_formal_ranking=False`、`benchmark_fully_reproducible=False`。所有写入测试均在 `tmp_path` 独立 SQLite 中进行；`tests/conftest.py` 的正式库强制只读与 SHA256 守卫继续生效。

## 9. 未解决问题与风险

1. **首次导入路径未纳入新规则。** `_ingest_impl` 的新基金分支仍用原有解析与 `unit_map` 循环，未检查 `inf`/`<=0`；它只处理新库首次写入，不涉及历史覆盖，但与刷新路径的校验强度不一致。建议下一批统一（本轮严格限定在已存在基金增量与历史保护）。
2. **`app/fund/ingest.py` 旧批量入库路径** 仍通过仓储写入，因此自动获得历史保护；但其统计 `nav_written = inserted + updated` 不再计入 `unchanged/rejected`，调用方若依赖 `written` 判断变化需知悉语义变化（写入数而非处理数）。
3. **无修订历史表。** 当前策略是拒绝冲突、保留旧值；若将来需要“接受更高置信度来源修订并保留旧值/原因”，需要新增修订历史表/字段，属于后续 schema 改造。
4. **无新 schema 或迁移需要。** 本轮完全使用现有表结构与主键，不新增字段/表；因此不需要迁移、也不需要对正式库执行任何迁移或回滚。若后续新增修订历史，需提供幂等迁移与回滚方案。
5. **时间语义问题不在本轮范围**：`ingested_at` 仍为本地 naive 时间；AUM 报告期 fallback 当天；前瞻 `first_observed_at`/`published_at` 语义；均留待后续 0B 批次。
6. **并发写**：`BEGIN IMMEDIATE` 会串行化写入，但同一只基金并发刷新时后到者可能以“历史值冲突/无变化”结束；本轮未做多进程并发压力测试。
7. **旧测试期望调整**：`test_nav_repeat_write_is_idempotent` 由 `updated==1` 改为 `updated==0, unchanged==1`，是对“重复相同数据不应算更新”的直接修正，行数断言不变。

## 10. 是否需要下一批 schema 或数据时间语义改造

- **本轮不需要 schema 改造**：刷新与保护均落在现有 `fund_nav_daily` 列与主键上，未新增表/字段/迁移。
- **后续如要做“历史值修订（保留旧版本+原因）”，需要单独的 schema 设计**（修订历史表或版本列）并配幂等迁移与回滚方案；在此之前冲突一律拒绝。
- **数据时间语义改造（0B-2 方向）确实需要**：`ingested_at` 本地 naive、AUM `report_date` fallback 当天、`published_at`/`first_observed_at` 口径等仍待处理；建议下一批优先于任何修订功能。

（完）
