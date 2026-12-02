# 阶段3B-6.2.3.4.1.0 数据保护报告

**输入 HEAD**：`01b20db276086c7ffae2023da3b6ae3cb601c8db`
**生成时间**：2026-12-02T17:58:35

---

## 1. 数据库前后指纹

只读连接 `mode=ro`；行数与整表内容指纹双重比对。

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

## 2. 上一阶段封板文件未被覆盖

| 文件 | SHA256 |
| --- | --- |
| `phase3B6_2_3_4_0_contract_evidence.json` | `d66d6e4e0dd8aac2b335c7b22c15937c…` |
| `phase3B6_2_3_4_0_evidence_manifest.json` | `892de831e7139e62caca5df8ebe47630…` |
| `phase3B6_2_3_4_0_contract_evidence.md` | `efa4fc0095efc0498ac9f69f25052f93…` |
| `phase3B6_2_3_4_0_1_archive_and_protection_report.md` | `8a8c3aa127488ce52b46698cee8716e0…` |

| 项 | 值 |
| --- | --- |
| 191 份原始文件数量 | 191 |
| 原始文件聚合 SHA256 | `3ffe60fce38fe2cbb8a21b52e45a09ef` |
| **前后完全一致** | **是** |

---

## 3. 本轮写入行为

| 操作 | 次数 |
| --- | ---: |
| 网络请求 | **0** |
| 数据库写入 | **0** |
| 修改 191 份原始文件 | **0** |
| 修改上一阶段封板报告 | **0** |
| 覆盖业务代码 | **0** |


---

## 4. 意外发现：全量测试会改写旧阶段证据文件

执行全量 `pytest` 后，`git status` 显示两个**不属于本轮范围**的文件被改动：

| 文件 | 变化 |
| --- | --- |
| `reports/evidence/phase3B6_2_3_0/index_methodology/000300_factsheet.pdf` | 451,156 → 454,679 bytes |
| `reports/evidence/phase3B6_2_3_0/index_methodology/000300_Index_Methodology_cn.pdf` | 内容变化（mtime 16:20） |

**原因**：旧阶段（3B-6.2.3.0）的某些测试会重新下载官方文件覆盖本地证据，
而非只读比对。

**本轮处置**：

1. 已用 `git checkout --` 将两个文件还原到 HEAD 版本；
2. 还原后 `git status` 不再显示这两个文件；
3. 本轮自身代码**不写任何旧阶段证据文件**（提取全程只读）；
4. 该问题不属于本轮范围，**未修改旧测试**，仅在此记录，供后续阶段处理。

> 影响评估：本轮提交不包含这两个文件的任何改动，旧阶段证据保持原样。
> 但该行为会在每次全量测试后重现，需要在后续阶段专门修复（让测试改为
> 只读校验或不落盘）。
