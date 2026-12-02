# 阶段3B-6.2.3.4.1.0 业绩比较基准条款提取报告

**输入 HEAD**：`01b20db276086c7ffae2023da3b6ae3cb601c8db`
**生成时间**：2026-12-02T17:58:35
**证据目录**：`reports/evidence/phase3B6_2_3_4_1_0/`

> 本轮只做证据提取与时间线重建，不开放任何门禁，不升级基准可用性。

---

## 1. 汇总

| 项目 | 值 |
| --- | ---: |
| 审计基金 | **15 / 15** |
| 完成审计（有归档文件） | 5 |
| 取得基准条款的基金 | **5** |
| 无归档文件的基金 | 10 |
| 扫描文档数 | 191 |
| 含条款文档数 | 167 |
| 基准版本总数 | **167** |
| current 版本 | 5 |
| historical 版本 | 156 |
| proposed（变更公告）版本 | 1 |
| **有明确生效日期的版本** | **0** |
| **权重完整的版本** | **162** |
| 含指数代码的版本 | 0 |
| 固定收益率加项版本 | 0 |
| 时间线完整 | 0 |
| 检出条款变化的基金 | 5 |

### 1.1 证据等级分布

| 等级 | 版本数 |
| --- | ---: |
| L1 | 123 |
| L2 | 44 |
| L3 | 0 |
| L4 | 0 |

### 1.2 验证状态分布

| 状态 | 版本数 |
| --- | ---: |
| `verified` | 1 |
| `partially_verified` | 166 |
| `unverified` | 0 |
| `conflicting` | 0 |

---

## 2. 逐只基金状态

| # | 代码 | 名称 | 审计状态 | 扫描 | 含条款 | 版本 | 有生效日 | 时间线完整 |
| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| 1 | `000051` | 华夏沪深300ETF联接 | `no_archived_documents` | 0 | 0 | 0 | 0 | ❌ |
| 2 | `110020` | 易方达沪深300ETF联接 | `audited` | 53 | 53 | 53 | 0 | ❌ |
| 3 | `161725` | 招商中证白酒指数(LOF) | `audited` | 30 | 19 | 19 | 0 | ❌ |
| 4 | `007300` | 国联安中证半导体ETF联接 | `no_archived_documents` | 0 | 0 | 0 | 0 | ❌ |
| 5 | `000478` | 建信中证500指数增强 | `no_archived_documents` | 0 | 0 | 0 | 0 | ❌ |
| 6 | `000961` | 天弘沪深300ETF联接 | `no_archived_documents` | 0 | 0 | 0 | 0 | ❌ |
| 7 | `050002` | 博时裕富沪深300指数 | `no_archived_documents` | 0 | 0 | 0 | 0 | ❌ |
| 8 | `001052` | 华夏中证500ETF联接 | `no_archived_documents` | 0 | 0 | 0 | 0 | ❌ |
| 9 | `001548` | 天弘上证50ETF联接 | `no_archived_documents` | 0 | 0 | 0 | 0 | ❌ |
| 10 | `110022` | 易方达消费行业股票 | `audited` | 61 | 57 | 57 | 0 | ❌ |
| 11 | `161005` | 富国天惠成长混合(LOF) | `audited` | 34 | 25 | 25 | 0 | ❌ |
| 12 | `001938` | 中欧时代先锋 | `no_archived_documents` | 0 | 0 | 0 | 0 | ❌ |
| 13 | `012346` | 易方达港股通成长混合 | `audited` | 13 | 13 | 13 | 0 | ❌ |
| 14 | `012344` | 嘉实领先优势混合 | `no_archived_documents` | 0 | 0 | 0 | 0 | ❌ |
| 15 | `519066` | 汇添富蓝筹稳健混合 | `no_archived_documents` | 0 | 0 | 0 | 0 | ❌ |

---

## 3. 基准版本明细

### 110020_v01（current）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金基金合同（L1，第 40 页）
- **原文**：`(六)业绩比较基准沪深 300 指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2026-11-30
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v02（current_supporting）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 57 页）
- **原文**：`（六）业绩比较基准沪深 300 指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2026-11-30
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v03（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金基金合同（L1，第 39 页）
- **原文**：`(六)业绩比较基准沪深 300 指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2025-03-19
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v04（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金基金合同（L1，第 39 页）
- **原文**：`(六)业绩比较基准沪深 300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2024-12-12
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v05（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金基金合同（L1，第 39 页）
- **原文**：`(六)业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2021-03-30
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v06（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金基金合同（L1，第 38 页）
- **原文**：`(六)业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2020-10-14
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v07（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金基金合同（L1，第 38 页）
- **原文**：`(六)业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2019-12-31
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v08（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金基金合同（L1，第 39 页）
- **原文**：`(六)业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2019-05-24
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v09（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金基金合同（L1，第 39 页）
- **原文**：`(六)业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2019-04-24
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v10（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金基金合同（L1，第 38 页）
- **原文**：`(六)业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2018-03-22
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v11（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金基金合同（L1，第 37 页）
- **原文**：`(六)业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2015-01-31
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v12（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金基金合同（L1，第 37 页）
- **原文**：`(五)业绩比较基准沪深 300 指数收益率 X95%+活期存款利率(税后)X5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2013-09-18
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准沪深300指数收益率X95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)X5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v13（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 54 页）
- **原文**：`（六）业绩比较基准沪深 300 指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2026-01-31
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v14（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 55 页）
- **原文**：`（六）业绩比较基准沪深 300 指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2025-03-21
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v15（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 55 页）
- **原文**：`（六）业绩比较基准沪深 300 指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2025-02-28
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v16（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 55 页）
- **原文**：`（六）业绩比较基准沪深 300 指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2024-12-12
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v17（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 52 页）
- **原文**：`（六）业绩比较基准沪深 300 指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2024-12-07
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v18（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 51 页）
- **原文**：`（六）业绩比较基准沪深 300 指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2024-03-30
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v19（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 50 页）
- **原文**：`（六）业绩比较基准沪深 300 指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2023-04-29
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v20（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 52 页）
- **原文**：`（六）业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2022-12-20
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v21（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 52 页）
- **原文**：`（六）业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2022-05-28
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v22（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 124 页）
- **原文**：`（六）业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2021-06-30
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v23（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 124 页）
- **原文**：`（六）业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2021-04-06
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v24（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 122 页）
- **原文**：`（六）业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2020-10-19
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v25（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书摘要（L1，第 87 页）
- **原文**：`九、基金的业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2020-07-31
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v26（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 122 页）
- **原文**：`（六）业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2020-07-31
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v27（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书摘要（L1，第 80 页）
- **原文**：`九、基金的业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2020-03-20
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v28（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 115 页）
- **原文**：`（六）业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2020-03-20
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v29（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书摘要（L1，第 80 页）
- **原文**：`九、基金的业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2020-01-18
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v30（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 116 页）
- **原文**：`（六）业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2020-01-18
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v31（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书摘要（L1，第 75 页）
- **原文**：`九、基金的业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2020-01-03
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v32（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 110 页）
- **原文**：`（六）业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2020-01-03
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v33（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书摘要（L1，第 74 页）
- **原文**：`九、基金的业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2019-04-30
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v34（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 111 页）
- **原文**：`（六）业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2019-04-30
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v35（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书摘要（L1，第 72 页）
- **原文**：`九、基金的业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2018-10-31
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v36（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 107 页）
- **原文**：`（六）业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2018-10-31
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v37（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书摘要（L1，第 70 页）
- **原文**：`九、基金的业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2018-04-28
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v38（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 105 页）
- **原文**：`（六）业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2018-04-28
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v39（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书摘要（L1，第 68 页）
- **原文**：`九、基金的业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2017-11-01
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v40（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 102 页）
- **原文**：`（六）业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2017-11-01
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v41（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书摘要（L1，第 67 页）
- **原文**：`九、基金的业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2017-04-29
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v42（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 99 页）
- **原文**：`（六）业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2017-04-29
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v43（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书摘要（L1，第 63 页）
- **原文**：`九、基金的业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2016-11-01
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v44（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 96 页）
- **原文**：`（六）业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2016-11-01
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v45（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书摘要（L1，第 58 页）
- **原文**：`九、基金的业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2016-04-28
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v46（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 90 页）
- **原文**：`（六）业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2016-04-28
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v47（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 95 页）
- **原文**：`（六）业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2015-04-17
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v48（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书摘要（L1，第 61 页）
- **原文**：`九、基金的业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2015-04-17
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v49（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 90 页）
- **原文**：`（六）业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2014-10-30
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v50（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书摘要（L1，第 57 页）
- **原文**：`九、基金的业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2014-10-30
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v51（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书（L1，第 85 页）
- **原文**：`（六）业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2014-04-29
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (六)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v52（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金更新的招募说明书摘要（L1，第 51 页）
- **原文**：`九、基金的业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2014-04-29
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110020_v53（historical）

- **基金**：`110020`
- **来源**：易方达沪深300交易型开放式指数发起式证券投资基金联接基金招募说明书（L1，第 78 页）
- **原文**：`（五）业绩比较基准沪深300指数收益率×95%+活期存款利率(税后)×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2013-09-18
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准沪深300指数收益率*95% | equity_index | 0.95 | null | unknown |
| 活期存款利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 161725_v01（current）

- **基金**：`161725`
- **来源**：招商中证白酒指数证券投资基金基金合同（2026年11月30日修订）（L2，第 52 页）
- **原文**：`中证白酒指数收益率×95％＋金融机构人民币活期存款基准利率（税后）×5%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 中证白酒指数收益率*95% | equity_index | 0.95 | null | unknown |
| 金融机构人民币活期存款基准利率(税后)*5% | cash_rate | 0.05 | null | unknown |

### 161725_v02（current_supporting）

- **基金**：`161725`
- **来源**：招商中证白酒指数证券投资基金更新的招募说明书（二零二六年第二号）（L2，第 43 页）
- **原文**：`中证白酒指数收益率×95％＋金融机构人民币活期存款基准利率（税后）×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 中证白酒指数收益率*95% | equity_index | 0.95 | null | unknown |
| 金融机构人民币活期存款基准利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 161725_v03（historical）

- **基金**：`161725`
- **来源**：招商中证白酒指数证券投资基金基金合同（2025年3月21日修订）（L2，第 52 页）
- **原文**：`中证白酒指数收益率×95％＋金融机构人民币活期存款基准利率（税后）×5%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 中证白酒指数收益率*95% | equity_index | 0.95 | null | unknown |
| 金融机构人民币活期存款基准利率(税后)*5% | cash_rate | 0.05 | null | unknown |

### 161725_v04（historical）

- **基金**：`161725`
- **来源**：招商中证白酒指数证券投资基金基金合同（2023年7月10日修订）（L2，第 52 页）
- **原文**：`中证白酒指数收益率×95％＋金融机构人民币活期存款基准利率（税后）×5%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 中证白酒指数收益率*95% | equity_index | 0.95 | null | unknown |
| 金融机构人民币活期存款基准利率(税后)*5% | cash_rate | 0.05 | null | unknown |

### 161725_v05（historical）

- **基金**：`161725`
- **来源**：基金合同（修订后）（L2，第 52 页）
- **原文**：`中证白酒指数收益率×95％＋金融机构人民币活期存款基准利率（税后）×5%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 中证白酒指数收益率*95% | equity_index | 0.95 | null | unknown |
| 金融机构人民币活期存款基准利率(税后)*5% | cash_rate | 0.05 | null | unknown |

### 161725_v06（historical）

- **基金**：`161725`
- **来源**：基金合同（修订后）（L2，第 50 页）
- **原文**：`中证白酒指数收益率×95％＋金融机构人民币活期存款基准利率（税后）×5%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 中证白酒指数收益率*95% | equity_index | 0.95 | null | unknown |
| 金融机构人民币活期存款基准利率(税后)*5% | cash_rate | 0.05 | null | unknown |

### 161725_v07（historical）

- **基金**：`161725`
- **来源**：基金合同（修订后）（L2，第 50 页）
- **原文**：`中证白酒指数收益率×95％＋金融机构人民币活期存款基准利率（税后）×5%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 中证白酒指数收益率*95% | equity_index | 0.95 | null | unknown |
| 金融机构人民币活期存款基准利率(税后)*5% | cash_rate | 0.05 | null | unknown |

### 161725_v08（historical）

- **基金**：`161725`
- **来源**：招商中证白酒指数证券投资基金更新的招募说明书（二零二六年第一号）（L2，第 42 页）
- **原文**：`中证白酒指数收益率×95％＋金融机构人民币活期存款基准利率（税后）×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 中证白酒指数收益率*95% | equity_index | 0.95 | null | unknown |
| 金融机构人民币活期存款基准利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 161725_v09（historical）

- **基金**：`161725`
- **来源**：招商中证白酒指数证券投资基金更新的招募说明书（二零二五年第二号）（L2，第 43 页）
- **原文**：`中证白酒指数收益率×95％＋金融机构人民币活期存款基准利率（税后）×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 中证白酒指数收益率*95% | equity_index | 0.95 | null | unknown |
| 金融机构人民币活期存款基准利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 161725_v10（historical）

- **基金**：`161725`
- **来源**：招商中证白酒指数证券投资基金更新的招募说明书（二零二五年第一号）（L2，第 44 页）
- **原文**：`中证白酒指数收益率×95％＋金融机构人民币活期存款基准利率（税后）×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 中证白酒指数收益率*95% | equity_index | 0.95 | null | unknown |
| 金融机构人民币活期存款基准利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 161725_v11（historical）

- **基金**：`161725`
- **来源**：招商中证白酒指数证券投资基金更新的招募说明书（二零二四年第一号）（L2，第 44 页）
- **原文**：`中证白酒指数收益率×95％＋金融机构人民币活期存款基准利率（税后）×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 中证白酒指数收益率*95% | equity_index | 0.95 | null | unknown |
| 金融机构人民币活期存款基准利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 161725_v12（historical）

- **基金**：`161725`
- **来源**：招商中证白酒指数证券投资基金更新的招募说明书（二零二三年第二号）（L2，第 80 页）
- **原文**：`中证白酒指数收益率×95％＋金融机构人民币活期存款基准利率（税后）×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 中证白酒指数收益率*95% | equity_index | 0.95 | null | unknown |
| 金融机构人民币活期存款基准利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 161725_v13（historical）

- **基金**：`161725`
- **来源**：招商中证白酒指数证券投资基金更新的招募说明书（二零二三年第一号）（L2，第 80 页）
- **原文**：`中证白酒指数收益率×95％＋金融机构人民币活期存款基准利率（税后）×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 中证白酒指数收益率*95% | equity_index | 0.95 | null | unknown |
| 金融机构人民币活期存款基准利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 161725_v14（historical）

- **基金**：`161725`
- **来源**：招商中证白酒指数证券投资基金更新的招募说明书（二零二二年第一号）（L2，第 79 页）
- **原文**：`中证白酒指数收益率×95％＋金融机构人民币活期存款基准利率（税后）×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 中证白酒指数收益率*95% | equity_index | 0.95 | null | unknown |
| 金融机构人民币活期存款基准利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 161725_v15（historical）

- **基金**：`161725`
- **来源**：更新招募说明书（L2，第 66 页）
- **原文**：`中证白酒指数收益率×95％＋金融机构人民币活期存款基准利率（税后）×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 中证白酒指数收益率*95% | equity_index | 0.95 | null | unknown |
| 金融机构人民币活期存款基准利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 161725_v16（historical）

- **基金**：`161725`
- **来源**：更新招募说明书（L2，第 60 页）
- **原文**：`中证白酒指数收益率×95％＋金融机构人民币活期存款基准利率（税后）×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 中证白酒指数收益率*95% | equity_index | 0.95 | null | unknown |
| 金融机构人民币活期存款基准利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 161725_v17（historical）

- **基金**：`161725`
- **来源**：更新招募说明书（L2，第 57 页）
- **原文**：`中证白酒指数收益率×95％＋金融机构人民币活期存款基准利率（税后）×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 中证白酒指数收益率*95% | equity_index | 0.95 | null | unknown |
| 金融机构人民币活期存款基准利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 161725_v18（historical）

- **基金**：`161725`
- **来源**：更新招募说明书（L2，第 57 页）
- **原文**：`中证白酒指数收益率×95％＋金融机构人民币活期存款基准利率（税后）×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 中证白酒指数收益率*95% | equity_index | 0.95 | null | unknown |
| 金融机构人民币活期存款基准利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 161725_v19（historical）

- **基金**：`161725`
- **来源**：更新招募说明书（L2，第 57 页）
- **原文**：`中证白酒指数收益率×95％＋金融机构人民币活期存款基准利率（税后）×5%。`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 中证白酒指数收益率*95% | equity_index | 0.95 | null | unknown |
| 金融机构人民币活期存款基准利率(税后)*5%。 | cash_rate | 0.05 | null | unknown |

### 110022_v01（current）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金基金合同（L1，第 48 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2026-11-30
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v02（current_supporting）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 51 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2026-11-30
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v03（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金基金合同（L1，第 46 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2023-07-08
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v04（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金基金合同（L1，第 45 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2020-10-15
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v05（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金基金合同（L1，第 45 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2020-07-11
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v06（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金基金合同（L1，第 46 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2019-12-31
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v07（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金基金合同（L1，第 45 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2018-03-22
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v08（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金基金合同（L1，第 45 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2010-07-20
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v09（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 49 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2026-01-31
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v10（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 48 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2025-04-16
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v11（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 50 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2025-02-28
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v12（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 48 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2024-03-30
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v13（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 49 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2023-07-11
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v14（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 49 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2023-04-29
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v15（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 49 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2022-05-31
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v16（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 124 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2021-07-01
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v17（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 113 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2021-01-20
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v18（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 117 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2020-10-20
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v19（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书摘要（L1，第 81 页）
- **原文**：`九、基金的业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2020-07-30
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v20（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 116 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2020-07-30
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v21（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书摘要（L1，第 81 页）
- **原文**：`九、基金的业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2020-07-15
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v22（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 114 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2020-07-15
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v23（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书摘要（L1，第 80 页）
- **原文**：`九、基金的业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2020-01-03
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v24（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 113 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2020-01-03
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v25（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书摘要（L1，第 79 页）
- **原文**：`九、基金的业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2019-09-24
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v26（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 113 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2019-09-24
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v27（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书摘要（L1，第 78 页）
- **原文**：`九、基金的业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2019-04-05
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v28（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 112 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2019-04-05
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v29（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书摘要（L1，第 75 页）
- **原文**：`九、基金的业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2018-09-22
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v30（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 109 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2018-09-22
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v31（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书摘要（L1，第 72 页）
- **原文**：`九、基金的业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2018-03-27
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v32（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 104 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2018-03-27
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v33（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书摘要（L1，第 70 页）
- **原文**：`九、基金的业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2017-09-29
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v34（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 102 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2017-09-29
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v35（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书摘要（L1，第 67 页）
- **原文**：`九、基金的业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2017-04-06
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v36（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 98 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2017-04-06
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v37（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书摘要（L1，第 64 页）
- **原文**：`九、基金的业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2016-09-28
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v38（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 96 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2016-09-28
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v39（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书摘要（L1，第 59 页）
- **原文**：`九、基金的业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2016-04-01
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v40（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 90 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2016-04-01
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v41（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 105 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2015-09-29
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v42（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书摘要（L1，第 64 页）
- **原文**：`九、基金的业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2015-09-29
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v43（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书摘要（L1，第 60 页）
- **原文**：`九、基金的业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2015-04-03
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v44（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 101 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2015-04-03
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v45（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 97 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2014-09-29
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v46（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书摘要（L1，第 57 页）
- **原文**：`九、基金的业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2014-09-29
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v47（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 89 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2014-04-02
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v48（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书摘要（L1，第 49 页）
- **原文**：`九、基金的业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2014-04-02
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v49（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 85 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2013-09-30
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v50（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 78 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2013-03-29
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v51（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 78 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2012-09-18
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v52（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书摘要（L1，第 41 页）
- **原文**：`九、基金的业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2012-09-18
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v53（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 76 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2012-03-29
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v54（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 74 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2011-09-19
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v55（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书摘要（L1，第 39 页）
- **原文**：`九、基金的业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2011-09-19
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 九,基金的业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v56（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金更新的招募说明书（L1，第 71 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2011-06-02
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 110022_v57（historical）

- **基金**：`110022`
- **来源**：易方达消费行业股票型证券投资基金招募说明书（L1，第 44 页）
- **原文**：`（五）业绩比较基准中证内地消费主题指数收益率×85%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 2｜资产权重合计 1.0
- **document_publish_date**：2010-07-20
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (五)业绩比较基准中证内地消费主题指数收益率*85% | equity_index | 0.85 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 161005_v01（current）

- **基金**：`161005`
- **来源**：富国天惠精选成长混合型证券投资基金（LOF）基金合同（L2，第 55 页）
- **原文**：`沪深300 指数收益率*90%+中债-国债总全价（1-3 年）指数收益率*5%+同业存款利率*5%`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 沪深300指数收益率*90% | equity_index | 0.9 | null | unknown |
| 中债-国债总全价(1-3年)指数收益率*5% | bond_index | 0.05 | null | bond_full_price |
| 同业存款利率*5% | cash_rate | 0.05 | null | unknown |

### 161005_v02（current_supporting）

- **基金**：`161005`
- **来源**：富国天惠精选成长混合型证券投资基金（LOF）招募说明书（更新）(2026年第2号)（L2，第 104 页）
- **原文**：`沪深300 指数收益率*90%+中债-国债总全价（1-3 年）指数收益率*5%+同业存款利率*5%`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 沪深300指数收益率*90% | equity_index | 0.9 | null | unknown |
| 中债-国债总全价(1-3年)指数收益率*5% | bond_index | 0.05 | null | bond_full_price |
| 同业存款利率*5% | cash_rate | 0.05 | null | unknown |

### 161005_v03（historical）

- **基金**：`161005`
- **来源**：富国天惠精选成长混合型证券投资基金（LOF）基金合同（L2，第 54 页）
- **原文**：`沪深300 指数收益率*90%+中债-国债总全价（1-3 年）指数收益率*5%+同业存款利率*5%`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 沪深300指数收益率*90% | equity_index | 0.9 | null | unknown |
| 中债-国债总全价(1-3年)指数收益率*5% | bond_index | 0.05 | null | bond_full_price |
| 同业存款利率*5% | cash_rate | 0.05 | null | unknown |

### 161005_v04（historical）

- **基金**：`161005`
- **来源**：富国天惠精选成长混合型证券投资基金（LOF）基金合同（L2，第 54 页）
- **原文**：`沪深 300 指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5%。`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 沪深300指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中债综合全价指数收益率*25% | bond_index | 0.25 | null | bond_full_price |
| 同业存款利率*5%。 | cash_rate | 0.05 | null | unknown |

### 161005_v05（historical）

- **基金**：`161005`
- **来源**：富国天惠精选成长混合型证券投资基金（LOF）基金合同（L2，第 54 页）
- **原文**：`沪深 300 指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5%。`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 沪深300指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中债综合全价指数收益率*25% | bond_index | 0.25 | null | bond_full_price |
| 同业存款利率*5%。 | cash_rate | 0.05 | null | unknown |

### 161005_v06（historical）

- **基金**：`161005`
- **来源**：富国天惠精选成长混合型证券投资基金（LOF）招募说明书（更新）(2026年第1号)（L2，第 104 页）
- **原文**：`沪深300 指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5%。`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 沪深300指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中债综合全价指数收益率*25% | bond_index | 0.25 | null | bond_full_price |
| 同业存款利率*5%。 | cash_rate | 0.05 | null | unknown |

### 161005_v07（historical）

- **基金**：`161005`
- **来源**：富国天惠精选成长混合型证券投资基金（LOF）招募说明书（更新）(2025年第1号)（L2，第 107 页）
- **原文**：`沪深 300指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5%。`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 沪深300指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中债综合全价指数收益率*25% | bond_index | 0.25 | null | bond_full_price |
| 同业存款利率*5%。 | cash_rate | 0.05 | null | unknown |

### 161005_v08（historical）

- **基金**：`161005`
- **来源**：富国天惠精选成长混合型证券投资基金（LOF）招募说明书（更新）(2024年第2号)（L2，第 107 页）
- **原文**：`沪深 300指数收益率×70%+中债综合全价指数收`
- **公式类型**：`unknown`｜成分数 2｜资产权重合计 0.7
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；部分成分权重缺失；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 沪深300指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中债综合全价指数收 | bond_index | null | null | bond_full_price |

### 161005_v09（historical）

- **基金**：`161005`
- **来源**：富国天惠精选成长混合型证券投资基金（LOF）招募说明书（更新）(2024年第1号)（L2，第 103 页）
- **原文**：`沪深 300指数收益率×70%+中债综合全价指数收`
- **公式类型**：`unknown`｜成分数 2｜资产权重合计 0.7
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；部分成分权重缺失；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 沪深300指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中债综合全价指数收 | bond_index | null | null | bond_full_price |

### 161005_v10（historical）

- **基金**：`161005`
- **来源**：富国天惠精选成长混合型证券投资基金（LOF）招募说明书（更新）(2023年第2号)（L2，第 104 页）
- **原文**：`沪深300 指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5%。`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 沪深300指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中债综合全价指数收益率*25% | bond_index | 0.25 | null | bond_full_price |
| 同业存款利率*5%。 | cash_rate | 0.05 | null | unknown |

### 161005_v11（historical）

- **基金**：`161005`
- **来源**：富国天惠精选成长混合型证券投资基金（LOF）招募说明书（更新）(2023年第1号)（L2，第 105 页）
- **原文**：`沪深300 指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5%。`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 沪深300指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中债综合全价指数收益率*25% | bond_index | 0.25 | null | bond_full_price |
| 同业存款利率*5%。 | cash_rate | 0.05 | null | unknown |

### 161005_v12（historical）

- **基金**：`161005`
- **来源**：富国天惠精选成长混合型证券投资基金（LOF）招募说明书（更新）(2022年第1号)（L2，第 104 页）
- **原文**：`沪深 300 指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5%。`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 沪深300指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中债综合全价指数收益率*25% | bond_index | 0.25 | null | bond_full_price |
| 同业存款利率*5%。 | cash_rate | 0.05 | null | unknown |

### 161005_v13（historical）

- **基金**：`161005`
- **来源**：更新招募说明书（L2，第 102 页）
- **原文**：`沪深300指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5%。`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 沪深300指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中债综合全价指数收益率*25% | bond_index | 0.25 | null | bond_full_price |
| 同业存款利率*5%。 | cash_rate | 0.05 | null | unknown |

### 161005_v14（historical）

- **基金**：`161005`
- **来源**：更新招募说明书（L2，第 92 页）
- **原文**：`沪深300 指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5%。`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 沪深300指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中债综合全价指数收益率*25% | bond_index | 0.25 | null | bond_full_price |
| 同业存款利率*5%。 | cash_rate | 0.05 | null | unknown |

### 161005_v15（historical）

- **基金**：`161005`
- **来源**：更新招募说明书摘要（L2，第 53 页）
- **原文**：`沪深300指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5%。`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 沪深300指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中债综合全价指数收益率*25% | bond_index | 0.25 | null | bond_full_price |
| 同业存款利率*5%。 | cash_rate | 0.05 | null | unknown |

### 161005_v16（historical）

- **基金**：`161005`
- **来源**：更新招募说明书（L2，第 91 页）
- **原文**：`沪深300指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5%。`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 沪深300指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中债综合全价指数收益率*25% | bond_index | 0.25 | null | bond_full_price |
| 同业存款利率*5%。 | cash_rate | 0.05 | null | unknown |

### 161005_v17（historical）

- **基金**：`161005`
- **来源**：更新招募说明书摘要（L2，第 52 页）
- **原文**：`沪深300指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5%。`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 沪深300指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中债综合全价指数收益率*25% | bond_index | 0.25 | null | bond_full_price |
| 同业存款利率*5%。 | cash_rate | 0.05 | null | unknown |

### 161005_v18（historical）

- **基金**：`161005`
- **来源**：更新招募说明书（L2，第 90 页）
- **原文**：`沪深300指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5%。`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 沪深300指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中债综合全价指数收益率*25% | bond_index | 0.25 | null | bond_full_price |
| 同业存款利率*5%。 | cash_rate | 0.05 | null | unknown |

### 161005_v19（historical）

- **基金**：`161005`
- **来源**：更新招募说明书摘要（2019年第1号）（L2，第 52 页）
- **原文**：`沪深300指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5%。`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 沪深300指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中债综合全价指数收益率*25% | bond_index | 0.25 | null | bond_full_price |
| 同业存款利率*5%。 | cash_rate | 0.05 | null | unknown |

### 161005_v20（historical）

- **基金**：`161005`
- **来源**：更新招募说明书（2019年第1号）（L2，第 90 页）
- **原文**：`沪深300指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5%。`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 沪深300指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中债综合全价指数收益率*25% | bond_index | 0.25 | null | bond_full_price |
| 同业存款利率*5%。 | cash_rate | 0.05 | null | unknown |

### 161005_v21（historical）

- **基金**：`161005`
- **来源**：更新招募说明书摘要（2018年第2号）（L2，第 50 页）
- **原文**：`沪深 300指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5%。`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 沪深300指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中债综合全价指数收益率*25% | bond_index | 0.25 | null | bond_full_price |
| 同业存款利率*5%。 | cash_rate | 0.05 | null | unknown |

### 161005_v22（historical）

- **基金**：`161005`
- **来源**：更新招募说明书（2018年第2号）（L2，第 88 页）
- **原文**：`沪深 300指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5%。`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 沪深300指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中债综合全价指数收益率*25% | bond_index | 0.25 | null | bond_full_price |
| 同业存款利率*5%。 | cash_rate | 0.05 | null | unknown |

### 161005_v23（historical）

- **基金**：`161005`
- **来源**：更新招募说明书摘要（2018年第1号）（L2，第 48 页）
- **原文**：`沪深300指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5%。`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 沪深300指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中债综合全价指数收益率*25% | bond_index | 0.25 | null | bond_full_price |
| 同业存款利率*5%。 | cash_rate | 0.05 | null | unknown |

### 161005_v24（historical）

- **基金**：`161005`
- **来源**：更新招募说明书（2018年第1号）（L2，第 88 页）
- **原文**：`沪深300指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5%。`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：None
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 沪深300指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中债综合全价指数收益率*25% | bond_index | 0.25 | null | bond_full_price |
| 同业存款利率*5%。 | cash_rate | 0.05 | null | unknown |

### 161005_v25（proposed）

- **基金**：`161005`
- **来源**：富国基金管理有限公司关于旗下部分基金调整业绩比较基准并修订基金合同等法律文件的公告（L2，第 16 页）
- **原文**：`15、富国天惠精选成长混合型证券投资基金（LOF） （1）调整业绩比较基准的要素权重：根据过往仓位情况，将基准中的股 票资产的基准要素权重从 70%提高到 90%，将基准中的债券资产的基准要素 权重从25%降低到5%。 （2）更换业绩比较基准要素：在基准指数的选取方面，债券部分的指数 由中债综合全价指数调整为中债-国债总全价（1-3 年）指数。 在债券指数的选取方面，根据过往债券配置情况，与原指数相比，中债- 国债总全价（1-3年）指数与基金实际运作的久期更为贴合。 基于以上情况，该产品的业绩比较基准的调整主要由于现有业绩比较基准 16`
- **公式类型**：`unknown`｜成分数 未拆分｜资产权重合计 unknown
- **document_publish_date**：None
- **announcement_date**：2026-10-31
- **effective_date_from**：`unknown`
- **验证状态**：`verified`
- **缺失证据**：变更加权与指数更换已由公告正文明确写出（70%→90%、25%→5%、中债综合全价→中债-国债总全价1-3年）；公告未写出本次变更的生效日期，effective_date 保持 unknown

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |

### 012346_v01（current）

- **基金**：`012346`
- **来源**：易方达港股通成长混合型证券投资基金基金合同（L1，第 54 页）
- **原文**：`中证港股通综合指数（人民币）收益率×75%+中证500 指数收益率×10%+中债-总全价（总值）指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：2026-08-21
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 中证港股通综合指数(人民币)收益率*75% | equity_index | 0.75 | null | unknown |
| 中证500指数收益率*10% | equity_index | 0.1 | null | unknown |
| 中债-总全价(总值)指数收益率*15% | bond_index | 0.15 | null | bond_full_price |

### 012346_v02（current_supporting）

- **基金**：`012346`
- **来源**：易方达港股通成长混合型证券投资基金更新的招募说明书（L1，第 52 页）
- **原文**：`中证港股通综合指数（人民币）收益率×75%+中证 500指数收益率×10%+中债-总全价（总值）指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：2026-09-28
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 中证港股通综合指数(人民币)收益率*75% | equity_index | 0.75 | null | unknown |
| 中证500指数收益率*10% | equity_index | 0.1 | null | unknown |
| 中债-总全价(总值)指数收益率*15% | bond_index | 0.15 | null | bond_full_price |

### 012346_v03（historical）

- **基金**：`012346`
- **来源**：易方达港股通成长混合型证券投资基金基金合同（L1，第 54 页）
- **原文**：`五、业绩比较基准中证港股通综合指数收益率×70%+中证500指数收益率×15%+中债总指数`
- **公式类型**：`unknown`｜成分数 3｜资产权重合计 0.85
- **document_publish_date**：2023-07-08
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；部分成分权重缺失；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 五,业绩比较基准中证港股通综合指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中证500指数收益率*15% | equity_index | 0.15 | null | unknown |
| 中债总指数 | bond_index | null | null | unknown |

### 012346_v04（historical）

- **基金**：`012346`
- **来源**：易方达港股通成长混合型证券投资基金基金合同（L1，第 54 页）
- **原文**：`五、业绩比较基准中证港股通综合指数收益率×70%+中证500指数收益率×15%+中债总指数`
- **公式类型**：`unknown`｜成分数 3｜资产权重合计 0.85
- **document_publish_date**：2021-07-22
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；部分成分权重缺失；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 五,业绩比较基准中证港股通综合指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中证500指数收益率*15% | equity_index | 0.15 | null | unknown |
| 中债总指数 | bond_index | null | null | unknown |

### 012346_v05（historical）

- **基金**：`012346`
- **来源**：易方达港股通成长混合型证券投资基金更新的招募说明书（L1，第 52 页）
- **原文**：`中证港股通综合指数（人民币）收益率×75%+中证 500指数收益率×10%+中债-总全价（总值）指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：2026-09-21
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 中证港股通综合指数(人民币)收益率*75% | equity_index | 0.75 | null | unknown |
| 中证500指数收益率*10% | equity_index | 0.1 | null | unknown |
| 中债-总全价(总值)指数收益率*15% | bond_index | 0.15 | null | bond_full_price |

### 012346_v06（historical）

- **基金**：`012346`
- **来源**：易方达港股通成长混合型证券投资基金更新的招募说明书（L1，第 52 页）
- **原文**：`（四）业绩比较基准中证港股通综合指数收益率×70%+中证 500 指数收益率×15%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：2026-02-28
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (四)业绩比较基准中证港股通综合指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中证500指数收益率*15% | equity_index | 0.15 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 012346_v07（historical）

- **基金**：`012346`
- **来源**：易方达港股通成长混合型证券投资基金更新的招募说明书（L1，第 52 页）
- **原文**：`（四）业绩比较基准中证港股通综合指数收益率×70%+中证 500 指数收益率×15%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：2025-04-07
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (四)业绩比较基准中证港股通综合指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中证500指数收益率*15% | equity_index | 0.15 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 012346_v08（historical）

- **基金**：`012346`
- **来源**：易方达港股通成长混合型证券投资基金更新的招募说明书（L1，第 53 页）
- **原文**：`（四）业绩比较基准中证港股通综合指数收益率×70%+中证 500 指数收益率×15%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：2024-12-07
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (四)业绩比较基准中证港股通综合指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中证500指数收益率*15% | equity_index | 0.15 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 012346_v09（historical）

- **基金**：`012346`
- **来源**：易方达港股通成长混合型证券投资基金更新的招募说明书（L1，第 53 页）
- **原文**：`（四）业绩比较基准中证港股通综合指数收益率×70%+中证 500 指数收益率×15%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：2024-04-30
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (四)业绩比较基准中证港股通综合指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中证500指数收益率*15% | equity_index | 0.15 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 012346_v10（historical）

- **基金**：`012346`
- **来源**：易方达港股通成长混合型证券投资基金更新的招募说明书（L1，第 53 页）
- **原文**：`（四）业绩比较基准中证港股通综合指数收益率×70%+中证 500 指数收益率×15%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：2023-07-11
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (四)业绩比较基准中证港股通综合指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中证500指数收益率*15% | equity_index | 0.15 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 012346_v11（historical）

- **基金**：`012346`
- **来源**：易方达港股通成长混合型证券投资基金更新的招募说明书（L1，第 53 页）
- **原文**：`（四）业绩比较基准中证港股通综合指数收益率×70%+中证 500 指数收益率×15%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：2023-05-31
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (四)业绩比较基准中证港股通综合指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中证500指数收益率*15% | equity_index | 0.15 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 012346_v12（historical）

- **基金**：`012346`
- **来源**：易方达港股通成长混合型证券投资基金更新的招募说明书（L1，第 53 页）
- **原文**：`（四）业绩比较基准中证港股通综合指数收益率×70%+中证500指数收益率×15%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：2022-06-29
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (四)业绩比较基准中证港股通综合指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中证500指数收益率*15% | equity_index | 0.15 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

### 012346_v13（historical）

- **基金**：`012346`
- **来源**：易方达港股通成长混合型证券投资基金招募说明书（L1，第 51 页）
- **原文**：`（四）业绩比较基准中证港股通综合指数收益率×70%+中证500指数收益率×15%+中债总指数收益率×15%`
- **公式类型**：`weighted_sum`｜成分数 3｜资产权重合计 1.0
- **document_publish_date**：2021-07-22
- **announcement_date**：None
- **effective_date_from**：`unknown`
- **验证状态**：`partially_verified`
- **缺失证据**：effective_date_from：文件未明确写出生效日期；指数代码未在条款原文中出现，未推断

| 成分原文 | 类型 | 权重 | 代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| (四)业绩比较基准中证港股通综合指数收益率*70% | equity_index | 0.7 | null | unknown |
| 中证500指数收益率*15% | equity_index | 0.15 | null | unknown |
| 中债总指数收益率*15% | bond_index | 0.15 | null | unknown |

---

## 4. 无法提取的基金

| 代码 | 名称 | 状态 | 原因 |
| --- | --- | --- | --- |
| `000051` | 华夏沪深300ETF联接 | `no_archived_documents` | 该基金在上一阶段未取得任何官方归档文件；巨潮基金频道仅收录场内品种，管理人官网无可编程接口。检索失败不等于官方不存在 |
| `007300` | 国联安中证半导体ETF联接 | `no_archived_documents` | 该基金在上一阶段未取得任何官方归档文件；巨潮基金频道仅收录场内品种，管理人官网无可编程接口。检索失败不等于官方不存在 |
| `000478` | 建信中证500指数增强 | `no_archived_documents` | 该基金在上一阶段未取得任何官方归档文件；巨潮基金频道仅收录场内品种，管理人官网无可编程接口。检索失败不等于官方不存在 |
| `000961` | 天弘沪深300ETF联接 | `no_archived_documents` | 该基金在上一阶段未取得任何官方归档文件；巨潮基金频道仅收录场内品种，管理人官网无可编程接口。检索失败不等于官方不存在 |
| `050002` | 博时裕富沪深300指数 | `no_archived_documents` | 该基金在上一阶段未取得任何官方归档文件；巨潮基金频道仅收录场内品种，管理人官网无可编程接口。检索失败不等于官方不存在 |
| `001052` | 华夏中证500ETF联接 | `no_archived_documents` | 该基金在上一阶段未取得任何官方归档文件；巨潮基金频道仅收录场内品种，管理人官网无可编程接口。检索失败不等于官方不存在 |
| `001548` | 天弘上证50ETF联接 | `no_archived_documents` | 该基金在上一阶段未取得任何官方归档文件；巨潮基金频道仅收录场内品种，管理人官网无可编程接口。检索失败不等于官方不存在 |
| `001938` | 中欧时代先锋 | `no_archived_documents` | 该基金在上一阶段未取得任何官方归档文件；巨潮基金频道仅收录场内品种，管理人官网无可编程接口。检索失败不等于官方不存在 |
| `012344` | 嘉实领先优势混合 | `no_archived_documents` | 该基金在上一阶段未取得任何官方归档文件；巨潮基金频道仅收录场内品种，管理人官网无可编程接口。检索失败不等于官方不存在 |
| `519066` | 汇添富蓝筹稳健混合 | `no_archived_documents` | 该基金在上一阶段未取得任何官方归档文件；巨潮基金频道仅收录场内品种，管理人官网无可编程接口。检索失败不等于官方不存在 |

> **检索失败不等于官方不存在。**
> 巨潮资讯基金频道仅收录 LOF/封闭式/ETF 等场内品种，
> 场外开放式基金未在该频道收录；管理人官网可访问但未提供可编程检索接口。

---

## 5. 门禁

| 门禁 | 值 |
| --- | --- |
| `ready_for_research_analysis` | **true** |
| `ready_for_backtest` | **false** |
| `ready_for_formal_ranking` | **false** |
| `ready_for_3b6_2_3_1_series_build` | **false** |
| `benchmark_fully_reproducible` | **false** |

