# 阶段3B-6.2.3.4.3.0 数据保护报告

**输入 HEAD**：`04d093aef574585c4365dc6eeb6421d667639cef`

---

## 1. 数据库保护表（只读快照）

| 表 | 行数 | 内容指纹（前24） |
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
| 数据库写入 | **0** |

---

## 2. 历史证据未被修改

| 项 | 值 |
| --- | --- |
| 3B-6.2.3.4.0 原始文件数 | 191 |
| 原始文件聚合 SHA256 | `3ffe60fce38fe2cbb8a21b52e45a09ef5e6c662180ff1489` |
| 3B-6.2.3.4.2.0 的 12 份文件 | 全部一致 |
| 4.1.0 封板 JSON | 全部一致 |
| 4.2.0 版本/事件/条款 JSON | 全部一致 |

---

## 3. 本阶段写入范围

| 操作 | 次数 |
| --- | ---: |
| 外部网络请求 | **0** |
| 数据库写入 | **0** |
| 修改历史原始文件 | **0** |
| 修改封板报告 | **0** |
| 修改业务代码 | **0** |
| 新增文件 | 全部位于 `phase3B6_2_3_4_3_0/` |

