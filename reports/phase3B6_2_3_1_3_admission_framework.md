# 阶段3B-6.2.3.1.3 全收益指数候选正式准入决策体系

> **只读决策框架。不改变上一阶段封板结论，不升级任何候选，不开放任何门禁。**

**本轮任务基线 HEAD**：`40462a37a29cf4d3c6fcb2fd1a10a09f96fa32e1`

---

## 0. 核心结论

| 项 | 结果 |
| --- | --- |
| 候选总数 | **12** |
| **正式研究序列（T4）** | **0** |
| **回测准入序列（T5）** | **0** |
| 代理研究候选（T3） | **11** |
| 原始数据候选（T1） | **1**（`H20184`） |
| 可执行缺口候选 | **11**（均有工程或官方渠道路径） |
| 完全阻断候选 | **1**（`H20184` 需官方纠正零值） |

**本阶段不新增任何正式准入。所有门禁保持关闭。**

---

## 1. 五级准入体系

| 层级 | 名称 | 必需条件 | 含义 | 允许 | 禁止 |
| --- | --- | --- | --- | --- | --- |
| **T1** | 原始数据候选 | 官方身份 + 原始行已归档 | 允许归档，**不代表质量通过** | 数据质量审计、证据追溯 | 任何收益计算、任何回测 |
| **T2** | 质量验证候选 | T1 + 收益口径 + 数据质量通过 | 身份/口径/质量已验证 | 数据质量研究、异常模式分析 | 收益计算（若有致命质量）、回测 |
| **T3** | 代理研究候选 | T2 + 日历状态显式（代理/未知/疑点） | 可做**标注限制**的探索性研究 | 描述性统计、探索性分析 | 声称无未来偏差的回测、正式排名、对外发布 |
| **T4** | 正式研究序列 | T3 + **真实起点确认** + **官方日历验证** + **时点可用** | 具备充分官方证据 | 正式研究分析、基准结构分析 | 回测（需 T5） |
| **T5** | 回测准入序列 | T4 + 无未来偏差 + 历史可用 + 对齐有据 + 异常已处理 + 无未解决连续性问题 + 可追溯可重放 | 满足严格回测条件 | 严格历史回测、业绩归因 | — |

### 1.1 三条不可逾越的红线

| 红线 | 说明 |
| --- | --- |
| **代理日历 ≠ 官方日历** | `verified_against_proxy_calendar` 永远不能充当 `verified_official_calendar` |
| **当前可下载 ≠ 历史时点可用** | 今天能取到 ≠ 当年已公开 |
| **官方身份 ≠ 官方序列完整性** | 指数身份确认不等于历史行情完整可验证 |

---

## 2. 当前层级分布

| 层级 | 数量 | 候选 |
| --- | ---: | --- |
| T1 原始数据 | **1** | `H20184`（致命零值） |
| T2 质量验证 | 0 | — |
| **T3 代理研究** | **11** | `399997CNY02` `H00012` `H00016` `H00300` `H00905` `H00906` `H00922` `H00942` `H20539` `H20930` `N00012` |
| **T4 正式研究** | **0** | — |
| **T5 回测准入** | **0** | — |

**为什么 T2 为 0**：T2 要求「身份+口径+质量通过」。
11 个候选满足此条件，但同时满足 T3 的日历显式条件，
因此直接归入 T3。`H20184` 质量不通过，止步 T1。

---

## 3. 12 候选完整决策矩阵

| 候选 | 市场 | 口径 | 等级 | 连续性 | 起点 | 时点 | 质量 | **层级** | 可执行缺口 | 阻断缺口 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | ---: | ---: |
| `399997CNY02` | stock | net_total_return | **B** | 代理验证 | unknown | unknown | pass | **T3** | 1 | 8 |
| `H00012` | bond | bond_clean_price | C | unknown | unknown | unknown | pass | **T3** | 3 | 6 |
| `H00016` | stock | gross_total_return | C | 未解决疑点 | unknown | unknown | pass | **T3** | 3 | 6 |
| `H00300` | stock | gross_total_return | C | 未解决疑点 | unknown | unknown | pass | **T3** | 3 | 6 |
| `H00905` | stock | gross_total_return | C | 未解决疑点 | unknown | unknown | pass | **T3** | 3 | 6 |
| `H00906` | stock | gross_total_return | C | 未解决疑点 | unknown | unknown | pass | **T3** | 3 | 6 |
| `H00922` | stock | gross_total_return | C | 未解决疑点 | unknown | unknown | pass | **T3** | 3 | 6 |
| `H00942` | stock | gross_total_return | C | 未解决疑点 | unknown | unknown | pass | **T3** | 3 | 6 |
| **`H20184`** | stock | gross_total_return | **D** | 未解决疑点 | unknown | unknown | **has_fatal** | **T1** | 3 | 6 |
| `H20539` | stock | gross_total_return | C | 未解决疑点 | unknown | unknown | pass | **T3** | 1 | 8 |
| `H20930` | hk | gross_total_return | C | unknown | unknown | unknown | pass | **T3** | 3 | 6 |
| `N00012` | bond | bond_interest_reinvestment | C | unknown | unknown | unknown | pass | **T3** | 3 | 6 |

---

## 4. 正式准入阻断原因（逐候选可追溯）

### 4.1 全部 12 个候选的共性阻断

| # | 阻断原因 | 证据缺口 | 可追溯 |
| ---: | --- | --- | --- |
| 1 | **真实历史起点未确认** | 无官方文件证明历史行情起始日 | `historical_start.official_history_start_date` |
| 2 | **官方交易日历未验证** | 仅有项目 A 股日历代理 | `calendar.calendar_is_official = false` |
| 3 | **历史时点可用性未验证** | 无历史快照/发布时间/修订记录 | `point_in_time.historical_point_in_time_status = unknown` |

**三项全为 0/12 → T4 必然为 0。**

### 4.2 `H20184` 额外阻断

| 项 | 值 |
| --- | --- |
| 异常日期 | `2013-06-28` |
| `close` | **`0.0`（原样保留）** |
| `fatal_issue_count` | **1** |
| 影响 | **止步 T1，不得作为任何收益来源** |
| 需要的证据 | 官方该日真实收盘值（或确认无法取得） |

### 4.3 8 个疑似休市候选

| 候选 | 疑似日期 | 官方日历证据 | 可解决路径 |
| --- | --- | --- | --- |
| `H00016` `H00300` `H00905` `H00906` `H00922` `H00942` `H20539` `H20184` | `2018-06-18`（端午） | **无** | 取得官方 A 股指数发布日历后可解决 |

**不得直接升级为代理验证通过。**

### 4.4 3 个日历未知候选

| 候选 | 市场 | 需取得的日历 | 已尝试来源 |
| --- | --- | --- | --- |
| `H00012` | 债券 | 上交所债券市场官方日历 | `sse.com.cn`（JS 渲染，无结构化数据） |
| `N00012` | 债券 | 同上 | 同上 |
| `H20930` | 港股 | 港交所官方日历 | `hkex.com.hk`（JS 渲染） |

**不得使用 A 股日历代替。**

---

## 5. 程序化准入检查

准入层级由 `scripts/build_3b6_2_3_1_3_matrix.py::compute_tier()` 计算，
**可重复执行、可审计**：

```python
checks = {
    "official_identity": bool(cand["official_full_name"]),
    "return_basis": cand["return_basis"] != "unknown",
    "data_quality_pass": fatal == 0,
    "historical_start_confirmed":
        cand["historical_start"]["historical_start_status"] == "confirmed",
    "official_calendar_verified":
        cand["calendar"]["calendar_is_official"] is True,
    "point_in_time_verified":
        cand["point_in_time"]["historical_point_in_time_status"] == "verified",
}
```

**T4 判定**：`T3 && historical_start_confirmed && official_calendar_verified && point_in_time_verified`

**当前 12/12 候选的三项关键条件均为 false → T4 = 0。**

---

## 6. 未来进入正式序列建设的条件

### 6.1 T3 → T4 必须同时满足

| # | 条件 | 当前 | 验证方式 |
| ---: | --- | --- | --- |
| 1 | 官方编制方案（含收益口径条款）已判读 | 7/12 有 PDF，未判读 | PDF 文本提取 + 人工核对 |
| 2 | 真实历史起点有官方证据 | **0/12** | 官方公告或档案 |
| 3 | 官方交易日历已取得 | **0/12** | 交易所官方日历 |
| 4 | 历史时点可用性已验证 | **0/12** | 历史快照或发布时间证明 |
| 5 | 疑似休市行已由官方日历解释 | 0/8 | 官方日历 |
| 6 | 无致命数据质量问题 | 11/12 | 已达标（除 `H20184`） |

### 6.2 T4 → T5 额外必须满足

| # | 条件 |
| ---: | --- |
| 7 | 历史时点无未来数据偏差（需历史快照验证） |
| 8 | 基准数据在对应历史日期真实可用 |
| 9 | 交易日对齐规则有证据 |
| 10 | 异常记录经过明确处理（排除规则可追溯） |
| 11 | 不存在未解决的重大连续性问题 |
| 12 | 所有处理可追溯、可重放 |

---

## 7. 门禁（保持不变）

| 门禁 | 值 |
| --- | --- |
| `ready_for_research_analysis` | **true** |
| `ready_for_backtest` | **false** |
| `ready_for_formal_ranking` | **false** |
| `ready_for_3b6_2_3_1_series_build` | **false** |

**本阶段未开放任何门禁。**

