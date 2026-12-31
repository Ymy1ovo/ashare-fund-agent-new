# P0-1A G1 治理台账与规则冻结报告

> **基准提交**：`036a0430fc84cf880061fdacb113a5c089d10660`（P0-1A 后续数据治理设计方案提交）  
> **依据文档**：`reports/P0_1A_DATA_QUALITY_GOVERNANCE_PLAN.md`  
> **执行阶段**：**G1 治理台账与规则冻结**（设计草案，不发布为生产规则；未进入 G2）  
> **编制日期**：2026-12-31  
> **规则版本草案**：`p0_1a_g1_governance_rules_v0.1-draft`（DRAFT，未发布/未接入生产）  
> **数据边界**：只基于已有 Stage 2A、Stage 2B 证据文件整理台账与规则；未重新采集、未访问外部接口、未批量抓取公告、未扩大 ETF 样本、未修改正式数据库、未修改质量阈值、未修改生产采集/策略/回测、未解除任何隔离、未开始 G2 官方证据裁决。

## 一、G1 执行摘要

G1 已建立覆盖 100 只 ETF 全部现有隔离异常的治理台账，并把四类异常统一到“**一个唯一标的-日案件（case） + 原始异常原因记录（reason records） + 跨类别关联关系**”的口径中，既保持 Stage 2B 原始证据不删不改，又避免 B/D 重叠重复计算。

| 口径 | 数值 | 与 Stage 2B 原始证据对账 |
| --- | ---: | --- |
| 唯一异常标的-日 / 治理案件数 | **1,377** | Stage 2B `quarantined_scope_dates = 1,377` |
| 异常原因记录数 | **1,853** | Stage 2B `quarantine_manifest_100.csv` 1,853 行 / `quarantine_entries = 1,853` |
| 案件中保留的原始原因记录合计 | **1,853** | 1,377 个案件的 `reason_record_count` 合计 1,853；每条原始原因码/规则/详情保存在案件 `original_reason_records_json` |
| 跨类别重叠案件（B ∩ D） | **278** | B 类 278 个零量缺失案件的同一标的-日同时触发 D 类 `SINGLE_SOURCE_DATE_MISSING_IN_SINA`，只建 1 个案件，不重复建独立 D 案件 |
| 无法对账的异常 | **0** | 分类计数、原因记录、原始行哈希、G2 清单案件数全部闭合 |

**案件分类结构（按 primary category）**：

| 类别/子类 | 独立案件数（唯一标的-日） | 原因记录数说明 |
| --- | ---: | --- |
| **A 类：新浪深市量额已知异常** | **99** | 每案件 3 条：`ZERO_VOLUME_ANOMALY`、`ZERO_AMOUNT_ANOMALY`、`ZERO_VOLUME_UNVERIFIED`，共 **297** 条 |
| **B 类：Baostock 状态冲突**（`SUSPENDED_STATUS_CONFLICT`） | **248** | 每案件 1 条 B 原因 + 1 条关联 D 单源缺失原因，B 原因 248 条 |
| **B 类：Baostock 停牌无交易**（`SUSPENDED_NO_TRADE_ISOLATED`） | **30** | 每案件 1 条 B 原因 + 1 条关联 D 单源缺失原因，B 原因 30 条 |
| **C 类：历史价格冲突（仅 close）** | **50** | 每案件 1 条 `PRICE_CONFLICT`，共 **50** 条 |
| **D 类：历史起点缺口**（`HISTORICAL_START_GAP`） | **939** | 每案件 1 条，共 **939** 条（7 只 ETF） |
| **D 类：窗口内非零交易缺失**（`SINGLE_SOURCE_DATE_MISSING_IN_SINA`，513050 11 日） | **11** | 每案件 1 条，共 **11** 条 |
| **案件合计** | **1,377** | 99 + 248 + 30 + 50 + 939 + 11 = **1,377** |
| 其中：B 类案件关联 D 窗口缺失（重叠，不另建独立 D 案卷） | 278（包含在 B 278 中） | 该 278 条计入 D 的 `SINGLE_SOURCE_DATE_MISSING_IN_SINA` 原因记录（D 原因共 289 = 278 重叠 + 11 独立） |

**关键口径等式（报告与台账共同遵守）**：
- **唯一标的-日 / 案件**：`1,377 = 99(A) + 248(B_status) + 30(B_no_trade) + 50(C) + 939(D_hist_start_gap) + 11(D_window_independent)`；278 个 B∩D 重合日不重复计入独立 D 案件。
- **原始异常原因记录**：`1,853 = 297(A：99×3) + 556(B：278×(1 条 B 原因 + 1 条 D 单源缺失关联原因)) + 50(C) + 939(D 起点缺口) + 11(D 窗口独立交易缺失)`。
- **D 类口径**：原因记录 `1,228 = 939(起点缺口) + 289(窗口缺失：278 与 B 重叠 + 11 独立交易缺失)`；D 独立案件 `950 = 939 + 11`；D 关联案件/唯一标的-日（含 B 重叠）`1,228 = 950 + 278`。**278 个重叠日不作为 278 个独立 D 缺失案件重复计算**；原始 `quarantine_manifest_100.csv` 的 1,853 条原因记录原样保留。
- **分类原因记录**：A `297`、B `278`（248 状态冲突 + 30 停牌无交易）、C `50`、D `1,228`（939 起点缺口 + 289 窗口缺失），合计 `1,853`；其中 D 窗口缺失 289 中 278 条与 B 的 278 条单源缺失原因记录是同一原始记录跨类归属，不能重复计为新的独立缺失案件。
- **当前证据等级与隔离状态**：所有 1,377 个案件当前均为 `current_evidence_grade = D`、`current_isolation_status = QUARANTINED_OPEN`，`allowed_for_formal_ingestion = NO`、`allowed_for_backtest = NO`；G1 未解除任何隔离。

## 二、交付物与证据索引

### 2.1 新增 G1 文件

| 文件 | 大小(字节) | SHA256 | 说明 |
| --- | ---: | --- | --- |
| `reports/evidence/p0_1a_g1/governance_cases.csv` | 2,985,768 | `80d090af58d8d576279f556483c628e17227c4e6b32b49a7c2db4ed898ab1969` | 1,377 个案件台账（39 列；含唯一 case_id、代码/日期/市场、类别/原因码、字段、双源原始值、原始哈希、等级、隔离状态、所需证据、建议步骤、原始原因记录） |
| `reports/evidence/p0_1a_g1/field_source_priority.csv` | 7,316 | `bde834fb80ae298f4395957d41b196ec2936eb8de399ad39ef506930472b0d77` | 15 条字段级来源优先级规则（FP-01~FP-15；含 A/B/C/D 分级条件与准入规则） |
| `reports/evidence/p0_1a_g1/g2_evidence_checklist.csv` | 7,476 | `1bbba621e59f3f6d62be4fdf178c4ab24da75a528cd516f779e20d7f57faf9ac` | G2 官方证据收集清单（9 组，案件数合计 1,377；含所需证据、优先官方渠道、验收标准、不可单独采信项） |
| `reports/evidence/p0_1a_g1/governance_summary.json` | 3,846 | `82dde7a5c81c14139d06595b9baf37e6a93f0b82da42ec102df990680c00f14e` | G1 统计口径、对账结果、原始可追溯性与文件哈希汇总 |
| `reports/evidence/p0_1a_g1/SHA256SUMS.txt` | 361 | `4b2ab7b86f8b7413e538b6b879835d0530f0aec47ad12561436c249e1675eca3` | 上述 4 个 G1 载荷文件 SHA256 清单 |

### 2.2 本轮使用的既有证据（只读引用，不修改）

- `reports/evidence/p0_1a_stage2b_100_shadow/quarantine_manifest_100.csv`：1,853 条原始隔离原因记录（1,377 唯一标的-日）；SHA256=`9fe8badfb3590060b438b64780542874a9d81a38a6cc52a3c6031c5a6922b14c`。
- `reports/evidence/p0_1a_stage2b_100_shadow/raw_manifest_100.csv`：236 个原始响应对象（其中 `group=main` 200 个：100 只 ×2 源）；SHA256=`3494725a2b4f409981a39fa9c580592d2e5aa657f83bbbd18a11cb02a0dbc2c7`。
- `reports/evidence/p0_1a_stage2b_100_shadow/stage2b_analysis_summary.json`：合并统计与四类异常总账；SHA256=`6c087aec766d670e83505eb6c02d75c11d0678c379a8822e0e69c6eb73da2c41`。
- Stage 2A/2B 原始响应归档：`reports/evidence/p0_1a_stage2a_50_shadow/raw_responses.tar.gz`（旧 50 只 112 对象）与 `reports/evidence/p0_1a_stage2b_100_shadow/raw_responses_new50.tar.gz`（新增 50 只 124 对象；SHA256=`e17c524a5ea3102e628d38945d25701008f727537bf9256963b3af39c5a59b4d`）。
- Stage 2B 专项明细：`focus_zero_anomalies_100_with_raw_sha.csv`（99 A 类）、`focus_suspension_100.csv`（248 B 状态冲突 +30 停牌无交易）、`focus_price_conflicts_100.csv`（50 C 类）、`focus_date_gaps_100.csv`（939 D 起点缺口 +289 D 窗口缺失）；用于交叉核对，未修改。
- `reports/P0_1A_DATA_QUALITY_GOVERNANCE_PLAN.md`：G1 设计依据，本轮已追加 G1 执行状态记录。

## 三、治理台账数据模型与可追溯规则

### 3.1 `governance_cases.csv` 字段与案件粒度

- **案件唯一性**：`case_id` 由“类别前缀 + 4 位序号”组成（`G1-A-0001`~`G1-A-0099`、`G1-B-0001`~`G1-B-0278`、`G1-C-0001`~`G1-C-0050`、`G1-DSG-0001`~`G1-DSG-0939`、`G1-DWM-0001`~`G1-DWM-0011`）；按类别、证券代码、交易日稳定排序。每个唯一 `(code, trade_date)` 对应 1 个案件，共 1,377。
- **核心字段**：`case_id`、`primary_category`、`associated_categories`、`overlap_flag`、`overlap_note`、`exchange`、`market`、`code`、`name`、`trade_date`、`source_cohort`、`is_stage2b_new`、`primary_reason_code`、`all_reason_codes`、`reason_record_count`、`rule_ids`、`involved_fields`、`field_priority_rule_ids`、`baostock_row_status`、`sina_row_status`、`baostock_raw_values_json`、`sina_raw_values_json`、`baostock_raw_sha256`、`sina_raw_sha256`、`baostock_raw_path`、`sina_raw_path`、`raw_archive_stage`、`raw_archive_ref`、`original_reason_records_json`、`current_evidence_grade`、`evidence_grade_rationale`、`current_isolation_status`、`allowed_for_formal_ingestion`、`allowed_for_backtest`、`g2_checklist_id`、`required_evidence`、`recommended_next_step`、`revision_policy_note`、`rule_version_draft`。
- **原始值保留**：`baostock_raw_values_json` 与 `sina_raw_values_json` 来自对应原始响应文件中的原始行字段（Baostock：date/code/open/high/low/close/preclose/volume/amount/adjustflag/tradestatus；新浪：date/open/high/low/close/volume/amount/postVol/postAmt）；若源响应文件中无该日期行，`*_row_status=MISSING`、`*_raw_values_json=null`，但仍记录该源原始响应文件的文件级 SHA256 与路径。**不为了填表而合成缺失源值**。
- **原始异常记录保留**：`original_reason_records_json` 完整保存该案件对应的每一条原始隔离记录 `{rule_id, reason_code, detail_json}`（原 `detail_json` 文本不重写）；1,853 条原始原因记录均被保存，未删除、未篡改、未因案件合并而丢弃。
- **双源原始哈希核对**：本轮对 `raw_manifest_100.csv` 中 200 个主批次原始响应文件（100 只 ×2 源）逐一重新计算文件 SHA256，200/200 与清单一致；1,377/1,377 个案件均带 `baostock_raw_sha256` 和 `sina_raw_sha256`（即使某一源当日无记录，原始响应文件级 SHA 仍存在）。Baostock 原始行存在 1,377/1,377；新浪原始行存在 149/1,377（A 99 + C 50），新浪缺失 1,228/1,377（B 278 + D 起点缺口 939 + D 窗口交易缺失 11），与 Stage 2B 日期缺失口径一致。

### 3.2 跨类别关联口径（防止重复计算）

- **B ∩ D 重叠（278 案件）**：这 278 个标的-日是 B 类零量状态冲突/停牌无交易，同时在新浪侧缺行，因此触发 `SINGLE_SOURCE_DATE_MISSING_IN_SINA`（D 类窗口缺失原因）。台账在同一案件中同时保留 B 原因与 D 单源缺失原因，`associated_categories = B;D_WINDOW_MISSING`、`overlap_flag = true`、`overlap_note` 明确标注；**不另建 278 个独立 D 案件**。
- **D 类独立案件 950 个**：939 个历史起点缺口（Baostock 有、Sina 首日前缺失）+ 11 个 `513050 2017-07-03~2017-07-17` 非零交易窗口缺失；均与 B 类无重叠。
- **原始原因记录不做人为合并**：原始 1,853 条记录原样保存在 `quarantine_manifest_100.csv` 与每个案件 `original_reason_records_json` 中；统计时通过“唯一标的-日案件”避免把 278 条重叠原因重复计为独立缺失案件，同时仍完整保留其原始记录数与关联关系。

### 3.3 分类核对表

| 类别/口径 | 唯一标的-日（案件） | 原始原因记录 | 涉及证券/范围 |
| --- | ---: | ---: | --- |
| A 类 | 99 | 297（99×3） | 26 只深市 ETF；8 个日期：2023-12-11(8)、12-12(12)、12-13(10)、12-14(17)、12-15(13)、12-18(14)、12-19(10)、2024-11-01(15) |
| B 类（状态冲突） | 248 | 248 条 B 原因 + 248 条 D 单源缺失关联 | 12 只；其中 `511020` 96 条（G2-B-01）；其他 11 只 152 条（G2-B-02） |
| B 类（停牌无交易） | 30 | 30 条 B 原因 + 30 条 D 单源缺失关联 | 18 只；其中 511580 6、510180 4、159901 3、159919 2 等 |
| C 类（仅 close 冲突） | 50 | 50 | 11 只；2015:3、2016:2、2017:17、2018:28；债券 35（511260 27、511010 6、511220 2） |
| D 类（历史起点缺口） | 939 | 939 | 7 只：512010 435、512070 256、159937 85、159938 56、513100 52、512500 46、511010 9 |
| D 类（窗口独立交易缺失） | 11 | 11 | 仅 513050，2017-07-03~2017-07-17 |
| **独立案件合计** | **1,377** | — | 本行相加：99+248+30+50+939+11=1,377 |
| 跨类别重叠（B∩D，不另计独立案件） | 278（在 B 278 中） | D 窗口缺失 289 中的 278 条 | 同一标的-日同时是 B 类零量缺失与 D 窗口缺失；D 窗口独立案件仅 11 |
| **全部 D 类原因记录** | D 独立案件 950 + 关联重叠 278（唯一关联标的-日 1,228） | **1,228 = 939 + 289** | D 不重复计独立案件：合计 950 个独立 D 案件 + 278 条已在 B 案件中的关联 |
| **原始原因记录合计** | — | **1,853** | 297(A)+556(B：278×2)+50(C)+939(D 起点)+11(D 窗口独立)=1,853 |

## 四、字段级来源优先级与 A/B/C/D 执行规则冻结

### 4.1 字段级来源优先级（`field_source_priority.csv`，15 条规则）

- **FP-01 `trade_date`**：官方交易日历 A；Baostock/新浪观测日期仅 B 交叉验证；不得补造交易日。
- **FP-02/03/04 `open/high/low`**：官方/授权 A；独立双源一致 B；冲突/结构非法 D；不得自动选源或跨源拼接。
- **FP-05 `close`（常规日期）** 与 **FP-06 `close`（2015–2018 已知冲突）**：官方/授权收盘价 A 优先；两个独立批准源一致仅为需产品负责人批准的 B 规则；已知 50 条冲突未取得官方/批准证据前一律 D 隔离；第三方腾讯等仅 C 级旁证；不得用复权价替代原始 close。
- **FP-07 `preclose`**：官方 A 或批准 B/官方事件公式；不能核验则 D，不得用前一行填补。
- **FP-08/10 `volume`/`amount`（常规日期）**：官方/授权 A；独立双源一致 B；冲突/零量异常 D。
- **FP-09/11 `volume`/`amount`（深市 8 个已知缺陷日期）**：新浪 `0/0` 字段亦为 D（不得视为真实零成交）；Baostock 正量额仅 C 级候选交叉验证，不得因抽检升级权威；须官方/授权 A 或完整供应商修复全量复核+独立验证+新规则批准，否则隔离或经批准排除。
- **FP-12 `tradestatus` / 停牌无交易**：官方交易状态/公告 A；Baostock 状态字段仅 C（除非批准规则）；新浪无状态字段为 D；零量平盘 `tradestatus=1/0` 未官方确认一律 D（含 B 248+30、511020 96）。
- **FP-13 `corporate_actions`**：官方公告原文 A；本地 `corporate_actions` 的 `official_confirmed` 为需原文复核的 B 级线索，`secondary/unverified` 为 C/D；不得编造原因。
- **FP-14 `listing_lifecycle`**：官方上市/终止/清盘/合并公告 A；Baostock `query_stock_basic` 元数据 B/C 线索；当前 `etf_pool` active 快照 C，不代表历史 universe；不得删除退市/清盘样本。
- **FP-15 `adjusted_derived`**：官方公司行动 + 批准公式生成并标 `derived`；当前规则不采集 qfq/hfq；不得用复权值掩盖原始 close 冲突。

### 4.2 A/B/C/D 证据评级执行标准（草案冻结）

| 等级 | 执行标准 | 允许用途 | 禁止/限制 |
| --- | --- | --- | --- |
| **A** | 交易所/监管/基金公司官方原文或官方/授权合规数据源；含可核验 URL/文件 ID、发布时间或真实采集时间、原文 SHA256、复核人 | 正式入库、官方裁决、strict PIT（满足 W28 可用性） | 需来源与授权审批；不能仅凭接口名称；正式解除须独立复核+产品负责人批准 |
| **B** | 两个独立（不同上游）批准源在冻结阈值内一致，或经产品负责人批准的官方规则推导；原始哈希/规则证据完整 | 经批准规则的正式候选；research_backtest 须披露 B 占比；strict PIT 仅限批准 B 规则 | 不得覆盖 A；不得用于未证实的 A/B 类缺陷；第三方非授权接口不能充当独立源 |
| **C** | 单一供应商/非官方第三方旁证（如腾讯公开接口）、历史覆盖不足无冲突、未核实的 secondary/unverified 线索 | 仅隔离/研究参考层；须特别批准且显式警告；不得进入正式合格集/strict PIT | 不能单独解除既有 D 冲突；升级须新增独立/官方证据并重审 |
| **D** | 冲突未解、缺失、零量平盘未确认、来源不明、需要推断、异常未裁决；无可靠 available_at 时须 `NULL` | 仅保存于 QUARANTINED_OPEN，允许人工/描述性审查 | **不得进入正式入库、合格数据集、回测或解除隔离**；只能通过证据流程升级 |

- 本轮 **1,377/1,377 案件当前均为 D、`QUARANTINED_OPEN`**；G1 不自动升格、不放行、不修改既有状态；W28 的 `availability_level` 仍作为独立 PIT 维度保留，与 `evidence_grade` 分列记录。
- 规则版本 `p0_1a_g1_governance_rules_v0.1-draft` 仅为草案，不发布为生产规则；任何采用须产品负责人按变更审批流程批准。

### 4.3 异常发现、取证、复核、批准、解除隔离、排除与重新打开流程

**状态机**：`DETECTED → CLASSIFIED → EVIDENCE_REQUIRED/EVIDENCE_COLLECTED → UNDER_REVIEW → {RESOLVED_RELEASE | RESOLVED_EXCLUDE | KEPT_QUARANTINED}`；出现新证据/修订/供应商勘误触发 `REOPENED`。

- **职责分离**：数据工程（发现/分类/取证/提交）→ 独立质量复核人（证据完整性、原始哈希、等级/规则符合性）→ 产品负责人（批准解除/排除/批量例外/规则版本）；任何人不得自审自批；G1 仅建立台账与规则，**不执行裁决、不批准解除、不进入 G2**。
- **解除隔离最低条件**（全部满足）：① 对应 G2 清单的最小官方/授权证据（A 级，或产品负责人批准的 B 规则）；② 原始原文/文件 URL/ID、公告或抓取时间、SHA256、复核人齐全；③ 同模式全量影响集评估完成（不能仅抽检单条后批量放行）；④ 规则版本批准且回归测试通过；⑤ 追加修订日志记录旧值/新值/证据/理由/批准；⑥ 无法满足则保持 `QUARANTINED_OPEN` 或由产品负责人批准 `RESOLVED_EXCLUDE`（保留排除计数与原记录）。
- **重新打开**：任何后到官方证据、供应商勘误、Tombstone/历史修订、复核抽查失败，均可将 `RESOLVED_*` 案件改为 `REOPENED` 并暂停相关发布；不得直接覆盖原结论。
- **证据链**：所有已收集证据（含未来 G2）须保存为不可变证据对象（原始文件/URL、获取时间、SHA256、来源级别、适用范围）；第三方摘要不能替代原始公告/数据文件。

### 4.4 修订规则：原始观测 / 裁决证据 / 经批准修订值三分离

- **第一层：原始供应商观测值（`raw_observation`，不可变）**：保留每次请求返回的原始 JSON 文件、文件级 SHA256、请求参数、查询时间；某源缺失某交易日时必须记录缺失而不是补造。本层任何字符不得被后续修订覆盖或删除。
- **第二层：官方或授权裁决证据（`adjudication_evidence`，追加）**：保存官方公告/官方或授权数据原文（URL/文件 ID、公告/生效时间、抓取时间、原文 SHA256、来源授权说明、证据等级、复核与批准记录）。只有该层达到对应 G2 清单要求的 A 级（或经批准 B 级）才可作为裁决依据；C 级第三方接口、搜索摘要、本地公司行动缓存、统计推断不得单独作为解除依据。
- **第三层：经审批后的修订值（`approved_revision`，追加式）**：当证据充分、独立复核和产品负责人批准后，通过**追加 revision 记录**纠正字段，**不得直接覆盖原值、不得跨来源静默拼接行情**。每条 revision 至少记录：`revision_id`、`case_id`、`row_key(code,trade_date)`、`field`、`old_value`（保留原源观测）、`new_value`（经批准修订）、`old_source_id/old_raw_sha256`、`evidence_id/official_raw_sha256`、`evidence_grade`、`reason_code`、`approved_by`、`approved_at`、`reviewer`、`rule_version`、`recorded_at`、`backfill_flag`、`tombstone_flag`。
- **查询语义**：历史版本与当前视图均由 revision 链重建；旧源观测保留可审计；如源方修订/Tombstone 参照 W28 §5.3.4 顺序（先按 cutoff/可用性/审批/冲突筛选，再按 revision 顺序，不提前排除 tombstone）；未获批准的 C/D 值不得写入正式修订值；`G1` 本身不产生任何 revision。

## 五、G2 官方证据收集清单摘要（不执行 G2）

完整清单见 `reports/evidence/p0_1a_g1/g2_evidence_checklist.csv`（9 组，案件数合计 1,377，当前状态全部 `OPEN_PENDING_G2_AUTHORIZATION`）：

| Checklist ID | 分组 | 案件数 | 优先级 | 需要的主要官方证据 | 优先官方渠道（摘要） |
| --- | --- | ---: | --- | --- | --- |
| `G2-A-01` | A 类 8 日期/26 只深市 ETF | 99 | P0 | 官方/授权成交量额；或完整供应商修复复核+独立验证+新规则 | 上交所/深交所官网历史行情/交易数据、基金公司法定披露、批准的数据供应商 |
| `G2-B-01` | B 类 511020 96 条 | 96 | P0 | 2019-05-08~2022-08-11 官方停复牌/交易状态/无成交/成交明细；Baostock 字段文档；四分类证据 | 上交所公告/交易提示、基金公司官网/法定披露、交易所官方数据（授权审批） |
| `G2-B-02` | B 类其他状态冲突 | 152 | P1 | 官方停复牌/交易状态/日线/成交或接口字段说明 | 交易所公告/官方数据、基金公司披露、Baostock 字段文档 |
| `G2-B-03` | B 类停牌无交易 | 30 | P1 | 官方停牌/无成交/公司行动公告原文；旧 12 条 local `official_confirmed` 线索补原文复核 | 交易所公告、基金公司官网基金合同/公告、官方交易状态 |
| `G2-C-01` | C 类 2018-08-17 511010/510150 | 2 | P1 | 官方/授权历史收盘价或官方修订说明 | 上交所历史行情/公告、基金公司估值公告、授权数据源 |
| `G2-C-02` | C 类 511260（27 条） | 27 | P1 | 官方/授权历史收盘价与公告修订核验 | 上交所历史行情/公告、基金公司公告、授权数据源 |
| `G2-C-03` | C 类其他 close 冲突 | 21 | P2 | 官方/授权历史收盘价、除权除息/拆分核验 | 交易所历史行情/公告、基金公司公告、授权数据源 |
| `G2-D-01` | D 类历史起点缺口（7 只） | 939 | P2 | 官方上市日、官方/授权历史首日与日线；不能补齐则批准覆盖窗口/排除 | 交易所官网上市/历史行情、基金公司上市公告/基金合同、授权历史数据源 |
| `G2-D-02` | D 类 513050 中间缺失（11 日） | 11 | P1 | 2017-07-03~2017-07-17 官方历史日线/停复牌/无成交公告 | 上交所公告/历史行情、基金公司披露、授权数据源 |
| **合计** | — | **1,377** | — | — | 无单独 D 案卷的 278 条 B∩D 重叠案已纳入 B 组官方证据范围 |

- **不可单独采信**：Baostock 或新浪单源、腾讯公开接口、搜索摘要、本地 `corporate_actions` 缓存、统计/平滑推断；均不能单独解除隔离。
- **G2 未启动**：本轮没有访问任何外部接口、未批量抓取公告、未开始裁决；仅冻结清单。

## 六、G1 验收自检

| 验收标准 | G1 结果 | 证据 |
| --- | --- | --- |
| 四类异常数量与 Stage 2B 原始证据一致 | 通过：A 99、B 248+30、C 50、D 939 起点 +289 窗口（278 重叠 +11 独立），原因记录 1,853 | `governance_summary.json`、`governance_cases.csv`、Stage 2B `quarantine_manifest_100.csv` |
| 每条异常可追溯至原始响应和哈希 | 通过：1,377/1,377 案件带 Baostock/Sina 原始 SHA、原始值 JSON/缺失标记与原路径；200/200 主原始文件重算 SHA256 全部一致；1,853 条原始原因记录完整保留 | `governance_cases.csv`、`raw_manifest_100.csv`、`raw_responses_*.tar.gz` |
| 重叠异常明确关联、不重复计算 | 通过：278 条 B∩D 重叠在 B 案件中标记 `overlap_flag=true`、`B;D_WINDOW_MISSING`，独立 D 案件 950（939+11），未另建 278 个 D 案件 | `governance_cases.csv`、`governance_summary.json` |
| 每条案件有明确证据需求与当前状态 | 通过：全部案件含 `g2_checklist_id`、`required_evidence`、`recommended_next_step`、`current_evidence_grade=D`、`current_isolation_status=QUARANTINED_OPEN` | `governance_cases.csv`、`g2_evidence_checklist.csv` |
| A/B/C/D 规则可执行、无自动放行 | 通过：15 条字段优先级规则 + A/B/C/D 执行标准 + 流程/修订规则已冻结为草案；所有案件保持 D/隔离，未自动放行 | `field_source_priority.csv`、`governance_summary.json`、本报告 §四 |
| 字段修订机制保留完整历史 | 通过：明确原始观测/裁决证据/批准修订值三层，追加 revision 不覆盖旧值/哈希/证据/理由/批准记录 | 本报告 §4.4 |
| 未修改正式数据、阈值、策略或生产流程 | 通过：仅新增 G1 报告与 `reports/evidence/p0_1a_g1/` 证据文件并更新治理计划状态；未改数据库、阈值、采集、策略、回测 | Git 状态、证据文件清单 |
| 未提前进入 G2 | 通过：无外部请求、无公告抓取、无裁决/解除；G2 清单全部 `OPEN_PENDING_G2_AUTHORIZATION` | 本报告、清单状态 |

## 七、G1 最终结论与待产品负责人验收事项

1. **G1 完成了什么**：基于 Stage 2A/2B 既有证据建立完整的 100 只 ETF 异常治理台账（1,377 个唯一案件，完整保留 1,853 条原始原因记录与双源原始值/哈希），冻结 15 条字段级来源优先级规则、A/B/C/D 执行标准、发现-取证-复核-批准-解除-排除-重开流程、原始观测/裁决证据/批准修订值三层修订规则，并形成 9 组 G2 官方证据清单；同时更新 `reports/P0_1A_DATA_QUALITY_GOVERNANCE_PLAN.md` 记录 G1 完成状态。
2. **有多少案件已经建立**：**1,377 个治理案件**（唯一标的-日），对应 **1,853 条原始异常原因记录**；按 primary category：A 99、B 278（248 状态冲突 +30 停牌无交易，含 511020 96 条）、C 50、D 历史起点缺口 939 + D 窗口独立交易缺失 11；B∩D 重叠 278 条已关联到同一 B 案件，D 独立案件 950 个，未重复计算。
3. **是否存在无法对账的异常**：**不存在（0 条）**。案件 1,377 = Stage 2B 隔离标的-日 1,377；原因记录 1,853 = Stage 2B 隔离原因条目 1,853；A/B/C/D 各分类与原始 `quarantine_manifest_100.csv`、`stage2b_analysis_summary.json`、专项 focus 文件一致；G2 清单案件数合计 1,377；200/200 主原始文件重算 SHA256 与清单一致；无无法追溯的原始值/哈希。
4. **是否达到 G1 验收条件**：**达到 G1 验收条件（待产品负责人验收）**。§六 八项验收自检全部通过；G1 仅建立台账和规则草案 `p0_1a_g1_governance_rules_v0.1-draft`（未发布为生产规则），未解除任何隔离，未改生产数据/阈值/策略/流程。
5. **G2 还需要什么授权和资源**：需产品负责人正式授权启动 G2，并批准：① 访问官方/授权渠道的范围与合规方式（交易所官网公告/交易数据、基金公司法定披露、必要时采购授权数据源的预算/采购审批）；② G2 裁决与解除/排除权限、独立质量复核人安排；③ 证据原文/文件保存与哈希归档资源；④ 确认 G2 范围限定在现有 100 只及 511020 优先案卷，不扩大至 200 只/全市场、不接入生产采集。**本轮不启动 G2，等待产品负责人验收后再决定。**

## 八、执行约束与停止状态

- 本轮仅新增/更新：`reports/P0_1A_G1_GOVERNANCE_LEDGER.md`、`reports/evidence/p0_1a_g1/{governance_cases.csv,field_source_priority.csv,g2_evidence_checklist.csv,governance_summary.json,SHA256SUMS.txt}`，并在 `reports/P0_1A_DATA_QUALITY_GOVERNANCE_PLAN.md` 记录 G1 完成状态。
- 未重新采集行情、未访问外部接口或抓取公告、未扩大 ETF 样本、未修改正式数据库、未修改质量阈值、未修改生产采集/策略/回测、未解除任何隔离、未进入 G2 官方证据裁决。
- 本轮完成后立即停止，等待产品负责人验收；不自行启动 G2。