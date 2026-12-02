# 阶段3B-6.2.3.3 测试日志说明

**基线 HEAD**：`6e97e5ef43ac9aae96f4f25c140851bc323d3e67`
**本轮修订**：3B-6.2.3.3.1
**日志目录**：`reports/evidence/phase3B6_2_3_3/`

---

## 1. 测试环境

| 项 | 值 |
| --- | --- |
| Python | **3.11.2** |
| pytest | **9.2.0** |
| 平台 | **win32** |
| 解释器路径 | `.venv/Scripts/python.exe` |
| 关键依赖 | numpy 2.4.6、pandas 2.3.3、pdfplumber 0.11.11 |
| 编码 | UTF-8（`PYTHONUTF8=1`） |

---

## 2. 三份完整日志

| 日志文件 | 内容 | 结果 |
| --- | --- | --- |
| `pytest_special_3b6_2_3_3_output.txt` | 3B-6.2.3.3 专项（83 项） | **83 passed** |
| `pytest_special_3b6_2_3_3_1_output.txt` | 3B-6.2.3.3.1 专项（56 项） | **56 passed** |
| `pytest_related_output.txt` | 相关历史测试（12 个文件，508 项） | **508 passed** |
| `pytest_full_output.txt` | 全量 pytest | **3,689 passed** |

三份日志均为**完整原始输出**，未截断、未只保留汇总数字。

---

## 3. 专项测试统计

### 3.0 两轮专项合计

| 轮次 | 文件 | 数量 | 结果 |
| --- | --- | ---: | --- |
| 3B-6.2.3.3 | `test_3b6_2_3_3_tr_quality.py` | 83 | **83 passed** |
| 3B-6.2.3.3.1 | `test_3b6_2_3_3_1_semantics_fix.py` | **56** | **56 passed** |

### 3.0.1 本轮（3B-6.2.3.3.1）15 项要求覆盖

| # | 任务要求 | 对应测试 | 结果 |
| ---: | --- | --- | --- |
| 1 | 占位行前值污染 | `test_A_placeholder_does_not_pollute_next_day`、`test_A_placeholder_close_never_used_as_prev` | ✅ |
| 2 | None/NaN/inf 占位行 | `test_BCD_placeholder_with_bad_close_still_recognized`(6 参数)、`test_placeholder_none_not_reported_as_invalid_value` | ✅ |
| 3 | 连续占位行 | `test_F_consecutive_placeholders`、`test_F_consecutive_then_recover` | ✅ |
| 4 | 占位行之后恢复计算 | `test_A_...`、`test_E_long_gap_around_placeholder`、`test_G_only_one_record_after_placeholder` | ✅ |
| 5 | 起点填充行不参与计算 | `test_start_padding_never_contributes_return`、`test_start_padding_row_never_used_as_prev` | ✅ |
| 6 | H20184 Q1 不做收益率计算 | `test_H20184_Q1_no_real_return_calculation`、`test_Q2_no_real_return_calculation` | ✅ |
| 7 | Q1 不计算累计与年化 | `test_Q1_no_cumulative_or_annualized` | ✅ |
| 8 | Q2 诊断与正式序列严格区分 | `test_Q2_permissions_do_not_include_research_calc`、`test_no_formal_return_series_anywhere` | ✅ |
| 9 | 发布前回溯数据被排除 | `test_backfilled_history_excluded_when_requested`、`test_Q3_restricted_calculation_excludes_backfill`、`test_Q3_range_start_after_publish_date` | ✅ |
| 10 | 发布日后仍不取得 PIT 资格 | `test_post_publish_still_pit_unknown` | ✅ |
| 11 | 矩阵权限与执行一致 | `test_matrix_status_matches_execution`、`test_matrix_h20184_blocked_not_computable`、`test_matrix_summary_counts` | ✅ |
| 12 | Q 等级正反向测试 | `test_grade_q1_forbids_real_calc`、`test_grade_q2_forbids_formal_series`、`test_grade_q3_restricted_not_backtest`、`test_grade_q0_no_permissions`、`test_grade_all_forbid_backtest` | ✅ |
| 13 | 数据库只读保护 | `test_database_unchanged`、`test_index_daily_fingerprint` | ✅ |
| 14 | 原始证据 SHA 保护 | `test_evidence_sha_unchanged` | ✅ |
| 15 | 原有门禁保持关闭 | `test_gates_closed`、`test_t4_t5_zero`、`test_all_publication_unknown`、`test_all_pit_unknown` | ✅ |

额外新增锚点隔离测试 5 项（`test_anchor_isolation_*`）。

## 3.1 3B-6.2.3.3 专项统计（83 项）

### 3.2 数量与状态

| 项 | 值 |
| --- | --- |
| 收集用例 | **83** |
| 通过 | **83** |
| 失败 | **0** |
| 跳过 | **0** |
| 错误 | **0** |
| warning | **0** |
| 耗时 | 28.32s |

### 3.3 任务要求 16 项覆盖对照

| # | 任务要求 | 对应测试 | 结果 |
| ---: | --- | --- | --- |
| 1 | 12 只指数全部能够独立审计 | `test_all_twelve_candidates_audited_independently`、`test_each_candidate_has_distinct_identity` | ✅ |
| 2 | 原始 JSON 与 SHA256 核对 | `test_sha256_verified_for_all_raw`、`test_sha_mismatch_raises`、`test_evidence_manifest_no_refetch` | ✅ |
| 3 | 日期重复、倒序、缺口 | `test_no_duplicate_or_descending_dates`、`test_duplicate_date_detected`、`test_descending_dates_detected`、`test_gap_statistics_real`、`test_gap_attribution_explains_all_long_gaps`、`test_gap_kind_start_padding_induced_present` | ✅ |
| 4 | OHLC 缺失和异常值 | `test_ohlc_completeness_recorded`、`test_ohlc_absence_is_not_defect`、`test_zero_close_detected_h20184`、`test_h20184_zero_value_kept_in_database` | ✅ |
| 5 | NaN、正负无穷、零值和负值 | `test_nonfinite_normalized_to_none`(9)、`test_finite_values_accepted`(7)、`test_nonfinite_detected_in_structure`、`test_real_data_has_no_nonfinite`、`test_zero_close_blocks_return`、`test_negative_close_blocks_return` | ✅ |
| 6 | 收益率计算首日处理 | `test_first_day_has_no_return`、`test_simple_return_formula` | ✅ |
| 7 | 跨缺口收益率阻断 | `test_gap_blocks_return`、`test_gap_boundary_just_under_limit_allowed`、`test_gap_boundary_exactly_at_limit_allowed`、`test_gap_boundary_one_over_blocked`、`test_returns_never_cross_gap_in_real_data` | ✅ |
| 8 | 异常价格导致的收益率阻断 | `test_zero_close_blocks_return`、`test_negative_close_blocks_return`、`test_placeholder_excluded_from_returns`、`test_start_padding_excluded_from_returns` | ✅ |
| 9 | 价格指数、全收益、净收益口径隔离 | `test_return_basis_enum_closed`、`test_basis_resolved_from_official_name_only`、`test_gross_and_net_isolated`、`test_mixed_basis_comparison_forbidden`、`test_unknown_basis_not_upgraded` | ✅ |
| 10 | 债券指数口径隔离 | `test_bond_bases_isolated`、`test_bond_group_separate_from_equity` | ✅ |
| 11 | 时点 unknown 不得通过 Q4 | `test_point_in_time_unknown_blocks_q4`、`test_no_candidate_reaches_q4`、`test_pit_questions_all_unknown`、`test_grade_q4_impossible_without_pit` | ✅ |
| 12 | 不能由历史行情记录存在推导发布状态 | `test_record_existence_does_not_prove_publication`、`test_all_publication_unknown_in_matrix` | ✅ |
| 13 | 不能由 publishDate 推导逐日发布 | `test_publish_date_cannot_derive_daily_state` | ✅ |
| 14 | 原始证据不可被修改 | `test_sha256_verified_for_all_raw`、`test_evidence_file_count_unchanged`、`test_original_34_evidence_unchanged`、`test_szse_264_sha_unchanged` | ✅ |
| 15 | 数据库只读保护 | `test_database_counts_unchanged`、`test_index_daily_fingerprint_unchanged`、`test_config_database_opened_readonly` | ✅ |
| 16 | 质量分级可从原始数据重新计算 | `test_quality_grade_recomputable`、`test_all_summary_fields_recomputable`、`test_grade_rule_explicit`、`test_grade_no_upgrade_from_tests`、`test_grade_downgrade_on_bad_structure`、`test_grade_q0_when_unparseable`、`test_grade_q2_with_placeholder`、`test_unknown_basis_blocks_q3` | ✅ |

**16 项要求全部覆盖，无遗漏。**

### 3.4 测试真实性说明

测试**真实调用判定函数、真实读取原始响应、真实查询只读数据库**：

- `audited` fixture 对 12 只逐一调用 `q.audit_candidate()`，非伪造数据；
- SHA256 测试真实读取文件字节并计算哈希；
- 数据库测试真实以 `mode=ro` 连接 `data/fund_agent.db`；
- 分级测试真实调用 `q.evaluate_quality_grade()`，用构造输入验证降级路径。

**唯一使用源码检查**：`test_config_database_opened_readonly` 用
`inspect.getsource()` 验证只读连接写法——这是对「连接方式」的直接检查，
不是对结论字符串的匹配。

另设 `test_no_vacuous_assertion` 用 AST 扫描本文件，拒绝任何 `assert True` 式恒真断言。

---

## 4. 相关历史测试（508 项）

覆盖 11 个文件，确保本阶段未破坏已封板逻辑：

| 文件 | 涉及 |
| --- | --- |
| `test_3b6_2_3_3_1_semantics_fix.py` | 本轮专项（56 项） |
| `test_3b6_2_3_2_2_0_publication_audit.py` | 发布日历审计 |
| `test_3b6_2_3_2_2_0_1_semantics.py` | 语义分离 |
| `test_3b6_2_3_2_2_0_2_padding_and_supersede.py` | 填充检测收口 |
| `test_3b6_2_3_2_2_0_3_nonfinite_boundary.py` | 非有限值边界 |
| `test_3b6_2_3_2_1_calendar.py` | 日历层 |
| `test_3b6_2_3_2_1_1_calendar_fix.py` | 日历修复 |
| `test_3b6_2_3_2_1_2_calendar_full.py` | 完整验证 |
| `test_3b6_2_3_2_1_2_1_sse_crossyear.py` | 跨年解析 |
| `test_3b6_2_3_2_1_2_1_1_evidence_basis.py` | 证据状态字段 |
| `test_3b6_2_3_2_1_2_1_2_migration_rollback.py` | 迁移回滚 |
| `test_3b6_2_3_3_tr_quality.py` | 本轮专项 |

**结果：508 passed / 0 failed / 0 skipped / 106.41s。**

---

## 5. 全量测试（3,689 项）

| 项 | 值 |
| --- | --- |
| `collected` | **3,689 items** |
| 通过 | **3,689** |
| 失败 | **0** |
| 跳过 | **0** |
| warning | **1** |
| 耗时 | **1,240.88s（20m40s）** |

### 5.1 数量核对

```
3B-6.2.3.3 全量 3,633 + 本轮新增 56 = 3,689  ✅
```

`collected 3689 items` 与 `3689 passed` 一致。

### 5.2 warning 详情

| 项 | 内容 |
| --- | --- |
| 类型 | `StarletteDeprecationWarning` |
| 位置 | `.venv/Lib/site-packages/fastapi/testclient.py:1` |
| 内容 | `Using httpx with starlette.testclient is deprecated; install httpx2 instead.` |
| 是否本阶段引入 | **否**（第三方库弃用提示） |
| 是否影响功能 | 否 |

**唯一 warning 与本次改动完全无关**，未做任何压制或跳过。

---

## 6. 日志对应关系

三份日志均在同一工作区状态下执行：

1. 代码、模块、报告全部写完后跑日志；
2. 专项 → 相关历史 → 全量，顺序执行，无并行（避免日志串写）；
3. 日志落盘后仅追加 CHANGELOG 数值，**不改动任何被测代码**。

最终提交前再跑一次审计脚本，自校验 10 项全部 OK，数据保护 PASS。
