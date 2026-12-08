# G002 缺口更新报告（阶段3B-6.2.3.4.5.0.2）

**输入 HEAD**：`e36f95ff95d82021e60078748570b151b9d11126`
**生成时间**：2026-12-07T15:53:31.651615

---

## 一、G002 更新前后

| 字段 | 更新前 | 更新后 |
| --- | --- | --- |
| `title` | 指数代码与收益口径未知 | **指数收益口径未知（指数身份已确认）** |
| `benchmark_index_identity_known` | `null` | **`true`** |
| `benchmark_return_type_known` | `null` | **`false`（保持未知）** |
| `status` | 无（unresolved） | **`unresolved`（不标记 resolved）** |
| `officially_solvable` | `false` | **`false`** |
| `solvable_basis_type` | `material_lacks_information` | **不变** |
| `priority` | P1 | **P1（不变）** |

## 二、050002 矩阵更新前后

| 字段 | 更新前 | 更新后 |
| --- | --- | --- |
| `benchmark_index_identity_known` | false | **true** |
| `benchmark_return_type_known` | false | **false（保持）** |
| `contract_specifies_index_code` | — | **false** |
| `contract_specifies_return_type` | — | **false** |
| `official_documents_count` | 6 | **6（不变）** |
| `evidence_status` | complete_official_formula | **不变** |
| `unresolved_items` | — | **2 项（代码/口径）** |

## 三、为什么 G002 不标记 resolved

G002 包含**两个独立子问题**：

1. **指数身份**（沪深300 对应哪个代码）→ **已解决**；
2. **合同指定收益口径**（合同用价格/全收益/净收益）→ **未解决**。

子问题 1 的解决**不能**推出子问题 2 成立。因此：

- `status` 保持 `unresolved`；
- `benchmark_return_type_known` 保持 `false`；
- 活动缺口仍为 13 条，活动 P0 仍为 0。

## 四、全局统计变化

| 统计项 | 值 | 变化 |
| --- | ---: | --- |
| `total_official_documents` | **208** | 不变（指数证据不计入基金文件数） |
| `funds_with_index_code_known` | **2** | 1 → 2 |
| `funds_with_return_type_known` | **0** | 不变 |
| `total_canonical_versions` | **10** | 不变 |
| `total_gaps` | **14** | 不变 |
| `resolved_gaps` | **1** | 不变 |
| `active_gaps` | **13** | 不变 |
| `active_p0_count` | **0** | 不变 |

## 五、门禁

`ready_for_backtest` / `ready_for_formal_ranking` / `benchmark_fully_reproducible` **继续保持 false**。

## 六、官方指数核验结果

| 代码 | 官方全称 | 自身收益类型 | 合同是否指定 |
| --- | --- | --- | --- |
| `000300` | 沪深300指数 | 价格 | **否** |
| `H00300` | 沪深300全收益指数 | 全收益 | **否** |
| `N00300` | 沪深300净收益指数 | 净收益 | **否** |

**第 3 层（基金合同指定口径）未确认，收益口径保持 unknown。**


## 七、证据等级升级（阶段3B-6.2.3.4.5.0.2）

| 候选 | 上一轮等级 | 本轮等级 | 依据 |
| --- | --- | --- | --- |
| `000300` 价格属性 | 强推断 | **官方直接确认** | 编制方案 p8「凡有样本除息，沪深300指数不予修正，任其自然回落」 |
| `H00300` 全收益 | 名称确认 | **名称直接确认**；税前为**公式对照推出** | p7 首句为并列句，不直接赋予；由全收益段不含「税后」对照得出 |
| `N00300` 净收益 | 名称确认 | **官方直接确认** | 编制方案 p7「**税后**开盘参考价格，**适用税率 10%**」 |
| 三者同样本同权重 | 弱推断 | **降级为有限结论** | 原文只写「分红处理不同」，未明文写同样本同权重 |

**官方编制方案已取得**：《沪深300指数编制方案》2023 年 9 月，16 页，
中文/英文各 1 份已归档，SHA256 已登记。

**注意**：H00300 / N00300 **无独立编制方案**（404），
三者共用同一份统一编制方案。

## 八、第 3 层结论不变

| 项 | 结论 |
| --- | --- |
| 合同是否指定代码 | **否**（6 份原文 0 命中） |
| 合同是否指定收益口径 | **否** |
| `benchmark_return_type_known` | **false** |
| G002 | **P1 / unresolved** |

**指数自身证据升级，不等于合同指定升级。**

## 九、证据引用精确核验（阶段3B-6.2.3.4.5.0.3）

**逐指数核验 p7/p8 原文的对应强度，发现上一轮有两处过度声称：**

| 项 | 上一轮 | 本轮修正 | 原因 |
| --- | --- | --- | --- |
| `H00300` 税前 | 标为 `official_direct` | **降级为 `derived_by_formula_contrast`** | p7 首句「税前、税后」是并列句，未说明哪个指数对应哪种；税前是由公式段对照推出 |
| 三者同样本同权重 | 标为 `official_direct` | **降级为 `not_directly_stated`** | 原文只写「区别在于分红处理」，未明文写同样本、同权重 |

**保持不变的结论**：000300 价格（p8 独立单列）、N00300 税后 10%（p7 逐字）、
六份文件时点均晚于三指数发布日、合同未指定代码与口径、三项统计 2/1/0。

