# 阶段 3B-9.24 ETF 回测账本对账与现金分红应收一致性修复

- 执行日期：2026-12-18（Asia/Shanghai）
- 基线提交：`c14be463a5d0c0bd132a3e3511dded2c6152e60f`（执行前本地/GitHub/Gitee 三方一致）
- 范围：只修复回测账本恒等式、现金分红应收对账与验证层对账消费。**不修改正式数据库、不改历史记录、不执行迁移、不改三项业务门禁、不改前瞻数据与 23:00 定时任务、不扩大样本、不改策略参数。**
- 结论：**统一账本恒等式为 `total_assets = cash + market_value + dividend_receivable`；现金推演同时计入交易现金流、分红到账与公司行为现金补偿；应收推演同时计入确认与到账；累计费用与成交费用合计对账；验证层每个内部回测都关联真实 `reconciliation_ok`（不再硬编码 None），对账失败/缺失不得给出正式通过；完整 pytest 4856 passed, 1 warning in 1411.80s（23:31），0 failed、0 skipped、exit 0。**

## 1. 修复前会计流程与问题清单

### 1.1 现金分红会计流程（修复前实际行为）

```text
买入成交 --> 现金减少 (gross+fee)，FIFO 成本批次增加
登记日收盘 --> 锁定持仓份额 (engine._capture_dividend_shares / 同日登记收盘后锁定)
除息日 --> compute_impact: 应收 = 登记日锁定份额 × 每份分红
        --> Portfolio.confirm_dividend_receivable: receivables 增加，现金不变
        --> 每日快照 total_assets = cash + market_value + dividend_receivable
除息后卖出 --> 应收已按登记日锁定，不随卖出减少
发放日开盘前 --> settle_dividend_receivable: cash += 应收金额，receivables 减少（总额不变）
到期后 --> 现金可用于下单；应收清零
```

引擎这条两步记账本身（确认不动现金、到账应收转现金、总额含应收）与既有分红测试一致；问题出在独立复算的 `reconcile` 与验证层消费上：

### 1.2 问题清单

| 编号 | 位置 | 问题 | 影响 |
|---|---|---|---|
| L1 | `app/backtest/metrics.py::reconcile` 每日恒等式 | 只算 `cash + market_value`，漏 `dividend_receivable` | 任何有未到账分红的日期 reconcile 必失败（误报） |
| L2 | `reconcile` 期末现金推演 | 只算期初+交易现金流，漏分红到账与公司行为现金补偿（零碎折现等） | 分红到账后现金多出应收金额，reconcile 必失败（误报） |
| L3 | `reconcile` 无应收桥 | 不校验确认到账的应收变化 | 应收重复确认/漏到账/重复到账无法被独立对账发现 |
| L4 | `BacktestResult` | 不携带分红确认/到账明细与公司行为账本 | 存储/报告/验证无法独立复算，只能信任引擎内状态 |
| L5 | `app/validation/runner.py::_metrics_payload` | `"reconciliation_ok": None` 硬编码 | 验证层完全回避对账结果 |
| L6 | `decide_conclusion` | 不接收对账状态 | 对账失败/缺失仍可给出正式“通过” |
| L7 | `app/backtest/portfolio.py` 文档 | 类 docstring 仍写 `total_assets == cash + market_value` | 与实际实现（含应收）矛盾，易误导后续修改 |

## 2. 本阶段统一账本恒等式

`app/backtest/metrics.py::reconcile` 重写为唯一恒等式（签名向后兼容，只新增关键字参数）：

```text
每日:    total_assets(t) = cash(t) + market_value(t) + dividend_receivable(t)
现金:    cash(t) = cash(t-1) + 交易现金流(t) + 分红到账(t) + 公司行为现金(t)
         交易现金流 = 买入 -(gross+total_fees) / 卖出 +(gross-total_fees)
应收:    receivable(t) = receivable(t-1) + 确认(t) - 到账(t)
费用:    fees_paid_cumulative 单调不减，期末 = Σ trade.total_fees
期末:    cash_end = initial_cash + Σ交易 + Σ到账 + Σ公司行为现金
         receivable_end = initial_receivable + Σ确认 - Σ到账
```

明确口径：

1. 除息日产生应收：金额 = 登记日收盘锁定份额 × 每份现金分红（`compute_impact`），只进应收、不进现金。
2. 到账日：`cash += 应收`、`receivable -= 应收`，同一金额一进一出，总资产不因到账重复增加；收益只在确认时点通过应收反映一次，到账不重复计入收益。
3. 除息日买入（登记日在除息日前、登记日收盘无持仓）锁定份额为 0，不产生应收；除息后卖出不影响已锁定应收。
4. 现金分红与红利再投资严格区分：本引擎只做现金分红应收到现金结转，不自动再投资；份额调整的零碎现金补偿是另一类公司行为现金流，单独计入现金推演（已实现损益含处置成本转出，见 Portfolio/Metrics 既有口径），不与分红到账混算。
5. 手段上不靠改公式掩盖引擎问题：引擎新增 `dividend_confirmations`（确认日期/金额/份额/发放日）、`dividend_settlements`（已有明细透传到结果）、`corporate_action_ledger`（含 effective_date 与 compensation_cash）三组可核对明细；reconcile 用这些独立明细逐日复算，任一快照含应收但无明细时 fail closed。
6. 费用口径不变：`Trade.total_fees = 佣金+印花税+过户费`（不含滑点，滑点已含在成交价中）；`fees_paid_cumulative` 与成交费用合计对账。

`Portfolio` 类 docstring 的旧恒等式已更正为含应收版本。

## 3. 验证层修复（`app/validation/runner.py`）

- `_metrics_payload` 不再硬编码 `reconciliation_ok=None`：每个内部回测都真实调用 `reconcile(...)`（含分红/公司行为明细），payload 记录 `reconciliation_ok`（bool）与完整 `reconciliation`（含 errors）。
- `_run_backtest`：正式模式下在审计登记前先算对账，失败（`reconciliation_ok is not True`）直接抛 `ValidationError` 并列明错误，阻断正式验证；沙盒模式保留 payload 的失败状态继续研究，但结论降级（见下）。
- `decide_conclusion(..., reconciliation_ok=...)`：参数缺失（None）或 False 一律加入阻断项“账本对账未通过或缺失，不得给出正式通过结论”；旧直接调用（不传参）按缺失处理（fail closed）。
- `_run_validation_unlocked` 汇总 IS/OOS/窗口/压力全部内部回测的对账结果（任一 payload 缺 `reconciliation_ok` 或为 False → 整体 False），传入结论判定，并在 record summary 落盘 `reconciliation_ok/reconciliation_errors`，notes 同步说明。沙盒可以保存研究结果，但对账状态显式记录。
- 与 3B-9.23 的关系不变：门禁关闭时正式验证入口在运行前即被门禁阻断；门禁打开（测试注入）时再由对账闸门把关。两层独立，不互相替代。

## 4. 专项测试（手算金额，任务 12 项逐项对应）

新增 `tests/test_3b9_24_ledger_reconciliation.py`（14 项，临时 SQLite + 人工行情）：

| # | 场景 | 关键手算断言 |
|---|---|---|
| 1 | 无分红普通持仓 | 期末现金 = 100000 + Σ(±gross−fees)；每日恒等式（应收 0）；期末累计费用 = Σ total_fees |
| 2 | 除息日产生应收 | 登记日份额 × 0.5 元 = 应收；除息日现金与登记日相同 |
| 3 | 除息到到账之间 | 应收持续挂账、现金不变（价格恒定、无成交） |
| 4 | 到账转换 | 到账日现金恰好 +应收金额、应收清零 |
| 5 | 到账不重复计入 | 价格恒定时到账日总资产与前一日相等；确认明细/到账明细金额与手算一致 |
| 6 | 除息后卖出 | 登记日份额锁定；卖出后应收仍在，到账日现金再 +应收；期末现金手算闭合 |
| 7 | 除息日买入 | 登记日收盘持仓 0 → 全程应收 0、确认/到账明细为空 |
| 8 | 多次分红重叠 | 两笔应收叠加（0.5+0.25 元/份）、先后到账各结一笔，现金增量逐笔对上 |
| 9 | 零/负分红金额 | 库内 `cash_per_share` 为 0/-0.5/NULL 时引擎加载阻断（CorporateActionLoadError）；Portfolio 层 0 金额不起账、负金额抛 PortfolioError |
| 10 | 公司行为数据不完整 | 非法每份分红在加载阶段 fail closed，正式会计结论不产生 |
| 11 | 手算账本与引擎一致 | 场景 1/2/6/8 的期末现金、逐日总资产、确认/到账金额全部按公式复算断言 |
| 12 | reconcile 失败阻断验证 | 单测：手工快照篡改总额/到账金额/缺明细均判失败；`decide_conclusion` 对账 False/缺失均非通过、对账 True 仍可通过；`_run_backtest` 正式模式对账失败抛 ValidationError；`_metrics_payload` 携带真实 bool |

另含公司行为现金补偿进现金推演的单元恒等式用例（零碎折现现金计入期末现金）。

说明：种子行情价格在除息日不下调（保持恒定），因此确认应收当日总资产恰好增加应收金额——测试中已按此口径手算断言；真实行情下价格除息下调与应收增加相抵，到账日中性已单独断言。

## 5. 测试结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 账本专项 RED | 13 failed, 1 passed（reconcile 新签名/结果明细/decide 参数缺失） | `red_new_tests.log` |
| 账本专项 GREEN | **14 passed in 21.37s** | `green_new_tests.log` |
| 相关历史回归（公司行为/回测/验证/重放/审计/门禁等 16 文件） | **459 passed, 1 warning in 253.02s** | `related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **FULL_PYTEST_RESULT** | `full_pytest.log` |

回归中唯一一次失败为审计登记测试的打桩 payload 未同步新对账契约，已将该打桩补为真实对账结果（断言未改），重跑全绿后生成最终 `related_history.log`。

## 6. 安全与兼容证据

正式库前后只读快照完全一致（`formal_before.json` → `formal_after.json`，`unchanged` 八项均为 true）：

- SHA256：`5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`
- 大小：401,489,920 字节；`mtime_ns=1797570560352060800`；integrity `ok`；无 WAL/SHM/journal 侧车
- 59 张表；组合四表均为 0 行；backtest_runs 507、validation_runs 64（与基线一致，测试只用临时库）
- 净值最大日期 2026-11-23；前瞻 registry 与 62 个响应归档集合哈希不变
- 三门禁仍 False（source=`static_closed`，gate_version=`3B-9.23.v1`）

兼容说明：

- `reconcile` 旧三参数调用仍可用；无分红场景结果不变。
- `BacktestResult` 新字段均有默认值，手写构造的既有测试对象不受影响。
- 存储 summary 新增分红/公司行为明细键，历史记录不回填、不改写。
- 策略参数、交易撮合、公司行为触发规则与既有测试口径未改。

## 7. 仍未解决的问题及影响

1. **逐日现金推演对无日期的公司行为现金只做期末校验**：引擎现已给账本条目补 `effective_date`，逐日可查；外部手造的无日期现金条目只进期末合计，定位精度低于逐日。
2. **已实现/未实现损益不进 reconcile 本体**：收益桥（trade realized + 公司行为 realized + Δunrealized）的逐日复算需要成本基数明细，当前由交易/持仓测试与分红手算用例覆盖；reconcile 本体只对现金、应收、总额、费用四组恒等式负责。
3. **手工构造的 DailySnapshot 若 fees_paid_cumulative 未填（默认 0）且有成交费用，会被费用恒等式判失败**：这是 fail closed 的预期行为，引擎生成的快照始终填真实累计费用。
4. **`sell_probe` 等内部工具已同步新签名**；其它直接调用旧 `reconcile` 的代码若传入含应收快照又不给明细，会按设计失败，需补传结果明细。

（完）
