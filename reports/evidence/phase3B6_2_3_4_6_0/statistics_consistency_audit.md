# 统计全链路一致性审计报告（阶段3B-6.2.3.4.6.0.5）

**输入 HEAD**：`a5329da1156b09caaac102658cb6b95f3dea49d9`
**生成时间**：2026-12-08T15:38:43.012242

---

## 一、唯一统计口径

| 字段 | 值 | 语义 |
| --- | ---: | --- |
| `attempt_count` | **9** | 原始记录对象数量，**不是** HTTP 请求总数 |
| `independent_record_count` | **8** | 第 1–8 条，各有独立 URL 与 HTTP 状态 |
| `grouped_batch_count` | **1** | 第 9 条，站内 API 合并批次 |
| `total_request_count` | **null** | 无法确定 |
| `total_request_count_status` | **unknown** | 缺乏同期原始执行证据 |

## 二、JSON 顶层与 statistics_current 一致性

| 字段 | 顶层 | statistics_current | 一致 |
| --- | ---: | ---: | --- |
| `attempt_count` | 9 | 9 | **是** |
| `independent_record_count` | 8 | 8 | **是** |
| `grouped_batch_count` | 1 | 1 | **是** |
| `total_request_count` | null | null | **是** |
| `total_request_count_status` | unknown | unknown | **是** |

## 三、说明字段逐项清理结果

| 字段 | 旧值片段 | 是否残留 |
| --- | --- | --- |
| `coverage_statement` | `11 次独立请求` | **已清除** |
| `coverage_statement` | `合计 11` | **已清除** |
| `known_limitations` | `无合并批次` | **已清除** |
| `known_limitations` | `第 9–11 条` | **已清除** |
| `count_semantics` | `= 11` | **已清除** |
| `decomposition_basis` | `第 9–11 条` | **已清除** |

## 四、历史错误结论标注

| 版本 | 旧错误结论 | 修正于 |
| --- | --- | --- |
| `3B-6.2.3.4.6.0.1` | 标题与覆盖声明写成「9 次独立请求」 | `3B-6.2.3.4.6.0.2` |
| `3B-6.2.3.4.6.0.2` | 拆为 11 条独立请求，total_request_count=11/determined | `3B-6.2.3.4.6.0.4` |
| `3B-6.2.3.4.6.0.3` | 保留 11/11/0/11/determined，并用复核 trace ID 佐证 | `3B-6.2.3.4.6.0.4` |
| `3B-6.2.3.4.6.0.4` | coverage_statement / known_limitations / count_semantics 三字段 | `3B-6.2.3.4.6.0.5` |

> 历史错误结论保留在 `history_corrections` 中，**明确标注为旧版错误及其修正原因**，不作为当前结论。

## 五、Markdown 报告一致性

| 项 | 值 | 结论 |
| --- | ---: | --- |
| 主表记录数 | 9 | **正确** |
| 第 9 条标注合并批次 | 是 | **正确** |
| 是否存在第 10/11 条 | 否 | **正确** |

## 六、复核证据边界

| 字段 | 值 |
| --- | --- |
| `purpose` 含「复核重发」 | **是** |
| `purpose` 声明「不是原始历史检索记录」 | **是** |
| `supports_independent_count` | **False** |
| `affected_scope` | **replay_only** |
| `forbidden_use` 条数 | **4** |
| 复核 trace ID 数 | 3（互不相同） |

> **复核 trace ID 不参与历史请求总数推导。**

## 七、全文件扫描结果

对 JSON 全字段扫描 `11` / `9–11` / `9-11` / `determined` / `独立请求` / `无合并批次`：

| 命中位置 | 判定 |
| --- | --- |
| `input_head` 中的 `11` | 无关（SHA 字符） |
| 第 8 条 URL 中的 `1107536` | 无关（公告编号） |
| 第 8 条 note 中的 `20260011` | 无关（PDF 编号） |
| `decomposition_basis` 中「8 条独立请求记录」 | **正确表述** |
| `coverage_statement` 中「8 条可确认的独立请求记录」 | **正确表述** |
| `statistics_current.boundary_rule` 中「三次独立请求」 | **正确表述**（指复核） |
| `history_corrections` 中的 `11` | **旧版错误标注**，符合保留要求 |

**当前有效结论中无残留的 11 次独立请求统计。**

## 八、结论

| 项 | 结果 |
| --- | --- |
| JSON 顶层五项 | **9 / 8 / 1 / null / unknown** |
| statistics_current 五项 | **完全一致** |
| coverage_statement | **已清除旧值** |
| known_limitations | **已清除旧值** |
| count_semantics | **已清除旧值** |
| decomposition_basis | **正确** |
| Markdown 主表 | **9 条，第 9 条 grouped** |
| Markdown 统计表 | **9 / 8 / 1 / null / unknown** |
| 复核证据边界 | **严格隔离，supports=false** |
| 历史错误标注 | **保留并说明修正原因** |

