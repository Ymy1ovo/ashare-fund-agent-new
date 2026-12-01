# 阶段3B-6.2.3.2.2.0.2 发布状态修正报告版本标识与起点填充检测收口

> **本轮只做两件事：给旧报告打上 `SUPERSEDED` 标记；
> 把起点填充检测从 3 字段放宽为 7 字段全量严格比较。**
> 不重新抓取任何官方原始证据，不修改任何业务表。

**本轮任务基线 HEAD**：`51695559382ffd0edc21fdc9fdc8879f8ec799f0`
**上一阶段**：3B-6.2.3.2.2.0.1（历史行情记录与实际发布状态语义分离）

---

## 1. 任务1：旧报告版本标识

### 1.1 问题

`reports/phase3B6_2_3_2_2_0_publication_calendar_audit.md` 仍保留 3B-6.2.3.2.2.0.1 已纠正的结论：

| 旧报告原话 | 问题 |
| --- | --- |
| 「历史行情接口可作为 `published` 证据」 | 已被纠正：记录存在 ≠ 实际发布 |
| 12 只候选统一 **B 级** | 已被纠正：应拆为 A / A / D 三维度 |
| 「有官方行情记录，且已排除起点填充」→ `published` | 已被纠正：需官方逐日实际发布证据 |

### 1.2 处理方式

**保留原报告全文不删除**，在**最顶部**加醒目横幅，并在 7 处原结论位置加内联标记：

| 位置 | 处理 |
| --- | --- |
| 文件最顶部 | `SUPERSEDED` 横幅（失效结论表 + 正确结论 + 新报告路径） |
| 开头「结论」引用块 | 整段划线并标注已失效 |
| §1 核心问题表第 6 行 | 标注已失效 |
| §7.1 汇总表 | 表头前加标记：`证据等级 = B` 列失效 |
| §7.2 B 级说明 | 加标记：单一综合等级失效 |
| §9.1 三状态定义 | `published` 行划线标注失效 |
| §11.1 可行部分 | `标记 published` 行划线标注失效 |
| §14 最终判断 | 加标记：「有记录 = published」失效 |

### 1.3 仍然有效的部分（明确保留）

旧报告的**事实性发现**未被推翻，报告中已写明依然有效：

- 官方无独立发布日历端点（`trade-calendar` / `publish-calendar` 均 404）；
- `startDate` 起点填充会复制下一交易日数值伪造首条行情；
- 12 只指数均存在 `publishDate` 之前的回溯历史数据；
- 分页参数 `pageNum` / `pageSize` 被忽略；
- 接口无缺失语义，不能支撑 `confirmed_not_published`。

### 1.4 结构化 JSON 同步标记

`reports/phase3B6_2_3_2_2_0_publication_calendar_audit.json` 新增 `report_status`：

```json
{
  "status": "superseded",
  "marker": "SUPERSEDED",
  "superseded_by": "reports/phase3B6_2_3_2_2_0_1_publication_semantics_fix.md",
  "superseded_by_phase": "3B-6.2.3.2.2.0.1",
  "invalidated_conclusions": [ ... 4 条 ... ],
  "still_valid_findings": [ ... 5 条 ... ]
}
```

---

## 2. 任务2：起点填充检测强化

### 2.1 修复前（3 字段）

```python
same = (a.get("close") == b.get("close")
        and a.get("change") == b.get("change")
        and a.get("tradingVol") == b.get("tradingVol"))
return {"detected": same, ...}
```

**缺陷**：

| 缺陷 | 后果 |
| --- | --- |
| 只比 3 个字段 | `open`/`high`/`low`/`changePct` 不同也照样判填充 |
| 二值输出 | 只有 `True`/`False`，无法区分「没填充」和「证据不足」 |
| 缺失字段处理隐式 | `None == None` 为 `True`，缺失被当成「一致」放行 |
| 无证据说明 | 无法复核为什么判为填充 |

### 2.2 修复后（7 字段 + 三态）

比较字段：`open`、`high`、`low`、`close`、`change`、`changePct`、`tradingVol`

**判定规则（严格，不放宽）**：

| 情况 | 判定 |
| --- | --- |
| 任一字段 `different` | **`not_confirmed`** |
| 任一字段 `missing`（键不存在） | **`insufficient_fields`** |
| 任一字段无法解析/类型异常（`"abc"`、`""`、`True`、`[]`、`{}`、NaN） | **`insufficient_fields`** |
| 7 个字段全部为 `null` | **`insufficient_fields`** |
| 7 个字段全部一致，且至少 1 个有实值 | **`confirmed_start_padding`** |
| 记录不足 2 条 | **`insufficient_fields`** |

**两侧同为 `null` 计为一致但不算数值证据**；一侧 `null` 一侧有值 → `different`（不得放过）。

### 2.3 检测结果新增证据说明

```json
{
  "status": "confirmed_start_padding | not_confirmed | insufficient_fields",
  "detected": true,
  "padding_date": "20040101",
  "copied_from": "20041231",
  "fields_compared": ["open","high","low","close","change","changePct","tradingVol"],
  "field_comparison": {"close": {"verdict": "equal", "first_value": 1000.0, "second_value": 1000.0}, ...},
  "equal_fields": [...], "null_matched_fields": [...],
  "different_fields": [...], "missing_fields": [...], "unparseable_fields": [...],
  "evidence": "首条 20040101 与次条 20041231 的 7 个关键字段全部一致：...",
  "reason": "7 个关键字段全部一致"
}
```

### 2.4 `strip_padding()` 收紧

```python
def strip_padding(rows, info=None):
    info = info if info is not None else detect_start_padding(rows)
    if info.get("status") == "confirmed_start_padding":
        return rows[1:]
    return list(rows)
```

**只剔除 `confirmed_start_padding`**；`not_confirmed` 与 `insufficient_fields` 一律原样保留。

---

## 3. 三组已验证案例回归

| 案例 | 起点 | 复制自 | 判定 | 结果 |
| --- | --- | --- | --- | --- |
| 2005 元旦 | `20050101` | `20050104` | `confirmed_start_padding` | ✅ |
| 2024 元旦 | `20240101` | `20240102` | `confirmed_start_padding` | ✅ |
| 2024 周六 | `20240302` | `20240304` | `confirmed_start_padding` | ✅ |
| **真实交易日（对照）** | `20240102` | — | **`not_confirmed`** | ✅ 不误判 |

---

## 4. 12 只候选重新审计结果

**剔除数量没有变化：仍然是每只 1 条，共 12 条。**

| # | 代码 | 状态 | 填充日期 | 复制自 | 实值一致字段 | 两侧同为 null | 剔除 |
| ---: | --- | --- | --- | --- | --- | --- | ---: |
| 1 | `399997CNY02` | `confirmed_start_padding` | 20040101 | 20081231 | close, changePct, tradingVol | open, high, low, change | 1 |
| 2 | `H00012` | `confirmed_start_padding` | 20040101 | 20121231 | close, tradingVol | open, high, low, change, changePct | 1 |
| 3 | `H00016` | `confirmed_start_padding` | 20040101 | 20040102 | close, tradingVol | open, high, low, change, changePct | 1 |
| 4 | `H00300` | `confirmed_start_padding` | 20040101 | 20041231 | close, changePct, tradingVol | open, high, low, change | 1 |
| 5 | `H00905` | `confirmed_start_padding` | 20040101 | 20041231 | close, changePct, tradingVol | open, high, low, change | 1 |
| 6 | `H00906` | `confirmed_start_padding` | 20040101 | 20041231 | close, changePct, tradingVol | open, high, low, change | 1 |
| 7 | `H00922` | `confirmed_start_padding` | 20040101 | 20041231 | close, tradingVol | open, high, low, change, changePct | 1 |
| 8 | `H00942` | `confirmed_start_padding` | 20040101 | 20041231 | close, tradingVol | open, high, low, change, changePct | 1 |
| 9 | `H20184` | `confirmed_start_padding` | 20040101 | 20050104 | close, tradingVol | open, high, low, change, changePct | 1 |
| 10 | `H20539` | `confirmed_start_padding` | 20040101 | 20081231 | close, changePct, tradingVol | open, high, low, change | 1 |
| 11 | `H20930` | `confirmed_start_padding` | 20040101 | 20141114 | close, changePct, tradingVol | open, high, low, change | 1 |
| 12 | `N00012` | `confirmed_start_padding` | 20040101 | 20121231 | close, tradingVol | open, high, low, change, changePct | 1 |
| | **合计** | 12 confirmed / 0 not_confirmed / 0 insufficient | — | — | — | — | **12** |

### 4.1 为什么数量没有变化（逐条解释，不是强行维持）

严格要求 7 字段全部一致后，**剔除数量依然是 12**，原因是：

1. 这 12 条的 `open` / `high` / `low` 在**两侧都是 `null`**（该接口在这些历史区间本就不返回开高低价）；
2. `change` 在多数候选中两侧同为 `null`（`H00012`/`H00016`/`H00922`/`H00942`/`H20184`/`N00012`），其余候选两侧同为一个负数（如 `399997CNY02` 与 `H20539`）；
3. 关键点：**没有任何一条首条记录出现「一侧 null、另一侧有值」或「数值不等」**。

因此按新规则，它们仍满足「7 字段全部一致 + 至少 1 个实值一致」，判为 `confirmed_start_padding`。

### 4.2 严格化的实际效果

| 维度 | 旧实现 | 新实现 |
| --- | --- | --- |
| 本批数据剔除数量 | 12 | **12（未变）** |
| 能识别「仅 open/high/low/changePct 不同」的伪填充 | **否** | **是** |
| 能区分「没填充」与「证据不足」 | **否** | **是** |
| 缺失字段是否放宽门槛 | 是（`None==None`） | **否** |

> **本批数据没有出现需要靠新字段才能识破的伪填充，但检测能力已从「3 字段二值」升级为「7 字段三态」。** 这是能力升级，不是结果变化。

### 4.3 新增 JSON 字段

两个审计 JSON 均新增 `start_padding_recheck` 块，并逐候选写回：

- `candidates[].start_padding`：7 字段判定明细（含 `evidence`）；
- `candidates[].start_padding_detected`：布尔值（由 `status` 推导）；
- `candidates[].record_observation.start_padding_status`：三态之一。

**生成方式**：`scripts/regenerate_3b6_2_3_2_2_0_2_padding_audit.py` 只读取已保存的 56 份原始响应，**未发起任何网络请求**（`no_refetch: true`）。

---

## 5. 语义门禁（未改变）

| 结论 | 状态 |
| --- | --- |
| 12 只指数实际逐日发布状态 | **全部 `unknown`** |
| 无官方直接证据不得标记 `published` | ✅ 保持 |
| 无官方明确未发布证据不得标记 `confirmed_not_published` | ✅ 保持 |
| `tradeDate` 不是实际发布时间 | ✅ 保持 |
| `publishDate` 不能推导逐日发布状态 | ✅ 保持 |
| 交易所日历不能替代指数实际发布日历 | ✅ 保持 |
| 历史行情记录存在性与实际发布状态独立保存 | ✅ 保持 |
| T4 / T5 | **0 / 0** |

| 门禁 | 值 |
| --- | --- |
| `ready_for_research_analysis` | **true** |
| `ready_for_backtest` | **false** |
| `ready_for_formal_ranking` | **false** |
| `ready_for_3b6_2_3_1_series_build` | **false** |

---

## 6. 数据与原始证据保护

| 项 | 值 | 结果 |
| --- | --- | --- |
| SSE 日历 | **1,096** | ✅ |
| SZSE 日历 | **8,034** | ✅ |
| `market_calendar_day` | **9,130** | ✅ |
| `cal_source` | **7** | ✅ |
| `index_publication_calendar` | **0** | ✅ |
| `tr_index_daily_raw` | **55,942** | ✅ |
| `index_daily` | **50,603** | ✅ |
| `index_daily` 指纹 | `dbbd07c1…f1e61f6` | ✅ |
| `H20184` 异常零值 | **`0.0`** | ✅ |
| 深交所 264 份原始响应 SHA | **不变** | ✅ |
| 原有 34 份证据 SHA | **不变** | ✅ |
| 本轮 56 份官方响应 SHA | **不变（未重新抓取）** | ✅ |
| `integrity_check` | **ok** | ✅ |
| `foreign_key_check` | **0** | ✅ |
| `evidence_basis` 分布 | 102 / 267 / 727 / 8,034 | ✅ |

---

## 7. 修改文件清单

| 文件 | 类型 |
| --- | --- |
| `scripts/audit_3b6_2_3_2_2_0_publication.py` | 修改（7 字段严格检测 + 三态 + strip 收紧） |
| `scripts/regenerate_3b6_2_3_2_2_0_2_padding_audit.py` | 新增（重算审计 JSON，不联网） |
| `tests/test_3b6_2_3_2_2_0_2_padding_and_supersede.py` | 新增（专项测试） |
| `reports/phase3B6_2_3_2_2_0_publication_calendar_audit.md` | 修改（SUPERSEDED 标记） |
| `reports/phase3B6_2_3_2_2_0_publication_calendar_audit.json` | 修改（`report_status` + 重算块） |
| `reports/phase3B6_2_3_2_2_0_1_publication_semantics_audit.json` | 修改（重算块） |
| `reports/phase3B6_2_3_2_2_0_2_padding_and_supersede_fix.md` | 新增（本报告） |
| `CHANGELOG.md` | 修改 |

---

## 8. 本轮不做什么

- 不重新抓取 56 份官方原始证据（无损坏）；
- 不修改 `index_publication_calendar` / `market_calendar_day` / `tr_index_daily_raw` / `index_daily`；
- 不把任何日期标记为 `published` 或 `confirmed_not_published`；
- 不进入下一阶段。

---

## 9. 测试结果

### 9.1 专项测试

| 项目 | 值 |
| --- | --- |
| 测试文件 | 9 个（3B-6.2.3.2.2.0 / .0.1 / .0.2 + 6 个日历文件） |
| 结果 | **302 passed / 0 failed / 0 skipped** |
| 日志 | `reports/evidence/phase3B6_2_3_2_2_0_2/pytest_special_output.txt` |

### 9.2 全量 pytest

| 项目 | 值 |
| --- | --- |
| `collected` | **3,483 items** |
| 结果 | **3,483 passed / 0 failed / 0 skipped / 1 warning** |
| 耗时 | 见日志末行（耗时随机器负载波动，不作为判定依据） |
| 日志 | `reports/evidence/phase3B6_2_3_2_2_0_2/pytest_full_output.txt` |

`collected 3483 items` 与 `3483 passed` 一致（上一轮 3,434 + 本轮新增 49 = 3,483）。

两份日志均来自**同一个最终 HEAD**（本轮提交前的最终工作树状态）。

### 9.3 本轮新增测试覆盖（49 项）

| # | 覆盖点 | 测试 |
| ---: | --- | --- |
| 1 | 旧报告 superseded 标记 | `test_old_report_marked_superseded` |
| 2 | 旧报告正确引用新报告 | `test_old_report_references_new_report` |
| 3 | 七个关键字段全部相同才判 confirmed | `test_seven_fields_all_equal_confirms_padding` |
| 4 | 任一关键字段不同不得判 confirmed | `test_any_different_field_is_not_confirmed`（4 参数） |
| 5 | 关键字段缺失返回 insufficient_fields | `test_missing_field_is_insufficient`（7 参数） |
| 6 | `strip_padding` 只删已确认填充 | `test_strip_padding_*`（4 项） |
| 7 | 原有三组填充案例继续通过 | `test_verified_padding_cases_still_pass`（3 参数） |
| 8 | 真实交易日起点不误判 | `test_real_trading_day_start_not_padding` |
| 9 | 12 只候选审计结果重新生成并与报告一致 | `test_twelve_candidates_reaudited` / `test_reaudit_matches_live_function` / `test_stripped_count_unchanged_vs_previous_round` |
| 10 | 数据库和原始证据保护 | `test_database_protection` / `test_evidence_count_and_sha_unchanged` / `test_index_daily_fingerprint` / `test_szse_and_original_evidence_sha_unchanged` |

**另有语义门禁测试**：`test_semantic_gates_unchanged`、`test_no_published_anywhere`、
`test_t4_t5_zero`、`test_gates_closed`、`test_old_json_marked_superseded`、
`test_changelog_records_report_version_fix`。

**测试全部调用真实函数/真实数据库/真实原始响应**，不检查报告文本结论。
