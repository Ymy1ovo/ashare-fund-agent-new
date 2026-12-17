# 阶段 3B-9.11 系统端到端能力盘点与第一轮全面审计

- 审计日期：2026-12-17（Asia/Shanghai）
- 审计基线：`65bd1d5fd8d9963b6d80aa42bbdda82fa5d60817`（`main`，3B-9.10.1 文档口径修正后）
- 审计性质：只读代码、测试、配置、只读数据库统计与现有平台任务配置检查；未采集、未改业务代码、未改正式数据库、未改定时任务。
- 统计单位：63 个任务清单子项 + 2 个跨层数据时点阻塞项 = **65 个审计项**。

## 1. 结论摘要

**整体成熟度：研究/数据验证型原型，尚未形成可辅助真实资金投资的决策系统。**

1. 系统已有两条基本分离的链路：
   - **场内 ETF 链路**：ETF 行情 → 量化指标（3 个计算版本）→ ETF 回测 → 验证（网格/样本外/滚动/压力）→ SQLite 历史 → FastAPI 与 Streamlit 展示。工程原型相对完整，但只服务场内 ETF。
   - **场外基金链路**：基金主数据/净值采集 → 只读研究指标与证据分级 → 实用研报（未接入产品入口）→ 基准/全收益/TR 审计原型；另有独立的 5 只基金前瞻观察文件系统原型。该链路尚未闭环到决策与交互。
2. 三项业务门禁当前仍全部为 `False`。更重要的是：在 `app/` 内未发现任何生产执行路径读取或执行这三项门禁；它们目前是说明性常量，不是运行时强制拦截器。
3. 系统目前能回答“数据有什么、质量到什么程度、哪些指标不可算、证据强度如何、有哪些已知局限”；**不能可靠回答“买哪只、何时买/卖、买多少、持有到何时、置信度多少”**。
4. 本轮建议进入下一阶段开发，但只能进入**受控的 P0 数据正确性与核心口径修复阶段**；不建议上线实盘辅助、不建议开启任何业务门禁、不建议声称已有可交易的真实场外回测。

### 1.1 状态数量

| 状态 | 数量 |
|---|---:|
| DONE | 2 |
| PARTIAL | 50 |
| UNVERIFIED | 2 |
| MISSING | 9 |
| BLOCKED | 2 |
| **合计** | **65** |

仅有的两个 DONE 均有明确限定：

- `D8 回撤和风险指标`：场内 ETF 回测的数学指标内核有独立手算单测；不代表账本对账或真实业务链已通过验收。
- `E8 数据不足时的降级处理`：净值和研报链路对不可算指标能显式返回 `unavailable`/`insufficient_data`/D/NA；不代表其他正确性缺陷不存在。

## 2. 审计范围、方法与证据基线

### 2.1 做了什么

- 阅读项目级 `AGENTS.md`、`app/`（134 个 `.py`，约 35,192 行）、`tests/`（143 个测试文件）、`scripts/` 入口、`dashboard/`、配置与迁移代码的重点链路。
- 只读查询 `data/fund_agent.db`（SQLite URI `mode=ro`）：表结构、关键行数、分布、历史回测/验证记录。
- 只读核对 `data/forward_observation/registry.json`、全部 26 个归档 `.bin` 与 `.meta.json` 的 SHA256 一致性。
- 只读查看 DSH 平台当前任务列表（`schedule_list`），仅核对配置，不触发任务、不修改任务。
- 执行测试：3B-9.9 专项、此前历史失败两项、以及排除 2 个非隔离用例后的全量套件。详见第 6 节。
- 产出本报告、缺口分析和开发路线图；证据日志保存在 `reports/evidence/phase3B9_11/`。

### 2.2 没有做什么（验证边界）

- 未重新运行任何真实采集（避免新增请求与写入）；未访问官方签名接口，未逆向、未绕过鉴权。
- 未写入 `fund_nav_daily`、未写 `daily_return`、未改 `registry.json` 或任何 `.bin`/`.meta.json`。
- 未逐行读完 35,000+ 行代码、182 个脚本与全部历史报告；主要结论来自已点的核心调用链、关键实现和测试证据。未被点的辅助脚本/历史材料不作为“已验证”。
- 未做在线数据源当前可用性实测；数据源结论来自注册表、源码、数据库来源字段与现有归档证据。
- 未验证 DSH 调度器未来长期可靠性、失败重试与告警能力；只确认当前配置状态。

### 2.3 审计起止指纹（只读）

| 项目 | 审计前 | 测试后 |
|---|---|---|
| 数据库 SHA256 | `e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b` | 同左 |
| 文件大小 | 401,461,248 字节 | 同左 |
| `PRAGMA integrity_check` | `ok` | 同左 |
| `PRAGMA foreign_key_check` | 0 条违规 | 同左 |
| `fund_nav_daily.daily_return` 非空 | 0 | 同左 |
| `acc_nav` 缺失（净值型） | 83 | 同左 |
| 正式库 mtime | 2026-12-01T01:09:24Z | 同左 |

对前后 JSON 的 45 个共同字段做完整比较：**0 项变化**。测试执行期间正式库未被修改。

### 2.4 正式库与前瞻观察关键事实（只读统计）

| 事实 | 数值/状态 |
|---|---:|
| `fund_master` / `fund_share_classes` | 120 / 149 |
| `fund_nav_daily` 总行数 | 245,656 |
| 其中 `net_value` / `money_yield` | 214,466 / 31,190 |
| 有净值数据的份额数 | 86 |
| 净值日期范围 | 2001-12-18 ~ **2026-11-23** |
| `fund_nav_daily.daily_return` 非空 | **0** |
| `fund_data_quality` | 34 条：`ok` 5、`missing` 26、`warning` 3 |
| `fund_manager_history` / `fund_aum_history` | 21 行/9 只基金；683 行/8 只基金 |
| `fund_fee_rules` | 90 条（无赎回费阶梯证据，质量记录明确标缺失） |
| `index_master` | 10 只，`return_basis` 全部 `unknown` |
| `index_publication_calendar` | **0** |
| `benchmark_composite` | 15 条，`is_complete=0` 且 `is_reproducible=0` 共 15/15 |
| `backtest_runs` / `backtest_trades` | 507 / 26,100 |
| `validation_runs` | 64（成功 60、失败 4） |
| `etf_indicator_daily` | 350,292 行，3 个计算版本均为 116,764 行 |
| 前瞻注册表 `registry.json` | 23,452 键 |
| 其中 `HISTORICAL_BASELINE` / `FORWARD` | 23,435 / **17** |
| 前瞻日期分布 | 12-12:1、12-13:1、12-14:5、12-15:5、12-16:5 |
| 按基金前瞻数 | 050002:3、000051:3、000001:3、000005:3、000198:5 |
| 归档 `.bin` | 26 个（12-11:6、12-12:5、12-14:5、12-15:5、12-16:5） |
| 归档 SHA256 与 meta 复核 | 26/26 一致，0 不匹配 |
| 前瞻 `published_at` 证据 | **0**（字段不存在于前瞻键；不拿 `first_observed_at` 冒充） |
| 前瞻最大 `nav_date` | 2026-12-16 |
| 三项业务门禁 | `False / False / False` |

说明：前瞻 17 条是现有三天运行（12-14/15/16 晚间）实际观察到的记录；其中 000051 的 2026-12-14 净值直到 12-15 晚间才首次出现，证明“首次观察时间”不等于“官方发布时间”，只能说明系统首次成功取得的时间不晚于该时刻。

## 3. 系统现状架构与入口实况

### 3.1 两条链路真实接线

```
[场内 ETF]
scripts 采集 etf_daily_prices / 复权快照
  -> app.quant 指标计算 -> etf_indicator_daily（3 版本）
  -> app.backtest 策略/撮合/公司行为/账本
  -> app.validation 网格/样本外/Walk-Forward/压力/基准代理
  -> SQLite 历史 -> FastAPI( app/main.py ) -> Streamlit(dashboard)

[场外基金]
scripts/ingest* + app.fund.ingest* -> fund_*.db 表
  -> app.fund.research（read-only 指标/质量/同类/研报）
       -> CLI 输出 raw JSON（仅 analyze_by_code/analyze_universe）
       -> practical_report JSON/Markdown（无生产调用方）
  -> benchmark_engine / tr_layer / composite_benchmark / nav_view（研究/审计原型，多处未接入）

[前瞻观察原型，独立文件系统]
app.fund.forward_observation.runner（手动 CLI / 平台定时调用）
  -> data/forward_observation/responses/ 原始 bin+meta
  -> registry.json（23,452 观察键）
  -> 不进入正式库、不进入研究/回测/评分
```

### 3.2 产品入口硬事实

- `app/agent/__init__.py:1` 仅一句 docstring；`app/api/__init__.py:1` 仅 docstring。不存在 Agent 编排层。
- `app/main.py` 共 30 余个路由：`/api/etf-pool`、`/api/market-data/*`、`/api/indicators/*`、`/api/backtests/*`、`/api/validations/*`、`/health`。全树 grep 未发现 `app.fund.research`、`practical_report`、`benchmark_engine` 或 `forward_observation` 接入 API。
- `dashboard/app.py` 标题为“阶段1B数据看板”，页面只有 `2_量化指标.py`、`3_回测.py`、`4_策略验证.py`，没有场外基金页面；tests 中无 `streamlit.testing`/`AppTest`/`dashboard.app` 用例。
- `app/fund/research/__main__.py:42-48` 的 `--code` 只 `analyze_by_code` 后打印/写 raw JSON，不调用 `build_practical_report`；`--json` 会覆盖给定路径文件。全树中 `build_practical_report`、`report_to_markdown` 仅出现于实现、测试、审计脚本，无生产调用方。
- `app/fund/benchmark_engine/integration.py:29` 的 `attach_to_report` 无生产调用方；`practical_report.py:277-401` 重建文档时未拷贝 `analyze_by_code` 返回的 `benchmark_compute`，导致基准计算结果在实用研报层丢失。

### 3.3 门禁真实作用范围

- 定义：`app/fund/benchmark_engine/service.py:157-164::overall_gate()` 和 `integration.py:61-66::gate_state()` 均硬编码三项 `False`。
- `overall_gate` 仅被 tests 与 `scripts/report_3b7_0.py`、`scripts/audit_8_1/*.py` 引用；`gate_state` 无调用。
- `app/backtest`、`app/validation`、`scripts/run_backtest.py`、`scripts/run_validation.py`、`app/main.py` 均未读取该门禁。
- 结论：三门禁值确实保持 `False`，但**不是系统级强制访问控制**。它们不能阻止 `run_backtest.py`、`run_validation.py` 写库并展示结果，也不能阻止历史 `backtest_runs`（507 条，最近一条 summary 含 `formal_valuation=true`、`accounting_basis=formal_receivable`、无对账字段）被 API 读取。
- 同时必须区分：这些回测是**场内 ETF**，不能据此推断已经存在场外基金正式回测或场外排名；但“门禁已作为运行时安全边界生效”的推断不成立。

## 4. 分模块逐项审计结果

> 判级标准：DONE=实现且测试证据充分；PARTIAL=部分实现或存在明确能力缺口；UNVERIFIED=有实现但端到端验证不足；MISSING=未实现；BLOCKED=受数据/外部证据条件阻塞。测试存在只表示覆盖来源；本轮实际执行结果见第 6 节。

### 4.1 A. 数据采集层

| 编号 | 审计项 | 状态 | 关键代码、测试或运行证据及缺口 |
|---|---|---|---|
| A1 | 基金基础信息获取 | PARTIAL | `app/fund/ingest.py:455-492`、`ingest_user_funds/_impl.py:193-208` 经 AKShare 获取管理人/规模/名称等；测试 `test_fund_data_layer.py::test_ingest_end_to_end_with_mock`、`test_3b5_3_user_ingest.py::test_ingest_ordinary_index` 为 mock。库内 120 只基金、149 份额、经理 21 行/9 只、规模 683 行/8 只；`fund_type_l1` 有 41 行为空。缺稳定周期刷新与字段完整性保障。 |
| A2 | 基金净值采集 | PARTIAL | `ingest.py:259-342`、`_impl.py:534-557,680-723`；测试 `test_3b5_3_user_ingest.py`、`test_fund_data_layer.py`。正式库有 245,656 行，来源仅有 `akshare.fund_open_fund_info_em` 与 `akshare.fund_money_fund_info_em`，最大净值日 2026-11-23，而前瞻已到 12-16，主库明显未持续更新；`daily_return` 0 行非空。 |
| A3 | 数据源可靠性和备用数据源 | PARTIAL | `app/fund/forward_observation/sources.py:26-58`：仅两个东方财富系公开端点；嘉实官方源标注签名阻塞；主采集也是东方财富系 AKShare 包装（`ingest.py:495-534`）。测试仅 mock/假 transport（`test_3b9_9_forward_observation.py`），无等价备用源与真实故障切换测试。 |
| A4 | 请求失败、超时、异常响应处理 | PARTIAL | `_impl.py:373-382` 保存 `timeout_sec` 但未见实际强制；`forward_observation/fetch.py:69-115` 单次 GET、30 秒、无重试；`app/fund/index_ingest.py:_fetch_with_retry` 对中证异常做固定次数重试但无单请求硬超时。测试 `tests/test_timeout.py`（子进程 sleep）、`test_3b9_9_forward_observation.py`（非 200/解析失败/部分失败假响应）。主采集失败隔离与超时语义不统一。 |
| A5 | 数据采集时间记录 | PARTIAL | `app/fund/repo_base.py:12-13` 用无时区本地 `datetime.now()`；`ingest_3b4_4.py:151,252,311` 出现硬编码时间；前瞻 `fetch.py`/meta 有 UTC 起止、归档时间。测试只覆盖前瞻 UTC；正式库 `ingested_at` 多为本地 naive 字符串。 |
| A6 | 原始响应归档 | PARTIAL | 仅 `forward_observation/store.py:35-53::archive_response` 归档 `.bin` + `.meta.json`，测试 `test_3b9_9_forward_observation.py` 的 SHA、拒绝覆盖用例；本轮实测 26 个 bin 全部 SHA 匹配。主 `ingest.py`、`ingest_3b4_2/4`、`index_ingest.py` 只写归一化行/摘要，无原始响应字节。 |
| A7 | 前瞻观察机制 | PARTIAL | `forward_observation/runner.py:29-125,176-189`、`store.py:67-96,193-249`；专项 39/39 通过；实测 23,452 键、历史基线 23,435、前瞻 17、26 归档全部一致、0 发布时间。局限：仅 5 只手工样本；`_classify` 只看 `nav_date > 2026-12-11`，不校验 `nav_date` 是否晚于观察时刻；`save_registry` 整文件覆盖写，无锁/无原子替换；`archive_response` exists 检查后写有竞态。 |
| A8 | 定时任务与手动运行兼容性 | PARTIAL | `runner.py:176-189` 可独立手动运行。`schedule_list` 实测：当前 1 个活动任务为“交易日前瞻观察日采集与上传”，每周一至周五 23:00（Asia/Shanghai）向指定 DSH 会话投递 Prompt；历史 3 个一次性任务均已 ended。调度逻辑在平台 Prompt 内，不在仓库、无单测；交易日判断依赖运行时只读查表，非代码级调度。未修改或触发任务。 |

### 4.2 B. 数据治理层

| 编号 | 审计项 | 状态 | 关键代码、测试或运行证据及缺口 |
|---|---|---|---|
| B1 | 基金代码和分类管理 | PARTIAL | `app/fund/research/classification.py:124,253,294`（`classify_fund`/同类分组）；主数据主份额模型；测试 `test_3b5_1_fund_research.py::test_lof_index_classified_as_lof`、`test_3b6_0_4_1_lof_and_grade.py::test_live_lof_members_all_have_lof_class`。缺口：场内 ETF 代码仅硬编码拦截两个前缀（`classification.py:86,198-204`），如 510300 不在黑名单会被误纳入研究路径；`needs_review` 未闭环；41 行 `fund_type_l1` 为空。 |
| B2 | 净值数据清洗 | PARTIAL | `app/fund/normalize.py:64-75::to_float` 只拒 NaN，接受 ±inf；`_impl.py:690-724` 用户接入只在非 None 时写入，未检查 `>0`/有限性；数据库 CONSTRAINT 仅非空/互斥，不拒 0、负数、inf；前瞻解析另有一套 `>0` 校验。测试以正常模拟值/临时库为主。 |
| B3 | 重复记录检测 | PARTIAL | `repo_nav.py:20-67` 以主键 `(share_class_id,nav_date,nav_kind)` UPSERT；测试 `test_reingest_is_idempotent`、`test_nav_batch_insert`；实测 `duplicate_nav_pk=0`。缺口：原始重复日期在 user/旧 ingest 先经 dict 合并，静默覆盖而不报质量异常；未区分同值重复与冲突重复。 |
| B4 | 缺失数据处理 | PARTIAL | `_impl.py:293-359` 空值/缺口只审计、不补 0；测试 `test_no_zero_fill_for_missing_days`、`test_gap_quality_audit`。缺口：只有超过阈值（>15 自然日）的缺口入 gaps，较短连续缺失可能漏报；`_impl.py:233-244` 分红抓取异常静默返回空列表，等同“无分红”；净值型按 unit 日期建行、acc-only 日期被丢。 |
| B5 | 异常净值识别 | PARTIAL | `nav_view.py:277-341` 仅特定事件/非正/阈值/断裂检测；无通用跳变/离群识别；异常在写入后才统计，不阻断写入。测试 `test_3b9_6_nav_view.py` 多为事件/阈值人工数据。实测 `unit_nav<=0` 为 0、`daily_return` 全空，说明正式库尚未经过有效收益计算，不是“无异常”的充分证明。 |
| B6 | 历史数据保护 | PARTIAL | `_impl.py:175-189,395-463` 用户接入有备份与单事务回滚，测试 `test_3b5_3_1_atomic.py` 多个失败回滚；前瞻注册表历史只追加（专项测试）。但 `repo_base.py:57-64::should_overwrite` 同源恒允许覆盖，`repo_nav.py:53-64` 直接 UPDATE；若旧 `acc_nav=2.0`、新响应同源 `acc_nav=None`，旧值会被写成 NULL，无修订版本留存。 |
| B7 | 数据来源和时间语义追踪 | PARTIAL | 净值表有 `source`、`ingested_at` 但无 `published_at`/`first_observed_at`；`ingest.py:455-464` 在缺少报告期时把当天当 `report_date`，`scripts/ingest_3b4_fund_sample.py:146-148` 直接把 `today` 当规模报告期；前瞻有 UTC 观察时间与版本/日期解释，但无 `published_at`。实测 `index_publication_calendar=0`，前瞻发布时间 0。 |
| B8 | 未来数据泄漏防护 | PARTIAL | `app/fund/benchmark_engine/engine.py:218-250` 有 as-of/版本时间线检查（测试 `test_3b7_0_benchmark_engine.py` 相关用例）；基金研究 `nav_view.py:260-274` 直接加载全表，无 as-of；`forward_observation/store.py:89-96` 仅比较固定日期阈值，不校验观察时刻；研究默认只看当前研究池，不保证历史可知。 |

### 4.3 C. 基金分析层

| 编号 | 审计项 | 状态 | 关键代码、测试或运行证据及缺口 |
|---|---|---|---|
| C1 | 基金收益率计算 | PARTIAL | `app/fund/research/indicators.py:154-230,604-654`；`engine.py:65` 只把 `acc_usable_as_total_return` 放进质量输出，`data_access.py:180` 计算该标记，但 `compute_nav_indicators` 不检查它，仍把 `acc_nav` 当“含分红再投资”的总回报代理；`indicators.py:612-624` 的说明与 `nav_view.py:6-9`“累计净值不含分红再投资”相互矛盾。测试 `test_normal_acc_nav_return`、`test_unit_nav_is_not_total_return`、`test_no_dividend_repair` 均为合成数据；实时收益列 `daily_return` 全空。 |
| C2 | 不同时间周期表现 | PARTIAL | `indicators.py:32-38,75-98` 窗口为 30/91/182/365/1095 个自然日且端点必须精确命中（EXACT=0）。随附样本 `reports/phase3B5_1_sample_run.json` 中 11 只净值型样本 `ret_36m` 全因起点 2023-11-19（周日）无净值而 `insufficient_data`。测试 `test_window_missing_endpoint_returns_insufficient` 把该行为固化为预期，只测“缺失”而非正常周末周年场景。 |
| C3 | 波动率和最大回撤 | PARTIAL | `indicators.py:248-361::_volatility/_max_drawdown`；测试 `test_volatility_annualized_when_daily_confirmed`、`test_max_drawdown_degrades_on_null`、`test_drawdown_segment_not_contaminated_by_previous_peak` 为合成数据。缺口：分段只在 gaps/nulls 时标 degraded；若 `unit_nav` 全正但 `acc_nav` 中间为 0/负，回撤分段跳过该段却不标 degraded，可能低估回撤。 |
| C4 | 风险调整收益 | PARTIAL | `indicators.py:466::_risk_adjusted`、`quality.py:380::grade_sharpe`；测试 `test_sharpe_not_available_without_risk_free`、`test_zero_hurdle_sharpe_labeled`。无可靠无风险利率，常规 Sharpe 标不可用；`test_sharpe_never_zero_filled`（`tests/test_3b5_5_quality_framework.py:232-240`）实际把 `build_practical_report(...) and {...字面量}` 喂给评级函数，未校验真实报告 Sharpe 输出，是空断言。 |
| C5 | 基金趋势分析 | MISSING | 趋势/动量只在 ETF 侧 `app/quant/trend.py:41`、`app/quant/momentum.py:42,62`，测试 `test_indicator_formulas.py` 用人工序列。场外 `app/fund/research` 无趋势判断函数；仅有滚动正收益比例 `indicators.py:538` 等描述统计。 |
| C6 | 基金之间的比较 | PARTIAL | `engine.py:404::peer_analysis` 做同类描述，`ranking_generated=False`；`peer_engine.py:83::analyze_group` 等更高级比较未接入入口；测试 `test_peer_analysis_dedupes_by_fund_id`、`test_peer_never_ranking`、`test_3b6_0_4_peer_comparison.py`。缺口：比较只到描述/分组，无专用对比报告；实用报告选代表份额与高级 peer 选样不一致（见 F2）。 |
| C7 | 基金分类和风格分析 | PARTIAL | 分类子能力：`classification.py:124` 及真实库测试可工作；风格子能力缺失：`indicators.py:649-654` 仅声明 `style_stability` 不可算，无风格暴露/持仓因子测试。复合项按短板记 PARTIAL。 |
| C8 | 基金经理及持仓信息（如已有） | PARTIAL | 经理基础数据：`repository.py:217::list_managers`、`ingest_3b4_4.py:249::ingest_manager`，测试 `test_3b4_4_data_gap.py::test_manager_records_inserted/test_manager_has_evidence`、`test_fund_data_layer.py::test_manager_tenure_dates_may_be_null`。实测经理历史仅 21 行/9 只基金，且期限多为 UNKNOWN；持仓表与分析不存在；研报不读取经理信息。 |
| C9 | 基金评分及其计算依据 | MISSING | 五维评分只有设计说明；`tests/test_3b5_0_research_framework.py::test_scoring_design_only` 明确断言 `design_only`。系统只有 A/B/C/D 证据质量等级，不是基金优劣评分；无评分函数、权重、回测校准或排序输出。 |

### 4.4 D. 策略与回测层

| 编号 | 审计项 | 状态 | 关键代码、测试或运行证据及缺口 |
|---|---|---|---|
| D1 | 策略定义 | PARTIAL | 内置 `app/backtest/strategies/buy_and_hold.py:16` 与 `ma_trend.py:21-50` 两个 ETF 策略；候选 A/B/C 仅在 `scripts/research_3b2_candidates.py` 研究脚本。无场外基金策略、无申赎/定投策略；两项内置策略无充分独立单测，主要靠集成测试。 |
| D2 | 信号生成 | PARTIAL | `app/backtest/engine.py:600-624::_signal_context` 按信号日截断，`ma_trend.py:21-50` 用 `adjusted_close` 均线目标权重；测试 `test_backtest_integration.py::test_buy_signal_executes_next_day_open`、`test_no_lookahead_when_future_prices_change`。仅场内 ETF 日线，未验证指标自身 PIT/历史可知时间。 |
| D3 | 买入和卖出规则 | PARTIAL | `engine.py:626-706::_orders_from_weights`、`app/backtest/broker.py:108-255`、`execution.py:104-111`、`costs.py:136-173`；测试 `test_backtest_engine.py`、`test_backtest_partial_fill.py` 人工行情。缺陷：负目标权重在 `engine.py:637` 被 `max(0, weight)` 抹掉后二次检查失效；缺行情路径 `engine.py:792-800` 始终 `still_pending.append`，不执行 `max_defer_days`；`config.py:103-105` 涨跌幅覆盖仅 `588` 前缀，159915 等按 10% 处理；`buy_and_hold.py:16-18` 部分成交后不再补足。 |
| D4 | 调仓机制 | PARTIAL | `engine.py:636-706,864-882` 目标权重转订单、容差、`None` 维持、`[]` 清仓；测试 `test_multi_etf_rebalance_and_reconcile`（临时库人工行情）。仅 ETF 场内逻辑；BuyAndHold 首日部分成交后永久不补仓，实际风险暴露会低于目标。 |
| D5 | 交易费用和申赎费率 | PARTIAL | `costs.py:18-122` 只有 ETF 佣金/最低佣金/滑点/印花税/过户费；测试 `test_commission_minimum_and_slippage`、`test_fee_split`。全树检索 `app/backtest` 与 `app/validation`：对 `fund_nav_daily`、`purchase_fee`、`redemption_fee`、申赎确认等 0 引用；无场外申购费、赎回费持有期阶梯、未知价、T+1/T+2 确认份额。`fund_fee_rules` 仅研究数据，且质量记录标明赎回阶梯缺失。 |
| D6 | 回测时点约束 | PARTIAL | `engine.py:767-803` 信号后下一交易日撮合、T+1 可卖；测试 `test_no_lookahead_when_future_prices_change` 修改未来原始 OHLC 验证不变。缺口：`load_actions`（`corporate_actions.py:505-549`）按 ex/effective date 过滤，未使用 `announcement_date`；指标帧只取价格快照 `snapshot_id` 而未校验 `indicator_snapshot_ids`（`data.py:135-142` 无调用）；无历史可知时间验证。 |
| D7 | 基准指数对比 | PARTIAL | 验证层基准为场内 510300/510500 ETF 代理（`app/validation/config.py:25-30`、`benchmark.py:44-106`）；`benchmark_engine/engine.py:126-184` 计算成分加权。实测 15 个 composite 全部 `is_complete=0`/`is_reproducible=0`，10 个指数 `return_basis=unknown`。测试 `test_3b7_0_benchmark_engine.py` 多为手造 ComponentSeries，真实样本仅断言 blocked。缺陷：`_component_daily_return` 允许任意长间隔的前值，跨 5 个月仍算出单日 10%；`basis.py:87-142` 不校验证据等级/来源；`loader.build_versions` 结构化版本未赋 `db_version_id`，成分匹配失效（未迁移前的潜在缺陷）。 |
| D8 | 回撤和风险指标 | DONE | `app/backtest/metrics.py:34-106,207-345` 的手算指标内核；`tests/test_backtest_metrics.py`、`test_backtest_risk_fix.py` 覆盖最大回撤、Sharpe/Sortino、缺口、零波动等人工序列，含明确手算对照。限定：只证明场内回测数学内核；不等同账本 `reconcile`、真实行情端到端或场外收益已验证。 |
| D9 | 样本外验证 | UNVERIFIED | `app/validation/runner.py:423-453` 样本内网格选优后仅对样本外验证一次；`:465-515` Walk-Forward 训练/测试分窗，`split.py`、`walkforward.py`、`select_best_param` 存在；单元测试覆盖切分/选参。`tests/test_final_acceptance.py:384-575` 对 `_run_validation_unlocked` 做 mock，未发现完整真实行情串起 `run_validation` 的当前端到端回归。库内 64 条验证记录（成功 60、失败 4）来自历史运行，且标的为 ETF、配置/会计版本多代并存，不能替代当前口径的端到端验证。 |
| D10 | 未来函数及幸存者偏差防护 | PARTIAL | `app/backtest/data.py:40-42::load_pool` 只读当前 `etf_pool`，无历史成分名录；`scripts/research_3b2_candidates.py:659-662` 自承幸存者偏差无法消除；`test_no_lookahead_when_future_prices_change` 只覆盖未来行情改写；公司行为公告可知时间、指标快照一致性未落实。对场外基金更无历史可知样本筛选。 |

### 4.5 E. 投资决策层

| 编号 | 审计项 | 状态 | 关键代码、测试或运行证据及缺口 |
|---|---|---|---|
| E1 | 基金筛选 | MISSING | 场外只有 `research --list/--code/--all` 全量研究，无按类型、风险、回撤、费率、期限等筛选；`app/main.py` 的 ETF 池/指标列表不是基金候选筛选。 |
| E2 | 候选基金排序 | MISSING | 无场外基金候选排序。`/api/indicators/ranking`（`app/main.py:246-275`）只对场内 ETF 量化指标排序；`engine.py:404-466::peer_analysis` 明确 `ranking_generated=False`，测试 `test_peer_never_ranking`；三门禁 false。 |
| E3 | 买入、持有、观察和卖出信号 | MISSING | `app/fund/research/__init__.py:3` 明示“不排名、不出信号”；`ma_trend` 仅是回测内部目标权重；`app/agent` 为空，无面向用户的信号规则、阈值或解释。 |
| E4 | 风险预警 | PARTIAL | 研报/验证报告能提示波动、回撤、数据缺口、证据不足；`practical_report.py` 有局限性说明。无用户持仓、回撤阈值、集中度、止损、持续监控、通知/告警；无预警触发测试。 |
| E5 | 基金组合分析 | MISSING | 只有场内回测组合账本与归因；无用户持仓/自选组合录入、相关性、行业/风格暴露、集中度或组合层风险分析。 |
| E6 | 资金分配建议 | MISSING | 无仓位建议、定投金额、再平衡、现金比例或风险预算；回测 `target_weight` 不是面向用户的资金配置建议。 |
| E7 | 决策依据和置信度 | PARTIAL | `practical_report.py:137-228` 提供 A/B/C/D 证据等级/结论分桶，`quality.py:588-666` 声明等级只代表证据强度、不是基金好坏；测试 `test_grade_*`、`test_conclusions_three_buckets`。无预期收益、胜率、持有期、动作置信度或策略可执行性置信度。 |
| E8 | 数据不足时的降级处理 | DONE | `research/engine.py:185-218` 代表份额不足/全无数据降级；`:321-333` 不伪造指标；`practical_report.py:137-228` 与 `quality.py` 明确 NA/证据等级；测试 `test_insufficient_sample_annualized`、`test_money_indicators_not_applicable`、`test_representative_insufficient_data_status`、`test_grades_differ_by_product_type`。限定：只证明降级机制，不保证所有窗口/净值校验正确。 |
| E9 | 输出结果是否真正能帮助用户做决策 | PARTIAL | 当前研报是尽调/否证材料，能告诉用户“哪些指标不可算、证据多强”。但不能得出买哪只、何时买卖、买多少、持有多久；且报告未接入 UI/API。因此对“实际场外基金投资决策”仅部分辅助。 |

### 4.6 F. 报告与交互层

| 编号 | 审计项 | 状态 | 关键代码、测试或运行证据及缺口 |
|---|---|---|---|
| F1 | 每日分析报告 | MISSING | 无场外基金每日报告生成器或定时报告产物；平台任务仅采集前瞻数据，Prompt 不生成每日分析报告；代码无日报模块。 |
| F2 | 基金详情报告 | PARTIAL | `practical_report.py:231::build_practical_report`、`:405::report_to_markdown` 已实现，测试 `test_real_report_has_all_sections`、`test_markdown_matches_json`、`test_markdown_no_fake_numbers`。缺口：`:245` 取 `base["reports"][0]`（按代码排序最小份额），未采用 `merged.representative_share`（`engine.py:185-218`）；`:277-401` 丢 `benchmark_compute`；JSON 第 7 节有 annualized/risk/risk_adjusted/stability，但 Markdown `:501-525` 只输出 returns 表；无生产调用入口。 |
| F3 | 基金对比报告 | PARTIAL | 同类组/成员数据见 `engine.py:404-466`，测试 `test_peer_analysis_dedupes_by_fund_id`、`test_peer_never_falsely_verifiable`；无独立对比报告生成器、无跨基金横向指标表、无排名。 |
| F4 | 组合报告 | MISSING | 无用户组合报告；仅有场内 ETF 回测/验证报告（`app/backtest/report.py`、`app/validation/report.py`）与 `scripts/run_*`，不是场外持仓组合报告。 |
| F5 | 风险提示 | PARTIAL | `practical_report` 含证据限制/数据不足提示，验证报告有免责声明；`backtest/report.py:113-120` 声明“历史模拟，不构成投资建议”。无实时预警、持仓风险阈值或重大变化提示；提示文本多为模板，未做面向用户的触发测试。 |
| F6 | 报告历史记录 | PARTIAL | 场内回测/验证历史存 SQLite 并由 API/Streamlit 查询（`tests/test_backtest_storage.py`、`test_validation.py::test_validation_history_not_overwritten`）。场外基金研报不落库；`research/__main__.py:45-47` 的 `--json` 直接覆盖同一路径文件，无 report_id/时间线/历史列表。 |
| F7 | 用户配置和参数管理 | PARTIAL | `app/config.py:27-43` 仅 APP_ENV/LOG_LEVEL/FETCH_* 与路径；`.env.example` 同；各脚本用 argparse 分散参数。无用户风险偏好、持有期、自选池、组合、通知等持久化配置；仅 `_env_int` 做整数转换校验，无范围/组合校验测试。 |
| F8 | 操作入口是否清晰 | PARTIAL | 入口包括 FastAPI、Streamlit、多个顶层脚本、`python -m app.fund.research`、`python -m app.fund.forward_observation.runner`；无统一场外基金入口或启动导航；`app/agent` 空。技术用户可按 README/脚本使用 ETF；场外入口割裂。 |
| F9 | 是否方便非技术用户使用 | PARTIAL | ETF Streamlit 看板可作为数据看板（4 个页面），但无场外基金页面/详情/对比/组合；场外分析必须会 Python、读 JSON/命令行；无 `AppTest` 页面测试。 |

### 4.7 G. 工程与运行保障

| 编号 | 审计项 | 状态 | 关键代码、测试或运行证据及缺口 |
|---|---|---|---|
| G1 | 项目整体架构 | PARTIAL | 分层代码存在：`data`、`quant`、`backtest`、`validation`、`fund`、`research`、`replay`。但“基金研究→报告→API/UI→用户”未贯通；`app/agent`、`app/api` 仅 docstring；ETF 与场外两套系统只在同一仓库，不在同一业务链。 |
| G2 | 模块耦合程度 | PARTIAL | ETF 各层通过 SQLite 与函数调用耦合，场外研究只读独立；基准有两套口径（`validation` ETF 代理 vs `fund/benchmark_engine` 指数成分）、TR/复合基准/peer_engine 多套原型。高耦合于全量 DB 快照，接口/服务边界不清晰；改动影响面大而集成测试少。 |
| G3 | 自动化测试 | PARTIAL | 143 个测试文件，本轮安全全量 4591 passed（排除 2 个非隔离用例）；但有测试直接以可写连接打开正式库并执行 UPDATE（下面详述）、有真实网络测试；`tests/conftest.py:11-18` 只比正式库 mtime/size，不校验内容哈希；曾出现两项全量失败而在本轮通过（说明存在运行顺序/环境敏感性，根因未闭环）；存在空断言 `test_sharpe_never_zero_filled`。 |
| G4 | 测试覆盖情况 | PARTIAL | 大量合成/临时库单测覆盖数据契约、公式、回测/验证算法、前瞻归档；但未覆盖：场外基金 API/UI（无页面测试）、真实数据全链 `run_validation`、完整 DSH 调度器、参数配置、恢复演练、端到端决策输出；未生成覆盖率报告；部分真实样本测试仅断言章节存在或 blocked。 |
| G5 | 日志和错误追踪 | PARTIAL | `app/logging_config.py:18-33` RotatingFileHandler，`main.py:43` 与 dashboard 初始化；但 research/forward CLI 不初始化日志，多为 print/异常透传；无请求 ID、结构化错误码/追踪；部分路径吞异常（如分红抓取）。无日志初始化单测。 |
| G6 | 配置管理 | PARTIAL | `config.py` dataclass 集中路径/env；无配置热更新、无用户配置、`_env_int` 仅转 int 不做范围校验；`.env` 不入库；无配置边界测试。 |
| G7 | 数据备份与恢复 | PARTIAL | `_impl.py:175-189` 接入前 SQLite backup；`scripts/package_project.py:233-247` 打包用 backup + integrity_check，测试 `test_package_project.py` 用临时 source.db 验证不修改源库；`data/backups` 有历史备份。但仓库无正式 restore 工具/流程脚本/恢复演练测试；备份是否可恢复未验证。 |
| G8 | 定时任务稳定性 | UNVERIFIED | `schedule_list` 显示 1 个 active 工作日 23:00 任务，历史 3 个一次性任务 ended；执行实体是 DSH 平台向指定会话投递 Prompt，不在仓库代码中，无重试/告警/幂等保证测试；本次未触发调度。无法从仓库证明长期稳定，也无法确认会话失效时行为；维持原样是正确选择。 |
| G9 | Git 提交和部署流程 | PARTIAL | 仓库 `main` 跟踪 origin/Gitee，配置 github remote；本轮审计基线 HEAD 与任务一致并工作区最初仅有历史未跟踪证据目录；历史提交规范；`test_package_project.py` 验证打包。无 CI（无 `.github/workflows` 等证据）、无服务部署/迁移编排、无自动化发布门禁；仅本地 venv 运行。 |
| G10 | 是否存在重复、废弃或未接入模块 | PARTIAL | 存在：`app/agent/__init__.py`、`app/api/__init__.py` 仅 docstring；`practical_report` 无生产调用；`benchmark_engine/integration.attach_to_report` 无调用；TR 层测试明确 `formal_series_admitted=0`、未接入正式引擎；`peer_engine`/`nav_view`/`share_cost` 主要被 tests/审计脚本引用；仓库根还有大量 `tmp*`、`pip-*`、残留文件属于工作区卫生问题。 |

### 4.8 跨层数据时点阻塞项

| 编号 | 审计项 | 状态 | 证据、影响与边界 |
|---|---|---|---|
| X1 | 官方发布时间证据 `published_at` | BLOCKED | `forward_observation/sources.py` 仅第三方 L4 端点可用，官方嘉实需签名会话并标 `SOURCE_BLOCKED`；实测 26 个归档 meta 均为第三方 L4；registry 无 `published_at` 字段；`index_publication_calendar=0`。无 `published_at` 就只能证明“系统首次成功取得时间不晚于某时刻”，不能证明官方发布时间，也不能把 `first_observed_at` 当发布时间。 |
| X2 | 历史可知时点与基于其的正式场外回测/排名 | BLOCKED | 23,435 条历史基线全部标明 `HISTORICAL_BASELINE`、`forward_observation_eligible=false`，没有历史逐条公开时间；`index_master.return_basis` 10/10 unknown；场外回测/申赎模型还缺失（见 D1-D6），因此正式场外回测、正式排名、真实可交易性声明均不成立；本项同时受数据条件与实现缺口限制，任何代码输出都不能替代时点证据。 |

## 5. 当前主要问题

以下问题均已回到源码或只读运行证据核实；按对“真实基金投资决策”的影响排序。

1. **系统目标错位：核心回测/验证只服务场内 ETF。** `app/backtest/data.py:45-70` 只查 `etf_daily_prices`；`app/backtest/costs.py` 与 `app/validation` 对场外净值、申赎费、确认周期 0 引用。用户通过支付宝买的是场外基金；把 ETF 回测/验证结果当成场外基金历史可交易表现，会误导决策。
2. **历史可知时点与总回报口径没有达标。** `daily_return` 全空、`published_at` 0、历史基线 23,435 条无 PIT；`acc_nav` 代理在 `data_access.py:180` 的可用标记不被 `indicators.py:604` 消费，代码注释还错误宣称累计净值含分红再投资；这会让收益/风险排名建立在未经验证的口径上。
3. **三项门禁是说明性常量，不是强制护栏。** 生产代码无调用；最近历史 `backtest_runs` summary 含 `formal_valuation=true` 与 `formal_receivable`，但 `reconciliation` 缺失；`validation/runner.py:147-166` 把 `reconciliation_ok` 硬编码 `None`。门禁 false 并不能阻止保存/展示历史“正式口径”结果。
4. **固定自然日周年端点导致正常样本指标大面积不可算。** `indicators.py:75-98` 要求 1095 天前当天恰好有净值；真实样本 11/11 净值型 `ret_36m` 因周日端点失败。对用户意味着“看似数据不足”，其实是窗口规则错杀。
5. **基金详情报告选错份额、丢基准、少风险字段，且未接入入口。** `practical_report.py:245` 用 `base["reports"][0]`；重建文档未拷贝 `benchmark_compute`；Markdown 第 7 节只渲染收益表；`research/__main__.py:42-48` 不调用它。用户看不到已算出的年化、波动、回撤、风险调整、稳定性与基准状态。
6. **基准引擎可把长期缺口算成单日收益。** `benchmark_engine/engine.py:126-184` 对任意更早有效点直接 `cur/prev-1`；15 个 composite 全 `incomplete/not reproducible`，指数 `return_basis` 全 unknown。超额收益、同类胜出、跟踪质量的任何结论都不可靠。
7. **TR 累计/年化跨阻断缺口继续连乘。** `tr_history_quality.py:827-849` 直接对返回列表累乘/按条数年化；`audit_candidate` 在存在 blocked gap 时仍可产出 computable 限制级累计结果；TR 层尚未 admitted 到正式引擎，仍可能污染研究审计结论。
8. **主数据管线会停滞并可能破坏历史值。** `ingest_user_funds/_impl.py:465-496` 对已存在基金直接 `ALREADY_PRESENT`，不刷新；`repo_base.py:57-64` 同源允许覆盖，`repo_nav.py:53-64` 可把旧 `acc_nav` 写成 NULL；`normalize.to_float` 接受 inf、user 路径不拒非正值；主采集无原始响应归档；规模日期可把当天当报告期末。主库最大净值日 2026-11-23 已落后于前瞻 12-16。
9. **回测可重放性与账本对账存在确定性缺陷。** `engine.py:82-115` 哈希不含策略参数；`run_backtest.py:47-63` 配置不写 `strategy_params`；库内 474/474 条 `ma_trend` 运行 `config_json` 均无 `ma_window`，manifest 自己标注无法重放。`portfolio.snapshot` 总资产含 `dividend_receivable`，但 `metrics.reconcile` 只算现金+市值且现金推演漏分红到账；验证层不因对账失败中止。
10. **测试护栏本身不安全且验证有空洞。** `tests/test_3b6_2_3_0_3_h30184_repair.py:206-222` 用可写连接打开正式库并执行 `UPDATE index_daily ... WHERE trade_date='NOT_EXIST'` 后回滚；`tests/test_3b6_2_3_2_1_1_calendar_fix.py:212-236` 发起真实外网请求；`tests/conftest.py:11-18` 只比 mtime/size；`test_sharpe_never_zero_filled` 为空断言。另有 17 条前瞻/5 只样本的原型可靠性局限（`store.py:67-96` 全文件写无锁、仅日期阈值）和「无用户入口/无信号/无组合/无资金分配」的产品级缺口。

> 补充的确定性代码缺陷（不计入上述前 10，但应进缺口台账）：`config.py:103-105` 159915 等涨跌幅可能误用 10%；`engine.py:792-800` 缺行情订单不遵守最大延期；`buy_and_hold.py:16-18` 部分成交后不再补仓；`corporate_actions.py:505-549` 忽略公告可知日；`indicators.py:344-361` 非正 `acc_nav` 可绕过回撤降级；`quality.py` 不检非正 acc；`ingest.py:455-464` 规模日期 fallback；`test_3b5_5_quality_framework.py::test_real_report_has_all_sections` 只验章节存在，不验数值正确性。

## 6. 测试执行结果

### 6.1 执行命令与结果

| 测试集 | 命令要点 | 结果 |
|---|---|---|
| 3B-9.9 前瞻观察专项 | `.venv/Scripts/python.exe -m pytest tests/test_3b9_9_forward_observation.py -q -p no:cacheprovider` | **39 passed**，2.39s，exit 0 |
| 此前历史失败两项（孤立） | 对 `tests/test_3b6_2_3_4_6_0_g004.py::test_15_search_log_attempts_traceable` 与 `::test_15c_count_semantics_consistent` 单独运行 | **2 passed**，1.23s，exit 0 |
| 全量安全套件 | `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider --deselect ...`（见 6.2 两项） | **4591 passed, 2 deselected, 1 warning**，1344.81s（22:24），exit 0 |

本轮全量安全套件中，上述历史上曾失败的两项均实际执行并通过；2 failed 在本轮/本环境下**未复现**。此前记录只能作为历史现象，不能断言根因已经修复；本轮未修改测试来制造通过。

### 6.2 两个未执行用例及原因（不是失败豁免）

1. `tests/test_3b6_2_3_0_3_h30184_repair.py::test_transaction_rollback_on_wrong_scope`（第 206-222 行）
   - 行为：`sqlite3.connect(ROOT / "data" / "fund_agent.db")` 以可写连接打开正式库，在事务中执行 `update index_daily set quality_status='suspect' where index_code='H30184' and trade_date='NOT_EXIST'`，依赖 rowcount≠1 抛错回滚。
   - 处理：**未执行**。虽然 WHERE 不命中且代码意图回滚，但它不是临时库隔离测试；遵守“测试可能产生写入且未确认隔离则不执行”，仅记录为 P0 工程缺陷。
2. `tests/test_3b6_2_3_2_1_1_calendar_fix.py::test_szse_month_vs_day_cross_check`（第 212-236 行）
   - 行为：向 `https://www.szse.cn/api/report/exchange/onepersistenthour/findDay?day=2018-06-18` 发起真实 `urllib.request.urlopen` 请求（失败才 skip）。
   - 处理：**未执行**。本轮只做只读离线审计，不发起真实外部请求。

### 6.3 测试证据文件

- `reports/evidence/phase3B9_11/tests_3b9_9.log`
- `reports/evidence/phase3B9_11/tests_prev_2_isolated.log`
- `reports/evidence/phase3B9_11/tests_full_safe.log`
- `reports/evidence/phase3B9_11/db_before.json`、`db_after.json`、`db_detail.json`、`db_agg.txt`、`registry_probe.txt`

## 7. 验证范围与未覆盖范围声明（最终）

- 已直接核实：关键入口与调用链（main/dashboard/research CLI）、核心数据读写与原子/覆盖规则、前瞻归档与注册表、关键指标算法片段、回测策略/费用/撮合/对账片段、验证样本外/滚动代码片段、门禁引用、数据库只读统计、三轮测试执行、当前 DSH 任务配置。
- 仅通过既有测试/报告推断：部分历史赛道测试的预期含义；未逐行审计所有 35,192 行 app 代码与全部 143 个测试断言，未逐一运行 182 个脚本，未复现历史所有数据采集。
- 明确未验证：真实资金可用性、券商/支付宝交易接口（项目无）、官方发布时间、任何 LINK 到实盘的可执行性、历史真实滚动表现、长期调度稳定性和灾备恢复。
- 本次审计没有修复任何代码问题；发现的问题全部只记录在报告与路线图中。

## 8. 总体成熟度判断与是否建议进入下一阶段

- **作为“数据与算法研究原型集合”**：中等成熟度。有大量可复用的数据契约、质量意识、显式降级、合成测试、归档证据，这是继续开发的好资产。
- **作为“场外基金量化分析与投资决策系统”**：低成熟度。目标市场/产品错位，PIT 与总回报未成立，核心分析误判，报告未接线，决策层缺失，测试护栏有安全缺陷。
- **是否建议进入下一阶段开发**：**建议进入，但以受控 P0 修复为边界**。先修数据正确性、时点语义、核心计算误差、测试隔离与报告接线；不建议直接进入实盘、正式排名/回测放行或扩大基金样本。三个门禁在证据补齐前保持 `False`。

（完）
