# 阶段 3B-21 P2 产品化（四）：持仓偏离与风险预警页面（Streamlit 只读研究沙盒）

- 执行日期：2026-12-22（Asia/Shanghai）
- 基线提交：`7a9836e1537c922432e2f5386b22aeacc5e89698`（3B-20 复审通过；开工前核对）
- 范围：新增 `dashboard/pages/11_持仓偏离与风险预警.py`、专项测试 `tests/test_3b21_risk_alert_page.py`；在 `app/fund_research_workbench/risk_alerts.py` 增加只读 `list_portfolios_ro` 并在 `__init__.py` 导出。未修改正式数据库、无迁移；未改动 23:00 前瞻采集任务；三门禁保持 False。
- 结论：**持仓偏离与风险预警页面已落地：支持只读列出组合并加载持仓（SQLite URI `?mode=ro` + `query_only=ON`），或手工输入持仓/指标/目标权重 JSON；可配置单基金/前三大/现金/回撤/波动/净值滞后/偏离容差阈值；展示 Markdown 报告与事件表并提供 Markdown/JSON 下载；缺失指标显式 missing 不填 0；不写正式库、无违禁建议词。完整 pytest 5075 passed, 1 warning in 1864.75s（31:04），0 failed、0 skipped、exit 0；正式库与前瞻资产前后快照完全一致，三门禁保持 False。**

## 1. 设计与边界

- 只读组合列表：`list_portfolios_ro(db_path)` 复用 `ro_session` 读取 `portfolio` 表；表缺失 fail-closed；无组合时页面提示可使用手工 JSON。
- 页面 11：
  - 选择只读组合或输入手工持仓 JSON（手工非空时优先）；可选输入指标 JSON 与目标权重 JSON；
  - 阈值输入：单基金权重上限、前三大权重上限、现金比例上限、最大回撤阈值、年化波动率阈值、净值滞后天数阈值、目标偏离容差、报告日期；
  - 点击“评估风险预警”后调用 3B-20 引擎，展示 Markdown 报告与预警事件表，并提供 Markdown/JSON 下载；
  - 异常捕获 `WorkbenchDataError/ValueError/OSError` 并显示错误；不调用 `init_db`、不写数据库、不写文件；初始渲染不执行评估。
- 页面 helper：
  - `parse_json_input(text, label, expect_type)`：空返回 None，JSON 损坏/类型不符抛 `WorkbenchDataError`。
  - `evaluate_from_inputs(...)`：组装持仓/指标/目标/阈值并调用 `evaluate_portfolio_risk_alerts`，供页面与测试复用。

## 2. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-21 专项测试 | **3 passed in 18.80s**（exit 0） | `reports/evidence/phase3B21/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11~3B-21） | **446 passed in 58.56s**（exit 0） | `reports/evidence/phase3B21/related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5075 passed, 1 warning in 1864.75s (0:31:04)**（0 failed, 0 skipped, exit 0） | `reports/evidence/phase3B21/full_pytest.log` |

专项覆盖：临时 SQLite 只读组合列表（SHA256 前后不变、空组合、缺表 fail-closed）；页面 helper 从组合加载、手工持仓优先、指标覆盖/缺失、目标偏离与集中度事件；缺失组合/损坏 JSON/类型不符/未知配置键 fail-closed；页面静态编译、研究沙盒标识、无 init_db/违禁词与 Streamlit AppTest 初始渲染无异常。

## 3. 安全与证据

- 正式库前后只读快照一致：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`、401,489,920 字节、mtime_ns `1797570560352060800`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `067521d7cf14a0b81f27481b1995ce612e0033d70614cac609312d70d73f8d5d`、82 个响应文件、`response_set_sha256=14970ee4be2cd6ad4317d3fae3c11399922e3c80311f715cc37ee8cbfeca10c4`。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未改动 23:00 前瞻采集任务、registry、原始响应与样本数量；未执行任何数据库迁移；未修改既有 `daily_report.py`、`daily_report_history.py`、`data_access_ro.py`、`service.py`、`app/fund_backtest/*`；完整 pytest 后未出现额外工作区副作用。

## 4. 已知限制

1. 页面仅调用 3B-20 引擎与只读组合表；指标 JSON 需调用方提供，缺失时标记 missing 不填 0。
2. 页面不修改组合表、不生成交易指令；阈值仅为研究假设。
3. 组合表当前正式库为 0 行，实际使用时可手工 JSON 输入持仓或先由用户自行维护组合表（不在本阶段写库）。
4. 后续用户配置与非技术用户验收见 3B-22。

## 5. 本轮文件清单

- 新增：`dashboard/pages/11_持仓偏离与风险预警.py`
- 新增：`tests/test_3b21_risk_alert_page.py`
- 修改：`app/fund_research_workbench/risk_alerts.py`（新增 `list_portfolios_ro`）、`app/fund_research_workbench/__init__.py`
- 新增证据：`reports/evidence/phase3B21/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B21_risk_alert_page.md`；修改：`CHANGELOG.md`
