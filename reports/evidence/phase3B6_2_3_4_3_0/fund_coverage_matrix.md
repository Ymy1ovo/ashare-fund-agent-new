# 阶段3B-6.2.3.4.5.0 基金证据覆盖矩阵

**输入 HEAD**：`e36f95ff95d82021e60078748570b151b9d11126`
**生成时间**：2026-12-07T14:45:01

> 本版修正 001938 的 `previous_fields_4403` 为真实基线快照，
> 并统一现金项语义。

---

## 1. 全局统计

| 统计项 | 值 |
| --- | ---: |
| 基金总数 | **15** |
| 有官方文件基金数 | **8** |
| 完整官方公式基金数 | **8** |
| 部分公式基金数 | **0** |
| 无官方证据基金数 | **7** |
| 官方文件总数 | **208** |
| 规范化版本总数 | **10** |
| **指数身份映射已知基金数** | **2** |
| **合同明确指定指数代码基金数** | **1** |
| **收益口径已知基金数** | **0** |
| 当前未解决缺口数 | **13** |
| 已解决缺口数 | **1** |
| 当前未解决 P0 数 | **0** |
| 未解决事项总数 | **57** |

### 1b. 三项指数统计的口径定义（互不等价）

| 统计项 | 定义 | 计算依据 |
| --- | --- | --- |
| **指数身份映射已知** | 基准所指指数名称与官方指数身份映射已获足够证据确认 | `benchmark_index_identity_known == true` |
| **合同明确指定指数代码** | 基金官方合同或其他合规官方原文**明确写出**具体指数代码 | `contract_specifies_index_code == true` |
| **收益口径已知** | 基金官方原文明确指定价格/全收益/净收益口径 | `benchmark_return_type_known == true` |

> **禁止合并。** 官方指数库能建立名称↔代码映射，**不等于**基金合同指定了该代码。
> 指数自身收益类型已知，**不等于**基金合同指定了收益口径。


---

## 2. 001938 更新前后对比（逐字段）

| 字段 | 基线（d6471aaf） | 当前 |
| --- | --- | --- |
| `official_documents_count` | 2 | 7 |
| `current_contract_available` | **false** | **true** |
| `current_prospectus_available` | **false** | **true** |
| `historical_prospectus_available` | **false** | **false** |
| `benchmark_formula_complete` | **false** | **true** |
| `component_weights_complete` | **false** | **true** |
| `benchmark_index_identity_known` | **null** | **true** |
| `benchmark_return_type_known` | **null** | **false** |
| `cash_component_semantics_known` | **null** | **true** |
| `historical_versions_count` | 0 | 0 |
| `canonical_version_count` | 0 | 0 |
| `historical_end_date_known` | **false** | **false** |
| `evidence_status` | partial_official_formula | complete_official_formula |
| `source_file_count` | 2 | 7 |
| `document_kinds` | {'benchmark_change_notice': 1, 'general_amendment_notice': 1 | {'benchmark_change_notice': 1, 'general_amendment_notice': 1 |
| `element_change_only` | **true** | **false** |
| `source_file_ids` | ['001938_benchmark_change_notice_01.pdf', '001938_current_co | ['001938_benchmark_change_notice_01.pdf', '001938_current_co |
| `unresolved_items` | ['缺少现行基金合同', '缺少现行招募说明书', '基准公式不完整'] | ['指数收益口径（价格/全收益/净收益）未知', '旧基准公式结束日期未知（null）', '2026-10-30 合同 |

---

## 3. 现金项语义

| 项 | 值 |
| --- | --- |
| `cash_component_semantics_known` | **true**（已确认不含现金项） |
| `cash_rate_benchmark` | **null**（不适用） |

**说明**：本公式不含现金项，现金基准不适用（null）；不是『现金利率未知』。

---

## 3b. 001938 来源文件清单（7 份）

| 文件 |
| --- |
| `001938_benchmark_change_notice_01.pdf` |
| `001938_current_contract_01.pdf` |
| `001938_contract_20261130.pdf` |
| `001938_contract_20261030.pdf` |
| `001938_prospectus_20261130.pdf` |
| `001938_annual_report_2025.pdf` |
| `001938_interim_report_2026.pdf` |

---

## 4. 15 只基金状态

| 基金 | 名称 | 文件数 | 规范化版本 | 公式完整 | 状态 |
| --- | --- | ---: | ---: | --- | --- |
| `000051` | 华夏沪深300ETF联接 | 0 | 0 | 否 | no_official_evidence |
| `110020` | 易方达沪深300ETF联接 | 53 | 1 | 是 | complete_official_formula |
| `161725` | 招商中证白酒指数(LOF) | 30 | 1 | 是 | complete_official_formula |
| `007300` | 国联安中证半导体ETF联接 | 0 | 0 | 否 | no_official_evidence |
| `000478` | 建信中证500指数增强 | 0 | 0 | 否 | no_official_evidence |
| `000961` | 天弘沪深300ETF联接 | 0 | 0 | 否 | no_official_evidence |
| `050002` | 博时裕富沪深300指数 | 6 | 1 | 是 | complete_official_formula |
| `001052` | 华夏中证500ETF联接 | 0 | 0 | 否 | no_official_evidence |
| `001548` | 天弘上证50ETF联接 | 0 | 0 | 否 | no_official_evidence |
| `110022` | 易方达消费行业股票 | 61 | 1 | 是 | complete_official_formula |
| `161005` | 富国天惠成长混合(LOF) | 34 | 2 | 是 | complete_official_formula |
| `001938` | 中欧时代先锋 | 7 | 0 | 是 | complete_official_formula |
| `012346` | 易方达港股通成长混合 | 13 | 2 | 是 | complete_official_formula |
| `012344` | 嘉实领先优势混合 | 0 | 0 | 否 | no_official_evidence |
| `519066` | 汇添富蓝筹稳健混合 | 4 | 2 | 是 | complete_official_formula |


---

## 5. 阶段3B-6.2.3.4.5.0：050002 指数身份更新

| 字段 | 更新前 | 更新后 |
| --- | --- | --- |
| `benchmark_index_identity_known` | false | **true** |
| `benchmark_return_type_known` | false | **false（保持）** |
| `contract_specifies_index_code` | — | **false** |
| `contract_specifies_return_type` | — | **false** |
| `official_documents_count` | 6 | **6（不变）** |

新增官方指数证据 3 份（中证指数有限公司官方接口 JSON）：

| 代码 | 官方全称 | 自身收益类型 |
| --- | --- | --- |
| `000300` | 沪深300指数 | 价格 |
| `H00300` | 沪深300全收益指数 | 全收益 |
| `N00300` | 沪深300净收益指数 | 净收益 |

**但 050002 合同 6 份原文均未出现上述任何代码，收益口径仍为 unknown。**
`funds_with_index_code_known`：1 → **2**。
`total_official_documents` 保持 **208**（指数证据不计入基金官方文件数）。

---

## 6. 阶段3B-6.2.3.4.5.0.2：指数收益类型证据等级升级

| 候选 | 上一轮 | 本轮 | 官方依据 |
| --- | --- | --- | --- |
| `000300` | 强推断 | **官方直接确认** | 编制方案 p8 除息不修正 |
| `H00300` | 名称确认 | **名称直接确认**；税前为公式对照推出 | p7 首句并列，非直述 |
| `N00300` | 名称确认 | **官方直接确认** | 编制方案 p7 税后 10% |
| 同样本同权重 | 弱推断 | **降级为有限结论** | 原文未明文写同样本同权重 |

**三项统计不变**：身份映射已知 **2**、合同指定代码 **1**、收益口径 **0**。

> 本轮只升级「指数自身」证据强度，**未改变合同层面结论**。
