# 一致性审计报告（阶段3B-6.2.3.4.6.0.8.2）

**输入 HEAD**：`ccd20fffc9e6030f3a3c73b605c3950739ff9bf1`
**生成时间**：2026-12-08T19:46:35.161800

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

> 以下所有数值**由 `scripts/build_section2.py` 从两份正式日志**> **逐字段原样转录**，不手工填写。

### 2.1 十四项必需字段核验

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

**两份日志 14 项必需字段全部非空。**

### 2.2 关键值与日志逐字段一致性

| 项 | special（专项） | related（相关历史） |
| --- | --- | --- |
| HEAD | 4a3b297594d3c7eace9801ae59cc2a814839be9d | 4a3b297594d3c7eace9801ae59cc2a814839be9d |
| EXIT_CODE | 0 | 0 |
| COLLECTED | collected 69 items | collected 607 items |
| passed | 69 | 607 |
| failed | 0 | 0 |
| skipped | 0 | 0 |
| deselected | 0 | 0 |
| error | 0 | 0 |
| START | 2026-12-08T20:06:12.788160 | 2026-12-08T20:06:24.660241 |
| END | 2026-12-08T20:06:24.195938 | 2026-12-08T20:08:34.768550 |

**两份日志 HEAD**：special `4a3b297594d3c7eace9801ae59cc2a814839be9d`；related `4a3b297594d3c7eace9801ae59cc2a814839be9d`。

**专项 69 项 / 相关历史 607 项，EXIT_CODE 0 / 0。**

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

### 4.1 当前有效字段（不允许出现结论性旧值）

判定规则：**只有肯定性统计结论才算残留**。位于否定/禁止语境中的旧值属于「禁止用途说明」，不计入残留。

| 字段 | 命中片段 | 语境分类 | 判定 |
| --- | --- | --- | --- |
| `coverage_statement` | 无 | — | **clean** |
| `known_limitations` | 无 | — | **clean** |
| `count_semantics` | 无 | — | **clean** |
| `decomposition_basis` | 无 | — | **clean** |
| `attempt_count_note` | 无 | — | **clean** |
| `statistics_current` | `determined` | negation | **非残留**（否定语境） |
| `evidence_boundary` | 无 | — | **clean** |

> **当前有效字段无结论性旧值残留。**
>
> `statistics_current.boundary_rule` 中的 `determined` 出现在「**不得**用复核证据把历史总数从 unknown 升级为 determined」这一**否定性禁止语句**中，
> 其句义是「禁止把状态设为 determined」，**不是当前的统计结论**，故判定为 **negation**，不计入残留。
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

### 4.5 `determined` 的真实出现位置与语境

**判定方法**：不使用固定字符窗口。对每处 `determined` 取所在**完整句子**（以 `。` `；` `\n` 切分），在句内检索否定词（不得 / 不能 / 禁止 / 严禁 / 不应 / 切勿 / 不可）。句内含否定词 → `negation`；位于 `history_corrections` → `history`；位于 `forbidden_use` → `forbidden_use`；以上皆非 → `assertion`（即肯定性统计结论）。

| # | 文件 | 字段路径 | 语境分类 | 判定依据 |
| --- | --- | --- | --- | --- |
| 1 | `official\_source\_search\_log.` | `statistics_current.boundary_rule` | **negation** | 所在句子含否定词：不得 |
| 2 | `official\_source\_search\_log.` | `history_corrections[1].wrong_conclusion` | **history** | 位于 history_corrections 的历史错误结论中 |
| 3 | `official\_source\_search\_log.` | `history_corrections[2].wrong_conclusion` | **history** | 位于 history_corrections 的历史错误结论中 |
| 4 | `api\_replay\_trace\_evidence.j` | `statistics_impact.forbidden_use[2]` | **forbidden_use** | 位于禁止用途说明中 |

**逐条上下文原文**：

1. `statistics_current.boundary_rule` → **negation**

   > 因此不得用复核证据把历史总数从 unknown 升级为 determined。

2. `history_corrections[1].wrong_conclusion` → **history**

   > 拆为 11 条独立请求，total_request_count=11/determined

3. `history_corrections[2].wrong_conclusion` → **history**

   > 保留 11/11/0/11/determined，并用复核 trace ID 佐证

4. `statistics_impact.forbidden_use[2]` → **forbidden_use**

   > 把原始检索的 total_request_count_status 设为 determined

**统计**：共 4 处 `determined`，其中 `negation` 1 处、`history` 2 处、`forbidden_use` 1 处、**`assertion` 0 处**。

> **没有任何一处 `determined` 属于肯定性统计结论。**
> `boundary_rule` 中的那处虽位于「当前有效字段」内，但其句义是否定性的禁止语句，**不构成当前统计结论**。

### 4.6 分类判定小结（与 4.1、4.5 一致）

| 类别 | 字段 | 命中 | 数量 | 判定 |
| --- | --- | --- | ---: | --- |
| **当前有效字段（结论性）** | 顶层五项 + 各说明字段 | 无 | **0** | **clean** |
| **否定性语境** | `statistics_current.boundary_rule` | `determined` | 1 | **非残留**（禁止语句） |
| **历史修正留痕** | `history_corrections[1]` / `[2]` | `total_request_count=11`、`determined` | 2 | **允许**（设计内） |
| **禁止用途说明** | `forbidden_use` | `determined` | 1 | **允许**（反例） |

> **三节结论一致**：
> - §4.1 判定「当前有效字段无结论性残留」；
> - §4.5 逐条列出 4 处 `determined`，`assertion` 为 0；
> - §4.6 汇总同口径，当前有效字段 clean。
>
> `total_request_count=11` 仍**仅作为历史修正留痕**存在于
> `history_corrections`，**不得删除**。
## 五、结论

| 项 | 结果 |
| --- | --- |
| 统计口径 | **9 / 8 / 1 / null / unknown** |
| 当前有效字段旧值残留 | **无** |
| 历史修正留痕 | **保留 4 条，含旧值属设计内** |
| 日志必需字段 | **两份均 14/14 完整** |
| HEAD 有效性 | **40 位 SHA** |
| EXIT_CODE | **0 / 0** |
| COLLECTED 自洽 | **见 2.2 节真实值** |
| original_search_at 旧描述 | **已清除** |
| 记录结构声明 | **9 / 8 / 1 明确** |

