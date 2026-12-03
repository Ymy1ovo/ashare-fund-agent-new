# 阶段3B-6.2.3.4.2.0.1 基准条款拆分与证据元数据修正报告

**输入 HEAD**：`fd8b246b88ed3eae3480ff8112faf6d41ceb72e5`
**生成时间**：2026-12-03T14:54:52
> 本阶段为验收修复：修正成分拆分、历史版本识别、文件分类、
> 日期语义、页码真实性与统计口径。未重抓原始文件，未改数据库。

---

## 1. 统计总览（全部由明细动态复算）

| 项目 | 值 |
| --- | ---: |
| 处理基金 | **10** |
| 取得文件 | **3** |
| 未取得文件 | **7** |
| 可追溯条款 | **3** |
| 仅官网页面 | **1** |
| 归档文件 | **12** |
| 基金合同 | **2** |
| 现行招募书 | **2** |
| 历史招募书 | **5** |
| 托管协议 | **0** |
| 基准变更公告 | **2** |
| 一般修订公告 | **1** |
| 条款记录 | **10** |
| 规范化版本 | **3** |
| 变更事件 | **2** |
| 已验证事件 | **2** |
| 有生效日文件 | **2** |
| 页码已验证条款 | **4** |
| 页码未核实条款 | **6** |
| 官方证据覆盖率 | **30%** |

---

## 2. 050002 成分拆分修复

修复前：整段被归为单个 `cash_rate`，weight=0.95（错误）。

修复后（6 份文件全部一致）：

| 成分 | 类型 | 权重 | 指数代码 | 收益口径 |
| --- | --- | ---: | --- | --- |
| 95%的沪深300指数 | `equity_index` | **0.95** | null | unknown |
| 5%的银行同业存款利率 | `cash_rate` | **0.05** | null | unknown |

权重合计：**1.0**｜公式类型：`weighted_sum`｜成分数：2

| 文件 | 成分数 | 权重和 | SHA256（前16） |
| --- | ---: | ---: | --- |
| 050002_current_contract_01.docx | 2 | 1.0 | `a3ebe6f6f0199156` |
| 050002_current_prospectus_01.docx | 2 | 1.0 | `5556b276560207e3` |
| 050002_current_prospectus_02.docx | 2 | 1.0 | `1a8e0d4e599a617a` |
| 050002_current_prospectus_03.docx | 2 | 1.0 | `47995cfa6541cfbe` |
| 050002_current_prospectus_04.docx | 2 | 1.0 | `be4586aaccb2cb26` |
| 050002_current_prospectus_05.docx | 2 | 1.0 | `d24c189739ed4d9d` |

---

## 3. 519066 历史基准变化

**两个独立规范化版本**（未归并）：

| 版本 | 状态 | 公式 | 权重和 | 支持文件 |
| --- | --- | --- | ---: | ---: |
| `519066_cv01` | `current` | 业绩比较基准 本基金业绩比较基准：中证 800 指数收益率*70%+上证国债指数收益率 *25%+活期存款基准利 | 1.0 | 2 |
| `519066_cv02` | `historical` | 业绩比较基准 本基金业绩比较基准为：沪深 300 指数收益率×60%+上证国债指数收益率 ×40%。 66 | 1.0 | 1 |

`semantic_change_detected` = **true**（同基金存在两个语义不同版本）

---

## 4. 变更事件

| 事件 | 基金 | 状态 | 公告页 | 要素变化 | 生效日期 |
| --- | --- | --- | ---: | --- | --- |
| `001938_ce01` | `001938` | `verified` | 12 | 中证500指数→中证800指数 | 2026-11-30 |
| `519066_ce01` | `519066` | `verified` | 8 | 沪深300指数→中证800指数 | 2026-07-27 |

> `verified` 要求同时满足：①同基金存在两个语义不同版本 ②公告明确记载
> 本基金变更事实 ③公告写出明确生效日期。三者缺一不得升级。

---

## 5. 文件分类修正

| 文件 | 原分类 | 修正后 | 依据 |
| --- | --- | --- | --- |
| 001938_benchmark_change_notice_01.pdf | `benchmark_change_notice` | `benchmark_change_notice` | 原文标题为业绩比较基准调整公告 |
| 519066_current_contract_02.pdf | `current_contract` | `benchmark_change_notice` | 原文标题为业绩比较基准调整公告 |

---

## 6. 日期语义修正

| 文件 | 文件发布日期 | 公告披露日 | 生效日期 | 生效日原文 |
| --- | --- | --- | --- | --- |
| 001938_benchmark_change_notice_01.pdf | null | 2026-10-30 | **2026-11-30** | 决定自 2026 年11 月 30 日起调整旗下部分基金的业绩比较基准 |
| 519066_current_contract_02.pdf | null | 2026-06-26 | **2026-07-27** | 决定自 2026年7月27日起调整旗下部分基金的业绩比较基准 |

> 公告正文未写明公告自身发布日期，故 `document_publish_date` 置 null；
> 2026-10-30 为官网列表披露日期，记入 `announcement_date`。

---

## 7. 页码真实性

| 文件 | 类型 | 页码 | 定位状态 | 说明 |
| --- | --- | ---: | --- | --- |
| 050002_current_contract_01.docx | current_contract | null | `unavailable` | 环境无 DOCX->PDF 渲染工具（无 LibreOffice / docx2pdf  |
| 050002_current_prospectus_01.docx | current_prospectus | null | `unavailable` | 环境无 DOCX->PDF 渲染工具（无 LibreOffice / docx2pdf  |
| 050002_current_prospectus_02.docx | historical_prospectus | null | `unavailable` | 环境无 DOCX->PDF 渲染工具（无 LibreOffice / docx2pdf  |
| 050002_current_prospectus_03.docx | historical_prospectus | null | `unavailable` | 环境无 DOCX->PDF 渲染工具（无 LibreOffice / docx2pdf  |
| 050002_current_prospectus_04.docx | historical_prospectus | null | `unavailable` | 环境无 DOCX->PDF 渲染工具（无 LibreOffice / docx2pdf  |
| 050002_current_prospectus_05.docx | historical_prospectus | null | `unavailable` | 环境无 DOCX->PDF 渲染工具（无 LibreOffice / docx2pdf  |
| 519066_current_contract_01.pdf | current_contract | 62 | `verified` | 页内文本已核验 |
| 519066_current_prospectus_01.pdf | current_prospectus | 67 | `verified` | 页内文本已核验 |
| 519066_current_prospectus_02.pdf | historical_prospectus | 67 | `verified` | 页内文本已核验 |
| 001938_benchmark_change_notice_01.pd | benchmark_change_notice | 12 | `verified` | 页内文本已核验 |

> **DOCX 不再默认第 1 页**：环境无 DOCX→PDF 渲染工具，
> 6 份 DOCX 页码一律 null，改记段落序号与文本偏移，标注页码未核实。

---

## 8. 门禁

| 门禁 | 值 |
| --- | --- |
| `ready_for_research_analysis` | **true** |
| `ready_for_backtest` | **false** |
| `ready_for_formal_ranking` | **false** |
| `ready_for_3b6_2_3_1_series_build` | **false** |
| `benchmark_fully_reproducible` | **false** |

