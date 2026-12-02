# 阶段3B-6.2.3.4.0.1 数据保护与归档完整性报告

**阶段编号**：`3B-6.2.3.4.0.3`
**阶段最初基线**：`9470bef2b14ab0ea279997dd61fdc5a9d83fb249`
**3B-6.2.3.4.0.3 修复基线**：`6ecaba6396069bbcbbf7eda1bf581b1fc2427812`
**本次元数据校正输入 HEAD**：`37a2f135d7251ee5ae6837d9ed93167d037f6305`（3B-6.2.3.4.0.4）
**生成时间**：2026-12-02T15:37:37

---

## 1. 数据库前后指纹

只读连接 `mode=ro`；行数与**整表内容指纹**双重比对。

| 表 | 变化前行数 | 变化后行数 | 行数一致 | 内容指纹一致 |
| --- | ---: | ---: | --- | --- |
| `benchmark_composite` | 15 | 15 | ✅ | ✅ |
| `benchmark_composite_component` | 34 | 34 | ✅ | ✅ |
| `fund_master` | 120 | 120 | ✅ | ✅ |
| `index_daily` | 50603 | 50603 | ✅ | ✅ |
| `tr_index_daily_raw` | 55942 | 55942 | ✅ | ✅ |
| `market_calendar_day` | 9130 | 9130 | ✅ | ✅ |
| `index_publication_calendar` | 0 | 0 | ✅ | ✅ |

| 检查项 | 变化前 | 变化后 |
| --- | --- | --- |
| `integrity_check` | ok | ok |
| `foreign_key_check` | 0 | 0 |

**全部一致**：是

### 1.1 内容指纹

| 表 | SHA256 |
| --- | --- |
| `benchmark_composite` | `2bbdc4a9692f267caaf33a40dda6a82d19053b7900e537c727867b537b21ffd0` |
| `benchmark_composite_component` | `1d9f0e22f6b345dd44589cb6f3b14e683c6d6d6a36c3f99eedb9bc47b8e6d0c1` |
| `fund_master` | `4c8dc8d5b78e1868a41bfffb0140c56e84117a7af6217a81fb44dec3b2734401` |
| `index_daily` | `fe57c08f6c65f0acabcdd046c1f8d973d9d1965fcc42f58f9913fe6591163b37` |
| `tr_index_daily_raw` | `69c6f5e821119cf529055492d9481c335bac326019f823ad72683bb6934439ba` |
| `market_calendar_day` | `34d8412deba6512db8baa43674fe7b4d69351b30bb7a1cdf8bfc44df08e21ab0` |
| `index_publication_calendar` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |

---

## 2. 归档完整性核验

| 检查项 | 值 |
| --- | ---: |
| Manifest 记录文件数 | 191 |
| 磁盘实际文件数 | 191 |
| Manifest 引用文件数 | 191 |
| 磁盘上未被引用的文件 | 0 |
| SHA 核验问题 | 0 |
| **总体结论** | **通过** |

---

## 3. 归档统计

| 类别 | 文件数 | 去重数 | 已归档 | SHA 通过 |
| --- | ---: | ---: | ---: | ---: |
| 当前合同 | 5 | — | 5 | 5 |
| 当前招募说明书 | 5 | — | 5 | 5 |
| 招募说明书历史版本 | 134 | 134 | 134 | 134 |
| 历史合同 | 26 | 26 | 26 | 26 |
| 基准变更公告 | 1 | — | — | 12 |
| 一般合同修订公告 | 11 | — | — | — |
| **合计归档文件** | **191** | **191** | **191** | **191** |

去重文件数（同 SHA 视为同一内容）：**191**，其中标注了重复关系的记录 **0** 条。

