# W28：P0 数据底座实施方案设计

> **阶段**：W28（方案设计，不进入开发；不进入 W29）  
> **设计角色**：本项目数据架构工程师；本报告提交 ChatGPT（产品负责人/技术架构负责人）验收  
> **基准分支/提交**：`main` 最新提交 `2f2fc3a`（`chore(daily_pipeline): 2026-12-30 daily refresh and snapshots`；其父提交 `768e950` 为 W27 审计报告）。W28 只读复核时，既有 Windows 计划任务 `JjAgentDailyPipeline` 于 2026-12-31 09:00 正常完成了一次正式库日常刷新，因此正式库 `fund_nav_daily` 最新为 2026-12-30、313,288 行；市场库仍为 2026-12-29（W27 基线）。  
> **本报告性质**：可执行、可验证的工程设计方案，不是代码交付；本轮没有修改任何业务代码、数据库结构/数据、策略参数和配置，没有启动新采集、安装依赖、部署服务或开始 W29。  
> **证据标注约定**：  
> - **【代码/库】**：W28 只读阅读本地代码或查询本地数据库（只读 SQL），可直接复核；  
> - **【官方页】**：官方站点/官方文档公开页面或官方文档检索结果，已给出官方 URL；个别页面需登录/动态渲染或本轮自动浏览器页面复核受工具配额限制未完成，均明确标注“页面细节待复核”；  
> - **【源码】**：本地已安装的 AKShare 1.20.36 源码，可复核接口实现与上游 URL；  
> - **【待验证】**：不能仅凭文档或搜索摘要确认，必须由产品负责人批准后以真实 Token/账号/小样本实测确认；不得当作已实现能力。  
> **口径声明**：本报告所有系统结论均为研究沙盒/数据架构设计口径，不构成投资建议或收益承诺；所有投资决策最终由人工确认。

---

## 一、执行摘要

### 1.1 总体结论

1. **W28 的 P0 数据底座应以“ETF/指数基金优先 + 真实时点 + 可执行成本”为核心，不再以扩大场外基金数量为中心。** 当前 `market_agent.db` 的 30,132 只 / 35,637,407 行场外净值历史有研究价值，但不能直接承担最终产品目标；应保留为只读广域研究档案，P0 规范主数据与行情库建议落在已具备较完整研究/回测/费用/生命周期结构的正式库 `data/fund_agent.db`（最小改造、复用已有 61 张表），避免再造第三套重复数据库。
2. **推荐 ETF 行情数据方案为“低成本混合方案”**：
   - **主行情/退市种子/复权与折溢价/份额**：优先采用 **Tushare Pro**（需 2000～8000 积分，公开资料/权限中心参考约 200～1000 元/年，**价格与退市历史覆盖必须在购买前以官方权限页和真实 Token 小样本验证**；个人非商业研究使用，禁止转售/商业分发）；
   - **官方权威补充**：上交所/深交所 ETF 申购赎回清单（PCF，交易日约 08:30 披露）、ETF 规模/份额、基金产品列表、终止上市公告；证监会基金电子披露平台（`eid.csrc.gov.cn/fund`）、巨潮资讯网用于清算报告/定期报告/公告；
   - **免费双源校验与兜底**：AKShare/东方财富（项目现有上游）与 Baostock（免费；官方文档显示支持 ETF 基础资料含退市状态/退市日期、ETF 日线自 2005-02-23）互为校验，降低单一源断流/反爬风险；
   - **预算为 0 时的替代**：只用 AKShare/Eastmoney + Baostock + 交易所/证监会官方公开披露；但退市 ETF 历史行情完整性、PCF 历史解析、限流与无 SLA 风险更高，必须先做样本试点后决定是否升级到低成本付费源；
   - **商业终端（Wind/Choice/iFinD、上证信息 Level-1/Level-2/日 K 历史数据）**：数据最全、服务最稳，但年费通常万元至数万元级（官方明码标价或需询价），对于 1万～5万元个人资金规模项目现阶段不建议采购，仅在低成本方案经实测无法满足退市/复权/IOPV 完整性与稳定性、且产品负责人明确预算时启用。
3. **退市/清盘/幸存者偏差修复必须以“全生命周期事件库”而不是当前清单补丁来实现**：以 Tushare `fund_basic(status=D, delist_date)`、Baostock `query_stock_basic(type=5, status=0, outDate)`、交易所终止上市公告、证监会 EID/巨潮清算报告、基金公司公告为种子，建立 `fund_lifecycle_event` / `fund_state_interval` / `fund_relation` / `fund_identity_history`，按 `effective_date`、`announcement_date`/`published_at`、`ingested_at` 三维记录；历史回测/选基 universe 必须按 as-of 日期从状态区间还原，包含已退市/已清盘/已合并基金并在终止日做退出/清算处理，禁止再 `JOIN` 最新快照筛选历史池（修复 W27 发现的 41 只终止基金/63 个终止份额在 W26 全市场库 0 出现、`backtest_universe.py:66-112` 当前快照依赖）。
4. **Point-in-Time 机制的核心不是多存一份历史表，而是明确四个时间并把“实际入库时间”与“业务生效/公开时间”分离**：`valid_time`（业务生效/交易日）、`published_at`（来源公开时间）、`ingested_at`（系统实际采集时间，永不篡改）、`revised_at`（修订时间）+ 统一的 `available_at`（决策日可用时间）。今天回填的 35,637,407 行历史净值不能伪装成 2024 年当时可用；按证据等级 A/B/C/D 区分：**A_live/A_official** 可用于严格 PIT；**B_rule**（按官方披露规则推断的保守可用时间，如交易所 PCF 08:30、收盘后日线）经产品负责人确认后可用于带标记的历史回测；**C_vendor_estimate**（第三方历史序列无逐行发布时间）只允许在“研究回测模式”下使用并显式披露滞后假设；**D_unknown** 不得用于 as-of 决策。数据库采用“当前表（latest cache）+ `data_revision_log`（旧版本归档）+ `data_version_batch`（每日批次/哈希清单）+ `raw_ingest_object`（原始不可变证据）”最小组合，不复制整套历史大表。
5. **交易成本必须拆成两个完全独立的模型**：场内 ETF 模型（100 份整数倍、价格最小变动 0.001 元、按产品类别的 T+0/T+1 与涨跌幅、免印花税、交易所经手费/过户费/券商佣金及最低佣金、买卖价差/冲击成本、停牌）与场外指数基金模型（申购费与平台折扣、按持有天数阶梯赎回费、销售服务费/管理费/托管费年费影响、申购限额/最低金额、15:00 截止与确认/赎回到账、7 日内赎回费监管下限、持有期锁定）。**任何未取得可靠依据的费率（尤其券商佣金、最低佣金、平台申购折扣、过户费/结算费、历史买卖价差）一律保持 `NULL/待确认`，不得用统一默认费率填充**；模型参数按生效日期版本化管理，未确认时阻止成本回测并输出可执行性警告。
6. **P0 建设顺序建议做一处工程性调整**：在正式灌入 P0 数据前，先完成 **P0-0 数据源与许可小样本验证** 和 **P0-3a PIT 基础 schema/原始存档/可用时间规则**，再执行 P0-1 ETF 全量行情与池、P0-2 生命周期/退市历史、P0-3b 版本修订/as-of 查询接口、P0-4 交易规则与成本模型、P0-5 统一质量检测。这样可以避免“先按旧 schema 重新全量抓取一遍、随后因 PIT 字段/版本化再次重抓”的返工；各任务仍可按用户建议的 P0-1～P0-5 编号独立验收。初步工程估算约 **19～35 人日**（仅内部开发粗略区间，非交付承诺，需数据源验证后细化）；年度直接数据采购成本：免费方案 **0 元**、低成本方案约 **200～1,000 元/年（待官方权限中心确认）**、商业方案约 **1 万～12 万元+/年（需官方报价）**。
7. **本轮严格只读**：未修改代码、未改数据库、未新增/删除记录、未改策略、未采集、未安装依赖、未部署服务、未进入 W29；仅新增本设计报告（及必要的来源核查记录，如有）。

### 1.2 W28 只读复核的当前基线（供后续开发对照）

| 项目 | W27 审计基线（2026-12-31 09:00 前） | W28 只读复核（2026-12-31 09:05 后） | 说明 |
| --- | --- | --- | --- |
| Git HEAD | `768e950`（W27 报告） | `2f2fc3a`（既有 09:00 正式每日流水线自动提交） | W28 报告基于最新 main；未改业务代码 |
| 正式库 `data/fund_agent.db` | 415,117,312 B；61 张表；`fund_nav_daily` 313,203 行，最新 2026-12-29 | 415,129,600 B；61 张表；`fund_nav_daily` 313,288 行，最新 2026-12-30（+85 行） | 变化来自既有 Windows 计划任务 `JjAgentDailyPipeline` 2026-12-31 09:00 运行，非 W28 操作；readiness 仍 `blocked` |
| 市场库 `data/market_agent.db` | 2,083,094,528 B；14 业务表 + `sqlite_sequence`；35,637,407 行 / 30,132 只；快照 2026-12-29 | 未变 | 市场 Agent 每日任务仍未注册；W28 未操作 |
| 样本规模 | 正式库 120 只 / 149 份额；ETF 池 46 只 / 116,609 行（止于 2026-11-09）；指数 10 个 / 50,603 行（止于 2026-11-20）；全市场清单 31,927（快照 26,602） | 同左 | 详细质量数字见 `reports/W27_DATA_INFRASTRUCTURE_AUDIT.md` |
| 现有日常运维 | `JjAgentDailyPipeline` Ready，9:00 运行；仅刷新正式样本 86 个份额；W26 市场 `daily` 未注册 | 同左；09:05 完成后 readiness `blocked`（4 项阻塞） | W28 仅作为边界记录，不修改运维 |

### 1.3 本方案的 P0 边界（明确“做什么/不做什么”）

- **P0 必做**：ETF 全量（含退市）场内行情/复权/份额/基础 PCF；基金与 ETF 生命周期/历史状态/合并转型/更名/代码变更；PIT 四时间/版本化/快照批次/as-of 查询；场内外两套交易规则与真实成本参数/模型；统一质量检测与门禁；指数/市场核心必需数据的既有缺口声明与 P0 最小补齐（指数列表缺口详见 §6）。
- **P0 暂缓（列入 P1 或后续）**：全市场基金定期报告持仓/前十大/行业/资产配置全量（设计表结构但 P1 实施）；全部宏观序列（国债收益率曲线、汇率、黄金基准、官方成交额/宽度）完整接入（P0 仅把结构与接口预留，优先保证 ETF 与生命周期/PIT）；Level-2/tick、实时 IOPV 全量、分钟数据、新闻舆情、支付宝/券商账户直连与自动交易；不新增策略复杂度或追求 8% 收益目标。

---

## 二、W27 问题与 W28 解决方案对应表

| # | W27 审计确认的问题（证据） | W28 设计对策 | 对应章节/任务 | P0 验收证据/测试 |
| --- | --- | --- | --- | --- |
| 1 | 全市场历史净值规模大（35,637,407 行 / 30,132 只，2001-09-21~2026-12-29）但不等于完整 ETF 交易行情；市场库 46 只 ETF 只有 118,934 行净值，无场内价、不在快照（W27 §2.4/§5.1） | 分离“场外基金净值域”与“ETF 场内行情域”；ETF 场内行情接入交易所官方/Tushare/Baostock/AKShare 多源；单位净值与交易价物理分表、禁止混用；P0 主库扩展 `etf_daily_prices`/`etf_pool` 并补齐复权因子、份额、交易状态、可用时间 | §3、§6（D/C）、P0-1 | 全量 ETF（含退市）场内日线与净值分表校验；价格/净值混用测试为 0；W27 46 只/旧日期缺口回归通过 |
| 2 | 正式研究库只有 120 只基金/149 份额（41 只终止基金、63 个终止份额），不是全市场（W27 §2.2/§4.2） | 以 `fund_agent.db` 为 P0 规范库，按产品目标扩展为“全量 ETF + 指数基金/ETF 联接/必要基准”证券主数据；`market_agent.db` 保留为广域场外研究只读档案；不重复造库 | §6、P0-1/P0-2 | 主数据覆盖对账：全量清单、上市/退市 ETF、指数基金映射数量与外部源对账报告 |
| 3 | 精选 ETF 只有 46 只，硬编码 `ETF_SEEDS`；数据止于 2026-11-09；`build_etf_pool.py:154` 用“最近交易日距今 >45 天”直接丢弃基金，退市/长期停牌 ETF 永远不会入选；`replace_etf_pool` 每次全删重写（W27 §2.4；W28 代码复核） | 废除“人工 46 只硬编码 + 45 天丢弃”为历史池的做法；建立全量 ETF 发现与历史回填（上市/退市状态独立记录），每日增量与历史回填分离；池表不再物理 DELETE 历史，改为带状态/版本更新 | §3、§4、P0-1/P0-2 | 全量 ETF 发现测试；含已退市 ETF 的固定样本回填校验；不再出现 `last_trade_date=数据截止日` 的语义混淆；日更新延迟/SLA 报告 |
| 4 | 当前回测基金池依赖最新快照（`backtest_universe.py:66-112` JOIN 2026-12-29 快照，473 只候选；`decision.py:124-241` 当前快照/申购状态），存在历史时点偏差（W27 §6/§7） | 建立 effective-dated 生命周期/状态区间 + as-of universe 查询；回测按信号日可用的证券池与交易状态筛选；停止用最新快照派生历史池（未来策略/回测重构时强制执行） | §4、§5、P0-2/P0-3 | as-of universe 回放测试：2024-01 某日不能看到 2026 年才成立/当前分类的基金；外部退市清单对账 |
| 5 | 当前分类、当前状态、当前申购状态不能直接用于历史回测；`analytics.py:315-333` 用当前名称/类型，`decision.assign_sleeve` 仅按当前名称/类型（W27 §6/§7） | `fund_state_interval` 记录生命周期/上市交易/申赎状态有效区间及发布/可用时间；分类/跟踪指数/名称不可变/可版本化；回测只能读 as-of 分类与状态；每日申赎快照开始持续留存 | §4、§5、§6（A/B） | PIT 分类与状态测试；历史申购暂停/限购样本回放；当前值回填检测为 0 |
| 6 | 退市/清盘/合并历史覆盖不足：正式样本 41 只终止基金/63 个终止份额在 W26 全市场库 0 出现；`fund_lifecycle_events` 仅 49 条样本事件，`successor_fund_id` 全 NULL，无合并/代码变更表（W27 §5.3） | 多源生命周期种子（Tushare `fund_basic status=D/delist_date`、Baostock `type=5 status=0/outDate`、交易所终止上市公告、证监会 EID/巨潮清算报告、基金公司公告）+ 事件/状态/关系/身份历史表；历史行情按代码回填并锁定；回测包含终止样本与退出规则 | §4、§6（B）、P0-2 | 终止/清盘样本覆盖率对账；至少 N 只退市 ETF 历史行情成功回填；合并/转型/更名/代码变更证据链（含公告 URL/ID）；`successor` 关系校验 |
| 7 | 数据缺失/处理方式影响回测：`backtest_universe.py:159-170` ffill 停更基金；`strategy.py:385-389` ffill 总收益；`decision.py:600-608` 风险沿用上日收益；市场宽度 6,575 日含 485 个非交易日历日期、380 个周末日；`median_return` 全 NULL；144 只异常跳变（152 日）；正式库 000015 三笔分红与公开净值冲突（W27 §5/§7） | P0 标准：交易日历严格对齐、非交易日/期末估值日标记隔离不进入均线与收益；停牌/停更/退市显式状态而非 ffill；缺失值不编造；异常规则/多源对账/修订审计；验证 000015 类分红冲突与异常跳变可被检测/阻断 | §5、§8、P0-5 | 质量回归套件：W27 已知异常样例必检/阻断；非交易日不进主日历；分红-净值-总收益对账；质量报告含已知问题闭环 |
| 8 | 交易成本模型过于简单：W26 仅单边固定 0.20% + T+1 收盘；无佣金/最低佣金/经手费/印花税/过户费/买卖价差/冲击/限额/最低金额/份额/确认到账；正式 `backtest_runs.initial_cash=1,000,000`；`fund_fee_rules` 1,200 行中 `effective_from` 11 行、`effective_to` 0 行、C 级 1,077 行；`min_purchase` 0/149（W27 §2/§5/§8） | 两套独立成本模型（场内 ETF / 场外指数基金）+ 规则参数库（官方市场规则 + 用户确认的券商/平台费率表）+ 所有未确认费率置 NULL 并阻断/警示 + 1万～5万元资金可行性检查（最低佣金、整手、最低申购、限额、确认到账、持有期）；不复用单一固定费率 | §7、§6（I）、P0-4 | 费用单元测试（最低佣金/整手/阶梯赎回/印花税 0/7 日下限/限购/资金不足）；参数来源与确认记录审计；1万/3万/5万情景输出可复现 |
| 9 | 当前策略不能被视为已经通过实盘可靠性验证；存在幸存者/当前分类/无发布时间/初始同收盘建仓零成本等问题；三套策略/回测口径不统一（W27 §7/§9/§12） | P0 先修数据与台账，不使用当前 7.64%/9.23% 作为可实现承诺；PIT 严格模式 + 长期前瞻观察作为后续验证前提；P0 期间保持 8% 为研究参考、不增策略复杂度；后续 W29 仅在验收 P0 后按批准范围改代码 | §5、§9、§12 | P0 验收后运行 as-of 回放/前瞻一致性测试；报告标注数据版本/as_of/可用等级；旧结果明确归档对照（不删除） |

---

## 三、ETF 数据源横向对比

### 3.1 调研方法与证据说明

- 已阅读项目现有采集代码与本地安装的 AKShare 1.20.36 源码（`D:\ymy\jj-agent\.venv\Lib\site-packages\akshare\fund\*.py`）【源码】，并核对 W27 数据库/审计基线【代码/库】。
- 官方文档以官方站点公开页面/官方文档中心的公开内容与检索摘要为准【官方页】；需要登录、动态渲染或限流的页面，凡未取得原文细节的，均在对应行、附录 A 标注“页面细节待复核”。**本报告不把检索摘要中的积分、价格、覆盖范围直接当作本项目已实现能力**；所有采购/接入前需小样本验证。
- 由于本轮禁止启动采集，没有请求任何上游接口，没有安装依赖。

### 3.2 数据源横向总表

> 图例：✔ 明确支持/已核实；◐ 部分支持/有附加条件；✘ 明确不支持或当前未提供；? 未验证（文档/搜索摘要提及但未实测）。所有费率/价格见 §10 与来源注记。

| 数据源/方案 | 类别 | 官方链接 / 实际接口/产品 | 关键字段 | 历史覆盖能力 | 退市 ETF | 复权 | 成交量/额 | 份额/折溢价/IOPV | 更新频率/延迟 | 调用限制/授权风险 | 费用 | 适合程度 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **AKShare（东方财富等上游）** | 开源接口库（现有已用） | [AKShare 文档](https://akshare.akfamily.xyz/data/fund/fund_public.html)；`fund_etf_hist_em`、`fund_etf_spot_em`、`fund_etf_pcf`、`fund_etf_fund_info_em`、`fund_etf_scale_sse/szse`、`fund_scale_daily_szse`、`fund_name_em`、`fund_open_fund_daily_em` | 日线：日期、开高低收、成交量(手)、成交额(元)、振幅、涨跌幅、涨跌额、换手率；实时：最新价/买一卖一/最新份额/流通市值/总市值/数据日期；PCF：最小申赎单位证券篮子及现金项目（最新每日）；规模：基金代码/份额/净值等 | 单只有参数 `start_date`，实际自上市日起（W27 实测 46 只最早 2005-02-23；511010 首批债券 ETF 自 2013 等）；【待验证】全市场最早起点按各 ETF 上市日；无全量历史一键接口 | ? 文档无“退市池”接口，需外部种子后按代码尝试；退市/清盘 ETF 可能被上游移除（W27 证实 41 只终止基金不在 `fund_name_em` 清单） | ✔ `adjust="" / "qfq" / "hfq"`（东方财富上游）；但 W27 现存正式库只保存了 qfq adjusted_close 且 149 行 NULL | ✔ 成交量、成交额、换手率、振幅（同一日线）；无盘口历史买卖价差 | 实时列表有最新份额/总市值；PCF 最新每日；规模接口 SSE 可按日期查（最早未验证）、SZSE 日频批量查询**单次日期范围≤6 个月**；无历史 IOPV/历史逐日折溢价 | 东财历史接口实时/盘后可用但无 SLA；PCF 上交所交易日约 08:30 统一披露【官方页】、深交所公告索引动态；批量抓取易触发反爬/IP 限制（AKShare 文档与社区反馈） | 开源库 MIT，但数据来自东财/交易所网页接口；AKShare 文档声明仅供学术研究/个人参考、数据按原样提供、商业风险自负；无官方 SLA/授权保证 | 0 元 | **免费方案主力 + 交叉校验/兜底**；不能单独作为退市与 PIT 权威源；现有代码需重做全量发现/退市回填 |
| **Baostock（证券宝）** | 开源免费数据平台 | [Baostock 官网](https://www.baostock.com)；`query_stock_basic()`、`query_history_k_data_plus()`、`query_daily_history_k_ETF(date)` | 基础：代码/名称/ipoDate/outDate/type(1股/2指数/4可转债/5 ETF)/status(1上市/0退市)；行情：date/open/high/low/close/preclose/volume/amount/adjustflag/turn/pctChg/tradestatus/isST | 官方文档：ETF 日/周/月 K 自 **2005-02-23** 至今（分钟自 2026-01-05 起【官方页】）；`query_daily_history_k_ETF` 可按指定日期取当日全部 ETF；不复权/前复权/后复权（基于涨跌幅复权算法） | ◐ 基础资料含 `status=0` + `outDate` 退市标记（官方文档）；【待验证】退市 ETF 的历史日线是否可完整查询、停牌 `tradestatus` 是否与交易所最终一致 | ✔ 不复权/前复权/后复权 `adjustflag=3/2/1` | ✔ volume/amount/turn、pctChg | 无 ETF 份额/PCF/IOPV/折溢价接口（文档核实范围内无）；无实时行情 | 官方声明主要提供历史数据、不提供实时行情；登录匿名 `bs.login()`；更新延迟/具体每日更新时间【待验证】 | 免费；QPS/并发有限制，短时过猛可能 IP 限流；官方免责声明不保证数据无错/无遗漏；不得违法使用；无正式 SLA/商业授权条款 | 0 元 | **免费方案独立第二源/校验源**；非常适合作为退市 ETF 名单发现与历史日线验证（需先实测退市代码行情） |
| **Tushare Pro** | 低/中成本专业 API | [Tushare Pro 文档中心](https://tushare.pro/document/2)；`fund_basic`（公募基金列表，2000 积分）、`fund_daily`（[doc_id=127](https://tushare.pro/document/2?doc_id=127)，场内基金日线，5000 积分）、`fund_adj`（[doc_id=199](https://tushare.pro/document/2?doc_id=199)，复权因子/折溢价）、`fund_share`（基金份额，2000 积分）、`etf_share_size`（ETF 每日份额/规模，8000 积分）、`pro_bar(asset='FD')`、`index_daily` | `fund_basic`：ts_code/name/management/custodian/fund_type/found_date/list_date/delist_date/issue_amount/m_fee/c_fee/benchmark/status(D/I/L)/market(E/O)；`fund_daily`：OHLC/pre_close/change/pct_chg/vol(手)/amount(千元)，自 2000-01-03；`fund_adj`：trade_date/adj_factor/discount_rate(%)，每日约 17:00 更新；`etf_share_size`：trade_date/ts_code/etf_name/total_share(万份)/total_size(万元)/nav/close/exchange，次日早约 8:30 更新；`fund_share`：trade_date/fd_share(万) | 官方文档：`fund_daily` 自 2000-01-03；`fund_basic` 覆盖场内/场外；`fund_adj` 每日 17 点左右；`etf_share_size` 8000 积分、单次 5000 行、分批入库（境外 ETF 可能稍晚）；【待验证】全量 ETF 实际最早日期、退市代码历史日线/复权因子是否可查 | ✔/◐ `fund_basic` 明确有 `status=D` 与 `delist_date`（官方文档）；【待验证】`D` 状态下 `fund_daily`/`fund_adj` 历史能否完整返回，须购买/试用后抽样验证 | ✔ `fund_adj` 提供 `adj_factor`；`pro_bar(asset='FD')` 支持复权（文档摘要）；`fund_daily` 本身为不复权原始价 | ✔ `vol`(手)、`amount`(千元) | ◐ `fund_adj` 有 `discount_rate`（折溢价率%）；`fund_share`/`etf_share_size` 有份额/规模/净值/收盘；无逐日 PCF/IOPV 明细接口在已核实文档中（交易所 PCF 另取） | 日线盘后更新；`fund_adj` 约 17:00；`etf_share_size` 次日约 8:30；调用频次按积分分级（5000 分参考约 500 次/分；以官方最新为准【待验证】） | 需注册 Token；个人研究非商业使用，协议禁止转售/代开/以营利目的开通；商业分发需另行授权；有积分有效期（一般 1 年，不退款）；无交易所级 SLA | 参考区间（**非官方报价，需官方权限中心确认**）：2000 积分约 200 元/年、5000 积分约 500 元/年、8000 积分按 1元=10积分折算约 800 元/年；高校师生有免费认证通道 | **推荐的低成本主源候选**：退市元数据、OHLCV、复权、折溢价、份额齐全；需先做 Token 实测与官方权限价格确认 |
| **上交所 / 深交所官方公开披露（网站栏目）** | 交易所官方公开数据 | 上交所 ETF PCF：[https://www.sse.com.cn/disclosure/fund/etflist/](https://www.sse.com.cn/disclosure/fund/etflist/)；上交所 ETF 规模：[https://www.sse.com.cn/assortment/fund/etf/list/scale/](https://www.sse.com.cn/assortment/fund/etf/list/scale/)；深交所基金列表：[https://fund.szse.cn/marketdata/fundslist/index.html](https://fund.szse.cn/marketdata/fundslist/index.html)；深交所 ETF 规模日频：[https://www.szse.cn/market/fund/volume/etf/index.html](https://www.szse.cn/market/fund/volume/etf/index.html)；深交所 PCF 公告参考 `https://www.szse.cn/disclosure/fund/currency/index.html`（AKShare docstring）及 `ShowReport` CATALOGID=`sgshqd` 接口【源码】；终止上市：交易所上市/退市公告及基金公告栏目、深交所公告检索 | PCF：基金代码/名称/交易日/最小申赎单位/证券篮子/现金替代标志/现金差额/预估现金；规模：基金代码/简称/ETF 类型/统计日期/基金份额；基金列表：代码/简称/类别/上市日期/基金份额/净值/管理人/托管人；公告：终止上市、清算报告、定期报告等 PDF/HTML | 交易所官网披露按日/按公告保存（PCF 上交所交易日约 08:30 统一披露；深交所 PCF 索引/XML 在报告中可见，AKShare 实现仅取最近 365 天最新一份）；SSE ETF 规模接口按 `STAT_DATE` 查询；SZSE `scsj_fund_jjgm` 支持日期区间（≤6 个月/请求）；**历史完整回溯范围、PCF 历史批量下载与结构化解析成本【待验证】**；交易所官网强调公告为准，不等于提供便捷全量历史 OHLCV API | ✔ 有最权威的终止上市公告/摘牌日线索；当前产品列表通常不含历史退市全部记录，须按公告检索补充 | ✘ 官方公开页面不直接提供标准化 qfq/hfq 复权字段（复权需用公司行动+行情计算）；SSEInfo 付费行情产品另含复权/指标 | ◐ 交易所大厅/统计有日行情概览；PCF 含篮子与现金项目；历史日 OHLCV 批量需用官方付费产品 SSEInfo 或第三方接口；官方网页未提供便捷免费全量历史 API | PCF 是最权威的每日篮子/最小申赎单位/IOPV 计算基础；规模页面/接口含 ETF 份额；无公开“历史逐日 IOPV 序列”免费接口；收盘折溢价可由收盘价/单位净值计算（标注为近似） | PCF 上交所交易日 08:30 披露（官方页摘要）；规模深交所通常闭市清算后当晚/次日早间更新（第三方摘要，具体【待验证】）；交易所官网有反爬/访问频率限制，无稳定公开 API SLA | 公开信息披露可供依法查阅；持续大规模自动采集需遵守网站条款/robots/频率，是否允许长期存储与二次使用**未见统一明示授权**【待验证】，建议控制频率、保留官方公告原文并做合规确认；PCF 篮子/公告文件不得篡改 | 网站公开披露 0 元；官方专业历史行情另计费（见下一行） | **必须作为权威参考/生命周期/PCF/份额来源**；不作为唯一免费历史 OHLCV 主源；PCF 全量历史解析须评估工作量后决定 P0 或 P1 |
| **上证所信息网络有限公司（SSEInfo）历史行情** | 交易所官方商业数据 | [https://www.sseinfo.com](https://www.sseinfo.com)（行情历史数据产品；上证智能数据） | 官方说明：证券基本信息、开盘集合竞价、Level-1/Level-2 快照、逐笔、分钟 K、日 K；K 线数据中包含 ETF 的 **IOPV** 等字段（页面摘要）；具体字段以产品说明书/合同为准 | 官方历史行情产品，覆盖上交所各时期/全品种（覆盖起点按产品合同【待验证】） | ? 作为官方行情商通常覆盖历史摘牌证券，需合同确认【待验证】 | ? 官方产品含复权/指标能力，按产品说明【待验证】 | ✔ 日 K/分钟/逐笔等（按产品） | ✔ 日 K 含 ETF IOPV；PCF/份额可能另购或使用交易所公开披露 | 官方行情服务，按合同交付；更新/延迟按产品（【待验证】） | 仅限客户自身系统内部使用，不得公开转发或转存（官方产品说明书摘要）；需机构/正式订购流程 | 官方检索摘要（**需官方报价确认**）：单购日 K 历史数据 1 万元/年；Level-1 历史行情 3 万元/年；Level-2 历史行情 12 万元/年；分钟 K 单购 2 万元/年 | 若需要官方权威历史 IOPV/Level-2，是最可靠的官方路径；但对当前个人 1万～5万元阶段性价比低，列为商业备选 |
| **商业终端：Wind / 东方财富 Choice / 同花顺 iFinD** | 商业金融终端/API | Wind：[https://www.wind.com.cn/](https://www.wind.com.cn/)（Wind 金融终端、Wind Client API）；Choice：[https://choice.eastmoney.com/](https://choice.eastmoney.com/)、量化接口 [https://quantapi.eastmoney.com](https://quantapi.eastmoney.com)（EMQuantAPI）；iFinD：[https://www.51ifind.com/](https://www.51ifind.com/)（同花顺 iFinD 数据接口） | 股票/基金/ETF/指数/宏观全量行情、财务、份额、持仓、复权、公司行动、另类等；Python/MATLAB/C++ 等 SDK（Choice EMQuantAPI、Wind Client API、iFinD API） | 覆盖完整、含退市/历史/复权/IOPV/Level-2 等（具体按合同模块；【待验证】逐项清单以产品文档/合同为准） | ? 商业库一般包含已退市证券历史，须合同/试用验证【待验证】 | ✔（按模块） | ✔ | ✔（含 IOPV/份额/持仓等按模块） | 盘后/实时按合同；有服务团队/SLA（按合同） | 机构级授权，通常限制账号共用/转发/再分发；正式合同需明确本项目使用范围（个人/机构/是否开源发布）；数据不得违规转售 | **官方公开页面未明码标价，需询价**；第三方行业参考（非官方报价，不可当承诺）：Wind 终端约 3.98 万元/终端/年起、iFinD 约 1.4～2 万元/账号/年起、Choice 数万元/年起，API/模块另计 | 数据全、服务稳，适合机构化生产；当前阶段成本远高于目标资金规模，**不作为首选**；仅当低成本源验证失败或需要生产级 IOPV/退市全量/服务 SLA 时评估 |
| **其他开源/网页源（新浪财经、腾讯、efinance 等）** | 开源/非官方备用 | AKShare `fund_etf_hist_sina`（新浪 `finance.sina.com.cn/realstock/company/{symbol}/hisdata_klc2/klc_kl.js`）；腾讯仅用于 ETF 篮子估值接口 `fund_etf_holdings_tx` 等（见【源码】`akshare/fund/fund_etf_sina.py`、`fund_etf_pcf.py`） | 新浪 ETF 历史：date/open/high/low/close/volume（**无成交额、无复权字段、无换手/振幅**，不提供 qfq/hfq） | 新浪返回全量历史但需本地按日期过滤（AKShare 文档摘要）；起点按上市日（【待验证】）；无退市池 | ? 未验证 | ✘ 不提供复权 | ◐ 仅 volume，无 amount | ✘ 无份额/折溢价/IOPV | 无 SLA，上游改版/反爬风险高 | 公开网页数据；仅研究备用；不可作权威 | 0 元 | 仅作价格方向性比对/备用，不作为 P0 主源 |
| **证监会 EID / 巨潮资讯 / 基金业协会（公告与生命周期补充）** | 官方/法定披露（非行情） | 证监会基金电子披露：[http://eid.csrc.gov.cn/fund](http://eid.csrc.gov.cn/fund)；巨潮资讯：[http://www.cninfo.com.cn](http://www.cninfo.com.cn)；中国证券投资基金业协会：[https://www.amac.org.cn](https://www.amac.org.cn)（产品查询主要偏私募/资管，公募披露以 EID/巨潮/管理人官网为准，见 §3.4） | 基金招募说明书/合同/产品资料概要、定期报告（季/半年/年报）、临时公告、清算报告、ETF 上市/终止上市公告、基金份额持有人大会决议、费率调整公告等（PDF/HTML/XBRL） | 历史公告存档（按法定披露要求；具体检索接口/历史回溯范围需页面验证【待验证】） | ✔ 清算报告/终止公告关键源（尤其非 ETF/ETF 终止） | 不适用（公告证据） | 不适用 | 定期报告披露份额/规模/持仓（低频，需 record report_period + announcement_date） | 按法定披露时限：季报季度结束后 15 个工作日内、半年报 60 日内、年报 90 日内（官方《公开募集证券投资基金信息披露管理办法》检索摘要；具体以法规原文为准【待复核】）；临时公告事件驱动 | 官方无偿向投资者提供披露服务；抓取/批量下载需遵守网站条款、合理频率、原文留存；XBRR/PDF 解析成本需评估 | 0 元 | **生命周期/清盘/定期报告/费率公告的权威证据源**，P0 生命周期设计必须接入 |

### 3.3 逐项回答任务一重点问题（以“最推荐混合方案”为对象）

| 问题 | AKShare/Eastmoney | Baostock | Tushare Pro | 交易所官方（免费栏） | SSEInfo 付费 | 商业终端 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 完整 ETF 日线行情？ | ✔ OHLCV+成交额+换手/振幅（复权可选） | ✔ OHLCV+成交额+换手+交易状态（复权可选） | ✔ OHLCV+成交额（原始；复权由 fund_adj/pro_bar） | ◐ 公开页有统计/PCF；批量历史 OHLCV 不如商业 API 便捷 | ✔ 官方日 K/更高频 | ✔ |
| 2 支持历史数据？ | ✔（按代码、起始日参数；实际自上市日） | ✔（官方文档日线自 2005-02-23） | ✔（官方文档 fund_daily 自 2000-01-03） | ◐（公告/PCF/规模按日历史归档；全量批量回溯待验证） | ✔（按产品合同） | ✔ |
| 3 包含已退市 ETF？ | ?（需外部种子按代码尝试；无退市清单接口） | ◐ 基础资料有 `status=0/outDate`；历史行情是否可取待验证 | ◐ `fund_basic` 有 `status=D/delist_date`；`fund_daily` 对退市代码覆盖待验证 | ✔ 终止上市公告/摘牌日期；历史行情需另取 | ? 需合同确认 | ? 通常覆盖，需合同确认 |
| 4 复权价格？ | ✔ qfq/hfq/原始（上游计算） | ✔ adjustflag=1/2/3（涨跌幅复权算法） | ✔ `fund_adj` 复权因子（+`discount_rate`）；`pro_bar` | ✘ 公开页无标准化复权字段 | ? 按产品 | ✔ |
| 5 成交量/成交额？ | ✔（成交量手、成交额元、换手率） | ✔（volume/amount/turn） | ✔（vol 手、amount 千元） | ◐ 页面/PCF 有部分；批量历史需付费或抓取 | ✔ | ✔ |
| 6 基金份额/折溢价？ | ◐ 实时列表最新份额/市值；PCF 最新每日；规模接口 SSE/SZSE（SZSE 日频≤6 月/请求）；无历史 IOPV | ✘ 无份额/PCF/IOPV | ◐/✔ `fund_share`（2000 分）、`etf_share_size`（8000 分，份额/规模/nav/close）；`fund_adj.discount_rate`（折溢价率%） | ✔ PCF（每日篮子/最小申赎单位，IOPV 计算基础）；规模页面/接口（ETF 份额） | ✔ 日 K 含 IOPV（产品摘要） | ✔ |
| 7 历史最早追溯？ | 按各 ETF 上市日；W27 样本最早 2005-02-23 | 官方文档 ETF 日线 2005-02-23 | 官方文档 `fund_daily` 自 2000-01-03（实际 ETF 起上市日） | PCF 页按交易日/公告历史（起始范围待验证） | 按合同（待验证） | 按产品（通常全历史） |
| 8 更新频率/延迟？ | 实时/盘后，无 SLA；反爬时失败 | 非实时历史库；每日更新时间/延迟待验证 | 日线盘后；`fund_adj` 约 17:00；`etf_share_size` 次日约 8:30 | PCF 上交所交易日约 08:30；规模清算后当晚/次日 | 按产品合同 | 实时/盘后按合同 |
| 9 调用次数限制？ | 无官方配额，但上游限流/反爬实际存在（批量需延时/重试） | 有 QPS/并发限制与访问统计（免费）；无 SLA | 按积分分级频次；5000 积分参考约 500 次/分；单次 `fund_daily` 5000 行、`fund_basic` 15000 条、`etf_share_size` 5000 行 | 网页接口有反爬/频率限制；非正式开放 API | 按合同 | 按合同 |
| 10 是否收费/标准？ | 0 元（AKShare MIT；上游公开数据） | 0 元（免费；可能有 VIP 扩展服务，不必须） | 2000/5000/8000 积分档；参考约 200/500/800 元/年（**非官方报价，需官方权限中心确认**） | 网页公开披露 0 元；SSEInfo：日 K 1 万/年、Level-1 3 万/年、Level-2 12 万/年（官方检索摘要，需确认） | 1 万/3 万/12 万/年（按上述） | 官方未公开标价，行业参考 Wind ~3.98 万/终端/年、iFinD ~1.4-2 万/账号/年、Choice 数万元/年（第三方/需询价） |
| 11 是否允许持续自动化采集/存储？ | 开源许可 MIT 只覆盖代码；数据完全依赖第三方网页公开接口，**未获得明确书面授权**；AKShare 声明仅供学术研究/个人参考，商业风险自负；持续自动化须遵守上游条款并自担风险【待验证】 | 官方免费、需登录，声明仅供量化研究/参考，**未明确商业/持续服务 SLA/授权**；需合理频率与合规使用【待验证】 | 用户协议定位个人/非商业研究，**禁止以营利/经营目的开通及转售/代开**；商业/机构用途需另获授权；积分按年有效【官方协议检索摘要】 | 公开披露可依法查阅；**持续大规模自动采集与长期存储/再利用的明示许可未在页面确认**，需合规评估并遵守 robots/条款 | 合同授权仅限客户内部自用，不得公开转发/转存 | 合同授权，通常限制再分发/共享；需签合同明确使用范围 |
| 12 稳定性/授权/合规风险？ | 中高：上游改版、反爬、IP 封禁、字段单位/复权变化；无 SLA；商业用途未授权 | 中：免费服务无 SLA、限流/IP 限制；退市行情覆盖未知；数据准确性不保证 | 中：付费服务有账号/积分/频次限制；个人非商业条款；退市历史待实测；第三方数据亦有修订风险 | 中：官网页面改版/反爬；PCF 历史解析成本；无正式 API SLA；公告权威性高 | 低-中：官方数据可靠但成本高、合同内部使用限制；交付流程较长 | 低（服务层面）/中（成本与合同约束）；授权范围最重要 |

### 3.4 现有项目数据源与代码现状（W27/W28 复核）

- **现有正式 ETF 采集**：`scripts/build_etf_pool.py` 使用 AKShare `fund_etf_spot_em` / `fund_exchange_rank_em` / `fund_name_em` 与 `fund_etf_hist_em`（东方财富上游），另有东财 F10 跟踪指数/成立日；ETF 池来源被硬编码为 `app/data/processors/etf_seeds.py:17-69` 的 **46 只**种子（`ETF_SEEDS`），脚本第 154 行直接以“最近交易日距今超过 45 天，疑似停止交易”拒绝入池，第 199-200 行校验池仅允许 30～50 只，第 217 行 `replace_etf_pool()` 每次全表替换（`app/database/db.py` 对应 `DELETE FROM etf_pool`）。这决定了**现有体系本质上是“当前存续 46 只精选 ETF 的观察池”，无法发现全市场 ETF，更无法保留退市/长期停牌 ETF**（W27 已确认 `etf_pool.status` 全部 active、46 只最大数据日期全为 2026-11-09、`last_trade_date` 字段语义实际等于数据截止日）。
- **现有正式 ETF 表**：`etf_pool`、`etf_daily_prices`、`etf_adjustment_snapshots`、`etf_indicator_daily`、`corporate_actions` 等（`app/database/db.py:48-223`）。`etf_daily_prices` 主键 `(code, trade_date)`，包含原始 OHLC、volume、amount、`adjusted_close`、`adjustment_type`、`adjustment_snapshot_id`、源与 `collected_at`、`quality_status/notes`；目前只保存了 `adjustment_type='qfq'` 的复权收盘缓存（W27：149 行 NULL、193 行 warning），无 `adj_factor`/后复权/前复权切换版本、无份额、无折溢价/IOPV/跟踪误差/PIT 发布时间/修订版本。
- **现有市场库 W26 采集**：`market_agent.db` 来自 `akshare.fund_name_em` + `fund_open_fund_daily_em` 当前快照（`store.py:524-525`）和东方财富 `pingzhongdata` 历史净值（`history_ingest.py:88-175`）；`market_universe` 只有当前清单，**不含已清盘/终止基金**（W27 核实 41 只正式样本终止基金/63 个终止份额 0 出现）；无 ETF 场内价、无份额/PCF、无发布时间/版本。
- **现有正式库可复用数据域**：W27 核实 61 表中已有 `fund_master`/`fund_share_classes`/`fund_nav_daily`/`fund_dividends`/`fund_fee_rules`/`fund_holding_period_rules`/`fund_subscription_status`/`fund_open_closed_periods`/`fund_lifecycle_events`/`fund_aum_history`/`fund_manager_history`/`fund_data_quality`/`etf_*`/`corporate_actions`/`index_*`/`tr_*`/`trade_calendar`/`market_calendar_day`/`backtest_*`/`validation_*` 等；大部分数据域已有表结构，应复用并最小 ALTER（详见 §6），而不是重新造表。
- **数据源接入前必须验证的失败点（来自 W27）**：`fund_name_em` 不含已清盘基金（不可作为全量生命周期种子）；`pingzhongdata` 是第三方单源、无发布时间与逐行来源，含非交易日/期末估值日与异常跳变；`etf_daily_prices` 当前 46 只截至 2026-11-09 已过期；`fund_dividends` 000015 三笔分红与净值序列冲突；W26 市场 daily 未注册定时任务；正式流水线 readiness 阻塞且前瞻观察有写入错误。以上均需在 P0 数据源验证与质量体系中覆盖。

### 3.5 推荐方案与备选方案

#### 推荐方案（按产品负责人预算批准后执行）：**混合方案 H1（低成本优先 + 官方权威）**

```text
官方交易所/证监会披露（生命周期、PCF、份额、公告）
        +  Tushare Pro（主候选：fund_basic 含退市状态、fund_daily、fund_adj、fund_share/etf_share_size）
        +  Baostock（免费独立第二源：ETF 基础含退市状态/outDate、日线/复权/交易状态）
        +  AKShare/东方财富（免费第三源/备用：日线、最新份额/PCF、场外净值/规模）
        ↓
    统一入库前交叉校验 → 原始对象存档 → 标准化 P0 表（带来源/时间/版本）
```

- **为什么把 Tushare Pro 列为低成本首选**：公开文档同时覆盖 `fund_basic(status=D, delist_date)`、`fund_daily`（2000-01-03 起）、`fund_adj`（`adj_factor` 与 `discount_rate` 折溢价率）、`fund_share`（份额）与 `etf_share_size`（8000 积分，每日总份额/总规模/净值/收盘），是已检索方案中**以较低成本同时覆盖退市元数据、原始行情、复权、折溢价与份额**的组合；且 P0 只需 ETF/指数基金范围，单次/每日请求量小。  
- **为什么同时保留 Baostock + AKShare**：Tushare 为第三方付费 API 且退市历史行情覆盖待实测；Baostock 与 AKShare 可作为独立日线/退市状态交叉校验（防止单源缺字段/修订），AKShare 是项目现有代码与 OTC 净值/PCF 入口；交易所/证监会提供生命周期与 PCF 的权威原件。  
- **为什么不用交易所免费页面作为唯一 OHLCV 主源**：交易所公开栏目以 PCF/公告/规模统计为主，没有面向开发者的完整历史 ETF OHLCV 免费 API（官方历史行情需通过 SSEInfo 商业产品），且网页改版/反爬/PDF 解析成本高；交易所栏目应作为**权威参考/PCF/份额/生命周期原件**而非唯一行情主源。  
- **验证前置条件（P0-0）**：购买/开通 Tushare 前，先用官方免费/试用能力或少量积分验证：① 退市 ETF 在 `fund_basic(status='D', market='E')` 的真实条数与 `delist_date`；② 至少 3～5 只已退市 ETF 的 `fund_daily`/`fund_adj`/`fund_share` 历史数据可否完整取出；③ `fund_adj.discount_rate` 口径（是否收盘折溢价、单位 %、是否所有 ETF 有值）；④ `fund_daily`/`etf_share_size` 最新交易日与 `fund_adj` 更新时间和调用频次是否满足每日任务；⑤ 官方权限中心显示的真实积分价格、有效期与使用协议。若上述关键项不成立，则改用“免费方案 H0”或升级评估商业方案 H2。

#### 备选方案 H0：**纯免费方案**

- 来源：AKShare/Eastmoney（OHLCV、PCF 最新、规模）+ Baostock（ETF 基础含退市状态/outDate、历史日线/复权）+ SSE/SZSE 官方公开 PCF/规模/公告 + CSRC EID/巨潮。
- 适用：预算严格为 0 或仅先做原型验证。
- 成本：0 元采购；开发/解析/维护投入更高，退市历史行情覆盖与全量 PCF 历史需实测，源稳定性/无 SLA 风险最高；不得把搜索摘要中的能力当已实现。
- 退出条件：若 Baostock 无法取到退市 ETF 历史行情，或 AKShare 无法稳定覆盖全量 ETF/反爬频繁，则升级到 H1。

#### 备选方案 H2：**商业数据方案**

- 来源：SSEInfo 官方行情历史（日 K/Level-1/Level-2，含 IOPV）+ Wind/Choice/iFinD 全量数据接口。
- 适用：产品升级为正式/对外/机构级、需要合同 SLA、全量历史退市/Level-2/IOPV 或独立审计；或 H1 实测后关键字段不达标。
- 成本：年费约 1 万～12 万元+（SSEInfo 按官方摘要；Wind/iFinD/Choice 需官方询价，第三方参考区间见 §10）；明显高于当前 1万～5万元目标资金规模，不推荐现阶段自行采购，须产品负责人预算审批与合同条款审查（尤其再分发/开源/存储限制）。

---

## 四、退市基金和 ETF 生命周期设计

### 4.1 调研：退市 ETF 历史行情与清盘基金历史净值如何补齐

| 问题 | 可行来源与核实情况 | 设计取数方式与未验证项 |
| --- | --- | --- |
| 1. 已退市 ETF 历史行情如何获得？ | **名单发现**：① Tushare `fund_basic(market='E')` 含 `status='D'` 与 `delist_date`（官方文档字段）；② Baostock `query_stock_basic()` `type=5`(ETF) 返回 `status=0`(退市) 与 `outDate`（官方文档）；③ 交易所终止上市公告/基金公告（SSE/SZSE 官网）；④ 证监会 EID/巨潮/基金公司公告。**行情回填**：按代码从 Tushare `fund_daily` / `fund_adj`、Baostock `query_history_k_data_plus`/`query_daily_history_k_ETF`、AKShare `fund_etf_hist_em`（若上游保留）以及商业源/交易所历史资料获取。 | **策略**：先用多源名单建立“曾上市 ETF 全集”（含退市）→ 按 `code` 抓取 2000/2005 至终止日的原始日线/复权/成交额 → 与终止上市公告日期、最后交易日、退市日进行对齐校验 → 冻结后作为历史数据。**未验证**：Tushare 退市 ETF 的 `fund_daily` 历史覆盖、Baostock 退市 ETF 行情可取性、AKShare/Eastmoney 退市代码是否仍有 K 线；必须用已知退市代码做 P0-0 样本实测，不能购买/开发前假定全部可用。 |
| 2. 已清盘基金的历史净值如何保留？ | ① 先用生命周期名单（Tushare `fund_basic(market='O') status='D'` + 交易所/EID/巨潮清算公告/基金公司公告 + 正式库 41 只终止样本 + 公告中的 `fund_codes`）发现曾存续但已清算基金代码；② 按已知代码尝试 AKShare/Eastmoney `pingzhongdata`/`fund_open_fund_info_em`/`fund_etf_fund_info_em`、Tushare `fund_nav`（场外基金净值接口，需核实积分与退市覆盖【待验证】）、商业源获取历史 NAV/分红；③ 从清算报告/定期报告核对最后净值日、清算截止日、最后份额/清算金额。 | **策略**：以“代码有历史记录 + 官方清算/终止证据”为准，不以当前 `fund_name_em` 决定是否存在；已清盘基金从历史表读取，不允许被当前清单覆盖/删除；保留最后净值日、终止日、清算报告日与清算去向。**W27 证据**：正式样本 41 只终止基金/63 个终止份额在 W26 市场库 0 出现，说明当前 `fund_name_em` 路线必然遗漏清盘基金；必须新增外部名单种子与按代码回填。**未验证**：Eastmoney `pingzhongdata` 对已清盘代码是否持续保留、Tushare 场外 `fund_nav` 对清盘基金覆盖，须实测。 |
| 3. 基金合并、转型、代码变更如何关联？ | 官方披露：基金份额持有人大会决议/公告、基金合同变更/合并公告、清算报告、交易所/管理人公告、基金更名公告；正式库已有 `fund_lifecycle_events` 字段（`event_type`、`detail`、`successor_fund_id`、`announcement_id/url`、`fund_codes`、`product_structure`、`event_fingerprint`，当前 49 行/41 终止、`successor_fund_id` 全 NULL）。 | **策略**：解析公告正文/标题（结构化规则 + 人工复核队列）抽取“原代码/原名称 → 新代码/新名称/新基金”关系，写入 `fund_relation`（关系类型：`merged_into` / `converted_to` / `code_changed` / `feeder_master` / `share_class_conversion`）和 `fund_identity_history`（更名/代码/份额类别）；无公告明确 successor 时保持 `NULL/unknown`，禁止推断。每条关系记录 `effective_date`、`announcement_date`、`published_at`、`announcement_url/id`、`evidence_level`。**未验证**：全市场历史合并/转型公告量与自动解析准确率；需人工复核关键关系。 |
| 4. 如何区分正常停牌、暂停申购、暂停赎回、暂停交易、终止运作？ | 不同维度、不同证据源（见 §4.2）。交易所交易状态/日线 `tradestatus`（Baostock 字段）与停牌公告 → 暂停交易/停牌；基金每日申赎状态快照与公告 → 暂停申购/赎回；交易所终止上市决定 → 终止上市（摘牌）；基金合同终止/清算报告 → 清盘（终止运作）；持有人大会/合同变更 → 合并/转型。 | **策略**：不制作单一混合 enum，而采用“生命周期状态 + 上市交易状态 + 申购状态 + 赎回状态”四个维度（§4.2）；每个状态有时间区间与证据等级；同一基金可同时处于“已终止上市（摘牌）”与“清盘中（尚未清算完成）”，也可“暂停申购但正常赎回/交易”。W27 中 `fund_master.lifecycle_status` 仅 `unknown/terminated` 且 `terminated_date` 0 非空、`fund_lifecycle_events` 49 条仅成立/终止两类，无法表达上述区别，P0 需补齐。 |
| 5. 如何避免只用当前存续基金形成幸存者偏差？ | ① 全生命周期种子：Tushare `fund_basic status=D`、Baostock `status=0/outDate`、交易所终止公告、EID/巨潮清算报告、基金公司公告、正式库 41 终止/63 终止份额；② 回测 universe 改为按信号日从 `fund_state_interval` 查询当时存续/上市/可申赎/可交易状态；③ 退市/清盘后按最后交易日/最后净值与清算规则强制退出；④ 覆盖率对账与审计报告。 | **验收**：每个回测年度报告“当年存续但当前已退市/清盘的基金数量及覆盖情况”，并与外部退市清单对账；不得再以 `JOIN market_nav_snapshot (MAX snapshot_date)` 或 `etf_pool` 当前集合生成历史池。W27 的 `backtest_universe.py:66-112`、`strategy.py:49-104` 必须在后续重构中替换为 as-of universe。 |

### 4.2 生命周期状态模型（多维度，非单一枚举）

#### 4.2.1 四个独立状态维度

| 维度 `dimension` | 适用对象 | 状态枚举 `state` | 数据来源/判定规则（含证据等级） |
| --- | --- | --- | --- |
| `lifecycle`（基金合同/法律存续） | 基金本体（含 ETF） | `pre_launch`（募集/成立前）、`active`（正常运作）、`liquidating`（清算中）、`liquidated`（已清盘/清算完成）、`merged_into`（已合并入其他基金）、`converted`（已转型）、`unknown` | 官方基金合同生效/成立公告、清算报告/合同终止公告、合并/转型公告；交易所/证监会 EID/巨潮/基金公司公告；证据 A/B；无证据保持 unknown，禁止推断日期 |
| `listing`（交易所上市交易；ETF/LOF 等场内） | 场内份额/ETF | `not_listed`、`listed`、`suspended_trading`（停牌）、`delisted`（终止上市/摘牌）、`unknown` | 交易所上市公告书/终止上市决定/停牌复牌公告、Baostock `tradestatus`/日线停牌特征（若日线 OHLC 同值且量额=0，仅作观测证据 `C`，需与公告交叉）；`delisted` 必须优先有交易所公告/退市日证据 |
| `purchase`（申购） | 场外基金份额（含 ETF 联接/指数基金；场内 ETF 不适用） | `open`、`limited`（限大额）、`suspended`（暂停申购）、`closed`（封闭期/不可申购）、`unknown` | 基金公司公告/招募说明书/开放期公告、基金销售平台/东方财富每日快照（当前 W26 `market_nav_snapshot` 有单日 26,602 只状态，但只有 2026-12-29 一天）→ P0 开始每日留存快照；历史仅能按公告事件重建，无公告则 `unknown` |
| `redeem`（赎回） | 场外基金份额 | `open`、`limited`、`suspended`（暂停赎回）、`closed`（封闭/持有期内）、`unknown` | 同上；同时用 `fund_holding_period_rules` 表达持有期/开放窗口限制 |

**可选辅助维度**：`trading_observed` 可由行情数据直接计算（有成交/停牌/无行情），作为每日观测事实放 `etf_daily_prices`/`tradestatus` 字段，不混入公告状态区间（两者可并存并在 PIT 查询中合并语义：可交易性需同时考虑上市状态、当日 tradestatus、停牌状态）。

#### 4.2.2 题目要求的状态到模型映射

| 题目状态 | 对应维度/值 | 关键区分证据 |
| --- | --- | --- |
| 正常运作 | `lifecycle=active` +（若场内）`listing=listed` + `purchase/redeem=open/limited` | 无终止/停牌/暂停公告，且有正常行情/净值；`active` 不等于一定可申购（可能限大额/暂停） |
| 暂停申购 | `purchase=suspended` | 基金公告/开放日公告/每日申赎快照；不影响 `lifecycle` 与二级市场交易 |
| 暂停赎回 | `redeem=suspended` | 基金公告/巨额赎回/流动性公告；与“持有期锁定不可赎回”区分（后者 `redeem=closed` 由持有期规则驱动） |
| 暂停交易 | `listing=suspended_trading`（场内）/当日 `tradestatus=suspended` | 交易所停牌公告/复牌公告；日线观测 `volume=0`、`OHLC` 同值只作辅助，不能单独证明长期停牌原因 |
| 终止上市 | `listing=delisted`（含 `delist_date`） | 交易所终止上市决定/摘牌公告；可能仍处于 `lifecycle=liquidating/liquidated` |
| 清盘 | `lifecycle=liquidated`（过程 `liquidating`） | 基金合同终止公告、清算报告、最后净值日/清算款支付公告；与“已终止上市”分开记录 |
| 合并 | `lifecycle=merged_into` + `fund_relation(merged_into, from→to)` | 持有人大会/合同变更/合并公告；必须记录 successor 与生效日，无证据不填 |
| 转型 | `lifecycle=converted`（或出表+新基金） + `fund_relation(converted_to/contract_change)` | 持有人大会/合同修订/基金类型/投资目标变更公告；保留旧代码/旧名称历史 |
| 更名 | `fund_identity_history`（identity_type=name，old/new、effective_from、published_at）+ 主表当前名称 | 基金更名公告/交易所简称变更公告；禁止覆盖历史名称 |
| 代码变更 | `fund_identity_history`（identity_type=code）+ `fund_relation(code_changed)` | 交易所/基金公司代码变更公告；需保留新旧代码双向映射；无公告则 unknown |

### 4.3 生命周期事件抽取、补齐与更新流程

```text
1) 全量种子（历史一次性 + 每日增量）
   - Tushare fund_basic(market=E status=L/D/I, market=O status=L/D)（待 token 验证）
   - Baostock query_stock_basic(type=5/..., status=0/1, outDate)
   - 交易所公告/产品列表/终止上市公告（SSE/SZSE）
   - CSRC EID + 巨潮资讯 + 基金公司官网公告（清算报告/合同终止/合并/转型/更名）
   - 正式库已有 49 条生命周期事件/41 终止样本（迁移并复核）
2) 原始证据存档：每份公告保存 URL、公告ID、标题、日期、PDF/HTML 原文 SHA256、抓取时间；解析结果写 event_fingerprint 去重
3) 事件标准化：event_type / effective_date（未知=NULL并标记）/ announcement_date / published_at / available_at / evidence_level / confidence / source_id / related codes / successor / details_json
4) 状态区间推导：按 subject + dimension 排序生成 fund_state_interval（同一时刻不可重叠；新事件到来时截断旧区间 effective_to；保留历史区间）
5) 历史行情回填：按全量代码清单（含退市/清盘）批量抓取行情/净值/分红；抓取前校验代码在交易所/公告存在；抓取后与上市日/退市日/终止日对账；缺失即告警，不静默丢弃
6) 每日增量：新增公告/状态、上市/退市/清盘事件、行情更新；写事件/区间 + 快照批次 + 质量校验
7) 人工复核队列：解析置信度低、日期矛盾、合并/转型 successor 不明确、无官方公告的退市/清盘事件进入待复核，不发布为高置信事件
```

- **事件类型枚举**（新 `fund_lifecycle_event.event_type` 可覆盖）：`established`、`listed`、`listed_suspended`、`listing_resumed`、`delisted`、`contract_terminated`、`liquidation_started`、`liquidation_completed`、`merged`、`converted`、`renamed`、`code_changed`、`purchase_suspended`、`purchase_resumed`、`purchase_limited`、`redeem_suspended`、`redeem_resumed`、`share_class_changed`、`other`。
- **状态区间与事件的区分**：事件表保留“发生了什么/证据/发布日”；状态区间表保留“某维度在某时间段是什么状态”，由事件推导并带 `source_event_id`，供 as-of universe 查询高效使用；若同一状态无结束证据，`effective_to=NULL` 并标记 `is_current=1`。
- **日期纪律**：`effective_date` 与 `announcement_date/published_at` 分开；只有公告日而无法确定生效日时 `effective_date=NULL`、`effective_date_basis='unknown'`，不允许用公告日期或抓取日期冒充生效日；公告可能晚于生效日（如追溯调整），PIT 查询按 `available_at` 约束可见性、按 `effective_date`（或区间）判断业务状态，两者缺一不可。
- **幸存者偏差审计指标**：`terminated_known_count`、`terminated_history_fetched_count`、`delisted_etf_discovered`、`delisted_etf_history_fetched`、`missing_terminated_residual`（与外部源对账差）、`backtest_universe_includes_terminated`。每次回测必须附此清单。

### 4.4 生命周期管理机制与回测/决策边界

- **当前选基/决策**：只从 as-of 截止时点状态为 `lifecycle=active` 且交易/申赎规则允许的标的中选择；若基金处于 `list=delisted`、`purchase=suspended` 等则在研究建议中显式提示/剔除规则可配置。
- **历史回测**：按信号日+可用时间查询当时 universe；持有标的若在持有期间发生 `delisted`/`liquidated`，必须按预先声明的退出规则（最后交易日收盘/最后净值日净值+清算到账延迟）模拟强制退出，不允许用 ffill 延续价格/净值到回测结束；对合并/转型按 `fund_relation` 切换 successor 或按公告现金结算规则处理（若规则未知则标记 `exit_rule_unknown` 并从“可验证样本”中剔除）。
- **数据质量**：生命周期事件必须能回放到公告原文；同一事件多源重复用 `event_fingerprint` 合并；与交易所公告/清算报告冲突时以官方为准并记录冲突；`successor_fund_id`/关联代码为空时不得臆测。

---

## 五、Point-in-Time 数据架构

### 5.1 四个时间 + 可用时间 `available_at`：定义与示例

| 时间字段 | 定义 | 示例（必须区分） |
| --- | --- | --- |
| `valid_time` / `effective_date`（业务生效时间） | 数据描述的业务事实在现实世界生效的日期/时间区间 | ETF 日线 `trade_date=2024-01-02`；基金净值 `nav_date=2024-01-02`；PCF 对应交易日 `2024-01-02`；基金终止上市 `effective_date=2024-03-15`；费率规则 `effective_from=2023-01-01`；定期报告 `report_period_end=2023-12-31`；`valid_to` 对区间型事实使用 |
| `published_at`（公开时间） | 来源/义务人实际对外公开该信息的时间（能取得则记录精确时间戳，带时区；不能取得则 NULL，不猜测） | 上交所 ETF PCF 交易日约 08:30 披露（T 日盘前）；每日行情收盘后（约 15:00 后）；基金净值通常 T 日晚间或 T+1 早间（QDII 更晚）；临时公告落款/发布日；定期报告法定最迟时限（季报 15 个工作日等） |
| `ingested_at`（系统采集时间） | 本系统实际首次成功抓取并写入/存档该记录的真实时间；**永不篡改**，回填历史数据时就是回填当天时间 | 2026-12-31T09:10:00+08:00 抓到的 2024-01-02 历史净值：`valid_time=2024-01-02`、`ingested_at=2026-12-31...`；不能把它改成 2024 年 |
| `revised_at`（修订时间） | 同一业务事实产生新版本（源更正/重述/补充）时，记录新版本发布/被系统接收的时间；旧版本保留在修订日志 | 交易所/数据商更正 2024-01-02 成交量，2024-01-03 发布新版：`revised_at=2024-01-03...`, `revision_no=2`，旧值仍在 `data_revision_log` |
| `available_at`（决策可用时间） | 用于 as-of 查询的实际可用阈值；由 `published_at`/采集与披露规则/证据等级推导，**与 `valid_time` 分离** | A_live：实时采集 `available_at = max(ingested_at, published_at)`；A_official：有官方发布时间戳的公告/披露可用 `published_at`（加系统抓取校验）；B_rule：按有依据的披露规则推导保守可用时间（如 PCF T 日 08:30 后、某类净值 T+1 开盘后）并标 B；C_vendor：无发布时间，研究模式才允许且采用声明滞后假设（如 T+1 收盘后）并标 C；D_unknown：不赋予历史可用时间，不用于 as-of |

**关键反例（必须写进测试）**：  
> 我们在 2026-12-31 回填 2024-01-02 的历史日线。即使 `valid_time=2024-01-02`，`ingested_at=2026-12-31`；若没有 A/B 级公开时间证据，`available_at` 不得设为 2024-01-02。用 `as_of=2024-01-02T15:00:00+08:00` 查询时必须返回“当时不可用/被排除”；只有后续以 `availability_level` 明确授权的“研究回测模式”才可按声明规则使用并显示警告。前瞻/严格 PIT 必须使用系统上线后每日真实采集记录（A_live）或官方时间戳（A_official）。

### 5.2 可信等级与降级策略（A/B/C/D）

| 等级 | 名称 | 判定条件 | 可用于 strict PIT？ | 可用于 research backtest？ | 记录要求 |
| --- | --- | --- | --- | --- | --- |
| A | `A_live` / `A_official` | 系统每日实时采集并记录真实 `ingested_at`（无篡改）；或官方来源提供明确 `published_at` 时间戳且可核验原文 | ✔（且满足 `available_at<=as_of_cutoff`） | ✔ | `published_at`（若有）+`ingested_at`+`source_id`+`raw_object_id` |
| B | `B_rule` | 无逐条精确时间戳，但有官方规则/法规/交易所披露时间可推导保守可用时间（如 PCF 08:30、季度报告最迟 15 个工作日、收盘价 15:00 后） | ✔ 仅当产品负责人确认该规则表并保留规则证据；或降级用于研究 | ✔（需标注） | `availability_rule_id`、`availability_basis`、规则证据 URL |
| C | `C_vendor_estimate` | 第三方历史 API/网页历史序列无逐行发布时间，只能按统一滞后假设（如 T+1 09:30 / 收盘后）估计 | ✘（禁止进入严格前瞻/正式验证） | ✔ 仅研究模式，且必须显式滞后假设、不能宣称无前视；结果附警告 | `availability_basis='vendor_lag_assumption'`、`lag_rule`、来源、证据等级 |
| D | `unknown` | 无来源、无发布时间、无规则可推定 | ✘ | ✘（仅允许描述性统计，不得进入回测/决策） | 标记并进入质量缺口清单 |

- **降级原则**：`published_at` 未知时不得伪填；`available_at` 由规则表推导时必须记录规则 ID 与等级；`valid_time` 早于 `ingested_at` 的历史回填记录必须 `backfill_flag=1`；`ingested_at` 绝不参与“假装历史可用”的换算。
- **模式开关**：`strict_pit` 只接受 A（以及明确批准 B）且 `available_at <= as_of_cutoff`；`research_backtest` 接受 A/B/C，但所有结果必须带 `availability_mode` 与 `availability_mix` 汇总；任何 D 级数据自动排除并计入质量报告。旧 `market_agent.db` 的 35.6M 行历史净值如保留使用，默认全部为 `C/D`（无逐行发布/版本；可研究、不可严格 PIT），不得改写其 `ingested_at` 来伪装成 A。
- **默认披露时间规则表（`data_availability_rule` 设计，需产品负责人确认后才生效）**：
  - 交易所 ETF PCF：有效交易日 T，官方页面交易日约 08:30 披露（上交所官方页摘要）；`available_at` 保守取 T 日 08:35（+08:00），等级 B（若系统每日 08:30 后实时抓取则 A_live）；
  - 场内 ETF 日线/指数日线：有效交易日 T，收盘后（约 15:30 以后）可获取；实际数据商发布时间与延迟不同，`published_at` 若源提供则用源，否则研究模式保守取 T 日 16:30 或 T+1 开盘前，等级 B/C 标注；
  - 场外基金单位净值：有效日 T，法规/合同要求通常在 T 日晚间或 T+1 披露；不同基金/QDII 差异大，`published_at` 未知时研究模式保守取 T+1 日 09:30（QDII 建议 T+2/T+3 可配置），等级 B/C；严格 PIT 以系统实时采集 A_live 为准；
  - 定期报告/规模/持仓：`valid_time` 用 `report_period_end`，`published_at` 取公告日（EID/巨潮/管理人公告），可用时间以公告日/时间；法定最迟发布时限仅用于发现逾期，不得代替实际公告日；
  - 生命周期事件/终止上市：生效日（如摘牌日）与公告发布日分离，`available_at` 取公告实际发布时间（A_official）；只有公告日无具体时间则保守取公告日次日 00:00（B_rule）并在规则表登记；禁止把公告日之前的日期视为已知。

### 5.3 版本记录、修订审计与历史快照机制

#### 5.3.1 存储策略（拒绝“每天整库复制”与“静默覆盖”）

1. **原始层不可变**：每次抓取/下载保存 `raw_ingest_object`（URL/参数/HTTP 状态/抓取时间/`published_at`/有效日/字节数/SHA256/本地文件路径/解析器版本）；原始文件放在 `data/raw/` 分来源/日期目录（不写入 Git，按备份策略归档）；即使解析失败也保留原始对象与错误。
2. **当前表（latest cache）+ 修订日志（append-only）**：
   - 现有事实表（`fund_nav_daily`、`etf_daily_prices`、`index_daily`、`fund_dividends`、`etf_share_daily` 等）继续保存每条业务键的**最新版本**，并新增 `revision_no`（初始 1）、`row_hash`、`source_id`、`published_at`、`available_at`、`availability_level`、`availability_basis`、`ingested_at`（已有则复用/统一语义）、`revised_at`、`backfill_flag` 字段。
   - 任何对已有行的值变更（非相同 `row_hash`）必须：① 将**旧版本整行**写入 `data_revision_log`（含旧 `revision_no`、旧 `available_at`、旧 `row_hash`、`values_json`）；② 当前表更新为新值、`revision_no = 旧+1`、`revised_at=now`、`available_at=新版本公开/可用时间`、`batch_id`；③ 写入一条 `data_revision_log` 记录本次变更摘要（changed_fields、新旧 hash、原因/源批次）。不做物理删除；源端消失时写 tombstone/状态事件或质量缺口，不从历史表删除。
   - 查询某业务键在 `as_of` 时的值：
     ```
     IF current_row.available_at <= cutoff: 使用 current_row
     ELSE: 在 data_revision_log 中查找该 key 且 available_at <= cutoff 的最高 revision 版本
           若无 -> 该事实在 cutoff 不可用（对 strict_pit 返回缺失；对 research 可按声明的 C/B 规则评估）
     ```
     相同业务键发生多次修订时，`data_revision_log` 按 `revision_no` 链式保存；每行 `row_hash` 用规范化字段哈希，确保可复现。

3. **每日/每次批次快照清单 `data_version_batch`**：记录批次 ID、数据域、运行模式（full/incremental/backfill）、`as_of_cutoff`、开始/结束、状态、输入/输出行数、数据集哈希（按表+主键排序的 row_hash 聚合）、父批次、备注；每次回测/决策/简报记录其所用 `batch_id`/`as_of_cutoff`/`availability_mode`（在 `backtest_runs`/`strategy_runs`/决策输出中追加字段或单独关联表）。这样无需每天复制整库也能重现“那天系统用的数据集”；关键决策输入可另存压缩 manifest 或 Parquet/SQLite 备份（按保留策略）。
4. **修订审计**：`data_revision_log` 记录 `table_name`、`row_key`、`revision_no`、`old_hash/new_hash`、`changed_fields_json`、`old_values_json/new_values_json`、`valid_time`、`published_at`、`available_at`、`revised_at`、`batch_id`、`source_id`、`reason`；可按时间/表/键审计；数据质量报告统计修订次数与原因分布；禁止 mute 掉修订。
5. **SQLite 兼容性**：当前数据库为 SQLite；上述均为 `ALTER TABLE ADD COLUMN` + 新表 + 索引 + 触发器/应用层写入约束；不重建现有 35.6M 行大表；后续若数据规模达到数千万 ETF/PCF 行需要评估分区/独立分析库（DuckDB/Parquet）或迁 PostgreSQL，先以 P0 小规模 ETF 域验证。

### 5.4 历史查询接口设计

#### 5.4.1 统一语义参数

- `as_of_cutoff`：ISO 8601 带时区的时间戳（必须显式，例如 `2024-01-02T15:00:00+08:00`）；若调用方只给 `as_of_date`，必须由调用方选择或服务端按明确的 `decision_cutoff_time` 配置（并在响应中回显），不得隐式用“今天结束”。
- `mode`：`strict_pit`（默认）/`research_backtest`；服务端在响应中返回模式、可用等级汇总、排除原因。
- `availability_levels`：strict 仅允许配置允许的等级（默认 A + 经批准 B）；research 允许 C 但返回警告。

#### 5.4.2 接口草案（只读，供后续 W29 实施；本轮不实现）

| 接口（研究/内部 API） | 输入 | 输出关键字段 | 用途 |
| --- | --- | --- | --- |
| `GET /api/market-agent/v2/securities` | `as_of_cutoff`, `mode`, `asset_type`(ETF/INDEX_FUND/...), `exchange`, `lifecycle`, `listing`, `purchase_state` | `as_of_cutoff`, `mode`, `batch_id`, `items[]`（代码/名称/类型/venue/状态区间/available_at/level）、`excluded_summary` | as-of 证券池/universe（回测选基与历史复盘） |
| `GET /api/market-agent/v2/securities/{code}` | 同上 | 主数据 + 当前 as-of 名称/类型/生命周期/状态 + 历史别名/关系 + 数据版本 | 单基 as-of 档案 |
| `GET /api/market-agent/v2/prices/{code}` | `start`, `end`, `as_of_cutoff`, `mode`, `adjust=raw|hfq|qfq` | 日线 OHLCV/amount/adj_factor/复权因子/availability/level/revision | as-of 行情（qff 使用 as-of 可用因子而非今天因子） |
| `GET /api/market-agent/v2/nav/{share_class}` | 同上 | 单位/累计净值、分红事件、日收益/总收益、可用等级 | 场外/ETF 净值与分红 |
| `GET /api/market-agent/v2/status/{code}` | `as_of_cutoff` | lifecycle/listing/purchase/redeem 状态 + 证据事件 + 可用时间 | 生命周期/申赎状态 |
| `GET /api/market-agent/v2/events/{code}` | `as_of_cutoff`, `include_known_later=false` | 在 cutoff 已知的生命周期事件/关系/公告证据 | 解释与审计 |
| `GET /api/market-agent/v2/fees/{share_class}` | `as_of_cutoff`, `venue`, `account_id`（用户配置标识） | 官方费率和账户配置（带 effective_from/to、来源/确认状态） | 成本模拟输入 |
| `GET /api/market-agent/v2/version` | `as_of_cutoff` | 批次哈希、覆盖范围、可用等级统计、质量摘要 | 可复现性/质量报告 |

- **向后兼容**：现有 `/api/market-agent/status|fund|compare|screen|market|decision|ask` 保持现状（仍是当前快照研究口径）；新增 `/v2` 或 `/p0` 命名空间，旧接口在响应中标注 `data_basis='legacy_current_only'`，不得把旧接口包装为 as-of 能力。
- **实现层约定**：统一 repository/PIT 查询构造器，禁止业务代码直接 `SELECT MAX(snapshot_date)`/`JOIN market_nav_snapshot` 取历史池；查询结果可缓存但缓存键必须包含 `as_of_cutoff + mode + batch_id + query_hash`。
- **可验证性**：提供 `pit_replay` 审计工具：给定 `as_of_cutoff` 列出所有进入计算的数据版本/哈希与排除项；回测/决策日志保存该清单；任何“当前值回填历史”由质量规则与代码审查双重阻止。

---

## 六、数据库表结构设计（P0 最小改造）

### 6.1 设计原则与规范库选择

1. **主库选择：复用正式库 `data/fund_agent.db`（建议作为 P0 规范主库）**
   - 理由：现有 61 张表已覆盖 A 基金主数据/份额、B 生命周期（部分）、C 净值/分红、D ETF 池/日线/复权快照/ETF 指标/公司行动、E 指数/TR/基准/日历、F AUM、I 费率/持有期/申赎、J 数据质量，以及回测/验证/账本/审计表；它已有证据等级、来源 URL/公告 ID、迁移脚本惯例。`market_agent.db` 仅 14 张扁平表，缺外键、证据、生命周期/费用/指数等结构，若在其上重建这些表会产生大量重复。
   - **范围**：P0 规范库覆盖“全量 ETF（含退市）+ 目标范围内的指数基金/ETF 联接/必要场外指数基金 + 指数/基准”；**不把 35.6M 行全市场场外净值迁入**；`market_agent.db` 保留为只读广域场外研究档案（可继续查询，但不可作为严格 PIT/正式决策输入；如未来要纳入更多 OTC，需另行专项）。
   - **迁移方式**：向后兼容（`CREATE TABLE IF NOT EXISTS` / `ALTER TABLE ADD COLUMN` / 新表 + 索引 + 数据回填脚本 + 备份 + 校验哈希）；不修改既有列类型/主键、不删除旧表/旧数据；旧 `fund_lifecycle_events` 保留只读并由新规范表迁移/对照；旧 `etf_pool`/`etf_daily_prices` 可在原表上扩展不重建（见 §6.4）。
2. **最小新增表原则**：只为既有表无法表达的通用能力新增表：通用来源/原始对象/批次/修订日志（H）、扩展生命周期/状态/关系/身份历史（B）、ETF 份额日频（F/D）、交易规则与账户费表（I）、可选 P1 G/E 扩展表；其余全部复用现有表。
3. **命名/键规范**：规范库内继续使用已有 `fund_id`/`share_class_id`/`code`/`share_class_code`；新表统一用 `security_key` 或明确外键；所有表 `source_id` 关联 `data_source_registry`；所有写操作经 `data_version_batch`；所有时间 ISO 8601 含时区（数据日期 `YYYY-MM-DD`，时间戳 `YYYY-MM-DDTHH:MM:SS+08:00`）。
4. **未执行声明**：以下 DDL/ALTER 仅为设计蓝图，W28 不执行；实施前须按项目规则单独写 `migrations/*.sql` 并通过只读回归与正式库备份。

### 6.2 十个数据域（A～J）逐一改造设计

> 说明：表中“现有字段”只列关键字段/现状；“缺失字段”含 PIT 与业务字段；“新表”仅列该域新增（跨域通用表见 §6.3）；“更新频率”指正常运行频率；“历史补齐方式”指一次性回填；“关联现有模块”指未来 W29+ 阅读/写入边界。

#### A. 基金基础信息（Fund master / share classes）

| 项 | 设计 |
| --- | --- |
| 现有表 | `fund_master`（120 行）、`fund_share_classes`（149 行）、`etf_pool`（46 行）；市场库 `market_universe`（31,927，只读档案） |
| 现有字段 | `fund_master`: fund_id, fund_code_primary, fund_name, fund_full_name, fund_company, custodian, fund_type_l1/l2, invest_scope, benchmark, established_date, terminated_date, lifecycle_status, is_index_fund, tracking_index, needs_review, source, source_updated_at, ingested_at, data_version；`fund_share_classes`: share_class_id, fund_id, share_class_code/name/type, currency, is_primary, management_fee, custody_fee, sales_service_fee, min_purchase, min_holding, listed_date, terminated_date, source, ingested_at；`etf_pool`: code, name, category, fund_type, tracking_index, established_date, listing_date, listing_date_source, last_trade_date, history_rows, latest_price, data_source, source_tested_at, status |
| 缺失字段 | 统一 `venue_type`（SH/SZ/OTC）、`is_etf`/`structure_type`、`tracking_index_code`（指数代码映射）、`exchange`、上市/退市状态与 `delist_date`（主表只保留最新摘要，历史在 B）；`fund_share_classes`: `venue`、`is_etf`、`published_at/available_at/availability_level/source_id/revision_no/row_hash`；`etf_pool`: `share_class_id`（关联主表）、`exchange`、`delist_date`、`currency`、`status` 语义澄清、PIT 字段；全量 ETF/指数基金/ETF 联接映射（`fund_relation` 表达 feeder/master，不新增重复主数据表） |
| 是否需要新增表 | 不新增独立基金主表；复用 `fund_master`/`fund_share_classes`/`etf_pool`；新增 `fund_relation`/`fund_identity_history` 表达映射/别名（§6.3） |
| 与现有模块关联 | 未来 `store.py`/`schema_w26.py` 或新 P0 repository 读取；现有 `decision.assign_sleeve`/`etf_pool` 查询改为读 P0 as-of 主数据；`api/market-agent` v2 暴露 |
| 数据更新频率 | 新成立/上市/新份额：事件驱动+每日检测；静态字段（公司/跟踪指数/费率）每周/月度复核+公告事件触发 |
| 历史补齐方式 | 用 Tushare `fund_basic`+Baostock `query_stock_basic`+交易所产品列表/公告+现有 120 样本重建全量 P0 清单；对冲突字段保留原值与证据，进入人工复核；ETF 全部纳入（含历史退市）；指数基金/联接按产品目标规则纳入并建映射 |

#### B. 基金生命周期及历史状态

| 项 | 设计 |
| --- | --- |
| 现有表 | `fund_lifecycle_events`（49 行；event_type CHECK 仅 established/terminated/merged/share_change/renamed/unknown；event_date/announcement_date/announcement_id/url/detail/successor_fund_id/evidence_level/source/product_structure/fund_codes/event_fingerprint/fetched_at）、`fund_master.lifecycle_status/terminated_date`、`fund_share_classes.listed_date/terminated_date`、`fund_subscription_status`（12 行单日 2026-11-19）、`fund_holding_period_rules`（12 行）、`fund_open_closed_periods`（0 行） |
| 现有字段 | 见 W27/迁移 `phase3b4_2_lifecycle_fee_ingestion.sql`；缺多维状态区间、扩展事件类型、合并/转型/代码关系、更名/代码历史、PIT 字段 |
| 缺失字段 | `fund_lifecycle_event`: 扩展事件类型/effective_from/to/published_at/available_at/evidence_source_url/confidence/batch_id/revision_no；`fund_state_interval`: 维度/状态/生效区间/发布/可用时间；`fund_relation`: 合并/转型/代码变更/联接映射；`fund_identity_history`: 历史名称/代码/份额类别及生效时间；`fund_subscription_status` 补 PIT/来源字段并自 P0 起每日留存 |
| 是否需要新增表 | **是**：`fund_lifecycle_event`（规范事件表；旧 `fund_lifecycle_events` 保留只读并迁移 49 行后不再写入）、`fund_state_interval`、`fund_relation`、`fund_identity_history` |
| 与现有模块关联 | 替换 `decision.py`/`backtest_universe.py`/`analytics.py` 对当前快照/当前分类的状态依赖；面板/API v2 读取 as-of 状态；`fund_master.lifecycle_status/terminated_date` 保留为快速摘要（由事件表派生） |
| 数据更新频率 | 每日扫描新增公告/交易所状态/申赎快照；事件驱动；状态区间随事件更新 |
| 历史补齐方式 | 多源种子与公告解析（§4.3）；现有 49 条事件迁移并补公告原文证据；41 只终止样本与 63 终止份额优先核验；回填退市/清盘基金历史行情/净值；无证据事件保持 unknown 并进入人工复核队列 |

#### C. 基金历史净值和分红

| 项 | 设计 |
| --- | --- |
| 现有表 | `fund_nav_daily`（313,288 行，最新 2026-12-30；W27 核实 `daily_return` 曾全 NULL、61/147 份额早于 2026-12）、`fund_dividends`（376 行/42 份额）；市场库 `market_fund_nav_history`（35,637,407 行，只读研究档案）、`strategy_nav_history`（6 只策略样本） |
| 现有字段 | `fund_nav_daily`: share_class_id, nav_date, nav_kind, unit_nav, acc_nav, per_10k_yield, seven_day_annual, daily_return, nav_status, source, ingested_at, PK(share_class_id,nav_date,nav_kind)；`fund_dividends`: dividend_id, share_class_id, record_date, ex_date, pay_date, cash_per_share, per_10_raw, dividend_type, reinvest_nav, source, source_updated_at, ingested_at；缺 PIT/公告日/修订 |
| 缺失字段 | 事实表统一补 `source_id`, `published_at`, `available_at`, `availability_level`, `availability_basis`, `revised_at`, `revision_no`, `row_hash`, `backfill_flag`；`fund_dividends` 补 `announcement_date`, `announcement_id`, `announcement_url`, `published_at`, `available_at`, `availability_level`, `source_id`, `revision_no`, `row_hash`, `backfill_flag`；`fund_nav_daily` 可按需要计算并缓存合规总收益（建议以视图/计算函数 + 分红事件为准，暂不新增全量重复表） |
| 是否需要新增表 | 不新增 NAV 事实表；新增通用 `data_revision_log`/`raw_ingest_object`/`data_version_batch`；分红冲突台账通过 `fund_dividends` 补字段+质量记录/修订日志解决；ETF 单位净值通过把 ETF 纳入 `fund_share_classes`/`fund_nav_daily` 表达（同一事实域，不再建 ETF NAV 表） |
| 与现有模块关联 | 替换 `store.rebuild_strategy_history_from_market`/`seed_strategy_history` 成为唯一总收益来源；`analytics` 指标计算改 as-of 输入；旧 `strategy_nav_history` 保留为历史参考（不再作为全量事实源）；市场库旧 35.6M 行仅只读档案 |
| 数据更新频率 | 交易日每日（场外 T 日晚/T+1；QDII 标注延迟）；分红事件公告/除息驱动；货币基金每万份收益/7 日年化每日 |
| 历史补齐方式 | P0 先回填全量 ETF+目标指数基金/联接的净值与分红（官方/Tushare/Baostock/AKShare/基金公告）；对已知清盘基金按代码回填；对 000015 三笔冲突分红建立校验阻塞并保留原记录不静默修改；如产品要求覆盖全部 OTC 3 万只，保留 `market_agent.db` 或另行专项迁移，不混入 P0 规范库 |

#### D. ETF 场内历史行情

| 项 | 设计 |
| --- | --- |
| 现有表 | `etf_pool`(46)、`etf_daily_prices`(116,609；止于 2026-11-09)、`etf_adjustment_snapshots`(139)、`etf_indicator_daily`(350,292；3 版本)、`corporate_actions`(166/34 代码) |
| 现有字段 | `etf_daily_prices`: code, trade_date, open, high, low, close, volume, amount, adjusted_close, adjustment_type, adjustment_snapshot_id, adjustment_collected_at/source/coverage_start/end, quality_status/notes, source, collected_at, PK(code,trade_date)；`etf_pool` 见 A；`etf_adjustment_snapshots` 有 run_id/code/status/coverage/matched/rows/missing/issue/is_current/created_at |
| 缺失字段 | `etf_daily_prices`: `prev_close`, `pct_chg`, `turnover_rate`, `tradestatus`（交易/停牌状态）, `adj_factor`（权威复权因子/来源版本）, `source_id`, `published_at`, `available_at`, `availability_level`, `availability_basis`, `revised_at`, `revision_no`, `row_hash`, `backfill_flag`；`etf_pool`: share_class_id, exchange, delist_date, 全量 ETF 行与状态；无份额/折溢价/IOPV/跟踪误差/流动性指标→新建 `etf_share_daily`（P0），可选 P1 `etf_pcf_snapshot`/IOPV；`adjusted_close` 语义：保留为兼容缓存，**权威原始价+adj_factor+公司行动**为准，禁止只依赖 qfq 缓存回测 |
| 是否需要新增表 | **是（少量）**：`etf_share_daily`（每日份额/规模/净值/来源/PIT/修订）；可选 P1 `etf_pcf_snapshot`（若纳入 PCF 解析）；不新建独立 ETF 行情主表（复用 `etf_daily_prices`） |
| 与现有模块关联 | `app/database/db.py` 的 `etf_pool/etf_daily_prices/etf_indicator_daily` 写入层；`app/data/collectors/akshare_collector.py` 替换/扩展多源适配器；后续回测引擎读取 P0 行情+规则表；旧 `etf_indicator_daily` 作为派生缓存，须带 `data_version_batch_id` 或可从事实重算 |
| 数据更新频率 | 交易日盘后每日（+盘前 PCF 若接入）；份额/规模每日；复权因子随公司行动/源更新；上市/退市事件驱动；最新数据 SLA 目标需待产品确认（建议 T 日盘后至 T+1 早间完成核心行情，作为待确认项） |
| 历史补齐方式 | 全量 ETF 代码（含退市）按 2000/2005 至最新回填原始 OHLCV+amount；同时保存 raw/adj_factor/qfq/hfq 验证；对 W27 的 46 只已过期数据重抓核对；对 149 行 adjusted_close NULL 与 193 warning 建立修复/标记规则；从交易所/公司公告补分红拆分事件；从 SSE/SZSE/Tushare `etf_share_size`/`fund_share` 回填份额；首轮回填需对每个源分批次留原始对象与哈希 |

#### E. 指数及市场行情

| 项 | 设计 |
| --- | --- |
| 现有表 | `index_master`(10)、`index_daily`(50,603，至 2026-11-20，volume/amount 全 NULL，return_basis unknown)、`index_quality_checks`(10)、`index_ingest_runs`(10)、`index_publication_calendar`(0)、`tr_candidate_master`(12)、`tr_index_daily_raw`(55,942)、`tr_price_index_mapping`(12)、`benchmark_composite`(15)、`trade_calendar`(9,040)、`market_calendar_day`(9,130) |
| 现有字段 | `index_master`: index_code/name/family/publisher/data_source/inception_date/return_basis/data_status/layer_status/...；`index_daily`: index_code/trade_date/open/high/low/close/volume/amount/source/raw_basis/run_id/collected_at/row_fingerprint/quality_status/note；`tr_*` 已有证据/原始层/质量字段可复用 |
| 缺失字段 | 目标指数清单缺口：中证1000、中证A500、上证指数、创业板指、科创50、标普500、纳斯达克100、黄金基准、国债收益率（期限结构）、汇率、市场成交额、官方市场宽度；`index_daily` 需补 volume/amount（来源可得时）、`published_at/available_at/availability_level/source_id/revised_at/revision_no/row_hash`；`index_publication_calendar` 填充；`macro_series_daily` 表达收益率/汇率/黄金/成交额/宽度等非指数序列；指数/ETF 映射表（`fund_relation` 或指数映射字段） |
| 是否需要新增表 | **少量新增**：`macro_series_daily`（通用宏观/市场序列，P0 可先建表，P1 全量接入）；`market_breadth_daily` 可在规范库建表（替代市场库旧等权宽度，须官方口径/可审计），若 P0 暂不接入宏观可先只建设计不灌数据；指数本身复用 `index_master/index_daily`，TR 复用原有层并推进验证 |
| 与现有模块关联 | 后续市场状态/资产配置/基准对比读取 P0 指数 as-of 序列；现有 10 指数质量检查/运行表复用；旧 `market_breadth_daily` 在 market DB 保留为 legacy 研究口径，不作为严格 PIT 输入 |
| 数据更新频率 | 日频（交易日盘后）；宏观收益率/汇率/成交额每日；指数发布/日历事件驱动；官方指数发布日/修订需记录 |
| 历史补齐方式 | 优先接入指数发布机构/官方/Tushare/AKShare 可验证来源（具体源与授权在 P0 实施时单列验证）；现有 10 指数先补 volume/amount/return_basis 证据与 PIT 字段；TR 12 序列按现有审计规则继续验证后接入；宽度/P1 宏观不阻塞 P0 ETF 核心 |

#### F. 基金历史规模和份额

| 项 | 设计 |
| --- | --- |
| 现有表 | `fund_aum_history`（683 行/12 份额；report_date 平台观测日期，`point_in_time_usable=false` 675 行，`disclosed_at`/announcement_id 全空）；`etf_pool` 无份额历史；市场库快照有最新份额/规模字段（`fund_etf_spot_em` 来源的实时份额等，但不在正式库） |
| 现有字段 | `fund_aum_history`: aum_id, fund_id, share_class_id, report_date, aum_total, shares_total, aum_unit, source, ingested_at, announcement_id, announcement_url, evidence_level, disclosed_at, detail；缺规范的报告期末/公告日/PIT 字段，且现 12 份额样本不具代表性 |
| 缺失字段 | `fund_aum_history` 补 `period_end_date`（报告期末）、`date_semantics`、`announcement_date`、`published_at`、`available_at`、`availability_level`、`source_id`、`revision_no`、`row_hash`、`backfill_flag`；ETF 每日份额用新 `etf_share_daily`（代码/交易日/总份额/总规模/单位净值/收盘价/交易所/来源/PIT/修订）；场外申赎限额/最低申购复用 `fund_subscription_status` 扩展每日快照 |
| 是否需要新增表 | **是（1 张核心）**：`etf_share_daily`；其余复用 `fund_aum_history`/`fund_subscription_status`/`fund_holding_period_rules` |
| 与现有模块关联 | 后续选基流动性/规模过滤、风险/容量提示读取；旧 `fund_aum_history` 字段保持兼容并标注非 PIT 记录；市场库快照不再作为正式份额历史来源 |
| 数据更新频率 | ETF 份额/规模：每日（交易所清算后/次日早间，Tushare `etf_share_size` 约次日 8:30；以实测为准）；场外基金规模/份额：定期报告（季/半年/年）+ 公告；申赎状态/限额：每日快照（P0 开始持续积累） |
| 历史补齐方式 | ETF：Tushare `etf_share_size`/`fund_share`、交易所 SSE/SZSE 规模页面/接口（深交所日频接口≤6 个月/请求，可分段回填；起始范围待验证）；场外：从定期报告/基金公告（EID/巨潮）提取 `report_period + announced date`，替换平台观测日期语义；历史缺失标注 unknown，不伪造 |

#### G. 基金持仓和定期报告（P1 设计，P0 暂缓不阻塞）

| 项 | 设计 |
| --- | --- |
| 现有表 | 无基金底层持仓/行业/资产配置表（`portfolio*` 是用户账户持仓表，均 0 行；不是基金持仓） |
| 现有字段 | 无 |
| 缺失字段 | 全部：报告期、公告日/发布时间、基金/份额、前十大重仓（股票代码/名称/持仓市值/占净值比例/持股数）、行业分布、资产配置（股票/债券/现金等比例）、报告期末规模等；必须带 `report_period_end`、`announcement_date`/`published_at`、`available_at`、`source_id`、证据等级、修订号 |
| 是否需要新增表 | **是（P1）**：`fund_holding_disclosure`（报告级汇总/资产配置）、`fund_top_holding`（前十大/持仓明细，含 rank/security/weight/market_value）、可选行业分布表；**在 P0 只设计不实施**，避免扩大 P0 范围；不得把季度披露当每日实时数据 |
| 与现有模块关联 | 后续选基风格漂移/风险/集中度分析、ETF 成分穿透（与指数/PCF 结合）；`fund_aum_history` 的规模数据可与报告关联但不是同一粒度 |
| 数据更新频率 | 季报/半年报/年报公告后（低频、事件驱动）；ETF 每日 PCF 篮子属高频率但另属 D/I（P1 optional）；不伪装实时 |
| 历史补齐方式 | 从证监会 EID/巨潮/基金公司公告/定期报告 PDF/HTML/XBRL 解析；每条记录存 `report_period_end` 与 `announcement_date/published_at`；解析需人工抽样校验；P1 单独估算工作量，不纳入 P0 承诺 |

#### H. 数据发布时间和历史版本

| 项 | 设计 |
| --- | --- |
| 现有表 | 分散字段/表：`sync_runs`/`sync_details`、`adjustment_runs`、`index_ingest_runs`、`tr_ingest_runs`、`market_history_ingest_runs`、各表 `ingested_at/collected_at/fetched_at/source/source_updated_at/run_id`、`data_source_tests`、`index_publication_calendar`（0）、`raw` 证据文件仅 TR 层有 `tr_evidence_files` |
| 现有字段 | 各表有零散来源/抓取/批次字段，但无统一 `published_at/available_at/availability_level/availability_basis/revision_no/row_hash`，无通用原始对象表/修订日志，无统一批次 manifest |
| 缺失字段 | 通用 H 表所需全部字段（见 §6.3 设计）：来源登记、原始对象、批次、修订日志、可用规则；现有核心事实表补 PIT 列（见 §6.4） |
| 是否需要新增表 | **是（P0 核心通用 5 表）**：`data_source_registry`、`raw_ingest_object`、`data_version_batch`、`data_revision_log`、`data_availability_rule`；其余现有 run 表保留为来源特有运行日志并关联 `batch_id`（可在后续 ALTER 加 `batch_id`；不删除旧 run 表） |
| 与现有模块关联 | 新统一 P0 ingestion/repository 层写入；现有 `store.py`/`history_ingest.py` 的批量写入口未来替换/适配；回测/决策/简报增加 `batch_id/as_of_cutoff/availability_mode` 关联；质量报告引用 `raw_ingest_object`/`data_revision_log` |
| 数据更新频率 | 每次采集/解析/修订即时写入；每日批次清单在日任务结束生成；原始文件按源/日期归档 |
| 历史补齐方式 | 已存在正式库/市场库历史数据的 `ingested_at`/`source` 保持不变并标记 `backfill_flag=1`、`availability_level=C/D`（除非有官方证据升级并重新登记）；之后每周/每日抓取逐步积累 A 级；历史版本仅从本方案上线后的修订开始完整记录，之前的修订无法追溯须在报告中声明 |

#### I. 交易规则及费用

| 项 | 设计 |
| --- | --- |
| 现有表 | `fund_fee_rules`(1,200；extended columns 已有 effective_from/to、holding_days_min/max、rate_original/platform、platform_name、source_url、announcement_id、is_annual 等；W27 核实 effective_from 11、effective_to 0、C 级 1,077、149 份额)、`fund_holding_period_rules`(12)、`fund_subscription_status`(12)、`fund_open_closed_periods`(0)、`etf_pool`/ETF 无交易规则表 |
| 现有字段 | 费率规则字段较全但覆盖/有效期/证据严重不足；缺市场级交易规则（手数/最小价变/T+0/T+1/涨跌幅/印花税/经手费/过户费/停牌）、券商账户佣金/最低佣金配置、平台申购折扣配置、ETF 一级申赎参数、backtest 账本模型未接入 |
| 缺失字段 | `fund_fee_rules` 补 PIT/公告日/证据来源（部分已有）并补全目标份额；新建 `trade_rule_effective`（市场规则有效区间）、`account_fee_schedule`（账户/券商/平台费率与最低收费，用户确认）、可选 `etf_primary_redemption_rule`（一级市场最小申赎单位/现金替代/费用） |
| 是否需要新增表 | **是（P0 两张核心）**：`trade_rule_effective`、`account_fee_schedule`；`fund_fee_rules`/`fund_holding_period_rules`/`fund_subscription_status` 复用扩展；一级申赎规则如不进 P0 小资金二级交易可 P1/可选 |
| 与现有模块关联 | 新 `OnExchangeETFCostModel`/`OffExchangeIndexFundCostModel` 读取；正式回测引擎 `app/fund_backtest/fees.py/ledger.py/engine.py` 未来可复用；W26 `strategy.py` 固定 0.20% 后续替换为配置化成本模型；`fund_fee_rules` 补全前成本模型输出 `unknown/blocked` 而非默认值 |
| 数据更新频率 | 市场规则：监管/交易所公告事件驱动（按生效日）；基金费率/持有期：招募说明书/公告变更事件驱动；账户费率：产品负责人/用户确认时更新并带生效日；每日申赎限额/状态：每日快照 |
| 历史补齐方式 | 官方市场规则从 SSE/SZSE/ChinaClear/CSRC/税法原文建立历史生效版本（至少覆盖回测区间内可知规则，无法确认的历史规则标 unknown）；场外基金从招募说明书/公告（EID/巨潮）解析 A/C 认购/申购/赎回/销售服务/管理/托管费率并双人/抽样核验；用户实际券商佣金/最低收费/平台折扣不由系统猜测，由用户提供交割单/协议后录入 `account_fee_schedule` |

#### J. 数据质量与异常记录

| 项 | 设计 |
| --- | --- |
| 现有表 | `fund_data_quality`(34)、`index_quality_checks`(10)、`tr_candidate_quality`(12)、`etf_daily_prices.quality_status/notes`、`data_source_tests`(18)、`sync_runs/details` 等 |
| 现有字段 | `fund_data_quality`: quality_id, table_name, record_key, check_name, status, detail, severity(info/warning/error), checked_at, UNIQUE(table_name,record_key,check_name)；`index_quality_checks` 丰富但只针对指数；`tr_candidate_quality` 针对 TR |
| 缺失字段 | 统一规则 ID/版本、域名、严重级别/门禁标记、检测/解决时间、证据链接、豁免原因；运行级质量摘要与批次关联；跨源对账/修订/PIT 异常规则结果 |
| 是否需要新增表 | 复用 `fund_data_quality` 作为规范问题/结果表（增加列）；新增轻量 `data_quality_run`（运行级摘要，1 张；或复用 `data_version_batch` 的质量摘要字段；建议明确新增 `data_quality_run` 以保留历史质量运行）；域专用 `index_quality_checks`/`tr_candidate_quality` 保留并关联 rule_id/run_id（不重复造所有表） |
| 与现有模块关联 | 新质量引擎在每次 ingestion/batch 后运行；阻断/告警接入后续决策/API/看板；现有 `scripts/data_quality_report.py` 逻辑可参考/扩展（W29+ 才改代码）；`fund_data_quality` 现有 34 行保留，W27 已知问题转为回归规则 |
| 数据更新频率 | 每次采集/修订/批次运行后；每日质量报告；月度/发布前全量覆盖与对账；关键阻断规则实时/批次结束即出 |
| 历史补齐方式 | 对现有 P0 目标库运行一轮全量质量审计生成基线问题清单（不修复数据）；W27 已确认的 000015 分红冲突、非交易日宽度、144 只异常跳变、149 行 adjusted_close 缺失、W26 终止基金缺失等全部录入问题/回归用例；历史已无法追溯的修订标记 `unknown` 并在报告披露 |

### 6.3 新增表 DDL 设计（仅设计，不执行）

> 以下为 SQLite 风格蓝图；实施时按 `migrations/*.sql` + 启动时幂等迁移；所有外键/约束/索引可按实施评审调整。所有新表均有 `created_at`/`updated_at` 或 `ingested_at`；时间戳示例略去重复说明。`data_source_registry` 的主键 `source_id TEXT` 采用稳定 slug（如 `tushare_pro`、`baostock`、`sse_pcf`、`csrc_eid`）。

```sql
-- 1) 通用来源登记（H）
CREATE TABLE IF NOT EXISTS data_source_registry (
    source_id TEXT PRIMARY KEY,
    source_name TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK (source_type IN ('official_exchange','official_regulator','official_fund_company','vendor_api','open_source','commercial_terminal','user_input')),
    base_url TEXT,
    terms_url TEXT,
    license_notes TEXT,
    default_evidence_level TEXT NOT NULL CHECK (default_evidence_level IN ('A','B','C','D')),
    enabled INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0,1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- 2) 原始对象不可变存档（H）
CREATE TABLE IF NOT EXISTS raw_ingest_object (
    raw_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT NOT NULL REFERENCES data_source_registry(source_id),
    interface_name TEXT NOT NULL,
    request_params_json TEXT,
    source_url TEXT,
    http_status INTEGER,
    fetched_at TEXT NOT NULL,              -- 实际抓取完成时间
    valid_date TEXT,                       -- 对应业务日期（若能解析）
    published_at TEXT,                     -- 来源公开时间（可得时）
    content_type TEXT,
    bytes INTEGER,
    sha256 TEXT NOT NULL,
    storage_path TEXT NOT NULL,            -- 相对 data/raw 的路径
    parser_version TEXT,
    parse_status TEXT NOT NULL DEFAULT 'pending'
        CHECK (parse_status IN ('pending','ok','partial','failed')),
    error_message TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_raw_source_fetched ON raw_ingest_object(source_id, fetched_at);
CREATE INDEX IF NOT EXISTS idx_raw_sha ON raw_ingest_object(sha256);
CREATE UNIQUE INDEX IF NOT EXISTS uq_raw_source_sha ON raw_ingest_object(source_id, interface_name, sha256);

-- 3) 批次/版本清单（H；每日或每次回填一个批次）
CREATE TABLE IF NOT EXISTS data_version_batch (
    batch_id TEXT PRIMARY KEY,             -- 如 20261231_etf_daily_01
    data_domain TEXT NOT NULL,             -- etf_daily/nav/lifecycle/index/fees...
    run_mode TEXT NOT NULL CHECK (run_mode IN ('full','incremental','backfill','correction')),
    as_of_cutoff TEXT,                     -- 本批次业务截止时间（ISO+08:00）
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL CHECK (status IN ('running','success','partial','failed')),
    rows_in INTEGER NOT NULL DEFAULT 0,
    rows_out INTEGER NOT NULL DEFAULT 0,
    dataset_hash TEXT,                     -- 按表+主键排序聚合 row_hash
    parent_batch_id TEXT REFERENCES data_version_batch(batch_id),
    notes TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_batch_domain_time ON data_version_batch(data_domain, started_at);

-- 4) 修订日志（H；append-only 旧版本归档；不删除）
CREATE TABLE IF NOT EXISTS data_revision_log (
    revision_id INTEGER PRIMARY KEY AUTOINCREMENT,
    table_name TEXT NOT NULL,
    row_key_json TEXT NOT NULL,            -- 规范化业务键（JSON，如 {"code":"510300","trade_date":"2024-01-02"}）
    revision_no INTEGER NOT NULL,          -- 被归档的旧版本序号
    valid_time TEXT,
    published_at TEXT,
    available_at TEXT NOT NULL,
    availability_level TEXT NOT NULL CHECK (availability_level IN ('A','B','C','D')),
    old_hash TEXT NOT NULL,
    new_hash TEXT NOT NULL,
    changed_fields_json TEXT,
    old_values_json TEXT NOT NULL,
    new_values_json TEXT,
    batch_id TEXT REFERENCES data_version_batch(batch_id),
    source_id TEXT REFERENCES data_source_registry(source_id),
    reason TEXT,                           -- source_correction / reingest / manual_reconcile ...
    revised_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_rev_key ON data_revision_log(table_name, row_key_json, revision_no);
CREATE INDEX IF NOT EXISTS idx_rev_avail ON data_revision_log(table_name, available_at);
CREATE UNIQUE INDEX IF NOT EXISTS uq_rev_key_rev ON data_revision_log(table_name, row_key_json, revision_no);

-- 5) 可用时间规则表（H；规则由产品负责人确认并带证据）
CREATE TABLE IF NOT EXISTS data_availability_rule (
    rule_id TEXT PRIMARY KEY,
    asset_type TEXT NOT NULL,              -- etf/index/nav/announcement/fee/calendar...
    venue TEXT,                            -- SH/SZ/OTC/ALL
    field_group TEXT,                      -- price/nav/pcf/share/report...
    rule_expression TEXT NOT NULL,         -- 例如 'T+0 08:30 后' 或 'T+1 09:30 后'
    lag_days INTEGER,
    local_cutoff_time TEXT,                -- HH:MM+08:00
    confidence_level TEXT NOT NULL CHECK (confidence_level IN ('A','B','C')),
    evidence_url TEXT,
    evidence_note TEXT,
    effective_from TEXT NOT NULL,
    effective_to TEXT,
    approved_by TEXT,
    approved_at TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_rule_asset ON data_availability_rule(asset_type, venue, field_group, effective_from);

-- 6) 生命周期规范事件表（B；替代旧的受限 fund_lifecycle_events 写入，旧表保留只读）
CREATE TABLE IF NOT EXISTS fund_lifecycle_event (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    fund_id INTEGER REFERENCES fund_master(fund_id),
    share_class_id INTEGER REFERENCES fund_share_classes(share_class_id),
    subject_codes TEXT NOT NULL,           -- 逗号分隔相关代码，兼容多份额
    event_type TEXT NOT NULL CHECK (event_type IN (
        'established','listed','listed_suspended','listing_resumed','delisted',
        'contract_terminated','liquidation_started','liquidation_completed',
        'merged','converted','renamed','code_changed',
        'purchase_suspended','purchase_resumed','purchase_limited',
        'redeem_suspended','redeem_resumed','share_class_changed','other')),
    effective_date TEXT,                   -- 业务生效日；未知 NULL
    effective_date_basis TEXT,             -- announcement / exchange_notice / contract / unknown
    effective_to TEXT,                     -- 区间型事件结束日（如停牌恢复）
    announcement_date TEXT,
    published_at TEXT,
    available_at TEXT,
    availability_level TEXT NOT NULL DEFAULT 'D' CHECK (availability_level IN ('A','B','C','D')),
    availability_basis TEXT,
    source_id TEXT REFERENCES data_source_registry(source_id),
    announcement_id TEXT,
    announcement_title TEXT,
    announcement_url TEXT,
    evidence_level TEXT NOT NULL DEFAULT 'unverified',
    confidence TEXT NOT NULL DEFAULT 'unknown',  -- high/medium/low/unknown
    product_structure TEXT,
    successor_fund_id INTEGER REFERENCES fund_master(fund_id),
    successor_code TEXT,
    detail_json TEXT,
    event_fingerprint TEXT NOT NULL,
    batch_id TEXT REFERENCES data_version_batch(batch_id),
    ingested_at TEXT NOT NULL,
    revision_no INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    UNIQUE(event_fingerprint)
);
CREATE INDEX IF NOT EXISTS idx_life_codes_date ON fund_lifecycle_event(subject_codes, effective_date);
CREATE INDEX IF NOT EXISTS idx_life_type_date ON fund_lifecycle_event(event_type, effective_date);
CREATE INDEX IF NOT EXISTS idx_life_fund ON fund_lifecycle_event(fund_id);
CREATE INDEX IF NOT EXISTS idx_life_successor ON fund_lifecycle_event(successor_code);

-- 7) 状态区间表（B；按 subject+dimension 的服务端派生/维护）
CREATE TABLE IF NOT EXISTS fund_state_interval (
    interval_id INTEGER PRIMARY KEY AUTOINCREMENT,
    subject_type TEXT NOT NULL CHECK (subject_type IN ('fund','share_class','etf')),
    subject_code TEXT NOT NULL,
    fund_id INTEGER REFERENCES fund_master(fund_id),
    dimension TEXT NOT NULL CHECK (dimension IN ('lifecycle','listing','purchase','redeem')),
    state TEXT NOT NULL,
    effective_from TEXT NOT NULL,
    effective_to TEXT,                     -- NULL 表示截至当前/未结束
    published_at TEXT,
    available_at TEXT NOT NULL,
    availability_level TEXT NOT NULL CHECK (availability_level IN ('A','B','C','D')),
    source_event_id INTEGER REFERENCES fund_lifecycle_event(event_id),
    source_id TEXT REFERENCES data_source_registry(source_id),
    confidence TEXT NOT NULL DEFAULT 'unknown',
    batch_id TEXT REFERENCES data_version_batch(batch_id),
    revision_no INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_state_asof ON fund_state_interval(subject_code, dimension, effective_from, effective_to);
CREATE INDEX IF NOT EXISTS idx_state_avail ON fund_state_interval(subject_code, dimension, available_at);
CREATE INDEX IF NOT EXISTS idx_state_event ON fund_state_interval(source_event_id);

-- 8) 基金关系表（B；合并/转型/代码变更/联接映射）
CREATE TABLE IF NOT EXISTS fund_relation (
    relation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    relation_type TEXT NOT NULL CHECK (relation_type IN (
        'merged_into','converted_to','code_changed','feeder_master',
        'share_class_conversion','renamed_from_to','other')),
    from_fund_id INTEGER REFERENCES fund_master(fund_id),
    from_code TEXT NOT NULL,
    to_fund_id INTEGER REFERENCES fund_master(fund_id),
    to_code TEXT,
    effective_date TEXT,
    published_at TEXT,
    available_at TEXT,
    availability_level TEXT NOT NULL DEFAULT 'D' CHECK (availability_level IN ('A','B','C','D')),
    source_id TEXT REFERENCES data_source_registry(source_id),
    announcement_id TEXT,
    announcement_url TEXT,
    evidence_level TEXT NOT NULL DEFAULT 'unverified',
    detail_json TEXT,
    relation_fingerprint TEXT NOT NULL,
    batch_id TEXT REFERENCES data_version_batch(batch_id),
    created_at TEXT NOT NULL,
    UNIQUE(relation_fingerprint)
);
CREATE INDEX IF NOT EXISTS idx_rel_from ON fund_relation(from_code, effective_date);
CREATE INDEX IF NOT EXISTS idx_rel_to ON fund_relation(to_code, effective_date);

-- 9) 身份历史表（B；更名/代码/份额类别）
CREATE TABLE IF NOT EXISTS fund_identity_history (
    identity_id INTEGER PRIMARY KEY AUTOINCREMENT,
    subject_type TEXT NOT NULL,
    subject_code TEXT NOT NULL,
    identity_type TEXT NOT NULL CHECK (identity_type IN ('name','code','share_class_code','exchange_short_name')),
    old_value TEXT,
    new_value TEXT NOT NULL,
    effective_from TEXT,
    effective_to TEXT,
    published_at TEXT,
    available_at TEXT NOT NULL,
    availability_level TEXT NOT NULL CHECK (availability_level IN ('A','B','C','D')),
    source_id TEXT REFERENCES data_source_registry(source_id),
    announcement_id TEXT,
    announcement_url TEXT,
    evidence_level TEXT NOT NULL DEFAULT 'unverified',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_identity_subject ON fund_identity_history(subject_code, identity_type, effective_from);

-- 10) 历史查询/unknown 降级辅助：证券代码别名（可从 identity 派生视图；若需高效 old code 查询可加物化视图/表）
--    （可选：fund_code_alias_mv，不强制新增基表）

-- 11) ETF 每日份额/规模（F/D）
CREATE TABLE IF NOT EXISTS etf_share_daily (
    code TEXT NOT NULL REFERENCES etf_pool(code),
    trade_date TEXT NOT NULL,
    exchange TEXT,
    total_share REAL,                      -- 单位：份（统一换算，保留原始单位字段）
    total_share_unit TEXT DEFAULT 'share',
    total_size REAL,                       -- 元（统一换算）
    nav REAL,
    close REAL,
    source_id TEXT REFERENCES data_source_registry(source_id),
    published_at TEXT,
    available_at TEXT NOT NULL,
    availability_level TEXT NOT NULL CHECK (availability_level IN ('A','B','C','D')),
    ingested_at TEXT NOT NULL,
    revised_at TEXT,
    revision_no INTEGER NOT NULL DEFAULT 1,
    row_hash TEXT NOT NULL,
    batch_id TEXT REFERENCES data_version_batch(batch_id),
    backfill_flag INTEGER NOT NULL DEFAULT 0,
    quality_status TEXT NOT NULL DEFAULT 'valid',
    PRIMARY KEY (code, trade_date)
);
CREATE INDEX IF NOT EXISTS idx_etf_share_date ON etf_share_daily(trade_date);
CREATE INDEX IF NOT EXISTS idx_etf_share_avail ON etf_share_daily(code, available_at);

-- 12) 市场级交易规则（I；官方规则、带生效区间）
CREATE TABLE IF NOT EXISTS trade_rule_effective (
    rule_id INTEGER PRIMARY KEY AUTOINCREMENT,
    venue TEXT NOT NULL CHECK (venue IN ('SSE','SZSE','OTC','ALL')),
    product_category TEXT NOT NULL,        -- stock_etf/bond_etf/gold_etf/cross_border_etf/money_etf/otc_index...
    rule_name TEXT NOT NULL,               -- lot_size/price_tick/price_limit_pct/t_plus/stamp_tax/exchange_fee/transfer_fee/min_redemption_unit/...
    rule_value TEXT NOT NULL,
    value_type TEXT NOT NULL,              -- int/decimal/percent/bool/text
    currency TEXT,
    effective_from TEXT NOT NULL,
    effective_to TEXT,
    source_id TEXT REFERENCES data_source_registry(source_id),
    source_url TEXT,
    evidence_level TEXT NOT NULL DEFAULT 'unverified',
    notes TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(venue, product_category, rule_name, effective_from)
);
CREATE INDEX IF NOT EXISTS idx_trade_rule_lookup ON trade_rule_effective(venue, product_category, rule_name, effective_from, effective_to);

-- 13) 用户/券商/平台账户费率配置（I；参数需用户确认，带生效日与证据）
CREATE TABLE IF NOT EXISTS account_fee_schedule (
    schedule_id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_label TEXT NOT NULL,           -- 用户自定义账户/平台标识（非真实账号/密钥）
    venue TEXT NOT NULL CHECK (venue IN ('SSE','SZSE','OTC','ALL')),
    platform_name TEXT,
    fee_type TEXT NOT NULL CHECK (fee_type IN (
        'commission','min_commission','exchange_fee','regulatory_fee','transfer_fee','stamp_tax',
        'subscription','redemption','sales_service','management','custody','other')),
    rate REAL,                             -- 小数；未知 NULL，不允许编造
    min_fee REAL,
    max_fee REAL,
    lower_bound REAL,
    upper_bound REAL,
    holding_days_min INTEGER,
    holding_days_max INTEGER,
    includes_statutory_fee INTEGER NOT NULL DEFAULT 0 CHECK (includes_statutory_fee IN (0,1)),
    effective_from TEXT NOT NULL,
    effective_to TEXT,
    source_type TEXT NOT NULL CHECK (source_type IN ('user_contract','user_statement','official_public','platform_public','unverified')),
    source_url TEXT,
    evidence_ref TEXT,                     -- 交割单/协议截图路径/人工确认记录
    confirmed_by TEXT,
    confirmed_at TEXT,
    notes TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(account_label, venue, platform_name, fee_type, effective_from)
);
CREATE INDEX IF NOT EXISTS idx_account_fee_lookup ON account_fee_schedule(account_label, venue, fee_type, effective_from, effective_to);

-- 14) 数据质量问题记录（J；复用既有 fund_data_quality 表并补列；以下为 ALTER 设计而非新表）

-- 15) 质量运行汇总（J；轻量新表）
CREATE TABLE IF NOT EXISTS data_quality_run (
    quality_run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id TEXT REFERENCES data_version_batch(batch_id),
    scope TEXT NOT NULL,                   -- domain/table/global
    rule_set_version TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    total_checks INTEGER NOT NULL DEFAULT 0,
    failed_checks INTEGER NOT NULL DEFAULT 0,
    blocking_failed INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL CHECK (status IN ('running','passed','passed_with_warnings','failed')),
    summary_json TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_quality_run_batch ON data_quality_run(batch_id, started_at);

-- 16) P1/可选（P0 建表设计但不强制灌数）：
-- macro_series_daily(series_id, obs_date, value, unit, frequency, source_id, published_at, available_at,
--   availability_level, ingested_at, revised_at, revision_no, row_hash, batch_id,
--   PRIMARY KEY(series_id, obs_date))
-- fund_holding_disclosure(fund_id/share_class_id, report_period_end, announcement_date, published_at,
--   available_at, availability_level, source_id, asset_weights_json, ...)
-- fund_top_holding(fund_id/share_class_id, report_period_end, rank, security_code, security_name,
--   weight, shares, market_value, announcement_date, published_at, available_at, ...)
-- etf_pcf_snapshot(code, trade_date, version, raw_object_id, announcement_date, published_at,
--   available_at, minimum_creation_unit, cash_difference, basket_json, ...)
```

### 6.4 现有表最小 ALTER 设计（只加列，不改主键/不重建大表）

| 表 | 需补列（建议） | 说明/索引 |
| --- | --- | --- |
| `fund_master` | `source_id`, `published_at`, `available_at`, `availability_level`, `availability_basis`, `revised_at`, `revision_no`, `row_hash`, `backfill_flag`；`master_fund_id` 如需母基金可用关系表替代；`updated_at` 可复用/新增 | PK/现有查询兼容；`fund_master` 现有 `data_version` 保留 |
| `fund_share_classes` | `venue`（SH/SZ/OTC）, `is_etf`, `tracking_index_code`, `source_id`, `published_at`, `available_at`, `availability_level`, `availability_basis`, `revised_at`, `revision_no`, `row_hash`, `backfill_flag` | `fund_share_classes.terminated_date/listed_date` 复用；ETF 与场外同表 |
| `fund_nav_daily` | `source_id`, `published_at`, `available_at`, `availability_level`, `availability_basis`, `revised_at`, `revision_no`, `row_hash`, `backfill_flag` | 保留 PK；加索引 `(share_class_id, available_at)`、`(nav_date)` 已有；旧行先标 `availability_level='C'/'D'` 且 `backfill_flag=1` |
| `fund_dividends` | `announcement_date`, `announcement_id`, `announcement_url`, `source_id`, `published_at`, `available_at`, `availability_level`, `availability_basis`, `revised_at`, `revision_no`, `row_hash`, `backfill_flag` | 现有 UNIQUE(share_class_id,ex_date,source) 保留；冲突样例进入质量阻塞，不静默改 |
| `fund_aum_history` | `period_end_date`, `date_semantics`, `announcement_date`, `published_at`, `available_at`, `availability_level`, `availability_basis`, `source_id`, `revised_at`, `revision_no`, `row_hash`, `backfill_flag` | 旧 683 行标注 `date_semantics='platform_observation_date'`, `availability_level='D'`（或 C 仅研究），不用于 PIT |
| `fund_subscription_status` | `source_id`, `published_at`, `available_at`, `availability_level`, `availability_basis`, `revised_at`, `revision_no`, `row_hash`, `backfill_flag` | 现有 12 行保留；P0 起每日快照留存全目标份额；PK/UNIQUE 保留 |
| `fund_fee_rules` | `source_id`, `published_at`, `available_at`, `availability_level`, `availability_basis`, `revision_no`, `row_hash`, `backfill_flag` | 已有 effective_from/to、source_url、announcement_id；补全目标份额、有效期与证据；旧 1,077 条 C 级不得直接用于严格回测 |
| `fund_holding_period_rules` | `published_at`, `available_at`, `availability_level`, `availability_basis`, `source_id`, `revision_no`, `row_hash`, `backfill_flag` | 复用现有条款证据字段 |
| `fund_open_closed_periods` | 同上 PIT 字段（表当前 0 行） | 后续封闭期/开放期规则使用 |
| `etf_pool` | `share_class_id`, `exchange`, `delist_date`, `currency`, PIT 字段（`source_id/published_at/available_at/availability_level/availability_basis/revision_no/row_hash/backfill_flag`） | 扩展行至全量 ETF（含退市）；`last_trade_date` 明确为“最后交易日（含退市）”由数据/公告计算，不再写数据截止日；`status` 保留扩展枚举 |
| `etf_daily_prices` | `prev_close`, `pct_chg`, `turnover_rate`, `tradestatus`, `adj_factor`, `source_id`, `published_at`, `available_at`, `availability_level`, `availability_basis`, `revised_at`, `revision_no`, `row_hash`, `backfill_flag` | 保留 PK 与 `adjusted_close` 缓存；`adj_factor` 权威、来源版本化；增加 `(trade_date)` 索引（可选）；原始 OHLC 保持不可变 |
| `etf_adjustment_snapshots` | `source_id`, `published_at`, `available_at`, `availability_level` | 保留现有快照结构 |
| `etf_indicator_daily` | `batch_id`/`as_of`/`availability_mode`（可选）；派生表不参与 PIT 权威 | 后续指标从 P0 事实按 as-of 重算，旧表保留历史版本 |
| `corporate_actions` / `corporate_action_versions` | PIT 字段 `source_id/published_at/available_at/availability_level/revision_no/row_hash` | 已有 announcement_date/url/evidence/fingerprint/version_no 复用；ETF 分红/拆分权威事件 |
| `index_master` | `source_id`, `published_at`, `available_at`, `availability_level`, `revision_no`, `row_hash`；补目标指数与 mapping | 保留现有结构 |
| `index_daily` | `source_id`, `published_at`, `available_at`, `availability_level`, `availability_basis`, `revised_at`, `revision_no`, `row_hash`, `backfill_flag` | 保留 PK；补 volume/amount（有源时） |
| `index_publication_calendar` | 建数据（当前 0 行）+ 可作规则依据 | 现有表结构已存在，填官方发布/生效日期 |
| `fund_data_quality` | `domain`, `rule_id`, `rule_version`, `evidence_ref`, `detected_at`, `resolved_at`, `waiver_reason`, `blocking` | 既有 UNIQUE 扩展需评估（SQLite 不能直接改 UNIQUE；可新增唯一索引/以 quality_id 主键 + 新 UNIQUE 表或应用去重，实施时评审）；现有 34 行保留 |
| `backtest_runs`/`strategy_runs`/`agent_briefs`（可选） | `data_version_batch_id`, `as_of_cutoff`, `availability_mode` | 使回测/决策可溯源；旧记录填 legacy/unknown |

### 6.5 表间关系（文本 ER 摘要）

```text
data_source_registry (1) ───< raw_ingest_object
data_source_registry (1) ───< data_version_batch / data_revision_log / fund_lifecycle_event / ...

raw_ingest_object (1) ───< 解析/修订结果 (fact rows)         [raw_object_id/raw_sha256 链接可追溯]
data_version_batch (1) ───< 事实表 rows.batch_id
data_version_batch (1) ───< data_revision_log / data_quality_run / 回测/决策批次

fund_master (1) ───< fund_share_classes (N)
fund_master (N) ───< fund_lifecycle_event (N) / fund_state_interval (N)
fund_master (N) ───< fund_relation.from_fund_id / to_fund_id
fund_share_classes (1) ───< fund_nav_daily / fund_dividends / fund_fee_rules / fund_holding_period_rules / fund_subscription_status / fund_aum_history
fund_share_classes (0..1) ── fund_master (1) ;  etf_pool.share_class_id → fund_share_classes
etf_pool (1) ───< etf_daily_prices / etf_share_daily / etf_adjustment_snapshots / corporate_actions
index_master (1) ───< index_daily ;  tr_candidate_master (1) ───< tr_index_daily_raw
fund_relation (ETF↔指数/联接)  ;  fund_identity_history (旧代码/名称别名)
trade_rule_effective / account_fee_schedule / fund_fee_rules  ← 成本模型读取
fund_data_quality / data_quality_run ← 质量门禁
```

---

## 七、交易成本模型

> **原则**：本报告不发明统一费率。所有费率/参数必须有可靠来源，或标记“待用户确认/待中国结算最新收费表确认”；无法确认的参数在模型中为 `NULL`，成本模拟输出 `unknown/blocked` 与告警，不得用默认值静默填充。模型参数全部按 `effective_from/effective_to` 与证据版本化（表见 §6.3 `trade_rule_effective`、`account_fee_schedule`、`fund_fee_rules`）。

### 7.1 成本项目、规则来源与当前核实状态

| 成本/规则项 | 场内 ETF（二级市场） | 场外指数基金（含 ETF 联接/LOF 场外份额） | 当前核实状态/来源 |
| --- | --- | --- | --- |
| 券商佣金率 | 按账户协议，双向；监管公开资料显示上限不超过成交金额 0.3%（行业惯例，具体以合同为准）；实际费率由用户券商确认 | 不适用（场外无券商佣金） | **待用户确认**：以开户券商协议/交割单录入 `account_fee_schedule`；不得用行业平均代替 |
| 最低佣金 | 多数券商单笔不足 5 元按 5 元收取（行业惯例，部分账户可能不同/免五）；**不是所有账户统一法定** | 不适用 | **待用户确认**：模型字段 `min_fee`；无确认值则无法计算含最低佣金成本 |
| 交易所经手费 | 上交所/深交所：ETF/LOF/封闭式基金竞价交易按成交金额 **0.004% 双向**；大宗交易按 50%（**0.002%**）双向；货币 ETF、债券 ETF 暂免（交易所收费指引/通知摘要；2021-07-19 深交所由 0.00487% 下调至 0.004%，上证摘要显示 2026 修订版仍为基金 0.004%） | 不适用 | **官方页/检索摘要**：上交所交易收费栏目、深交所通知；实施前须下载并归档现行官方文本/生效日期至 `trade_rule_effective`；以最新公告为准 |
| 印花税 | **0（ETF/基金不属于《中华人民共和国印花税法》第三条证券交易“股票和存托凭证”范围）**；仅对出让方征股票/存托凭证税，不适用于基金 | 不适用 | **官方法律**：《印花税法》2022-07-01 施行，第三条；模型字段 `stamp_tax_rate=0`，记录法律依据 |
| 过户费/登记结算费 | 公开资料存在差异：部分第三方称 ETF 二级市场不收股票性质过户费；另有资料称沪市 ETF 按成交额 0.001% 双向、深市不收/结算另有规定。**本报告不裁定，必须核实中国结算最新《证券登记结算业务收费及代收税费一览表》官方 PDF** | 场外按基金注册登记规则/基金管理人承担，不向投资者单列通常；需核实 | **待中国结算官方最新一览表确认**：模型分 venue 字段 `transfer_fee_rate` 和 `settlement_fee_rate`，未确认置 NULL；禁止用第三方摘要硬编码 |
| 证管费/其他规费 | 公开资料常称已含在券商佣金中或由券商代收；具体计费口径/是否另计需官方/券商确认 | 不适用 | **待确认**：`commission_includes_statutory_fee` 标志，避免重复计费 |
| 资金可用/提现交收 | 股票类 ETF 二级市场 T+1（当日买入次一交易日可卖）；跨境/债券/黄金/货币 ETF T+0 回转（交易所业务规则摘要）；卖出资金当日可用于买证券、一般 T+1 可提现（以交易所/中国结算规则为准） | 场外申购/赎回按基金合同：确认、份额到账、赎回款到账天数各基金不同；QDII 更长 | 按产品类别写入 `trade_rule_effective`；无法确认的参数保留 unknown；模型区分可再投资现金与可提现资金 |
| 申报数量/最小变动/涨跌幅 | 竞价买入 **100 份及其整数倍**（不足 100 份的零碎份额可一次性卖出）；申报价格最小变动 **0.001 元**；价格涨跌幅一般 10%，科创板/创业板相关 ETF 20%（以交易所规则/基金合同为准） | 场外按金额申购，最低申购金额/追加金额以招募说明书与平台为准（样本见 10 元，不能当全市场统一） | 官方交易所业务规则摘要；写入 `trade_rule_effective` 按产品类别；模型验证/警告，不将违规交易静默执行 |
| 停牌/暂停交易 | 以每日 `tradestatus`/交易所停牌公告为准；停牌无法成交 | 暂停申购/赎回按状态；持有期锁定按规则 | 状态表/行情 `tradestatus`；成本模型遇不可交易返回 `not_executable` |
| 买卖价差 | 无免费历史逐日盘口价差；可用 L1/L2 或商业源取得真实历史；免费源只有日线时需按声明的情景模型估计（例如 `half_spread_bps` 可配置，非捏造固定值） | 场外按净值交易，无买卖价差，但有申赎费/销售服务费 | **待数据/待确认**：P0 先支持“情景参数 + 参数来源”，不得把估计值当实测；Tushare/交易所付费/Level-2 可作升级 |
| 冲击成本 | 小额 1万～5万元对主流 ETF 冲击通常小，但需按单笔金额/日均成交额（ADV）/波动建模（订单簿或平方根模型等，参数待校验）；模型须检查金额占 ADV 比例并给不可执行/拆分提示 | 大额申赎对份额有影响但小资金主要受限额/暂停约束 | **模型框架先设计，参数待历史/盘口数据验证**；P0 不伪称精确；可输出保守情景区间 |
| 管理费/托管费 | 每日从基金资产净值计提、已反映在净值中；不等于交易费用，但需在成本/持有分析中披露年费率 | 同上；C 类另收销售服务费（年费，已反映在净值中/份额净值每日计提） | 从基金合同/招募说明书/基金公司公告取 `fund_fee_rules`/`fund_master/share_classes`；当前正式库仅样本且不完整，需 P0 补齐证据 |
| 场外申购费及平台折扣 | 不适用 | 招募说明书公布申购费率（分金额档）；实际平台（支付宝/天天/银行/券商等）申购费折扣因平台/活动/份额不同；**系统不得假定 0.1 折或某固定费率** | 从 `fund_fee_rules`（rate_original / rate_platform / platform_name / source_url）与用户确认的平台账户费率读取；缺参数输出 `unknown` 并提示确认 |
| 场外赎回费/持有期 | 不适用 | 按招募说明书持有天数阶梯（不同份额 A/C 不同）；**持有期少于 7 日的非货币/非 ETF 基金，赎回费不低于 1.5% 并全额计入基金财产**（证监会《流动性风险管理规定》第二十三条，2017-10-01施行）；持有期规则/封闭期按 `fund_holding_period_rules` | 法规+基金公告；模型按持有天数/先进先出或合同约定计算，不能用统一 0.5% 等假设 |
| 场外确认/赎回到账/限额 | 不适用 | 申购确认/份额查询、赎回到账天数依基金合同与类型（QDII 通常更久）；单日限额/暂停以每日快照为准；15:00 前后归属交易日以基金合同/平台规则 | 从基金合同/招募说明书 + 每日 `fund_subscription_status` 取；未确认天数标 unknown，模拟时阻止不真实假设或显式情景 |
| 最低申购/追加/份额/手数 | 100 份整数倍；卖出零碎可一次性卖出 | 以基金合同/招募说明书/平台为准（不得把样本 10 元当统一）；当前库 `fund_share_classes.min_purchase` 0/149 非空 | P0 从合同/公告/平台录入 `trade_rule_effective`/`account_fee_schedule`，未确认不模拟 |
| 一级市场 ETF 申赎 | 最小申赎单位通常 50 万/100 万/200 万份等（按招募说明书/PCF），组合证券过户费/现金替代/现金差额；1万～5万个人二级市场一般不可参与 | 不适用 | 文档/交易所规则摘要；作为独立 `primary_redemption` 成本模型标记，不混入 1万～5万二级交易模型；PCF 数据可选 P1 |
| 跟踪误差/折溢价影响 | 场内成交价 vs IOPV 的折溢价影响实际成交成本/收益；历史 IOPV 数据待取（Tushare `fund_adj.discount_rate`/PCF/Level-2） | 场外按净值申赎，无盘中折溢价但申赎确认价格时点不同 | 模型字段 `premium_discount_bps`；P0 可用收盘价/单位净值计算近似收盘折溢价（明确标识非盘中 IOPV），精确 IOPV 需商业/L2 或 PCF 实时数据 |

### 7.2 场内 ETF 成本模型（`OnExchangeETFCostModel`）

**输入**：`account_label`, `venue`（SSE/SZSE）, `code`/`product_category`, `trade_date` + `as_of_cutoff`, `side`（buy/sell）, `quantity`（份，买入必须 100 整数倍；卖出允许一次性卖出不足 100 份的零碎持仓）, `reference_price`（收盘价或执行价；回测用当日可成交价规则另行定义）, `adv_amount`（日均成交额）、`volatility`（可选）、`liquidity/scenario`。

**费率解析顺序**：
1. 官方市场规则：`trade_rule_effective` 按 `venue + product_category + rule_name + trade_date` 查询（`lot_size`、`price_tick`、`price_limit`、`t_plus`、`stamp_tax`、`exchange_fee`、`transfer_fee` 等）；若规则缺失/过期 → 标记 `rule_unknown`；
2. 账户费率：`account_fee_schedule` 按 `account_label + venue + fee_type + trade_date`（`commission`、`min_fee`、`includes_statutory_fee` 等）；缺失 → 标记 `fee_unknown`；
3. 参数不完整时**不自动补默认值时**，可输出带 `unknown_components` 的敏感性范围（需用户显式选择参数），并阻止“真实成本结论”。

**计算逻辑（设计伪代码，非本轮可运行代码）**：

```text
notional = quantity * exec_price
if side == buy and quantity % lot_size != 0: reject/infeasible("lot_size")
commission = 0 if commission_rate is NULL else max(commission_rate * notional, min_fee or 0)
statutory = 0
if not commission_includes_statutory_fee:
    exchange_fee = notional * exchange_fee_rate(effective_rule)   # 0.004% bilateral; money/bond ETF exempt if category rule says 0
    regulatory_fee = ... (if separately verified; else unknown)
    transfer_fee = notional * transfer_fee_rate(effective_rule)   # 待中国结算确认；未确认=NULL
stamp_tax = 0   # 基金不属于印花税法第三条证券交易范围（规则表记录法律依据）
spread_cost = notional * (half_spread_bps or scenario_value) / 10000  # 未取得历史盘口时只能 scenario，不得伪装实测
impact_cost = notional * impact_rate(order_notional/ADV, volatility, scenario)  # 参数待验证；标为估计
total_cost = commission + exchange_fee + regulatory_fee + transfer_fee + stamp_tax + spread_cost + impact_cost
effective_rate = total_cost / notional
```

- **输出字段**：`notional`, `quantity`, `exec_price`, 各费用分项（含 `source_rule_id`/`account_schedule_id`/`evidence_level`）、`total_cost`, `effective_one_way_rate`, `rounded_cost`, `infeasible_reasons[]`, `warnings[]`（如 `fee_unknown`、`rule_unknown`、`price_limit` 越界、停牌 `suspended`、金额/ADV 比例过高、最低佣金占比过高等）。
- **执行约束**：买入数量按 100 份向下取整，剩余现金保留；卖出可一次性处理零碎份额；价格必须符合最小变动单位与涨跌幅/停牌状态；成交价假设需明确（回测采用官方规则：例如 T 日收盘/下一交易日开盘等由策略执行模型单独定义，本成本模型不偷偷决定成交价）。
- **小资金特征（待参数确认后计算）**：最低佣金 `M` 对单笔小金额影响显著。以 `M` 为变量（不是本报告设定的费率）：单笔金额 `A=5,000` 时最低佣金等效费率 `M/5000`；若把 5,000 拆成 5 笔 1,000，则总佣金约 `5*M`（等效 `5*M/5000=M/1000`，显著高于单笔）。因此模型需输出“单笔最低佣金等效费率/是否建议合并订单/最少资金门槛”的**分析提示**（不是交易指令），并支持 1万/3万/5万资金情景可行性检查。
- **1万～5万元整手检查**：若某 ETF 价格 `P`，最小买入金额约 `100*P + fees`；模型检查现金是否足够、是否导致单只/单笔过小、是否需减少标的分摊（由后续资产配置策略决定，不在数据层决定）。

### 7.3 场外指数基金成本模型（`OffExchangeIndexFundCostModel`）

**输入**：`share_class_code`（A/C/E 等）、`platform/account_label`、`trade_date` + `as_of_cutoff`、`action`（subscribe/redeem/hold valuation）、`amount` 或 `shares`、`nav`（以基金合同确认规则/可用的净值日期）、`holding_days`（对赎回/份额批次）、`fund_type`（境内/QDII/指数/联接/ETF联接/货币等）、`subscription_state`/`redeem_state`/`limit`（来自每日状态快照）、`min_purchase`/`min_holding`/lockup rules。

**取数**：
1. `trade_rule_effective`（venue='OTC'，产品类别规则：确认/到账 T+N、7 日赎回去下限法规标志、15:00 截止、最低申购等法规/统一规则）；
2. `fund_fee_rules`（按份额、fee_type、金额档/持有天数档、effective_from/to、rate_original/rate_platform/platform_name、source_url/announcement_id/evidence_level）；
3. `account_fee_schedule`（用户平台实际折扣/申购赎回费，如平台有差异；必须确认来源）；
4. `fund_holding_period_rules`（锁定期/持有期/开放窗口）；
5. `fund_subscription_status`（每日申赎状态/限额/最低申购，as-of 可用版本）。

**计算逻辑（设计伪代码）**：

```text
# 申购（场外）
if purchase_state in ('suspended','closed','unknown'): infeasible("purchase_unavailable_or_unknown")
if amount < min_purchase (若已确认): infeasible("min_purchase")
subscription_fee = amount * subscription_rate(amount_tier, platform_discount)  # 费率未知 -> unknown
net_amount = amount - subscription_fee
shares = net_amount / applicable_nav   # 适用净值日期依据订单时间/合同（15:00 规则、T/T+1 确认）
confirm_date = trade_date + confirm_lag(fund_type, effective_rule)  # 未知则不假装 T+1
# 赎回
gross = shares * applicable_nav
redemption_rate = redemption_fee_rate(holding_days, share_class, effective_rule)
if fund_type not in ('money','etf') and holding_days < 7:
    # 法规：不低于1.5%并全额计入基金财产（若基金合同更高则按合同？按规则/合同取高/合同约定）
    redemption_fee = gross * max(redemption_rate, 0.015)  # 仅当法规适用范围确认；ETF/货币除外
else: redemption_fee = gross * redemption_rate
proceeds = gross - redemption_fee
cash_arrival_date = trade_date + redemption_arrival_lag(fund_type, effective_rule/contract)
# 持有成本披露（非交易费用，净值已扣除，需单独说明）
annual_holding_cost = management_fee + custody_fee + sales_service_fee(C类等)  # 按年费率/持有期折算披露，不重复从收益中扣
```

- **规则/参数缺失处理**：若申购折扣、赎回阶梯、确认/到账天数、最低金额/限额任一关键参数未知 → 模型不得编造；返回 `fee_unknown/infeasible_reasons` 并列出需要补齐的字段/证据来源（招募说明书/公告/平台页面/用户确认）。
- **A/C 份额比较**：模型按实际费率/持有期计算，不由系统假定 C 类一定更优；C 类销售服务费年费与 A 类申购费/赎回费按持有期比较需数据齐全后输出分析（研究参考，非指令）。
- **QDII/ETF 联接**：确认/赎回到账期、净值披露时点（T+1/T+2/T+3）通常更长，按基金合同/公告配置，不能套用境内普通股票基金 T+1。
- **优惠/费率变更历史**：所有费率以 `effective_from/effective_to` 版本化，历史回测取当时生效规则；当前正式库 `fund_fee_rules` effective_from 仅 11/1200，P0 必须从招募说明书/公告补齐；无法补的历史期间按 `unknown` 标注并禁止生成“精确成本回测”。

### 7.4 1万～5万元资金约束与可行性输出

- **资金账户模型**（后续回测引擎使用，不在数据层实现交易）：初始资金 10,000/30,000/50,000 元；现金留存；买入按可交易规则扣费用/份额，卖出按交收/到账规则；不可透支；T+N 未到账资金不可用（特别是场外赎回）；最低佣金/手续费不足时阻止或按确认规则计提；单日限额/暂停/停牌/最小交易单位检查；输出每笔 `cash_before/after`, `fee_breakdown`, `infeasible_reason`, `days_to_cash_available`。
- **强制输出可执行性而非只看收益**：每次策略研究输出“在 1万/3万/5万 资金下可实际买入的份额/金额、预计费用占比、是否受最低佣金/限额/整手约束、受约束后的目标权重偏离”；无法执行时明确提示（研究参考，最终人工确认）。
- **示例（仅展示算术结构，不是费率假设）**：若券商最低佣金为 `M` 元、单笔投入为 `A` 元，则最低佣金等效费率为 `M/A`，在 `M=5、A=2,000` 时为 0.25%（单边），而在 `A=10,000` 时为 0.05%；说明小资金下**拆单/过度分散会显著抬高成本**。实际 `M`、佣金率、经手费/过户费/印花税均以官方规则+用户账户确认为准。

### 7.5 成本参数治理与回测接入原则

- 所有费率参数不得硬编码在策略/回测代码中；统一从版本化表读取，带 `source_id/source_url/evidence_level/confirmed_by/confirmed_at/effective_from/to`；缺失 → 阻断/告警。
- 回测运行记录必须包含 `cost_model_version`、`trade_rule_effective` 快照/生效日、`account_fee_schedule` 确认版本、场景假设（spread/impact/平台折扣）；无成本参数确认时只允许输出“费用未知/情景区间”，不得给单点真实业绩。
- 回测成本扣减应按每笔调仓金额与真实费用函数计算（不是统一按换手×固定费率）；基金分红/拆分/corporate actions 影响成本/份额时按事件处理；ETF 分红再投/现金分红遵循实际规则；场外分红方式（现金/红利再投）按用户/合同约定。

---

## 八、数据质量体系

### 8.1 质量规则清单（按域与门禁级别）

| 规则 ID（建议） | 域 | 规则/检查 | 严重级别/门禁 | 说明（W27 对应问题） |
| --- | --- | --- | --- | --- |
| PIT-01 | H/全库 | 事实表所有行必须有 `source_id`, `valid_time`, `available_at`, `availability_level`, `ingested_at`, `row_hash`；`published_at` 未获得时不得伪造；`ingested_at` 不可早于实际批次时间（除历史迁移标记 backfill） | 阻断（PIT 批次） | 防止今天回填伪装历史可用 |
| PIT-02 | H/全库 | `available_at` 规则必须引用 `data_availability_rule` 且有 `approved_by/approved_at`；strict 模式排除 C/D；查询 `as_of` 时均匀执行同一条过滤（含 revision 解析） | 阻断 | 防止口径不一致/未来信息泄漏 |
| PIT-03 | H/全库 | 修订必须留旧版本（`data_revision_log`）；任何 UPDATE 前后 row_hash 变化必须有 revision log 记录；禁止物理 DELETE 已发布事实 | 阻断 | W27 发现全量重抓 DELETE+重插、覆盖写无版本 |
| CAL-01 | D/E/C | 行情/净值/宽度日期必须属于官方交易日或明确标记的估值日期；非交易日不得进入收益率/均线/调仓信号主序列；交易日历需有官方证据与生效版本 | 阻断（进入回测/指标前） | W27：宽度含 485 个非交易日（380 周末），2024-06-30 18,821 只基金；回测日历被污染 |
| CAL-02 | A/B/E | 上市/退市/成立/终止日期与历史行情起止一致；退市后不得出现交易行情（有公告/状态证据时）；停牌日 OHLC/量额特征符合规则（如量=0 等需标 tradestatus，不得当普通交易日收益） | 阻断/警告 | W27 `etf_pool.last_trade_date` 全为 2026-11-09（数据截止日语义错）；`market_universe` 无历史状态 |
| ETF-01 | D | ETF 日线 OHLC 有效性：`low<=open/close<=high`、价格>0、价格符合最小变动单位、`volume>=0`、`amount>=0`、涨跌幅超产品限制需标记/调查（新股上市首日/复牌等规则例外需证据） | 阻断/警告 | W27 异常跳变 144 只（152 日）；ETF 149 行 adjusted_close NULL、193 warning |
| ETF-02 | D | 复权因子/分红拆分一致性：`adj_factor>0` 且连续；用公司行动+原始价重算前/后复权与源对比；禁止只以 qfq 缓存回测；除权日总收益与价格/分红对账 | 阻断（若用于收益） | W27 仅保存 qfq 缓存；分红/拆分事件与价格未系统对账 |
| ETF-03 | D/F | ETF 份额/规模：`total_share>0`、与交易所/Tushare/Baostock 多源对比（偏差阈值需评审）、每日变化跳变异常调查（拆分/合并/大额申赎需证据）；规模/份额缺失率统计 | 警告/阻断（超阈值） | W27 正式库无 ETF 份额历史；市场库无 ETF 场内份额 |
| ETF-04 | D | 收盘折溢价代理：`close/unit_nav-1` 计算需明确标记“收盘近似、非盘中 IOPV”；异常极值（如 >阈值）需核对净值日期/停牌/溢价；IOPV 无源时不得伪造 | 警告 | W27 无折溢价/IOPV 数据；防止把 NAV 当价格 |
| NAV-01 | C | 净值型 unit_nav>0；`acc_nav`/单位净值与分红事件逻辑一致；除息日 unit_nav 跳变与 cash_per_share 对账；发现不一致进入冲突队列，不静默修 | 阻断（用于总收益/回测时） | W27 000015 三笔分红与净值冲突（2024-11-12/2025-11-12/2026-11-11）；`daily_return` 曾全 NULL |
| NAV-02 | C | 日收益/总收益一致性：`fund_nav_daily` 计算值 vs 来源 `equityReturn`/复权净值；异常日 `|daily_return|>25%` 自动标记并进入人工/多源复核，不能只排除整只基金后不记录原因 | 警告/阻断（进入回测前筛选） | W27 144 只 outlier/152 天，最大 006401 +4552% 等；`equityReturn` 全市场分红处理未逐只验证 |
| NAV-03 | C | 覆盖/缺口/停更：按上市/成立至退市/终止区间对照交易日历计算覆盖率；长期缺口/停更>阈值进入问题清单并阻止 ffill 参与收益/均线；清盘/终止基金最后净值日与公告一致 | 警告/阻断（回测输入） | W27 净值型覆盖率中位 98.93%，但 <50% 1,482 只、>30 日缺口 167 只；W26 ffill 掩盖停更 |
| IDX-01 | E | 指数必需清单完整（目标指数清单，缺失必须显式报错而非静默用基金代替）；`return_basis` 必须明确；`volume/amount` 非空要求按源能力标注；发布/生效日与日历 | 阻断（使用未验证基准时） | W27 仅 10 个 A 股指数、return_basis unknown、volume/amount 全 NULL、无发布日历、缺 9 项目标 |
| IDX-02 | E | 指数与 ETF 跟踪映射：`etf_pool.tracking_index_code` 必须能关联 `index_master` 或有显式未映射清单；跟踪误差需有计算依据/算法与窗口说明 | 警告 | W27 `tracking_index` 仅名称无代码映射；无跟踪误差 |
| LIFE-01 | B | 生命周期事件必须有官方/证据 URL、公告 ID、日期；`effective_date` 未知置 NULL 不得用公告日/抓取日冒充；同一事件多源去重/冲突以官方为准；状态区间无重叠/无空洞（除非明确未知区间）；合并/转型 successor 关系有证据 | 阻断（事件发布） | W27 `fund_lifecycle_events` 49 条、`successor_fund_id` 全空、41 终止份额被当前清单遗漏 |
| LIFE-02 | B/A | 幸存者覆盖审计：对比外部退市/清盘名单（Tushare/Baostock/交易所公告）与库内生命周期/行情/净值覆盖；终止基金纳入历史表；回测报告必须显示覆盖差 | 阻断（回测发布） | W27 41 终止基金/63 终止份额 0 出现于市场库；473 候选全当前存续 |
| FEE-01 | I | 费率/规则：`effective_from`/`effective_to` 合法（from<=to）、费率范围合理；`trade_rule_effective`/`account_fee_schedule`/`fund_fee_rules` 来源/证据/确认人齐全；未知费率不得填默认值；历史回测取对应日期规则 | 阻断（成本模拟） | W27 `fund_fee_rules` effective_from 11/1200、C 级 1,077；无券商/平台确认 |
| FEE-02 | I | 成本模型单元不变量：印花税 ETF=0（依据法律）；交易所经手费按规则；买入 100 份整数倍；赎回费 <7 日下限/持有期；确认/到账/限额不早于规则；资金不透支；同一参数版本可复现 | 阻断（模型发布） | W26 仅单边 0.20% 固定费率、T+1 简化；无法模拟 1万～5万 |
| XSRC-01 | D/C/E/F | 跨源对账：同一 (code,date) 多源收盘价/成交量/成交额/净值/份额在阈值内一致；超阈值记录差异源/字段、保留原文、进入调查；不静默选择“看起来对”的值 | 警告/阻断（重大冲突） | W27 指出 formal vs pzd 000015 分红口径/净值冲突、正式库与市场库分离 |
| QLT-01 | J | 数据质量运行：每次批次后执行规则集并生成 `data_quality_run` + 问题记录；critical 阻断（不发布指标/回测/决策/简报）；警告需附在输出；豁免需人工签名/过期日 | 阻断（发布 gate） | 正式流水线 readiness 仍 blocked；需统一质量门禁 |
| OPS-01 | H/J | 新鲜度/SLA：核心 ETF 日线、份额、快照/生命周期每日更新检查（最新交易日、延迟、失败重试/告警）；无失败静默；原始对象留存与哈希校验 | 警告/阻断（可配置） | W27 ETF 止于 2026-11-09、市场 daily 未注册、正式前瞻有失败记录 |
| OPS-02 | J | 修订审计与质量报告可复现：批次哈希与数据版本可回放；质量报告随决策输出；变更影响评估（如费率/复权修订会影响哪些回测/决策） | 警告 | W27 指标全删重建、策略结果无数据版本链路 |

### 8.2 W27 已知问题的强制回归用例（P0 验收必须覆盖）

1. **非交易日/期末估值日**：输入 `market_breadth_daily` 中的 `2024-06-30`（周日，18,821 只基金）或 `2026-10-01` 等，必须判定为非交易日/估值日期，不得进入日收益/200 日均线/调仓信号主日历；如保留估值记录，标记 `record_kind=valuation_only` 不参与交易收益。
2. **000015 三笔冲突分红**：在 `fund_dividends` 与对应单位/累计净值/`equityReturn` 对照检测中必须被检出（或进入冲突队列），总收益计算不得默认可信；在未解决前影响该基金回测时阻断/标注。
3. **异常跳变**：006401 2019-07-03（+4552%）、006011 2018-07-31（+551.65%）、013835 2026-10-09（+221.46%）、960033（2019-06-26 +158.94% 后 2020-05-26 停更）等必须被检测/标记，不能直接进入默认指标/策略；异常修复/排除原因可追溯。
4. **停更 ffill**：对最后净值早于分析日 >45 天的基金（W27 164 只）或长期缺口 >30 日基金，回测/指标不得静默 ffill 为 0 收益继续持有；应显示 `stale/no_nav` 并按状态规则处理。
5. **幸存者偏差**：正式样本 41 只终止基金/63 个终止份额应在 P0 生命周期种子/回填中全部被处理（或给出明确未获取到历史的缺口清单）；任何 as-of 回测必须包含已终止基金，且报告终止样本覆盖；禁止使用当前快照生成历史候选池。
6. **ETF 陈旧/缺失**：W27 46 只 ETF 止于 2026-11-09、无份额/折溢价/PIT 等必须在 P0 验收中说明修复/升级状态；不得把旧数据日期当最新交易日。
7. **删除/覆盖写**：模拟一次数据修订（修改日线成交量/净值），必须生成新 `revision_no` + `data_revision_log` 旧版本 + 新 `available_at`；用修订前的 `as_of_cutoff` 查询必须返回旧值，修订后返回新值。

### 8.3 质量表与工作流

- **问题表**：复用 `fund_data_quality`（原一般为样本质量表，结构已含 table_name/record_key/check_name/status/detail/severity/checked_at，便于跨域复用），新增列：`domain`, `rule_id`, `rule_version`, `blocking`, `evidence_ref`, `detected_at`, `resolved_at`, `waiver_reason`, `waiver_by`；如需变更唯一约束，按实施评审（可新增 `quality_issue_id` 主键或新唯一索引；旧 34 行保留）。`index_quality_checks`/`tr_candidate_quality` 保留为指数/TR 专用扩展，并关联统一 rule_id。
- **运行表**：`data_quality_run` 记录批次/规则版本/检查总数/失败数/阻断失败数/状态/汇总 JSON；质量问题与运行关联（`quality_run_id` 可补列）。
- **工作流**：`new`（检测）→ `triaged`（分诊/分派）→ `fixing`（修复/重抓准备）→ `resolved`（附修复证据/批次）或 `waived`（人工签名/到期复核）；上游源问题可标 `upstream_known`；禁止无人确认直接 silent fix。
- **阻断规则**：阻断级问题（PIT/生命周期/费用未知/严重异常/跨源重大冲突/测试失败）阻止 `metrics`/`backtest`/`decision`/`brief` 发布；警告级问题随输出展示但不阻断（可由产品负责人配置阈值/白名单）；所有输出携带 `quality_summary`（通过/警告数/阻断数/规则版本/批次 ID）。
- **接入点**：后续 W29+ 在入库解析后、指标计算前、回测运行前、决策输出前调用质量引擎；`scripts/data_quality_report.py` 扩展为全域报告；质量报告是 P0 验收必备产物。

---

## 九、P0 建设路线图

### 9.1 建议顺序及调整原因

| 建议执行序 | 任务编号 | 任务名称 | 前置依赖 | 为什么在这个顺序 |
| --- | --- | --- | --- | --- |
| 0 | **P0-0** | 数据源与许可小样本验证（含 Tushare/Baostock/AKShare/交易所官方） | 本报告验收、产品负责人批准试点/试用 Token | 先验证退市 ETF 历史覆盖、字段口径、积分价格、授权条款；避免先开发后发现关键数据取不到或买错档位 |
| 1 | **P0-3a** | PIT 基础 schema/原始对象/可用规则/修订日志框架（P0-3 前半） | P0-0 数据源选择 | 任何新数据一旦写入就需要 PIT 字段与原始存档；先于数据大回填可避免重复抓取/重灌 |
| 2 | **P0-1** | ETF 行情数据源、全量池与历史覆盖（含复权/份额/退市种子/多源校验） | P0-0、P0-3a | 最终产品 ETF 优先，最先形成可信的 ETF 事实层与退市 ETF 名单；同时暴露数据源真实问题 |
| 3 | **P0-2** | 基金/ETF 生命周期与退市历史补齐（含清盘/合并/转型/更名/代码/状态区间） | P0-1（ETF 列表）+ P0-3a；公告源 | 与 P0-1 闭环解决幸存者偏差和 as-of universe；先有代码/事件才能回填历史溢出样本 |
| 4 | **P0-3b** | PIT 版本修订、快照批次与 as-of 查询接口/回放测试（P0-3 后半） | P0-1/2 数据、P0-3a | 数据落地后完成查询层、修订回放与 as-of universe/API；验收严格/研究双模式 |
| 5 | **P0-4** | 交易规则与真实成本模型（场内 ETF / 场外指数基金分离） | 官方规则来源、产品负责人确认券商/平台费率参数（可先用待确认占位） | 成本数据与规则可独立开发验证；必须在策略/回测重构前就位 |
| 6 | **P0-5** | 统一数据质量检测与门禁（含 W27 回归用例） | P0-1～P0-4 至少各域接口可用（可并行编写规则） | 最后做全局验收闭环和阻断门禁；但规则开发可在 P0-1 开始并行 |

> 说明：用户建议的 P0-1～P0-5 编号保留；P0-0/P0-3a 是工程执行顺序补充，不是新增业务范围；P0-3 拆为 3a/3b 以便“先定契约、再灌数据、最后查询验收”。

### 9.2 P0-0 数据源与许可验证（前置，不写生产代码）

1. **建设目标**：用最小成本确认候选数据源是否可支撑 P0 验收；形成可执行的源选型结论。
2. **必须完成功能**：注册并试用 Tushare（或已有 Token）查询 `fund_basic(E/O, status=D/I/L)` 条数、`fund_daily`/`fund_adj`/`fund_share`/`etf_share_size` 示例；下载 Baostock `query_stock_basic(type=5)`/`query_history_k_data_plus`/`query_daily_history_k_ETF` 样本；对 AKShare `fund_etf_hist_em`/`fund_etf_pcf`/scale/`fund_open_fund_info_em` 抽样；阅读并归档 Tushare 用户协议/权限价格页、AKShare 文档、Baostock 说明、交易所页面条款；用至少 3～5 只已退市 ETF 与 3 只已清盘基金做探针（不需要全量采集）。
3. **依赖数据源**：Tushare Pro、Baostock、AKShare/Eastmoney、SSE/SZSE/CSRC EID/巨潮公开页面。
4. **需要修改现有模块**：无（仅可能新增未提交的临时验证脚本/证据，需遵循项目规则另行批准；本轮不允许）。
5. **数据迁移风险**：无（只读验证）。
6. **验收标准**：源能力核对表逐项填“实测事实/失败原因/未验证”；给出是否购买 Tushare 积分/档位的建议；确定 H0/H1/H2 方案；明确授权/条款风险。
7. **预计开发工作量**：约 1～3 人日（外加等试用/报价的日历时间；非承诺）。
8. **API/采购成本**：免费源 0 元；Tushare 参考约 200～800 元/年（以官方权限中心为准）；商业询价不产生采购前成本。

### 9.3 P0-1 ETF 行情数据源、全量池与历史覆盖

1. **建设目标**：形成全量 ETF（含退市）证券清单、真实场内历史 OHLCV/成交额/复权因子、每日份额/规模/基础 PCF（可选 P0 最小）与多源对账基础，取代 46 只硬编码陈旧池。
2. **必须完成功能**：
   - 全量 ETF 发现：主数据含 SH/SZ、代码、名称、成立/上市/退市日、状态、跟踪指数/代码、基金类型/产品类别、场内外标识、份额类别关联；退市 ETF 不因“当前不在列表/45 天无行情”被丢弃；
   - 行情回填 + 每日增量：原始 OHLCV/amount、prev_close/pct_chg、tradestatus、adj_factor、qfq/hfq 验证、来源/可用时间/修订号；保存原始对象；
   - 复权与公司行动：分红/拆分/折算事件与原始价、adj_factor 对账；不把 qfq 缓存当唯一事实；
   - 份额/规模：接入 `etf_share_daily`（每日），SSE/SZSE 官方/Tushare `etf_share_size`/AKShare 月/日规模源交叉核对；历史份额可回填范围按实测；
   - 折溢价：实现收盘价/单位净值近似折溢价（明确标记非 IOPV）；IOPV 历史数据按 P0-0 结论决定 P1 或商业补充，不伪造；
   - 停牌/交易状态：tradestatus/交易所公告/生命周期状态联动；
   - 已有 W27 46 只 ETF 数据校验/重抓/补最新（至当前交易日）。
3. **依赖数据源**：P0-0 选定源（Tushare `fund_basic/fund_daily/fund_adj/fund_share/etf_share_size`；Baostock ETF；AKShare/Eastmoney；SSE/SZSE PCF/规模/列表/公告）；若商业补充需另行批准。
4. **需要修改现有模块（W29+ 另行执行，本轮不改）**：`app/database/db.py`（ETF 表扩展/迁移，复用 `etf_pool/etf_daily_prices`）、`app/data/collectors/akshare_collector.py`/新增数据源适配器、`scripts/build_etf_pool.py`（改为全量发现/保留退市，不再 45 天丢弃/不再全表删）、`app/data/processors/etf_seeds.py`（降级为示例/删除硬编码依赖需后续批准）、`app/market_agent/store.py`/`schema_w26.py` 读取适配、新 P0 repository/CLI。
5. **数据迁移风险**：中：现有 `etf_pool` 46 行/`etf_daily_prices` 116,609 行需保留并映射；`etf_daily_prices.adjusted_close` 当前为 qfq 缓存，迁移为 raw+adj_factor 需重算/标记版本；SQLite 表加列/索引在 116k 行规模小风险可控；未来全量 ETF 若达千万行需评估索引/存储性能；旧 46 只数据日期语义需统一。
6. **验收标准**：
   - ETF 清单与独立外部源（Tushare `fund_basic(E)` status全部 + Baostock `type=5` + 交易所公告）对账：存续/退市数量、代码、名称、状态、上市/退市日差异清单可解释；
   - 数据质量：按交易日历覆盖率、缺口清单、重复 0、OHLC/涨跌幅/成交量合理性、复权因子验证、价格单位（手/元）校验、多源收盘价差异报告；
   - 至少 N 只退市 ETF（实际数量按 P0-0 验证）完整历史可回放；最新交易日满足 SLA（待产品确认，如 T 日盘后/T+1 早）；
   - 46 只 W27 旧 ETF 迁移前后值/哈希可对照，未丢失历史；
   - 所有行带 `source_id/published_at/available_at/availability_level/ingested_at/row_hash`，原始对象 SHA 可回查。
7. **预计开发工作量**：约 5～8 人日（含适配器、全量回填调度、校验脚本；PCF 历史解析/IOPV 取决于 P0-0 结论，若纳入另加 3～5 人日；非承诺）。
8. **API/采购成本**：免费源 0 元；H1 主要参考 Tushare 2000～8000 积分约 200～800 元/年（需确认）；不采购商业源；SSE/SZSE 官网免费。

### 9.4 P0-2 基金生命周期及退市历史

1. **建设目标**：建立完整、可证据溯源、带有效日期/发布日期的全生命周期与历史状态库，彻底解决退市/清盘/合并/更名/代码变更与历史池幸存者偏差。
2. **必须完成功能**：
   - 新表/迁移实施（§6.3 表 6-9 + 现有表 ALTER）；
   - 多源种子合并（Tushare/Baostock/交易所/EID/巨潮/基金公司公告/正式样本 41 终止/63 终止份额）；全量基金/ETF 代码清单；
   - 公告采集与解析（清算报告、终止上市、合并/转型/更名/代码变更、暂停/恢复申赎/交易），原始 PDF/HTML 存档 + 证据字段 + 人工复核队列；
   - 状态区间生成（lifecycle/listing/purchase/redeem），事件/区间写入；申赎状态每日快照 P0 开始留存；
   - 退市 ETF 历史行情/清盘基金历史净值回填（按名单、多源、失败清单）；
   - 关系/身份历史（合并/转型/代码变更/联接映射）；
   - 幸存者偏差覆盖审计报告与 as-of universe 基础。
3. **依赖数据源**：P0-0/P0-1 清单；Tushare fund_basic/D、Baostock 基础/行情、交易所终止上市公告、CSRC EID/巨潮/基金公司公告、Tushare/Baostock/商业备用历史净值（OTC 清盘基金）。
4. **需要修改现有模块（W29+）**：`migrations/*.sql` 新迁移；`app/database/db.py` 迁移调用；新生命周期 ingestion/repository；旧 `fund_lifecycle_events` 只读迁移适配；后续 `decision.py`/`backtest_universe.py`/`analytics.py` 读取 as-of 状态（W29+ 才改）。
5. **数据迁移风险**：中高：事件日期/合并关系的解析误差与矛盾；现有 49 条事件迁移需保留原 `event_id`/公告证据并对账；旧 `fund_master.lifecycle_status` 只有 unknown/terminated，对 41 只终止样本需补齐证据；回填历史行情可能涉及上游接口不保留已清盘代码（若失败必须列入缺口而非伪造）；正式库变更需备份/幂等迁移（只新增表/列）。
6. **验收标准**：
   - W27 41 只终止基金/63 个终止份额在 P0 生命周期表中 100% 有记录（有来源/日期/证据；历史行情获取结果有覆盖报告，失败有原因）；
   - 退市 ETF 清单与 Tushare/Baostock/公告对账差异逐条解释；至少 P0-0 确认的代表性退市 ETF 历史行情成功；
   - 任一 as_of 日期查询状态区间无重叠/无非法空洞；事件日期与公告日期分开；合并/转型/更名/代码变更每个关系有原文公告 URL/ID；
   - as-of universe 回放测试通过：2024-01 某日不会出现 2026 年成立/当前才上市的基金；历史池包含当时存在、后来退市的基金；
   - 生命周期质量规则（LIFE-01/02）通过，人工复核队列未决项有清单与风险说明。
7. **预计开发工作量**：约 4～7 人日（公告解析/规则引擎/种子合并/回填校验；公告 PDF 全市场增量解析另视源与量级，非承诺）。
8. **API/采购成本**：免费源为主；Tushare 若已购 5000 点包含 `fund_basic/fund_daily/fund_share`；若需 `etf_share_size` 达 8000 点约参考 800 元/年（待确认）；无商业采购则 0 元新增。

### 9.5 P0-3 Point-in-Time 数据机制与历史版本

1. **建设目标**：实现四个时间/可用时间/可信等级、原始不可变存档、修订日志、批次清单与 as-of 查询接口/回放测试，使历史回测/前瞻验证不再依赖“今天的全量数据”。
2. **必须完成功能**：
   - P0-3a：新增通用 H 表（`data_source_registry/raw_ingest_object/data_version_batch/data_revision_log/data_availability_rule`）；核心事实表 ALTER PIT 字段；原始对象落盘与 SHA 归档；写入路径统一记录 batch/source/row_hash；
   - P0-3b：修订日志写入/回放逻辑；as-of 查询 repository（facts+状态+费用+revision 解析）；`strict_pit`/`research_backtest` 模式；API v2 草案；`pit_replay` 审计清单；回测/决策记录 `data_version_batch_id/as_of_cutoff/availability_mode`；
   - 历史旧数据迁移标记：正式库/市场库旧数据 `backfill_flag=1`、默认 `availability_level='C'/'D'`（不伪装 A）；`ingested_at` 保持历史真实值；
   - 披露规则表（默认规则草案+证据，待产品负责人确认后启用）。
3. **依赖数据源**：P0-1/P0-2 的数据源与批次；官方披露时间规则（SSE/SZSE PCF 08:30、CSRC 法规时限、基金合同）；系统时间源。
4. **需要修改现有模块（W29+）**：`app/market_agent/store.py`/`history_ingest.py`/`schema_w26.py`/`analytics.py`/`decision.py`/`backtest_universe.py`/`strategy.py`（读取层接入 as-of，禁止直接 latest/ffill；本轮不改）、`app/api/market_agent.py`（新增 v2 路由，保留旧路由）、`app/database/db.py`（migration）；回测/简报写入版本字段。
5. **数据迁移风险**：中高：历史数据无逐行发布时间，必须接受 C/D 降级与严格 PIT 只管上线后/官方时间戳数据；旧表加列/索引在 SQLite 对 35.6M 行市场库若直接操作风险高——本方案不迁移市场库大表，仅在规范库小规模 P0 域操作；`revision` 写入需事务/并发安全（SQLite 写锁）与幂等；时间语义错误（时区/日期）会导致 PIT 回放错误，必须单元测试覆盖；历史回填与原数据的 `availability_level` 标记需人工抽查。
6. **验收标准**：
   - 四时间字段在样本表/接口中可查；任何事实行无 `published_at` 时不得伪造；`ingested_at` 与批次时间一致；
   - `as_of` 回放测试：① 2026-12-31 回填的 2024 数据在 `strict_pit` `as_of=2024-01-02` 被排除（除非有 A_official 证据）；② 研究模式按 B/C 滞后规则使用并带警告；③ 修订两条版本测试：修订前后不同 as_of 返回正确旧/新值；④ 状态/费用 as-of 查询一致；
   - `data_version_batch.dataset_hash` 可复现；质量 run 记录阻断；API 输出含 `as_of_cutoff/mode/batch_id/availability_summary`；
   - 旧 API 行为保持兼容且明确标 `legacy_current_only`；
   - 所有 P0 事实写入路径无 DELETE/无静默覆盖测试通过。
7. **预计开发工作量**：P0-3a 约 2～3 人日；P0-3b 约 3～5 人日（合计 5～8 人日；含测试/回放；非承诺）。
8. **API/采购成本**：0 元采购（开发内部）；无需额外 API；原始文件存储占用取决于数据量（ETF 日线+公告/PCF P0 预计可控，具体磁盘按实测；无云服务采购）。

### 9.6 P0-4 交易规则和真实成本模型

1. **建设目标**：用可靠来源/用户确认参数建立场内 ETF 与场外指数基金两套独立可复现交易成本/执行约束模型，支持 1万～5万元模拟与可执行性提示，不编造费率。
2. **必须完成功能**：
   - `trade_rule_effective` 数据填充（交易所经手费/印花税/交易单位/价格变动/涨跌幅/T+0/T+1/停牌/结算规则/中国结算费用待确认项），每条带官方或证据 URL/生效日；
   - `account_fee_schedule` 录入界面/配置模板（用户券商/平台实际费率、最低佣金、平台折扣、确认来源）；未确认时禁止默认值；
   - `fund_fee_rules`/`fund_holding_period_rules`/`fund_subscription_status` 补齐目标份额/生效期/证据（P0 样本范围或优先全量目标指数基金）；
   - 两套模型实现（W29+）：费用分项、最小/最大费用、整手/份额、买卖价差/冲击情景、7 日赎回下限、限购/暂停/确认/到账、持有期、现金可用/到账；
   - 1万/3万/5万资金可行性报告；成本模型版本/参数版本与回测挂钩。
3. **依赖数据源**：上交所/深交所收费及交易规则栏目、中国结算收费一览表、全国人大《印花税法》、证监会流动性规定、基金招募说明书/公告（EID/巨潮/基金公司）、用户券商协议/交割单/平台费率。
4. **需要修改现有模块（W29+）**：新增成本模型模块或扩展 `app/fund_backtest/fees.py/ledger.py/holding.py`（复用其账本能力，但需适配两套模型与小资金）；`app/market_agent/strategy.py`/`backtest_universe.py` 未来替换固定成本；`app/market_agent/decision.py` 展示可执行性；不改现有策略参数直到批准。
5. **数据迁移风险**：中：历史费率/市场规则版本缺失会导致历史回测成本只能标 unknown；旧 `fund_fee_rules` 1,077 条 C 级记录不能被误当高置信；券商/平台参数属用户私有配置，不得入库真实凭证/账号；费用模型若错误扣减可能高估/低估收益，需要单元/对账（与交割单样本核对）；历史市场规则变更（佣金/经手费调整）需按实际生效日版本化。
6. **验收标准**：
   - 单元测试覆盖：ETF 印花税=0；经手费按规则；最低佣金/整手/零碎卖出/停牌/涨跌停；场外申购/赎回持有天数/7 日 1.5% 下限（排除货币/ETF）/限购/最低金额/确认到账；同一订单两套模型结果分离且不会混用；
   - 所有费率有来源或 `unknown` 阻断；无硬编码统一费率；用户确认流程可审计；
   - 1万/3万/5万情景输出费用分项、等效费率、不可执行原因；示例交割单（如有）核对误差在说明范围；
   - 成本模型版本与回测/决策记录关联。
7. **预计开发工作量**：约 3～6 人日（模型/测试/配置/示例；不含全市场招募说明书费率自动解析，后者可单独评估；非承诺）。
8. **API/采购成本**：规则/公告源 0 元；无需商业 API；如要历史盘口价差/L2，需另评估 SSEInfo/商业源（见 §10，非 P0 默认）。

### 9.7 P0-5 统一数据质量检测

1. **建设目标**：建立跨域质量规则引擎、问题台账、运行汇总、阻断门禁和 W27 已知问题回归集，确保 P0 后续数据/回测/决策可审计。
2. **必须完成功能**：
   - 规则实现（§8.1：PIT/CAL/ETF/NAV/IDX/LIFE/FEE/XSRC/QLT/OPS）；
   - 复用 `fund_data_quality` 扩展/迁移；新增 `data_quality_run`；运行与问题关联；
   - W27 回归用例（000015、非交易日、异常跳变、停用 ffill、退市覆盖、ETF 陈旧、修订测试）；
   - 每日/批次质量报告与门禁（阻断指标/回测/决策发布），输出质量摘要；
   - 多源对账报告（Tushare/Baostock/AKShare/官方）与差异处理台账。
3. **依赖数据源**：P0-1～P0-4 的事实/元数据/规则；多源对比样本；官方公告/规则证据。
4. **需要修改现有模块（W29+）**：`scripts/data_quality_report.py`（扩展示例/参考）、`app/database/db.py`/迁移、新质量引擎/规则模块、`app/market_agent/store.py`/ingest 接入、API/看板展示质量摘要、`backtest/decision` 门禁调用。
5. **数据迁移风险**：低-中：`fund_data_quality` 现有 34 行需保留；唯一约束调整需评审；规则误报会阻断正常流水线，需白名单/豁免流程但不得静默关闭；新增质量运行表可幂等；旧数据全量基线审计可能耗时（按域分批）。
6. **验收标准**：
   - 规则清单逐项有代码/测试/样例；W27 7 类回归用例全部通过（检测/阻断/报告）；质量运行可复现（同批次同结果）；
   - 多源对账报告生成并解释差异；阻断门禁测试：注入关键错误（无可用时间/重复/异常/费率未知/非交易日）时阻止发布并给出原因；
   - 质量报告包含覆盖率、缺失/重复/异常、回测/决策输入清单、批次哈希；
   - 现有 34 条质量记录不丢。
7. **预计开发工作量**：约 3～5 人日（规则/回归/报告/门禁；非承诺）。
8. **API/采购成本**：0 元（内部开发）；无需新 API。

### 9.8 总工作量与里程碑建议（非承诺）

- **总体粗略估算**：P0-0 1～3 + P0-1 5～8 + P0-2 4～7 + P0-3 5～8 + P0-4 3～6 + P0-5 3～5 = **约 21～37 人日**（不含等数据源试用/报价的日历时间、不含 P1 持仓/宏观全量、不含历史公告大规模人工复核与商业合同流程；各任务可并行部分测试但写库需按顺序）。仅作排期参考，不是工期承诺；数据源验证后需重新估算。
- **验收里程碑**：
  - M0：P0-0 验证报告 + 产品负责人数据源/预算/口径决策签字；
  - M1：P0-3a schema/原始对象/PIT 规则落地 + P0-1 ETF 全量回填与质量报告通过；
  - M2：P0-2 生命周期/退市覆盖验收 + as-of universe 回放通过；
  - M3：P0-3b PIT API/修订/严格与研究模式验收；
  - M4：P0-4 成本模型与 1万～5万情景验收；
  - M5：P0-5 质量门禁与 W27 回归全过 → P0 总验收，之后才讨论 W29+ 策略/回测重构。

---

## 十、费用预算

### 10.1 直接数据采购/订阅预算（区分免费、低成本、商业）

| 方案 | 构成 | 年度直接成本（人民币，含税与否需以合同为准） | 来源与可信度 | 覆盖与代价 |
| --- | --- | --- | --- | --- |
| **免费方案 H0** | AKShare/Eastmoney + Baostock + 交易所/证监会/巨潮公开披露 | **0 元**（仅现有网络/本地存储/开发人力，无新增采购） | 开源/官方公开页面；Baostock 免费；AKShare MIT；交易所披露免费 | 可行但需接受：无 SLA、反爬/限流/改版风险、退市 ETF 历史行情与 PCF 历史覆盖待实测、官方历史批量解析成本高；AKShare 文档声明仅供学术/个人研究；长期自动化合规需自行评估；工程维护成本更高 |
| **低成本方案 H1（推荐）** | Tushare Pro 积分 + 免费源（Baostock/AKShare/交易所/证监会） | 参考 **约 200～1,000 元/年**：2000 积分约 200 元/年、5000 积分约 500 元/年、8000 积分按 10 积分/元参考约 800 元/年；如只取 `fund_basic/fund_daily/fund_adj/fund_share` 需 5000 积分档（参考约 500 元/年），需 `etf_share_size` 则 8000 积分档（约 800 元/年） | **非官方固定报价**：来自公开检索摘要/社区汇总；官方权限中心（[https://tushare.pro/weborder/#/permission](https://tushare.pro/weborder/#/permission)）需登录后确认实时价格/频次/有效期/不退款条款；积分有效期通常 1 年；高校师生可能免费认证获赠（2000/5000，需资格确认）；**必须以官方页面/合同为准** | 覆盖退市元数据、日线、复权、折溢价、份额等，成本与 1万～5万元阶段匹配；风险：个人非商业协议禁止转售/商业使用；数据修订/退市历史覆盖需实测；额外 0 元备用源 |
| **商业方案 H2（备选，不推荐现阶段）** | SSEInfo 官方行情历史 +/或 Wind/Choice/iFinD | 官方检索摘要（**需官方确认**）：上证信息日 K 单购 **10,000 元/年**、Level-1 历史 **30,000 元/年**、Level-2 历史 **120,000 元/年**、分钟 K 单购 **20,000 元/年**；商业终端：**官方未公开标价，需询价**；第三方行业参考（非官方）Wind 约 **39,800 元/终端/年起**、同花顺 iFinD 约 **14,000～20,000 元/账号/年起**、东财 Choice 约 **数万元/年**，API/模块可能另计 | SSEInfo 为官方页面检索摘要；Wind/Choice/iFinD 官方站点无公开单价，第三方数字仅作预算感知，不得当报价；需联系销售取得正式报价/合同/SLA | 数据最全/有服务，但年费通常 1 万～12 万元以上，远超当前目标资金规模；内部使用授权限制再分发/开源；仅在产品正式商业化/合规审计/低成本源关键字段不达标时评估 |
| **其他费用** | 本地存储/备份/可选计算；无新增服务器/常驻服务 | 约 **0 元**（现有机器/磁盘；原始公告/PCF/文件存储若需扩容，按硬盘采购价另计，无云服务承诺）；本方案不部署新服务 | 现有项目本地环境；无需采购 | 如后续原始 PDF/PCF 归档达数十 GB 需评估磁盘/备份；不影响 P0 启动 |

> **预算结论**：在官方权限中心确认价格且产品负责人批准的前提下，推荐采用 **H1 低成本方案（Tushare 5000 积分档为主，必要时升至 8000 积分档）**，年度直接数据预算控制在 **约 500～1,000 元/年**（最终以官方页面/合同为准，非本报告承诺）；若预算冻结则先用 H0 免费方案做 P0-0/P0-1 样本验证，验证后仍缺退市/关键字段再申请升级；H2 商业方案现阶段不建议采购。

### 10.2 内部开发工作量与成本口径

- 内部开发估算见 §9.8：约 **21～37 人日**（粗略范围，不含商业合同流程、全量公告人工复核、P1 持仓/宏观全量、后续 W29+ 策略/回测重构）；若按外包/外部采购需另行询价，本报告不虚构人力单价或总额。  
- 非现金成本：数据源接入验证、反爬重试、人工抽样核验、历史退市/公告补齐的工作时间；最大风险成本是**数据错误导致的错误回测/决策**，因此 P0 通过质量门禁与 PIT 阻断优先于赶进度。

---

## 十一、技术风险

| 风险 ID | 风险描述 | 可能性/影响 | 预防/缓解措施 | 触发条件/升级决策 |
| --- | --- | --- | --- | --- |
| R1 | **Tushare 退市 ETF 历史行情/复权/份额覆盖与文档预期不符**（`fund_basic(status=D)` 有元数据但 `fund_daily/fund_adj` 可能不返回历史） | 中/高 | P0-0 先用已知退市 ETF 与清盘基金做实测；同时接入 Baostock/交易所/AKShare 多源；若关键退市历史缺失则启用备选源或升级 H2 预算评估 | 实测覆盖率不足或字段为空 → 重新评估源组合，不把未验证写为已满足 |
| R2 | **商业/付费数据源价格、积分、条款变化或账号限制** | 中/中 | 购买前核对官方权限中心/合同；预算留缓冲；保留免费源兜底；不把核心生产完全绑定单一付费 API | 官方价格/条款与预期差异大 → 产品负责人决定调整档位/改用 H0/H2 |
| R3 | **第三方公开接口反爬/改版/断流**（AKShare/东方财富/交易所页面/新浪） | 高/高 | 多源冗余（Tushare/Baostock/AKShare/官方）+ 合理限速/重试/原始留存 + 质量监控告警；明确无 SLA；不依赖单一网页解析；关键字段多源对账 | 连续失败/字段缺失 → 切换备用源、暂停发布并生成问题工单 |
| R4 | **历史时点无法真正还原**（历史回填无发布时间/QDII 延迟/公告滞后） | 高/高 | 四时间+可用等级 A/B/C/D；严格 PIT 只允许 A/批准 B；历史回填默认 C/D 仅研究模式；先积累上线后 A_live；规则表有证据并经产品负责人确认；PIT 回放测试 | 发现任何历史 as_of 使用上线后采集数据 → 阻断发布、回溯规则/修正 |
| R5 | **幸存者偏差未修复/退市清单不全** | 中/高 | 多源生命周期种子（Tushare/Baostock/交易所/EID/巨潮/正式样本）；终止覆盖审计；回测报告强制披露覆盖差；先回填有证据样本，缺口列表透明 | 退市名单对账差异无法解释或历史池仍为当前集合 → 不通过 P0 验收 |
| R6 | **数据修订/静默覆盖导致回测漂移** | 中/高 | 原始对象不可变+hash；当前表+修订日志；禁止物理删除；批次哈希；回测/决策记录版本；质量规则检测意外变化 | 发现无修订日志的变更/哈希漂移 → 阻断并调查 |
| R7 | **复权/分红/公司行动错误**（如 W27 000015 三笔分红、qfq 缓存变化、单位手/元不一致） | 中/高 | 原始价+权威 adj_factor 分离；公司行动独立事件表与公告证据；分红-净值-总收益对账；多源校验；旧 qfq 缓存仅兼容；回归用例 | 分红/复权对账不符 → 阻断该标的总收益/回测并人工复核 |
| R8 | **交易规则/费率数据缺失或被误用**（佣金/最低佣金/过户费/平台折扣/T+0/T+1/涨跌幅/限额） | 高/高 | 官方规则表+用户确认配置；未知=NULL阻断；不编造统一费率；两套模型严格隔离；与交割单样本核对；单元测试 | 用户无法提供关键费率/规则 → 成本模拟只输出情景/unknown，不给出精确回测结论 |
| R9 | **数据规模/性能与 SQLite 并发限制** | 中/中 | P0 聚焦 ETF/指数域，不把 35.6M 行并入规范库；原始大文件放磁盘、数据库存引用；按需要索引/分表/批处理；评估 WAL/备份；保留迁移 DuckDB/Postgres 的可能但不过度设计 | 查询/写入性能超阈值或并发冲突 → 评估分库/分析库/换存储引擎（后续专项） |
| R10 | **双库/旧模块兼容与迁移风险** | 中/中 | 规范库扩展向后兼容（IF NOT EXISTS/ADD COLUMN/不删旧数据/不重建表）；旧 `market_agent.db` 只读档案；旧 API 保持兼容；先备份+哈希对照+回滚脚本；W29+ 才实施 | 迁移校验失败/旧接口回归失败 → 回滚迁移，修复后再上线 |
| R11 | **合规/授权风险**（Tushare 个人非商业、AKShare 上游、交易所页面条款、商业内部使用、公告原文再分发） | 中/中 | P0-0 阅读并归档条款；默认个人研究、不公开再分发原始数据/不商业使用；商业方案合同明确；原始交易所公告尽量存引用/链接/哈希，避免违规传播；咨询法律/产品负责人 | 项目转向公开商业/分发 → 必须重新评估授权/采购商业合同 |
| R12 | **公告解析与生命周期误判**（合并/转型/更名/代码变更/暂停原因） | 中/高 | 规则+人工复核队列；强制证据 URL/公告 ID/置信度；未知状态保持 unknown；官方源优先；事件指纹去重；样本抽样验收 | 解析置信度低/日期矛盾/无公告 → 不发布为高置信事件，人工复核 |
| R13 | **质量规则误报导致业务长期阻塞或绕过** | 中/中 | 规则分级（阻断/警告）、豁免记录+到期复核、回归测试、试运行期只看不阻断（经批准后开启阻断）；不静默关闭规则 | 连续误报/阻塞 → 修订规则版本并复核，保留审计 |
| R14 | **范围膨胀/过度设计** | 中/中 | 严格 P0 范围（ETF/指数/生命周期/PIT/成本/质量），G 持仓/宏观全量/P 2 级数据后置；复用现有表，新增表控制在必要最小集合；不做实时交易/常驻服务 | 出现新增需求 → 产品负责人决定是否立项 P1/后续，不挤占 P0 |

---

## 十二、需要产品负责人确认的决策事项

> 以下事项需要用户/ChatGPT（产品负责人）确认或授权后才能进入 W29+ 实施；本报告不擅自决定。

| 编号 | 决策事项 | 可选项 | 本报告建议/默认 | 若不确认/延迟的影响 |
| --- | --- | --- | --- | --- |
| **D1** | **数据源预算与 Tushare 采购** | A. H0 免费方案（0 元）；B. H1 低成本（Tushare 2000/5000/8000 积分约 200～1000 元/年，需官方确认）；C. H2 商业（1 万～12 万+/年） | 先做 P0-0 验证；若关键退市/复权/份额能力属实，选 **B（5000 积分，必要升至 8000）**；暂不选 C | 无 Token/授权无法实测 Tushare 能力；只能先使用 H0 并承担更高缺失/断流风险；不能开展 P0-1 退市历史验证 |
| **D2** | **P0 ETF/指数基金 universe 范围** | 全量场内 ETF（股票/跨境/债券/黄金/商品/货币全部）vs 先做宽基/行业/跨境/黄金/债券排除货币/杠杆等 | 主数据收录全量 ETF（含退市）与研究/生命周期；策略可投资池再按产品规则排除货币/杠杆/复杂品种（具体列表需确认） | universe 定义不清会导致数量、覆盖率验收标准摆动；货币/债券 ETF 费率/交易规则不同 |
| **D3** | **历史回填的 PIT 可用性口径** | A. 只允许 A（上线后实时采集/官方时间戳）；B. 允许 B（官方规则推导保守可用时间）用于历史回测；C. 允许 C（第三方历史无发布时间+统一滞后假设）仅研究模式 | 默认：**strict_pit 仅 A + 经批准的 B；research_backtest 允许 B/C 并强制标注**；回填旧数据默认 C/D，不伪装 A | 若不允许 B/C，历史回测几乎无法使用旧回填数据，只能做前瞻验证；若放宽过宽则前视风险上升 |
| **D4** | **是否以 `fund_agent.db` 为 P0 规范主库、`market_agent.db` 冻结为只读广域研究档案** | A. 扩展 `fund_agent.db` 为主库（本方案建议）；B. 新建独立 P0 库；C. 改造 `market_agent.db` 为主库 | 选 **A**：复用 61 表/证据/回测结构，避免重复表；不迁移 35.6M 行 OTC 到规范主库；保留旧库只读 | 选 C 需重建大量表/迁移 2GB 数据风险高；选 B 增第三套库复杂度；未确认前 W29 不应改库 |
| **D5** | **用户实际交易费率/平台参数** | 提供券商名称/佣金率/最低佣金/免五情况/交割单；场外平台（支付宝/天天/其他）/账号申购折扣/A 或 C 份额偏好/赎回习惯 | 由用户提供并录入 `account_fee_schedule`（可脱敏，只保存参数+证据引用）；未提供时成本模型输出 unknown/情景，不得编造 | 无这些参数无法计算真实交易成本、最低佣金拖累与小资金可执行性；1万～5万回测只能给范围/待定 |
| **D6** | **PCF/IOPV/Level-2 的 P0 深度** | A. P0 仅收盘价/单位净值近似折溢价，不做 PCF 历史解析（PCF 作为 P1/可选）；B. P0 同步抓每日 PCF 并解析最小申赎/篮子/现金差额，IOPV 仍待商业/L2；C. 购买 SSEInfo/Level-2 获取官方 IOPV | 选 **A 起步**（交易所 PCF 官方页面作为权威参考与 P0-0 验证；每日最新 PCF 可后续扩展）；如策略需要盘中/一级市场才升级 B/C | 选 B/C 会显著增加 P0 工作量/成本；选 A 则无法做精确盘中 IOPV 折溢价与一级申赎套利研究（小资金二级市场 MVP 可接受） |
| **D7** | **质量门禁阈值/SLA/豁免权限** | 数据新鲜度 SLA（如 ETF 日线 T 日盘后或 T+1 早间）、跨源价差阈值、缺失率阈值、阻断/警告清单、谁可批准豁免 | 先按本报告 §8 规则草案，阻断级仅限 PIT/生命周期/重大异常/费率未知等；阈值与豁免流程在 W29 前由负责人确认；初期可“仅警告”试运行后开启阻断 | 未确认阈值无法验收质量门禁；过严可能误阻流水线，过松失去意义 |
| **D8** | **历史生命周期/合并/转型证据不足时的处理策略** | 未找到官方公告是否允许保留 unknown、是否接受仅用市场观测数据（tradestatus/行情停止）推断、人工复核资源投入 | 默认 **无官方/可靠证据保持 unknown，不用公告日/抓取日冒充生效日**；低置信事件进入人工复核清单；回测对 unknown 退出规则标注风险 | 若要求必须补齐所有清盘/合并历史才可在后续阶段推进，需额外数据源/人工投入与时间；否则明确接受缺口披露 |
| **D9** | **P0 是否只做 A/B/C/D/E/H/I/J 核心，G 持仓/宏观全量放 P1** | A. 按本报告 P0 范围（ETF/生命周期/PIT/成本/质量；E 最小补齐指数结构，G/P1）；B. P0 同时纳入全量持仓/宏观 | 选 **A**；G 持仓表和 E 宏观/P1 先设计不实施，以防范围膨胀 | 选 B 将显著增加 P0 工期和数据源费用（定期报告解析、宏观采购），可能拖延 ETF 核心底座 |
| **D10** | **W29+ 实施授权与验收签字** | 是否批准按 P0-0→P0-3a→P0-1→P0-2→P0-3b→P0-4→P0-5 顺序开发；是否要求独立评审/分阶段停止点；是否允许购买数据源 | 本轮仅交付设计，等待验收；建议按里程碑 M0～M5 分阶段验收后再进入下一阶段；未签字前不写业务代码/不改库 | 未确认则保持停止；任何提前开发都可能违反阶段约束或引入未经批准的数据采购 |

---

## 附录 A：来源清单与核实状态

### A.1 数据源官方链接（按正文引用）

| 来源 | 链接 | 本报告使用方式/核实状态 |
| --- | --- | --- |
| 上交所 ETF 申购赎回清单（PCF） | https://www.sse.com.cn/disclosure/fund/etflist/ | 官方页面链接；披露时间约交易日 08:30、字段以官方页面/公告为准（检索摘要与 AKShare 源码 URL 一致；W28 未批量下载，页面细节待复核） |
| 上交所 ETF 规模 | https://www.sse.com.cn/assortment/fund/etf/list/scale/ | AKShare 源码 docstring 指向该官方页面；本地源码显示可按 `STAT_DATE` 查询（历史最早范围待验证） |
| 上交所交易收费栏目/收费指引 | https://www.sse.com.cn/services/fee/sserules/ | 官方栏目；检索摘要显示 ETF 竞价经手费 0.004% 双向、大宗 0.002%、货币/债券 ETF 暂免（以官网最新原文/公告为准） |
| 深交所基金产品列表 | https://fund.szse.cn/marketdata/fundslist/index.html | AKShare 源码 docstring；官方列表字段（代码/简称/类别/上市日/份额/净值/管理人/托管人） |
| 深交所 ETF 规模日频 | https://www.szse.cn/market/fund/volume/etf/index.html | AKShare `fund_scale_daily_szse` docstring；本地源码显示接口 `https://www.szse.cn/api/report/ShowReport`、CATALOGID=scsj_fund_jjgm、单次日期范围≤6 个月 |
| 深交所 PCF/基金披露 | https://www.szse.cn/disclosure/fund/currency/index.html ；接口 `ShowReport` CATALOGID=`sgshqd`（见 AKShare 源码） | 本地源码显示深交所 PCF 公告索引/XML（`reportdocs.static.szse.cn/files/text/ETFDown/pcf_{code}_{date}.xml`）；官方页面真实性/条款待复核 |
| 上证所信息网络有限公司（SSEInfo） | https://www.sseinfo.com | 官方行情历史产品/价格检索摘要；需联系官方确认合同/覆盖/价格（页面细节待复核） |
| Tushare Pro 文档中心 | https://tushare.pro/document/2 ；`fund_daily`: https://tushare.pro/document/2?doc_id=127 ；`fund_adj`: https://tushare.pro/document/2?doc_id=199 ；权限中心：https://tushare.pro/weborder/#/permission | 官方文档中心/检索摘要；积分门槛、字段、更新频率与价格需登录/官方最新页面复核；协议禁止营利/转售/代开 |
| AKShare 官方文档/项目 | https://akshare.akfamily.xyz/ ；公募基金页：https://akshare.akfamily.xyz/data/fund/fund_public.html ；本地安装版本 1.20.36 源码 `akshare/fund/*.py` | 官方文档页检索摘要 + 本地源码（实际 URL/字段/参数）核实；GitHub MIT 许可；数据来源声明仅供研究、按原样提供 |
| Baostock | https://www.baostock.com | 官方知识库文档检索摘要（ETF 基础 status/outDate、日线自 2005-02-23、复权/交易状态）；页面逐页打开核验待复核；实际退市 ETF 行情需样本实测 |
| 证监会基金电子披露平台 | http://eid.csrc.gov.cn/fund | 官方披露平台；清算报告/定期报告/临时公告/ETF 公告权威源（页面检索接口/历史范围待验证） |
| 巨潮资讯网 | http://www.cninfo.com.cn | 指定信息披露平台；公告/定期报告/清算报告（检索接口/条款待验证） |
| 中国证券投资基金业协会 | https://www.amac.org.cn | 官网；产品查询以私募/资管为主，公募披露以 EID/巨潮/管理人官网为准（检索摘要） |
| 中国结算收费栏目 | http://www.chinaclear.cn/zdjs/fbzyls/service_tlist.shtml | 官方收费及代收税费一览表栏目；ETF 过户费/结算费以最新官方 PDF 为准（本报告未逐项复核） |
| 《公开募集证券投资基金信息披露管理办法》（证监会令第158号） | 中国证监会官网（法规可检索，2019-09-01 施行） | 检索摘要：第三条指定网站含证监会基金电子披露网站，第六条含清算报告/定期报告，定期报告时限（季报 15 工作日/半年报 60 日/年报 90 日，需以法规原文复核） |
| 《公开募集开放式证券投资基金流动性风险管理规定》（证监会公告〔2017〕12号） | 证监会官网历史链接 `http://www.csrc.gov.cn/pub/zjhpublic/zjh/201709/t20170901_322922.html`（旧版可能重定向）；2017-10-01 施行 | 第二十三条：除货币市场基金与 ETF 外，持续持有期少于 7 日的赎回费不低于 1.5% 并全额计入基金财产（官方/检索摘要） |
| 《中华人民共和国印花税法》（2021-06-10 通过，2022-07-01 施行） | 全国人大/国务院官方发布 | 第三条证券交易限于股票和以股票为基础的存托凭证，基金不属于该范围（ETF 不征证券交易印花税；以官方原文为准） |
| 上交所/深交所 ETF 业务实施细则/交易规则 | 上交所 ETF 专区 https://etf.sse.com.cn/ 与上交所规则栏目；深交所 https://www.szse.cn 规则栏目 | 检索摘要：100 份/整数倍买入、零碎卖出、价格最小变动 0.001 元、股票 ETF T+1/跨境/债券/商品/货币 T+0、涨跌幅 10%/20%、上交所/深交所经手费 0.004% 等；实施前须下载官方现行文本并写入规则表 |
| Wind / 东方财富 Choice / 同花顺 iFinD | https://www.wind.com.cn/ ；https://choice.eastmoney.com/ ；https://quantapi.eastmoney.com ；https://www.51ifind.com/ | 官方站点/产品介绍；未取得官方公开标价；第三方价格仅为预算感知，不作为报价；商业合同/试用需负责人决定 |

### A.2 本轮核实说明与未验证事项

- 本报告依据 W27 只读审计快照、W28 本地源码/数据库只读核查、以及公开官方页面检索摘要编写；**未调用任何数据源 API、未购买 Token、未安装依赖、未修改文件（除本报告）**。本轮曾尝试用自动浏览器逐页打开官方文档/交易所页面复核，但浏览器工具返回配额限制（429）未能完成，因此除本地 AKShare 源码可直接复核外，所有官方页面细节均以官方 URL + 检索摘要标注，**实施前必须以官方最新页面/合同/公告原文再次复核**，不能视为已经逐页实测。  
- 待验证清单：① Tushare 退市 ETF `fund_daily/fund_adj/fund_share/etf_share_size` 实际覆盖与最早日期、积分/价格/频次、协议细节；② Baostock 退市 ETF/清盘基金历史行情可取性、更新延迟、调用限流；③ AKShare/Eastmoney 对退市代码与 PCF 历史覆盖、反爬限流；④ 交易所/证监会/巨潮页面历史 PCF/公告的完整回溯范围、自动化条款；⑤ 中国结算最新 ETF 过户费/结算费与交易所最新收费指引原文；⑥ SSEInfo/Wind/Choice/iFinD 正式报价与合同覆盖；⑦ 用户实际券商佣金/最低佣金/平台申购折扣/份额持有期等参数；⑧ 正式库/市场库现有 `fund_fee_rules`/`fund_dividends` 等历史数据仍需在后续 P0 实施前做全量质量基线审计。  
- 若上述任一官方页面无法访问或内容与检索摘要不一致，以产品负责人/实施阶段取得的官方最新原文和合同为准，并更新规则表/设计。

## 附录 B：本轮只读与未修改声明

- W28 期间仅只读阅读代码/迁移/数据库元数据与公开网页资料；未修改任何业务代码、配置、数据库结构或数据、策略参数；未执行数据采集、未安装生产依赖、未部署服务；未进入 W29；仅新增本设计报告 `reports/W28_P0_DATA_FOUNDATION_DESIGN.md`。  
- 说明：2026-12-31 09:00 的正式库变化来自既有 Windows 计划任务 `JjAgentDailyPipeline`（非 W28 操作），已在 §1.2 如实记录。

## 附录 C：提交前最终汇报要点（对应用户要求）

| 最终汇报问题 | 本报告答案摘要 |
| --- | --- |
| 1. 研究了哪些数据源？ | 交易所官方（SSE/SZSE PCF/规模/公告/收费，SSEInfo 商业历史）、证监会 EID/巨潮/基金业协会、开源 AKShare/东方财富、Baostock、低成本 Tushare Pro、商业 Wind/Choice/iFinD、新浪等备用源；按官方链接/字段/覆盖/费用/限制/适合度横向比较（§3） |
| 2. 最推荐哪种 ETF 行情方案/为什么？ | **低成本混合方案 H1**：Tushare Pro（主候选，退市元数据/日线/复权/折溢价/份额齐全，参考约 200～1000 元/年，待官方确认）+ 交易所官方 PCF/份额/公告 + Baostock/AKShare 免费双源校验兜底；预算 0 时用 H0 免费方案；商业 H2 仅备选。因在低成本下同时覆盖退市/PIT 关键字段且多源可校验，商业源性价比不适合当前 1万～5万元阶段（§3） |
| 3. 如何补齐退市基金历史？ | 多源种子（Tushare status=D、Baostock status=0/outDate、交易所终止公告、EID/巨潮清算报告、正式样本 41 终止/63 终止份额）+ 按代码回填历史行情/净值 + 生命周期事件/状态区间/关系/身份历史表 + 回测 as-of universe 与终止退出规则 + 覆盖率对账；未获取到的必须有缺口清单（§4） |
| 4. 如何真正解决历史时点数据问题？ | 明确 `valid_time/published_at/ingested_at/revised_at` + `available_at`；A/B/C/D 可信等级与 strict/research 双模式；不把今天回填伪装历史可用；原始不可变+当前表+修订日志+批次哈希；as-of 查询 API 与回放测试；旧数据默认 C/D，严格 PIT 仅 A/批准 B（§5） |
| 5. 现有数据库应保留什么、改造什么？ | 保留 `fund_agent.db` 为规范主库并复用 61 表（A/B/C/D/E/F/I/J 大部分表），保留 `market_agent.db`（35.6M 场外净值）为只读广域研究档案；最小 ALTER 现有核心事实表加 PIT 字段；仅新增必要表（来源/原始/批次/修订/可用规则、生命周期/状态/关系/身份、ETF 份额、交易规则/账户费、P1 持仓/宏观等）；不重建大表/不删旧数据（§6） |
| 6. 真实交易成本模型如何设计？ | 场内 ETF 与场外指数基金两套完全独立模型；所有费率有可靠来源或 NULL/待用户确认，不编造统一费率；ETF 模型含佣金/最低佣金/经手费/印花税 0/过户费待官方核实/买卖价差/冲击/整手/涨跌幅/T+0/T+1/停牌；场外含申购费及平台折扣/赎回持有期阶梯/7 日 1.5% 下限/销售服务费/限额/确认到账/持有期；支持 1万～5万元资金可行性提示（§7） |
| 7. P0 最合理建设顺序？ | P0-0 数据源小样本验证 → P0-3a PIT 基础 schema/原始/规则 → P0-1 ETF 全量行情/池/份额 → P0-2 生命周期/退市历史 → P0-3b PIT 修订/快照/as-of API → P0-4 成本模型 → P0-5 质量门禁（保留用户 P0-1～P0-5 编号，P0-0/3a 为前置/拆分）说明理由见 §9 |
| 8. 免费/低成本/商业预算？ | 免费 H0：0 元采购；低成本 H1：约 200～1,000 元/年（Tushare 积分参考，需官方确认；推荐）；商业 H2：SSEInfo 1 万～12 万/年、Wind/Choice/iFinD 约数万元/年（需官方报价，不推荐现阶段）；内部开发约 21～37 人日粗略估算非承诺（§9/§10） |
| 9. 哪些事项需产品负责人决定？ | D1 预算与采购、D2 ETF universe 范围、D3 PIT 回填可用口径、D4 主库选择/旧库处置、D5 券商与平台费率参数、D6 PCF/IOPV 深度、D7 质量阈值/SLA/豁免、D8 生命周期证据不足策略、D9 P0 边界/持仓宏观 P1、D10 W29+ 实施授权与验收签字（§12） |
