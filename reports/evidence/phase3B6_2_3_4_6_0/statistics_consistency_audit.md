# 一致性审计报告（阶段3B-6.2.3.4.6.0.6）

**输入 HEAD**：`a0e4912f3283709010289abe88eaaed8635942ca`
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

## 四、全文件扫描

| 可疑片段 | replay 文件 | JSON 日志 | Markdown |
| --- | --- | --- | --- |
| `attempts 9–11` | 无 | 无 | 无 |
| `attempts 9-11` | 无 | 无 | 无 |
| `第10条历史` | 无 | 无 | 无 |
| `第11条历史` | 无 | 无 | 无 |
| `11 次独立请求` | 无 | 无 | 无 |
| `total_request_count=11` | 无 | **残留** | 无 |

> `determined` 仅出现在 `forbidden_use` 的禁止语句中，属正确用法。

## 五、结论

| 项 | 结果 |
| --- | --- |
| 统计口径 | **9 / 8 / 1 / null / unknown** |
| 日志必需字段 | **两份均 14/14 完整** |
| HEAD 有效性 | **40 位 SHA** |
| EXIT_CODE | **0 / 0** |
| COLLECTED 自洽 | **42 / 580** |
| original_search_at 旧描述 | **已清除** |
| 记录结构声明 | **9 / 8 / 1 明确** |

