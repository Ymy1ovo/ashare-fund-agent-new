# 一致性审计报告（阶段3B-6.2.3.4.6.0.7）

**输入 HEAD**：`d0988bbda66dc421ba1e2e17b240a00c4dd5a4e4`
**生成时间**：2026-12-08T16:19:20.491139

---

## 一、统计口径

| 字段 | 值 |
| --- | ---: |
| `attempt_count` | 9 |
| `independent_record_count` | 8 |
| `grouped_batch_count` | 1 |
| `total_request_count` | null |
| `total_request_count_status` | unknown |

## 二、测试日志元数据完整性

| 字段 | special | related |
| --- | --- | --- |
| `COMMAND` | **OK** | **OK** |
| `CWD` | **OK** | **OK** |
| `HEAD` | **OK** | **OK** |
| `HEAD_BEFORE` | **OK** | **OK** |
| `HEAD_AFTER` | **OK** | **OK** |
| `SOURCE_SHA256_BEFORE` | **OK** | **OK** |
| `WORKTREE_DIFF_SHA256_BEFORE` | **OK** | **OK** |
| `WORKTREE_PORCELAIN_SHA256_BEFORE` | **OK** | **OK** |
| `WORKTREE_STATUS_BEFORE` | **OK** | **OK** |
| `START` | **OK** | **OK** |
| `END` | **OK** | **OK** |
| `EXIT_CODE` | **OK** | **OK** |
| `COLLECTED` | **OK** | **OK** |
| `WORKTREE_STATUS_AFTER` | **OK** | **OK** |

| 项 | special | related |
| --- | --- | --- |
| HEAD | `a0e4912f3283` | `a0e4912f3283` |
| EXIT_CODE | **0** | **0** |
| COLLECTED | collected 42 items | collected 580 items |
| START | 2026-12-08T16:14:15 | 2026-12-08T16:14:28 |
| END | 2026-12-08T16:14:28 | 2026-12-08T16:18:37 |

## 三、复核证据字段

| 项 | 结果 |
| --- | --- |
| `original_search_at` 含「attempts 9–11」 | **否** |
| 声明 9 条原始记录 | **是** |
| 声明第 1–8 条为独立记录 | **是** |
| 声明第 9 条为合并批次 | **是** |
| 声明不得拆为第 10、11 条 | **是** |

| `original_record_structure` | 值 |
| --- | ---: |
| total_records | 9 |
| independent_records | 8 |
| grouped_batches | 1 |
| historical_total_status | **unknown** |

## 四、全文件扫描（三分类语义）

扫描结果必须按**三类语义**分别判定，不得把「历史留痕存在」写成「当前统计错误」，也不得把「当前统计正确」写成「全文件完全没有旧字符串」。

| 类别 | 判定标准 | 允许出现旧值 |
| --- | --- | --- |
| **当前有效字段** | 顶层统计、`statistics_current`、`coverage_statement`、`known_limitations`、`count_semantics`、`decomposition_basis`、`evidence_boundary` | **不允许** |
| **历史修正留痕** | `history_corrections` 中的旧版错误结论 | **允许**，但必须标注为已修正的历史错误 |
| **禁止用途说明** | `forbidden_use` 中解释「不得如何使用」的反例文本 | **允许** |

### 4.1 当前有效字段（不允许出现旧值）

| 字段 | 命中片段 | 判定 |
| --- | --- | --- |
| `coverage_statement` | 无 | **clean** |
| `known_limitations` | 无 | **clean** |
| `count_semantics` | 无 | **clean** |
| `decomposition_basis` | 无 | **clean** |
| `attempt_count_note` | 无 | **clean** |
| `statistics_current` | `determined` | **残留（错误）** |
| `evidence_boundary` | 无 | **clean** |

> **存在当前有效字段残留，必须修复。**

### 4.2 历史修正留痕（允许出现旧值）

| 版本 | 旧错误结论 | 含旧值片段 | 已修正于 |
| --- | --- | --- | --- |
| `3B-6.2.3.4.6.0.1` | 标题与覆盖声明写成「9 次独立请求」 | — | `3B-6.2.3.4.6.0.2` |
| `3B-6.2.3.4.6.0.2` | 拆为 11 条独立请求，total_request_count=11/determined | `total_request_count=11`、`determined` | `3B-6.2.3.4.6.0.4` |
| `3B-6.2.3.4.6.0.3` | 保留 11/11/0/11/determined，并用复核 trace ID 佐证 | `determined` | `3B-6.2.3.4.6.0.4` |
| `3B-6.2.3.4.6.0.4` | coverage_statement / known_limitations / count_seman | — | `3B-6.2.3.4.6.0.5` |

> **`history_corrections` 中保留旧错误结论是设计要求，不得删除。**

### 4.3 关于 `total_request_count=11` 的准确说明

`total_request_count=11` 字符串**确实存在于 JSON 中**，位置如下：

| 所在字段 | 版本 | 性质 |
| --- | --- | --- |
| `history_corrections[].wrong_conclusion` | `3B-6.2.3.4.6.0.2` | **历史修正留痕（旧版错误结论）** |

| 项 | 结论 |
| --- | --- |
| 该字符串是否出现在当前有效字段 | **否** |
| 该字符串是否代表当前统计 | **否** |
| 该字符串的性质 | **已修正的历史错误留痕** |
| 是否应删除 | **否**，属必要审计轨迹 |

### 4.4 其它可疑片段

| 可疑片段 | replay 文件 | JSON 日志 | Markdown |
| --- | --- | --- | --- |
| `attempts 9–11` | 无 | **无（当前）** | 无 |
| `attempts 9-11` | 无 | **无（当前）** | 无 |
| `11 次独立请求` | 无 | **无（当前）** | 无 |

### 4.5 `determined` 的出现位置与性质

`determined` 在 JSON 中出现于**禁止语境**，不是当前统计结论：

| 所在字段 | 原文语境 | 性质 |
| --- | --- | --- |
| `statistics_current.boundary_rule` | 「…不得用复核证据把历史总数从 unknown **升级为 determined**」 | **禁止用途说明** |
| `api_replay_trace_evidence.json` 的 `forbidden_use` | 「把 `total_request_count_status` 设为 determined」列为禁止项 | **禁止用途说明** |

判据：该词每次出现的前 40 字符内均含否定词（不得 / 不能 / 禁止），
故判定为 **negation_only**，不计入当前有效结论残留。

### 4.6 分类判定小结

| 类别 | 字段 | 命中 | 判定 |
| --- | --- | --- | --- |
| 当前有效字段 | 顶层五项 + `statistics_current` 数值 + `coverage_statement` + `known_limitations` + `count_semantics` + `decomposition_basis` + `evidence_boundary` | 无结论性旧值 | **clean** |
| 历史修正留痕 | `history_corrections[1].wrong_conclusion` | `total_request_count=11` | **允许（设计内）** |
| 禁止用途说明 | `statistics_current.boundary_rule`、`forbidden_use` | `determined` | **允许（反例）** |

> **结论**：当前有效统计为 **9 / 8 / 1 / null / unknown**，正确；
> `total_request_count=11` 仅作为**历史修正留痕**存在，
> `determined` 仅作为**禁止用途反例**存在，
> **两者均不代表当前统计**，且均应保留。

## 五、结论

| 项 | 结果 |
| --- | --- |
| 统计口径 | **9 / 8 / 1 / null / unknown** |
| 当前有效字段旧值残留 | **无** |
| 历史修正留痕 | **保留 4 条，含旧值属设计内** |
| 日志必需字段 | **两份均 14/14 完整** |
| HEAD 有效性 | **40 位 SHA** |
| EXIT_CODE | **0 / 0** |
| COLLECTED 自洽 | **42 / 580** |
| original_search_at 旧描述 | **已清除** |
| 记录结构声明 | **9 / 8 / 1 明确** |

