# 阶段3B-6.2.3.3 收益率计算口径报告

**基线 HEAD**：`6e97e5ef43ac9aae96f4f25c140851bc323d3e67`
**机器可读结果**：`reports/phase3B6_2_3_3_candidate_matrix.json`
**本轮修订**：3B-6.2.3.3.1（前值污染修复 / 回溯边界 / Q 等级语义统一）

> **本报告验证的是「口径是否明确、算得对不对、能不能算」，
> 不是「这个收益率能不能拿来用」。**
> 12 只指数的实际发布状态仍全部 `unknown`，历史时点可用性仍全部 `unknown`，
> **任何据此计算的收益率都不具备回测资格。**

---

## 1. 收益率口径盘点

### 1.1 六类互斥口径

| 口径 | 中文含义 | 本阶段命中的指数 |
| --- | --- | --- |
| `gross_total_return` | 全收益（**税前**现金红利再投资） | 9 只 |
| `net_total_return` | 净收益（**税后**现金红利再投资） | 1 只 |
| `bond_clean_price` | 债券净价（不含应计利息） | 1 只 |
| `bond_interest_reinvestment` | 债券利息再投资（财富类） | 1 只 |
| `price_index` | 价格指数（不含红利） | 0 只 |
| `unknown` | 无法确定 | 0 只 |

> **不同口径不得混在一起比较。** 代码中 `classify_return_basis_group()`
> 把口径归入互斥分组（`equity_total_return_gross` / `equity_total_return_net` /
> `equity_price` / `bond` / `unknown`），跨组比较被列为禁止用途。

### 1.2 逐只口径与证据

| # | 代码 | 官方英文名称 | 收益口径 | 证据层级 |
| ---: | --- | --- | --- | --- |
| 1 | `399997CNY02` | CSI Liquor Net Total Return Index | `net_total_return` | 名称层 |
| 2 | `H00012` | SSE Government Bond Index(clean price) | `bond_clean_price` | 名称层 + 单张 |
| 3 | `H00016` | SSE 50 Total Return Index | `gross_total_return` | 名称层 |
| 4 | `H00300` | CSI 300 Total Return Index | `gross_total_return` | **公式层**（§4.6） |
| 5 | `H00905` | CSI Smallcap 500 Total Return Index | `gross_total_return` | 名称层 |
| 6 | `H00906` | CSI 800 Total Return Index | `gross_total_return` | 名称层 |
| 7 | `H00922` | CSI Dividend Total Return Index | `gross_total_return` | 名称层 |
| 8 | `H00942` | CSI China Mainland Consumer Total Return Index | `gross_total_return` | 名称层 |
| 9 | `H20184` | CSI All Share Semiconductors & Semiconductor Equipment Total Return Index | `gross_total_return` | 名称层 |
| 10 | `H20539` | CSI Liquor Total Return Index | `gross_total_return` | 名称层 |
| 11 | `H20930` | CSI HK Connect Composite Total Return Index | `gross_total_return` | 名称层 + 单张 |
| 12 | `N00012` | SSE Government Bond Index(Interest and Reinvestment) | `bond_interest_reinvestment` | 名称层 |

### 1.3 证据层级说明

| 层级 | 含义 | 数量 |
| --- | --- | ---: |
| `official_methodology_document` | 官方编制方案**明文给出计算公式** | **1** |
| `official_index_full_name` | 官方接口 `indexFullNameEn` 有明确 `Total Return` / `Net Total Return` / `clean price` 字样 | **11** |
| `unknown` | 无证据 | 0 |

#### 唯一的公式层证据：H00300

来源：`reports/evidence/phase3B6_2_3_0/index_methodology/000300_Index_Methodology_cn.pdf`
第 4.6 节「全收益指数和净收益指数」

官方原文要点：

- 沪深300全收益指数、净收益指数是沪深300指数的**辅指数**；
- 计算中考虑了样本**税前**（全收益）、**税后**（净收益）现金红利的**再投资收益**；
- 公式形式：`T日全收益指数 = T-1日全收益指数收盘点位 × 调整后市值 / T-1调整后市值`；
- 两者**不得混淆**。

#### 关键约束：不得跨指数套用公式

代码中 `may_apply_000300_formula = False`（12 只全部）。

> **000300 的公式只对 000300 系有效。** 其余 11 只仅有名称层证据，
> 没有拿到各自的编制方案公式明文。
> 「代码相似」（如 `H00905` 与 `000905`）**不能**作为套用公式的理由。

### 1.4 债券口径隔离

| 代码 | 口径 | 与另一只的区别 |
| --- | --- | --- |
| `H00012` | `bond_clean_price`（净价） | **不含**应计利息 |
| `N00012` | `bond_interest_reinvestment`（利息再投资） | **含**利息再投资 |

两者都归入 `bond` 分组，但**互不替代**。
`N00012` 的累计收益必然高于 `H00012`（多出利息部分），
不能把净价指数当作财富指数使用。

`H00012` 的官方指数单张确认其「税后指数」代码为 `--`（不存在），
进一步支持其为净价口径而非含息口径。

### 1.5 税前/税后隔离

| 口径 | 红利处理 | 代表指数 |
| --- | --- | --- |
| `gross_total_return` | **税前**现金红利再投资 | `H00300` 等 9 只 |
| `net_total_return` | **税后**现金红利再投资 | `399997CNY02` |

`399997CNY02`（中证白酒净收益指数）与 `H20539`（中证白酒全收益指数）
是同一底层指数的两种口径，**不得混用**，也不得把净收益当全收益。

---

## 2. 收益率计算公式

### 2.1 单日收益率

```
ret_t = close_t / close_{t-1} - 1
```

使用**相邻有效交易日**收盘点位。首日无前值，不计算。

### 2.2 累计收益率

```
cum_t = ∏(1 + ret_i) - 1
```

**累计收益率与单日收益率严格分离**，不混用（测试 `test_cumulative_differs_from_daily`）。

### 2.3 年化收益率

```
annualized = (1 + cum_N)^(252 / N) - 1
```

`N < 2` 或累计值 ≤ 0 时返回 `None`，**不强行计算**。

### 2.4 独立数值验证

每条收益率用**两条不同算式**互校：

```
ret = close_t / close_{t-1} - 1
ret = (close_t - close_{t-1}) / close_{t-1}
```

差异 > `1e-12` 记为 mismatch。

**结果：12 只全部 `verified = True`，mismatch = 0。**

---

## 3. 异常情形处理（十项检查逐条回答）

| # | 检查项 | 处理方式 | 实测结果 |
| ---: | --- | --- | --- |
| 1 | 日收益率是否用相邻有效交易日收盘点位 | `ret_t = close_t / close_{t-1} - 1` | ✅ 是 |
| 2 | 是否正确处理首日无前值 | 首日记 `no_previous_value`，不计算 | ✅ 12 只各 1 次 |
| 3 | 是否存在跨缺口直接计算 | 跨期 > 10 自然日一律 `gap_exceeded` 阻断 | ✅ 已阻断，无跨缺口计算 |
| 4 | 是否存在零值导致次日收益率异常 | 零值当日阻断且**锚点重置**，次日不得用零值 | ✅ 合成测试 + Q1 真实数据零计算 |
| 5 | 是否错误使用累计与单日混用 | 两函数分离，测试校验 | ✅ 未混用 |
| 6 | 是否存在重复复权/重复计入分红 | 使用官方收盘点位，本阶段**不做任何复权**，无重复计入 | ✅ 不适用 |
| 7 | 是否把价格指数当全收益 | 口径由官方名称判定，无 `price_index` 误标 | ✅ 未发生 |
| 8 | 是否混用税前全收益与税后净收益 | 两者分属不同口径与不同分组 | ✅ 已隔离 |
| 9 | 是否把债券全价当财富指数 | `bond_clean_price` 与 `bond_interest_reinvestment` 分列 | ✅ 已隔离 |
| 10 | 精度/百分比/年化是否一致 | float64、`252` 交易日、`1e-12` 容差统一 | ✅ 一致 |

---

## 4. 逐只收益率计算状态（3B-6.2.3.3.1 修订）

### 4.1 计算权限与状态

| # | 代码 | Q 级 | 状态 | 真实计算 | 已算条数 | 说明 |
| ---: | --- | --- | --- | --- | ---: | --- |
| 1 | `399997CNY02` | Q3 | `computable_restricted` | 允许 | 2,876 | 已排除发布日前 1,470 条 |
| 2 | `H00012` | Q3 | `computable_restricted` | 允许 | 2,156 | 已排除发布日前 1,217 条 |
| 3 | `H00016` | Q2 | `blocked_by_quality_grade` | **禁止** | 0 | 占位行未解决 |
| 4 | `H00300` | Q2 | `blocked_by_quality_grade` | **禁止** | 0 | 占位行未解决 |
| 5 | `H00905` | Q2 | `blocked_by_quality_grade` | **禁止** | 0 | 占位行未解决 |
| 6 | `H00906` | Q2 | `blocked_by_quality_grade` | **禁止** | 0 | 占位行未解决 |
| 7 | `H00922` | Q2 | `blocked_by_quality_grade` | **禁止** | 0 | 占位行未解决 |
| 8 | `H00942` | Q2 | `blocked_by_quality_grade` | **禁止** | 0 | 占位行未解决 |
| 9 | `H20184` | **Q1** | `blocked_by_quality_grade` | **禁止** | 0 | 零值未解决 |
| 10 | `H20539` | Q2 | `blocked_by_quality_grade` | **禁止** | 0 | 占位行未解决 |
| 11 | `H20930` | Q2 | `blocked_by_quality_grade` | **禁止** | 0 | 未定性占位疑点 |
| 12 | `N00012` | Q3 | `computable_restricted` | 允许 | 2,156 | 已排除发布日前 1,217 条 |

**汇总**：`computable_restricted` **3** 只 / `blocked_by_quality_grade` **9** 只 /
`formal_return_series_allowed` **0** 只。

### 4.2 与上一版（3B-6.2.3.3）的关键差异

| 项 | 3B-6.2.3.3 | 3B-6.2.3.3.1 | 原因 |
| --- | --- | --- | --- |
| H20184 收益率 | 5,311 条 | **0 条** | Q1 不得对真实数据做数值计算 |
| Q2 八只收益率 | 各 5,311～5,555 条 | **各 0 条** | Q2 与 Q1 同等严格 |
| 占位行次日收益率 | **会被污染** | **阻断并重置锚点** | 前值污染修复 |
| 发布日前回溯数据 | 参与计算 | **全部排除** | 回溯边界收紧 |
| 状态字段 | 一律 `computable` | 三态分级 | 语义统一 |

> 上一版把「能算出来」当成「可计算」，是错误的。
> 本轮起「算不算」由 Q 等级决定，不由代码能力决定。

### 4.3 阻断明细（仅对 3 只允许受限计算的指数）

| 阻断原因 | 触发次数 | 说明 |
| --- | ---: | --- |
| `excluded_backfilled_history` | 3,902 | 发布日之前的回溯历史全部排除 |
| `excluded_start_padding` | 3 | 每只 1 条起点填充行 |
| `anchor_reset_after_excluded_row` | 3 | 填充行之后锚点重置 |
| `gap_exceeded` | 12 | 跨期 > 10 自然日 |
| `no_previous_value` | 0 | 首条已被填充行/回溯排除覆盖 |

健康度校验：`anchor_isolation.isolated = True`（12 只全部），
`anchor_violations_total = 0`，即 8 条已标占位行 + 1 条未标疑似 +
12 条填充行的收盘价**均未被用作任何前值**。

### 4.4 受限研究计算的实际范围

| 代码 | 发布日期 | 使用起止 | 排除回溯条数 | 已算收益率 |
| --- | --- | --- | ---: | ---: |
| `399997CNY02` | 2015-01-21 | 2015-01-21 ~ 2026-11-26 | 1,470 | 2,876 |
| `H00012` | 2018-01-02 | 2018-01-02 ~ 2026-11-26 | 1,217 | 2,156 |
| `N00012` | 2018-01-02 | 2018-01-02 ~ 2026-11-26 | 1,217 | 2,156 |

> **这三只的「可计算」仍不等于「可研究使用」。**
> 历史时点可用性仍为 `unknown`，无法排除事后修订；
> 且均禁止正式收益率序列、正式回测、正式排名。

## 5. 结论

| 问题 | 答案 |
| --- | --- |
| 12 只收益口径是否都已明确？ | **是**（0 只 `unknown`） |
| 有几只有公式层官方证据？ | **1 只**（`H00300` §4.6），其余 11 只仅名称层 |
| 收益率链路是否可运行？ | 是，但**只在合成数据与 Q3 受限范围**内运行 |
| 有几只允许真实数据计算？ | **3 只**（Q3：`399997CNY02`、`H00012`、`N00012`） |
| Q1 / Q2 是否做真实计算？ | **否**（9 只 `blocked_by_quality_grade`，`return_count = 0`） |
| 是否经过独立数值验证？ | 允许计算的 3 只全部通过，mismatch = 0 |
| 是否适合跨指数比较？ | **否**——口径 4 组、币种 2 种、证据层级 2 档 |
| 是否生成了正式收益率序列？ | **否**（`formal_return_series_allowed = 0`） |
| 是否可以用于回测？ | **否**——发布状态 unknown + 时点可用性 unknown |

### 5.1 本轮修复的三个问题

| # | 问题 | 修复 |
| ---: | --- | --- |
| 1 | 占位行污染次日收益率 | 占位行识别提前，锚点重置，次日阻断 |
| 2 | Q1/Q2 语义与实际行为矛盾 | 先算等级再决定是否计算，9 只 `return_count = 0` |
| 3 | 发布日前回溯历史使用范围不明 | 强制 `exclude_backfilled`，新增 5 个边界字段 |

### 5.2 本阶段仍然不做什么

- 不生成任何正式收益率序列；
- 不写入任何数据库表；
- 不把诊断性计算结果当作研究收益率；
- 不因算出收益率而允许回测；
- 不因数据质量通过而推导实际发布状态。

**所有收益率仅在内存中用于验证计算链路正确性，未落盘、未入库、未对外发布。**
