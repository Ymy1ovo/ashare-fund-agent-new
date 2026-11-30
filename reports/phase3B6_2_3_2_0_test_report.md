# 阶段3B-6.2.3.2.0 测试报告

> **真实执行。所有数字来自本轮 pytest 原始输出。**

**本轮任务基线 HEAD**：`358956254fbec8d604119bd70bf9f4a56f36fea3`

---

## 1. 专项测试文件

`tests/test_3b6_2_3_2_0_evidence.py`

---

## 2. 测试数量口径

| 口径 | 数量 |
| --- | ---: |
| **本轮新增专项测试** | **32** |
| **专项实际执行** | **32 passed** |
| **全量实际执行** | **3151 passed** |

### 2.1 全量构成

| 阶段 | 数量 | 累计 |
| --- | ---: | ---: |
| 上阶段（1.3.1.1.1 结束） | 3119 | 3119 |
| **2.0 新增** | **+32** | **3151** |

---

## 3. 本轮真实 pytest 原始输出

**专项**：

```
命令:      pytest tests/test_3b6_2_3_2_0_evidence.py -v
collected: 32 items
结果:      32 passed in 5.68s
退出码:    0
日志:      reports/evidence/phase3B6_2_3_2_0/pytest_special_output.txt
```

**全量**：

```
命令:      pytest
collected: 3151 items
结果:      3151 passed, 1 warning in 1221.97s
退出码:    0
跳过:      0
错误:      0
日志:      reports/evidence/phase3B6_2_3_2_0/pytest_full_output.txt
```

**`collected 3151` 与 `3151 passed` 一致；无跳过、无错误。**

---

## 4. 测试覆盖（32 项）

### 4.1 PDF 解析（8 项）

| # | 测试 | 断言 |
| ---: | --- | --- |
| 1 | `test_seven_pdfs_parsed` | 7 份 PDF 全部解析出 >500 字符文本 |
| 2 | `test_pdf_text_matches_recorded_chars` | 文本字符数与 SHA256 与记录一致 |
| 3 | `test_pdf_source_sha_unchanged` | 原 7 份 PDF SHA256 未变 |
| 4 | `test_000300_has_total_return_formula` | 含全收益/净收益公式、税前税后、10% |
| 5 | `test_000300_declares_price_index_no_adjust` | 价格指数除息不修正、自然回落 |
| 6 | `test_simple_pdfs_lack_total_return_rule` | 6 份简表不含全收益公式 |
| 7 | `test_000905_000906_same_content` | 两文件字节完全相同 |
| 8 | `test_base_dates_confirmed_from_pdf` | 基日可从 PDF 文本核实 |

### 4.2 证据等级（6 项）

| # | 测试 | 断言 |
| ---: | --- | --- |
| 9 | `test_evidence_levels_defined` | A/B/C/D 四级定义完整 |
| 10 | `test_only_one_level_a` | **全矩阵仅 1 个 A 级** |
| 11 | `test_level_a_belongs_to_h00300` | A 级属于 `H00300` 口径规则 |
| 12 | `test_download_not_equal_level_a` | **下载 PDF ≠ A 级**（6 份简表为 B） |
| 13 | `test_no_evidence_claimed_unread` | 标 read=True 必须有实际文本文件 |
| 14 | `test_bond_hk_basis_not_inferred` | 债券/港股口径不得推断（D 级） |

### 4.3 完整性（3 项）

| # | 测试 | 断言 |
| ---: | --- | --- |
| 15 | `test_twelve_candidates` | 12 候选完整 |
| 16 | `test_all_have_eight_evidence_items` | 每候选 8 项证据 |
| 17 | `test_all_levels_valid` | 等级全部合法 |

### 4.4 层级未变（5 项）

| # | 测试 | 断言 |
| ---: | --- | --- |
| 18 | `test_tier_unchanged` | T 层级与上阶段完全一致 |
| 19 | `test_no_t4_no_t5` | 无 T4/T5 |
| 20 | `test_h20184_still_t1` | `H20184` 仍 T1 |
| 21 | `test_tier_distribution_unchanged` | 层级分布未变 |
| 22 | `test_grade_and_continuity_unchanged` | 分级与连续性未变 |

### 4.5 数据保护（5 项）

| # | 测试 | 断言 |
| ---: | --- | --- |
| 23 | `test_database_protected` | 55,942 / 50,603 / 完整性 / `H20184` 零值 |
| 24 | `test_evidence_34_unchanged` | 34 份证据 SHA256 未变 |
| 25 | `test_gates_closed` | 四项门禁关闭 |
| 26 | `test_baseline_recorded` | 基线正确 |
| 27 | `test_self_check_all_pass` | 自校验全通过 |

### 4.6 函数级与杂项（5 项）

| # | 测试 | 断言 |
| ---: | --- | --- |
| 28 | `test_manifest_complete` | manifest 覆盖全部文件且 SHA 一致 |
| 29 | `test_evidence_for_real_call` | 真实调用 `evidence_for()` 返回 8 项 |
| 30 | `test_count_levels` | 等级计数函数正确 |
| 31 | `test_missing_pdf_not_claimed_absent` | 未找到不写成官方不存在 |
| 32 | `test_no_vacuous_assertion` | 无恒真断言（AST） |

---

## 5. 关键测试证据

### 5.1 自校验

```
{
 "twelve_candidates": true,
 "all_have_8_evidence_items": true,
 "all_levels_valid": true,
 "no_level_a_without_direct_evidence": true,
 "h00300_has_level_a": true,
 "tier_unchanged": true,
 "no_t4": true,
 "no_t5": true,
 "gates_closed": true
}
```

### 5.2 证据等级分布

```
{"D": 68, "C": 20, "B": 7, "A": 1}
```

### 5.3 数据保护

```
tr_index_daily_raw: 55,942
index_daily: 50,603
integrity: ok
foreign_key_check: 0
H20184 20130628 close: 0.0
evidence files: 34 (SHA256 全通过)
```

---

## 6. 实际执行 vs 静态检查

| 类型 | 内容 |
| --- | --- |
| **实际执行** | 7 份 PDF 真实解析（pdfplumber）；文本字符数与 SHA256 真实计算；12 候选证据矩阵真实生成；32 项测试真实调用；数据库只读核验 |
| **静态检查** | 证据等级定义；缺口分类表 |

**所有结论均有实际执行支撑。**

---

## 7. 门禁

| 门禁 | 值 |
| --- | --- |
| `ready_for_research_analysis` | **true** |
| `ready_for_backtest` | **false** |
| `ready_for_formal_ranking` | **false** |
| `ready_for_3b6_2_3_1_series_build` | **false** |

