# 阶段3B-6.2.3.3 数据保护与 SHA256 核验报告

**基线 HEAD**：`6e97e5ef43ac9aae96f4f25c140851bc323d3e67`
**本轮修订**：3B-6.2.3.3.1
**核验时间**：本阶段审计脚本运行时刻（见 `candidate_matrix.json` 的 `generated_at`）

---

## 1. 数据库基线核验

| 项 | 基线期望 | 实测 | 结果 |
| --- | ---: | ---: | --- |
| `tr_index_daily_raw` | 55,942 | **55,942** | ✅ |
| `index_daily` | 50,603 | **50,603** | ✅ |
| `market_calendar_day` | 9,130 | **9,130** | ✅ |
| `index_publication_calendar` | 0 | **0** | ✅ |
| `cal_source` | 7 | **7** | ✅ |
| SSE 日历 | 1,096 | **1,096** | ✅ |
| SZSE 日历 | 8,034 | **8,034** | ✅ |
| `H20184` `2013-06-28` close | 0.0 | **0.0** | ✅ |
| `index_daily` 指纹 | `dbbd07c1…f1e61f6` | **完全一致** | ✅ |
| `integrity_check` | ok | **ok** | ✅ |
| `foreign_key_check` | 0 | **0** | ✅ |

### 1.1 index_daily 指纹

```
dbbd07c1339e99f27b0aeadb43eb56848776dbbad97f3fb7b9748bbd2f1e61f6
```

计算方式：按 `(index_code, trade_date, close, quality_status)` 排序后
逐行 `"%s|%s|%s|%s\n"` 拼接做 SHA256。**与基线完全一致。**

### 1.2 evidence_basis 分布

| 值 | 数量 |
| --- | ---: |
| `official_daily_verified` | 8,034 |
| `derived_open` | 727 |
| `derived_weekend` | 267 |
| `officially_announced_closed` | 102 |

与 3B-6.2.3.2.1.2.1.1 封板状态一致，**未被本阶段改动**。

---

## 2. 原始证据 SHA256 核验

### 2.1 三组证据全部通过

| 证据组 | 份数 | SHA 不匹配 | 缺失 | 结果 |
| --- | ---: | ---: | ---: | --- |
| 本轮 56 份官方响应 | 56 | 0 | 0 | ✅ |
| 深交所 264 份月度响应 | 264 | 0 | 0 | ✅ |
| 原有 34 份证据 | 34 | 0 | 0 | ✅ |
| **合计** | **354** | **0** | **0** | ✅ |

### 2.2 56 份官方响应清单（节选）

完整清单见 `reports/phase3B6_2_3_3_evidence_manifest.json`。

| 类别 | 份数 | 说明 |
| --- | ---: | --- |
| `basic_*` | 12 | 指数基本信息 |
| `full_*` | 12 | 全量历史行情 |
| `year_H00300_*` | 23 | 逐年分段（2004–2026） |
| `fill_*` | 6 | 起点填充实验 |
| `page_*` | 3 | 分页参数实验 |
| **合计** | **56** | — |

**全部 SHA256 与 `request_manifest.json` 记录一致，且本轮未重新抓取任何文件。**

### 2.3 264 份深交所响应

`reports/evidence/phase3B6_2_3_2_1_1/szse_monthly/*.json`，
按 `szse_monthly_index.json` 中记录的 SHA256 逐份核验，**264/264 通过**。

### 2.4 34 份原有证据

从数据库表 `tr_evidence_files` 读出的 `relative_path` + `sha256` 逐份核验，
**34/34 通过**。

---

## 3. 本阶段的写入行为

| 操作类型 | 次数 | 说明 |
| --- | ---: | --- |
| 网络请求 | **0** | 全部复用 3B-6.2.3.2.2.0 已保存的原始响应 |
| 数据库写（INSERT/UPDATE/DELETE） | **0** | 所有连接以 `mode=ro` 只读打开 |
| 原始证据文件修改 | **0** | 只读，SHA256 事后复核一致 |
| 业务表结构变更 | **0** | 无迁移 |
| 新落盘文件 | 见 §4 | 仅报告、JSON、测试、脚本 |

**代码级只读保证**：`_exchange_calendar_open_days()` 与审计脚本的所有
数据库连接均使用 `"file:...?mode=ro"` + `uri=True`。
专项测试 `test_config_database_opened_readonly` 用 `inspect.getsource`
直接检查该函数的连接方式。

---

## 3.5 本轮（3B-6.2.3.3.1）的写入行为

| 操作类型 | 次数 | 说明 |
| --- | ---: | --- |
| 网络请求 | **0** | 复用已有原始响应 |
| 数据库写 | **0** | 全部 `mode=ro` 只读 |
| 原始证据修改 | **0** | SHA256 复查一致 |
| 业务表结构变更 | **0** | 无迁移 |
| `H20184` 零值修改 | **0** | 仍为 0.0 |

**本轮新增只读函数** `verify_placeholder_anchor_isolation()`，
仅做内存态诊断计算，不落盘、不入库。

**本轮未修改任何已封板文件**（`app/fund/calendar_layer.py`、
`scripts/audit_3b6_2_3_2_2_0_publication.py`、全部历史报告均原样保留）。

## 4. 本阶段新增文件（不覆盖任何既有文件）

| 文件 | 类型 |
| --- | --- |
| `app/fund/research/tr_history_quality.py` | 新增只读模块 |
| `scripts/audit_3b6_2_3_3_tr_quality.py` | 新增审计脚本 |
| `tests/test_3b6_2_3_3_tr_quality.py` | 新增专项测试（83 项） |
| `tests/test_3b6_2_3_3_1_semantics_fix.py` | 新增专项测试（3B-6.2.3.3.1，56 项） |
| `reports/phase3B6_2_3_3_design.md` | 新增 |
| `reports/phase3B6_2_3_3_data_quality_report.md` | 新增 |
| `reports/phase3B6_2_3_3_return_calculation_report.md` | 新增 |
| `reports/phase3B6_2_3_3_point_in_time_report.md` | 新增 |
| `reports/phase3B6_2_3_3_candidate_matrix.md` | 新增（人读） |
| `reports/phase3B6_2_3_3_candidate_matrix.json` | 新增（机器可读） |
| `reports/phase3B6_2_3_3_evidence_manifest.json` | 新增（SHA256 清单） |
| `reports/phase3B6_2_3_3_data_protection_report.md` | 新增（本文件） |
| `reports/evidence/phase3B6_2_3_3/pytest_*.txt` | 新增日志 |
| `CHANGELOG.md` | **追加**（不改动历史条目） |

**未修改任何已封板阶段的文件：**
`app/fund/calendar_layer.py`、`scripts/audit_3b6_2_3_2_2_0_publication.py`、
`reports/phase3B6_2_3_2_2_0*`、`reports/phase3B6_2_3_2_1*` 全部保持原样。

---

## 5. 数据保护结论

| 项 | 结果 |
| --- | --- |
| 5 张核心表行数 | ✅ 全部与基线一致 |
| `index_daily` 指纹 | ✅ 完全一致 |
| `H20184` 零值 | ✅ 原值 0.0 保留，未插值未修正 |
| 354 份证据 SHA256 | ✅ 全部通过 |
| `integrity_check` | ✅ ok |
| `foreign_key_check` | ✅ 0 |
| 网络请求 | ✅ 0 次 |
| 数据库写入 | ✅ 0 次 |
| 已封板文件改动 | ✅ 0 个 |

> **本阶段全程只读。未出现任何数据保护差异。**
