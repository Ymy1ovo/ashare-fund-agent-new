# 阶段 3B-10.1 独立场外基金回测模块（MVP 第1步）：核心模型、费率阶梯与 FIFO 份额账本

- 执行日期：2026-12-21（Asia/Shanghai）
- 基线提交：`6695c100cd28ff2d7d4275c434870e1ef18f11b3`
- 范围：新建独立包 `app/fund_backtest/`（models/fees/ledger），**不修改** `app/backtest/` 与 `app/fund/` 既有逻辑，不写正式数据库、不做迁移；测试全部内存对象。
- 结论：**首批 OTC 基金回测核心已落地：强校验的费率阶梯（外扣/内扣/折扣、赎回天数阶梯，缺失/重叠/未匹配一律 FundRuleError）、FIFO 份额账本（申购提交→T日未知价确认→赎回预占→FIFO确认→到账结算）、FeeRuleRecord 适配器与守恒对账全部可用；完整 pytest 4924 passed, 1 warning in 1427.07s（23:47），0 failed、0 skipped、exit 0。**

## 1. 模块定位

`app/fund_backtest/__init__.py` 明示：独立场外基金回测 MVP 研究模块，不作为正式投资建议；三项业务门禁未触碰（保持 False）。

## 2. 核心模型（`models.py`）

- 异常：`FundBacktestError`，子类 `FundRuleError`（规则/费率 fail-closed）、`InsufficientBalanceError`、`InsufficientSharesError`。
- `FeeTier`：rate 非负且 <=0.10（超出抛 FundRuleError）；金额档下限含、上限不含；天数档下限含、上限是否含由 `holding_days_max_inclusive` 明确（默认 False=不含）；提供 `from_fee_rule_record()` 适配 `app.fund.models.FeeRuleRecord`（rate 缺失抛错、verified 仅 official/verified 证据等级为 True）。
- `FundRuleSpec`：确认/到账天数（settle>=confirm）、费率模式仅 outer/inner、折扣 (0,1]、最小申购/赎回、tier_order 唯一性均在构造时校验；空档位表允许构造但解析时抛错。
- `ShareLot`（FIFO 批次：申请日/确认日/初始与剩余份额/确认净值/含费成本）、`OrderRequest`（purchase+amount / redeem+shares）、`PendingOrder`（在途+预占明细）、`FeeBreakdown`、`TradeConfirmation`（含逐批 lot_consumptions）。

## 3. 费率纯函数（`fees.py`）

- 申购外扣：`net = gross/(1+effective)`、`fee = gross-net`；内扣：`fee = gross*effective`。`effective = tier.rate * purchase_discount`（如 1.5%×0.1折=0.15%）。金额必须唯一命中档位，空表/无匹配/重叠全部抛 FundRuleError；gross<=0 或 nav<=0 抛错（nav 未传时 shares=0，由账本在确认时注入）。
- 赎回：按自然日持有天数唯一匹配档位（<7天1.5%/7~29天0.5%/>=30天0% 的边界由测试逐日验证）；`gross=shares*nav`、`fee=gross*rate`；**不乘 purchase_discount**（测试以 0.1 折规则验证赎回费不变）。
- `calc_holding_days` 按自然日差，倒序/非法日期抛 FundRuleError。

## 4. FIFO 账本（`ledger.py`）

- `submit_purchase`：验最小申购额与可用现金（不足抛 InsufficientBalanceError），立即扣减 available→pending_purchase_cash 并登记在途单。
- `confirm_purchase`：按 T 日净值（未知价语义，测试以 T=2.03 对 T-1=1.0 区分）计算费用与份额，生成 ShareLot（confirm_date=确认日），重复确认拒绝。
- `submit_redeem`：按 (confirm_date, lot_id) FIFO 预占可用份额（预占不改变 lot.remaining，避免重复提交同一份额），超额抛 InsufficientSharesError。
- `confirm_redeem`：逐批按持有天数与赎回费档位结算，汇总净额进 pending_redeem_cash；重复确认拒绝。已实现损益为毛口径（gross−净成本），赎回费经 total_fees_paid 单独扣除。
- `settle_redeem`：在途赎回款转回 available_cash，重复结算拒绝。
- `total_equity` = available + pending_purchase + pending_redeem + 持仓市值（含被预占但未确认消耗的份额按剩余份额估值）。
- `reconcile`：校验现金/在途非负、在途与订单合计一致、批次剩余/消耗守恒、以及 `equity == initial + realized + unrealized − total_fees_paid`（容差 1e-6，多笔申购/部分赎回/跨批次赎回后均验证通过）。

## 5. 测试结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 核心专项 RED | `app.fund_backtest` 不存在（collection error，exit 2） | `red_new_tests.log` |
| 核心专项 GREEN | **19 passed in 18.43s** | `green_new_tests.log` |
| 相关回归（基金研究/评分/组合/回测引擎/涨跌幅等） | **157 passed, 1 warning in 38.47s** | `related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **4924 passed, 1 warning in 1427.07s (0:23:47)** | `full_pytest.log` |

覆盖任务 8 类要求：外扣含1折/内扣精确值、赎回阶梯边界与折扣无关、缺失/重叠/未匹配/非正/非法 mode 全抛 FundRuleError、分两批 FIFO 跨批次拆算不同持有天数与费率、未知价 T 日净值语义、完整生命周期与防重复/防超额、FeeRuleRecord 适配器、reconcile 守恒。

## 6. 安全与兼容证据

正式库前后只读快照完全一致（`formal_before.json` → `formal_after.json`）：SHA256 `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`、401,489,920 字节、mtime_ns `1797570560352060800`、integrity `ok`、无侧车；前瞻 registry 与 62 归档集合哈希不变；三门禁仍 False（static_closed / 3B-9.23.v1）。完整测试首轮发现 4 项历史守卫测试按旧阶段口径禁止任何 `*fund*backtest*` 路径，已按本阶段授权边界收窄：正式引擎/执行层禁区不变，仅豁免已授权的 `app/fund_backtest` 核心包且限制其文件集合为 models/fees/ledger/__init__，断言意图未放松；修正后完整测试全绿（见 `related_fix.log`）。

兼容说明：新包为纯新增，不修改 ETF 回测与基金研究既有逻辑；适配器只读 `FeeRuleRecord` 字段，不写正式库。

## 7. 仍未解决的问题及影响

1. **本阶段只做核心规则与账本**：数据库回测引擎（净值序列驱动、订单生成）与报告页留待后续步骤；当前账本需上层逐日喂入净值与订单。
2. **费率区间约定**：金额上限默认不含、天数上限默认不含（可显式 inclusive）；接入真实基金费率表时须按公告原文逐档核对边界，不能套用默认。
3. **赎回预占在确认前不扣减 lot.remaining**：total_equity 按剩余份额估值（含预占）守恒；上层若另行维护可用份额口径需以账本 `available_shares` 为准。
4. **规则未验证标记不阻断研究运行**：`verified=False` 的档位在研究沙盒可用于计算，但不可作为正式费率依据。

（完）
