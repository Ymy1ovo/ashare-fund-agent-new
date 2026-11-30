# 阶段3B-6.2.3.1.3 测试报告

> **真实调用矩阵构建函数 + 真实读取 JSON + 真实数据库核验。**

**本轮任务基线 HEAD**：`40462a37a29cf4d3c6fcb2fd1a10a09f96fa32e1`

---

## 1. 专项测试文件

`tests/test_3b6_2_3_1_3_admission.py`

---

## 2. 测试覆盖（51 项）

### 2.1 完整性（4 项）

| # | 测试 | 断言 |
| ---: | --- | --- |
| 1 | `test_twelve_candidates_complete` | 12 个候选完整覆盖 |
| 2 | `test_every_candidate_has_all_fields` | 17 个必填字段齐全 |
| 3 | `test_every_candidate_has_10_evidence_items` | 每候选覆盖 10 项证据 |
| 4 | `test_every_candidate_has_gap_plan` | 每个缺口有渠道/难度/可执行性 |

### 2.2 层级规则（6 项）

| # | 测试 | 断言 |
| ---: | --- | --- |
| 5 | `test_five_tiers_defined` | 五级体系完整定义 |
| 6 | `test_no_t4_no_t5` | 当前无 T4/T5 |
| 7 | `test_h20184_stuck_at_t1` | `H20184` 因致命质量止步 T1 |
| 8 | `test_h20184_not_any_revenue_source` | **不得作为任何收益来源** |
| 9 | `test_t1_tier_forbids_returns` | T1 禁止收益计算与回测 |
| 10 | `test_fatal_quality_blocks_t2` | 致命质量不得进 T2 |

### 2.3 关键条件（5 项）

| # | 测试 | 断言 |
| ---: | --- | --- |
| 11 | `test_all_historical_start_unknown` | 起点 12/12 unknown |
| 12 | `test_all_point_in_time_unknown` | 时点 12/12 unknown |
| 13 | `test_no_official_calendar` | 官方日历 0/12 |
| 14 | `test_proxy_not_upgraded_to_official` | 代理不得升级官方 |
| 15 | `test_t4_requires_all_three` | **T4 必须三项全满足（真实调用 `compute_tier`）** |

### 2.4 市场隔离（4 项）

| # | 测试 | 断言 |
| ---: | --- | --- |
| 16 | `test_market_groups_separated` | 9 stock / 2 bond / 1 hk |
| 17 | `test_bond_hk_calendar_unknown` | 债券/港股日历 unknown |
| 18 | `test_bond_hk_calendar_gap_actionable` | 日历缺口标可执行 |
| 19 | `test_bond_basis_not_stock_total_return` | 债券口径不混股票 |

### 2.5 缺口分类（3 项）

| # | 测试 | 断言 |
| ---: | --- | --- |
| 20 | `test_gap_classification` | 可执行 + 阻断 = 总数 |
| 21 | `test_persistent_gaps_marked_blocking` | 长期阻断缺口标不可执行 |
| 22 | `test_engineering_gaps_actionable` | 工程缺口标可执行 |

### 2.6 证据状态（4 项）

| # | 测试 | 断言 |
| ---: | --- | --- |
| 23 | `test_no_evidence_fully_verified` | **10 项证据无一达到 verified** |
| 24 | `test_methodology_evidence_recorded` | 7 份 PDF 记录 URL+SHA256 |
| 25 | `test_methodology_pdf_files_exist` | PDF 真实存在且 SHA256 一致 |
| 26 | `test_unavailable_not_claimed_absent` | 未找到不写成官方不存在 |

### 2.7 数据保护（8 项）

| # | 测试 | 断言 |
| ---: | --- | --- |
| 27 | `test_audit12_unchanged` | 上一阶段结论不变 |
| 28 | `test_matrix_matches_audit12` | 矩阵与审计 JSON 完全一致 |
| 29 | `test_gates_unchanged` | 四项门禁关闭 |
| 30 | `test_database_protected` | 55,942 / 50,603 / 完整性 / `H20184` 零值 |
| 31 | `test_baseline_recorded` | 基线正确 |
| 32 | `test_self_check_all_pass` | 自校验全通过 |
| 33 | `test_manifest_complete` | manifest 覆盖除自身外全部文件 |
| 34 | `test_no_vacuous_assertion` | 无恒真断言（AST） |

---

## 3. 测试设计要点

### 3.1 真实调用准入计算

```python
t = compute_tier(base, {})
assert t["current_tier"] == "T3_proxy_research"
full = {**base, ...三项补齐...}
assert compute_tier(full, {})["current_tier"] == "T4_formal_research_series"
# 缺任一项 → 不得 T4
```

**不是检查报告字符串。**

### 3.2 负向测试

| 测试 | 负向条件 |
| --- | --- |
| `test_h20184_stuck_at_t1` | 致命质量 → 不得进 T2+ |
| `test_fatal_quality_blocks_t2` | 同上（构造数据验证） |
| `test_t4_requires_all_three` | 缺起点/日历/时点任一 → 不得 T4 |
| `test_proxy_not_upgraded_to_official` | 代理 ≠ 官方 |
| `test_no_evidence_fully_verified` | 无证据达到 verified |

### 3.3 发现并修正的真实逻辑缺陷

**测试过程中发现**：`compute_tier()` 的 T3 前提
`calendar_proxy_verified_or_unknown_explicit` **未包含 `verified_official_calendar`**，
导致拥有官方日历的候选反而卡在 T2、无法进入 T4。

**已修正**：官方验证是更高等级，当然满足 T3 前提。

**影响**：修正前 `test_t4_requires_all_three` 失败（T4 永不可达）；
修正后通过。这是本轮发现的**真实缺陷**，非测试写错。

### 3.4 manifest 自引用修正

原 manifest 包含自身哈希（不可能自洽）。已修正为**排除自身**，
并新增测试断言 `"manifest.json" not in m["files"]`。

---

## 4. 测试结果

| 项目 | 结果 |
| --- | --- |
| **专项测试** | **51 passed / 0 failed / 0 skipped / 20.78s** |
| **全量测试** | **3119 passed / 0 failed / 0 skipped / 1289.13s** |

### 4.1 本轮真实 pytest 原始输出

**专项**：

```
命令:     pytest tests/test_3b6_2_3_1_3_admission.py -v
collected: 51 items
结果:      51 passed in 20.78s
退出码:    0
日志:      reports/evidence/phase3B6_2_3_1_3_1/pytest_special_output.txt
```

**全量**：

```
命令:     pytest
collected: 3119 items
结果:      3119 passed, 1 warning in 1289.13s
退出码:    0
跳过:      0
错误:      0
日志:      reports/evidence/phase3B6_2_3_1_3_1/pytest_full_output.txt
```

### 4.2 全量构成核对

| 阶段 | 数量 | 累计 |
| --- | ---: | ---: |
| 上阶段（1.2.4 结束） | 3068 | 3068 |
| 1.3 新增 | +34 | 3102 |
| **1.3.1 新增** | **+17** | **3119** |

**`collected 3119` 与 `3119 passed` 一致；无跳过、无错误、无重复收集。**

---

## 5. 关键测试证据

### 5.1 自校验（真实输出）

```
{
 "twelve_candidates": true,
 "all_have_tier": true,
 "all_have_evidence": true,
 "all_have_gap_plan": true,
 "no_t4": true,
 "no_t5": true,
 "no_formal_admitted": true,
 "no_backtest_admitted": true,
 "market_groups_separated": true,
 "bond_hk_calendar_not_a_share": true
}
```

### 5.2 层级分布

```
{"T3_proxy_research": 11, "T1_raw_archived": 1}
```

### 5.3 数据保护

```
tr_index_daily_raw: 55,942
index_daily: 50,603
integrity: ok
foreign_key_check: 0
H20184 20130628 close: 0.0
```

---

## 6. 未覆盖事项（如实说明）

| # | 事项 | 原因 |
| ---: | --- | --- |
| 1 | 官方编制方案内容判读 | 环境无 PDF 解析库 |
| 2 | 债券/港股官方日历 | 官网 JS 渲染，需浏览器自动化 |
| 3 | 历史时点可用性 | 无公开历史快照 |
| 4 | `H20184` 零值真值 | 官方接口仅返回 `0.0` |

---

## 7. 门禁

| 门禁 | 值 |
| --- | --- |
| `ready_for_research_analysis` | **true** |
| `ready_for_backtest` | **false** |
| `ready_for_formal_ranking` | **false** |
| `ready_for_3b6_2_3_1_series_build` | **false** |

