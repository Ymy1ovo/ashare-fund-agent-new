# W15 同类组政策落地：货币基金按 product_type 分组与政策/费用口径只读评估（blocked+low 12→11，high 2→3）

- 执行日期：2026-12-29（Asia/Shanghai）
- 基线提交：`0336819`（今日 09:00 每日流水线自动提交；上一治理提交 `2a70f3f` W14 全量回归收口）
- 用户授权：用户 2026-12-29 09:06 回复“授权，你来做吧”，授权按建议推进分类政策变更（复合基准主权重归组 / 债券久期桶 / 货币基金 product_type）与残余费用口径评估，并在今日流水线增量后复核回归。
- 边界：只读正式库、不写库、无新备份；未改 `app/gates.py`（三门禁保持 `false / static_closed`）、未改 schema；不伪造数据/不无证据填 0、不绕反爬；不提交晨间流水线未提交修改文件与既有未跟踪 `_raw/`；不宣称可正式投资。

## 0. 今日流水线前置状态（2026-12-29 09:04）

- `JjAgentDailyPipeline` 09:00:02→09:04:02 成功（LastTaskResult 0），处理逻辑日 2026-12-28（交易日）：备份 `data/backups/fund_agent_before_daily_pipeline_20261229_090005.db`（写前 SHA `1f181323…`）→ 86 个代码刷新、写入 120 行，最新净值 **2026-12-28**，`fund_nav_daily` 313,118 行；前瞻 5/5 `SUCCESS_WITH_NAV`（新增 9 条）；归档 3 份 12-28 快照（001938、000509、`active_equity|中证800`），errors 0。
- 流水线前写后 DB：414,928,896 字节、SHA256 `a0b245e39b64bd9557c64198b2e6f9988acf64301ec7470431581d3c524ff743`、mtime_ns `1798506222178695200`、`integrity_check=ok`、FK 0、表数 60、11 表内容指纹 `17ece9a568021af8dc9d2971adec1f993199b32218e14d947a38869ceb1207dc`；自动提交 `0336819` 已推送 origin/GitHub。
- W15 前只读状态（`before_w15_*`）：同类组 25 组 = blocked 4 / low 8 / medium 11 / high 2（`blocked+low` 12）；3B-46 P1=1（`peer:reliability_blocked_low` 12）、P2=3（quality 5 / PR 9 / SS 5）、P3=1；3B-47 `blocked` 4 项（最新净值 2026-12-28，滞后 1 天通过）。

## 1. 已实施政策：货币基金按 product_type 分组（授权范围内低风险变更）

- 修改（仅两处代码）：
  1. `app/fund/research/classification.py`：`peer_group_key` 对 `product_class == "money_market"` 设置 `grouping_source="product_type"`、`grouping_confidence="high"`（源自 `classify_fund` 按 `fund_type_l1` 含「货币型」高置信分类）及 `grouping_note`；**原始 `benchmark_family` / `benchmark_confidence` 仍如实保留为 `unknown` / `none`**，不把存款利率基准冒称指数基准。
  2. `app/fund_research_workbench/peer_group_decision.py`：`_group_reliability` 的置信度读取优先 `grouping_confidence`、缺省回落 `benchmark_confidence`（其他基金口径不变）；`_group_meta` 输出 `grouping_confidence` / `grouping_note` 便于审计展示。
- 依据：`PRODUCT_TAXONOMY.money_market` 规定 `peer_group_key = product_class`，`comparison_rule` 为独立收益口径（每万份收益/7日年化，不得与净值型基金计算同类收益/回撤）；3B-44 可靠性规则已允许 `high` 来源包含 `product_type`（需 confidence=high、成员≥5）。
- 覆盖成员 7 只：000009、000198、000203、000210、000300、000324、000509（其中 000198 `benchmark=NULL`，其余为存款利率表述）；组可靠性 **low → high**（同类组键 `money_market` 不变）。
- 限制：不改变货币基金独立收益口径与评分/评级函数（`grade_peer_comparison` / `group_quality_grade` 未改，相关测试通过）；不将货币基金与净值型基金混组；`grouping_confidence` 与 `benchmark_confidence` 分字段保存。
- 证据：`reports/evidence/w15_peer_policy_2026-12-29/w15_policy_evidence_2026-12-29.json`（`policy_changes_adopted.money_market_product_type_grouping`）、`peer_groups_before_w15.json`/`peer_groups_after_w15.json`。

## 2. 只读量化评估（授权范围内评估后不采用，保持显式）

### 2.1 复合基准按主权重归组（评估后不采用）

- 模拟规则：对复合基准解析成分与权重（`benchmark_audit.parse_benchmark`），仅当最高权重且被 `normalize_benchmark` 识别的单一成分权重 ≥50% 且严格高于次高时作为主基准族，confidence=medium。
- 涉及 7 只 blocked 主动/LOF 成员结果：
  - 000029（沪深300 65%）、012344（沪深300 60%）→ `active_equity|沪深300`（3→5 只，medium）；
  - 161005（沪深300 70%）→ `lof|active|沪深300`（1→2 只，medium）；
  - 110022（中证内地消费主题 85%）→ 新建 `active_equity|中证内地消费主题`（1 只，low 单成员组）；
  - 000006（中证全指 85%，未收录族）、001889/002592（中债细分指数未收录族）→ 仍 unknown/blocked。
- 叠加货币基金政策后模拟：同类组 25→**26**（新增单成员 low 组），blocked 4 / low 7 / medium 12 / high 3，`blocked+low` **11→11 不下降**；且 `benchmark_audit` 明确“不得只用其中一个指数冒充完整基准”，作为业绩基准口径存在风险。**结论：本轮不采用**，保留为需单独强授权的政策选项；000006/001889/002592 等未收录指数族的复合基准仍保持 fail-closed。
- 证据：`w15_policy_evidence_2026-12-29.json` 的 `policy_evaluations_not_adopted[0]`（逐只解析与模拟组变化）。

### 2.2 债券久期/信用/转债桶（评估后不采用）

- `bond_mixed|unknown`（2：000003/000067）与 `bond_pure|unknown`（12：000005/000014/000015/000024/000028/000032/000037/000045/000047/000053/000054/000107）仍 blocked。
- 库内 `fund_master` 无久期、信用暴露、转债暴露结构化字段；仅有第三方分类标签 `fund_type_l2`（普通债券 10 / 长期纯债 4 / 可转债 2），不能替代久期/信用暴露证据；`PRODUCT_TAXONOMY` 明确“按久期分组；久期字段缺失则标 unknown”“转债暴露未知时标 unknown”。**结论：不伪造桶位，不采用**，保持 blocked。
- 证据：`w15_policy_evidence_2026-12-29.json` 的 `policy_evaluations_not_adopted[1]`。

### 2.3 残余费用口径评估（未变更任何费用数据）

- 当前费用覆盖保持：PR 双覆盖 140/149（缺 **9**）、销售服务费 144/149（缺 **5**）。残余 9+5 份额逐项口径评估：
  - `501035`（创金合信）：官网历史法律文件仅 `.doc/.docx` 非 PDF；需新增“官方 doc/docx 文本提取 + 文件/摘录校验”证据口径与模块支持，本轮未实施，缺口保持显式；
  - `501055`（财通）：赎回费按“持有不满/满一个封闭期”，封闭期+开放期 18 个月且开放期 5-20 工作日，非固定天数；需新增封闭期口径与官方开放/封闭日历证据，本轮未实施，缺口保持显式；
  - `000026/000027`（宏利 412/WAF）、`000062`（银华 521）、`501003`（长信 PDF 403/406）、`020025`（国泰官网未找到）、`240021`（华宝 T 类不开放申购，不记 0）、`000091`（分级母代码未单列）均保持原缺口与 reason，不绕反爬、不填 0。
- 证据：`w15_policy_evidence_2026-12-29.json` 的 `fee_residual_evaluation`。

## 3. 复检结果（as_of 2026-12-29，正式库未因 W15 变更）

| 指标 | W15 前 | W15 后 |
| --- | --- | --- |
| 同类组总数 | 25 | 25 |
| blocked | 4 | 4 |
| low | 8 | **7** |
| medium | 11 | 11 |
| high | 2 | **3**（新增 `money_market`；原 `etf_linked\|broad\|沪深300`、`ordinary_index\|broad\|中证500` 不变） |
| blocked + low | 12 | **11** |

- 3B-46 优先级（`before_w15_priorities/` vs `after_w15_priorities/`）：P1 `peer:reliability_blocked_low` **12→11**（仍 P1，同类组 25：blocked 4 / low 7 / medium 11 / high 3）；P2=3（`data:quality_non_ok` 5、`fee:purchase_redeem_coverage` 9、`fee:sales_service_coverage` 5）；P3=1；item_count=5。
- 3B-47 就绪度（`before_w15_readiness/` vs `after_w15_readiness/`）：仍 `blocked` 4 项（`gates_open` 静态关闭、`validation_samples` 0/3、`data_completeness_p1` 1 项 `peer:reliability_blocked_low`、`data_quality_non_ok` 5 条）；通过项：`nav_freshness` 滞后 1 天（最新 2026-12-28）、`stability_samples` 3/3 stable、`peer_reliability` high **3/25**；三门禁保持 `false / static_closed`。
- 数据覆盖审计 `audit_before_w15.*` vs `audit_after_w15.*`：完全一致（`gaps` 仅 `portfolio_holdings_empty`；PR 140/149、SS 144/149、management/custody 149、holding_period 12/12）。
- 正式库未因 W15 写入（`db_state_before_w15.json` vs `db_state_after_w15.json` 10/10 字段比较一致；相关回归与完整 pytest 结束后再次复核 SHA/大小/mtime 一致）：414,928,896 字节、SHA256 `a0b245e39b64bd9557c64198b2e6f9988acf64301ec7470431581d3c524ff743`、mtime_ns `1798506222178695200` 不变、`integrity_check=ok`、FK 0、表数 60、最新净值 2026-12-28、`fund_nav_daily=313,118`、11 表内容指纹 `17ece9a568021af8dc9d2971adec1f993199b32218e14d947a38869ceb1207dc`；本轮只读、无新备份。
- 补充：完整 pytest 5223 项 = W14 的 5219 项 + W15 新增 4 项，全部通过；说明今日 09:04 流水线新增 120 行净值后（313,118 行）既有追加式基线未漂移，W15 政策变更未影响其余模块。

## 4. 测试与校验

| 范围 | 结果 | 证据 |
| --- | --- | --- |
| W15 专项 `tests/test_w15_money_market_peer_policy.py`（4 项）+ 更新后的 `tests/test_w13_peer_reliability_remediation.py`（5 项） | **9 passed in 24.71s** | 本次执行 |
| 相关回归（39 文件：W15/W13/W12/W11/W10/W9/W8/W7/W6/W5/W2、3B-5.0/5.1/5.3/5.3.1/5.4/5.5.1/5.5、3B-6.0.4/6.0.4.1、3B-6.1.0.3.2/6.1.1.1/6.1.1/6.1.2、3B-23/28/29/41/42/46/47、3B-4.3/4.4、隔离守卫、每日流水线） | **863 passed, 1 warning in 470.95s (0:07:50)** | `reports/evidence/w15_peer_policy_2026-12-29/related_tests.log` |
| 完整 pytest（今日增量 + W15 后复核） | **5223 passed, 1 warning in 1694.06s (0:28:14)**，exit 0 | `reports/evidence/w15_peer_policy_2026-12-29/full_pytest_w15.log` |
| 语法编译 `python -m compileall -q app scripts dashboard tests` | 退出码 0 | 本次执行 |
| 违禁词扫描（代码/测试/报告/CHANGELOG/证据） | 0 命中（22 文件） | 本次执行 |

## 5. 文件清单

- 修改：`app/fund/research/classification.py`、`app/fund_research_workbench/peer_group_decision.py`、`tests/test_w13_peer_reliability_remediation.py`、`CHANGELOG.md`
- 新增：`tests/test_w15_money_market_peer_policy.py`、`reports/w15_peer_policy_remediation.md`
- 新增证据：`reports/evidence/w15_peer_policy_2026-12-29/`（`peer_groups_before/after_w15.json`、`w15_policy_evidence_2026-12-29.json`、`audit_before/after_w15.*`、`before/after_w15_priorities/`、`before/after_w15_readiness/`、`db_state_before/after_w15.json`、`related_tests.log`、`full_pytest_w15.log`）
- 正式库：W15 未写入、无新备份（今日 09:04 流水线增量与备份见第 0 节）

## 6. 说明与后续

1. 已落地授权范围内的低风险政策：货币基金按 product_type 分组，`money_market` low→high，P1 `peer:reliability_blocked_low` 12→11（high 组 2→3）；其余 11 组（blocked 4 + low 7）保持 fail-closed。
2. 复合基准主权重与债券久期桶经量化/数据核验不采用（不降 P1、会新增单成员 low 组、缺久期暴露数据），避免为降数字放松口径；残余费用 `501035`（doc/docx 口径）与 `501055`（封闭期日历）需单独新口径与证据标准，费用保持缺口 9+5。
3. 每日流水线已自动累计 2026-12-28 净值与 12-28 快照；`validation_samples` 0/3 仍需等待后续多窗口样本，不提前开门禁；三门禁保持关闭、`research_only=True`、`is_formal_advice=False`，不宣称可正式投资。
