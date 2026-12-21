# 阶段 3B-10.2 独立场外基金回测引擎（MVP 第2步）：日净值驱动、定投/申赎调度与逐日对账

- 执行日期：2026-12-21（Asia/Shanghai）
- 基线提交：`6695c100cd28ff2d7d4275c434870e1ef18f11b3`
- 范围：只扩展独立包 `app/fund_backtest/`（新增 `engine.py`，`__init__` 导出）；不改 `app/backtest/`、`app/fund/` 既有逻辑；不写正式数据库、无迁移；三门禁保持 False。
- 结论：**引擎按“净值校验→到账结算→在途确认（申请日T未知价）→当日新单→日终对账”逐日滚动，缺失/NaN/Inf/非正净值与非法日历一律 fail-closed 抛 FundRuleError，逐日对账失败抛 FundBacktestError；DCA/单笔调度纯函数生成订单由引擎统一校验；完整 pytest 4946 passed, 1 warning in 1493.75s（24:53），0 failed、0 skipped、exit 0。**

## 1. 引擎与契约（`app/fund_backtest/engine.py` 新增）

- `FundBacktestConfig`：区间日期合法且 start<=end、initial_cash>0 有限、`allow_end_pending` 显式布尔。
- `DailyEquityPoint` / `FundBacktestResult`：逐日现金/在途/市值/权益/费用/已实现/未实现/对账状态；结果含确认回执、被拒订单（原因结构化）、期末在途、最终对账、终值与总收益。
- `validate_trading_days`：非空、升序、去重、合法日期，否则 FundRuleError。
- 净值契约：引擎构造时全量校验净值映射（日期合法、值有限正数）；运行中涉及持仓/今日订单/确认订单的基金当日或申请日净值缺失同样 fail-closed，禁止前值填充或跳过。
- `nav_records_to_map(records)`：接受 `(fund_code, NavRecord)` 条目或带 `fund_code` 的记录；仅 `nav_status=="normal"` 且 unit_nav 有限正数，重复 (code,date) 拒绝。

每日顺序（严格、无未来函数）：

1. 校验当日持仓基金与当日新订单基金的当日净值；
2. `settle_date==d` 的已确认赎回先结算到账；
3. `confirm_date==d` 的在途单按**申请日 T 净值**确认（测试以 T=2.0 对 T+1=9.0 证明不用次日/前日价）；
4. `trade_date==d` 新单按输入顺序提交：确认日=日历第 i+purchase/redeem_confirm_days 个交易日、到账日=第 i+redeem_settle_days 个；超出日历（确认/到账日无定义）显式记 rejected（`confirm_date_outside_calendar`）；余额/份额/最小额不足记 rejected（结构化原因+异常类型），不静默吞掉；
5. 日终以当日净值对全部持仓基金对账，任一日失败抛 FundBacktestError；期末在途按 `allow_end_pending` 保留估值对账或显式报错。

非交易日（不在日历内）与区间外订单在运行前显式记 rejected，不生成任何订单。

## 2. 定投/单笔调度（纯函数）

- `build_lump_sum_order(fund_code, trade_date, amount, order_id=...)`。
- `build_dca_orders(..., frequency="every_n_days"|"monthly_first"|"weekly_first", step=5, start_date/end_date)`：仅生成订单（order_id 确定性），仍由引擎统一校验余额/费率/未知价确认；非法频率/步长/金额/日历抛 FundRuleError。

## 3. 专项测试（任务 9 项对应）

新增 `tests/test_3b10_2_fund_backtest_engine.py`（22 项含参数化，内存净值）：

1. T+1 未知价确认用 T 日净值（2.0 而非次日 9.0）；
2. 申购→确认→赎回→确认→到账多日生命周期，赎回款在到账前不可用于新申购、到账当日先结算后可用（同日新申购成功，提前一日同额被拒并入 rejected）；
3. DCA 每5交易日生成 3 期、余额不足期次被拒且对账全程 True；月首/周首调度日期正确；
4. 多批次定投后 FIFO 赎回跨批次拆算持有天数与费率（含 <7天 1.5%、>=7天 0.5%）；
5. 净值缺失/NaN/Inf/0/负数 fail-closed（构造期全量校验 + 运行期涉及日校验）；
6. 日历空/乱序/重复/非法日期抛 FundRuleError；
7. 每日 `reconcile_ok` 全 True 且终值手算（买入后净值 2.0→3.0）误差 <1e-6；
8. `nav_records_to_map` 适配与异常状态/空值/NaN/重复拒绝；
9. 期末在途（确认日落在区间外但在日历内）时权益与对账守恒；`allow_end_pending=False` 时显式报错；非交易日与超出日历的订单被显式拒绝。

RED：`app.fund_backtest.engine` 不存在（collection error，exit 2）。
GREEN：核心+引擎专项合计 **45 passed in 22.82s**（含 4 项更新后的文件白名单守卫）。

## 4. 测试结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 引擎专项 RED | 模块不存在（collection error） | `red_new_tests.log` |
| 核心+引擎专项 GREEN | **45 passed in 22.82s** | `green_new_tests.log` |
| 相关回归（基金研究/评分/组合/回测引擎/集成/涨跌幅等） | **188 passed, 1 warning in 41.89s** | `related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **4946 passed, 1 warning in 1493.75s (0:24:53)** | `full_pytest.log` |

## 5. 历史守卫同步与文档

- 三处历史守卫测试的 `app/fund_backtest` 文件白名单仅新增 `"engine.py"`，正式引擎/执行层禁区与其余禁区不变。
- `reports/phase3B10_1_fund_backtest_core.md` 第 42 行占位符已替换为真实完整结果（4924 passed…）。

## 6. 安全与兼容证据

正式库前后只读快照完全一致（`formal_before.json` → `formal_after.json`）：SHA256 `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`、401,489,920 字节、mtime_ns `1797570560352060800`、integrity `ok`；前瞻 registry 与 62 归档集合哈希不变；三门禁仍 False（static_closed / 3B-9.23.v1）。同时 `reports/phase3B10_1_fund_backtest_core.md` 第 42 行占位符已替换为真实结果（4924 passed, 1 warning in 1427.07s (0:23:47)），三处守卫测试白名单仅新增 `engine.py`。

## 7. 仍未解决的问题及影响

1. **确认日超出日历直接拒绝订单**：区间末尾的申购/赎回若确认/到账日无对应交易日历条目，会被显式拒绝而非保留在途——调用方应把日历备齐到到账日之后。
2. **净值在构造期全量校验**：无关日期的坏净值也会导致构造失败（fail-closed 从严），与“只校验涉及日”相比更严格；数据接入层需先清洗。
3. **引擎为内存逐日滚动**：无数据库持久化与恢复；后续步骤若做落库需另行设计存储与重放（本阶段不做）。

（完）
