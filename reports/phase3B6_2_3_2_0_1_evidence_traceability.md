# 阶段3B-6.2.3.2.0.1 证据来源可追溯性修复报告

> **只补来源，不升级等级。所有非 D 级证据必须可追溯到具体文件/URL/行号/SHA256。**

**本轮任务基线 HEAD**：`88f0a021c2c50a6ef266d5c679459644225acb37`

---

## 1. 修复前的问题

**审计结果：28 条非 D 级证据，28 条全部缺少来源字段。**

| 缺失字段 | 说明 |
| --- | --- |
| `source_type` | 来源类型 |
| `source_url` | 来源 URL |
| `source_title` | 来源标题 |
| `retrieved_at` | 获取时间 |
| `source_file` | 源文件路径 |
| `source_sha256` | 源文件 SHA256 |
| `relevant_page_or_line` | 相关页码/行号 |
| `applicability` | 适用性 |
| `evidence_reason` | 证据理由 |

**修复后：28 条全部补齐，缺失 = 0。**

---

## 2. H00300 的 A 级证据：双重支撑

### 2.1 问题

原 A 级证据理由仅为：「000300 方案 4.6 节直接给出沪深300全收益指数公式，H00300 即该指数的全收益变体」。

**缺陷**：PDF 证明的是「沪深300全收益指数」有公式，
**但没有证明「代码 H00300」对应的就是这个指数**。

### 2.2 修复：拆分为两部分独立证据

#### 第 1 部分：规则定义（official_pdf）

| 字段 | 值 |
| --- | --- |
| `source_type` | `official_pdf` |
| `source_url` | `.../000300_Index_Methodology_cn.pdf` |
| `source_title` | 沪深300指数编制方案 4.6 节 |
| `source_file` | `reports/evidence/phase3B6_2_3_2_0/methodology_000300.txt` |
| `source_sha256` | 已记录 |
| `relevant_page_or_line` | **4.6 全收益指数和净收益指数（第 116-145 行）** |
| `applicability` | `rule_definition` |
| `evidence_reason` | 全收益用**税前**开盘参考价修正；净收益用**税后**参考价，税率 10%；5.2.1 节：价格指数除息不修正，全收益/净收益予以修正 |

#### 第 2 部分：候选身份（official_api）

| 字段 | 值 |
| --- | --- |
| `source_type` | `official_api` |
| `source_url` | `https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/H00300` |
| `source_title` | 中证指数官方基本信息接口 H00300 |
| `source_file` | `reports/evidence/phase3B6_2_3_1_0/basic_H00300.json` |
| `source_sha256` | 已记录 |
| `relevant_page_or_line` | `indexFullNameCn` / `basicDate` 字段 |
| `applicability` | `candidate_identity` |
| `evidence_reason` | 官方返回 H00300 全称「**沪深300全收益指数**」，基日 **2004-12-31** 与 000300 **完全一致** |

#### 身份对应核验数据

| 项 | `H00300` | `000300` | 一致 |
| --- | --- | --- | --- |
| 官方全称 | 沪深300全收益指数 | 沪深300指数 | 派生关系 |
| `indexCode` | H00300 | 000300 | — |
| `indexType` | stock | stock | ✅ |
| **基日** | **2004-12-31** | **2004-12-31** | **✅ 完全一致** |
| 发布日 | 2005-04-08 | — | — |

**结论：A 级证据现在由两部分独立支撑——规则 + 身份，缺一不可。**

---

## 3. 其他股票候选的 C 级口径证据

### 3.1 修复前

理由仅为「官方名称确认全收益/净收益类型」，**无来源**。

### 3.2 修复后

**每条 C 级证据现在明确标注为 `official_api_name_only`**：

| 候选 | `source_type` | `source_url` | 限制声明 |
| --- | --- | --- | --- |
| `H00016` | `official_api_name_only` | `.../index-basic-info/H00016` | **名称 ≠ 计算公式** |
| `H00905` | 同上 | `.../H00905` | 同上 |
| `H00906` | 同上 | `.../H00906` | 同上 |
| `H00922` | 同上 | `.../H00922` | 同上 |
| `H00942` | 同上 | `.../H00942` | 同上 |
| `H20184` | 同上 | `.../H20184` | 同上 |
| `H20539` | 同上 | `.../H20539` | 同上 |
| `399997CNY02` | 同上 | `.../399997CNY02` | 同上 |

**关键声明**：

> `source_type` = `official_api_name_only` —— **明确标记为「仅名称」**，
> 不是官方直接确认计算规则。
>
> `limitation` = 「名称 ≠ 计算公式；无本指数专属口径条款」

**这 8 条保持 C 级，不因补了来源就升级为 B 或 A。**

---

## 4. 12 条疑似合成记录：关联真实对照实验

### 4.1 修复前

理由仅为「对照实验已证实」，**无实验路径、无文件、无 SHA**。

### 4.2 修复后

每条证据现在记录：

| 字段 | 内容 |
| --- | --- |
| `source_type` | `project_control_experiment` |
| `experiment_report` | `reports/phase3B6_2_3_0_4_audit_report.md` |
| `experiment_report_sha256` | 已计算 |
| `control_response_file` | `reports/evidence/phase3B6_2_3_0_4/csindex_ctrl_<price>_from20040102.json` |
| `control_response_sha256` | 已计算 |
| `request_start_before` | `20040101` |
| `request_start_after` | `20040102` |
| `observed` | `20040101 行消失` |
| `reproducible` | **`true`** |
| **`official_confirmation`** | **`false`** |
| `test_file` | `tests/test_3b6_2_3_0_4_placeholder.py` |

**明确声明 `official_confirmation = false`——只证明技术现象，不声称官方确认。**

---

## 5. 其他证据的来源状态

| 证据项 | 等级 | 来源 |
| --- | --- | --- |
| `historical_start` | D | 无来源（未取得） |
| `official_calendar` | D | `calendar_browser_audit.json`（失败记录） |
| `point_in_time` | D | 无来源（未取得） |
| `revision_mechanism` | D | 无来源（未取得） |
| `closed_placeholder` | D | `calendar_browser_audit.json`（失败记录） |

**D 级证据不要求来源，但已记录「为何无来源」。**

---

## 6. 等级分布（未变）

| 等级 | 数量 | 修复前 | 变化 |
| --- | ---: | ---: | --- |
| **A** | **1** | 1 | **不变** |
| **B** | **7** | 7 | 不变 |
| C | 20 | 20 | 不变 |
| D | 68 | 68 | 不变 |

**补来源不改变等级。没有任何证据因「补了来源」而升级。**

---

## 7. 关键纪律

| 规则 | 执行 |
| --- | --- |
| 下载 PDF ≠ A 级 | ✅ 6 份简表仍 B |
| PDF 有公式 ≠ 该代码对应 | ✅ A 级拆为规则+身份两部分 |
| 官方名称 ≠ 官方计算规则 | ✅ 8 条仍 C，标注 `name_only` |
| 技术实验 ≠ 官方确认 | ✅ `official_confirmation = false` |
| 补来源 ≠ 升级 | ✅ 分布完全不变 |
| 未取得 ≠ 官方不存在 | ✅ 明确标注 |

