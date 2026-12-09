# 阶段3B-8.0 指数数据与收益口径审计

**输入 HEAD**：`ee7863c9cb9ee4611a8cecebee5377ce9bdd9d8d`
**生成时间**：2026-12-09T11:16:25.236734

---

## 一、核心结论

> **没有任何一个指数可以用于正式基准计算。**

| 项 | 结果 |
| --- | --- |
| 可用于正式基准计算 | **0 个** |
| 可用于受限研究（价格序列，明确标注口径未知） | **10 个** |
| 必须阻断 | **全部**（含被标记为可研究的价格序列） |

## 二、10 个已入库指数

| 指数代码 | 官方名称 | 收益口径 | 数据源 | 有效行数 | 真实起始日 | 首行状态 |
| --- | --- | --- | --- | ---: | --- | --- |
| 000012 | 上证国债指数 | **unknown** | akshare.stock_zh_index_hist_ | 5557 | 2004-01-02 | suspect |
| 000016 | 上证50指数 | **unknown** | akshare.stock_zh_index_hist_ | 5558 | 2004-01-02 | suspect |
| 000300 | 沪深300指数 | **unknown** | akshare.stock_zh_index_hist_ | 5557 | 2004-01-02 | suspect |
| 000905 | 中证小盘500指数 | **unknown** | akshare.stock_zh_index_hist_ | 5316 | 2004-12-31 | suspect |
| 000906 | 中证800指数 | **unknown** | akshare.stock_zh_index_hist_ | 5316 | 2004-12-31 | suspect |
| 000922 | 中证红利指数 | **unknown** | akshare.stock_zh_index_hist_ | 5316 | 2004-12-31 | suspect |
| 000942 | 中证内地消费主题指数 | **unknown** | akshare.stock_zh_index_hist_ | 5316 | 2004-12-31 | suspect |
| 399997 | 中证白酒指数 | **unknown** | akshare.stock_zh_index_hist_ | 4344 | 2009-01-05 | suspect |
| 930930 | 中证港股通综合指数 | **unknown** | akshare.stock_zh_index_hist_ | 2998 | 2014-11-14 | suspect |
| H30184 | 中证全指半导体产品与设备指数 | **unknown** | akshare.stock_zh_index_hist_ | 5314 | 2005-01-04 | suspect |

### 2.1 首行均为占位行

全部 10 个指数的首行日期都是 `2004-01-01`，且被标记为 `suspect`：

> 「接口基线占位行：日期与第二行间隔异常或非交易日，不是真实行情」

**真实数据从 2004-01-02 开始。** 这一点在收益计算中已经正确处理（只取 quality_status=valid），但必须记录在案，避免未来有人误把 2004-01-01 当真实起点。

### 2.2 收益口径全部未知

`index_master.return_basis` 全部为 `unknown`，证据字段统一写着：

> 「来源仅提供指数收盘点位，无全收益口径证据，保守标记 unknown」

这意味着：**系统有价格点位，但没有证据说明这是哪一种收益口径。**

在指数编制体系里，「沪深300指数」通常指价格指数，而「沪深300全收益」是另一个代码（H00300）。但「通常」不是证据。按项目规则，必须阻断。

## 三、12 个 TR（全收益/净收益）候选

`tr_candidate_master` 表登记了 12 个 TR 指数，用于理论上匹配「全收益」需求：

| TR代码 | 对应价格指数 | 官方简称 | 收益口径 | 映射验证 | 证据等级 | 正式准入 |
| --- | --- | --- | --- | --- | --- | --- |
| 399997CNY02 | 399997 | 中证白酒净收益 | net_total_return | 1 | technical_inference | **0** |
| H00012 | 000012 | 国债指数(净) | bond_clean_price | 0 | technical_inference | **0** |
| H00016 | 000016 | 50收益 | gross_total_return | 1 | technical_inference | **0** |
| H00300 | 000300 | 300收益 | gross_total_return | 1 | technical_inference | **0** |
| H00905 | 000905 | 500收益 | gross_total_return | 1 | technical_inference | **0** |
| H00906 | 000906 | 800收益 | gross_total_return | 1 | technical_inference | **0** |
| H00922 | 000922 | 中红收益 | gross_total_return | 1 | technical_inference | **0** |
| H00942 | 000942 | 内地消收 | gross_total_return | 1 | technical_inference | **0** |
| H20184 | H30184 | 半导体全收益 | gross_total_return | 1 | technical_inference | **0** |
| H20539 | 399997 | 中证白酒全收益 | gross_total_return | 1 | technical_inference | **0** |
| H20930 | 930930 | 港股综合(全) | gross_total_return | 1 | technical_inference | **0** |
| N00012 | 000012 | 国债指数(利) | bond_interest_reinvestment | 0 | technical_inference | **0** |

### 3.1 致命缺陷：零官方映射文档

| 检查项 | 结果 |
| --- | --- |
| `official_mapping_document_found = 1` | **0 / 12** |
| `formal_series_admitted = 1` | **0 / 12** |
| `mapping_evidence_level` 为 `technical_inference` | **12 / 12** |
| `real_history_start` 为 `unknown` | **12 / 12** |

**「technical_inference」的含义**：通过比对价格指数与 TR 指数的基点、比值单调性等技术手段推断两者对应关系，**但没有中证指数公司出具的官方映射文件**。

这种推断在工程上有参考价值，在证据上不成立。

### 3.2 三个映射未通过的技术候选

| TR代码 | 原因 |
| --- | --- |
| H00012 | 基点不匹配或比值不满足单调，映射验证未通过 |
| N00012 | 基点不匹配或比值不满足单调，映射验证未通过 |

### 3.3 数据质量

| TR代码 | 行数 | 覆盖状态 | 连续性状态 |
| --- | ---: | --- | --- |
| 399997CNY02 | 4349 | verified | verified_against_proxy_calendar |
| H00012 | 3376 | unknown | unknown |
| H00016 | 5563 | verified | has_unresolved_suspicion |
| H00300 | 5321 | verified | has_unresolved_suspicion |
| H00905 | 5321 | verified | has_unresolved_suspicion |
| H00906 | 5321 | verified | has_unresolved_suspicion |
| H00922 | 5321 | verified | has_unresolved_suspicion |
| H00942 | 5321 | verified | has_unresolved_suspicion |
| H20184 | 5320 | verified | has_unresolved_suspicion |
| H20539 | 4350 | verified | has_unresolved_suspicion |
| H20930 | 3003 | unknown | unknown |
| N00012 | 3376 | unknown | unknown |

注意：8 个候选的 `continuity_status` 为 `has_unresolved_suspicion`，即连续性仍存在未解决的疑点。

## 四、三类成分的数据可用性

| 成分类型 | 库内条数 | 数据可用 | 说明 |
| --- | ---: | --- | --- |
| 股票指数 | 18 | **10 个有价格序列** | 口径全 unknown |
| 债券指数 | 5 | **0 个有序列** | 无 bond_index 专用表 |
| 现金利率 | 10 | **0 个** | 无利率表、无计息规则 |
| 固定利率 | 1 | **0 个** | 同上 |

### 4.1 债券指数完全空白

5 条 `bond_index` 成分**全部没有 `index_code`**，包括：

- 中债综合全价（161005 旧版、110022）
- 中债-国债总全价(1-3年)（161005 新版）
- 中证综合债券（001938）
- 中债-总全价（012346）
- 中债综合财富（012344）

中债指数由**中债金融估值中心**发布，需要单独的数据源。当前库内没有任何中债序列。

### 4.2 现金利率完全空白

10 条 `cash` 成分 + 1 条 `fixed_rate` 成分，需要的字段一个都没有：

| 必需字段 | 现状 |
| --- | --- |
| 利率数值 | 无 |
| 日计息基础（ACT/365 等） | 无 |
| 单利/复利 | 无 |
| 税前/税后 | 无（合同只写「税后」但无税率处理规则） |

## 五、口径判定：合同未指定时的处理

这是本项目最容易被做错的地方。以 050002 为例：

合同写「沪深300指数收益率×95%」，**没有写代码**。

可选候选：

| 代码 | 名称 | 口径 |
| --- | --- | --- |
| 000300 | 沪深300指数 | 价格 |
| H00300 | 沪深300全收益 | 全收益 |
| N00300 | 沪深300净收益 | 净收益 |

**系统不得自动选择任何一个。** 理由：

1. 合同没写 = 没有证据，不是「默认价格指数」；
2. 三种口径在长期存在显著差异（分红再投资效应）；
3. 选错会让基准收益系统性偏离，进而使超额收益全错。

## 六、分级结论

| 级别 | 指数 | 用途限制 |
| --- | --- | --- |
| **可正式基准计算** | **无** | — |
| 受限研究（价格序列 + 显式标注 unknown） | 000012 / 000016 / 000300 / 000905 / 000906 / 000922 / 000942 / 399997 / 930930 / H30184 | 仅可用于描述性分析，**不得**宣称是基准收益 |
| 必须阻断 | 全部 12 个 TR 候选 | 无官方映射、无准入、起始日未知 |
| 必须阻断 | 全部 5 个债券指数 | 无数据序列 |
| 必须阻断 | 全部 11 个现金/固定利率 | 无利率与计息规则 |

> **「可用于受限研究」不等于「可用于基准计算」。**
> 前者是「知道点位、但不知道自己拿的是哪种口径」，
> 后者要求口径明确。两者不可跨越。

