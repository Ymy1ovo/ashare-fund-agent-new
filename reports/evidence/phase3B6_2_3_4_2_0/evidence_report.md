# 阶段3B-6.2.3.4.2.0.2 局部变更验证分级与版本生效日期关联报告

**输入 HEAD**：`41498668365af4f6492ef0e2daf5d748c32813b7`
**生成时间**：2026-12-03T15:36:13
> 本阶段为验收修复：区分「局部要素变更」与「完整基准变更」，
> 并把已证实的生效日期关联到规范化版本。未重抓原始文件。

---

## 1. 变更事件验证分级（本轮核心修正）

**完整 `verified` 必须同时满足三个条件：**

1. 同基金存在 ≥2 个语义不同的规范化版本
2. 官方公告明确记载变更事实
3. 公告写出明确生效日期

缺第 1 条者，即使事实与生效日期都已证实，也只能是
`partial_change_verified`（局部要素变更）。

| 事件 | 基金 | 状态 | 变更范围 | 双版本 | 事实 | 生效日 |
| --- | --- | --- | --- | --- | --- | --- |
| `001938_ce01` | `001938` | **`partial_change_verified`** | `partial_element_change` | ❌ | ✅ | ✅ |
| `519066_ce01` | `519066` | **`verified`** | `full_benchmark_change` | ✅ | ✅ | ✅ |

| 统计项 | 值 |
| --- | ---: |
| 变更事件总数 | **2** |
| **完整 verified 事件** | **1** |
| **局部 change_verified 事件** | **1** |
| 已验证局部要素变更 | 1 |
| 有明确生效日期的事件 | 2 |

---

## 2. 001938 事件状态修复

| 项 | 修复前 | 修复后 |
| --- | --- | --- |
| `change_event_status` | `verified`（越级） | **`partial_change_verified`** |
| `change_scope` | 无 | **`partial_element_change`** |
| `verified_version_count` | 0 | **0**（如实反映无完整版本） |
| `timeline_verification` | `timeline_verified`（含义不清） | **`timeline_partially_verified`** |
| 变更事实 | `change_fact_verified` | **保留** `change_fact_verified` |
| 生效日期 | 2026-11-30 | **保留** 2026-11-30 |
| 公告页码 | 12 | **保留** 12 |
| 文件 SHA | 已记录 | **保留** `3b011461cd7e4e8c` |

**局部要素变更事实**：
- 中证500指数 → 中证800指数

> 本事件只证明基准要素发生更换及生效日期，公告未给出变更前后完整基准公式与全部权重，因此不构造完整版本，不计入完整基准版本变更统计

> timeline_partially_verified 仅表示该局部要素变更事件的生效日期已由公告证实，**不代表**该基金完整基准版本时间线已建立

---

## 3. 519066 版本生效日期关联

| 项 | 修复前 | 修复后 |
| --- | --- | --- |
| 新版本 `effective_date_from` | null | **2026-07-27** |
| 旧版本 `effective_date_to` | null | **null（保持）** |

| 版本 | 状态 | eff_from | eff_to | 关联事件 | 日期验证 |
| --- | --- | --- | --- | --- | --- |
| `050002_cv01` | `current` | null | null | — | `no_evidence` |
| `519066_cv01` | `current` | 2026-07-27 | null | 519066_ce01 | `verified` |
| `519066_cv02` | `historical` | null | null | 519066_ce01 | `end_date_unavailable` |

**新版本生效日期的证据链**：

| 项 | 值 |
| --- | --- |
| 事件 ID | `519066_ce01` |
| 来源文件 | `519066_current_contract_02.pdf` |
| 文件 SHA256 | `a9b2a30b36067f5994af2ec29ef959703fce48178e1002367018b8ed52375e2d` |
| 页码 | 1 |
| 原文 | 决定自 2026年7月27日起调整旗下部分基金的业绩比较基准 |

**旧版本结束日期为何保持 null**：

> 公告只写出新基准自 2026-07-27 起生效，**未写出旧基准的结束日期**；不得推断为 2026-07-26，故 effective_date_to 保持 null

---

## 4. 事件与版本关联

| 事件 | 关联版本数 | 关联版本 ID | 语义签名数 |
| --- | ---: | --- | ---: |
| `001938_ce01` | 0 | — | 0 |
| `519066_ce01` | 2 | `519066_cv01`、`519066_cv02` | 2 |

---

## 5. 统计总览（明细动态复算）

| 项目 | 值 |
| --- | ---: |
| `total_funds` | **10** |
| `funds_with_any_document` | **3** |
| `funds_without_document` | **7** |
| `funds_with_verified_clause` | **3** |
| `documents_total` | **12** |
| `current_contract_count` | **2** |
| `current_prospectus_count` | **2** |
| `historical_prospectus_count` | **5** |
| `custody_agreement_count` | **0** |
| `benchmark_change_notice_count` | **2** |
| `general_amendment_notice_count` | **1** |
| `clause_extracted_docs` | **10** |
| `canonical_version_count` | **3** |
| `change_event_count` | **2** |
| `change_events_verified` | **1** |
| `change_events_partial` | **1** |
| `versions_with_effective_date_from` | **1** |
| `versions_with_effective_date_to` | **0** |
| `change_events_with_effective_date` | **2** |
| `timeline_verified_event_count` | **1** |
| `timeline_partial_event_count` | **1** |
| `page_verified_clause_count` | **4** |
| `page_unverified_clause_count` | **6** |
| 官方证据覆盖率 | **30%** |

---

## 6. 门禁

| 门禁 | 值 |
| --- | --- |
| `ready_for_research_analysis` | **true** |
| `ready_for_backtest` | **false** |
| `ready_for_formal_ranking` | **false** |
| `ready_for_3b6_2_3_1_series_build` | **false** |
| `benchmark_fully_reproducible` | **false** |

