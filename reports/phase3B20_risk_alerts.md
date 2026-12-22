# 阶段 3B-20 P2 产品化（三）：持仓偏离与风险预警引擎（离线研究沙盒）

- 执行日期：2026-12-22（Asia/Shanghai）
- 基线提交：`0c01c2543a9702416b408ecbe2bc4e59485d2494`（3B-19 已通过独立验收；开工前核对）
- 范围：新增 `app/fund_research_workbench/risk_alerts.py`、`scripts/evaluate_portfolio_risk_alerts.py`、专项测试 `tests/test_3b20_risk_alerts.py`；在 `app/fund_research_workbench/__init__.py` 导出预警 API。未修改正式数据库、无迁移；未改动 23:00 前瞻采集任务；三门禁保持 False。
- 结论：**持仓偏离与风险预警引擎已落地：纯内存校验持仓权重/市值并计算现金比例，支持单基金集中度、前三大集中度、现金比例、目标权重偏离、最大回撤/年化波动率/净值滞后阈值与缺失指标事件；可选只读加载既有组合表（SQLite URI `?mode=ro` + `query_only=ON`）；缺失指标显式 missing 不填 0；输出带 `research_only=True / is_formal_advice=False` 的可解释 Markdown/JSON（拒绝覆盖），提供 CLI。完整 pytest 5072 passed, 1 warning in 1490.27s（24:50），0 failed、0 skipped、exit 0；正式库与前瞻资产前后快照完全一致，三门禁保持 False。**

## 1. 设计边界与口径

- 纯内存评估：不连接网络、不写正式库、不生成任何交易指令；可选 `load_portfolio_holdings_ro` 复用 `ro_session` 只读加载 `portfolio`/`portfolio_holding`，缺失表/组合/空持仓 fail-closed。
- 持仓输入：支持全部提供 `weight`（0..1，合计 (0,1]，现金比例=1-合计）或全部提供 `market_value`（>0，自动计算权重）；混合/重复代码/非法数值/空列表 fail-closed。
- 规则与阈值（`RiskAlertConfig`，全部构造期校验）：
  - `single_fund_concentration`：单基金权重 > `max_single_fund_weight`（默认 0.40）。
  - `top3_concentration`：前三大权重合计 > `max_top3_weight`（默认 0.70）。
  - `high_cash_weight`：现金比例 > `max_cash_weight`（默认 1.0，默认不触发）。
  - `weight_deviation`：实际权重与 `target_weights` 偏离绝对值 > `deviation_tolerance`（默认 0.05）；目标含未持有基金时 actual=0 也纳入偏离；目标合计 >1/负值/越界 fail-closed。
  - `drawdown_threshold`：`abs(max_drawdown)` > `max_drawdown_warn`（默认 0.20）。
  - `volatility_threshold`：`annualized_volatility` > `max_volatility_warn`（默认 0.30）。
  - `stale_nav_data`：`latest_nav_date` 距 `as_of_date` > `max_stale_days`（默认 7）；`latest_nav_date` 晚于报告日 fail-closed。
  - `missing_risk_metrics`：未提供指标或某持仓缺指标时显式 warning，不填 0；空指标条目（`{}`）或部分指标条目同样计入 `missing`，记录缺失键（`missing_keys`），仅无缺键才计入 `covered`；已提供的指标仍照常评估阈值。
- 指标输入 fail-closed：`metrics_by_fund` 必须是 Mapping，仅允许 `max_drawdown/annualized_volatility/latest_nav_date` 键；NaN/Inf/负波动/非法日期/未知键一律抛 `WorkbenchDataError`。
- 输出：事件含 `rule_id/severity/fund_code/message/details/data_as_of/research_only=True/is_formal_advice=False`；按严重度（high>warning>info）排序并统计计数；所有文本无违禁买卖建议措辞。

## 2. `app/fund_research_workbench/risk_alerts.py` 新增 API

- 常量：`PHASE="3B-20"`、`RESEARCH_ONLY=True`、`IS_FORMAL_ADVICE=False`、`RISK_ALERT_NOTE`、`SEVERITIES`。
- `RiskAlertConfig`（frozen dataclass）：阈值配置与 `to_dict()`；全部边界校验。
- `validate_holdings(holdings) -> (normalized, cash_weight)`：校验并规范化持仓。
- `evaluate_portfolio_risk_alerts(holdings, *, metrics_by_fund=None, config=None, target_weights=None, as_of_date=None, generated_at=None) -> dict`：生成持仓、现金比例、偏离列表、指标覆盖、预警事件与计数。
- `load_portfolio_holdings_ro(db_path, portfolio_id) -> list[dict]`：只读加载组合持仓并计算权重；不写库。
- `render_risk_alert_markdown(payload)`：校验研究标识/字段并渲染 Markdown（标题、研究声明、持仓权重表、预警事件表、限制）。
- `export_risk_alerts(payload, out_dir, *, prefix=None) -> dict[str, Path]`：写出 Markdown/JSON；先校验/生成文本并检查既有文件，存在即抛 `FileExistsError` 拒绝覆盖；拒绝非法前缀/空目录/非目录。
- 导出：`__init__.py` 新增 `RISK_ALERT_NOTE`、`RiskAlertConfig`、`evaluate_portfolio_risk_alerts`、`export_risk_alerts`、`load_portfolio_holdings_ro`、`render_risk_alert_markdown`、`validate_holdings`。

## 3. CLI（`scripts/evaluate_portfolio_risk_alerts.py`）

- 参数：`--holdings-json`（必填）、`--metrics-json`、`--target-weights-json`、`--config-json`、`--as-of-date`、`--out-dir`、`--prefix`。
- 读取 JSON 输入（缺失/损坏 fail-closed），构建预警并导出 Markdown/JSON 到指定目录；失败打印错误并返回 1；成功打印输出路径并返回 0；不触碰正式数据库。

## 4. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-20 专项测试 | **7 passed in 15.34s**（exit 0） | `reports/evidence/phase3B20/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11~3B-20） | **443 passed in 44.25s**（exit 0） | `reports/evidence/phase3B20/related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5072 passed, 1 warning in 1490.27s (0:24:50)**（0 failed, 0 skipped, exit 0） | `reports/evidence/phase3B20/full_pytest.log` |

专项覆盖：阈值配置与持仓校验全量 fail-closed（weight/market_value 二选一与跨项混合拒绝、重复代码、合计越界、NaN/负值/布尔）；集中度/现金/目标偏离（含未持有目标基金）事件与计数；回撤/波动/净值滞后阈值与 stale_days 计算；指标缺失标记不填 0（含空指标 `{}` 与部分指标：covered 不含缺键基金、missing 与 missing_keys 正确、已有键仍评估阈值）；非法日期/指标/未知指标键/目标权重越界/非法 config fail-closed；临时 SQLite 只读组合加载（SHA256 前后不变、缺失组合/库 fail-closed）；Markdown 渲染与导出拒绝覆盖/非法前缀/空目录；CLI 成功与失败路径。

## 5. 安全与证据

- 正式库前后只读快照一致：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`、401,489,920 字节、mtime_ns `1797570560352060800`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `067521d7cf14a0b81f27481b1995ce612e0033d70614cac609312d70d73f8d5d`、82 个响应文件、`response_set_sha256=14970ee4be2cd6ad4317d3fae3c11399922e3c80311f715cc37ee8cbfeca10c4`。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未改动 23:00 前瞻采集任务、registry、原始响应与样本数量；未执行任何数据库迁移；未修改既有 `daily_report.py`、`daily_report_history.py`、`data_access_ro.py`、`service.py`、`app/fund_backtest/*`；完整 pytest 后未出现额外工作区副作用。

## 6. 已知限制

1. 预警为离线研究沙盒事件，阈值默认值为研究假设，不构成个性化投资建议或交易指令；不接支付宝/交易接口。
2. 当前未新增 Streamlit 页面（CLI + 模块 API 先落地离线模拟/测试）；后续可在页面层接入用户持仓与阈值表单。
3. 组合表加载仅读取 `portfolio`/`portfolio_holding` 的 `market_value` 计算权重，不包含现金/负债字段（现金由 1-持仓权重计算）；正式库组合表当前 0 行。
4. 指标输入由调用方提供（如来自既有指标/回测模块）；缺失指标显式 warning，不自动填 0。
5. P2/P3 决策辅助（信号/资金分配/再平衡）仍需证据与用户明确授权，三门禁保持关闭。

## 7. 本轮文件清单

- 新增：`app/fund_research_workbench/risk_alerts.py`
- 新增：`scripts/evaluate_portfolio_risk_alerts.py`
- 新增：`tests/test_3b20_risk_alerts.py`
- 修改：`app/fund_research_workbench/__init__.py`
- 新增证据：`reports/evidence/phase3B20/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B20_risk_alerts.md`；修改：`CHANGELOG.md`
