# 阶段 3B-9.11 系统能力缺口分析

- 审计日期：2026-12-17
- 基线 HEAD：`65bd1d5fd8d9963b6d80aa42bbdda82fa5d60817`
- 配套主报告：`reports/phase3B9_11_system_audit.md`
- 状态口径：DONE / PARTIAL / UNVERIFIED / MISSING / BLOCKED；总数 65 项 = 2 DONE + 50 PARTIAL + 2 UNVERIFIED + 9 MISSING + 2 BLOCKED。
- 本文只记录缺口与优先级，不修复任何代码、不推进门禁。

## 1. 缺口总览

| 维度 | 数量 | 主要含义 |
|---|---:|---|
| 尚未实现（MISSING） | 9 | 场外趋势、评分、基金筛选/排序/信号、组合分析、资金分配、每日/组合报告 |
| 已实现但端到端验证不足（UNVERIFIED） | 2 | 样本外验证全链、定时任务长期稳定性 |
| 已实现但存在明确缺口或高风险缺陷（PARTIAL） | 50 | 采集、治理、指标、回测、基准、研报、入口、运维均有短板 |
| 被数据/外部证据阻塞（BLOCKED） | 2 | 官方发布时间、历史可知时点及正式回测/排名 |
| 真正达到当前验收定义（DONE） | 2 | 仅为回测数学指标内核、数据不足显式降级 |

**一句话：系统离“可以实际辅助场外基金投资决策”的距离，不是再加一个页面或一个评分公式，而是先把数据口径、时点语义、核心计算、可重放性与测试隔离做可信，再补场外决策链。**

## 2. 尚未实现的功能（MISSING）

| 编号 | 缺口 | 现状与代码证据 | 对实际投资决策的影响 | 优先级 |
|---|---|---|---|---:|
| C5 | 场外基金趋势分析 | 趋势/均线/RSI 只在 ETF `app/quant/trend.py:41`、`momentum.py:42,62`；场外 `app/fund/research` 无趋势函数 | 无法判断场外基金当前处于上行/下行/震荡阶段，只能用区间收益与稳定性描述 | P1 |
| C9 | 基金评分与计算依据 | 仅五维评分设计；`tests/test_3b5_0_research_framework.py::test_scoring_design_only` 断言 `design_only`；证据等级 A/B/C/D 只表示证据强弱，不是优劣评分 | 不能按统一规则对基金打分、解释权重或验证评分是否有效；不能输出“优选基金” | P2（评分须在 P0/P1 数据与回测可信后） |
| E1 | 基金筛选 | `research --list/--code/--all` 只研究；无按类型、回撤、费率、风险、期限筛选 | 用户不能按自己的约束缩小候选池 | P2 |
| E2 | 候选基金排序 | `/api/indicators/ranking` 是 ETF 指标排名（`app/main.py:246-275`）；场外 `engine.py:404-466` 明示 `ranking_generated=False`；测试 `test_peer_never_ranking` | 没有场外候选排序；任何“推荐排名”都只能冒充 | P2 |
| E3 | 买入/持有/观察/卖出信号 | `app/fund/research/__init__.py:3` 明确“不排名、不出信号”；`ma_trend` 只是 ETF 回测目标权重；`app/agent` 为空 | 用户得不到当前动作建议或状态转换条件；系统只是研究材料 | P2（依赖 P1 可验证的策略/回测） |
| E5 | 基金组合分析 | 只有 ETF 回测账本/归因；无用户持仓/自选、相关性、集中度、风格暴露、组合回撤 | 无法回答“我手里的基金组合风险大不大、是否重复配置” | P2 |
| E6 | 资金分配建议 | 无仓位建议、定投/止盈/再平衡、现金比例或风险预算 | 无法回答“每只买多少、何时加/减、留多少现金” | P2（必须先有可信风险模型） |
| F1 | 每日分析报告 | 无基金日报生成器；DSH 任务仅采集前瞻数据，Prompt 不产出日报；仓库无日报模块 | 用户每天得不到自动可读的总结、变化、风险提示；当前只有原始数据/手动研报 | P2 |
| F4 | 组合报告 | 无用户组合报告；仅 ETF 回测/验证报告 | 无法按用户实际持仓输出组合层面报告 | P2 |

缺失功能不能简单用“先写几个规则/阈值”填上：没有可信 PIT 数据、场外回测和风险模型时，提前加信号、评分、资金分配只会把不可靠假设包装成建议。

## 3. 已实现但未充分验证，或已确认存在缺陷（UNVERIFIED / PARTIAL）

### 3.1 UNVERIFIED：先补验证，不能宣称完成

| 编号 | 能力 | 已有实现 | 为什么未达 DONE | 优先级 |
|---|---|---|---|---:|
| D9 | 样本外验证（OOS） | `app/validation/runner.py:423-453` 样本内网格选优后仅一次样本外；`:465-515` Walk-Forward 训练/测试分窗；`split.py`、`walkforward.py`、`select_best_param` | 单测只覆盖切分/选参数；`tests/test_final_acceptance.py:384-575` mock 了 `_run_validation_unlocked`，未发现完整真实行情的当前端到端回归；库内 64 条历史验证（60 成功/4 失败）混有会计/证据版本变化且是 ETF，不是场外基金，也不证明当前口径可重复 | P1 |
| G8 | 定时任务稳定性 | 平台 `schedule_list`：1 个 active 工作日 23:00 Prompt 任务；历史 3 个一次性任务 ended | 任务实体在 DSH 平台而非仓库；靠 Prompt 防重复、查交易日；无代码级重试/告警/会话失效测试；不能从静态配置证明长期稳定 | P1（先观测/补运维证据，不影响现有采集照常运行） |

### 3.2 PARTIAL：数据采集与治理（A/B）

| 缺口 | 代码/运行证据 | 决策影响 | 风险 | 优先级 |
|---|---|---|---:|---:|
| 主库场外净值采集不是持续增量 | `ingest_user_funds/_impl.py:465-496` 已存在即 `ALREADY_PRESENT`，不刷新；库内 245,656 行、最大日期 2026-11-23，落后前瞻 2026-12-16，`daily_return` 非空 0 | 用主库分析会看到“过期基金”；新净值只在隔离的前瞻文件里，不进研究/回测 | 高 | P0 |
| 主采集缺原始响应归档 | 仅 `forward_observation/store.py:35-53` 保存 bin+meta；`ingest.py`、`ingest_3b4_2/4`、`index_ingest.py` 仅存归一化结果/摘要 | 审计无法回放后来变化的来源数据，无法证明数值对应哪次响应 | 高 | P0 |
| 同源更新可破坏历史字段 | `repo_base.py:57-64` 同源允许覆盖；`repo_nav.py:53-64` 直接 UPDATE；测试只验幂等/原子回滚，未验 `acc_nav` 由有值变 NULL 的版本保护 | 一次接口短缺会让历史累计净值变成空，导致收益/回撤缺口或结果变化 | 高 | P0 |
| 清洗规则接受异常浮点 | `normalize.to_float` 放行 ±inf；`_impl.py:690-724` 非正值照写；DB CHECK 无非负/有限约束；前瞻另设 `>0` 规则 | 污染净值/收益/波动/回撤，可能产出 NaN/inf 或失真年化 | 高 | P0 |
| 缺口阈值与静默吞异常 | `_impl.py:293-359` 仅 >15 自然日缺口入表；`:233-244` 分红抓取异常返回空；acc-only 日期被丢 | 较短连续缺失或分红失败不被发现，错误显示“数据完整/无分红” | 中高 | P0/P1 |
| 分类与基础字段不完整 | 41/120 `fund_master.fund_type_l1` 为空；场内 ETF 拦截仅两个前缀（`classification.py:86,198-204`）；`needs_review` 未闭合 | 基金类型/同类组错误，比较对象错配；ETF 误入场外研究 | 中高 | P1 |
| 原始重复日期不告警 | user/旧 ingest 用 dict 合并，不记录冲突；只有 DB PK 去重；无重复冲突统计测试 | 同日期两个不同净值会静默只留一个，无法发现源异常 | 中 | P1 |
| 时间记录/规模日期语义不可靠 | `repo_base.now_iso` 本地 naive；`ingest_3b4_4.py:151,252,311` 硬编码；`ingest.py:455-464` 缺报告期用当天 | 回测/审计时可能把抓取日当披露日/报告期末，引发前视或错配 | 高 | P0 |
| 前瞻观察原型局限 | `store.py:89-96` 仅固定日期阈值；`:67-96` 整文件写无锁/非原子；5 只样本仅手工或平台 Prompt；`published_at` 字段不存在 | 不能把原型当正式数据源；并发可能丢历史；未来日期数据可被误标 FORWARD | 中高 | P0/P1（数据契约与并发保护） |

### 3.3 PARTIAL：基金分析（C）

| 缺口 | 代码/运行证据 | 决策影响 | 风险 | 优先级 |
|---|---|---|---:|---:|
| 自然日周年窗口错杀正常基金 | `indicators.py:75-98` 端点必须精确命中；真实样本 `reports/phase3B5_1_sample_run.json` 11/11 净值型 `ret_36m` 因 2023-11-19 周日 `insufficient_data`；测试 `test_window_missing_endpoint_returns_insufficient` 固化 | 用户看到“长期收益不可算”，实际是规则错；长周期筛选/比较被系统性排除 | 高 | P0 |
| `acc_nav` 是否可作总回报未强制执行 | `data_access.py:180` 计算 `acc_usable_as_total_return`；`engine.py:65` 仅输出；`indicators.py:604-624` 无条件 `acc_nav` 当代理，且注释与 `nav_view.py:6-9` 矛盾 | 收益、年化、波动、回撤、夏普/同类比较都建立在未验证的总回报口径上；可能高估/低估 | 高 | P0 |
| 非正 `acc_nav` 可绕过回撤降级 | `indicators.py:324-361` 分段时跳过非正 acc，`degraded` 只由 gaps/nulls 决定；`quality.py` 只查非正 unit；测试未覆盖 | 内部 acc 为 0/负时回撤或波动可能低估且仍标完整/高等级 | 高 | P0 |
| 常规风险调整收益不可用，相关测试为空断言 | 无可靠无风险利率，`grade_sharpe` 判 D；`test_sharpe_never_zero_filled` 用字面量替代真实报告输出 | 用户拿不到可比较的 Sharpe/Sortino；现有“无 0 填充”测试不能防止真实回归 | 中高 | P1（先补真实无风险利率来源再谈指标） |
| 同类比较与代表份额不一致 | `engine.py:185-218` 选净值最多/主份额；`practical_report.py:245` 取 `base["reports"][0]`；`peer_engine.py:86-90,136-145` 取每个 fund_id 首个 entry | A/C 多份额基金可能拿无数据或次优份额评级，并在同类比较中被错误排除 | 中高 | P0/P1 |
| 货基短历史/缺口被当完整 | `indicators.py:722-729` 只要求切片非空；`engine.py:23-25` 货基行数>0 即 A；测试用 800 连续日 | 短序列也显示“近1年/近3年 ok”，收益年化与准入失真 | 中 | P1 |
| 风格、趋势、经理/持仓、评分不足 | 风格无实现；趋势仅 ETF；经理 21 行/9 只且研报不读；持仓无表；评分仅设计 | 无法做风格暴露、经理稳定性/持仓变化、综合评分等深度判断 | 中高 | P1/P2 分阶段 |
| TR 累计/年化跨缺口 | `tr_history_quality.py:827-849` 对剩余 returns 直接连乘/按条数年化；`audit_candidate` 在有 blocked 时仍可产出受限累计；门禁/质量等级非强约束 | 跨缺口累计收益和年化失真；审计原型结果可能被误当全收益序列 | 高 | P0/P1（TR 未接入正式引擎，先隔离原型输出） |

### 3.4 PARTIAL：策略与回测（D）

| 缺口 | 代码/运行证据 | 决策影响 | 风险 | 优先级 |
|---|---|---|---:|---:|
| 回测仅场内 ETF，无场外申赎模型 | `app/backtest/data.py:45-70` 只查 `etf_daily_prices`；`costs.py` 只有 ETF 交易费；`app/backtest`、`app/validation` 对 `fund_nav_daily`/申赎费/确认周期 0 引用 | 无法验证支付宝场外基金的真实持有体验；ETF T+1 与场外未知价、T+1/T+2 份额确认、赎回费阶梯完全不同，结果不可外推 | 高 | P1（P0 清理后核心开发） |
| 三门禁不被生产路径消费 | `overall_gate`/`gate_state` 硬编码 False；app 生产代码无引用；`run_backtest.py`、`run_validation.py` 不检查；API 直接返回历史 507 条回测 | 用户可能把历史 `formal_valuation=true` 的 ETF 回测当正式评价；门禁 false 没有实际阻断力 | 高 | P0 |
| 基准跨缺口当单日收益 | `benchmark_engine/engine.py:126-184`；15 个 composite 全 incomplete/not reproducible；10 个 index 的 return_basis 全 unknown | 基准收益、超额收益、跟踪质量都可能虚高/失真 | 高 | P0 |
| 基准证据/版本绑定不严 | `basis.py:87-142` 不校验 `evidence_source`/`evidence_level`；`evidence.validate_basis_evidence` 无调用；`loader.build_versions` 未赋 `db_version_id` 使结构化成分匹配失效；`timeline.py:88-107,274-294` unknown 状态仍可算确定覆盖 | 后续迁移/接数据后，错误版本或未验证口径可进入计算而不被阻断 | 高 | P0/P1 |
| 参数哈希/重放不保真 | `engine.py:82-115` 只含 strategy name/version，不含 ma_window；`run_backtest.py:47-63` 不写 `strategy_params`；库内 474/474 `ma_trend` 配置无 ma_window；`replay/runner.py:134-137` 明确拒绝缺参重放 | 同一 input_hash 可能对应不同均线参数；历史回测无法忠实重放/审计 | 高 | P0 |
| 账本对账与验证口径冲突 | `portfolio.py:424-427` 总资产含 `dividend_receivable`；`metrics.py:377-395` 只按 cash+market_value 与无分红现金推演；按应收设计时必报不一致；`validation/runner.py:147-166` 又硬编码 `reconciliation_ok=None`，不因对账失败中止 | 有现金分红的组合可能被误判帐不平，或反之验证层根本不拦截；用户看到的总资产/收益不一致 | 高 | P0 |
| 公司行为公告可知时间未约束 | `corporate_actions.py:505-549` 仅按 ex/effective date，未用 `announcement_date`；`engine.py:771-773` 应用事件不看公告可知日 | 可能用回测日尚未公告的分红/拆分影响持仓和现金，构成前视 | 高 | P0 |
| 交易规则细节错误 | `config.py:103-105` 只对 588 给 20%，159915 等按 10%；`engine.py:792-800` 缺行情订单不执行 max_defer_days；`buy_and_hold.py:16-18` 部分成交后不补仓；`engine.py:637-641` 负权重检查失效 | 成交可能性/成本/仓位失真，回测高估或低估策略表现 | 中高 | P0/P1 |
| 幸存者偏差与指标快照未防护 | `backtest/data.py:40-42` 只读当前 `etf_pool`；`research_3b2_candidates.py:659-662` 自承幸存者偏差；`data.py:135-142` `indicator_snapshot_ids` 无调用 | 回测池使用“今天还活着的 ETF”，历史收益高估；指标与价格快照可能不匹配 | 高 | P1 |
| OOS/WF 端到端验证缺失 | 见 3.1 D9 | 不能证明验证框架可复现、无泄漏、可用于策略筛选 | 中高 | P1 |

### 3.5 PARTIAL：报告、决策与工程（E/F/G）

| 缺口 | 代码/运行证据 | 决策影响 | 风险 | 优先级 |
|---|---|---|---:|---:|
| 无场外产品入口/Agent 空壳 | `app/agent`、`app/api` 仅 docstring；`main.py` 只有 ETF 路由；dashboard 仅 ETF 页面；`practical_report` 仅 tests 调用 | 非技术用户无法使用场外研究；也无 API 给上层产品/Agent | 中高 | P2 |
| 详情研报信息在 Markdown 丢失 | JSON 第7节有 annualized/risk/risk_adjusted/stability，Markdown `:501-525` 只输出收益表；测试只验章节/部分键存在，不验数值渲染完整 | 用户看报告无法评估风险调整表现、波动、回撤，易只看收益 | P1/P2（展示正确性先修） |
| 基准结果被实用研报丢弃 | `engine.analyze_by_code` 返回 `benchmark_compute`；`practical_report.py:277-401` 重建 doc 未复制；`integration.attach_to_report` 无调用 | 用户看不到基准/超额/跟踪状态，只看到单基金孤立指标 | P1 |
| 研报历史不落库 | `practical_report` 无 report_id/落库；`research/__main__.py:45-47` `--json` 覆盖 | 无法追溯昨日/上周结论变化、无法复盘 | P2 |
| 操作入口分散与配置不足 | FastAPI/Streamlit/多脚本/两套 CLI；`config.py` 仅 env/路径/整数解析；无用户偏好/风险约束；无配置测试 | 用户难以发现场外功能，参数易错配 | P2 |
| 测试与工程护栏 | 以下 3.6 | 可能误改正式库或掩盖回归，交付可信度低 | 高 | P0 |
| 缺 CI/部署/恢复演练 | 无 CI 配置；无 restore 工具/演练单测；`backup_database`/package 仅做备份与完整性检查 | 故障后不能证明可恢复；回归依赖人工 | 中 | P1/P3 |

### 3.6 工程护栏的具体问题（P0）

1. `tests/test_3b6_2_3_0_3_h30184_repair.py:206-222::test_transaction_rollback_on_wrong_scope`：以可写连接打开 `data/fund_agent.db`，执行 `UPDATE index_daily ... WHERE trade_date='NOT_EXIST'` 依赖回滚。违反 `AGENTS.md` 的“测试只用临时 SQLite”。本轮未执行。
2. `tests/test_3b6_2_3_2_1_1_calendar_fix.py:212-236::test_szse_month_vs_day_cross_check`：真实 `urlopen` 外网请求；默认套件不是离线可重复。未执行。
3. `tests/conftest.py:11-18` 生产库守卫只比 mtime/size，不是内容哈希；并发/异常/UPDATE 回滚等情况下不足以证明数据库未动。
4. `tests/test_3b5_5_quality_framework.py:232-240::test_sharpe_never_zero_filled`：`build_practical_report(...) and {...}` 永远返回后面的字面量，未验证实际报告 Sharpe。
5. 历史 `2 failed` 在当前全量安全套件中未复现（本轮 4591 passed）；说明存在环境/顺序敏感性，根因未定位；不能以“当前通过”掩盖风险。

## 4. 被数据或外部证据条件阻塞的功能（BLOCKED）

### 4.1 官方发布时间 `published_at`（X1，BLOCKED）

- 证据：`app/fund/forward_observation/sources.py:26-58` 仅第三方 L4（东方财富两个端点）可用；嘉实官方历史净值查询需 Thinkive 签名会话，不逆向、不绕过，标 `SOURCE_BLOCKED`。
- 运行：26 个归档 meta 全部为第三方端点；`registry.json` 无 `published_at` 字段；`index_publication_calendar` 0 行。
- 影响：只能证明系统首次成功取得时间（`first_observed_at`）不晚于某时刻；不能证明官方实际发布时间，不能用它做发布时点前/后的精确切分，不能宣称“发布即可交易”。
- 解除条件：获得合法授权/官方公开接口或权威披露留痕，能保留原始证据与发布时间；在此之前保持 0 条与 UNKNOWN，不能用 `first_observed_at` 替代。

### 4.2 历史可知时点、正式回测/排名（X2，BLOCKED）

- 证据：23,435 条历史基线都为 `HISTORICAL_BASELINE`、`forward_observation_eligible=false`，没有逐条历史可知时间；`git` 证据与既有报告确认 19,310 条旧 pingzhong 键是旧时区解释口径（日期可能早一天），不得假装修正为已知 PIT；`index_master` 10/10 `return_basis=unknown`；15/15 composite 不完整/不可复现。
- 影响：任何用历史净值/指数收益做的场外回测、排名、策略结论，只能是研究假设，不能声称真实可交易、无前视或可复现。
- 附加限制：即使未来补齐 PIT，当前场外回测层本身也缺失（D1-D6），需分别解除“数据阻塞”与“代码缺口”，不可混为一谈。
- 解除条件：先建立逐条可知时间与版本证据；建立场外申赎/费用/确认模型；在独立验证中证明无未来数据使用；门禁评审通过前保持 `False`。

### 4.3 其他受数据条件限制的子项（已计入 PARTIAL 而非单独 BLOCKED）

- 基准：10/10 指数 `return_basis` 未知，15/15 composite 不完整、不可复现（D7）。
- 费用：`fund_fee_rules` 缺赎回费阶梯证据，质量记录明确标 `missing`；不能用行业平均值伪造（D5）。
- 经理/规模：经理任期多为 UNKNOWN；规模仅 8 只基金覆盖 683 行，不能外推到全样本（C8/A1）。
- 常规 Sharpe：无可靠无风险利率数据，已按 D 级降级；不得 0 填充（C4）。

## 5. 对实际投资决策的影响

| 用户真正要问的问题 | 系统当前能否给出可信回答 | 证据与原因 |
|---|---|---|
| 这只基金长期收益、波动、最大回撤怎么样？ | 部分能，但可能不可算或失真 | 有指标实现与降级；但 11/11 净值样本 `ret_36m` 被自然日端点错杀；`acc_nav` 总回报代理未强制执行；非正 acc 回撤可漏检 |
| 同类基金谁更好？ | 不能给出可靠答案 | 仅描述性 peer，`ranking_generated=False`；代表份额不一致；`acc_nav` 口径不一致；无场外排名 |
| 现在应买入、持有、观察还是卖出？ | 不能 | 无信号层、无 Agent、无经校准的可信回测；三门禁 false |
| 买入后可能亏多少、收益来自哪？ | 对 ETF 沙盒部分可看历史模拟；对场外基金不能 | 场外无回测；ETF 有回测内核但无 PIT/幸存者偏差防护、基准/对账缺陷；不能当作真实未来风险 |
| 我该买多少、如何配置？ | 不能 | 无用户组合、无资金分配、无风险预算、无场外交易模型 |
| 报告/数据可信到什么程度？ | 能部分说明 | 证据等级、数据质量状态、显式不可算；但报告未接通 UI，markdown 丢字段，且 P0 计算/数据缺陷会污染结论 |

**结论：现阶段系统最多可作为研究与尽调辅助材料，并必须随结论显示“不可算/证据不足/门禁关闭”的限制；不能用于真实资金的买卖、仓位或基金排名决策。**

## 6. 风险登记与优先级（摘要）

| 优先级 | 风险编号 | 风险/缺口 | 风险等级 | 最小处置方向（不属本轮改动） |
|---|---|---|---:|---|
| P0 | R1 | 测试可直写正式库、真实网络请求进入默认套件、守卫只比 mtime/size | 高 | 全部改为 temp_db/临时副本；禁默认外网；生产库哈希+只读连接守卫；补 CI 门禁 |
| P0 | R2 | 主库不刷新、同源覆盖可 NULL 化、清洗接受 inf/非正、无原响应归档、时间语义错误 | 高 | 增量更新路径、版本化写入（禁破坏旧值）、有限正数校验、原始响应归档、抓取/观察/披露三时间分离 |
| P0 | R3 | 总回报口径未成立（acc_nav 代理未强制、注释矛盾）、风险调整无可靠无风险利率 | 高 | 明确并文档化总回报定义；可用性标记强制校验；无数据时显式 D/NA；禁止“含分红再投资”错误说明 |
| P0 | R4 | 周年窗口错杀、非正 acc 漏检、代表份额错选、TR 累计跨缺口、基准跨缺口 | 高 | 以交易日/可证明端点重定义窗口；gap 分段与强制降级；统一代表份额选择；基准与 TR 阻断跨缺口 |
| P0 | R5 | 门禁不被执行、reconcile 与应收分红冲突、验证硬编码 reconciliation_ok=None、formal_valuation 标签误导 | 高 | 生产路径显式 guard；对账现金/应收建模一致；事实求是标注历史回测口径；不得伪造 reconciliation |
| P0 | R6 | 参数哈希不含 ma_window、474 条历史运行无参数、159915 等交易规则错误 | 高 | 参数进 config/hash/storage；无法重放的旧运行标不可重放；修正规则并补边界测试 |
| P1 | R7 | 场外回测/申赎/费用模型完全缺失；ETF 回测不可外推到支付宝场外基金 | 高 | 单独建场外净值申赎回测原型，保持三不被放行，待 PIT 证据齐后再评审 |
| P1 | R8 | 基准证据/版本校验缺口、TR 未接入正式引擎、同类/研究指标真实数据覆盖不足 | 中高 | 基准证据等级硬校验、版本绑定修复；TR 隔离；补真实样本/端到端测试 |
| P1 | R9 | 趋势/风格/持仓/经理覆盖不足；样本外验证无端到端回归；调度稳定性未验证 | 中 | 先补数据与测试，不急于加评分/信号 |
| P2 | R10 | 无产品入口/日报/对比/组合报告/报告历史/用户配置；非技术用户不可用 | 中 | P0/P1 完成后接 CLI/API/Streamlit 与报告历史 |
| P2 | R11 | 无筛选/排序/信号/组合/资金分配；评分仅设计 | 中高（对最终目标） | 在可信数据与回测上分阶段实现，禁止提前包装“建议” |
| P3 | R12 | 空壳/未接入模块、临时目录、无 CI/恢复演练、性能/可维护性 | 低到中 | 清理、补 restore 演练、CI、轻量重构与性能评估 |

## 7. 前 10 个问题（与主报告一致，按优先级排序）

1. 场外基金核心投资链未建立；回测/验证只服务场内 ETF（`app/backtest/data.py:45-70`；场外申赎/费用 0 引用）。
2. 历史 PIT 与总回报口径未成立：`published_at` 0、历史基线 23,435 条无 historical known time、`daily_return` 全空、`acc_nav` 代理未强制且注释矛盾。
3. 三门禁仅说明性常量，无生产调用；历史回测带 `formal_valuation=true` 且验证层 `reconciliation_ok=None`。
4. 自然日周年窗口错杀正常基金：11/11 净值型样本 `ret_36m` 不可算（`indicators.py:75-98`；真实样本 JSON）。
5. 实用研报选错份额、丢 `benchmark_compute`、Markdown 第7节漏年化/风险/风险调整/稳定性，且无生产入口。
6. 基准跨缺口当单日收益；15/15 composite incomplete/not reproducible，指数口径全 unknown。
7. TR 累计/年化跨阻断缺口连乘（`tr_history_quality.py:827-849`），且质量/门禁不强制。
8. 主库停滞（最大 11-23）、已存在基金不刷新、同源覆盖可 NULL 化、清洗不拒 inf/非正、主采集无原响应归档、规模日期 fallback。
9. 回测哈希不含 ma_window，474/474 `ma_trend` 运行无法重放；reconcile 与分红应收冲突；159915 等涨跌幅/订单延期/补仓等交易规则缺陷。
10. 测试护栏不安全（直写正式库用例、真实外网用例、mtime/size 守卫、空断言 Sharpe）；同时 Agent/API 空壳、基金 UI/日报/信号/组合/资金分配缺失，用户无法实际使用。

（完）
