# 阶段3B-6.2.3.1.2 测试报告

> ⚠️ **本报告已被 3B-6.2.3.1.2.1 / 1.2.2 修正**。边界修复专项共 **54 项**（原 52 项 + 后续新增 2 项），
> 并重新生成全部审计结果。请以本报告为准。

## 阶段基线定义（不得互相覆盖）

| 代号 | 阶段 | 基线 HEAD |
| --- | --- | --- |
| A | 原始阶段审计 | `6a76d2890ddd5ec21d97d90ed1ab4b07d3ea168a` |
| B | 3B-6.2.3.1.2.1 边界修复 | `aaa41cca487a90758ab17f24051fc2e93f52830c` |
| C | 3B-6.2.3.1.2.2 报告收尾 | `50bda0272ac9903588116168e5f548ea1978475b` |
| **D** | **本轮 3B-6.2.3.1.2.3 收尾** | **`450e04d726b4e71cc6ae02d6b944de56569fdf5a`** |

**本轮任务基线 HEAD（D）**：`450e04d726b4e71cc6ae02d6b944de56569fdf5a`
**本轮交付内容 HEAD**：**`3e8072e548066486fc4e614888f15d2c7d25b1cc`**

> **内容提交 SHA** 用于定位本阶段完整审计产物、报告与测试代码。
> 该提交之后可能存在**若干次元数据提交**，只调整交付说明文字，
> **不改变审计结果、测试代码和原始数据**。
> 仓库**最终 HEAD 以 `git rev-parse HEAD` 为准**。
> Git 提交无法包含自身的 SHA，因此**不要求把最终提交自身的 SHA 写入该提交中的文件**。

---

## 1. 专项测试文件

`tests/test_3b6_2_3_1_2_quality.py`

---

## 2. 覆盖任务要求 14 项

| # | 要求 | 对应测试 | 结果 |
| ---: | --- | --- | --- |
| 1 | 12 个候选完整覆盖 | `test_twelve_candidates_covered`、`test_all_candidates_graded`、`test_grading_file_consistent` | ✅ |
| 2 | 各市场交易日历隔离 | `test_market_calendar_isolation`、`test_bond_not_using_a_share_calendar`、`test_hk_not_using_a_share_calendar` | ✅ |
| 3 | 真实起点未知时不得升级 | `test_historical_start_all_unknown` | ✅ |
| 4 | 请求起始日不得作为真实起点 | `test_request_start_not_used_as_real_start`、`test_six_date_concepts_distinct` | ✅ |
| 5 | 疑似合成行不得自动认定 | `test_synthetic_rows_not_confirmed_as_real`、`test_synthetic_rows_preserved_in_db` | ✅ |
| 6 | 疑似休市占位不得自动升级 | `test_closed_placeholder_not_auto_upgraded`、`test_closed_placeholder_rows_preserved` | ✅ |
| 7 | 异常 close 不得自动修正 | `test_abnormal_close_not_fixed`、`test_h20184_zero_still_in_db` | ✅ |
| 8 | 时点未知不得获回测准入 | `test_point_in_time_all_unknown`、`test_no_point_in_time_candidate_passes_backtest` | ✅ |
| 9 | 代理日历不得升级为官方 | `test_proxy_not_upgraded_to_official` | ✅ |
| 10 | 55,942 行与指纹不变 | `test_raw_rows_unchanged` | ✅ |
| 11 | `raw_record_json` / sha256 不变 | `test_raw_record_json_unchanged` | ✅ |
| 12 | `index_daily` 行数与指纹不变 | `test_index_daily_unchanged` | ✅ |
| 13 | 数据库完整性与外键 | `test_integrity_and_fk`、`test_isolation_kept` | ✅ |
| 14 | 所有门禁保持关闭 | `test_all_gates_closed`、`test_no_admission_upgrade` | ✅ |

---

## 3. 测试设计要点

### 3.1 真实调用审计函数

```python
r = audit_calendar({"market_group": "bond", "_synthetic_row": ...},
                   rows, a_cal)
assert r["continuity_status"] == "unknown"
```

**不是检查报告字符串。**

### 3.2 分级规则一致性与不可降标准

```python
def test_grade_a_requires_all_six():
    full = {... 六项全通过 ...}
    assert grade_candidate(full)["final_grade"] == "A"
    # 少任一项都不能是 A
    for k, v in (("historical_start", ...), ("calendar", ...),
                 ("point_in_time", ...)):
        assert grade_candidate({**full, k: v})["final_grade"] != "A"
```

**证明 A 级必须六项齐全，防止为凑数降标准。**

### 3.3 市场标注差异必须记录证据

```python
mm = audit["task_candidate_table_errors"]["mismatches"]
assert {m["tr_code"] for m in mm} == {"H00012", "H20930"}
for m in mm:
    assert "不覆盖原始记录" in m["action"]
```

### 3.4 数据保护真实复核

```python
for j, s in rows:
    assert hashlib.sha256(j.encode("utf-8")).hexdigest() == s
```

---

## 4. 测试结果

| 项目 | 结果 |
| --- | --- |
| 专项测试（3B-6.2.3.1.2 原始） | **41 passed** |
| 专项测试（3B-6.2.3.1.2.1 边界修复，含本轮 +2） | **54 passed** |
| **专项测试合计（实际执行）** | **95 passed / 0 failed / 0 skipped** |
| **全量测试（实际执行）** | **3068 passed / 0 failed / 0 skipped** |

### 测试执行明细（真实 pytest 输出）

| 命令 | 实际输出 |
| --- | --- |
| `pytest tests/test_3b6_2_3_1_2_quality.py --collect-only` | `41 tests collected` |
| `pytest tests/test_3b6_2_3_1_2_1_boundary.py --collect-only` | `54 tests collected` |
| `pytest <两个文件> -q` | **`95 passed in 25.95s`** |
| `pytest -q`（全量） | **`3068 passed, 1 warning in 1104.30s`** |

**数量口径**：

| 项 | 数量 | 说明 |
| --- | ---: | --- |
| 历史基线专项（1.2） | 41 | 原始阶段测试 |
| 边界修复专项（1.2.1） | 54 | 含 1.2.2 新增 2 项 |
| **合计专项（实际执行）** | **95** | 以 pytest 输出为准 |
| **全量（实际执行）** | **3068** | 以 pytest 输出为准 |

> 不把「测试函数数量」「历史执行数量」「实际执行数量」混加。
> 95 是当前两个文件**实际收集并执行**的总数。

---

## 5. 关键测试证据

### 5.1 自校验（真实输出）

```
{
 "twelve_candidates": true,
 "all_graded": true,
 "no_grade_a": true,
 "no_historical_start_confirmed": true,
 "point_in_time_all_unknown": true,
 "no_official_calendar": true,
 "bond_hk_calendar_unknown": true,
 "rows_unchanged": true,
 "index_daily_unchanged": true,
 "no_validated": true,
 "no_formal_admitted": true,
 "synthetic_rows_preserved": true
}
```

### 5.2 分级分布

```
{"B": 1, "C": 10, "D": 1}
```

### 5.3 连续性分布

```
{"verified_against_proxy_calendar": 1,
 "has_unresolved_suspicion": 8,
 "unknown": 3}
```

### 5.4 市场标注不符

```
H00012: 任务书=stock 实际=bond (上证国债指数(净价))
H20930: 任务书=bond 实际=hk (中证港股通综合全收益指数)
```

---

## 6. 实际执行 vs 静态检查

| 类型 | 内容 |
| --- | --- |
| **实际执行** | 12 个候选逐行质量扫描（55,942 行）；日历比对；SHA256 真实计算；数据库完整性检查；**专项测试 95 项**（41+54）；**全量测试 3068 项** |
| **静态检查** | 分级规则定义表；日历来源尝试记录；官方资料缺失说明 |

**所有结论均有实际执行支撑，无仅凭静态文本得出的判定。**

---

## 7. 未覆盖的事项（如实说明）

| # | 事项 | 原因 |
| ---: | --- | --- |
| 1 | 官方编制方案 | 未取得 |
| 2 | 债券官方交易日历 | SSE 页面 JS 渲染，无法解析 |
| 3 | 港股官方交易日历 | HKEX 页面 JS 渲染，无法解析 |
| 4 | 官方历史快照 | 无公开来源 |
| 5 | `H20184` 零值真实值 | 官方接口该日返回 0.0 |
| 6 | 合成行官方解释 | 官方无相关公告 |

---

## 8. 门禁

| 门禁 | 值 |
| --- | --- |
| `ready_for_research_analysis` | **true** |
| `ready_for_backtest` | **false** |
| `ready_for_formal_ranking` | **false** |
| `ready_for_3b6_2_3_1_series_build` | **false** |


---

## 9. 边界修复专项测试（54 项）

文件：`tests/test_3b6_2_3_1_2_1_boundary.py`

### 9.0 数量构成

| 来源 | 数量 |
| --- | ---: |
| 3B-6.2.3.1.2.1 原边界修复 | 52 |
| 3B-6.2.3.1.2.2 后续新增 | **2** |
| **当前实际收集并执行** | **54** |

**新增 2 项**：

| # | 测试名 | 覆盖范围 |
| ---: | --- | --- |
| 1 | `test_fatal_beats_unknown` | **组合边界**：身份不足 + 致命质量问题 → **D 优先于 UNKNOWN** |
| 2 | `test_priority_rule_declared_matches_code` | 判级优先级声明（`A → D → UNKNOWN → B → C`）与代码实际顺序一致 |

> 以下 9.1–9.7 共 **54 项**，与 `pytest --collect-only` 输出逐一对应，
> **无重复列出、无遗漏**。

### 9.1 修复1：连续性判定（9 项）

| # | 测试 | 断言 |
| ---: | --- | --- |
| 1 | `test_suspected_closed_blocks_proxy_verification` | 有疑似休市 → `has_unresolved_suspicion` |
| 2 | `test_no_suspected_can_be_proxy_verified` | 无疑似且无缺失 → 代理验证 |
| 3 | `test_missing_trading_days_gives_has_issues` | 有缺失 → `has_issues` |
| 4 | `test_bond_hk_still_unknown` | 债券/港股仍 unknown |
| 5 | `test_suspected_not_bypassing_continuity` | 疑似记录不能绕过阻断 |
| 6 | `test_all_12_real_candidates_checked` | **检查全部 12 个真实候选** |
| 7 | `test_continuity_distribution_matches_baseline` | 分布与原始五态一致 |
| 8 | `test_closed_placeholder_records_preserved` | 8 条疑似休市保留 |
| 9 | `test_no_official_calendar_upgrade` | 代理不得升级为官方 |

### 9.2 修复2：判级优先级（12 项）

| # | 测试 | 断言 |
| ---: | --- | --- |
| 10 | `test_h20184_real_data_graded_d` | **H20184 真实数据评为 D** |
| 11 | `test_close_zero_graded_d` | close=0 → D |
| 12 | `test_close_negative_graded_d` | close<0 → D |
| 13 | `test_calendar_unknown_no_fatal_graded_c` | 日历 unknown 无致命 → C |
| 14 | `test_proxy_calendar_and_quality_graded_b` | 代理日历+质量 → B |
| 15 | `test_all_six_graded_a` | 六项全通 → A |
| 16 | `test_d_not_intercepted_by_c` | **D 不被 C 截获** |
| 17 | `test_identity_missing_graded_unknown` | 身份不足 → UNKNOWN |
| 18 | **`test_fatal_beats_unknown`** | **D 优先于 UNKNOWN（1.2.2 新增）** |
| 19 | **`test_priority_rule_declared_matches_code`** | **声明与代码一致（1.2.2 新增）** |
| 20 | `test_grade_distribution_from_real_data` | 从真实数据重算，不硬编码 |
| 21 | `test_grading_file_consistent` | 两个 JSON 一致 |

> **注**：原报告此处误将 `test_d_not_intercepted_by_c` 列为两行，
> 造成「11 项」的错误计数。实际该测试只有 1 项（第 16 行），
> 加上 1.2.2 新增的 2 项，本类共 **12 项**。

### 9.3 修复3：无效前值（4 项）

| # | 测试 | 断言 |
| ---: | --- | --- |
| 22 | `test_invalid_prev_close_blocks_return_calc` | 阻断计数 ≥1，**无虚假 extreme_jump** |
| 23 | `test_invalid_prev_close_no_change_inconsistency` | 无虚假 change 不一致 |
| 24 | `test_h20184_real_has_blocked_count` | 真实数据有阻断记录 |
| 25 | `test_abnormal_value_still_preserved` | 原始 0.0 保留 |

### 9.4 修复4：用途限制（4 项）

| # | 测试 | 断言 |
| ---: | --- | --- |
| 26 | `test_usage_restrictions_present` | 显式筛选规则存在且自洽 |
| 27 | `test_excluded_records_are_abnormal` | 排除的必须是异常行 |
| 28 | `test_residual_continuity_gap_declared` | 缺口必须声明 |
| 29 | `test_synthetic_rows_in_exclusion_list` | 12 条合成行在排除清单 |

### 9.5 修复5：非交易日诊断（4 项）

| # | 测试 | 断言 |
| ---: | --- | --- |
| 30 | `test_non_trading_date_filled_for_stock` | **A 股实际填充** |
| 31 | `test_non_trading_date_not_applicable_for_bond` | 债券不适用 |
| 32 | `test_non_trading_date_not_applicable_for_hk` | 港股不适用 |
| 33 | `test_non_trading_is_proxy_anomaly_not_official` | 只能标代理异常 |

### 9.6 逐项质量检查真实函数测试（10 项）

每项都用构造数据**真实调用 `audit_row_quality()`** 验证：

| # | 测试 | 构造场景 |
| ---: | --- | --- |
| 34 | `test_check_illegal_date` | `"2020-01-02"` 格式错误 |
| 35 | `test_check_duplicate_date` | 同一日期出现两次 |
| 36 | `test_check_close_zero` | `close=0.0` |
| 37 | `test_check_high_lt_low` | `high=90 < low=110` |
| 38 | `test_check_ohlc_inconsistent` | `high=95 < close=100` |
| 39 | `test_check_volume_negative` | `volume=-1.0` |
| 40 | `test_check_change_inconsistent` | 价差 10 但 `change=1.0` |
| 41 | `test_check_change_pct_inconsistent` | 涨幅 10% 但 `change_pct=1.0` |
| 42 | `test_check_extreme_jump` | 100 → 200（+100%） |
| 43 | `test_check_repeated_price_run` | 连续 6 日同价 |

### 9.7 数据保护（11 项）

| # | 测试 | 断言 |
| ---: | --- | --- |
| 44 | `test_raw_rows_unchanged` | 55,942 行不变 |
| 45 | `test_index_daily_unchanged` | 50,603 行 + 指纹不变 |
| 46 | `test_raw_record_unchanged` | `raw_record_json`/sha256 自洽 |
| 47 | `test_evidence_unchanged` | 34 份证据 SHA256 不变 |
| 48 | `test_integrity_and_fk` | integrity=ok，fk=0 |
| 49 | `test_isolation_kept` | 六张 `tr_` 表与 `index_daily` 隔离 |
| 50 | `test_synthetic_rows_preserved` | 12 条疑似合成行保留 |
| 51 | `test_gates_closed` | 四项门禁关闭 + 准入 0 |
| 52 | `test_baseline_recorded` | 审计基线正确 |
| 53 | `test_self_check_all_pass` | 自校验全部通过 |
| 54 | `test_no_vacuous_assertion` | 无恒真断言（AST 检查） |

### 9.8 分类合计核对

| 分类 | 项数 |
| --- | ---: |
| 9.1 连续性判定 | 9 |
| 9.2 判级优先级 | 12 |
| 9.3 无效前值 | 4 |
| 9.4 用途限制 | 4 |
| 9.5 非交易日诊断 | 4 |
| 9.6 逐项质量检查 | 10 |
| 9.7 数据保护 | 11 |
| **合计** | **54** |

**与 `pytest tests/test_3b6_2_3_1_2_1_boundary.py --collect-only` 输出的
`54 tests collected` 完全一致。**

---

## 10. 实际执行 vs 静态检查

| 类型 | 内容 |
| --- | --- |
| **实际执行** | 12 个候选真实审计（55,942 行）；**54 项边界专项 + 41 项原始专项 = 95 项**真实调用函数；数据库完整性检查；SHA256 真实计算；**全量 3068 项** |
| **静态检查** | 判级优先级规则定义；连续性判定规则表 |

**所有结论均有实际执行支撑。**
