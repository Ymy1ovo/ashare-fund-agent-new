# 阶段 3B-14 场外基金回测进阶（一）：多基金组合级定投回测 + Streamlit 工作台

- 执行日期：2026-12-22（Asia/Shanghai）
- 基线提交：`8374a8891e1318199176d3b6a6a7ec3623075cf1`（包含 3B-13 与 12-21/12-22 前瞻观察数据提交；开工前核实）
- 范围：新增独立模块 `app/fund_backtest/portfolio.py`、页面 `dashboard/pages/8_多基金组合定投回测.py`、专项测试 `tests/test_3b14_portfolio_backtest.py`；在 `app/fund_backtest/__init__.py` 增加导出；按手册要求同步更新 3 个历史守卫测试白名单（仅追加 `portfolio.py`）。未修改既有 `models.py`、`fees.py`、`ledger.py`、`engine.py`、`metrics.py`、`adapter.py` 核心逻辑；不写正式数据库、无迁移；三门禁保持 False。
- 结论：**多基金组合级定投回测已落地：共享初始现金池、按计划顺序生成单笔/定投订单、复用既有引擎/账本/指标，分基金拆解费用/分红/被拒订单并做总额一致性 fail-closed 校验；只读 DB 适配复用既有 `mode=ro` 加载器；Streamlit 工作台带门禁横幅、研究沙盒标识与 JSON 导出。完整 pytest 5018 passed, 1 warning in 1554.20s（25:54），0 failed、0 skipped、exit 0；正式库与前瞻资产前后快照完全一致，三门禁保持 False。**

## 1. 设计边界与复用

- 既有 `FundBacktestEngine` 本身已支持多基金 `rules` / `nav_by_date` 映射与共享账本；本阶段不修改引擎/账本/费用/指标核心，只在其上新增组合编排、只读 DB 适配与展示层。
- 共享现金池：组合所有基金使用同一 `initial_cash`；订单按 `plans` 输入顺序生成，同一天多笔订单由引擎按该顺序处理；现金不足时后序订单由既有账本显式拒绝并进入 `rejected_orders`（不静默跳过、不自动按比例缩放）。
- 仅申购调度（单笔/定投）进入本阶段组合计划；纯函数 `run_portfolio_backtest` 支持可选 `extra_orders` 供引擎级测试/未来扩展；页面不提供自动卖出/再平衡。
- 数据与安全：DB 适配只调用既有 `build_rule_from_db` / `load_fund_nav_map` / `load_fund_dividends`（内部 SQLite URI `?mode=ro`），不写 `fund_nav_daily` 与 `daily_return`；所有公开汇总带 `research_only=True / is_formal_advice=False`。

## 2. `app/fund_backtest/portfolio.py` 新增 API

- `PortfolioFundPlan`（frozen）：`fund_code`、`amount`、`mode`（`lump_sum`/`dca`）、`frequency`（`every_n_days`/`monthly_first`/`weekly_first`）、`step`、可选 `start_date/end_date`、可选 `rule: FundRuleSpec | None`。构造期校验代码/金额有限正数/模式/频率/步长/日期合法与先后/规则基金代码一致；`None` 规则仅允许交给 DB 适配层补齐。
- `build_portfolio_orders(trading_days, plans, *, extra_orders=None)`：校验交易日序列与计划非空/无重复基金代码；单笔计划取区间内首个交易日，定投复用 `build_dca_orders`；区间内无交易日或未生成订单 fail-closed；`extra_orders` 追加并校验类型。
- `run_portfolio_backtest(config, plans, trading_days, nav_by_date, *, dividends=None, nav_source_note="", extra_orders=None)`：纯内存多基金运行；要求每个计划已有 `FundRuleSpec`、`nav_by_date` 覆盖全部计划基金；复用 `FundBacktestEngine` 与 `summarize_fund_backtest`（费用/分红/对账/终值校验原样生效）。
- `portfolio_breakdown(result, fund_codes)`：按基金拆解申购/赎回笔数、毛额/费用/净额、现金分红/红利再投/合计、被拒订单数；若确认/分红/被拒订单出现未声明基金，或分基金费用合计 != `total_fees_paid`、分基金分红合计 != `total_dividend_income`、被拒合计 != `len(rejected_orders)`，一律抛 `FundBacktestError`（fail-closed）。
- `format_portfolio_summary_dict(summary, breakdown)`：JSON 友好序列化，附 `portfolio_breakdown`，强制 `research_only=True` / `is_formal_advice=False`。
- `run_portfolio_backtest_from_db(db_path, config, plans, *, rule_overrides_by_code=None, extra_orders=None)`：只读加载多基金净值/费率/分红；`rule_overrides_by_code` 仅允许计划内基金，值可为 `FundRuleSpec` 或既有适配层关键字 dict（仅允许 `purchase_confirm_days/redeem_confirm_days/redeem_settle_days/purchase_discount/purchase_fee_mode/require_fee_tiers`），未知代码/未知键/与 plan.rule 冲突均 fail-closed；缺费率档位、区间内无有效净值均 fail-closed；旧库无 `fund_dividends` 表时按无分红兼容（表存在但数据非法仍 fail-closed）。
- 导出：`__init__.py` 新增 `PortfolioFundPlan`、`build_portfolio_orders`、`portfolio_breakdown`、`format_portfolio_summary_dict`、`run_portfolio_backtest`、`run_portfolio_backtest_from_db`。

## 3. 页面（`dashboard/pages/8_多基金组合定投回测.py`）

- 只读工作台：动态读取 `app.database.db.settings.database_path`；仅列出 `list_funds_for_backtest` 中 `has_complete_fees=True` 的基金，缺失费率不静默假设/不填 0；页面不调用 `init_db`、不写库。
- 交互：多选至少 2 只基金（默认前 2 只）；逐基金输入每期/单笔金额；统一设置开始/结束日期（默认所选基金共同交集）、初始现金、定投/单笔模式、定投频率与步长、申购折扣/外扣内扣/确认到账天数、分红方式（现金/红利再投）。
- 运行后展示：总收益/年化/最大回撤/年化波动/夏普/费用拆解/费用拖累/对账状态/累计分红；组合权益曲线；分基金拆解、确认流水（含分红流水）、被拒订单、每日权益与汇总 JSON 下载。
- 错误处理：`FundRuleError/FundBacktestError/ValueError` 以 `st.error` 展示，不弹裸堆栈；顶部动态门禁横幅与 `research_only=True，is_formal_advice=False` 标识；页面无违禁建议措辞。

## 4. 守卫测试白名单同步

按手册要求，向 `app/fund_backtest/` 新增 `portfolio.py` 后同步更新 3 个历史守卫测试的允许文件名集合（仅在原集合中追加 `"portfolio.py"`，不放宽任何其他断言）：
- `tests/test_3b4_3_data_quality.py`
- `tests/test_research_3b3_fund_data.py`
- `tests/test_research_3b4_1_critical_sources.py`（两处）

## 5. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-14 专项测试 | **26 passed in 15.19s**（exit 0） | `reports/evidence/phase3B14/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11 + 3B-12） | **353 passed in 24.89s**（exit 0） | `reports/evidence/phase3B14/related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5018 passed, 1 warning in 1554.20s (0:25:54)**（0 failed, 0 skipped, exit 0） | `reports/evidence/phase3B14/full_pytest.log` |

专项覆盖：计划参数全量 fail-closed 校验；订单生成确定性/计划优先级/月度首日/空区间/重复基金/非法交易日/extra_orders；双基金共享现金手算终值精确、分基金费用与分红拆解及 JSON 序列化；赎回费（T 日未知价、持有天数、净额）与分基金赎回拆解；现金分红/红利再投两种模式及资格批次；现金不足时后序计划订单显式拒绝并按基金归因；缺规则/缺净值/坏净值/分基金漏声明/重复代码等 fail-closed；临时 SQLite 只读适配（文件 SHA256 前后不变、缺费率/区间外无净值/未知覆盖键/冲突覆盖 fail-closed、折扣覆盖外扣公式、旧库无分红表兼容）；页面静态检查（编译、无 `init_db`、无违禁建议措辞、门禁/研究标识）、helper（计划/规则覆盖/拆解表）与 Streamlit AppTest 临时库无异常渲染。

## 6. 安全与证据

- 正式库前后只读快照一致：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`、401,489,920 字节、mtime_ns `1797570560352060800`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `067521d7cf14a0b81f27481b1995ce612e0033d70614cac609312d70d73f8d5d`、82 个响应文件、`response_set_sha256=14970ee4be2cd6ad4317d3fae3c11399922e3c80311f715cc37ee8cbfeca10c4`（阶段内未改动，包含此前已提交的 12-21/12-22 前瞻观察数据）。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未改动 23:00 前瞻采集任务、registry、原始响应与样本数量；未执行任何数据库迁移；未修改既有回测核心模块。

## 7. 已知限制

1. 本阶段组合计划只调度申购（单笔/定投），不提供定期赎回、再平衡或止盈卖出调度；页面不暴露 `extra_orders`；后续阶段再评估。
2. 页面仅支持库内已有完整申购/赎回费率档位的份额；缺失费率不会在页面静默假设（直接 fail-closed）；手动假设费率多基金配置留待后续。
3. 多基金日历以 `load_fund_nav_map` 的并集交易日为准；若某持仓/下单基金在涉及日缺净值，引擎按既有规则 fail-closed 抛错，不填造净值；用户应选择共同有效区间。
4. 同日多计划订单按 `plans` 顺序消耗共享现金；现金不足时后序订单显式拒绝，不做自动按比例缩减。
5. 持有期锁定/滚动持有基金、管理费/托管费显式核对、回测报告 HTML/Markdown/CSV 导出仍为后续场外回测进阶项。

## 8. 本轮文件清单

- 新增：`app/fund_backtest/portfolio.py`
- 新增：`dashboard/pages/8_多基金组合定投回测.py`
- 新增：`tests/test_3b14_portfolio_backtest.py`
- 修改：`app/fund_backtest/__init__.py`（导出新增组合 API）
- 修改（仅白名单追加）：`tests/test_3b4_3_data_quality.py`、`tests/test_research_3b3_fund_data.py`、`tests/test_research_3b4_1_critical_sources.py`
- 新增证据：`reports/evidence/phase3B14/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B14_portfolio_backtest.md`；修改：`CHANGELOG.md`