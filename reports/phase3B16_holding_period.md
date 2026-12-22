# 阶段 3B-16 场外基金回测进阶（三）：持有期锁定 / 滚动持有基金规则

- 执行日期：2026-12-22（Asia/Shanghai）
- 基线提交：`230cba24dbd34e87c6a9dac96f8483af442d572e`（3B-15 已通过独立验收；开工前核对）
- 范围：新增独立纯内存模块 `app/fund_backtest/holding.py`、专项测试 `tests/test_3b16_holding_period.py`；在 `FundRuleSpec` 增加 `holding_period_mode` / `holding_period_days` 并在账本赎回路径接入锁定校验；只读 DB 适配与页面 6/8 增加显式持有期配置；同步 3 个历史守卫白名单（仅追加 `holding.py`）。未修改正式数据库、无迁移；三门禁保持 False。
- 结论：**持有期锁定/滚动持有基金规则已落地：支持 `none`（无限制）、`lock`（确认日起锁定 N 个自然日，解锁后任意交易日可赎回）、`rolling`（确认日起每 N 个自然日仅到期日可赎回，未赎回自动滚入下一周期）；按赎回申请日判断资格，FIFO 仅消耗可赎回批次，锁定份额不足时整笔拒绝（不部分成交、不静默跳过）；数据库无结构化持有期天数，名称含“持有期/滚动持有/最短持有”特征时未显式配置一律 fail-closed。完整 pytest 5045 passed, 1 warning in 1513.87s（25:13），0 failed、0 skipped、exit 0；正式库与前瞻资产前后快照完全一致，三门禁保持 False。**

## 1. 数据核查与设计边界

- 正式库只读核查：`fund_share_classes.min_holding` 149 条全部为 NULL（且字段语义为最低持有份额而非持有期天数）；`fund_fee_rules` 仅有申购/赎回/管理/托管/销售服务费率档位与持有天数费率分段，没有结构化“持有期锁定天数/滚动周期”字段；`fund_lifecycle_events` 无持有期事件类型。因此不猜测、不从名称静默推断天数，持有期规则必须显式配置。
- 规则语义：
  - `holding_period_mode="none", holding_period_days=0`：默认值，保持既有普通开放式基金行为完全兼容。
  - `lock`：每笔份额批次自确认日起锁定 N 个自然日；申请日 >= 确认日 + N 时可赎回，之后任意交易日可赎回。
  - `rolling`：每笔份额批次以确认日为锚点，每 N 个自然日为一个滚动持有期；仅在周期到期日（`(申请日-确认日) % N == 0` 且持有 >= N 天）可申请赎回；未赎回自动进入下一周期，下一开放日为后续 N 天整倍数日期。
  - 资格判断使用赎回申请日 `order.trade_date`；赎回费仍按既有自然日持有天数（确认日到赎回确认日）匹配费率档位，二者互不替代。
- 边界与 fail-closed：规则参数非法/不成对/布尔/非整数/负值/`none` 配非零天数一律抛 `FundRuleError`；批次确认日晚于申请日抛 `FundRuleError`；锁定份额不足时整笔抛 `InsufficientSharesError`（原因含“持有期锁定”与下一开放日），由引擎记录到 `rejected_orders`；现金分红/红利再投批次按自身确认日（再投为除息日）独立计算持有期。

## 2. 代码变更

- 新增 `app/fund_backtest/holding.py`：
  - `VALID_HOLDING_PERIOD_MODES = ("none", "lock", "rolling")`、`HOLDING_PERIOD_HINT_KEYWORDS`。
  - `normalize_holding_period(mode, days)`：规范化并 fail-closed 校验。
  - `detect_holding_period_hint(*names)`：按“持有期/滚动持有/最短持有”识别名称提示（仅提示/守卫，不推断天数）。
  - `holding_period_state(lot, trade_date, rule)`：单批次持有期状态（含 `locked`、`holding_days`、`unlock_date`、`next_open_date`）。
  - `summarize_redeemable(lots, reserved_by_lot, fund_code, trade_date, rule)`：汇总可赎回/锁定份额及最早下一开放日。
- 修改 `app/fund_backtest/models.py`：`FundRuleSpec` 增加 `holding_period_mode: str = "none"`、`holding_period_days: int = 0` 及构造期校验。
- 修改 `app/fund_backtest/ledger.py`：新增 `redeemable_shares()`、`locked_shares()`；`submit_redeem()` 先校验总可用份额，再按持有期状态过滤锁定批次，按 FIFO 仅从可赎回批次分配，不足时整笔拒绝并带“持有期锁定”原因；对账与估值口径不变。
- 修改 `app/fund_backtest/adapter.py`：
  - `build_rule_from_db(..., holding_period_mode=None, holding_period_days=None)`：默认普通基金 `none/0`；基金名称含持有期特征时未显式提供规则或显式选择 `none` 一律 fail-closed；显式 `lock/rolling` 经校验后写入规则。
  - `list_funds_for_backtest()` 增加 `holding_period_hint` 字段（不改变既有字段与排序）。
  - `run_fund_backtest_from_db()` 的 `rule_overrides` 允许 `holding_period_mode/holding_period_days`。
- 修改 `app/fund_backtest/portfolio.py`：`_RULE_OVERRIDE_KEYS` 增加 `holding_period_mode/holding_period_days`，多基金组合 DB 适配支持持有期覆盖。
- 修改 `app/fund_backtest/__init__.py`：导出持有期相关常量与函数。
- 页面：
  - `dashboard/pages/6_场外基金回测.py`：新增“持有期规则”（无持有期限制/最短持有期锁定/滚动持有期）与“持有期天数（自然日）”控件；`fund_label` 增加 `[持有期提示]`；对名称含持有期特征但选择 `none` 的基金通过 `validate_holding_period_choice` fail-closed；手动假设费率与 DB 规则路径均透传持有期参数。
  - `dashboard/pages/8_多基金组合定投回测.py`：新增统一持有期规则/天数控件并写入 `build_rule_overrides`；所选基金名称含持有期特征时显示 fail-closed 提示；保留既有全部功能与研究沙盒标识。
- 守卫白名单同步（仅追加 `"holding.py"`）：`tests/test_3b4_3_data_quality.py`、`tests/test_research_3b3_fund_data.py`、`tests/test_research_3b4_1_critical_sources.py`（两处）。

## 3. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-16 专项测试 | **17 passed in 15.20s**（exit 0） | `reports/evidence/phase3B16/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11 + 3B-12 + 3B-14 + 3B-15 + 3B-16） | **406 passed in 29.34s**（exit 0） | `reports/evidence/phase3B16/related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5045 passed, 1 warning in 1513.87s (0:25:13)**（0 failed, 0 skipped, exit 0） | `reports/evidence/phase3B16/full_pytest.log` |

专项覆盖：规则字段与 helper 全量 fail-closed；lock 锁定/解锁边界；rolling 第一周期/跨周期到期日与下一开放日；名称提示识别；账本可赎回/锁定份额 API；引擎锁定拒绝与解锁日成功；FIFO 跳过锁定批次且超可赎回份额整笔拒绝（不部分成交）；红利再投批次按自身确认日锁定；默认 none 兼容；临时 SQLite 只读适配（名称提示未配置/显式 none fail-closed、显式 lock/rolling 生效、文件 SHA256 不变、未知覆盖键拒绝）；多基金组合持有期覆盖；页面 6/8 helper 与静态控件检查、无违禁建议措辞。

## 4. 安全与证据

- 正式库前后只读快照一致：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`、401,489,920 字节、mtime_ns `1797570560352060800`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `067521d7cf14a0b81f27481b1995ce612e0033d70614cac609312d70d73f8d5d`、82 个响应文件、`response_set_sha256=14970ee4be2cd6ad4317d3fae3c11399922e3c80311f715cc37ee8cbfeca10c4`。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未改动 23:00 前瞻采集任务、registry、原始响应与样本数量；未执行任何数据库迁移；未修改 `fees.py`、`engine.py`、`metrics.py`、`report_export.py`；完整 pytest 后未出现额外工作区副作用。

## 5. 已知限制

1. 数据库没有结构化持有期天数/滚动周期字段，持有期规则为显式研究假设（页面手工配置/API 显式覆盖）；名称含“持有期/滚动持有/最短持有”特征但未显式配置时 fail-closed，不自动推断天数。
2. 滚动持有期按自然日周期到期日判断，未实现非交易日顺延/开放窗口规则；若到期日非交易日，需在下一周期到期日或后续交易日历中显式评估。
3. 持有期资格按赎回申请日（`trade_date`）判断；确认日/到账日仍按既有 T+N 规则。
4. 页面 8 的持有期规则统一应用于所选基金，暂不支持单基金独立持有期配置；单基金页面 6 可按基金单独配置。
5. 管理费/托管费显式核对留待下一阶段 3B-17。

## 6. 本轮文件清单

- 新增：`app/fund_backtest/holding.py`
- 新增：`tests/test_3b16_holding_period.py`
- 修改：`app/fund_backtest/models.py`、`ledger.py`、`adapter.py`、`portfolio.py`、`__init__.py`
- 修改：`dashboard/pages/6_场外基金回测.py`、`dashboard/pages/8_多基金组合定投回测.py`
- 修改（仅白名单追加）：`tests/test_3b4_3_data_quality.py`、`tests/test_research_3b3_fund_data.py`、`tests/test_research_3b4_1_critical_sources.py`
- 新增证据：`reports/evidence/phase3B16/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B16_holding_period.md`；修改：`CHANGELOG.md`
