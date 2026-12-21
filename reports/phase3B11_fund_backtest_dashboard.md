# 阶段 3B-11 Streamlit 场外基金回测研究沙盒工作台（dashboard/pages/6_场外基金回测.py）

- 执行日期：2026-12-21（Asia/Shanghai）
- 基线提交：`6695c100cd28ff2d7d4275c434870e1ef18f11b3`（注：任务书基线落后于仓库实际 HEAD `5f64c077...` 之后的 3B-10.4 提交 `b857305c...`，本阶段以仓库 HEAD 为准；见第 6 节）
- 范围：新增工作台页面与适配器只读基金列表 helper；不修改 ETF 回测、基金数据层与回测核心模块逻辑；全程 mode=ro 只读访问正式库；三门禁保持 False。
- 结论：**工作台已落地：顶部动态门禁横幅、基金下拉（含费率标签）、区间/资金/模式/交易参数、DB费率展示或手动假设费率显式确认、点击运行后经 run_fund_backtest_from_db 计算并展示指标卡/权益图/五类明细；完整 pytest 4972 passed, 1 warning in 1819.24s（30:19），0 failed、0 skipped、exit 0。**

## 1. 只读 helper（`app/fund_backtest/adapter.py` 新增）

`list_funds_for_backtest(db_path)`：仅以 `_ro_connect`（mode=ro）查询，返回每只份额的 share_class_code、fund_name、nav_count、min/max_nav_date、purchase/redeem 档位数与 `has_complete_fees`（两者均 >0）；仅含有净值记录的份额（HAVING nav_count>0）。原有适配函数行为未变。

## 2. 页面（`dashboard/pages/6_场外基金回测.py` 新增）

- 顶部醒目横幅：`研究沙盒：仅用于历史数据回测研究，不构成正式投资建议；三项业务门禁当前关闭`，并动态读取 `app.gates.report_gate_dict()` 展示三门禁当前状态。
- 参数区：基金下拉（代码、名称、净值条数、可用区间与 `[有费率]`/`[需手动假设费率]` 标签）；日期区间默认基金可用区间并限制在其内；初始资金默认 10000 元；投资模式单笔申购/定投（every_n_days/monthly_first/weekly_first、步长、每期金额）；支付宝折扣（0.1=1折）、外扣/内扣、申购确认 T+1、赎回确认 T+1、赎回到账 T+3。
- 费率来源：有完整 DB 档位时默认用库内档位并表格展示（含来源与已验证标记）；无完整档位时**不允许静默默认费率**，必须勾选显式确认并输入假设申购费率与三档赎回费（<7天/7~29天/>=30天），规则标注“用户假设费率，未验证”（`rule_verified=False`）。
- 点击「运行回测」才执行 `run_fund_backtest_from_db`（DB路径传参覆盖、手动路径传 FundRuleSpec）；结果区为八张指标卡（总收益/年化收益/最大回撤/年化波动/夏普/总费用拆分/费用拖累/对账状态，None 显示 N/A）、权益与现金/持仓/在途曲线、确认流水（含T日净值、费用、批次持有天数）、被拒订单、期末在途、每日权益、汇总JSON（含下载按钮，保留研究标记）。
- 错误处理：FundRuleError/FundBacktestError 以 st.error 展示具体原因，不吞异常、不伪造结果。
- 纯 helper（`gate_banner_text`、`fund_label`、`build_manual_rule`）无 Streamlit 执行依赖，UI 仅在 `__main__` 入口运行，单测可直接导入验证。

## 3. 测试结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 页面专项 RED | `list_funds_for_backtest` 不存在（ImportError，exit 2） | `red_new_tests.log` |
| 专项 GREEN（10.1~10.4 + 页面4项） | **67 passed in 21.40s** | `green_new_tests.log` |
| 相关回归（基金研究/评分/组合/回测引擎/涨跌幅/门禁/账本等） | **242 passed, 1 warning in 44.39s** | `related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **4972 passed, 1 warning in 1819.24s (0:30:19)** | `full_pytest.log` |

覆盖：list_funds 元数据与 has_complete_fees 标记、只读写拒绝、手动费率未确认拒绝与已确认标记 rule_verified=False、页面语法/沙盒提示/门禁展示/无买卖建议文案、AppTest 无报错渲染（真实库只读列表路径）。

## 4. 安全与兼容证据

正式库前后只读快照完全一致（`formal_before.json` → `formal_after.json`）：SHA256 `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`、401,489,920 字节、mtime_ns `1797570560352060800`、integrity `ok`；前瞻 registry 与 62 归档集合哈希不变；三门禁仍 False（static_closed / 3B-9.23.v1）。页面与 AppTest 全程 mode=ro 只读打开正式库，未执行任何写入/建表/迁移。

兼容与顺手项：

- 未修改 `app/backtest/`、`app/fund/` 与回测核心五模块逻辑，仅在 adapter 末尾新增一个纯只读 helper 并导出；
- `reports/phase3B10_4_fund_backtest_adapter.md` 第 45 行占位符已替换为真实完整结果；
- 页面与 AppTest 只读打开正式库，未执行任何写入/建表/迁移。

## 5. 仍未解决的问题及影响

1. **页面单次运行一份回测**：切换基金/参数后需重新点击运行；结果仅存在当前会话，不落库保存（符合只读约束）。
2. **手动费率默认值仅为输入起点**：未勾选确认时拒绝运行；勾选后的预填值仍属用户假设，界面已标注未验证。
3. **区间外单笔申购日**：单笔模式以下单日取区间内首个可用净值日；若所选区间首日无净值，引擎将按其交易日历拒绝并在明细可见。

## 6. 基线说明

任务书基线 `6695c100...`（3B-9.26.1）落后于仓库实际 HEAD（3B-10.4 完成提交 `b857305c...`）。本阶段以仓库 HEAD 为基线继续，并已在开始时三方核实一致，未回退任何已交付成果，特此说明。

（完）
