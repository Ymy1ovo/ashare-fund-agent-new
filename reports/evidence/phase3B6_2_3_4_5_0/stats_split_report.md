# 统计口径拆分修正报告（阶段3B-6.2.3.4.5.0.1）

**输入 HEAD**：`e36f95ff95d82021e60078748570b151b9d11126`
**生成时间**：2026-12-07T17:15:56.216695

---

## 一、问题定位

上一轮 `funds_with_index_code_known` 的计算使用了错误的字段：

```python
# 错误（4.5.0）
s["funds_with_index_code_known"] = sum(
    1 for f in funds if f.get("benchmark_index_identity_known"))
```

这会把「官方指数库能建立名称↔代码映射」当成「基金合同指定了代码」，
导致 050002 被错误计入。

| 位置 | 错误表现 |
| --- | --- |
| JSON | `funds_with_index_code_known = 2`（应为 1） |
| Markdown | 全局统计仍写 1（与前一轮 JSON 不同步） |
| CHANGELOG | 记载「指数代码已知基金数 1→2」（同一错误） |

## 二、三个独立统计口径

| 统计项 | 定义 | 计算依据 | 当前值 |
| --- | --- | --- | ---: |
| `funds_with_index_identity_known` | 基准所指指数名称与官方指数身份映射已获足够证据确认 | `benchmark_index_identity_known == true` | **2** |
| `funds_with_index_code_known` | 基金官方合同或其他合规官方原文**明确写出**具体指数代码 | `contract_specifies_index_code == true` | **1** |
| `funds_with_return_type_known` | 基金官方原文明确指定价格/全收益/净收益口径 | `benchmark_return_type_known == true` | **0** |

**单调性**：身份映射已知 **2** ≥ 合同代码已知 **1** ≥ 收益口径已知 **0**，满足。

## 三、逐基金依据

| 基金 | 身份映射 | 合同指定代码 | 合同指定收益口径 | 依据 |
| --- | --- | --- | --- | --- |
| 001938 | ✅ true | ✅ **true** | ❌ false | 合同 p52 原文给出 `000906` / `H11009` |
| 050002 | ✅ true | ❌ **false** | ❌ false | 6 份原文均未出现任何指数代码 |

**其他 13 只基金未设置 `contract_specifies_index_code` 字段**，
不虚构 true/false，避免制造无依据的记录。

## 四、文档同步

| 文档 | 变更 |
| --- | --- |
| `fund_coverage_matrix.md` | 全局统计改为三项分列，新增「1b. 三项指数统计的口径定义」 |
| `priority_recommendation.md` | G002 描述改写 + 新增「下一项实际可执行的证据获取任务：G004 / 161005」 |
| `CHANGELOG.md` | 修正 4.5.0 阶段错误记录，追加本阶段记录 |

## 五、优先级不变

| 缺口 | 优先级 | 状态 |
| --- | --- | --- |
| G002（050002） | **P1** | **unresolved** |
| G004（161005） | **P1** | **unresolved** |

**仅工作顺序调整**：G004 因有明确可执行的检索动作排在前面，
**不改变 G002、G004 的 P1 等级**。

## 六、保护

| 项 | 结果 |
| --- | --- |
| 050002 六份 DOCX | 未改动 |
| 中证指数三份 JSON | 未改动（未重新请求 API） |
| 001938 五份已验收 PDF | 未改动 |
| 191 份历史原始文件 | 未改动 |
| 12 份新增历史归档 | 未改动 |
| 7 个规范化版本 / 1 个事件 | 未修改 |
| 数据库 | 未写入 |
| 其他基金证据 | 未修改 |
| 门禁 | 未开放 |

## 七、门禁

`ready_for_backtest` / `ready_for_formal_ranking` / `benchmark_fully_reproducible` **继续保持 false**。

