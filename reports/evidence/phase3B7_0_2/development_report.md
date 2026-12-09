# 阶段3B-7.0 复合业绩比较基准计算引擎 · 开发报告

**输入 HEAD**：`2d56b2e3370d0cf370d2ebc69c1c45959a3ee4fd`
**生成时间**：2026-12-09T09:44:12.123716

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

## 七c. 3B-7.0.2 修复的四项边界问题

| # | 问题 | 修复 |
| --- | --- | --- |
| 1 | 底层 `cutoff = as_of or trade_date` 自证循环 | 未传 `as_of` 时从成分行情推算共同截止日；推不出即阻断 |
| 2 | `compute_range` 全区间共用同一份成分 | 逐日选版本 + `components_by_version` 绑定 |
| 3 | 各版本公式共用同一条 `benchmark_raw_text` | 新增 `benchmark_version` 表方案；旧结构标 `formula_is_shared` 并阻断 |
| 4 | `attach_to_report` 无真实调用方 | 接入 `analyze_by_code` 三个返回分支 |

## 七-1. 3B-7.0.1 修复的五项正确性问题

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
## 九、版本结构差距与迁移方案

### 9.1 现状差距（已核实）

| 项 | 现状 | 差距 |
| --- | --- | --- |
| 版本主表 | **不存在** | 无法表达「一基金多版本」 |
| 版本公式 | 只有 `benchmark_composite.benchmark_raw_text` 一条 | 各版本共用同一文本 |
| 成分归属 | 无 `version_id` | 只能靠 `weight_effective_from` 间接关联 |
| 合同口径 | 无 `contract_basis` 列 | 只能由调用方外部传入 |
| 权重证据等级 | 无 `weight_evidence_level` 列 | 无法结构化判定等级 |

### 9.2 迁移方案（设计稿，本轮不执行）

见 `migrations/phase3b7_0_2_benchmark_version.sql`：新建 `benchmark_version`
表；成分表增加 `version_id` / `contract_basis` / `basis_evidence` /
`basis_evidence_level` / `weight_evidence_level`。旧行 `version_id` 保持
`NULL`，读取时按 unknown 处理并阻断，**不自动猜测归属**。
回滚方案写在同文件末尾。

**本轮为什么不执行**：库内没有任何真实多版本记录（161005 新版 90/5/5
尚未入库），此时建表只能写空行，会留下「有表无数据」的假象。

### 9.3 代码已就绪

`loader.py` 已支持：`has_version_table()` 探测、`load_version_rows()` 读取；
表存在时用各版本**自己的** `formula_text`；表不存在时降级为旧结构并标
`formula_is_shared=True`，引擎对多版本场景**阻断**，禁止用当前公式反推历史。

## 十、API / 研究报告真实接入

| 项 | 说明 |
| --- | --- |
| 现有入口 | `app.fund.research.engine.analyze_by_code`（既有，未改结构） |
| 接入方式 | 内部调用 `_attach_benchmark_compute()` |
| 接入点 | 三个返回分支全覆盖：not_found / no_nav_data / found |
| 是否改既有返回 | **否**，只新增 `benchmark_compute` 键 |
| 异常隔离 | 引擎异常被捕获降级为 blocked，**不影响主报告** |

### 10.1 真实调用链

```
analyze_by_code(code, db_path)
  ├─ 未找到    -> base + _attach_benchmark_compute() -> return
  ├─ 无净值    -> base + _attach_benchmark_compute() -> return
  └─ 正常      -> analyze_fund() / merge_by_fund()
                  -> base.update(...) -> _attach_benchmark_compute() -> return
```

### 10.2 报告中展示的字段

| 字段 | 含义 |
| --- | --- |
| `status` | computable / partial / blocked |
| `blocked_reasons` | 逐条阻断原因 |
| `trade_date` | 目标计算日期 |
| `as_of` | 数据截止日期 |
| `data_latest_date` | 实际可用行情最新日 |
| `version_selected` | 命中的基准版本 |
| `versions` | 全部版本及区间 |
| `timeline_complete` | 时间线是否完整 |
| `can_compute_formal_return` | 能否算正式基准收益 |

### 10.3 实测结果

`analyze_by_code("001938")`：主报告 `status=found`，
`benchmark_compute.status=blocked`，`trade_date=as_of=2026-11-20`，
`can_compute_formal_return=false`，既有键 `reports` / `merged` / `gate` /
`coverage` 全部保留。

异常隔离实测：人为让引擎抛 `RuntimeError`，主报告仍返回 `found`，
`benchmark_compute` 降级为 blocked 并记录「基准计算异常，已隔离」。
