# 阶段 3B-10.4 场外基金回测只读数据适配器（连接 app/fund 数据层 → app/fund_backtest）

- 执行日期：2026-12-21（Asia/Shanghai）
- 基线提交：`6695c100cd28ff2d7d4275c434870e1ef18f11b3`（注：本阶段实际基线为上一阶段提交 `5f64c0771c92f6b01618efb8daed29d8f3c97579`，任务书基线行与仓库 HEAD 不一致，已以仓库 HEAD 为准；见第 6 节说明）
- 范围：只扩展独立包 `app/fund_backtest/`（新增 `adapter.py` 与导出），不修改 `app/backtest/` 与 `app/fund/`；数据库访问严格只读（SQLite URI `mode=ro`）；测试只用 tmp_path 临时 SQLite；三门禁保持 False；输出保持 `research_only=True / is_formal_advice=False`。
- 结论：**只读适配层已落地：按真实 schema（fund_master/fund_share_classes/fund_nav_daily/fund_fee_rules）加载净值与费率档位，异常净值/状态 fail-closed，缺费率时 require_fee_tiers 显式抛错，run_fund_backtest_from_db 一步串联加载→规则→订单→引擎→汇总；完整 pytest 4968 passed, 1 warning in 1727.26s（28:47），0 failed、0 skipped、exit 0。**

## 1. 真实 schema 核查（不猜列名）

只读打开正式库确认：

- `fund_master(fund_id, fund_code_primary, ...)`
- `fund_share_classes(share_class_id, fund_id, share_class_code, is_primary, min_purchase, ...)`
- `fund_nav_daily(share_class_id, nav_date, nav_kind, unit_nav, ..., nav_status)`
- `fund_fee_rules(share_class_id, fee_type, tier_order, lower_bound, upper_bound, rate, holding_days_min, holding_days_max, holding_days_max_inclusive, source, evidence_level, ...)`，赎回费类型在库中为 **`redemption`**（非 'redeem'），适配器已按真实值映射；管理/托管/销售服务费类型不进入申赎档位。

## 2. 适配器实现（`app/fund_backtest/adapter.py` 新增）

- `_ro_connect`：SQLite URI `?mode=ro` 只读连接（写操作在连接层即被拒绝），文件不存在 fail-closed。
- 份额解析：先按 `share_class_code` 精确匹配，找不到则按 `fund_code_primary` 取主份额（`is_primary` 优先）；基金不存在抛 FundRuleError。
- `load_fund_nav_map(db_path, fund_codes, start, end)`：只读查询区间内 `nav_kind='net_value'` 行，组装 `NavRecord` 并经 `nav_records_to_map` 严格校验（异常状态/None/Inf/非正全部抛 FundRuleError）；交易日集合采用**并集口径**：所请求基金在区间内实际出现的有效净值日升序去重，缺失日不填造，引擎在涉及日缺净值时仍会 fail-closed。多基金日历不一致时以并集为准并可能在引擎处报错——调用方应保证各基金净值日完整。
- `load_fund_fee_tiers`：只读加载 purchase/redemption 档位，逐行经 `FeeTier.from_fee_rule_record()`（rate 缺失抛错），并按库内 `holding_days_max_inclusive` 标志还原天数上限口径；没有任何记录返回空元组，不填默认费率。
- `build_rule_from_db(..., require_fee_tiers=True)`：任一侧档位为空抛 FundRuleError；表缺失/基金不存在抛 FundRuleError 并说明原因；最低申购额优先取份额表 `min_purchase`（合法正数时），否则用规则规格默认值 10.0。
- `run_fund_backtest_from_db(db_path, config, fund_code, orders_builder, rule_overrides=None)`：一步串联加载净值与交易日、构建规则、构造订单（支持订单列表或按签名注入 `(trading_days)` / `(trading_days, nav_by_date)` 的 callable）、运行引擎并汇总，返回 `(result, summary)`，作为下一阶段页面的唯一调用入口。`rule_overrides` 可为 FundRuleSpec 或 build_rule_from_db 关键字参数 dict（未知键拒绝）。

## 3. 测试（全部 tmp_path 临时库，按真实 schema 建表灌数）

新增 `tests/test_3b10_4_fund_backtest_adapter.py`（13 项含参数化）：

1. 只读连接上写操作被 SQLite 拒绝；加载前后临时库文件哈希不变；
2. 净值正常加载、区间过滤、升序去重；异常状态/NULL/Inf/0/负净值逐项 fail-closed；未知基金抛错；空区间返回空交易日不填造；
3. 申购/赎回多档解析、缺费率 require=True 抛错与 require=False 空规则、未知基金与缺表抛错；
4. 端到端：临时库 → run_fund_backtest_from_db（含 DCA）→ (result, summary)，all_reconcile_ok/research 标记/费用拆解守恒/计数正确。

RED：`app.fund_backtest.adapter` 不存在（collection error，exit 2）。
GREEN：核心+引擎+指标+适配器+守卫合计 **67 passed in 21.98s**。

## 4. 测试结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 适配器专项 RED | 模块不存在（collection error） | `red_new_tests.log` |
| 专项 GREEN（10.1~10.4 + 守卫） | **67 passed in 21.98s** | `green_new_tests.log` |
| 相关回归（基金研究/评分/组合/回测引擎/集成/涨跌幅/门禁/账本等） | **247 passed, 1 warning in 48.74s** | `related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **4968 passed, 1 warning in 1727.26s (0:28:47)** | `full_pytest.log` |

## 5. 安全与兼容证据

正式库前后只读快照完全一致（`formal_before.json` → `formal_after.json`）：SHA256 `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`、401,489,920 字节、mtime_ns `1797570560352060800`、integrity `ok`；前瞻 registry 与 62 归档集合哈希不变；三门禁仍 False（static_closed / 3B-9.23.v1）。适配器全程 `mode=ro` 只读打开，测试只用 tmp_path 临时库，正式库未被写入。

兼容与顺手项：

- 三处历史守卫测试白名单仅新增 `"adapter.py"`，正式引擎/执行层禁区与其余禁区不变；
- `reports/phase3B10_3_fund_backtest_metrics.md` 第 41 行占位符已替换为真实完整结果；
- 正式库只以 `mode=ro` 只读打开核查 schema，未执行任何写入/建表/迁移。

## 6. 基线说明与仍未解决的问题

1. **基线不一致**：任务书写的基线 `6695c100...`（3B-9.26.1）落后于仓库实际 HEAD `5f64c077...`（3B-10.3 完成提交）。本阶段以仓库 HEAD（3B-10.3）为基线继续，未回退任何已交付成果，特此说明。
2. **多基金交易日并集**：不同基金净值日不一致时引擎可能在无净值日 fail-closed；单基金回测（当前页面定位）不受影响。
3. **份额解析口径**：按 share_class_code 精确匹配优先、无记录时回退主份额；同一主代码多份额（A/C）且代码相同的情况不存在于现行数据口径中。
4. **费率证据等级不阻断研究运行**：库内多为 C 级证据，`verified=False` 仅作标记，正式费率依据仍需公告原文核验。

（完）
