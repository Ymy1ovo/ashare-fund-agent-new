# 阶段3B-6.2.3.4.2.0 数据保护报告

**输入 HEAD**：`710d7d9211d577fb4087f16055516bfc4454f06a`
**生成时间**：2026-12-03T13:59:12

---

## 1. 数据库保护表（只读快照）

| 表 | 行数 | 内容指纹 |
| --- | ---: | --- |
| `benchmark_composite` | 15 | `2bbdc4a9692f267caaf33a40` |
| `benchmark_composite_component` | 34 | `1d9f0e22f6b345dd44589cb6` |
| `fund_master` | 120 | `4c8dc8d5b78e1868a41bfffb` |
| `index_daily` | 50603 | `fe57c08f6c65f0acabcdd046` |
| `tr_index_daily_raw` | 55942 | `69c6f5e821119cf529055492` |
| `market_calendar_day` | 9130 | `34d8412deba6512db8baa436` |
| `index_publication_calendar` | 0 | `e3b0c44298fc1c149afbf4c8` |

| 检查项 | 值 |
| --- | --- |
| `integrity_check` | ok |
| `foreign_key_check` | 0 |
| 本轮数据库写入 | **0** |

---

## 2. 既有归档与封板文件未被覆盖

| 项 | 值 |
| --- | --- |
| 3B-6.2.3.4.0 原始文件数 | 191 |
| 原始文件聚合 SHA256 | `3ffe60fce38fe2cbb8a21b52e45a09ef5e6c662180ff1489` |

| 封板文件 | SHA256（前 32 位） |
| --- | --- |
| `phase3B6_2_3_4_0_contract_evidence.json` | `d66d6e4e0dd8aac2b335c7b22c15937c` |
| `phase3B6_2_3_4_0_evidence_manifest.json` | `892de831e7139e62caca5df8ebe47630` |
| `4_1_0/benchmark_clause_extraction.json` | `2d20aac75be5f67168ca86dd4937ec24` |
| `4_1_0/benchmark_version_timeline.json` | `2b8da0e9b3fd151687633c15f67b2787` |
| `4_1_0/benchmark_evidence_manifest.json` | `c9368ec6c6632b2d4cfccb4242007f78` |

---

## 3. 本轮写入范围

| 操作 | 次数 |
| --- | ---: |
| 外部官方来源 GET 请求 | 若干（只读下载） |
| 数据库写入 | **0** |
| 修改 3B-6.2.3.4.0 的 191 份原始文件 | **0** |
| 修改 4.1.0 的 7 个版本 / 1 个变更事件 | **0** |
| 修改业务代码 | **0** |
| 新增归档文件 | **12**（全部在新阶段目录 raw/） |

