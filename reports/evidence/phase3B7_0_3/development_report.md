# 阶段3B-7.0 复合业绩比较基准计算引擎 · 开发报告

**输入 HEAD**：`e16dbc8e2b60426f4316471208c4b454a0fd5317`
**生成时间**：2026-12-09T10:04:15.667081

---

## 一、本阶段做了什么

建成一套**能算、但该拦就拦**的复合基准计算引擎。核心不是把几个指数收益加起来，而是让系统在证据不足时**拒绝计算并说清原因**。

## 二、模块结构

| 模块 | 职责 |
| --- | --- |
| `app/fund/benchmark_engine/timeline.py` | 基准版本、区间选择、时间线完整性 |
| `app/fund/benchmark_engine/basis.py` | 三类成分口径解析与校验 |
| `app/fund/benchmark_engine/engine.py` | 复合日收益计算、状态与阻断 |
| `app/fund/benchmark_engine/loader.py` | 只读装载现有库表 |
| `app/fund/benchmark_engine/service.py` | 对外评估接口 |

**复用既有表**：`benchmark_composite`、`benchmark_composite_component`、`index_master`、`index_daily`、`trade_calendar`。**未新建表、未写入数据库、未改动任何业务代码。**

## 三、核心计算规则

```
benchmark_daily_return = Σ(weight_i × component_daily_return_i)
```

五项硬性前置条件，任一不满足即阻断：

| # | 条件 |
| --- | --- |
| 1 | 每个成分收益口径明确（不允许 unknown） |
| 2 | 每个成分数据序列可用，当日与前一有效日都存在 |
| 3 | 权重有证据，合计在 1e-4 容差内等于 100% |
| 4 | 计算日期处于**已确认**的版本适用区间 |
| 5 | 不使用未来数据、不跨缺口、不填充 |

## 四、口径三分与禁止项

| 成分类型 | 允许口径 |
| --- | --- |
| 股票指数 | `price_return` / `total_return` / `net_total_return` |
| 债券指数 | `full_price_return` / `net_price_return` / `wealth_return` |
| 现金/固定利率 | `cash_rate`（须带完整计息规则） |

**引擎硬性禁止**（均有测试覆盖）：

1. 价格指数自动替换为全收益指数；
2. 全收益替换为净收益；
3. 因指数代码相似就认为口径相同；
4. 因指数存在全收益版本就推定合同采用；
5. 合同未指定指数代码时从候选中挑选；
6. 现金规则不全时自行假设计算方法。

> **关键分离**：`index_master.return_basis` 只写入 `index_native_basis`，**绝不**当作合同口径。合同口径必须由 `contract_basis` 显式提供，缺失即为 `None` 并阻断。

## 五、时间线处理

| 规则 | 实现 |
| --- | --- |
| 旧版结束日未取得独立证据 | `effective_to` 保持 `None`，不写「新版生效日-1」 |
| 中间版本未知 | 相邻版本不首尾相接 -> 记为 `unknown_gaps` |
| 当前版本 | 允许开放结束，但必须 `status=active` 且为最后一版 |
| 区间完整判定 | 无空档、无重叠、无开放旧版 才 `timeline_complete=True` |
| 版本选择 | 区分「确定覆盖」与「不确定覆盖」，不擅自择一 |

## 六、计算状态

| 状态 | 含义 |
| --- | --- |
| `computable` | 全部成分可算且证据充分，给出正式基准收益 |
| `partial` | 部分成分可算，**不给出**正式基准收益，仅给加权部分值 |
| `blocked` | 关键证据或数据缺失，禁止计算 |

每个结果都带：`blocked_reasons`、`missing_components`、`basis_status`、`timeline_status`、`data_quality`、`traceable`。

## 七、测试覆盖

专项测试 **39 项**，逐条对应任务的 12 项要求：

| 要求 | 对应测试 |
| --- | --- |
| 1 口径明确数据完整时计算正确 | `test_01` / `test_24` |
| 2 股票口径混用阻断 | `test_02` / `test_02b` / `test_27` |
| 3 债券口径不明阻断 | `test_03` / `test_03b` |
| 4 未指定指数代码不自动选 | `test_04` / `test_04b` |
| 5 权重不足 100% 阻断 | `test_05` / `test_05b` |
| 6 现金规则不全阻断 | `test_06` / `test_06b` |
| 7 版本切换正确 | `test_07` / `test_07b` |
| 8 旧版结束日不补造 | `test_08` / `test_08b` / `test_28` |
| 9 中间版本 unknown | `test_09` |
| 10 缺口不跨算 | `test_10` / `test_10b` / `test_10c` / `test_30` |
| 11 未来数据阻断 | `test_11` |
| 12 结果可追溯 | `test_12` |

另含真实样本测试 `test_18`–`test_22`、只读校验 `test_22`、AST 反恒真 `test_23`。

## 七d. 3B-7.0.3 修复的版本绑定漏洞

| # | 问题 | 修复 |
| --- | --- | --- |
| 1 | 成分 `version_id` 读了但没用 | 非空时强制严格匹配，**不匹配不得退化为按日期匹配** |
| 2 | 权重区间双端校验写错（比较的是起始日） | 改为比较权重结束日；新增 7 种边界判定 |
| 3 | 多版本区间仍可用全局成分 | 多版本必须提供 `components_by_version`，否则整段阻断 |

**版本 ID 的两套标识已明确区分**：`version_id`（业务字符串）与
`db_version_id`（数据库主键整数）是两个字段，匹配时两者都可接受，
但**绝不混淆**。

## 七c. 3B-7.0.2 修复的四项边界问题

| # | 问题 | 修复 |
| --- | --- | --- |
| 1 | 底层 `cutoff = as_of or trade_date` 自证循环 | 未传 `as_of` 时从成分行情推算共同截止日；推不出即阻断 |
| 2 | `compute_range` 全区间共用同一份成分 | 逐日选版本 + `components_by_version` 绑定 |
| 3 | 各版本公式共用同一条 `benchmark_raw_text` | 新增 `benchmark_version` 表方案；旧结构标 `formula_is_shared` 并阻断 |
| 4 | `attach_to_report` 无真实调用方 | 接入 `analyze_by_code` 三个返回分支 |

## 七b. 3B-7.0.1 修复的五项正确性问题

| # | 问题 | 修复 |
| --- | --- | --- |
| 1 | 权重证据缺失仍允许计算 | 强制校验；无证据/无效证据/区间不匹配一律阻断 |
| 2 | 合同口径与实际行情序列不匹配 | 新增 `check_series_matches_contract_basis` 闸门 |
| 3 | 多版本混用成分与权重 | 新增 `components_for_version` 按版本过滤 |
| 4 | 未知生效日期用 1900-01-01 | 改为 `None`，且 `covers()` 一律返回 False |
| 5 | 目标日期被当作数据截止日 | `trade_date` 与 `as_of` 分离，默认取真实数据末日 |


## 八、门禁

| 门禁 | 状态 |
| --- | --- |
| `ready_for_backtest` | **false** |
| `ready_for_formal_ranking` | **false** |
| `benchmark_fully_reproducible` | **false** |

> 本阶段只建成计算能力，**未打开任何门禁**。
## 九、版本绑定修复细节（3B-7.0.3）

### 9.1 版本 ID 的两套标识

| 字段 | 类型 | 含义 |
| --- | --- | --- |
| `version_id` | 字符串 | 业务版本标识，如 `v1` / `v_old`，用作 `components_by_version` 的键 |
| `db_version_id` | 整数或 None | 数据库主键（`benchmark_version.version_id`） |

两者**不是同一个东西**。成分表里的 `version_id` 是数据库主键（整数），
匹配时同时接受业务 ID 字符串与主键整数，但**绝不互相替代**。
`db_version_id` 为 None 表示库内没有结构化版本记录。

### 9.2 成分归属判定（优先级，命中即定，不交叉回退）

| 成分 `version_id` | 判定 |
| --- | --- |
| 非空 | **只**允许与版本严格匹配；不匹配即排除，**绝不退化为按日期匹配** |
| 空 | 按经核验的完整起止区间匹配，标记 `binding="date_inferred"` |

归属成功后再做权重区间双端校验。

### 9.3 权重区间双端校验（本轮修正的错误）

**修复前的 bug**：

```python
if vt and cf > vt:      # 比较的是权重"起始"日 vs 版本"结束"日
    continue
```

注释写的是「权重结束日不得晚于版本结束日」，实现却拿起始日去比。
**注释与实现不一致**，真正的超界情况反而漏过。

**修复后**的判定：

| 情况 | 结果 |
| --- | --- |
| 权重结束日 < 版本起始日 | 排除 `weight_ends_before_version_start` |
| 权重结束日 = 版本结束日 | 通过 |
| 权重结束日 > 版本结束日 | 排除 `weight_ends_after_version_end` |
| 版本结束日未知 | 通过（双方都不补齐） |
| 版本结束日已知但权重结束日未知 | 排除 `weight_end_unknown_version_end_known` |
| 版本起始日未知 | 只接受区间同样为 None 的成分 |
| 日期非法（无法解析） | 排除 `invalid_component_to` / `invalid_component_from` |

日期一律先经 `date.fromisoformat` 校验，**不允许字符串比较绕过**
（例如 `2026/05/31` 这种格式会被判非法而非按字典序混过）。

### 9.4 多版本区间禁止全局成分

`compute_range` 新增前置检查：`len(versions) > 1` 且未提供
`components_by_version` 时，**整段阻断**：

```
component_binding = "global_forbidden"
blocked_reason = "区间内有 N 个基准版本，必须提供 components_by_version；
                  禁止用同一份全局成分跨版本复用"
```

单版本区间仍可用全局成分，但**逐日校验**每个成分的适用区间是否覆盖当日，
不覆盖则当日阻断。

### 9.5 库内现状

`components_for_version` 对 161005 的实测诊断：

```
v = BenchmarkVersion('vX','f','2026-01-01','2026-05-31','closed', db_version_id=7)
选中: []
排除: [(55,'date_boundary_mismatch'), (56,'date_boundary_mismatch'),
       (57,'date_boundary_mismatch')]
```

库内三条成分的 `weight_effective_from` 全为 `None`，
无法与任何有明确生效日的版本对应，因此**全部排除**。
这符合预期：库内没有可用的版本–成分关联，硬匹配就是造假。
