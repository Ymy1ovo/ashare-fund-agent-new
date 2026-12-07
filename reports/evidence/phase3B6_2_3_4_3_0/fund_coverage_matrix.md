# 阶段3B-6.2.3.4.4.0.3 基金证据覆盖矩阵

**输入 HEAD**：`d6471aaf0bd0f81362f1eedd7be3c94d6013202e`
**生成时间**：2026-12-07T13:24:28

> 本版将 **001938** 更新为完整官方公式；新增 5 份已验收官方文件。
> 文件数与版本数严格分开；未执行规范化入库，canonical 版本数不变。

---

## 1. 全局统计（由 15 只基金明细动态重算）

| 统计项 | 值 |
| --- | ---: |
| 基金总数 | **15** |
| 有官方文件的基金数 | **8** |
| 无官方文件的基金数 | **7** |
| 完整官方公式基金数 | **8** |
| 部分公式基金数 | **0** |
| 无官方证据基金数 | **7** |
| 官方文件总数 | **208** |
| 规范化版本总数 | **10** |
| 指数代码已知基金数 | **1** |
| 收益口径已知基金数 | **0** |
| 生效日期已知基金数 | **2** |
| 历史结束日期已知基金数 | **0** |
| 当前未解决缺口数 | **13** |
| 已解决缺口数 | **1** |
| 当前未解决 P0 数 | **0** |
| 未解决事项总数 | **59** |

---

## 2. 15 只基金状态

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

## 3. 001938 详细状态（本轮更新）

| 字段 | 值 |
| --- | --- |
| `official_documents_count` | 7 |
| `source_file_count` | 7 |
| `current_contract_available` | **是** |
| `current_prospectus_available` | **是** |
| `historical_prospectus_available` | **否** |
| `benchmark_formula_complete` | **是** |
| `component_weights_complete` | **是** |
| `benchmark_index_identity_known` | **是** |
| `benchmark_return_type_known` | **否** |
| `cash_component_semantics_known` | **否** |
| `official_change_notice_available` | **是** |
| `historical_versions_count` | 0 |
| `canonical_version_count` | 0 |
| `effective_date_known` | **是** |
| `historical_end_date_known` | **否** |
| `evidence_level` | L1 |
| `evidence_status` | complete_official_formula |
| `element_change_only` | **否** |

**来源文件（7 份）**

| 文件 |
| --- |
| `001938_benchmark_change_notice_01.pdf` |
| `001938_current_contract_01.pdf` |
| `001938_contract_20261130.pdf` |
| `001938_contract_20261030.pdf` |
| `001938_prospectus_20261130.pdf` |
| `001938_annual_report_2025.pdf` |
| `001938_interim_report_2026.pdf` |

**文档类型分布**：`{"benchmark_change_notice": 1, "general_amendment_notice": 1, "current_contract": 2, "contract_revision": 2, "current_prospectus": 2, "annual_report": 2, "interim_report": 2}`

**未解决事项**：

- 指数收益口径（价格/全收益/净收益）未知
- 现金项语义未知（本公式不含现金基准）
- 旧基准公式结束日期未知（null）
- 2026-10-30 合同在 2026-11-30 前的法律适用状态 unknown
- 未取得变更前的完整历史基金合同（仅定期报告原文支持旧公式）

