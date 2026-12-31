# W27：基金量化决策系统——数据基础设施专项审计

> **审计性质**：只读专项数据基础设施审计，不开发、不重构、不改策略参数、不重新采集数据。  
> **审计日期**：2026-12-31（只读检查执行时点；业务数据截至 2026-12-29，抓取/计算时间主要在 2026-12-30）。  
> **审计对象**：`data/fund_agent.db`（正式研究库，61 张表，415,117,312 字节）、`data/market_agent.db`（独立市场库，15 张表含 `sqlite_sequence`，2,083,094,528 字节）、`app/market_agent/*`、`app/api/market_agent.py`、`scripts/run_market_agent.py`、`scripts/register_market_agent_task.ps1`、`scripts/daily_formal_pipeline.py`、`dashboard/pages/14_市场分析与决策Agent.py`、`app/fund_backtest/*`、相关测试与 W25/W26 报告/证据。  
> **审计约束**：本报告严格区分“已验证事实”“代码路径证据”和“未验证”。本报告不构成投资建议或收益承诺，保持 `research_only=True / is_formal_advice=False` 口径。  
> **修改声明**：本轮未修改任何业务代码、数据库结构或数据、策略参数；未删除任何历史数据或代码；未启动常驻服务或大规模采集；仅新增本审计报告文件 `reports/W27_DATA_INFRASTRUCTURE_AUDIT.md`。  
> **口径说明**：下文所有数据库数字均为 W27 重新执行的只读 SQL/脚本统计，未直接引用 W25/W26 报告；历史报告数字仅用于对照说明。本报告“建议”均指后续数据建设或模块取舍建议，不构成任何交易或申赎指令。

---

## 一、执行摘要

### 1.1 总体结论

当前系统已经形成了两条相互独立的“研究型数据/分析链”：

1. **正式研究库链**：`fund_agent.db` 保存 120 只基金样本（149 个份额）的深度研究数据、46 只精选 ETF 场内行情、10 个 A 股指数及若干历史验证/回测表。质量治理痕迹较完整，但覆盖面仅限人工研究样本，不是全市场。
2. **W26 全市场市场库链**：`market_agent.db` 抓取了 31,927 个当前清单代码中的 30,132 只基金历史净值，共 35,637,407 行，并生成全市场指标、历史宽度、34 类型轮动、当前快照、决策与两份回测（固定 6 基金参考、473 候选逐月动态选基）。但数据本质仍是**场外基金/净值口径**，且包含明显时点偏差与数据口径缺陷。

**核心结论**：W26 建立的是“可做研究探索的场外基金净值数据底座 + 决策原型”，**尚不能满足最终产品目标**（ETF/指数基金优先、稳健、小资金 1万～5万元、可解释研究建议、长期前瞻验证）。主要障碍不是接口或测试，而是：

- **真正的 ETF 场内历史交易数据严重不足且未接入 W26 决策/回测**：正式库只有 46 只精选 ETF 的场内日线，且全部止于 **2026-11-09**（距审计日已滞后约 52 天）；没有折溢价率、IOPV、跟踪误差、ETF 份额/资金流、买卖价差等流动性数据；46 只 ETF 的场内价格与市场库中的 ETF 净值是两套互不连通的数据；W26 当前决策目标全部是场外基金，排除了场内 ETF。
- **历史时点（Point-in-Time）能力基本缺失**：没有历史名称/类型/状态/申赎状态/费率变化/规模/持仓的时点快照；全市场只有 **1 天**最新快照（2026-12-29）；正式库规模历史仅 12 个份额且被自身标注为 `point_in_time_usable=false`（平台观测日期、无公告日）；没有每行发布时间/可用时间；当前分类被回填到整个历史。
- **幸存者偏差未修复**：正式样本中 41 只已终止基金（63 个终止份额）在 W26 全市场清单/历史/指标中 **0 只**出现；W26 动态选基回测的 473 只候选全部来自当前（2026-12-29）场外快照且按当前名称/类型分桶，回测结果 9.23% 只能视为有偏研究值。
- **数据质量与口径问题真实存在**：隐藏/停更/异常净值、季度末/半年末/年末非交易日被写入净值与市场宽度、历史宽度中位涨跌全部为 NULL、指数成交量/成交额全部为 NULL、正式库 000015 三笔分红与公开净值序列和全市场 `equityReturn` 不一致、正式库 `fund_nav_daily.daily_return` 全部为 NULL、日更仅覆盖正式库 86 个份额且未注册 W26 市场 Agent 每日任务。
- **交易仿真与真实投资辅助决策差距明显**：回测仅单边 0.20% 固定成本、T+1 收盘简化、无确认/到账/最小金额/份额/限额/赎回费阶梯/流动性/1万～5万元资金约束模拟；三套策略/回测口径不统一；现有正式回测引擎初始资金 100 万元、ETF 数据止于 2026-11-09，且未被 W26 决策层调用。

### 1.2 关键指标总览

| 维度 | 实际检查结果 | 证据位置 |
| --- | --- | --- |
| 正式库规模/表数 | 415,117,312 B / 61 张表 | `data/fund_agent.db`，W27 只读 |
| 市场库规模/表数 | 2,083,094,528 B / 14 张业务表（+ `sqlite_sequence`） | `data/market_agent.db`，W27 只读 |
| 全市场清单代码 | 31,927 只（`market_universe`；最新快照元数据记录 31,924） | `market_universe`、`market_universe_snapshots` |
| 最新全市场快照 | 仅 1 天：2026-12-29（抓取 2026-12-30 14:06），26,602 只，有效净值 24,299 只 | `market_nav_snapshot`、`market_universe_snapshots` |
| 全市场历史净值 | 30,132 只 ok，35,637,407 行，2001-09-21 ~ 2026-12-29；空结果 1,795 只，失败 0 | `market_history_fund_status`、`market_fund_nav_history`（实际 `COUNT(*)`） |
| 全市场指标 | 30,132 行；`outlier` 144 只（152 个异常日），`ok` 29,988；164 只超过 45 天未更新 | `market_fund_metrics` |
| 历史宽度 | 6,575 个“日期”，其中 485 个不在 `trade_calendar`（380 个周末日）；`median_return` 全 NULL | `market_breadth_daily`、`trade_calendar` |
| 类型轮动 | 34 类，单一 as_of=2026-12-29；合计 `fund_count` 29,968（已做 45 天存续过滤） | `market_type_metrics` |
| 正式库基金/份额 | 120 只基金 / 149 个份额（41 只终止基金、63 个终止份额）；147 个份额有净值 | `fund_master`、`fund_share_classes`、`fund_nav_daily` |
| 正式库历史净值 | 313,203 行，2001-12-18 ~ 2026-12-29；`daily_return` 非空 **0** 行；61 个份额最新日期早于 2026-12 | `fund_nav_daily` |
| 正式库 ETF 池 | 46 只（全部 `active`），116,609 行日线，2005-02-23 ~ 2026-11-09；指数指标 350,292 行（3 版本） | `etf_pool`、`etf_daily_prices`、`etf_indicator_daily` |
| 正式库指数 | 10 个 A 股价格/主题指数（无全收益口径），50,603 行，2004-01-01 ~ 2026-11-20；`amount/volume` 全 NULL | `index_master`、`index_daily` |
| 规模历史 | 683 行 / 12 个份额；675 行证据 C 且标注 `point_in_time_usable=false`，`disclosed_at` 全 NULL | `fund_aum_history` |
| 持仓/前十大/行业/资产配置/ETF 份额/资金流 | 没有对应数据表（`portfolio*` 是用户持仓表，全部 0 行） | 全库表名与字段检索 |
| W26 当前目标组合（研究） | 6 只场外基金（债券 65% + 权益/红利 35%），3 只标记“限大额”；截至 2026-12-29 | `reports/market_agent/decision_latest.json`、`decision_latest.md` |
| 参考回测 | 固定 6 基金：2016-01-04~2026-12-29，CAGR 7.6379%，MDD -12.5801%；全年动态选基：2017-01-03~2026-12-29，CAGR 9.2319%，MDD -15.8829%（存在幸存者偏差） | `reports/market_agent/strategy_backtest_8pct.json`、`universe_backtest.json` |
| 最近一次成功更新 | 市场库：快照 2026-12-29 抓取于 2026-12-30 14:06，历史全量抓取完成 2026-12-30 16:50，指标 17:10；正式库：每日流水线 2026-12-30 09:03（数据日 2026-12-29） | `market_history_ingest_runs`、`reports/daily_pipeline/latest.json` |

### 1.3 审计结论评级

| 审计问题 | 结论 | 判定依据 |
| --- | --- | --- |
| 当前真正拥有多少有效数据 | 场外基金净值层面较广：30,132 只 / 35,637,407 行；但 ETF 场内仅 46 只陈旧日线、指数仅 10 个 A 股价格指数、无持仓/份额/资金流/PIT 元数据 | 第 2、4、5 节 |
| 最严重的五个数据问题 | ① ETF 场内数据缺失/过期且未接入；② 历史时点元数据/状态/规模/持仓/费率缺失；③ 幸存者偏差与当前分类回填；④ 无发布时间/修订版本，非交易日与异常净值污染；⑤ 真实交易成本、规则与小资金仿真缺失（三套策略口径不统一） | 第 5、6、7、8 节 |
| 当前能否进行可靠的历史回测 | **否**。价格窗口层面未发现显式未来函数，但存在幸存者偏差、当前基金池/当前分类、当前申赎状态、无发布时间验证、初始同收盘建仓零成本、非交易日混入回测日历、ffill 填充、风险指标沿用上期收益等结构性偏差；结果只能作研究参考 | 第 6、7 节 |
| 当前能否支持真实投资辅助决策 | **否**。只能作为研究沙盒/学习原型；ETF 优先与 1万～5万元小资金目标的核心数据几乎不具备，不建议据此做真实资金决策 | 第 8 节 |
| 本轮是否修改代码/数据库/策略参数 | **否**。只读 SQL/代码阅读；仅新增本报告 | 全文与附录 |
| 未验证事项 | 第三方源全量分红处理是否逐只正确、QDII 净值实际披露时间、ETF 最新可获取性、全市场退市基金完整清单、全库完整性校验与未发现的外部数据源 | 见第 5、7 节及附录 |

### 1.4 最严重五个数据问题（摘要）

1. **ETF 场内数据缺口与双轨割裂**：46 只 ETF、116,609 行日线止于 2026-11-09；无折溢价/IOPV/跟踪误差/份额/流动性；46 只 ETF 在市场库有 118,934 行净值历史但不在最新快照（`in_snapshot=0`），W26 决策/回测因 `JOIN market_nav_snapshot` 或 `snapshot_date` 限制将其排除，当前目标 0 只场内 ETF。
2. **历史时点能力缺失**：全市场快照 1 天、类型/申赎/费率只有当前值或 12 份额样本；AUM 仅 12 份额且 `point_in_time_usable=false`；无持仓/前十大/行业/ETF 份额/资金流；无 `published_at`/每行来源/版本。
3. **幸存者偏差与当前状态回填**：正式样本 41 只终止基金/63 个终止份额在 W26 全市场库 0 出现；动态回测 473 只候选来自当前快照且按当前名称/类型分桶；`backtest_universe.py` 明示幸存者偏差但仍作为核心回测结果。
4. **数据质量与口径不一致**：`market_fund_nav_history` 含 485 个非交易日宽度日期（含 2024-06-30 单日 18,821 只基金的季度末日期）、144 只异常跳变基金（最大 2019-07-03 006401 单日 4552%）、`median_return` 全 NULL；正式库 000015 三笔分红与公开净值不符；指数成交额/成交量全 NULL。
5. **交易规则/成本/小资金仿真不满足**：仅单边 0.20% 成本、T+1 收盘；正式库费率规则 1,200 条中 `effective_from` 仅 11 条、`effective_to` 0 条且 1,077 条为 C 级证据；正式回测引擎初始资金 1,000,000 元、ETF 数据截至 2026-11-09；未模拟 1万～5万元的最小金额、份额、限额、确认/到账、赎回费阶梯、流动性冲击。

---

## 二、当前系统真实数据资产清单

### 2.1 两个数据库与资产总览

| 项目 | 正式研究库 `data/fund_agent.db` | 独立市场库 `data/market_agent.db` | 说明 |
| --- | --- | --- | --- |
| 文件大小 | 415,117,312 B | 2,083,094,528 B | 审计开始时大小与 mtime_ns 已记录，审计结束复核未变（见附录） |
| 表数量 | 61 张（含系统表/审计表） | 15 张（14 张业务表 + `sqlite_sequence`） | 表结构详见第 3 节 |
| 主数据范围 | 120 只基金样本 / 149 份额；46 只精选 ETF；10 个 A 股指数；12 个 TR 指数研究序列 | 31,927 只当前清单基金（主要为场外/LOF/货币等）；30,132 只历史 ok | 两库无统一证券主键映射（仅代码字符串重叠，46 只 ETF 不在正式库份额表中） |
| 最新数据日期 | 基金净值 2026-12-29；ETF 2026-11-09；指数 2026-11-20；TR 原始 2026-11-26 | 历史净值/宽度/指标/快照 2026-12-29（部分 QDII 为 2026-12-28） | 审计日 2026-12-31，最新数据滞后 2 天 |
| 历史起点 | 基金 2001-12-18；ETF 2005-02-23；指数 2004-01-01 | 2001-09-21（净值型）；货币 2004-01-05 | — |

### 2.2 基金基础信息（逐项审计）

> 说明：全市场“当前清单”来自 `market_universe`（31,927 行）与 `market_nav_snapshot`（26,602 行，仅 2026-12-29 单日）；正式库样本为 120 只基金/149 份额；ETF 池为 46 只。判定采用题目要求分类：已有且完整 / 已有但不完整 / 没有 / 数据来源不可靠 / 无法确认。

| 字段 | 全市场（market_agent.db） | 正式库 120 只样本 | ETF 池 46 只 | 综合判定 |
| --- | --- | --- | --- | --- |
| 基金代码 | 31,927 个当前清单代码；快照 26,602 | 120 只 / 149 份额 | 46 个代码 | 已有但不完整（全市场仅当前清单，无历史存续代码与终止代码） |
| 基金名称 | 31,927 当前名称；快照覆盖 26,602 | 120 个（full_name 119） | 46 个 | 已有但不完整（无历史更名记录；当前名） |
| 基金类型 | 34 类（含 unknown/Reits/REITs 重复）；快照字段来自清单补齐 | `fund_type_l1` 79/120 非空（14 类）、`fund_type_l2` 73/120 非空（10 类） | 4 类：指数型-股票 27、海外股票 8、固收 7、其他 4 | 已有但不完整（仅当前类型；无历史分类变更；41 只终止样本类型为空） |
| 基金成立日期 | 无；仅能由历史首日近似，非成立日 | `established_date` 78/120 | 46/46 有 `established_date` 与 `listing_date` | 部分已有/部分没有 |
| 基金终止日期 | 无终止日期字段 | `terminated_date` 0/120（41 只 `lifecycle_status='terminated'` 但日期为空；`fund_lifecycle_events` 41 条终止公告日期） | 无；46 只均 `active`，`last_trade_date` 全部 2026-11-09（为数据截止日，非终止日） | 没有/数据不完整 |
| 基金规模 | 无 | `fund_aum_history` 683 行 / 12 份额，2005-12-31~2026-11-19；675 行 C 级证据并标注 `point_in_time_usable=false`，`disclosed_at`/`announcement_id` 全 NULL | 无 ETF 份额/规模 | 已有但不完整 + 来源不可靠（低频平台观测，不可作时点特征） |
| 基金管理人 | 无 | `fund_manager_history` 46 行 / 12 个基金（份额代码），`start_date` 空 12 行、`end_date` 空 28 行；`fund_master.fund_company` 79/120 | 无 | 部分已有/仅样本 |
| 跟踪标的 | 无（仅 ETF 代码出现在市场清单） | `tracking_index` 38/120 非空（对应 `is_index_fund=1` 38 只）；`benchmark` 78/120 | 46/46 有 `tracking_index` 名称（非指数代码） | 部分已有（全市场无，ETF 仅名称无代码映射） |
| 交易场所 | 无统一字段；场外快照通常不含场内 ETF（46 只均 `in_snapshot=0`）；`market_universe` 混入 LOF/FOF/货币等 | 无 `venue` 字段；`etf_pool` 无交易所字段 | 无交易所/场所字段（仅类别） | 没有结构化字段/无法确认（仅可通过代码/来源推断） |
| 申购赎回状态 | 仅 2026-12-29 单日快照 26,602 只：申购 open 20,454 / limited 2,554 / suspended 3,593 / unknown 1；赎回 open 23,811 / suspended 2,790 / unknown 1；无历史 | `fund_subscription_status` 12 行 / 12 份额，单一 as_of_date=2026-11-19（9 开放申购、3 限大额；`alipay_purchasable` 12 个均 unknown） | 无 | 已有但不完整（非历史时点；无支付宝实际额度/可买状态） |
| 管理费、托管费及其他费用 | 无完整费率；快照仅当前申购手续费文本/费率（`fee`/`fee_rate` 26,536/26,602，13,300 为 0） | `fund_share_classes`：management_fee 149/149、custody_fee 149/149、sales_service_fee 125/149；`fund_fee_rules` 1,200 行（管理费149/托管费149/销售服务费146/申购306/赎回450）；`effective_from` 仅 11 行、`effective_to` 0 行；C 级证据 1,077/1,200 | 无 ETF 费用/佣金/经手费/印花税 | 部分已有 + 来源不可靠（仅样本、无历史变更、无交易佣金） |

**补充基础信息缺口**：`fund_share_classes` 中 `min_purchase`、`min_holding`、`listed_date`、`terminated_date` 非空均为 **0/149**；仅有 `fund_subscription_status` 12 行样本中出现 `min_purchase=10.0` 等个别值。正式库 `fund_master` 仅 79 只具有基本档案（78 只来自 AKShare 雪球接口 + 1 只来自 `fund_name_em`），另 41 只来自东财公告校准且类型/成立日等全空；`fund_master.lifecycle_status` 为 `unknown` 79 只、`terminated` 41 只，无 `active` 明确取值。

### 2.3 基金历史净值

| 检查项 | 正式库 `fund_nav_daily` | 市场库 `market_fund_nav_history` | 判定 |
| --- | --- | --- | --- |
| 记录数 | 313,203 | **35,637,407**（实际 `COUNT(*)`） | 市场库具备广覆盖场外净值历史 |
| 覆盖基金/份额 | 147/149 个份额（2 个份额无净值：020025、240021） | 30,132 只（净值型 29,167 + 货币型 965） | 正式库仅样本；市场库为当前清单可抓取集合 |
| 最早/最新日期 | 2001-12-18 ~ 2026-12-29 | 2001-09-21 ~ 2026-12-29（货币 2004-01-05 起） | 市场库跨度约 25 年 |
| 单位净值/累计净值 | 净值型 281,765 行；单位净值 NULL 31,438（货币）；累计净值 NULL 32,094 | `unit_nav` NULL 2,888,272（恰好为货币行）；`acc_nav` NULL 2,903,732（其中净值型 15,460 行缺累计净值）；`unit_nav<=0` 0 行 | 字段可用，但净值型累计净值有少量缺失 |
| 日收益率 | `daily_return` 全列 **0/313,203 非空** | `daily_return` 全列非空（NULL 0），来源于 `equityReturn` 或单位净值差分 | 正式库日收益列为空；市场库日收益由第三方 `equityReturn` 填充 |
| 分红数据 | `fund_dividends` 376 行 / 42 个份额 / 2002-06-26~2026-11-11，均为现金分红，来源 AKShare；`reinvest_nav` 0 非空；**000015 有 13 笔，其中 2024-11-12/2025-11-12/2026-11-11 三笔与公开净值不符（见 §5.4）** | 无独立分红事件表；完全依赖 `pingzhongdata` 的 `equityReturn`（000015 2023-12-19 大额分红 0.115 时单位净值下跌 9.23% 而 `daily_return=+0.0001`，说明该字段为含分红再投的总收益口径，已抽验；全市场未逐只核验） | 正式库有样本分红表但不全且存在口径冲突；市场库无事件级证据、全市场正确性未验证 |
| 复权/总收益 | 无复权收盘价字段（基金净值本身 + 分红表；W25 旧策略用分红构建总收益）；无 `total_return_index` 列 | 无复权列；日收益字段可视为分红调整后的日收益，W26 重建 `strategy_nav_history.total_return_index` | 口径不统一（正式库分红表 vs 市场库 `equityReturn`） |
| 日收益率分布/异常 | 无法直接验证（daily_return 全 NULL） | `|daily_return|>10%` 16,166 行；`>25%` 152 行；`>100%` 24 行；144 只基金 `quality_flag='outlier'`（152 个异常日，单基金最多 2 天）；最大 2019-07-03 006401 单日 +4552.05%、2018-07-31 006011 +551.65%、2018-04-23 004638 +355.61%、2026-10-09 013835 +221.46% | 市场库存在显著未修复异常值，仅做标记排除 |
| 缺失/停更/重复 | 61 个份额最新净值早于 2026-12（其中 18 个早于 2020、37 个在 2020-2023、3 个在 2025、3 个在 2026H1）；0 重复；`nav_status` 全 `normal` | 164 只最新净值早于 45 天阈值（2026-11-14），128 只早于 2026Q4，95 只早于 2026 年，74 只早于 2025 年；PK(fund_code,nav_date) WITHOUT ROWID 结构上无重复；空结果 1,795 只 | 无“停更填充”到数据库表（DB 不补假行），但分析与回测代码会 ffill 延续（见 §7） |
| 更新及时性 | 2026-12-29（正式每日流水线 2026-12-30 刷新 86 个份额） | 2026-12-29；全量抓取完成 2026-12-30 16:50；增量按快照追加；审计时未看到 2026-12-30/12-31 更新 | 市场 Agent 每日任务未注册；正式流水线仅刷新样本份额 |

### 2.4 ETF 历史交易数据专项审计（重点）

**明确结论：当前数据库没有覆盖全市场、可持续更新的完整 ETF 场内历史交易数据；仅有一套 46 只精选 ETF 的陈旧日线研究样本，且未接入 W26 决策/回测。**

| 检查项 | 实际情况（W27 只读统计） | 判定 |
| --- | --- | --- |
| ETF 池 | `etf_pool` 46 只，全部 `status='active'`；6 类：科技成长 9、消费与医药 9、宽基指数 9、跨境 8、债券 7、黄金 4；覆盖跟踪指数名称、成立日、上市日、最后交易日、历史行数等字段 | 已有但不完整（仅 46 只人工精选，非全市场 ETF，无退市/终止 ETF 样本） |
| 行情记录 | `etf_daily_prices` 116,609 行，46 个代码，2005-02-23 ~ **2026-11-09**；按类别：债券 15,001、宽基 31,291、消费医药 23,322、科技成长 13,444、跨境 21,000、黄金 12,551 | 已有但不完整（最后数据距审计日约 52 天） |
| 每日开盘/最高/最低/收盘 | 四列均 0 NULL、`close<=0` 0 行 | 已有且完整（仅 46 只、截至 2026-11-09） |
| 成交量/成交额 | `volume`、`amount` 均 0 NULL | 已有且完整（仅 46 只、截至 2026-11-09） |
| 复权价格 | `adjusted_close`（前复权 qfq）：149 行 NULL，193 行 `quality_status='warning'`（`missing_adjusted_close`）；`adjustment_type` 全 qfq；`etf_adjustment_snapshots` 139 行 / 46 代码（2005-02-23~2026-11-09，均为 success/current） | 已有但不完整（149 行复权缺失；仅前复权；无后复权/原始价格对照） |
| 折溢价率 | 无字段、无数据表 | **没有** |
| IOPV | 无字段、无数据表 | **没有** |
| 跟踪误差 | 无字段、无数据表；只有 `tracking_index` 名称，且与 `index_master` 无映射表 | **没有** |
| 流动性指标 | 无买卖价差、换手率、平均成交额、冲击成本等指标表；仅有原始 `amount/volume`（46 只，截至 2026-11-09） | **没有**（原始成交额不构成完整流动性指标） |
| 份额/资金流 | 无 ETF 份额变化、申购赎回清单、资金流向数据 | **没有** |
| ETF 场内价格与基金单位净值区分 | 正式库 `etf_daily_prices` 为场内日线（AKShare `fund_etf_hist_em`，含 qfq）；市场库 `market_fund_nav_history` 中 46 个 ETF 代码有 118,934 行净值历史（2004-12-30~2026-12-29，`nav_kind='net_value'`），来自 `pingzhongdata` 单位净值，不是场内成交价；两者未建立映射 | 两套数据并存且未打通；市场库 ETF 净值不能冒充场内价格 |
| 与决策/回测的连接 | W26 `decision.select_sleeve_candidates()` 要求 `snapshot_date` 非空，46 只 ETF 全部 `in_snapshot=0`，不会进入决策；`backtest_universe._load_candidates()` 要求 `JOIN market_nav_snapshot` 最新快照，同样排除这 46 只；W25 固定 6 基金全为场外联接/指数/债基；正式库 `backtest_runs` 的 ETF 回测止于 2026-11-09，初始资金 1,000,000 元 | **未接入**；W26 当前目标组合 0 只场内 ETF |
| 退市/停牌/终止 ETF | `etf_pool` 全部 active，无终止 ETF；`etf_daily_prices` 所有 46 只 `MAX(trade_date)=2026-11-09`；无退市 ETF 清单 | 幸存者/退市覆盖无法确认（至少未包含） |
| ETF 指标表 | `etf_indicator_daily` 350,292 行 = 3 个版本 × 116,764 行；46 代码，2005-02-23~2026-11-09；45 个字段均为技术指标（return/MA/EMA/RSI/MACD/vol/drawdown/ATR/Sharpe/Sortino/Calmar 等），无折溢价/跟踪误差/流动性/份额 | 技术指标已算，但缺 ETF 核心交易元数据 |
| 公司行动 | `corporate_actions` 166 行 / 34 个代码，2005-02-04~2026-09-18；现金分配 121、拆分 23、合股 22；另有 `corporate_action_versions` 704、`corporate_action_applications` 8,873 | ETF 样本层有分红/拆分处理，但不是全市场、未到最新 |

**额外证据**：`market_fund_metrics` 中 46 只正式 ETF 全部仍被计算为 net_value 基金（`etf_overlap.in_metrics=46`、`in_history_status=46`），历史行数合计 118,934，最新到 2026-12-29；但 `market_nav_snapshot` 中 0 只。当前全市场快照 26,602 只以场外开放式/LOF/FOF/货币为主（代码前缀 0：25,015；1：526；5：464 均为 LOF 类如 501xxx；另有 69 条名称含 ETF 但不含“联接”的记录实际为 ETF-FOF 如 023226 等）。因此**不能把 W26 的 30,132 只全市场净值指标称为“包含完整 ETF 行情”或“ETF 优先”**。

### 2.5 指数及市场数据（逐项检查）

| 要求的数据 | 是否存在 | 实际覆盖/证据 | 判定 |
| --- | --- | --- | --- |
| 沪深300 | 是 | `index_master` 000300，`index_daily` 5,558 行，2004-01-01~2026-11-20；`return_basis='unknown'`；另有 `tr_index_daily_raw` H00300 5,321 行（2004-01-01~2026-11-26，研究原始层） | 已有但不完整（价格/全收益口径未确认、截至 2026-11-20、无成交额） |
| 中证500 | 是 | 000905：5,317 行，同区间；TR H00905 5,321 行 | 同上 |
| 中证1000 | 否 | `index_master` 无 000852；仅 ETF 512100 有场内价格与净值历史 | **没有**（指数序列缺失） |
| 中证A500 | 否 | 无任何表 | **没有** |
| 上证指数 | 否 | 无 000001 指数日线 | **没有** |
| 创业板指 | 否 | 无 399006 指数日线（仅 ETF 159915 价格/净值） | **没有** |
| 科创50 | 否 | 无 000688 指数日线（仅 ETF 588000） | **没有** |
| 标普500 | 否（无直接指数） | `index_master` 无标普500；仅有场外 QDII 净值与 ETF 513500 场内价格（46 只池内） | **没有**（无官方指数来源） |
| 纳斯达克100 | 否（无直接指数） | 仅有场外 QDII 净值与 ETF 159941/513100 场内价格 | **没有** |
| 黄金价格 | 否（无黄金现货/期货基准） | 仅有 4 只黄金 ETF 场内价格（159934/159937/518800/518880，至 2026-11-09）与场外联接净值 | **没有**（无统一黄金价格基准） |
| 国债收益率 | 否（无收益率曲线） | 仅有 000012 上证国债指数 5,558 行（2004-01-01~2026-11-20，价格点位、return_basis unknown）；TR 映射 H00012/N00012 `mapping_verified=0`（比值<1） | **没有**（无到期收益率/期限结构） |
| 汇率 | 否 | 全库无汇率表/字段 | **没有** |
| 市场成交额 | 否 | `index_daily.amount` 与 `volume` 在 50,603 行中全部 NULL；无 A 股总成交额表；仅有 46 只 ETF 成交额至 2026-11-09 | **没有** |
| 市场宽度 | 部分（自建等权基金宽度） | `market_breadth_daily` 6,575 行，2001-09-21~2026-12-29；`fund_count` 1~28,698；`median_return` 全部 NULL；含 485 个非交易日历日期（380 个周末）；由当前清单基金历史等权计算，非官方交易所/指数市场宽度；另有 2026-12-29 单日快照宽度 | 已有但不完整/口径自建（不可当官方市场宽度） |

**补充**：
- `index_master` 全部 10 个指数：000012 上证国债、000016 上证50、000300 沪深300、000905 中证500、000906 中证800、000922 中证红利、000942 内地消费、399997 中证白酒、930930 中证港股通综合、H30184 中证全指半导体；全部 `return_basis='unknown'`、`layer_status='ready'`，`inception_date` 为空。
- `index_quality_checks` 10 行；`index_publication_calendar` **0 行**（无法验证指数发布/生效时点）。
- `tr_index_daily_raw` 55,942 行 / 12 个 TR 代码（2004-01-01~2026-11-26 字符串格式 `YYYYMMDD`）；`tr_price_index_mapping` 12 条中 `mapping_verified=1` 仅 10 条；TR 数据是研究原始层，**未接入** `index_daily` 与 W26 策略/回测。
- 日历：`trade_calendar` 9,040 行（1990-12-19~2027-12-31，含未来 2026 年 242 日、2027 年 243 日）；`market_calendar_day` 9,130 行（深交所 SZSE 8,034 行 2005-01-01~2026-12-31、5,343 开市；上交所 SSE 仅 1,096 行 2024-01-01~2026-12-31、727 开市——交易所覆盖不对称）。

### 2.6 基金持仓和规模数据

| 数据项 | 是否存在 | 实际检查结果 | 判定/时点语义 |
| --- | --- | --- | --- |
| 基金定期报告持仓 | 否 | 全库无基金持仓明细表/字段 | **没有** |
| 前十大重仓股 | 否 | 无表/字段；`portfolio_holding` 为空且是用户持仓表（含 fund_code/shares/cost_amount 等），不是基金底层股票持仓 | **没有** |
| 行业分布 | 否 | 无表/字段 | **没有** |
| 资产配置 | 否 | 无表/字段 | **没有** |
| 基金规模历史变化 | 部分（仅 12 份额样本） | `fund_aum_history` 683 行 / 12 个份额（110022、161005、110020、000051、000016、000015、000198、000478、007301、007300、161725、012414），139 个 `report_date`，2005-12-31~2026-11-19；`shares_total` 76 行 NULL；`announcement_id` 0 非空、`disclosed_at` 0 非空；675 行为证据 C 且 `detail` 明确 `point_in_time_usable=false`、`date_semantics=platform_observation_date`（平台观测日期，非报告期末/公告日）；8 行证据等级为 NULL | **已有但不完整 + 来源不可靠**；禁止当作“某历史日期已知规模”的时点特征；不是实时/日频数据 |
| ETF 份额变化 | 否 | 无字段/无表 | **没有** |
| 资金流向 | 否 | 无表/字段；`market_breadth_daily` 仅涨跌家数与平均收益，不是资金流 | **没有** |
| 每日实时数据区分 | 无实时持仓/规模/份额/资金流 | 每日级只有基金净值、ETF 46 只 OHLCV/成交额、快照单日申赎状态；定期披露类持仓/规模数据缺失；AUM 是低频平台观测日期 | **低频数据不能伪装为实时**；现有 AUM 已自带免责声明 |

### 2.7 其他已有研究资产（清单）

- 正式库公司行动/分红应收/审计表：`corporate_actions` 166 行 / 34 个 ETF 代码（2005-02-04~2026-09-18）；`corporate_action_versions` 704；`corporate_action_applications` 8,873；`dividend_receivables` 4,947；`audit_sparse_applications` 85、`audit_sparse_receivables` 69；`adjustment_runs` 4。
- 正式库生命周期/持有限制/质量表：`fund_lifecycle_events` 49 行 / 49 只基金（成立 8、终止 41，公告日期 41，`event_date` 非空 37，`successor_fund_id` 全部 NULL，`fund_codes` 41；2005-11-16~2026-01-20）；`fund_holding_period_rules` 12 行 / 12 份额（锁定 365 天 8、锁定 90 天 3、无锁定 1，`effective_from/to` 空，证据 A）；`fund_data_quality` 34 行；`fund_open_closed_periods` **0 行**。
- 正式库回测/验证：`backtest_runs` 507（`validation_internal` 493、`standalone` 14），区间 2021-01-04~2026-11-09，`initial_cash` 均为 1,000,000 元，ETF 策略 `ma_trend` 等；`backtest_orders` 29,255、`backtest_trades` 26,100、`backtest_positions_daily` 63,375、`backtest_daily_nav` 9,646；`validation_runs` 64、`validation_backtest_runs` 854、`validation_windows` 486、`validation_grid` 440、`validation_regime_stats` 64、`validation_stress` 427；`replay_attempts` 23、`replay_supersessions` 2。回测引擎文件见 `app/fund_backtest/`（adapter/annual_fees/engine/fees/holding/ledger/metrics/models/portfolio/report_export），具备订单/成交/账本/费用/持仓结构，但与 W26 `market_agent` 完全独立。
- 用户持仓：`portfolio`、`portfolio_holding`、`portfolio_snapshot`、`portfolio_snapshot_holding` 均 **0 行**。
- 市场库策略/简报资产：`strategy_candidate_meta` 6 行（固定 6 场外基金）；`strategy_nav_history` 21,788 行 / 6 代码（2009-08-26~2026-12-29，来源 `market_fund_nav_history`）；`strategy_runs` 1 行（W25 策略 2026-12-29 运行）；`agent_briefs` 1 行（2026-12-29 简报，JSON 117,515 字符）。

---

## 三、数据库表结构及用途

### 3.1 正式研究库 `data/fund_agent.db`（61 张表）

按用途分组列出全部表与 W27 实际行数（`SELECT COUNT(*)`）：

| 分组 | 表名（行数） | 主要用途/结构说明 |
| --- | --- | --- |
| 基金主数据 | `fund_master`(120)、`fund_share_classes`(149) | 120 只样本基金与 149 个份额；含名称/类型/公司/托管人/基准/跟踪指数/生命周期；份额含管理费/托管费/销售服务费（但 min_purchase/min_holding/上市/终止日期 0 非空） |
| 净值与分红 | `fund_nav_daily`(313,203)、`fund_dividends`(376) | 147 份额单位/累计净值（daily_return 全 NULL）；42 份额现金分红（无再投资净值/公告日） |
| 费率与规则 | `fund_fee_rules`(1,200)、`fund_holding_period_rules`(12)、`fund_subscription_status`(12)、`fund_open_closed_periods`(0) | 费率为当前阶梯快照（effective_from 11/1200）；持有期 12 行；申赎快照 12 行单一 2026-11-19；开放封闭期表为空 |
| 规模/经理/生命周期 | `fund_aum_history`(683)、`fund_manager_history`(46)、`fund_lifecycle_events`(49)、`fund_data_quality`(34) | AUM 12 份额非 PIT；经理 12 份额；生命周期 49 事件（41 终止）；质量记录 34 |
| ETF 数据 | `etf_pool`(46)、`etf_daily_prices`(116,609)、`etf_adjustment_snapshots`(139)、`etf_indicator_daily`(350,292)、`corporate_actions`(166)、`corporate_action_versions`(704)、`corporate_action_applications`(8,873)、`dividend_receivables`(4,947) | 46 只精选 ETF 的场内 OHLCV/amount/qfq 收盘（至 2026-11-09）、复权快照、3 版技术指标、公司行动与分红应收台账 |
| 指数/TR | `index_master`(10)、`index_daily`(50,603)、`index_quality_checks`(10)、`index_ingest_runs`(10)、`index_publication_calendar`(0)、`tr_candidate_master`(12)、`tr_candidate_quality`(12)、`tr_index_daily_raw`(55,942)、`tr_price_index_mapping`(12)、`tr_evidence_files`(34)、`tr_ingest_runs`(1)、`benchmark_composite`(15)、`benchmark_composite_component`(34) | 10 个 A 股价格/主题指数日线（无成交量/额、return_basis unknown）；12 个全收益研究原始序列（未接入）；基准合成证据 |
| 日历/来源/校准 | `trade_calendar`(9,040)、`market_calendar_day`(9,130)、`cal_source`(7)、`data_source_tests`(18)、`sync_runs`(5)、`sync_details`(140) | 交易日历（含 2027 预测日）；分交易所日历（SSE 仅 2024 起）；来源登记与同步审计 |
| 回测/验证/重放 | `backtest_runs`(507)、`backtest_orders`(29,255)、`backtest_trades`(26,100)、`backtest_positions_daily`(63,375)、`backtest_daily_nav`(9,646)、`validation_runs`(64)、`validation_backtest_runs`(854)、`validation_windows`(486)、`validation_grid`(440)、`validation_regime_stats`(64)、`validation_stress`(427)、`indicator_runs`(186)、`adjustment_runs`(4)、`replay_attempts`(23)、`replay_supersessions`(2) | 120 样本/46 ETF 的研究回测与验证结果；初始资金 100 万，历史截止 2026-11-09；与 W26 简化回测独立 |
| 持仓（用户） | `portfolio`(0)、`portfolio_holding`(0)、`portfolio_snapshot`(0)、`portfolio_snapshot_holding`(0) | 表结构存在但无数据；非基金底层持仓 |
| 审计/稀疏应用 | `audit_sparse_applications`(85)、`audit_sparse_receivables`(69) | 稀疏回放/应收核对 |
| 系统表 | `sqlite_sequence`(32) | SQLite 自增序列 |

**核心表关键结构/约束**：
- `fund_nav_daily`：`share_class_id, nav_date, nav_kind, unit_nav, acc_nav, per_10k_yield, seven_day_annual, daily_return, nav_status, source, ingested_at`；本库实测 `daily_return` 全 NULL，`nav_kind` 为 `net_value` 281,765 行 + `money_yield` 31,438 行。
- `fund_fee_rules`：含 `fee_type`（purchase/redemption/management/custody/sales_service）、`lower_bound/upper_bound/rate`、`holding_days_min/max`、`effective_from/effective_to`、`source/evidence_level/rate_original/rate_platform/is_annual` 等；实际 `effective_from` 11 行、`effective_to` 0 行、`holding_days_basis` 全 NULL。
- `fund_aum_history`：`share_class_id, report_date, aum_total, shares_total, aum_unit, source, announcement_id, announcement_url, evidence_level, disclosed_at, detail`；detail 内含 `date_semantics=platform_observation_date` 与 `point_in_time_usable=false`。
- `fund_lifecycle_events`：`fund_id, event_type, event_date, announcement_date, successor_fund_id, detail, fund_codes, ...`；无代码变更/合并映射表。
- `etf_daily_prices`：`code, trade_date, open, high, low, close, volume, amount, adjusted_close, adjustment_type, quality_status, quality_notes, adjustment_snapshot_id, collected_at, ...`；无折溢价/IOPV/跟踪误差/流动性字段。
- `index_daily`：`index_code, trade_date, open, high, low, close, volume, amount, source, raw_basis, ...`；实测 volume/amount 全部 NULL，10 个指数 `return_basis` 均 unknown。

### 3.2 独立市场库 `data/market_agent.db`（14 张业务表 + 系统表）

| 表名 | 行数 | 主键/关键字段 | 用途与关键限制 |
| --- | --- | --- | --- |
| `market_universe` | 31,927 | PK `fund_code`；name/pinyin/fund_type/in_snapshot/**first_seen_at/last_seen_at/updated_at** | 当前清单快照；所有 `first_seen_at/last_seen_at` 均为 2026-12-30 14:03~14:06，无历史清单；无成立/终止/经理/跟踪标的/费用等字段 |
| `market_universe_snapshots` | 1 | PK `snapshot_date`；fetched_at/source/universe_total/snapshot_total/valid_nav_total/purchase_allowed_total/redeem_allowed_total/stats_json | **仅 1 个快照**（2026-12-29，fetched 2026-12-30 14:06）；stats_json 含当日截面统计；不能还原历史申赎/宽度 |
| `market_nav_snapshot` | 26,602 | PK(snapshot_date, fund_code)；name/type/unit_nav/acc_nav/prev_*/daily_return/purchase_state/redeem_state/fee/fee_rate/snapshot_id | 单日场外快照；valid_nav 24,299、缺净值 2,303；申购 open 20,454/limited 2,554/suspended 3,593/unknown 1；不含 46 只精选场内 ETF |
| `market_type_summary` | 31 | PK(snapshot_date, fund_type) | 单日 31 类快照摘要；与 `market_type_metrics` 34 类口径不同（含 ETF/其他类型与 45 天过滤差异） |
| `market_fund_nav_history` | **35,637,407** | PK(fund_code, nav_date) WITHOUT ROWID；unit_nav/acc_nav/daily_return/per_10k_yield/seven_day_annual | 核心历史净值表；无 source/published_at/fetched_at/updated_at/version 列；无复权列；无分红事件表；无交易日历约束；含期末非交易日行 |
| `market_history_fund_status` | 31,927 | PK `fund_code`；status/nav_kind/row_count/min_date/max_date/source/attempts/last_error/fetched_at | 抓取状态；ok 30,132（net 29,167 + money 965）、empty 1,795、failed 0；rows 合计 35,637,407；`fetched_at` 为最近一次抓取时间，非逐行 |
| `market_history_ingest_runs` | 3 | run_id/run_mode/started_at/finished_at/total/processed/ok/empty/failed/rows_written/status/notes | 2026-12-30 三次运行：首轮 31,927 代码 ok 30,127/empty 1,794/failed 6/rows 35,631,729；重试 6 代码 ok 5/empty 1/rows 5,678；最终失败 0 |
| `market_fund_metrics` | 30,132 | PK `fund_code`；当前名称/类型/区间/收益/波动/回撤/夏普/Calmar/趋势/score_composite/outlier_days/quality_flag/updated_at | **每基金仅 1 行当前指标**，无 as_of 历史；全量重算时 `DELETE`+`INSERT`；无历史版本 |
| `market_breadth_daily` | 6,575 | PK `trade_date`；fund_count/return_count/up/down/flat/up_ratio/median_return/avg_return/composite_index/updated_at | 2001-09-21~2026-12-29 等权自建宽度；median_return 全 NULL；含 485 个非交易日历日期；无官方成交额/市值/涨跌停宽度 |
| `market_type_metrics` | 34 | PK(as_of_date, fund_type) | 仅 as_of=2026-12-29 单日 34 类中位收益/回撤/夏普等；无历史轮动时间序列；45 天活跃过滤 |
| `strategy_nav_history` | 21,788 | PK(fund_code, trade_date)；unit_nav/acc_nav/dividend_per_share/total_return_index/source/fetched_at | 仅 W25 固定 6 只候选；由市场库日收益重建，`dividend_per_share` 全为 0（使分红事件不可追溯） |
| `strategy_candidate_meta` | 6 | PK `fund_code` | 固定 6 只场外候选的资产桶/基准权重/说明 |
| `strategy_runs` | 1 | run_id/run_date/strategy_id/start_date/end_date/metrics_json/target_json/yearly_json/rules_json | 仅 1 次 W25 策略运行结果；无 W26 动态回测历史入库 |
| `agent_briefs` | 1 | PK brief_date；payload_json/markdown | 2026-12-29 研究简报（2026-12-30 17:13 生成） |
| `sqlite_sequence` | 2 | SQLite 内部表 | 系统自增序列 |

**索引情况**：`market_fund_nav_history` 为 WITHOUT ROWID 主键表（无额外索引）；其他表仅有主键/少量日期/代码/名称/评分索引；`market_fund_nav_history` 无 `nav_date` 单列索引，跨基金按日期查询会扫描主键或全表。

### 3.3 两库关系与键映射

- 正式库的 120 个样本基金/149 份额与市场库 31,927 清单之间只有基金代码字符串可关联，**没有统一证券主表、无外键、无份额↔基金主表映射表**；46 只 ETF 与正式库 `fund_share_classes` 重叠 **0 只**（`etf_pool` 与 `fund_master` 是两个独立世界）。
- 正式库 `fund_share_classes` 与 `etf_pool` 之间没有 ETF 与场外联接基金（feeder）的映射；`etf_pool.tracking_index` 只是名称，无法直接与 `index_master` 的 10 个指数精确关联。
- 正式库 `fund_master.fund_id` 与 `fund_share_classes.fund_id` 可用；市场库只以 6 位代码为键，**没有**区分 A/C 份额、场内/场外、ETF/联接、上市/退市的结构化标识（只能依赖名称和代码前缀/快照存在性，可靠性不足）。

---

## 四、各类数据覆盖情况

### 4.1 全市场清单与历史覆盖（按类型，W27 实际 SQL）

- `market_universe` 总计 **31,927 只**；`market_history_fund_status` `ok` **30,132**（94.38%）、`empty` **1,795**（5.62%）、`failed` 0；历史行数 **35,637,407**；ok 中 `net_value` 29,167 只（32,749,135 行）、`money_yield` 965 只（2,888,272 行）。
- `market_nav_snapshot` 仅 2026-12-29 一天 26,602 只（有效净值 24,299，缺净值 2,303）。

| 基金类型 | 清单数量 | 历史 ok | 空结果 | ok 率 | 历史行数 | 最早日期 | 最新日期 |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| 指数型-股票 | 6,742 | 6,439 | 303 | 95.51% | 5,197,352 | 2002-11-08 | 2026-12-29 |
| 混合型-偏股 | 6,432 | 6,191 | 241 | 96.25% | 6,733,786 | 2001-09-28 | 2026-12-29 |
| 债券型-长债 | 2,701 | 2,650 | 51 | 98.11% | 3,170,392 | 2003-09-30 | 2026-12-29 |
| 混合型-灵活 | 2,641 | 2,547 | 94 | 96.44% | 5,073,946 | 2001-12-18 | 2026-12-29 |
| 债券型-混合二级 | 2,226 | 2,141 | 85 | 96.18% | 2,241,091 | 2002-09-20 | 2026-12-29 |
| 债券型-中短债 | 1,597 | 1,558 | 39 | 97.56% | 1,667,510 | 2006-04-26 | 2026-12-29 |
| 混合型-偏债 | 1,554 | 1,509 | 45 | 97.10% | 1,751,562 | 2003-04-16 | 2026-12-29 |
| 股票型 | 1,362 | 1,301 | 61 | 95.52% | 1,632,209 | 2004-08-27 | 2026-12-29 |
| 债券型-混合一级 | 1,026 | 997 | 29 | 97.17% | 1,538,403 | 2002-10-23 | 2026-12-29 |
| 货币型-普通货币 | 975 | 966 | 9 | 99.08% | 2,894,077 | 2004-01-05 | 2026-12-29 |
| FOF-稳健型 | 859 | 859 | 0 | 100.00% | 473,928 | 2017-10-19 | 2026-12-29 |
| 指数型-固收 | 757 | 748 | 9 | 98.81% | 689,402 | 2003-10-25 | 2026-12-29 |
| unknown | 727 | 1 | 726 | 0.14% | 1 | 2026-12-29 | 2026-12-29 |
| 指数型-海外股票 | 414 | 410 | 4 | 99.03% | 466,459 | 2010-04-29 | 2026-12-29 |
| FOF-均衡型 | 360 | 312 | 48 | 86.67% | 289,513 | 2018-09-05 | 2026-12-29 |
| 债券型-利率债 | 355 | 351 | 4 | 98.87% | 379,972 | 2014-12-15 | 2026-12-29 |
| FOF-进取型 | 237 | 237 | 0 | 100.00% | 217,227 | 2017-11-06 | 2026-12-29 |
| 债券型-信用债 | 200 | 197 | 3 | 98.50% | 302,115 | 2012-05-17 | 2026-12-29 |
| QDII-混合偏股 | 159 | 154 | 5 | 96.86% | 162,118 | 2007-10-12 | 2026-12-29 |
| QDII-普通股票 | 111 | 104 | 7 | 93.69% | 136,155 | 2007-09-19 | 2026-12-29 |
| Reits | 103 | 85 | 18 | 82.52% | 555 | 2021-06-07 | 2026-11-16 |
| 指数型-其他 | 83 | 81 | 2 | 97.59% | 102,322 | 2013-07-18 | 2026-12-29 |
| 混合型-平衡 | 77 | 72 | 5 | 93.51% | 116,388 | 2001-09-21 | 2026-12-29 |
| QDII-纯债 | 62 | 62 | 0 | 100.00% | 122,047 | 2012-12-07 | 2026-12-28 |
| 混合型-绝对收益 | 42 | 41 | 1 | 97.62% | 72,171 | 2013-12-06 | 2026-12-29 |
| QDII-混合灵活 | 32 | 29 | 3 | 90.62% | 42,623 | 2013-02-05 | 2026-12-28 |
| QDII-混合债 | 28 | 27 | 1 | 96.43% | 46,620 | 2010-10-12 | 2026-12-28 |
| QDII-商品 | 27 | 26 | 1 | 96.30% | 53,748 | 2010-12-06 | 2026-12-29 |
| QDII-FOF | 11 | 11 | 0 | 100.00% | 11,661 | 2011-03-03 | 2026-12-28 |
| 货币型-浮动净值 | 8 | 8 | 0 | 100.00% | 14,069 | 2019-08-16 | 2026-12-29 |
| QDII-混合平衡 | 8 | 8 | 0 | 100.00% | 15,533 | 2016-12-19 | 2026-12-28 |
| QDII-REITs | 5 | 5 | 0 | 100.00% | 12,738 | 2011-09-23 | 2026-12-28 |
| 其他 | 3 | 3 | 0 | 100.00% | 6,155 | 2012-07-10 | 2026-12-25 |
| 商品 | 2 | 2 | 0 | 100.00% | 3,559 | 2015-08-06 | 2026-12-29 |
| REITs | 1 | 0 | 1 | 0.00% | 0 | — | — |
| **合计** | **31,927** | **30,132** | **1,795** | **94.38%** | **35,637,407** | 2001-09-21 | 2026-12-29 |

> 类型口径问题：`市场类型`中同时存在 `Reits`、`REITs`、`unknown`、`其他` 等重叠/不完整分类；`market_universe` 727 个 `unknown`（其中 726 个空结果）反映清单接口无法识别；ETF 与场外基金混在同一类型口径中，**无法直接支撑“ETF/指数基金优先”的类型轮动**。

### 4.2 正式库 120 只样本覆盖

| 项目 | 实际结果 |
| --- | --- |
| 基金/份额 | 120 只基金 / 149 个份额；生命周期：unknown 79、terminated 41（63 个终止份额，但 terminated_date 全空） |
| 基本档案完整度 | 名称 120/120、全称 119/120、公司 79/120、托管人 78/120、中文类型 79/120、成立日 78/120、跟踪指数 38/120、`needs_review=1` 41/120（正好 41 只终止样本） |
| 净值覆盖 | 147/149 份额有 NAV，313,203 行，2001-12-18~2026-12-29；86 个份额最新到 2026-12-29，61 个份额早于 2026-12（2020 前 18、2020-2023 37、2025 3、2026H1 3）；2 个份额无净值（020025、240021） |
| 费用规则 | 1,200 行 / 149 份额；management 149、custody 149、sales_service 146、purchase 306、redemption 450；effective_from 11、effective_to 0；证据等级 C 1,077、A 112、A- 11 |
| 分红 | 376 行 / 42 份额；全为 cash；`reinvest_nav` 0 非空；无公告日/发布日；000015 含 13 笔，其中 3 笔与公开净值不符 |
| 生命周期 | `fund_lifecycle_events` 49 行：established 8、terminated 41；event_date 37 非空；successor_fund_id 全 NULL；无更名/合并事件类型 |
| 规模/经理/申赎/持有期 | AUM 683 行/12 份额（非 PIT）；经理 46 行/12 只样本；申赎 12 行/单日 2026-11-19；持有期 12 行；开放封闭期 0 行 |
| 覆盖率评价 | 该 120 只样本是历史研究抽样，与全市场 31,927 只无可比覆盖关系；其中 41 只终止基金在 W26 全市场库 0 出现（见 §5.3） |

### 4.3 ETF、指数、日历覆盖小结

- ETF：`etf_pool` 46 只 / 116,609 行（至 2026-11-09）；`etf_daily_prices` 每只代码最大日期相同且均无 2026-11-10 之后数据；`etf_indicator_daily` 3 个版本均截至 2026-11-09；无 2026-11-10~2026-12-29 的 ETF 行情。
- 指数：`index_master` 10 个全部为 A 股/港股/主题价格指数（000012、000016、000300、000905、000906、000922、000942、399997、930930、H30184），无中证1000/中证A500/上证/创业板/科创50/标普500/纳指100/黄金/汇率/收益率/成交额；`index_daily` 全部截至 2026-11-20，无成交量/额。
- 日历：`trade_calendar` 9,040 行（1990-12-19~2027-12-31，含 2027 计划日）；`market_calendar_day` SZSE 8,034 行（2005 起）与 SSE 仅 1,096 行（2024 起）；`index_publication_calendar` 0 行；市场库无独立交易日历表，回测使用 `market_breadth_daily` 日期集合作为主轴（含 485 个非交易日历日期）。

### 4.4 更新机制、及时性与运维现状

| 项目 | 实际情况 | 判定 |
| --- | --- | --- |
| 正式库每日流水线 | Windows 任务 `JjAgentDailyPipeline` 存在且 Ready；上次运行 2026-12-30 09:00，结果 0，下次 2026-12-31 09:00；`reports/daily_pipeline/latest.json` 状态 ok，刷新 86 个正式库份额，最新净值日 2026-12-29，回测/前瞻的 readiness 为 **blocked**（4 个阻塞键：gates_open、validation_samples、data_completeness_p1、data_quality_non_ok）；latest 中 000051 前瞻观察 `REQUEST_FAILED`（写 `forward_observation/registry.json` OSError） | 仅覆盖 120 样本份额，不是全市场；存在前瞻观察失败与门禁阻塞 |
| 市场 Agent 每日任务 | `scripts/register_market_agent_task.ps1` 仅提供脚本（09:15 任务 `JjAgentMarketAgentDaily`），**Windows 计划任务中未注册**（系统中只有 `JjAgentDailyPipeline`）；`scripts/run_market_agent.py daily` 未被自动调度 | **未接入自动更新**；数据停留在 2026-12-29（抓取于 12-30） |
| 全量历史抓取 | 2026-12-30：首轮 31,927 代码 15:55:22~16:49:33（约 54 分 11 秒，4 线程/10 req/s）ok 30,127、empty 1,794、failed 6、rows 35,631,729；重试 6 只 16:50:33~16:50:35（ok 5、empty 1、rows 5,678）；最终 failed 0 | 可复现的成功记录，但为第三方单源全量抓取 |
| 最近成功更新日期 | 市场库数据日期 2026-12-29（fetch 2026-12-30 14:06，ingest 完成 16:50，metrics 17:10，decision/brief 17:13~17:14）；正式库数据日期 2026-12-29（流水线完成 2026-12-30 09:03） | 审计日 2026-12-31 尚无 12-30/12-31 新数据；相对审计时点滞后 2 天 |
| 数据修订/版本 | 全量抓取对单基金 `DELETE FROM market_fund_nav_history WHERE fund_code=?` 后重插（`history_ingest.py:367-381`）；快照对同日 `DELETE FROM market_nav_snapshot WHERE snapshot_date=?` 后重插（`store.py:617`）；无 revision/version 审计表；无每行 `fetched_at/published_at/source` | 无法追溯历史修订，存在静默改写风险 |

---

## 五、历史数据质量检查结果

### 5.1 全市场数据统计（按题目要求 1~10 项，W27 实际重算）

| # | 统计项 | W27 实际结果（market_agent.db） | 验证方式/说明 |
| --- | --- | --- | --- |
| 1 | 实际基金数量 | 清单 31,927 只（`market_universe`）；最新快照覆盖 26,602 只；状态表 31,927 只 | `SELECT COUNT(*)` |
| 2 | 有效基金数量 | 历史 ok 30,132 只（净值型 29,167 + 货币型 965）；最新快照有效净值 24,299 只 | `market_history_fund_status` / `market_nav_snapshot` |
| 3 | 有效历史净值记录数量 | **35,637,407 行**（净值型 32,749,135 + 货币型 2,888,272） | 实际 `COUNT(*)`（42.2 秒只读聚合），与 status 表 `SUM(row_count)` 完全一致 |
| 4 | 各基金类型数量 | 34 类，详见 §4.1 表（最大：指数型-股票 6,742、混合型-偏股 6,432、债券型-长债 2,701；unknown 727、Reits 103、REITs 1） | `market_universe` 分组 |
| 5 | 各类型历史覆盖率 | 详见 §4.1 表；总计 94.38%，各主要类型 93.5%~100%；unknown 仅 0.14%（1/727），REITs 0/1，Reits 82.52% | status ok/清单数量 |
| 6 | 数据最早/最新日期 | 2001-09-21 ~ 2026-12-29（货币 2004-01-05 起；不同基金首末日期不同）；`DISTINCT nav_date` = 8,215 个（含货币每日与期末非交易日） | 实际聚合 |
| 7 | 缺失数据比例 | 空结果基金 1,795/31,927 = **5.62%**；快照缺净值 2,303/26,602 = **8.66%**；全市场历史净值型按 A 股交易日历统计（基金自身首末区间内）：中位覆盖率 **98.93%**（缺失中位 1.07%）、10 分位 77.27%、25 分位 96.20%、75 分位 99.89%；覆盖率 <90% 的 4,440 只（15.2%）、<80% 3,036 只（10.4%）、<50% 1,482 只（5.1%）；长期缺口（最大连续缺失 >30 交易日）167 只、>60 日 146 只、>120 日 123 只、>250 日 90 只 | 逐行流式扫描 35,637,407 行（138 秒）与 `trade_calendar` 比对；口径为“交易日行的数量 / 首末交易日区间内交易日数”；未计非交易日行 |
| 8 | 重复数据数量 | `market_fund_nav_history` **0**（表结构 PK(fund_code, nav_date) WITHOUT ROWID 强制唯一）；正式库 `fund_nav_daily` 0；`etf_daily_prices` 0；`index_daily` 0；`market_history_fund_status` 无重复代码 0 | PK 结构与 SQL `GROUP BY ... HAVING COUNT>1`（正式/ETF/指数）；市场历史由 WITHOUT ROWID 约束保证 |
| 9 | 异常数据数量 | `quality_flag='outlier'` 基金 **144 只**，`outlier_days` 合计 **152 天**（单基金最多 2 天，规则 `|daily_return|>25%`）；`|daily_return|>10%` 16,166 行、`>100%` 24 行；单位净值/累计净值 <=0 均 0 行；`daily_return` NULL 0 行；`acc_nav` NULL 2,903,732 行（含货币全部 2,888,272 + 净值型 15,460）；典型异常：006401 2019-07-03 +4552.05%、006011 2018-07-31 +551.65%、004638 2018-04-23 +355.61%、519760 2018-04-04 +249.28%、013835 2026-10-09 +221.46%、960033 2019-06-26 +158.94%（该基金 2020-05-26 后停更） | 实际聚合 + 逐行流式扫描 |
| 10 | 最近一次成功更新日期 | 市场库：数据日期 2026-12-29，快照抓取 2026-12-30 14:06:09，全量历史抓取完成 2026-12-30 16:50:43，指标更新 2026-12-30 17:10:02，决策/简报 17:13~17:14；正式库：每日流水线完成 2026-12-30 09:03:51（数据日 2026-12-29） | `market_history_ingest_runs`、`market_fund_metrics`、`market_history_fund_status.fetched_at`、`reports/daily_pipeline/latest.json` |

### 5.2 日期口径、缺失、跳变与异常发现

1. **非交易日与期末日期污染（重要）**：
   - `market_fund_nav_history` 中周末行 722,637 条（净值型 78,222、货币型 644,415），不在 `trade_calendar` 的行 819,844 条（净值型 84,821、货币型 735,023），非交易日历的不同日期 2,125 个（其中周末不同日期 1,855 个）。
   - 净值型基金共有 18,854 只在某些周末有记录，并非随机噪声，而集中在中国基金定期估值日/期末：如 2024-06-30（周日）有 18,821 只净值型基金记录，全部 19,671 行中 18,821 为净值型，平均日收益 -7.6e-6，6,677 行为 0，其余有微小非零收益（例如 000015 1.1342→1.1343，`daily_return=0.0001`；110020 不变；006980 1.1056→1.1058，`daily_return=0.0002`）。2023-12-31 有 17,450 只、2022-12-31 有 14,920 只、2019-06-30 有 6,068 只（全部日收益 0）、2018-12-31 有 5,389 只（全部 0）等。
   - `market_breadth_daily` 共 6,575 个日期，对比 `trade_calendar`（2001-09-21~2026-12-29 内 6,129 个交易日）：**485 个日期不是交易日**（其中 380 个周末），且覆盖的 A 股交易日为 6,090 个（另有 39 个交易日完全没有记录）；非交易日中 23 个日期 `fund_count>=100`，13 个 >=500，9 个 >=1,000，5 个 >=5,000，3 个 >=10,000（2024-06-30 18,821、2023-12-31 17,450、2022-12-31 14,920）。
   - 这些日期被写入 `market_breadth_daily` 并成为 `backtest_universe` 的主日期序列（`backtest_universe.py:214-224`），将导致“200 日均线”“月度最后一日信号”“T+1 执行”混入非交易日/期末估值日；不是简单的显示问题，而是回测日历与收益序列口径缺陷。
2. **停更与长期缺口**：
   - `market_fund_metrics` 中最新净值早于 45 天阈值（2026-11-14）164 只，早于 2026Q4（2026-10-01）128 只，早于 2026 年 95 只，早于 2025 年 74 只；典型如 960033 最后净值 2020-05-26；131 只（74+54+? 以 status 分桶）在 2026-10~11 或更早结束。
   - 净值型长期缺口：最大连续缺失交易日 >30 日的 167 只、>60 日 146 只、>120 日 123 只、>250 日 90 只；最大如 470030（1547 行，2012-05-09~2026-12-29，最长缺口 2,016 个交易日）、485022（1282 行，2013-01-28 起，最长缺口 1,968 日）、006083（仅 8 行，2018-10-25~2026-12-08，最长缺口 1,963 日）、270046（1521 行，缺口 1,869 日）。这些基金在指标计算中按“行数”计算 200 日/252 日窗口（`analytics.py:116-301`），期间实际跨度可能远超/不符交易日数；在回测矩阵中会被前向填充（见 §7），不能当作连续交易数据使用。
   - 对 DB 本身：没有向历史表补假日净值行；但分析/回测的派生矩阵会 `ffill`（`backtest_universe.py:159-170`、`strategy.py:385-389`），停更后仍延续最后净值/收益。
3. **异常跳变与异常值处理**：
   - `compute_fund_metric_row()` 仅以 `|daily_return|>25%` 计数 `outlier_days`，并将整只基金标记 `quality_flag='outlier'`（`analytics.py:159-160,299-300`），默认在 `screen_funds`、`decision.select_sleeve_candidates`、`backtest_universe._load_candidates` 被排除；但原始异常行仍保留在 `market_fund_nav_history`，没有修复/标记到行级，也没有异常事件表。
   - 24 行 >100% 的极端值（如 006401 2019-07-03 +4552.05%、006011 2018-07-31 +551.65%、004638 2018-04-23 +355.61%）显然不可能由正常净值波动解释，可能是份额折算/拆分/数据源错误；当前没有核验机制或拆分事件对应表（全市场无 ETF/基金拆分事件表，只有正式库 34 个 ETF 的 corporate_actions）。
   - `|daily_return|` 在 10%~25% 的 16,166 行未被标记，可能包含可转债、杠杆/QDII、定开等正常波动，也可能包含异常；未逐条核验（未验证）。
4. **重复与内部一致性**：市场历史表 PK 强制唯一；正式库 NAV/ETF/指数重复 0；市场状态表 31,927 与清单 31,927 一一对应（`funds_in_history_not_status_ok=0`、`status_ok_not_in_history=0`），status `SUM(row_count)` 与实际 `COUNT(*)` 一致，均为 35,637,407。
5. **市场宽度与指数数据完整性**：
   - `market_breadth_daily.median_return` 6,575 行全 NULL（构建时故意不填；不伪造，但导致依赖中位数的历史市场判断缺失）；`up_ratio` NULL 29 行；`fund_count` 早期低至 1（如 2001-09-21 仅 1 只），区间 1~28,698；等权复合指数从 1 到 9.3267189234（2026-12-29），非官方指数且只覆盖当前清单可抓取基金。
   - `index_daily` 10 个指数 `close` 非空、无重复，但 `volume` 与 `amount` 全部 NULL；`return_basis='unknown'`；`index_publication_calendar` 0 行；无指数发布/生效日期，无法做严格的时点基准对比。

### 5.3 幸存者偏差专项检查

| 检查问题 | 实际结果 | 结论/影响 |
| --- | --- | --- |
| 是否包含已清盘基金 | 正式样本 `fund_master` 41 只 `lifecycle_status='terminated'`（63 个终止份额）；**在 `market_universe` 中 0/63，在 `market_history_fund_status` 中 0/63，在 `market_fund_metrics` 中 0/63** | W26 全市场库完全缺失这批已终止基金；当前清单来自 `fund_name_em` 当前存续集合，清盘/退出基金整体未系统纳入 |
| 是否包含已终止 ETF | `etf_pool` 46 只全部 `active`，无终止 ETF；46 只 `last_trade_date` 全部 2026-11-09；无退市 ETF 清单 | 至少现有 ETF 池没有终止 ETF；全市场 ETF 退市历史无法确认（未验证/大概率缺失） |
| 是否保留历史名称/类型变化 | 市场库无名称/类型历史表或版本列；`market_universe`/snapshot/metrics 均为当前名称/类型；正式库 `fund_master` 当前名称/类型 + 49 条生命周期事件仅成立/终止，无更名/类型变化字段（`fund_entity_old` 仅出现在公告 detail 且多为同名） | **没有**历史更名/类型变化；历史研究只能用当前名称/类型回填 |
| 是否识别合并/代码变更 | 市场库无代码映射/合并表；正式库 `fund_lifecycle_events.successor_fund_id` 0 非空；无 `fund_code_history`/`successor` 映射表 | **没有/无法识别**基金合并与代码变更 |
| 历史回测基金池是否仅当前存续 | `backtest_universe._load_candidates()`（`backtest_universe.py:66-112`）`JOIN market_nav_snapshot s ON s.fund_code=m.fund_code AND s.snapshot_date=?`（最新 2026-12-29），只保留当前快照中 `purchase_state IN ('open','limited','suspended')` 的基金，再排除锁定期/货币/FOF/非 ok；W25 `strategy.CANDIDATES` 为手工选择的 6 只当前存续场外基金（`strategy.py:49-104`）；正式回测 507 次使用当前 46 只 ETF 池中的 6 只活跃 ETF，数据截止 2026-11-09 | **是**：所有实际回测（固定 6 基金、473 候选动态选基、正式 ma_trend）均基于当前存续/当前快照集合，存在系统性幸存者偏差；回测结果偏乐观 |
| 退市/清盘历史数据缺失的影响 | 缺少清盘/合并/终止基金，尤其 2015-2026 熊市或清盘高峰的失败样本未进入样本；同时 `history_start <= start-400d` 又排除了回测起点之后成立的新基金，使 2017-2026 年动态选基池只包含“2015-11 前成立且 2026 年底仍存续的场外基金”（473 只） | 历史年化、回撤、胜率、趋势信号有效性都被高估或失真；9.23% 与 7.64% 不能用于估计未来可实现收益或验证策略稳健性 |
| 其他迹象 | 164 只 stale 基金虽仍在历史表但被 screen/类型/决策过滤；3,537 只 metrics 基金不在最新快照中（指数型-股票 1,651、货币 964、FOF 470、Reits 85 等），多为场外/ETF/份额差异；`market_universe` 无历史存续区间，无法按历史时间筛选当时存在的基金 | 历史“基金池随日期变化”无法还原，只能近似用当前清单回溯 |

### 5.4 净值/分红/费用/规模/指数口径问题

1. **正式库 000015 三笔分红记录冲突（实证）**：
   - 正式库 `fund_dividends` 中 000015（share_class_id=23）有 13 笔分红，其中 2024-11-12（0.034 元/份）、2025-11-12（0.036）、2026-11-11（0.033）三笔；
   - 正式库 `fund_nav_daily` 对应日期单位净值/累计净值未出现除息下跌：2024-11-11 unit 1.1433 → 11-12 1.1442（+0.08%）、acc 1.5339→1.5348；2025-11-11 1.1805→11-12 1.1809（+0.03%）；2026-11-10 1.2135→11-11 1.2127（-0.07%，远小于 0.033/1.213≈2.7%）；
   - 市场库同源 `pingzhongdata` 的 `daily_return` 在这三天分别为 0.0008、0.0003、-0.0007，亦无 2.7% 除息跳升；对比真实大额分红 2023-12-19（0.115 元/份），单位净值 1.2445→1.1296（-9.23%）而 `daily_return=+0.0001`，说明 `equityReturn` 在该真实分红日确实是含分红再投的总收益口径。
   - W26 已通过 `rebuild_strategy_history_from_market()` 重建策略历史、避免这三笔异常分红，固定策略参考回测从 W25 的旧 8.00% 修正为 **7.64%**（`reports/evidence/w26_full_market_system/consistency_check.json` 6 只候选与全市场指标 3 年收益差最大 -0.00011）；**但正式库 `fund_dividends` 中的这三笔记录在本轮审计时仍然存在**（审计不修改），`store.py:1200-1211` 的 `seed_strategy_history()` 仍会读取正式库分红表，存在再次引入错误分红的代码路径。
2. **日收益字段/总收益口径不一致**：正式库 `fund_nav_daily.daily_return` 313,203 行全 NULL，`fund_dividends` 仅 376 行/42 份额；市场库用 `equityReturn` 作为 `daily_return` 且无独立分红事件表，只抽验了 000015，没有全市场逐只分红核验（未验证）。W25 固定策略历史存于 `strategy_nav_history` 且 `dividend_per_share` 全 0，分红事件本身不可从策略历史追溯。
3. **费率历史不可用**：`fund_fee_rules` 1,200 行中 `effective_from` 只有 11 行、`effective_to` 0 行，`holding_days_basis` 全 NULL；来源 1,088 行 fundf10.eastmoney（多为 C 级证据），只有 112 行 A 级+11 行 A- 来自官方文件；无历史费率调整序列；`fund_subscription_status` 仅 12 份额 2026-11-19 单日快照。
4. **规模语义问题**：`fund_aum_history` 的 detail 自身明确平台观测日期不保证等于报告期末、无公告发布日期，`point_in_time_usable=false`；675/683 行为 C 级，8 行无证据等级；`report_date` 包含 2026-11-19 等非季末日期，分布 139 个日期，证明不是规范季报期末；不能作为过去某日当时可见的规模/持仓特征。
5. **指数口径**：10 个指数全部 `return_basis='unknown'`；`index_daily` 的 `volume/amount` 全 NULL；无发布日/生效日历；TR 原始层 12 序列中只有 10 条映射验证通过（000012 的两条映射比值 <1 未通过），且未与价格指数合并；不能直接用于回测基准或因子。
6. **ETF 口径**：46 只 ETF 的 `adjusted_close` 149 行 NULL、193 行 warning；qfq 历史可能在后续分红/拆分时整体变化（前复权序列随除权日改变），没有不可变原始价格与复权快照的版本关联；没有折溢价/IOPV/跟踪误差/流动性/份额；且截至 2026-11-09，明显过期。

### 5.5 可复现性与运维质量问题

- 市场库所有抓取与指标更新均在同一路径覆盖写：抓取单基金先删后插；`market_fund_metrics`、`market_breadth_daily`、`market_type_metrics` 每次 `DELETE` 全部后重建（`analytics.py:427-440`）；没有历史版本、变更日志或回滚点。
- `market_fund_nav_history` 没有任何逐行来源或抓取时间，所有行统一来自 `eastmoney.pingzhongdata`；无法区分原始更正、接口异常、未来补录。
- 正式库最新每日流水线 readiness 为 blocked，且前瞻观察出现 000051 写入 registry 的 OSError；门禁/质量记录不能忽略，但这轮只作为运维事实记录，不修复。
- 测试文件（`tests/test_w25_market_agent.py`、`tests/test_w26_full_market_system.py` 等）及 W26 证据记录“20 passed/167 passed”，但它们验证接口/解析/临时库行为，**不能替代投资决策能力与数据时点验证**；本轮未重跑全量测试（审计不是开发回归）。

---

## 六、历史时点还原能力评估

### 6.1 逐项评估（对应题目 8 问）

| # | 问题 | 结论 | 证据/代码定位 |
| --- | --- | --- | --- |
| 1 | 能否查询某只基金在历史日期的真实可用数据？ | **部分满足** | 可按 `fund_code + nav_date` 从 `market_fund_nav_history` 查到单位/累计净值与 `daily_return`（如 000015 可查 2023-12-19）；正式库 `fund_nav_daily` 也可按份额+日期查；但无 `published_at/available_at`，不能证明该数据在历史日期当时已公开；API `get_fund_full_profile()`（`analytics.py:545-626`）只返回当前指标+最新快照，不提供任意 as_of 查询 |
| 2 | 能否查询某个历史日期当时的基金类型和状态？ | **不满足** | `market_fund_metrics` 每基金仅 1 行当前 `fund_type`/`name`（`analytics.py:304-440`）；`market_nav_snapshot` 仅 2026-12-29 一天；`market_universe` 仅当前清单；正式库 `fund_master` 当前快照 + 样本 49 条生命周期事件；无类型/名称历史表；`assign_sleeve()` 仅按当前名称/类型（`decision.py:89-121`） |
| 3 | 能否还原当时基金的申购状态？ | **不满足** | `market_nav_snapshot` 只有 1 个 snapshot_date=2026-12-29（26,602 行）；正式库 `fund_subscription_status` 仅 12 行/单日 2026-11-19；无历史申赎/限购额度序列；`market_universe_snapshots` 仅 1 行 |
| 4 | 能否还原当时基金规模和持仓？ | **不满足** | 无持仓/前十大/行业/资产配置/ETF 份额/资金流表；`fund_aum_history` 仅 12 份额，683 行中 675 行证据 C 且 `point_in_time_usable=false`、`disclosed_at` 全 NULL；没有定期报告披露日期与报告期结构 |
| 5 | 能否保证策略只使用信号日期之前已经公开的数据？ | **不满足/未验证** | 代码在价格窗口层面只用 ≤t 历史（`backtest_universe.py:252-348`；`strategy.py:427-491`），但无每行发布时间，无法验证 QDII/延迟披露基金；回测使用当前基金池、当前分类、当前申购状态、当前快照（`backtest_universe.py:66-112`、`decision.py:124-158,179-241`）；`compute_fund_metric_row` 无 as_of 参数且总是用全历史到最新（`analytics.py:116-301`）；`build_full_universe_target(as_of=...)` 的 as_of 仅用于结果标签（`decision.py:499-502`），不截断数据/快照；无法保证历史可复现 |
| 6 | 是否存在使用当前基金列表回测历史策略的情况？ | **是（已定位）** | `backtest_universe._load_candidates()` 强制 `JOIN market_nav_snapshot s ... AND s.snapshot_date = ?` 最新 2026-12-29（`backtest_universe.py:68-90`），并过滤当前 `purchase_state`；W25 `strategy.CANDIDATES` 为手工 6 只当前存续基金（`strategy.py:49-104`）；W26 决策基于当前快照；正式 `backtest_runs` 使用当前 46 只 ETF 池中的 6 只；正式样本 41 只终止基金/63 个终止份额被全市场库排除 |
| 7 | 是否存在使用当前基金分类回填历史的情况？ | **是（已定位）** | `analytics.compute_all_market_metrics()` 从 `market_universe` 和最新快照读取当前 `fund_name/fund_type` 写入指标（`analytics.py:315-333`）；`_load_candidates` 中 `assign_sleeve(item)` 使用当前名称/类型（`backtest_universe.py:97-109` 调用 `decision.assign_sleeve`，`decision.py:89-121`）；无历史分类版本表，属于回填 |
| 8 | 是否有晚于决策日期发布的数据被提前用于回测？ | **未验证（结构性高风险）** | `market_fund_nav_history` 无 `published_at`/可用日；`index_publication_calendar` 0 行；`fund_aum_history.disclosed_at` 全 NULL；回测以 `nav_date` 当作信号日、次交易日 T+1 收盘执行（`backtest_universe.py:367-389`、`strategy.py:465-503`），未建模 QDII T+1/T+2 净值披露、基金公告滞后、非交易日期末净值；因此不能证明“不存在提前使用”，应视为未验证且存在时点泄漏风险 |

### 6.2 能力分级总结

| 能力 | 当前状态 | 说明 |
| --- | --- | --- |
| 查询单基金历史原始净值序列 | 可以 | 需要直接写 SQL/调用内部查询；无统一 as-of API（当前 `/api/market-agent/fund/{code}` 仅返回当前指标+最新快照） |
| 还原某历史日的基金池、名称、类型、上市/终止状态 | 不能 | 无历史清单、无生命周期日期、无更名/合并映射 |
| 还原某历史日的申购/赎回状态、限额、费率 | 不能 | 仅单日快照/12 份额样本；无 effective-dated 版本 |
| 还原某历史日的规模、份额、持仓、行业分布 | 不能 | 无持仓/份额/行业表；AUM 仅 12 份额且明确非 PIT |
| 按历史时点从可用数据重建指标/市场宽度 | 不能可靠完成 | 指标只存当前一行；宽度历史是用当前清单回算；缺发布时间/修订版本；含期末非交易日 |
| 历史回测反事实复现 | 不能 | 当前基金池/分类/快照/初始资金/成本规则均不等价于当时系统 |

**结论**：当前系统**不能还原过去某交易日当时系统可见的信息**。它只能回答“现在回看这段历史净值序列算出的统计是什么”，不能回答“当时如果站在那一天，能看到什么并据此决策”。这是与“长期实盘前瞻验证”目标之间最大的能力缺口。

---

## 七、未来数据泄漏风险检查

### 7.1 结论

- **价格窗口层面**：`backtest_universe.compute_target(t)` 只读取 `tri[:, t]`、`t-252`、`t-126`、`[t-199:t+1]`、`[t-199-slope:t+1-slope]`；`strategy._run_engine()` 的 `active_map[code][i]` 仅由 ≤i 数据计算；信号在月末日产生、pending 下一交易日收盘执行（`backtest_universe.py:367-389`；`strategy.py:465-503`）。未发现直接读取未来价格/收益的显式未来函数。
- **但研究结论层面存在不可忽略的结构性前视/选择偏差**：当前基金池、当前分类、当前申购状态、无发布时间/可用时间、幸存者偏差、初始建仓零成本于起始日收盘、回测日历混入非交易日、ffill 延续停更基金、风险指标沿用上期收益等。因此**不能将“代码注释写着无未来函数”或“测试通过”视为无未来数据泄漏**；当前回测不满足时点无泄漏要求。
- `build_full_universe_target(as_of=...)` 的 `as_of` 仅影响输出标签（`decision.py:499-502`），不会把输入截断到 as_of；若有人用 `as_of=历史日期` 调它，会得到用最新数据算出的结果并标上历史日期，属于可被误用的高风险接口。

### 7.2 代码级风险清单

| # | 风险 | 级别 | 代码位置 | 机制与影响 | 后续整改方向（本轮不修改） |
| --- | --- | --- | --- | --- | --- |
| F1 | 幸存者偏差/当前基金池回测历史 | 高 | `app/market_agent/backtest_universe.py:66-112`（`_load_candidates`，JOIN 最新快照、purchase_state 过滤）；`app/market_agent/strategy.py:49-104`（固定 6 只当前场外基金）；正式 `backtest_runs` 用当前 46 ETF 池中的 6 只 | 排除 41 只终止基金/63 终止份额及所有历史清盘/合并基金；2017-2026 回测池 473 只只含 2015-11 前成立且 2026 存续的场外基金；收益偏乐观 | 建立含退市/清盘/合并基金的历史全量清单；回测 universe 按信号日存在与当时可申赎状态逐日构建；禁止 `JOIN` 最新快照生成历史池 |
| F2 | 当前名称/类型回填历史分类 | 高 | `app/market_agent/decision.py:89-121`（`assign_sleeve` 按名称/类型）；`backtest_universe.py:97-109`；`analytics.py:315-333`（从 `market_universe`/最新 snapshot 取名称类型写入指标） | 历史信号按 2026 年的分类分桶（如基金改名、转型、风格漂移、ETF/场外识别），回测结果不可复现且带后见之明 | 建立 effective-dated 分类/更名/转型历史；回测使用信号日 as-of 分类；保存每条信号的分类快照 |
| F3 | 当前申赎状态/限购用于整个历史 | 高 | `backtest_universe.py:82`（`s.purchase_state IN ('open','limited','suspended')` 来自 2026-12-29 快照）；`decision.py:124-158`（`LEFT JOIN` 最新快照） | 历史任一时点是否存在、是否开放、是否限大额均按 2026 状态处理；当前快照只有 1 天，无法回测当时不可买/暂停的基金 | 抓取/保留每日申赎状态与限购额度历史；回测时点过滤/模拟限购；快照每日不可变留存 |
| F4 | 无发布时间/可用时间，无法证明无前视 | 高（未验证） | `market_fund_nav_history` 表结构（无 source/published_at/fetched_at）；`history_ingest.py:88-175`（只有 nav_date）；`store.py:343-345`（正常化快照用最新列日期）；`backtest_universe.py:375-389`；`strategy.py:465-503`；`index_publication_calendar` 为 0 行 | QDII/海外/FOF 净值常 T+1/T+2 披露；同一天多个净值日期混合；回测按 NAV 日期当信号日无法证明当时可见；指数/规模公告日缺失同理 | 每行增加 `published_at/available_at/source/fetched_at/version`；引入官方披露日历；回测信号只在 `available_at<=signal_time` 使用；QDII 单独延迟规则 |
| F5 | 起始日同收盘建仓且无初始交易成本 | 中 | `backtest_universe.py:367-370`（`w, init_info = compute_target(start_idx)` 后 `equity[0]=1.0`，无成本）；`strategy.py:465-470`（`curve[start_idx]=1.0`，初始 `w0` 无成本） | 起始日收盘信号与成交在同一收盘价完成，未扣除初始买入成本；造成收益轻微高估，且不是 T+1 规则 | 初始建仓按 T+1 与真实费率扣成本；或回测起点前提供 warmup 后按统一执行规则建仓 |
| F6 | ffill 缺失/停更延续，未处理退市/折算 | 中 | `backtest_universe.py:159-170`（从首个观测日到结束日 ffill `cur`）；`strategy.py:385-389`（按 master_dates 前值填充）；`analytics.py:116-301`（指标按行序列且无日历对齐）；`decision.py:600-608`（风险按上日收益延续 `last_ret`） | 停更/长期无净值基金被前值填充成 0 收益并可能被评分选中；波动/夏普失真；组合风险在缺失日重复上日收益而非 0/NA；持有期内清盘无法模拟 | 引入交易日历对齐；停牌/无净值日标记；超过阈值视为不可交易并强制退出；止损/清盘事件建模；风险指标缺失日显式处理 |
| F7 | 非交易日/期末估值日混入主日历 | 中 | `analytics.py:304-440`（遍历全部 nav_date 生成 breadth）；`backtest_universe.py:214-224`（回测 `dates` 直接取 `market_breadth_daily.trade_date`）；`:388-389`（按月变化触发信号） | 6,575 日期中 485 个非交易日（含 2024-06-30 18,821 只基金）；会多出伪交易日、改变 200 日均线/252 日窗口、月末触发日与 T+1 执行日；含 6,677 个零收益/微小收益期末点 | 历史行情按官方交易日历归一化；期末估值日单独字段/剔除；回测日期与信号执行统一用含休市标记的交易日历 |
| F8 | 风险指标/当前组合不可历史复现 | 中 | `decision.py:545-617`（`_align_portfolio_returns` 取最新目标权重回溯 1095 天、日期并集+重复上日收益）；`decision.py:619-687`（`compute_portfolio_risk` 用当前 `target_weights` 计算过去 3 年）；`decision.py:346-543`（`build_full_universe_target` 选基当前；`as_of` 只改标签 499-502） | 当前目标组合的“近 3 年风险 7.54%”是对当前选出的基金权重回看历史，不是当时策略真实路径；`as_of` 参数无法阻止 lookahead；会被误当作历史策略业绩 | 组合风险只作为当前配置的事后压力近似并显著标注；历史策略业绩必须由逐日 walk-forward 引擎生成；as_of 参数真正过滤所有输入或删除 |
| F9 | 指标/宽度仅保留当前快照 | 中 | `analytics.py:304-440`（每次删全表 `market_fund_metrics` 后重建；来源当前元数据）；`market_fund_metrics` 单行/基金；`get_market_regime(as_of=...)` 存在（`analytics.py:797-`）但 `get_full_market_overview()` 固定最新（`analytics.py:909-939`） | 无法供历史回测按日读取当时指标；只能后验重算且容易把当前分类/当前全量带入；`get_full_market_overview` 不支持 as_of 传参 | 设计按日/as_of 指标快照与版本化；或提供严格 as-of 计算函数并测试信号日可用截止；保存每次决策时的数据版本 |
| F10 | 分红/费用历史缺失与口径冲突 | 中 | `store.py:1162-1219`（`_query_formal_fund_history` 读取 `fund_dividends` 当前表，1200-1211）；`fund_dividends` 000015 三笔异常记录未清理；`fund_fee_rules` 无历史 effective；`market_fund_nav_history` 无分红事件表 | 使用正式库分红构建总收益会重新引入 000015 虚增（W25 旧 8.00% vs 修正 7.64%）；`equityReturn` 仅抽验 000015，其他基金分红处理未逐只验证；费用无历史无法还原交易成本 | 建立权威分红/拆分事件表（含公告日、除息日、到账日、来源证据）；清理/标记冲突前不覆盖正式库，先建立只读校验和对账；费用 effective-dated 表 |
| F11 | 策略/参考回测样本与目标不一致 | 中（方法论偏差） | `decision.py:689-723,742,753`（参考回测用固定 6 样本 `_reference_backtest`，而当前选基来自全市场）；`backtest_universe.py:393-424`（再加全市场 473 动态回测）；`strategy.py:49-104` | 把固定 6 基金历史 7.64% 作为当前全市场目标组合的历史参考、再把 473 只动态回测 9.23% 并列展示，容易误导；三者规则/样本/换手/风险不同 | 停止新增策略分支；统一为一个可复现研究策略族并共享数据契约；参考回测与目标选基同源；明确历史结果仅研究参考 |
| F12 | ffill 与停更/异常基金筛选不一致 | 低-中 | `backtest_universe.py:101-109` 仅 `quality_flag ok`，未检查 `history_end` 45 天；`screen_funds` 与类型轮动有 45 天过滤（`analytics.py:393-403,685-694`），`_load_candidates` 没有 stale 过滤 | 164 只 stale 基金若仍在当前快照中可能进入 473 候选（或因历史区间满足入选），在停止后靠 ffill 维持 0 收益继续留在组合；不同模块筛选口径不一致 | 统一 stale/停更/退市判定与强制退出规则；所有研究/筛选/回测共享同一数据质量契约 |
| F13 | `parse_pingzhongdata` 对源数据无条件信任 | 低-中 | `history_ingest.py:88-175`（`equityReturn` 直接/100 作为 `daily_return`；`Data_ACWorthTrend` 补日期）；`history_ingest.py:367-381` 全量覆盖重插 | 第三方源可能含异常/修订/非交易日数据；已发现 152 个 >25% 异常日、18k 只基金融入期末周末日；全量重抓会静默覆盖，无法追溯修订 | 原始 payload 存档哈希；逐基金校验与异常修复流程；历史版本化；第三方 vs 官方源对账 |
| F14 | ETF/场内体系未接入且无映射 | 高（数据缺口而非前视） | `decision.py:179-241`（要求 snapshot_date）；`backtest_universe.py:68-90`（JOIN 快照）；`etf_pool`/`etf_daily_prices` 未在 `market_agent` 代码中引用（全库代码检索无引用）；`market_agent` 46 ETF 仅有 NAV | ETF 优先目标无法落到场内价格/费用/交易规则；若未来直接拿 `market_fund_metrics` 的 ETF 净值当 ETF 交易价，会混用口径导致错误信号 | 以 ETF 场内价格/复权/IOPV/折溢价建立独立 ETF 数据层；建立 ETF↔指数↔联接映射；策略/回测按交易场所区分规则 |

### 7.3 已确认“相对正确”的实现（避免以偏概全）

- `backtest_universe.compute_target(t)` 没有使用 `t` 之后的价格（`backtest_universe.py:252-348`）。
- `strategy._run_engine()` 的信号矩阵仅由左侧行情前缀计算（`strategy.py:427-463`）；执行顺序为月末 T 日收盘产生信号→T+1 日先计旧持仓收益再按新权重扣成本（`strategy.py:465-503`），与“T+1 收盘成交”一致，未把 T+1 收益错误归给新权重。
- `_load_candidates()` 额外检查 `history_start <= start-400d` 以保证回测起点有足够 warmup，避免用回测期间新成立基金直接回测（但也带来选取偏差，见 F1）。
- `outlier_days/quality_flag` 对极端单日波动做标记并在默认筛选中排除（`analytics.py:159-160,684`）；不伪造缺失日净值行；`median_return` 留 NULL 而非编造。

---

## 八、当前策略的数据支撑情况

### 8.1 逐项匹配评估（题目 8 项）

| # | 问题 | 判定 | 证据/说明 |
| --- | --- | --- | --- |
| 1 | 当前策略使用的数据是否完整？ | **不满足**（对最终产品）/ 仅部分满足场外净值研究 | 策略只用 `market_fund_nav_history` 日收益/单位净值与 `market_nav_snapshot` 当前申赎状态；缺 ETF 场内价格/折溢价/份额、指数与宏观（收益率/汇率/成交额）、持仓/规模、历史费用、历史申赎状态、历史分类、发布时间、退市样本；正式库深层数据（持仓/费率/规模）不是全市场 |
| 2 | 200 日均线是否使用真实可用的历史交易数据？ | **部分满足** | `analytics.py:266-280` 对每基金自身净值和日期序列（非交易日历）后 200 个观测点求均值；`strategy._align_histories()` 按 6 基金日期并集+前值填充后计算 200 个主序列点（`strategy.py:351-391,427-463`）；`backtest_universe` 按 `market_breadth_daily` 日期（含 485 个非交易日/期末日）对齐并 ffill（`backtest_universe.py:115-170,300-320`）。用的是场外基金单位净值构成的总收益指数，不是 ETF 场内成交价；“200 日”不是严格 200 个 A 股交易日；不能算“真实可用交易数据”。 |
| 3 | ETF 场内交易价格与基金净值是否混用？ | **不满足（未统一且存在混用风险）** | 两套体系：正式库 `etf_daily_prices` 是 46 只 ETF qfq 场内价格（至 2026-11-09），市场库 46 只 ETF 有 118,934 行净值历史（至 2026-12-29，来自 `pingzhongdata`，且不在快照中）；W26 决策/回测不使用场内价格，只用场外净值；`market_fund_metrics` 对 46 只 ETF 也按净值计算指标，若被当成 ETF 可交易价格使用就会混用；没有 IOPV/折溢价与净值-价格映射。 |
| 4 | 是否有足够的数据计算真实交易成本？ | **不满足** | W26 所有回测仅单边固定 `COST_ASSUMPTION_ONE_WAY=0.002`（0.20%）（`strategy.py:40`；`backtest_universe.py:185`）；无佣金、申购费折扣、赎回费按持有天数阶梯、管理/托管费年费计提、ETF 经手费/印花税/过户费、买卖价差、冲击成本；正式库 `fund_fee_rules` 1,200 条中 effective_from 仅 11、effective_to 0、C 级 1,077；`fund_holding_period_rules` 12 条无生效期间；`etf_daily_prices` 有 46 只成交额但未用于滑点/流动性建模。 |
| 5 | 是否有申购、赎回费用和交易佣金的历史变化？ | **不满足** | `fund_fee_rules` 为当前静态快照（绝大部分 effective_from NULL、effective_to 全空），仅覆盖 149 样本份额；无按年份的费率调整历史；正式库无交易佣金/ETF 佣金/印花税表；`fund_subscription_status` 仅 12 份额单日 2026-11-19；`market_nav_snapshot` 仅当前 `fee_rate`（26,536/26,602，多为申购费文本），无历史。 |
| 6 | 是否能模拟实际买入、卖出和资金到账？ | **不满足**（W26 回测）/ 部分具备（正式库独立引擎） | W26 `strategy._run_engine` 与 `backtest_universe.run_full_universe_backtest` 只做权重日收益复合与成本扣减：T 日收盘信号→T+1 日收盘调整（`strategy.py:465-503`；`backtest_universe.py:372-389`），不模拟:申购 T+1 确认/份额确认、赎回 T+1~T+7 到账、QDII T+2/T+3、最低持有期/赎回费持有天数、最小申赎金额/限大额每日额度、现金管理/零钱、分红再投到账（策略历史 dividend_per_share 全 0）、税费。正式库 `app/fund_backtest`（engine/ledger/holding/fees）有订单、成交、佣金/印花税/过户费、现金账本，但其回测 `initial_cash=1,000,000`、ETF 数据截至 2026-11-09，且未接入 W26 `market_agent` 决策/回测。 |
| 7 | 是否能区分场内 ETF 和场外指数基金的交易规则？ | **不满足** | 数据层无统一 `venue`/交易规则字段；`market_agent` 快照/决策只覆盖场外开放式（46 只场内 ETF 被排除）；无 T+0/T+1 差异（跨境/黄金/债券 ETF 等）、100 份整数倍、涨跌停/价格笼子、盘口价差、IOPV 折溢价、场内佣金/免印花税等规则；无 ETF↔场外联接/指数基金的映射；仅名称/代码前缀推断（不可靠）。 |
| 8 | 是否能支持 1万～5万元的小资金交易模拟？ | **不满足**（尚未验证） | W26 回测无资金账户、无最小申购 10 元/份额取整、无 ETF 100 份手数、无最低佣金 5 元/小额费用占比、无单日限购额度、无最低持有/赎回费、无现金留存/再平衡阈值；正式库 `backtest_runs.initial_cash` 均为 1,000,000 元；正式库 `fund_share_classes.min_purchase=0 非空 0/149`，仅 `fund_subscription_status` 12 条样本中 min_purchase=10.0；无法验证 1万～5万元下的可执行性/费用拖累/分散度。 |

### 8.2 当前策略与目标组合的实际数据状态

1. **W25 固定 6 基金 8% 目标策略**（`app/market_agent/strategy.py`）：
   - 6 只候选全为场外基金：110020 易方达沪深300ETF联接A、090010 大成中证红利指数A、050025 博时标普500ETF联接A、270042 广发纳斯达克100ETF联接A、000216 华安黄金ETF联接A、000015 华夏纯债债券A；
   - 基准权重 15%/10%/10%/25%/25%/15%；月末信号，T+1 收盘执行，单边成本 0.20%；200 日均线且 20 日斜率为正；
   - 统一全市场历史口径重算（2016-01-04~2026-12-29，10.98 年）：CAGR 7.6379%、累计 124.45%、MDD -12.5801%、年化波动 7.3679%、Sharpe 0.7985、换手 1.21 倍/年；0/0.1/0.2/0.3/0.5% 成本敏感性 → 8.1609%/7.8991%/7.6379%/7.3772%/6.8572%；60/40 基准 3.8057%，沪深300 3.4628%；目标差 -0.3621 个百分点。**这些都建立在无 ETF 场内价格、无历史申赎/费用、仅 6 只手工选取当前存续基金的数据之上。**
2. **W26 当前全市场决策目标**（`decision.build_decision`，生成于 2026-12-30 17:13）：
   - 数据日 2026-12-29；中期状态 risk_off（评分 15.4）；目标权重：006980 国寿安保泰恒纯债债券 39%、006212 东方臻选纯债债券A 26%、008163 南方标普红利低波50ETF联接A 10%、096001 大成标普500等权重指数(QDII)A人民币 10%、519671 银河沪深300价值指数A 9%、310398 申万菱信沪深300价值指数A 6%；000218 国泰黄金ETF联接A 与 539001 建信纳斯达克100指数(QDII)A人民币 权重 0%；
   - 债券防御 65%、风险资产 35%；提示 006980/006212/096001 为“限大额”；
   - 目标组合近 3 年（2023-12-25~2026-12-29）按**当前权重回看**：CAGR 7.5355%、MDD -2.2275%、年化波动 3.5355%、Sharpe 1.5857、单日 VaR95% -0.2791%、压力情景 -5.20%。这只是当前权重的历史事后风险近似，不是策略历史回测；
   - 该结果仅由 30,132 只场外净值指标筛选而来，排除场内 ETF、锁定期、货币、FOF、A/C 重复；筛选条件 `history_rows>=750`、需 3 年收益、quality ok、有当前快照且 purchase_state 非 unknown（`decision.py:179-241`），但当前 `purchase_state` 只是 2026-12-29 单日快照，且选择排序用当前 `score_composite`（全历史到最新），不是时点可复现。
3. **W26 全市场动态选基回测**（`backtest_universe.py`，结果文件 `reports/market_agent/universe_backtest.json`）：
   - 2017-01-03~2026-12-29（9.98 年），473 只候选（A股核心 96、红利 29、美股宽基 2、美股科技 8、黄金 6、债券 332）；月末按过去 252 日收益/夏普 +126 日动量分位评分（0.4/0.4/0.2），200 日均线趋势过滤，失效风险桶转入债券前 2 只（60/40），T+1 收盘，单边 0.20%；
   - 结果 CAGR 9.2319%、累计 141.50%、MDD -15.8829%、年化波动 8.7097%、Sharpe 0.7049、Calmar 0.5812、换手 5.0311 倍/年、119 次调仓、10 个年度 7 年为正；同区间固定 6 基金参考 8.5627%；
   - 文件自带 warnings 明确“使用当前存续基金列表（幸存者偏差），且历史份额分类基于当前名称/类型，结果可能偏乐观”；该回测与当前目标选基的入选门槛（750 行/3 年/当前快照）、调仓规则、样本范围不一致，不能互为验证。
4. **正式库独立回测/验证**：`app/fund_backtest` 与 507 次 `backtest_runs`（60 只 ETF 池中 6 只/策略 `ma_trend` 等）有更完整的订单/账本/费用模拟，但初始资金 1,000,000 元、数据截止 2026-11-09、执行与 W26 无公共接口；也没有被 W26 决策/目标组合引用。这是潜在可复用资产，但当前不具备全市场/小资金/ETF 全量数据条件。

### 8.3 小资金（1万～5万元）执行可行性缺口

- 当前目标组合中 006980 权重 39%、006212 26% 为“限大额”纯债基金；在 1 万～5 万元资金下，单日限购额度、最低申购金额（常见 10 元起，但限购可能低于权重需求）、确认份额/赎回费持有期是实际约束；系统只有当前申赎文本和 3 条 warning，没有计算额度是否够用、分笔购买方案、最低佣金/费用拖累。
- 场外基金 A/C 份额选择、7 天内赎回费 1.5%、持有 30 天/365 天阶梯、QDII 额度限购均未建模；若目标组合在趋势反转时月末调仓，实际费用与到账时间可能导致无法按回测权重执行。
- ETF 场内 100 份整数倍、最低佣金、买卖价差、折溢价、涨跌停等在小资金下影响更明显；当前 W26 策略完全不涉及场内 ETF，因此无法评估 1万～5万元下 ETF 与场外指数基金的真实优劣。
- **结论**：当前策略只能支撑“场外基金净值研究观察”，**不能支撑 1万～5万元稳健投资辅助决策**；在补齐 P0 数据并重建回测前，不应将当前 7.64%/9.23% 或目标权重当作可执行方案。

---

## 九、W25/W26 模块保留、冻结和调整建议

> **本轮严格不删除、不修改任何代码/数据/参数；以下仅分类与后续方向建议，等待产品负责人验收后另行决定。**  
> 分类：A 核心产品必须保留；B 作为底层研究基础设施保留、但不直接参与核心决策；C 暂时冻结、不再继续扩展；D 存在重复建设或设计不合理、需未来调整。

### 9.1 模块分类总表

| 模块/文件 | 当前作用 | 分类 | 理由与处理建议（仅建议） |
| --- | --- | --- | --- |
| `app/market_agent/decision.py` 决策模型（资产桶/趋势/目标权重/风险/压力/目标评估） | 生成当前研究目标与解释 | **A（保留框架，数据换成 P0 后重接）** | 资产配置→选基→风险/压力→可解释输出的产品骨架符合目标；但当前输入是场外快照、当前指标、无 PIT、无 ETF；保留结构，暂停以当前数据对外宣称可作为真实决策；需与 `event` 数据契约解耦 |
| `app/market_agent/agent.py` 问答/持仓诊断/简报渲染 | 规则路由的基金查询、对比、筛选、持仓偏离诊断 | **A（保留入口与持仓诊断）；C（冻结新增意图）** | 作为只读研究交互入口可保留；无 LLM、无账户/交易；在数据/时点未修复前冻结继续加意图/模板；持仓诊断仍需人工 JSON |
| `app/api/market_agent.py` 只读 API | `/api/market-agent/status|fund|compare|screen|market|decision|ask` | **A** | 只读、研究沙盒标识齐全，接口结构可继续演进；后续需支持 as_of 与数据版本/质量字段；不接交易/下单 |
| `scripts/run_market_agent.py` CLI 与 `daily` 流程 | 全量/增量/指标/回测/决策/简报/问答命令 | **A（保留统一入口）；D（每日流程与正式流水线双轨需整合）** | 统一 CLI 有价值；`daily` 自身依赖 `refresh_market_universe`（AKShare 实时）与全量重算 metrics（35M 行），耗时/稳定性待评估；需与正式每日流水线合并治理 |
| `dashboard/pages/14_市场分析与决策Agent.py` | 研究展示、筛选/对比/决策/问答/持仓诊断/简报 | **A（保留展示层，不常驻）** | 页面满足只读研究展示；但部分按钮直接写市场库/依赖本地文件，后续应与 API/PIT 数据契约解耦；按用户要求不启动常驻服务 |
| `app/market_agent/history_ingest.py` + `market_fund_nav_history` | 全市场场外净值历史抓取/增量 | **B 底层研究基础设施**（需加 PIT 元数据、源存档、质量修复后保留） | 35.64M 行场外净值有研究价值；但第三方单源、无发布时间/来源/版本、覆盖不含清盘基金、含期末非交易日与异常，不应直接作为最终决策数据层；P0 期间只读保留，新数据按统一架构另建/迁移 |
| `app/market_agent/analytics.py` 指标/宽度/筛选/类型轮动 | 30k 基金指标、宽度、类型、筛选 | **B（保留指标引擎思路与筛选查询）；C（34 类型轮动冻结扩展）** | 单基金指标计算/查询是底层研究能力；市场宽度需交易日历/官方口径重做；34 类型轮动与 ETF 优先目标关联弱，冻结扩展；指标表需增加 as_of/版本/质量字段 |
| `app/market_agent/backtest_universe.py` | 473 候选逐月动态选基回测 | **C（暂时冻结，不再扩展/不再作为核心业绩宣传）** | 存在明确幸存者/当前分类/当前快照偏差且无时点；保留历史研究记录但停止继续拓参数/加策略；待 P0 数据后用统一回测引擎重建 |
| `app/market_agent/strategy.py` 固定 6 基金 8% 目标策略 + `strategy_nav_history` | 评估/参考研究策略 | **B（保留为固定基准/回归样本）** | 作为可复现固定参考与回归测试有价值；不把 8% 当硬目标、不继续为迎合 8% 增复杂度；历史 7.64% 仅为研究值；中期止 2026-11-09 的 ETF/真实费用接入后需重估 |
| `app/market_agent/market_analysis.py` 快照分析/日报 | 单日截面市场宽度/简报 | **A/B（保留简报出口，后续与 decision/analytics 合并）**；与 analytics 的重复市场概览属 **D** | 输出研究简报有价值；但与 W26 `analytics.get_full_market_overview`、`decision` 对市场状态/目标的描述重复，后续统一；当前仅单日截面的 regime 与历史宽度 regime 并存需明确口径 |
| `app/market_agent/store.py` / `schema_w26.py` | 市场库 schema、快照/策略/简报存取 | **B** | 存储层可复用；需新增 PIT 元数据/版本/事件/交易日历并统一主数据；当前 schema 缺发布/版本/逐行来源 |
| 正式库 120 只样本深度研究表（`fund_master/share_classes/nav/dividends/fee_rules/aum/manager/lifecycle/subscription/holding_period` 等） | 历史深研样本与治理证据 | **B（保留为深度研究与质量规则样板）** | 质量治理/证据等级设计有参考价值，但覆盖仅 120 样本，不能当全市场；其中 000015 分红冲突、AUM 非 PIT、费用无期间需修复/标注；本轮不修改 |
| 正式库 ETF 46 只池与 `etf_*` / `corporate_actions` | 46 只精选 ETF 场内价格/复权/指标/公司行动 | **B（保留为 ETF 数据样例/验证资产）；数据范围需作为 P0 扩建起点** | 日线 OHLCV/qfq/复权快照/指标有结构化设计参考价值；但只看 46 只、止于 2026-11-09、无折溢价/跟踪误差/份额/流动性/退市；与 W26 决策脱节（D） |
| 正式库指数/TR 研究层（10 指数 + 12 TR 原始） | 有限 A 股指数/总收益研究 | **B（保留研究资产）** | 12 TR 原始序列和证据流程有研究参考；但覆盖目标缺失多、未接入策略、TR 仅 10/12 映射验证；不直接参与 W26 决策 |
| 正式库 `app/fund_backtest`（engine/ledger/holding/fees 等）与 507 回测/854 验证 | 样本级 ETF 回测与账本/验证架构 | **B（保留为回测引擎候选基础）** | 具备真实订单/费用/持仓/账本结构，未来可复用为统一回测引擎底座；当前初始资金 100 万、ETF 数据陈旧、与 W26 简化引擎割裂（D） |
| `market_universe` 31,927 全市场清单 + 快照 | 场外/混合基金当前清单 | **B（作为研究样本池保留，不直接作最终 ETF 产品池）** | 覆盖广，但包含大量 OTC/LOF/FOF/货币且不含清盘基金；最终产品应先聚焦 ETF/指数基金池，31,927 仅作广域研究底层，暂停继续扩大 3 万 OTC 决策池 |
| `market_type_metrics` / 34 类型轮动 / `get_type_rotation` | 类型中位收益排名 | **C 暂时冻结** | 与“ETF 和指数基金优先”目标关联弱；类型混杂重复（Reits/REITs/unknown）、仅 34 类当前单日、45 天过滤、包含大量混合/债券/FOF/货币；不再扩展；可保留只读参考 |
| 多套策略/回测/参考（`strategy.py`、`decision.py`、`backtest_universe.py`、正式 `ma_trend`） | 四套口径并存 | **D 需要未来统一/整合** | 见 §9.3；不删除，但明确唯一主策略契约与回测引擎，其余作为历史研究归档；停止新增第四套 |
| 正式每日流水线 `daily_formal_pipeline.py` 与 市场 Agent `daily` | 双轨每日任务 | **D（需统一运维；保留正式流水线的备份/门禁/快照机制）** | 正式流水线 9:00 刷新 86 份额+自动提交推送，市场 Agent daily 未注册且刷新逻辑独立；需统一调度、数据版本、门禁与失败告警；最新前瞻观察 000051 失败需修复 |

### 9.2 特别审查项逐一结论

| 特别审查项 | 分类 | 结论 |
| --- | --- | --- |
| 8% 目标策略 | **B** | 固定 6 场外基金研究参考保留；7.64% 为统一口径后研究值，不是可实现承诺；停止为迎合 8% 增加复杂度；8% 仅保留为研究参考目标 |
| 全市场动态选基 | **C（冻结扩展）+ D（与当前决策/参考回测口径统一未来调整）** | `decision.py` 的“全市场筛选+分桶选基”可作为未来产品框架，但 `backtest_universe.py` 的 473 候选动态回测存在幸存者/当前分类/快照偏差，冻结参数/策略扩展；待 P0 后用 PIT 数据重建并统一 |
| 34 种基金类型轮动 | **C** | 与 ETF/指数优先目标关联弱、类型口径混杂、仅单日 as_of 无历史；冻结扩展，仅作底层研究查询或未来降级为 B/C |
| 全市场基金池（31,927） | **B（底层研究对象）+ 暂停扩展（C 边界）** | 作为场外净值研究底层保留；不作为最终 ETF 决策池；暂停继续加 OTC 3 万只广泛筛选/轮动复杂度；P0 先建 ETF/指数池 |
| 决策 Agent | **A（接口/框架/持仓诊断保留）；C（冻结新增模板意图）** | 规则式问答+持仓诊断可用；无 LLM/无真实账户/无下单；数据未达标前只作研究交互，不宣称可真实决策 |
| API 服务 | **A** | 只读 FastAPI 路由保留；后续扩展 as_of/PIT/质量/版本字段；不接交易；无写正式库/市场库（除前端/CLI 触发的更新链路需审计） |
| 每日自动流水线 | **A（目标形态保留）+ D（双轨整合）** | 每日简报/决策自动生成方向正确；正式 9:00 流水线目前门禁 blocked 且有前瞻观察失败；W26 市场 daily 未注册；先整合运维、修失败、再考虑注册（不常驻服务） |
| 多套策略关系 | **D（需未来统一）** | 固定 6 研究、当前全市场目标、全市场动态回测、正式 ma_trend 四套规则/样本/成本不一致（见 §9.3）；本轮不删改，后续明确唯一主策略—统一回测—历史归档 |
| 是否删除/修改任何模块 | **否** | 以上均仅为保留/冻结/调整建议，W27 未改任何业务代码/数据/参数 |

### 9.3 多套策略/回测关系对照（问题核心）

| 策略/结果 | 代码/数据位置 | 样本池 | 区间 | 规则/成本/执行 | 结果（当前文件/库） | 主要问题 |
| --- | --- | --- | --- | --- | --- | --- |
| W25 固定 6 基金 8% 目标 | `app/market_agent/strategy.py`；`strategy_nav_history`；`strategy_runs` | 手工 6 只当前存续场外基金（无场内 ETF） | 2016-01-04~2026-12-29 | 200 日均线+20 日斜率；月末信号 T+1 收盘；单边 0.20%；用 `market_fund_nav_history` 日收益重建总收益（`dividend_per_share` 置 0） | CAGR 7.6379%，MDD -12.5801%，Sharpe 0.7985，换手 1.21；0.0~0.5% 成本 8.16%~6.86% | 6 只手工选择=幸存者/后见挑选；场外净值口径非 ETF 场内；无历史申赎/费用/确认；被 W26 决策当参考指标展示 |
| W26 当前全市场目标组合 | `app/market_agent/decision.py:build_full_universe_target`；`reports/market_agent/decision_latest.json` | 30,132 指标 → 当前快照场外基金各桶 top 候选（排除 ETF/锁定期/美元/货币/FOF/A-C） | 当前 2026-12-29（无独立历史回测） | 6 资产桶趋势判断（当前值）；债券 15%+失效风险仓位；目标权重；风险=按当前权重复盘近 3 年；参考回测仍用固定 6 基金 7.64% | 目标 006980 39%+006212 26%+008163 10%+096001 10%+519671 9%+310398 6%；风险资产 35%/债券 65%；当前 3 年风险 CAGR 7.54%/MDD -2.23% | 当前目标与历史参考回测不同源；`as_of` 仅标签；无 PIT/当前状态；非 ETF；无交易成本/限额模拟 |
| W26 全市场规模动态选基回测 | `app/market_agent/backtest_universe.py`；`reports/market_agent/universe_backtest.json` | 473 只当前场外快照中 2015-11 前成立的基金（按当前分类：96/29/2/8/6/332） | 2017-01-03~2026-12-29 | 月末收益/夏普/动量分位评分 + 200 日趋势过滤；T+1 收盘；单边 0.20%；失效风险转债券前2（60/40） | CAGR 9.2319%，MDD -15.8829%，vol 8.71%，Sharpe 0.7049，换手 5.03，7/10 年正 | 幸存者偏差明示；当前分类/当前快照回填历史；初始建仓无成本；主日历含非交易日；不含 ETF；无真实交易规则；结果不可当可实现收益 |
| 正式库 ETF `ma_trend` 等验证回测 | `app/fund_backtest/*`；`backtest_runs` 507、`validation_*` | 46 只 ETF 池中的 6 只 ETF（如 159819/159920/159928/159934/510050/511010 等 run 记录） | 2021-01-04~2026-11-09 | 订单/成交/佣金/印花税/过户费/账本/持仓/验证网格；`initial_cash=1,000,000` | 507 runs（14 standalone + 493 validation_internal）；无单独汇总在此报告（未重算每 run 业绩） | 初始资金 100 万非小资金；ETF 数据止于 2026-11-09；未接入 W26 市场库/决策/API；同样为当前 ETF 池 |

> **关系结论**：四套体系之间没有统一的样本、时间、成本、执行、基准契约；当前目标组合（W26）与参考业绩（W25 固定 6）不同源，W26 动态回测 9.23% 与固定 7.64% 也不可比。对外展示时若不拆开，会误导为“8%目标策略已由全市场选基验证”。后续必须统一，但在 W27 中不做任何修改。

---

## 十、P0/P1/P2 数据建设优先级

> 排序原则：按**对 ETF/指数优先、稳健、小资金 1万～5万元、可解释研究决策与长期前瞻验证**的投资决策价值排序；不因采集容易度排序；不新增策略复杂度。

### 10.1 P0（必须具备，缺失直接使核心决策不可靠）

| 优先级 | 数据项 | 具体范围与字段要求 | 为什么是 P0 | 当前缺口证据 | 验收标准（供后续阶段制定） |
| --- | --- | --- | --- | --- | --- |
| P0-1 | **ETF 场内完整历史行情与全量 ETF 池** | 全部上市 ETF（含已终止/退市）+ 每日 OHLCV、成交额、成交量、复权（原始价 + qfq/hfq 版本、复权因子）、上市/暂停/终止日、份额/规模、跟踪指数代码、IOPV/折溢价率、跟踪误差、流动性指标（价差/换手/成交额/冲击成本）；每日更新 | 最终产品明确“ETF 和指数基金优先”；没有场内价/份额/流动性/折溢价无法判断真实交易与跟踪质量；当前 46 只/止于 2026-11-09 完全不足 | 正式库仅 46 只/116,609 行（至 2026-11-09）；无 IOPV/折溢价/跟踪误差/份额/流动性；市场库 46 只只有 118,934 行净值且不在快照，决策排除 | 覆盖全部存续+历史终止 ETF；交易日历对齐缺失率、重复率、复权因子一致性、折溢价/跟踪误差计算验证；最新交易日更新 SLA（如 T 日晚间） |
| P0-2 | **历史时点主数据与状态库（有效日期版本化）** | 基金/ETF/份额主表（代码、名称、类型、成立/上市/终止/清算/合并/后续代码、管理人、跟踪指数、交易所/场所、benchmark、份额类别）、历史更名/转型/合并/代码变更、历史申购/赎回状态与额度、费率与最低申赎/持有期（含生效/失效日）、公告/披露日期与来源证据 | 无 PIT 无法回测/前瞻验证；当前分类、当前申赎、当前费率回填历史已造成结构性偏差；小资金受限额/最低金额/费用影响 | 全市场仅 2026-12-29 单日快照；正式库 149 份额费用 effective_from 11/1200、terminated_date 0、subscription 12 行单日；无类型/名称历史；无持仓/规模 | 任一 as_of 可返回当时基金池/类型/状态/费率；每个变更含 effective_from/effective_to、published_at、source；历史任意日可重建；无当前值回填 |
| P0-3 | **含退市/清盘/终止/合并基金的完整历史与幸存者偏差修复** | 所有曾在回测区间存在的基金/ETF（含清盘、合并、转型、终止），保留其完整历史净值/价格、终止公告日期、清算/合并去向、最后交易日/净值日；建立全市场历史生命周期清单 | 当前 41 只终止样本基金 63 个终止份额在 W26 全市场库 0 出现；473 只候选全为当前存续；不修复则历史收益/回撤/胜率不可信 | `market_universe` 无历史、无终止字段；全市场库 0/63 终止份额；ETF 池全 active 无退市 | 用公开清盘/合并清单对账；历史回测池包含期间终止基金；终止后不得静默 ffill 持有；回测报告披露覆盖与缺失 |
| P0-4 | **双时间维 PIT/数据版本化与发布时间/可用时间** | 每行/每版本记录 `source`、`source_url`、`fetched_at`、`published_at`/`available_at`、`effective_date`、`version`、`revision`；原始响应不可变存档（含哈希）；每日快照不可覆盖留存；来源修订审计；区分净值日期/披露日期/估值期末与交易日 | 当前无任何每行发布时间；QDII/公告延迟无法证伪前视；全量重抓删后插、快照删除重插，历史不可追溯；学术级回测/前瞻验证必须可重放 | `market_fund_nav_history` 无来源/时间列；`market_nav_snapshot` 每日 delete/insert 覆盖；`index_publication_calendar` 0；`disclosed_at` AUM 全 NULL | 任意历史决策日可按 `available_at<=D` 重放；原始数据哈希可核对；修订形成新版本不覆盖旧版本；前后快照可 diff |
| P0-5 | **真实交易规则、费用与 1万～5万元小资金执行模型数据** | 场外：申购/赎回费率阶梯（持有天数、平台折扣、最低/最高）、确认与到账 T+N、最低申购/追加/赎回份额/金额、单日限额与暂停、分红方式/到账、QDII 额外延迟；场内 ETF：佣金/最低佣金/免印花税/过户费/经手费、100 份整数倍、T+0/T+1 品种规则、涨跌停/价格笼子、买卖价差/冲击成本、IOPV/折溢价执行；按资金规模 1万～5万元约束建模所需参数 | 当前仅单边 0.20% 固定成本 + T+1 简化；正式引擎初始 100 万；费率历史无 effective_from/to；不模拟确认/到账/限额/最低费用/份额，无法判断目标组合对小资金是否可执行 | `strategy.py:40` 固定成本；`fund_fee_rules` 1,200 行仅 149 份额且 effective 11/0；min_purchase 0/149；正式 `backtest_runs.initial_cash=1,000,000` | 回测按真实规则模拟买卖、确认/到账、费用/税、最低金额/份额/限购；1万/3万/5万情景可复现；与样本历史费率/公告核对 |

### 10.2 P1（重要增强，提高选基、配置、风险判断质量）

| 优先级 | 数据项 | 具体范围/字段 | 为什么 P1（而非 P0） | 当前状态 |
| --- | --- | --- | --- | --- |
| P1-1 | **指数与宏观基准全集** | 沪深300、中证500、中证1000、中证A500、上证指数、创业板指、科创50、标普500、纳斯达克100、黄金价格基准、国债收益率曲线（各期限）、汇率、A 股市场成交额/官方市场宽度；价格与全收益双口径、发布/生效日、日更新 | 是市场判断与基准对比的重要增强；ETF/指数基金可先用其跟踪指数与场内价格作为核心（P0），但完整宏观/官方宽度影响配置质量，不先阻塞 ETF 数据治理 | 正式库仅 10 个 A 股价格/主题指数至 2026-11-20、return_basis unknown、成交量/额全 NULL、无发布日历；TR 12 序列未接入；市场库等权宽度自建、median NULL、含 485 非交易日 |
| P1-2 | **定期披露持仓/规模/份额/资金流** | 基金定期报告（季报/半年报/年报）前十大重仓、行业分布、资产配置、基金规模/份额历史、ETF 份额变化、资金流向/申赎估计；必须同时记录 `report_period`、`announcement_date/published_at`、`source`、证据等级 | 对选基和风险判断有增强价值，但属于低频披露，不能伪装成每日实时；先完成 P0 后接入，以公告日作为可用时点 | 无持仓/前十大/行业/资产配置/ETF份额/资金流表；仅 12 份额 AUM 平台观测非 PIT；`portfolio*` 为空 |
| P1-3 | **跟踪误差/跟踪指数/ETF↔指数↔场外联接映射** | 指数代码/全称/基准日/发布日/全收益口径映射；ETF 与跟踪指数、场外联接/LOF 的映射；跟踪误差、跟踪偏离、成分/规模 | 帮助 ETF 选品和替代场外联接；当前只有 ETF `tracking_index` 名称与 10 个指数，无代码级映射与跟踪误差 | 正式库 `tracking_index` 46 只是名称；`index_master` 10 个；无映射表；无跟踪误差 |
| P1-4 | **权威分红/拆分事件与公司行动全市场表** | 全市场基金/ETF 分红、拆分/合并、份额折算、红利再投日、公告日/除息/权益/到账日、来源证据；与净值/价格序列自动对账 | 影响总收益/复权/信号正确性；样本 000015 已暴露冲突；但 P0-2/P0-4 的 PIT 主数据与版本化已包含基础生命周期，P1 做全市场事件对账增强 | 正式库 `fund_dividends` 376 行/42 份额且 000015 三笔冲突；ETF `corporate_actions` 166 行/34 代码；市场库无事件表，依赖第三方 `equityReturn` |
| P1-5 | **数据质量监控、跨源交叉核验与修订工作流** | 覆盖率/缺失/重复/异常/停更/非交易日检测，官方 vs 第三方对账，异常修复证据，质量看板与告警；指标/回测输入的离线校验 | 保证长期运行与前瞻验证可信；P0 建设同时做基本校验，但完整跨源/修复工作流作为 P1 增强 | 已有 34 条样本质量记录、W26 outlier 标记；但无全市场异常修复/源对账/版本告警；正式流水线 readiness blocked 且前瞻观察有失败 |

### 10.3 P2（暂缓建设，暂不影响 MVP 核心研究决策）

| 数据项 | 暂缓理由 |
| --- | --- |
| 分钟/tick/盘口逐笔行情 | 1万～5万元、月度/日度研究决策不需要高频；ETF 日线+流动性指标先满足；成本高、存储大、与中长期稳健定位不匹配 |
| 新闻舆情/研报情绪/另类数据 | 容易引入噪声与不可解释性，未解决 P0/P1 前不增加策略复杂度 |
| 实时持仓穿透/实时资金流估算 | 非公开实时数据不可得，定期披露滞后；不可把估算伪装实时；P1 定期报告先做 |
| 支付宝/券商账户直连、自动下单 | 最终产品为人工确认的研究参考，不接交易接口；涉及隐私/合规/权限，暂缓 |
| 海量复杂因子库/机器学习/参数优化 | 违反“不靠增加策略复杂度迎合收益目标”，且 PIT/退市/成本未修复时只会放大过拟合 |
| 全市场 3 万只场外基金逐只深度持仓/经理/规模全量扩建 | 先聚焦 ETF/指数基金优先池；3 万只 OTC 保留为底层研究档案，不继续铺开 |

### 10.4 最需要补齐的五类数据（最终汇报口径）

1. **ETF 场内全量历史行情与交易元数据**（含已终止 ETF、复权、份额、折溢价/IOPV、跟踪误差、流动性；每日更新）。
2. **历史时点主数据/状态/费率/生命周期**（有效日期版本化的名称/类型/上市终止/合并/代码变更、历史申赎/限额、费率与费用规则、公告日）。
3. **退市/清盘/合并基金的完整历史与幸存者偏差修复**（全历史存在基金清单与完整净值/价格序列）。
4. **数据版本化与发布时间/可用时间（PIT）体系**（每行 `published_at/available_at/source/version`、不可变原始存档、每日快照留存与修订审计）。
5. **真实交易规则、成本与小资金执行数据**（场内外费用/确认到账/限额/最低金额份额/手数/税费/流动性冲击，支持 1万～5万元模拟）。

---

## 十一、推荐的最终系统数据架构

### 11.1 设计原则

1. **产品定位先行**：ETF/指数基金优先，稳健风险控制，目标资金 1万～5万元，8% 仅为研究参考，不通过堆策略迎合；输出为可解释研究建议、人工确认，不自动交易。
2. **PIT 双时间维（effective date + publication/availability date）**：任何策略在历史日期 T 只能使用 `available_at <= T` 的数据；主数据/状态/费率全部带生效区间与版本。
3. **含失败样本**：退市/清盘/合并/转型基金必须保留完整历史并进入回测 universe；禁止用当前清单或当前分类回填历史。
4. **原始不可变、加工可重算**：源数据原始响应存档 + 哈希；标准化层/指标层/回测层可重算；修订产生新版本，不覆盖旧版本。
5. **交易场所分轨、分析口径统一**：ETF 场内（价格/份额/IOPV/折溢价/交易规则）与场外（净值/申赎/确认到账/费率）各自保存原生事实，在同一查询/回测层按明确规则使用，不混用价格与净值。
6. **单一主策略与单一回测契约**：停止多套并行口径；所有结果必须标注数据版本、as_of、成本规则、样本范围与偏误限制。
7. **研究沙盒与人工边界**：所有输出 `research_only=True` / `is_formal_advice=False`，不接真实交易；无账户自动操作。

### 11.2 推荐分层架构（文字拓扑）

```
[原始源/证据层 ODS（不可变）]
  官方交易所/登记结算/基金公司/指数公司/公告平台/宏观数据源
  → 原始文件保存（URL、抓取时间、SHA256、原始字段、版本号）
  ↓
[PIT 主数据与参考层]
  证券主表（基金/ETF/份额/联接映射） + 生命周期生效日期 + 更名/转型/合并/代码变更
  交易日历/披露日历 + 历史申赎状态/限额 + 费用规则(生效区间) + 基准/跟踪指数映射
  ↓
[标准化日度事实层（按 native 场所分表）]
  ETF 场内：OHLCV/成交额/qfq+hfq/复权因子/份额/IOPV/折溢价/跟踪误差/流动性
  场外基金：单位/累计净值/分红事件/总收益指数/申赎状态/规模(低频带公告日)
  指数&宏观：价格+全收益、收益率曲线、汇率、黄金、成交额、官方市场宽度
  持仓/规模/份额/资金流：按 report_period + announcement_date 披露
  ↓
[分析/PIT 指标与质量层]
  as_of 计算引擎（仅用 available_at<=as_of）→ 指标/因子/市场宽度/组合风险
  数据质量与对账（覆盖率/异常/重复/停更/修订/非交易日/跨源核验）
  版本化指标快照（按日/按决策日保存）
  ↓
[策略与回测/账本层（统一引擎）]
  单一主策略族（ETF/指数优先；多资产趋势/风险预算可解释规则）
  as-of universe（含退市）+ T+N 确认/到账 + 真实费用/限额/手数/小资金 10000~50000
  walk-forward / out-of-sample / 前瞻观察；收益归因与基准
  ↓
[决策/Agent/API/看板（只读研究出口）]
  市场判断 + 资产配置 + 候选解释 + 目标权重 + 风险/压力 + 可执行性提示
  人工确认；研究沙盒标识；数据版本/as_of 展示
  ↓
[运维/治理]
  统一每日流水线（数据校验→版本快照→指标→回测→简报→质量报告）
  告警/备份/门禁/审计；不常驻服务；失败可重跑；市场库与正式库统一映射
```

### 11.3 分层数据对象与关键字段建议

| 层 | 核心对象 | 必要关键字段（建议） | 解决当前哪个问题 |
| --- | --- | --- | --- |
| ODS 原始层 | `raw_payload`（基金/ETF/指数/公告/宏观） | source_url, source_type, fetched_at, published_at（可得时）, sha256, http_status, raw_json, parser_version | 当前无原始存档/修订追溯（F4/F13） |
| PIT 主数据 | `security_master`, `security_lifecycle`, `security_name_history`, `fee_schedule`, `trade_rule`, `fund_status_history` | security_id(统一), code, share_class, venue(场内/场外/LOF/联接), fund_type, tracking_index_id, effective_from, effective_to, published_at, source/evidence_level | 修复当前分类回填、无终止日期/合并/历史申赎/费用（F1/F2/F3/F10） |
| ETF 场内标准化 | `etf_daily_price`, `etf_adjust_factor`, `etf_share`, `etf_premium`, `etf_tracking`, `etf_liquidity` | trade_date, open/high/low/close, volume, amount, adj_factor, qfq/hfq, shares_out, iopv, premium_rate, tracking_error, spread/turnover | 补齐 ETF 核心数据缺口（P0-1） |
| 场外基金标准化 | `fund_nav_daily`, `fund_dividend_event`, `fund_total_return_index`, `fund_scale_disclosure` | nav_date, unit/acc nav, dividend per share, ex_date, record_date, pay_date, announcement_date, available_at, source | 统一总收益口径、修复 000015 类冲突、可追溯 |
| 指数与宏观 | `index_daily`, `index_total_return`, `macro_series`, `market_breadth_official` | index_code, trade_date, close/amount/volume, return_basis(price/TR), published_at; yields/fx/gold/turnover/breadth; frequency/unit | 补齐 14 项指数/宏观；避免自建宽度替代官方基准 |
| 持仓/规模/资金流 | `fund_holding_disclosure`, `fund_industry_allocation`, `fund_asset_allocation`, `etf_share_flow` | report_period, announcement_date, published_at, source, top10/industry/asset weights, shares/flow | 补齐 P1-2 并严格区分低频披露/实时 |
| PIT 分析与质量 | `metric_snapshot`, `quality_issue`, `data_coverage_daily`, `revision_log` | as_of_date, metric_version, input_hash, quality_flag/reason, checked_at | 支持任意 as-of 重算/重放；异常与修订可追踪（F6/F8/F9） |
| 策略/回测/账本 | `strategy_definition`, `backtest_run`, `order`, `trade`, `position`, `cash_ledger`, `nav_curve`, `rule_snapshot` | strategy_version, as_of_input_hash, cost_model, execution_rule, venue, lot/min_amount/limit, benchmark | 统一回测契约与真实交易规则；小资金约束（F5/F11/F14） |
| 决策/输出 | `decision_snapshot`, `explainability_payload`, `agent_brief`, `api_version` | as_of, data_version, input_hash, weights, reasons, warnings, research_only, is_formal_advice | 可解释、可追溯、人工确认；避免 as_of 假标签（F8） |

### 11.4 存储与数据库整合建议（本轮不实施）

- 当前 `fund_agent.db`（研究样本/ETF/回测）与 `market_agent.db`（广域场外净值）是两套孤岛；建议未来选型一个**统一分析型存储**（本地研究可用 DuckDB/SQLite 分区方案，或 PostgreSQL/ClickHouse 等，取决于最终部署；本轮只提方向），按上述分层 schema 组织，并保留两个旧库只读归档直至完成迁移与哈希对账。
- 强制建立统一证券主键：`security_id`（基金公司+份额唯一）与 `code` 映射、场内 ETF↔跟踪指数↔场外联接映射；禁止仅凭 6 位代码或名称字符串跨库 JOIN。
- 全量原始抓取与历史行情分目录/分表归档，定期备份；对 35M+ 行表提供按 `trade_date/fund_code` 合适索引/分区与增量物化指标，避免当前 `COUNT(*)` 42 秒、全量重写指标表以外的查询瓶颈。
- 在迁移完成前，W26 市场库继续作为研究样本只读保留，不删旧数据；新 P0 数据写入新 schema/版本，不直接覆盖旧表。

### 11.5 查询与回测契约

- 所有分析函数签名必须接收 `as_of` 与 `data_version`；内部先过滤 `effective_from <= as_of < effective_to` 与 `available_at <= as_of`，禁止默认使用 latest 快照/最新分类/最新指标。
- 回测 universe 在每次调仓日按历史存续+可交易/申赎状态过滤；含退市/合并基金；不得 `JOIN` 最新快照。
- 交易日历以官方/交易所日历为准；非交易日/期末估值日独立标记，不进入收益/均线/调仓触发日；停牌/无净值日显式处理（不得 ffill 成 0 收益并继续持有到清盘后）。
- 交易执行按场所分别实现规则：场外确认/到账/限额/最低金额/赎回费持有期；场内有整手/佣金/税费/涨跌停/折溢价/买卖价差；支持 1万～5万元资金约束并输出无法执行/部分执行提示。
- 任何回测结果必须附“数据版本、样本范围（含是否覆盖退市）、成本与执行假设、偏差说明”；历史研究值与当前目标权重必须同源或明确区分。

---

## 十二、后续阶段建议

### 12.1 当前停止点

- **W27 审计报告完成即止**：本轮不修改业务代码/数据库/策略参数，不删除任何模块，不启动 W28，不按审计结果擅自开发，不启动常驻服务或大规模采集。
- 当前系统（W25/W26）应继续保持**研究沙盒**定位；在 P0 数据补齐并重建回测前，不用于真实资金决策，不把 7.64%/9.23% 或目标权重宣传为可实现业绩/交易指令。
- 等待产品负责人验收本审计报告并决定是否进入下一阶段（以及下一阶段范围/预算/数据源方案）。

### 12.2 推荐的后续阶段划分（需负责人批准后另行启动）

| 阶段（建议） | 目标 | 核心交付 | 验收门槛（建议） | 明确不做 |
| --- | --- | --- | --- | --- |
| 第 0 步：验收与定界 | 确认最终产品边界与数据源策略 | 确认 ETF/指数优先范围、1万～5万元小资金、研究参考/人工确认、8% 仅研究；确认数据源合法/授权/费用；确认 W25/W26 模块处置清单（保留/冻结/归档） | 产品负责人签字验收 W27；决定是否接外部权威数据源；明确不自动交易 | 不写代码、不改库、不开始 W28 |
| 第 1 步：P0 数据底座（建议新阶段编号） | 建立可信 PIT 数据基础 | ODS 原始存档 + 统一主数据/生命周期/历史状态/费率（P0-2/3/4）；ETF 全量场内行情+份额/折溢价/跟踪误差/流动性（P0-1）；真实交易规则/费用/小资金参数（P0-5）；质量与对账看板；覆盖/缺失/重复/退市/时点验收脚本 | 全量 ETF 覆盖（含退市）；关键数据无当前值回填；as_of 查询可重放；任一历史日可重建 universe/状态/费用；质量指标达标（覆盖率/重复/异常/发布延迟报告）；1万～5万元规则可模拟 | 不扩策略、不加 34 类轮动/3 万只 OTC 新筛选、不做机器学习/复杂因子、不接真实账户 |
| 第 2 步：统一回测与单一主策略重建 | 在 P0 数据上重建可复现的 ETF/指数优先稳健研究策略 | 单一主策略契约（可解释多资产趋势/风险预算，但不过拟合）；统一回测引擎（含退市/PIT/T+N/费用/限额/手数/小资金/场内外规则）；walk-forward 与样本外验证；基准与压力；W25/W26 旧结果归档对照（不删除） | 含退市基金、无幸存者偏差、无当前分类/快照回填；成本/执行与规则可复现；小资金 1万/3万/5万可执行性报告；不同数据版本/参数敏感性透明；8% 只作参照不作硬指标 | 不继续添加策略数量；不把回测高收益当日历目标；不做自动交易 |
| 第 3 步：统一架构与每日运维 | 将数据/指标/回测/简报/API/看板迁移到统一架构 | 统一存储/schema 与主键映射；单一每日流水线（数据刷新→校验→版本快照→指标→回测→决策/简报→质量报告）；修复正式流水线前瞻失败与门禁；API 增加 as_of/data_version/quality；页面 14 改为只读 API；可选人工启用的计划任务（不常驻） | 连续运行 N 个交易日无静默覆盖/无未告警失败；快照/修订/质量报告完整；API/UI 所有输出带 research_only/数据版本/as_of；备份/回滚演练通过 | 不启动常驻看板服务/不建议在未验收前自动推送/不接交易 |
| 第 4 步：长期前瞻验证与治理 | 验证研究建议长期稳定性并持续改进 | 冻结主策略版本，记录前瞻观察（paper forward observation，非真实交易）；按日/月归档；比较实际 vs 研究；偏差/失败归因；按规则迭代而非增加复杂度 | 前瞻窗口与规则预先声明；不反复调参迎合 8%；风险/回撤/可执行性报告；保留失败样本；人工确认流程清晰 | 不承诺 8%；不因短期表现增策略复杂度；不使用未来信息修订历史结论 |

### 12.3 治理建议（后续执行时）

- **数据质量门禁优先于策略复杂度**：在 P0 验收前不新增策略/因子/类型轮动；不把“测试通过”当投资能力验证；每个研究结论必须绑定数据版本与覆盖/偏误披露。
- **来源与证据治理**：原始源存档 + 哈希 + 证据等级 + 发布/生效日期；官方来源优先，第三方仅作补充并标注；对异常（如 006401、013835、2024-06-30 期末日期、000015 分红）建立规则与审计记录，不静默修数据。
- **风控与合规口径**：所有输出保持研究沙盒、非正式建议、人工确认；不接支付宝/券商账户自动交易；目标资金 1万～5万元，稳健优先，8% 仅研究参考目标，禁止靠增加复杂度迎合收益。
- **运维**：修复正式每日流水线前瞻观察错误与 readiness blocked 原因后再谈自动推送；W26 市场 daily 未注册，不应在未验证前直接注册；保持用户要求（不启动常驻服务）。
- **本轮不作任何修改**：所有调整需在用户验收本审计并明确进入下一阶段后另行批准；W27 期间只读检查，模型/数据/参数未改。

### 12.4 本轮最终汇报口径对照（8 项）

| 汇报项 | 结论 |
| --- | --- |
| 1. 本次实际检查模块 | `data/fund_agent.db`（61 表）、`data/market_agent.db`（15 表）、`app/market_agent/{strategy,store,market_analysis,agent,analytics,decision,history_ingest,backtest_universe,schema_w26,utils}.py`、`app/api/market_agent.py`、`scripts/run_market_agent.py`、`scripts/register_market_agent_task.ps1`、`scripts/daily_formal_pipeline.py`、`dashboard/pages/14_市场分析与决策Agent.py`、`app/fund_backtest/*`、`tests/test_w25_market_agent.py`/`test_w26_full_market_system.py` 与 W25/W26 报告/证据；未修改任何业务文件（仅新增本报告） |
| 2. 当前真正拥有多少有效数据 | 全市场场外净值：31,927 清单 → 30,132 ok / 35,637,407 行（2001-09-21~2026-12-29）；最新快照仅 1 天 26,602 只（有效净值 24,299）；ETF 46 只 / 116,609 行至 2026-11-09；正式样本 120 只 / 149 份额、313,203 行；指数 10 个 / 50,603 行至 2026-11-20；无持仓/份额/资金流 |
| 3. 最严重五个数据问题 | 见 §1.4（ETF 数据缺失/过期且未接入；PIT 元数据/状态/规模/持仓/费率缺失；幸存者偏差+当前分类回填；无发布时间/版本+非交易日与异常净值污染；真实交易成本/规则/小资金仿真缺失且多套策略口径割裂） |
| 4. 当前能否可靠历史回测 | 否（仅可作有已知偏误的研究参考；价格窗口无明显未来函数，但存在幸存者偏差/当前状态回填/无发布时间等结构性时点偏差） |
| 5. 当前能否支持真实投资辅助决策 | 否（仅研究沙盒原型；离 ETF 优先、1万～5万元稳健决策要求差距大；不得用于真实资金决策） |
| 6. 最需要补齐五类数据 | 见 §10.4：ETF 场内全量行情与交易元数据；PIT 主数据/状态/费率/生命周期；退市清盘合并完整历史；发布时间/可用时间版本化 PIT；真实交易规则/成本/小资金执行数据 |
| 7. W25/W26 哪些成果值得保留 | 决策/研究输出框架、只读 API/CLI/页面 14/简报流程、持仓诊断、统一指标与查询框架、固定 6 基金参考策略（作为研究基准）、正式库 120 样本深研表与证据治理样板、正式 `app/fund_backtest` 账本/费用/持仓引擎、46 ETF 数据样例与指数 TR 研究资产、31,927 场外历史净值底层档案（冻结扩展 OTC 3 万池/34 类轮动/动态回测扩复杂度） |
| 8. 下一阶段最合理工作 | 先验收 W27 并定界；随后按建议进入 P0 数据底座建设（含退市、PIT、ETF 全量行情、真实规则/成本/小资金），期间冻结策略复杂度与 34 类型轮动/动态选基扩展；P0 达标后再统一回测与单一主策略，最后接入统一每日运维和长期前瞻验证 |

---

## 附录：证据索引、复现口径与未验证清单

### A.1 本报告关键数据库数字的只读来源

| 数据/结论 | 表/文件与查询要点 |
| --- | --- |
| 正式库 61 表、行数 | `data/fund_agent.db` `sqlite_master` + 逐表 `SELECT COUNT(*)`；关键表行数已列于 §3.1 |
| 全市场 35,637,407 行、30,132 基金 | `SELECT COUNT(*), COUNT(DISTINCT fund_code), MIN(nav_date), MAX(nav_date) ... FROM market_fund_nav_history`；`market_history_fund_status` 汇总 |
| 覆盖率/缺口/周末行/异常值和 top outliers | 对 `market_fund_nav_history` 35,637,407 行只读流式扫描（138.28 秒）+ `trade_calendar`（6,129 个 2001-09-21~2026-12-29 交易日）对比；聚合 SQL（42.2 秒） |
| 市场宽度非交易日/期末日期 | `market_breadth_daily`（6,575 行）与 `trade_calendar` 对照；`market_fund_nav_history` 2024-06-30 等日期聚合 |
| 正式库 000015 分红冲突 | `fund_dividends`、`fund_nav_daily`、`market_fund_nav_history` 同日期值对照（2023-12-19、2024-11-12、2025-11-12、2026-11-11） |
| ETF 池/价格/指标/公司行动 | `etf_pool` 46、`etf_daily_prices` 116,609、`etf_adjustment_snapshots` 139、`etf_indicator_daily` 350,292（3 版本）、`corporate_actions` 166 |
| 指数/TR/日历 | `index_master` 10、`index_daily` 50,603、`tr_index_daily_raw` 55,942、`tr_price_index_mapping` 12（10 验证）、`trade_calendar` 9,040、`market_calendar_day` 9,130、`index_publication_calendar` 0 |
| 规模/经理/生命周期/申赎/持有期 | `fund_aum_history` 683、`fund_manager_history` 46、`fund_lifecycle_events` 49、`fund_subscription_status` 12、`fund_holding_period_rules` 12、`fund_open_closed_periods` 0 |
| W26 当前决策/回测 | `reports/market_agent/decision_latest.json/.md`、`strategy_backtest_8pct.json`、`universe_backtest.json`、`daily_brief_2026-12-29.json/.md`（均为 2026-12-30 生成的实际文件） |
| 正式每日流水线状态 | `reports/daily_pipeline/latest.json`（2026-12-30 09:03:51）、`Get-ScheduledTask`（`JjAgentDailyPipeline` Ready；无 `JjAgentMarketAgentDaily`） |
| 代码级证据 | 行号见正文：`app/market_agent/backtest_universe.py`、`decision.py`、`analytics.py`、`history_ingest.py`、`strategy.py`、`store.py`、`market_analysis.py`、`agent.py`、`app/api/market_agent.py`、`scripts/run_market_agent.py`、`scripts/daily_formal_pipeline.py`、`scripts/register_market_agent_task.ps1`、`dashboard/pages/14_市场分析与决策Agent.py` |

### A.2 只读与未修改证明

- 正式库 `data/fund_agent.db`：审计开始/结束均为 **415,117,312 字节**，`mtime_ns=1798595111629835600`；仅以 `file:...?mode=ro` 打开执行只读 SQL。
- 市场库 `data/market_agent.db`：审计开始/结束均为 **2,083,094,528 字节**，`mtime_ns=1798622040362816100`；仅以 `file:...?mode=ro` 打开执行只读 SQL。
- 未修改任何业务 Python/配置/策略参数/前端代码；未删除/重建任何表或记录；未执行数据抓取、未注册 Windows 任务、未启动 Streamlit/FastAPI 常驻服务；仅在仓库新增本报告 `reports/W27_DATA_INFRASTRUCTURE_AUDIT.md`。

### A.3 明确未验证/无法在本轮验证的事项

1. **第三方源全量准确性**：`pingzhongdata.equityReturn` 对除 000015 抽验外的 30,132 只基金逐笔分红处理是否正确未验证；未对全部异常值（含 10%~25% 区间 16,166 行、>25% 的 152 行）逐条回源确认原因。
2. **QDII/海外基金净值实际披露时间**：无逐行发布时间，无法确认回测是否在净值公开前使用；`index_publication_calendar` 为空，公告披露时间未验证。
3. **全市场退市/清盘/合并基金完整清单**：本轮只验证正式样本 41 只终止基金（63 份额）在全市场库 0 出现，及 ETF 池无终止 ETF；未获取全市场历史退市清单，无法量化全市场退市样本缺失总规模。
4. **ETF 当前可获取性与外部数据源**：本轮不改代码/不抓取，未联网验证 2026-11-10~2026-12-29 的 ETF 行情/份额/折溢价可获得性；未验证支付宝/蚂蚁财富实际可买状态（`alipay_purchasable` 全 unknown）。
5. **全部表完整性与外键/约束**：本轮未执行 `PRAGMA integrity_check`/`foreign_key_check` 全库校验（W26 证据报告正式库当时 integrity ok，但本报告未重新执行）；`market_fund_nav_history` 无外键；非关键审计表字段逐项语义未全部展开。
6. **未来收益与策略有效性**：历史回测（7.64%/9.23%）仅复述当前文件/口径并指出偏差；未进行样本外/前瞻验证，不能预测未来收益；未运行测试套件（审计不代替投资能力验证）。
