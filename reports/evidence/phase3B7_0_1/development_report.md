# 阶段3B-7.0 复合业绩比较基准计算引擎 · 开发报告

**输入 HEAD**：`d50e0b9c9eab5c3b10c88f09c3a15f4226286daf`
**生成时间**：2026-12-09T09:04:17.832321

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

## 七b. 3B-7.0.1 修复的五项正确性问题

| # | 问题 | 修复 |
| --- | --- | --- |
| 1 | 权重证据缺失仍允许计算 | 强制校验；无证据/无效证据/区间不匹配一律阻断 |
| 2 | 合同口径与实际行情序列不匹配 | 新增 `check_series_matches_contract_basis` 闸门 |
| 3 | 多版本混用成分与权重 | 新增 `components_for_version` 按版本过滤 |
| 4 | 未知生效日期用 1900-01-01 | 改为 `None`，且 `covers()` 一律返回 False |
| 5 | 目标日期被当作数据截止日 | `trade_date` 与 `as_of` 分离，默认取真实数据末日 |


## 九、API / 研究报告接入情况

| 项 | 说明 |
| --- | --- |
| 现有入口 | `app.fund.research.engine.analyze_by_code`（已有，未改动） |
| 接入方式 | 新增 `app/fund/benchmark_engine/integration.py`，提供 `attach_to_report()` |
| 是否修改既有返回结构 | **否**。只新增可选键 `benchmark_compute`；未启用时该键不存在 |
| 为什么不直接插字段 | 既有返回结构被 500+ 项历史测试锁定，直接插入会改变预期 |
| 接入位置 | 研报生成后调用 `attach_to_report(report)` 即可 |

`attach_to_report()` 实测：原 report 的既有键（如 `existing`）完整保留，
新信息单独放在 `benchmark_compute` 下。

## 十、门禁

| 门禁 | 状态 |
| --- | --- |
| `ready_for_backtest` | **false** |
| `ready_for_formal_ranking` | **false** |
| `benchmark_fully_reproducible` | **false** |

> 本阶段只建成计算能力，**未打开任何门禁**。

