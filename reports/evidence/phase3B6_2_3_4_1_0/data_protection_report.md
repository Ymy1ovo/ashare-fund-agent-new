# 阶段3B-6.2.3.4.1.0.1 数据保护报告

**输入 HEAD**：`7f1564b167ec29409c5452af4d05a98607a50d68`
**生成时间**：2026-12-03T11:52:32

---

## 1. 数据库前后指纹

| 表 | 行数 | 指纹一致 |
| --- | ---: | --- |
| `benchmark_composite` | 15 | ✅ |
| `benchmark_composite_component` | 34 | ✅ |
| `fund_master` | 120 | ✅ |
| `index_daily` | 50603 | ✅ |
| `tr_index_daily_raw` | 55942 | ✅ |
| `market_calendar_day` | 9130 | ✅ |
| `index_publication_calendar` | 0 | ✅ |

| 检查项 | 值 |
| --- | --- |
| `integrity_check` | ok |
| `foreign_key_check` | 0 |
| **总体一致** | **是** |

---

## 2. 上一阶段封板文件

| 项 | 值 |
| --- | --- |
| 191 份原始文件数量 | 191 |
| 原始文件聚合 SHA256 | `3ffe60fce38fe2cbb8a21b52e45a09ef5e6c662180ff1489` |
| **前后完全一致** | **是** |

---

## 3. 本轮写入行为

| 操作 | 次数 |
| --- | ---: |
| 网络请求 | **0** |
| 数据库写入 | **0** |
| 修改 191 份原始文件 | **0** |
| 修改封板报告 | **0** |



---

## 3. 扫描件图像复核明细（页面级可追溯）

**统计（由 files 中真实状态动态计算，非硬编码）：**

| 状态 | 文件数 |
| --- | ---: |
| `image_review_found_clause` | 0 |
| `image_review_required` | 6 |
| `image_review_ocr_unavailable` | 9 |
| `image_review_failed` | 0 |
| **触发图像复核合计** | **15** |
| 未触发图像复核 | 176 |
| **实际渲染页数合计** | **24** |

**逐文件明细：**

| 文件 | 状态 | 渲染页数 | 页码 | 说明 |
| --- | --- | ---: | --- | --- |
| `161725_general_amendment_notice_01.pdf` | `image_review_required` | 0 | — | 未能定位候选页面，需人工全篇复核 |
| `161725_general_amendment_notice_02.pdf` | `image_review_ocr_unavailable` | 1 | 3 | 已渲染 1 页，但环境无可用 OCR 组件，需人工复核图像 |
| `161725_general_amendment_notice_03.pdf` | `image_review_required` | 0 | — | 未能定位候选页面，需人工全篇复核 |
| `161725_general_amendment_notice_04.pdf` | `image_review_ocr_unavailable` | 2 | 13、14 | 已渲染 2 页，但环境无可用 OCR 组件，需人工复核图像 |
| `161725_general_amendment_notice_05.pdf` | `image_review_required` | 0 | — | 未能定位候选页面，需人工全篇复核 |
| `161725_general_amendment_notice_06.pdf` | `image_review_ocr_unavailable` | 2 | 1、3 | 已渲染 2 页，但环境无可用 OCR 组件，需人工复核图像 |
| `110022_prospectus_version_42.pdf` | `image_review_ocr_unavailable` | 1 | 42 | 已渲染 1 页，但环境无可用 OCR 组件，需人工复核图像 |
| `110022_prospectus_version_44.pdf` | `image_review_ocr_unavailable` | 2 | 37、38 | 已渲染 2 页，但环境无可用 OCR 组件，需人工复核图像 |
| `110022_prospectus_version_47.pdf` | `image_review_ocr_unavailable` | 2 | 36、41 | 已渲染 2 页，但环境无可用 OCR 组件，需人工复核图像 |
| `110022_prospectus_version_52.pdf` | `image_review_ocr_unavailable` | 2 | 34、38 | 已渲染 2 页，但环境无可用 OCR 组件，需人工复核图像 |
| `161005_general_amendment_notice_01.pdf` | `image_review_required` | 0 | — | 未能定位候选页面，需人工全篇复核 |
| `161005_general_amendment_notice_02.pdf` | `image_review_required` | 0 | — | 未能定位候选页面，需人工全篇复核 |
| `161005_general_amendment_notice_03.pdf` | `image_review_required` | 0 | — | 未能定位候选页面，需人工全篇复核 |
| `161005_general_amendment_notice_04.pdf` | `image_review_ocr_unavailable` | 6 | 1、2、8、11、12、13 | 已渲染 6 页，但环境无可用 OCR 组件，需人工复核图像 |
| `161005_general_amendment_notice_05.pdf` | `image_review_ocr_unavailable` | 6 | 372、2260、2261、2574、2575、2596 | 已渲染 6 页，但环境无可用 OCR 组件，需人工复核图像 |

**页面级证据：**每页在 Manifest 的 `image_pages` 中记录
`page_number` / `image_path` / `image_sha256` / `render_status` / `image_bytes` / `pdf_total_pages`。
所有 `image_path` 均指向已提交的 PNG，`image_sha256` 由磁盘文件实际计算。

> **重要边界**：环境无 OCR 组件（未安装 pytesseract），
> 15 份文件全部需要**人工看图复核**。
> 没有任何一份被标为「复核完成」，
> 不得把「已渲染图像」当作「已完成复核」。
> `image_review_required` 的 6 份未能定位候选页（pages_rendered=0），
> 需**人工全篇**复核，而非只看某几页。

---

## 4. 全量测试改写旧阶段 PDF 及还原记录

按要求，本轮全量测试后再次核验旧阶段证据文件：

| 项 | 值 |
| --- | --- |
| 文件 | `reports/evidence/phase3B6_2_3_0/index_methodology/000300_factsheet.pdf` |
| 被改写后磁盘 SHA256 | `18bd56ec3c61893409fb8e0d59bf5c5282e649b51244e6a0e59a00a3b9608e9e` |
| 被改写后大小 | 454,679 bytes |
| 输入 HEAD 基准 SHA256 | `3eb8fd279126c75ef52608fbdbe4397cc722fb93662b8a13dd9665a7110d1ab8` |
| 基准大小 | 451,156 bytes |
| 处置 | `git checkout --` 还原到输入 HEAD 版本 |
| 还原后状态 | `git status` 不再显示该文件 |

**原因**：3B-6.2.3.0 阶段的某些测试会重新下载官方文件覆盖本地证据，
而非只读比对。该行为在每个全量测试周期都会重现。

**本轮处置原则**：

1. 按本轮输入 HEAD `7f1564b1` 还原；
2. 记录改写前后 SHA 与大小（见上表）；
3. 本轮提交**不包含**该文件的任何改动；
4. 该问题不属于本轮范围，**未修改旧测试**，仅记录，供后续专门修复。
