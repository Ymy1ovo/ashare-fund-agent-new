# 阶段 3B-12 场外基金回测分红处理（现金分红 / 红利再投）+ 两处顺手小修复

- 执行日期：2026-12-21（Asia/Shanghai）
- 基线提交：`6695c100cd28ff2d7d4275c434870e1ef18f11b3`（注：任务书基线落后于仓库实际 HEAD `7ccf1bac...`（3B-11），本阶段以仓库 HEAD 为准；分红表列名已只读核实：`fund_dividends(dividend_id, share_class_id, record_date, ex_date, pay_date, cash_per_share, per_10_raw, dividend_type, reinvest_nav, source, source_updated_at, ingested_at)`）
- 范围：最小增量扩展 `app/fund_backtest/`（models/ledger/engine/adapter/metrics）与页面两处改动；不改 ETF 回测与基金数据层；DB 严格只读；三门禁保持 False；汇总保持研究标记。
- 结论：**现金分红与红利再投已落地并纳入逐日对账守恒：资格份额、在途不享、重复派息拒绝、再投净值缺失 fail-closed、引擎现金vs再投手算差异精确；完整 pytest 4982 passed, 1 warning in 1499.87s（24:59），0 failed、0 skipped、exit 0。**

## 1. 模型（`models.py`）

- `DividendEvent`（frozen）：fund_code/ex_date/cash_per_share（有限正数，构造即校验）/record_date/pay_date/reinvest_nav（给出时必须有限正数）/source。
- `DividendRecord`（frozen 回执）：event_id、基金、除息/派息日、mode、资格份额、每份分红、总额、再投净值、新增份额、批次 id；`DividendEventReceipt` 为其别名。

## 2. 账本（`ledger.py` 最小增量）

- `apply_dividend(event, mode="cash", nav_on_ex_date=None)`：
  - mode 仅 cash/reinvest，否则 FundRuleError；
  - 资格份额 = 确认日 <= 除息日且剩余份额 >0 的批次之和（在途未确认申购不享）；
  - 现金：`available_cash += eligible*cash_per_share` 并累计 `dividend_cash_total`（即时到账口径，无应收科目，任一时刻守恒）；
  - 再投：净值优先 `event.reinvest_nav`，缺失时用除息日净值，两者缺失/非正/NaN/Inf 一律 FundRuleError；`new_shares=gross/nav`（免申购费），生成新 ShareLot（confirm_date=除息日，cost_cash=gross），累计 `dividend_reinvest_total`；
  - 防重复：`(fund_code, ex_date, cash_per_share)` 事件键重复应用抛 FundBacktestError；
  - 守恒式更新为 `equity == initial + realized + unrealized + dividend_income(cash+reinvest) - total_fees_paid`（容差 1e-6）：现金经可用现金、再投经新增份额市值进入权益，再投批次等额成本使 unrealized 在除息日不变、收入项如实增加 gross。首轮实现曾漏计再投项导致逐日对账失败，已由引擎端到端测试捕获并修正。

## 3. 引擎、适配器、指标、页面

- `FundBacktestConfig.dividend_mode`（默认 "cash"，仅 cash/reinvest）；`FundBacktestEngine(dividends=...)` 按除息日分桶，每日在结算与确认之后、当日新订单之前处理（再投无 reinvest_nav 时取当日净值，资格含当日确认批次）；`FundBacktestResult` 新增 `dividend_receipts/total_dividend_income`。
- `load_fund_dividends` 只读按份额与 ex_date 区间加载，坏值经 DividendEvent 校验 fail-closed，无记录返回 []；`run_fund_backtest_from_db` 自动加载并传入引擎（无分红表时按无分红兼容，坏数据仍抛错），无分红时结果与此前完全一致。
- `FundPerformanceSummary` 新增 dividend_cash_income/dividend_reinvest_income/total_dividend_income/dividend_count（默认 0）；汇总时与 result 总额在 1e-6 内不一致即抛 FundBacktestError。
- 页面：FundBacktestConfig 构造挪入 try/except（日期选错/初始资金为 0 不再弹裸堆栈）；新增「分红方式」单选（现金分红/红利再投）；指标区展示累计分红收入，确认流水区展示分红流水。

## 4. 测试结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 分红专项 RED | `load_fund_dividends` 不存在（ImportError，exit 2） | `red_new_tests.log` |
| 专项 GREEN（10.1~3B-12 共 6 文件） | **77 passed in 20.84s** | `green_new_tests.log` |
| 相关回归（基金研究/评分/组合/回测引擎/集成/涨跌幅/门禁/账本等） | **274 passed, 1 warning in 68.39s** | `related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **4982 passed, 1 warning in 1499.87s (0:24:59)** | `full_pytest.log` |

覆盖：现金资格份额与在途不享、再投 reinvest_nav 优先与除息净值回退及新批次 FIFO 天数、缺净值/非正/NaN/Inf/重复/非法 mode 全 fail-closed、引擎同序列现金vs再投后续上涨手算差异、只读加载与坏值拒绝、页面构造 AST 入try 检查、10.1~10.4 兼容回归全绿。

## 5. 安全与兼容证据

正式库前后只读快照完全一致（`formal_before.json` → `formal_after.json`）：SHA256 `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`、401,489,920 字节、mtime_ns `1797570560352060800`、integrity `ok`；前瞻 registry 与 62 归档集合哈希不变；三门禁仍 False（static_closed / 3B-9.23.v1）。适配器与页面全程 mode=ro 只读，测试只用内存/tmp 库。

顺手小修复：

- 页面 FundBacktestConfig 构造已入 try/except (FundRuleError, FundBacktestError)；
- `reports/phase3B11_fund_backtest_dashboard.md` 第 28 行占位符已替换为真实完整结果（已核验落盘 diff）。

## 6. 仍未解决的问题及影响

1. **分红处理时点**：引擎在当日确认后处理分红，故除息日当日确认的申购份额享有分红；若业务口径以登记日（record_date）为准，应另行按记录日资格建模，本阶段按任务给定的确认基准口径实现。
2. **现金分红即时到账**：不建模 pay_date 前的应收等待期，pay_date 仅记录在回执上；如需派息日到账语义需新增在途分红科目。
3. **再投批次成本**：再投份额成本为分红总额（免费），后续赎回按 FIFO 与新批次持有天数计费，与公募惯例一致。

（完）
