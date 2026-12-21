# 阶段 3B-10.3 场外基金回测 MVP 第3步：绩效指标、费用拆解与可复现研究汇总

- 执行日期：2026-12-21（Asia/Shanghai）
- 基线提交：`fb35c0a06ff910142a78672a92328f8a7e1f872c`
- 范围：只扩展独立包 `app/fund_backtest/`（新增 `metrics.py` 与导出），不改 ETF 回测/基金既有逻辑；不写正式数据库；三门禁保持 False；所有汇总显式携带 `research_only=True / is_formal_advice=False`，无买卖建议文案。
- 结论：**纯函数指标（回撤/日收益/波动/Sharpe）与严格汇总已落地：费用拆解 purchase+redeem 必须与 total_fees_paid 在 1e-6 内一致，对账字段/终值被篡改时 fail-closed 拒绝汇总；短周期与零波动安全返回 None 不除零；完整 pytest 4955 passed, 1 warning in 1705.50s（28:25），0 failed、0 skipped、exit 0。**

## 1. 实现（`app/fund_backtest/metrics.py` 新增）

- `FundPerformanceSummary`（frozen）：区间/天数/期初终值/总收益/年化收益/最大回撤与峰谷日期/年化波动/Sharpe/三项费用与费用占比/计数/对账总flag，默认 `research_only=True`、`is_formal_advice=False`、note="MVP研究沙盒汇总，不构成投资建议"。
- `calc_max_drawdown`：空序列抛 FundRuleError；单调不跌返回 `(0.0, None, None)`；否则返回负回撤及峰/谷日期。
- `calc_daily_returns`：逐日收益；任一前值权益非正/非有限抛 FundRuleError，禁止跳过或除零。
- `summarize_fund_backtest(result, risk_free_rate=0.0, annual_trading_days=252)`：
  - 先校验：每条曲线点 `reconcile_ok is True`、最终对账 `ok is True`、`result.final_equity` 与曲线末点一致（容差 1e-6），任一不符抛 FundBacktestError；
  - 费用拆解：purchase/redeem 费用分别从确认回执汇总，与 `total_fees_paid` 误差 >1e-6 抛 FundBacktestError；
  - 年化收益：交易日<2 或自然日<1 或终值非正时为 None，否则 `(final/initial)^(365/calendar_days)-1`；
  - 年化波动：日收益样本<2 时 None，零波动时 0.0；Sharpe 在波动为 0/None 时为 None（不除零）；
  - `fee_drag_ratio = total_fees_paid/initial_cash`，计数来自确认/拒绝/期末在途。
- `format_summary_dict`：JSON 友好序列化且强制保留研究标记。

## 2. 测试（对应任务 8 项）

新增 `tests/test_3b10_3_fund_backtest_metrics.py`（9 项含端到端）：

1. 手算曲线 100000→110000→99000→121000：total_return=21%、max_drawdown=-10%、peak/trough 日期精确；
2. 单调上涨回撤 0.0 且峰谷为 None，空序列抛 FundRuleError；
3. 权益含 0/负数时 `calc_daily_returns` 抛 FundRuleError；
4. 全现金零波动时 volatility=0.0、sharpe 为 None；
5. 单日短周期时 annualized/vol/sharpe 均为 None；
6. 真实引擎申购+赎回后 purchase+redeem 费用与 total 在 1e-6 内一致、fee_drag 与计数准确；
7. DCA 调度→引擎→汇总→JSON 端到端：可序列化、research_only=True、is_formal_advice=False、无买卖文案；
8. 篡改 total_fees_paid、曲线对账 flag、最终对账 flag 或终值时 summarize 抛 FundBacktestError。

## 3. 测试结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 指标专项 RED | `app.fund_backtest.metrics` 不存在（collection error，exit 2） | `red_new_tests.log` |
| 专项 GREEN（核心+引擎+指标+守卫） | **54 passed in 18.83s** | `green_new_tests.log` |
| 相关回归（基金研究/评分/组合/回测引擎/涨跌幅/门禁/账本等） | **225 passed, 1 warning in 47.90s** | `related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **4955 passed, 1 warning in 1705.50s (0:28:25)** | `full_pytest.log` |

## 4. 安全与兼容证据

正式库前后只读快照完全一致（`formal_before.json` → `formal_after.json`）：SHA256 `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`、401,489,920 字节、mtime_ns `1797570560352060800`、integrity `ok`；前瞻 registry 与 62 归档集合哈希不变；三门禁仍 False（static_closed / 3B-9.23.v1）。同时上一阶段报告其余占位符已在 3B-10.2 交付时替换为真实结果（4946 passed…），三处守卫白名单仅新增 `metrics.py`。

兼容与顺手项：

- 三处历史守卫测试白名单仅新增 `"metrics.py"`，正式引擎/执行层禁区不变；
- `reports/phase3B10_2_fund_backtest_engine.md` 第 55 行占位符已替换为真实完整结果；
- 未改 ETF 回测、基金研究、账本恒等式与门禁逻辑。

## 5. 仍未解决的问题及影响

1. **指标口径为 MVP 简单口径**：Sharpe 以日收益均值减无风险日利率除样本标准差年化；未做收益序列缺口剔除（引擎逐日对账失败即抛错，曲线天然连续）。
2. **年化采用自然日 365 天 exponent**：短区间（1 个自然日非交易日跨度但 >=2 交易日，如周五→周一仅 3 天）年化会放大，仅作研究参考，不适合作正式预期收益。
3. **汇总只认引擎产出的结构化结果**：手工篡改的 final_equity/费用/对账字段会被 fail-closed 拒绝，需经引擎真实运行生成结果。

（完）
