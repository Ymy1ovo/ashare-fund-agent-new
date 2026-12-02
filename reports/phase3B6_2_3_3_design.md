# 阶段3B-6.2.3.3 设计文档：全收益指数历史行情质量与可计算性研究

**基线 HEAD**：`6e97e5ef43ac9aae96f4f25c140851bc323d3e67`
**上一阶段**：3B-6.2.3.3（全收益指数历史行情质量与可计算性研究）
**本轮性质**：3B-6.2.3.3.1 验收修复（前值污染 / 回溯边界 / Q 等级语义）

---

## 1. 研究目标

本阶段**不**继续寻找指数实际发布日历，而是回答：

> 现有官方全收益指数历史行情，在**数据质量、连续性、收益率口径、历史时点风险**
> 四个维度上分别处于什么状态？哪些能用于受限描述性研究，哪些不能？

核心原则：**只读现有证据，不重新抓取，不修改业务数据层，不因测试通过而升级门禁。**

---

## 2. 四个维度严格分离

| 维度 | 回答的问题 | 本阶段结论 |
| --- | --- | --- |
| **来源真实性** | 数据来自哪、能否复现？ | 12 只全部 A 级 |
| **历史行情记录** | 官方接口**当前**是否返回该记录？ | 12 只全部有记录 |
| **实际发布状态** | 指数当天是否**实际发布**？ | 12 只全部 `unknown`（沿用上一阶段） |
| **历史时点可用性** | 当时是否**已可获得**？是否泄漏未来信息？ | 12 只全部 `unknown`（本阶段新增维度） |

### 2.1 不可推导链（硬约束）

```
来源真实 ≠ 记录存在
记录存在 ≠ 实际发布          ← 3B-6.2.3.2.2.0.1 已封板
实际发布 ≠ 当时已可获得      ← 本阶段新增，point-in-time
当时已可获得 ≠ 可用于回测
```

**禁止**任何跨维度推导。代码中每条推导路径都有显式 `False` 标记
（`may_derive_daily_state`、`may_derive_daily_availability`）。

---

## 3. 模块设计

新增只读模块 `app/fund/research/tr_history_quality.py`（约 1200 行），
不写任何业务表，不发起网络请求。

| 函数 | 职责 |
| --- | --- |
| `load_raw_verified()` | 读取原始响应 + SHA256 强校验，不匹配抛 `EvidenceError` |
| `verify_source()` | 任务1：来源真实性、代码映射、字段契约、类型稳定性 |
| `cross_interval_consistency()` | 任务1：同一代码不同请求区间一致性 |
| `check_structure()` | 任务2：重复/倒序/非有限/零负收盘 |
| `check_ohlc_completeness()` | 任务2：OHLC 完整性（缺失≠缺陷） |
| `check_gaps()` | 任务2：缺口与连续缺口区间 |
| `attribute_gaps()` | 任务2：**缺口归因**（五类，见 §4） |
| `check_anomaly_values()` | 任务2：极端收益、价格跳变、成交量异常 |
| `classify_known_anomalies()` | 任务2：复核已知三类疑点 |
| `resolve_return_basis()` | 任务3：收益口径解析（仅官方明文证据） |
| `compute_returns()` | 任务3：日收益率（跨缺口/异常值阻断） |
| `compute_cumulative()` / `compute_annualized()` | 任务3：累计与年化 |
| `verify_returns_independently()` | 任务3：独立数值验证 |
| `point_in_time_assessment()` | 任务4：历史时点可用性 |
| `evaluate_quality_grade()` | 任务5：Q0–Q4 分级（显式规则） |
| `build_candidate_matrix()` | 汇总候选矩阵 |

审计脚本 `scripts/audit_3b6_2_3_3_tr_quality.py` 只做编排与落盘。

---

## 4. 缺口归因设计（本阶段关键设计）

### 4.1 问题

朴素做法会把「相邻记录间隔 > 10 天」一律标为异常。但实测发现：

| 缺口 | 天数 | 真实原因 |
| --- | ---: | --- |
| 起点 → 次条 | 365–3970 | **起点填充行**造成的假缺口 |
| 春节/国庆前后 | 11–13 | **交易所全程休市** |
| 基日之前区间 | 多年 | 指数**尚不存在** |

把这些都当异常，会产出大量假阳性。

### 4.2 五类归因

| 类别 | 判定依据 | 是否需人工复核 |
| --- | --- | --- |
| `start_padding_induced` | 缺口起点是已确认的起点填充行 | 否 |
| `holiday_closure` | 区间内交易所**全部休市** | 否 |
| `before_basic_date` | 开市日**全部早于**指数基日 | 否 |
| `no_records_on_open_days` | 交易所开市但接口无记录 | **是** |
| `unclassified` | 日历不可用 | **是** |

**实测结果：64 个长缺口全部归因，无法解释 0 个。**

### 4.3 归因不越界

- 归因**只回答**「跨度由什么造成」，不回答「指数是否发布」；
- `no_records_on_open_days` **不得**解释为「指数未发布」；
- `holiday_closure` **不得**当作指数发布日历。

---

## 5. 收益率口径设计

### 5.1 六类互斥口径

| 口径 | 含义 | 本阶段命中 |
| --- | --- | --- |
| `gross_total_return` | 全收益（税前红利再投资） | 9 只 |
| `net_total_return` | 净收益（税后红利再投资） | 1 只 |
| `bond_clean_price` | 债券净价（不含应计利息） | 1 只 |
| `bond_interest_reinvestment` | 债券利息再投资（财富类） | 1 只 |
| `price_index` | 价格指数 | 0 只 |
| `unknown` | 无法确定 | 0 只 |

### 5.2 口径证据分层

| 层级 | 含义 | 本阶段 |
| --- | --- | --- |
| `official_methodology_document` | 官方编制方案**明文公式** | 1 只（H00300，§4.6） |
| `official_index_full_name` | 官方接口 `indexFullNameEn` 明确字样 | 11 只 |
| `unknown` | 无证据 | 0 只 |

**关键约束**：`may_apply_000300_formula = False` ——
**不得**仅凭代码相似套用 000300 的全收益/净收益公式。
其余 11 只只有名称层证据，没有公式层证据。

### 5.3 计算权限三层分级（3B-6.2.3.3.1 新增）

收益率处理严格拆成三个概念，**不得混用**：

| 概念 | 含义 | 谁可用 | 本阶段 |
| --- | --- | --- | --- |
| `diagnostic_calculation` | 仅内部验证计算链路与阻断行为 | 合成测试数据 | 允许（合成数据） |
| `research_calculation` | 受限研究计算，必须做发布日范围过滤 | **仅 Q3 及以上** | 3 只（Q3） |
| `formal_return_series` | 正式准入后生成 | **无人** | **全部禁止** |

对应五级权限：`structure_diagnosis` / `diagnostic_calculation` /
`research_calculation` / `formal_return_series` / `formal_backtest`。

| Q 级 | 真实数据数值计算 | 说明 |
| --- | --- | --- |
| Q0 / Q1 | **禁止** | 只能看原始响应与结构诊断；验证阻断逻辑须用合成数据 |
| Q2 | **禁止** | 内部诊断可用合成数据，但不得把诊断当研究收益率 |
| Q3 | 允许（受限） | 必须排除发布日之前回溯历史 |
| Q4 | 允许（受限） | 本阶段不可达 |

> **3B-6.2.3.3 的问题**：Q1 的 H20184 在等级计算前就被调用
> `compute_returns()` 并产出 5,311 条结果，与「Q1 不得用于任何数值计算」
> 自相矛盾。本轮先算等级、再按等级决定是否计算，Q1/Q2 的
> `return_count` 一律为 0，状态为 `blocked_by_quality_grade`。

### 5.4 剔除行前值语义（3B-6.2.3.3.1 修复）

**修复前缺陷**：遇到占位行时只阻断当天收益率，却把占位行赋给 `prev`，
导致次日用占位行收盘价计算收益率。

**修复后规则**：

1. 占位行**先于**任何数值判断识别（即使 close 为 None/NaN/±inf）；
2. 占位行当天不生成收益率；
3. 占位行**不成为任何后续收益率的前值**，遇到即重置锚点；
4. 占位行之后第一条正常记录同样阻断（`anchor_reset_after_excluded_row`）；
5. 之后连续有效记录重新建立锚点，恢复正常计算；
6. 起点填充行适用同一规则。

**新增诊断核查** `verify_placeholder_anchor_isolation()`：
跑一次诊断计算，验证剔除行从未出现在 `returns` 的 `date` 或 `prev_date` 中，
且剔除行次日也不在 `returns` 中。12 只全部 `isolated = True`，违规 0。

### 5.5 回溯历史使用边界（3B-6.2.3.3.1 新增）

每只指数新增字段：`publish_date`、`rows_before_publish_date`、
`has_backfilled_history`、`backfilled_history_usage`、
`post_publish_history_usage`。

| 区间 | 用途 |
| --- | --- |
| 发布日**之前** | **禁止**进入研究收益率、累计、年化；禁止策略研究/排名/回测；原始记录保留；不得推断当时可用性 |
| 发布日**之后** | 可用于受限描述性研究（Q3 及以上）；**历史时点仍 unknown**，不因位于发布日后而升级回测准入 |

Q3 的受限计算强制 `exclude_backfilled=True`，并在 `range_applied` 中
记录实际使用的起止日期。

### 5.6 收益率阻断规则

`compute_returns()` 对以下情况**一律阻断**（不计算、不插值）：

| 阻断原因 | 触发条件 |
| --- | --- |
| `no_previous_value` | 首日无前值 |
| `gap_exceeded` | 跨期自然日数 > 10 |
| `invalid_previous_value` | 前值非正或非有限 |
| `invalid_current_value` | 当期非正或非有限 |
| `excluded_placeholder` | 疑似休市占位行（含未定性的疑似占位） |
| `excluded_start_padding` | 起点填充行 |
| `excluded_backfilled_history` | 发布日之前的回溯历史 |
| `anchor_reset_after_excluded_row` | 剔除行之后强制重置锚点 |
| `unknown_return_basis` | 口径未知（整体不计算） |
| `blocked_by_quality_grade` | Q 等级禁止真实数据数值计算 |

### 5.4 独立数值验证

每条收益率用**两条不同算式**互校：

```
ret = close_t / close_{t-1} - 1
ret = (close_t - close_{t-1}) / close_{t-1}
```

差异 > 1e-12 即记为 mismatch。

**统计口径（3B-6.2.3.3.1.1 修正）**：独立数值验证**只统计实际发生真实数据计算的
指数**。当前为 **3 只 Q3**（`399997CNY02` / `H00012` / `N00012`，共 7,188 条），
全部通过、mismatch = 0。**9 只 Q1/Q2 因计算权限被阻断（`checked = 0`），
不参与验证，也不得计入"验证通过"数量。**

合成测试数据只能证明计算逻辑与阻断逻辑，**不得冒充真实指数数据验证**。

---

## 6. Q0–Q4 分级设计

### 6.1 等级定义

| 等级 | 名称 | 必要需条件 | 禁止条件 |
| --- | --- | --- | --- |
| **Q0** | 原始数据缺失或无法解析 | 无 | — |
| **Q1** | 原始数据存在，关键质量问题未解决 | `raw_exists`、`sha256_verified`、`parseable`、`no_duplicate_dates`、`dates_ascending`、`no_nonfinite_values`、`all_close_positive` | — |
| **Q2** | 结构质量通过，连续性/异常未解决 | `grade_at_least_Q1`、`start_padding_resolved` | `unresolved_placeholder_rows` |
| **Q3** | 数据质量与口径通过，可用于受限描述性研究 | `grade_at_least_Q2`、`return_basis_known`、`return_series_computable`、`no_blocking_anomaly` | `return_basis_unknown` |
| **Q4** | 时点可用性充分，可申请正式研究准入 | `grade_at_least_Q3`、`point_in_time_proven`、`no_lookahead_risk` | `point_in_time_unknown` |

### 6.2 升级规则

```
逐级判定，任一必要需条件失败或禁止条件命中 → 停在该级
```

**四条硬约束**：

1. 等级由显式规则计算，**不得**因测试通过而升级；
2. **不得**因数据质量通过而推导实际发布状态；
3. **不得**因计算出收益率就允许回测；
4. Q4 **必须**有历史时点可用性直接证据，不得只看数据完整性。

### 6.3 分级与计算权限的绑定（3B-6.2.3.3.1 收紧）

| Q 级 | 允许权限 | 真实数据收益率 | 累计/年化 | 正式序列 | 回测 |
| --- | --- | --- | --- | --- | --- |
| Q0 | 无 | 禁止 | 禁止 | 禁止 | 禁止 |
| Q1 | `structure_diagnosis` | **禁止** | **禁止** | 禁止 | 禁止 |
| Q2 | `structure_diagnosis` | **禁止** | **禁止** | 禁止 | 禁止 |
| Q3 | `+ research_calculation`（需范围过滤） | 允许（受限） | 允许（受限） | 禁止 | 禁止 |
| Q4 | 可申请准入评审 | 允许（受限） | 允许（受限） | 待批 | 禁止 |

**关键收紧点**：Q2 原先文案写「不得生成正式收益率序列」，
但代码仍做内部计算，属于语义矛盾。本轮起 Q2 的 `return_count` 为 0，
`status = blocked_by_quality_grade`，与 Q1 同等严格。
Q2 若需验证阻断链路，只能使用独立合成测试数据。

### 6.4 本阶段分级结果

| 等级 | 数量 | 指数 | 停在该级的原因 |
| --- | ---: | --- | --- |
| Q1 | 1 | H20184 | `all_close_positive` 失败（2013-06-28 close=0.0） |
| Q2 | 8 | H00016、H00300、H00905、H00906、H00922、H00942、H20539、H20930 | 2018-06-18 疑似占位行未解决 |
| Q3 | 3 | 399997CNY02、H00012、N00012 | 均卡在 Q4：历史时点不可证 |
| **Q4** | **0** | — | **无任何指数取得历史时点证据** |

> **Q3 不是「可以回测」，只是「可以做受限描述性研究」。**
> 12 只全部禁止：正式回测、正式排名、series_build、跨口径比较。

---

## 7. 数据保护设计

| 保护项 | 手段 |
| --- | --- |
| 原始证据 | 只读 + SHA256 强校验，不匹配即抛异常 |
| 数据库 | 全部查询以 `mode=ro` 只读打开 |
| 业务表 | 本阶段零写入（无 INSERT/UPDATE/DELETE） |
| 指纹 | 重算 `index_daily` 指纹并比对基线 |
| 非正收盘 | H20184 零值原样保留，不插值不修正 |

审计脚本每次运行都输出 `data_protection` 块，
含 354 份证据 SHA 核验与 5 张表行数、指纹、完整性检查。

---

## 8. 测试设计

| 覆盖点 | 数量 |
| --- | ---: |
| 12 只独立审计 | 2 |
| 原始 JSON 与 SHA256 | 3 |
| 日期重复/倒序/缺口 | 6 |
| OHLC 缺失与异常值 | 4 |
| NaN/无穷/零/负 | 14 |
| 收益率首日处理 | 2 |
| 跨缺口阻断 | 4 |
| 异常价格阻断 | 3 |
| 口径隔离 | 6 |
| 债券口径隔离 | 3 |
| 时点 unknown 不得过 Q4 | 4 |
| 记录存在不推导发布 | 2 |
| publishDate 不推导逐日 | 1 |
| 证据不可修改 | 3 |
| 数据库只读保护 | 3 |
| 分级可重算 | 8 |
| **合计** | **83** |

关键测试均**真实调用函数、真实读取原始响应、真实查询数据库**，
不做源码字符串匹配式断言（唯一例外是 `test_config_database_opened_readonly`
用 `inspect.getsource` 验证只读连接，这是对连接方式的直接检查）。

---

## 9. 本阶段不做

- 不重新抓取任何官方数据；
- 不修改 `market_calendar_day` / `index_publication_calendar` /
  `tr_index_daily_raw` / `index_daily` / 基金数据表；
- 不建立任何 `published` / `confirmed_not_published` 记录；
- 不插值、不补齐、不回填、不合成历史行情；
- 不开放任何门禁；
- 不进入下一阶段。
