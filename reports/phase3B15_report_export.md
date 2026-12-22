# 阶段 3B-15 场外基金回测进阶（二）：回测结果只读导出报告（Markdown / HTML / CSV）

- 执行日期：2026-12-22（Asia/Shanghai）
- 基线提交：`10e2359b04657dc6b583a062da7a89b8cd53c55e`（3B-14 已通过独立验收；开工前核对）
- 范围：新增独立模块 `app/fund_backtest/report_export.py`、专项测试 `tests/test_3b15_report_export.py`；在 `app/fund_backtest/__init__.py` 增加导出；在页面 6 与页面 8 增加“报告导出”标签页（Markdown / HTML / CSV 下载）；按手册要求同步更新 3 个历史守卫测试白名单（仅追加 `report_export.py`）。未修改既有 `models.py`、`fees.py`、`ledger.py`、`engine.py`、`metrics.py`、`adapter.py`、`portfolio.py` 核心逻辑；不写正式数据库、无迁移；三门禁保持 False。
- 结论：**回测结果只读导出报告已落地：仅消费内存中的 `FundBacktestResult` / `FundPerformanceSummary`（可带多基金 `portfolio_breakdown`），不触碰数据库；导出前对研究标识、逐日/最终对账、起止日期、终值、总费用、分红与笔数、拆解明细与合计做 fail-closed 一致性校验；生成带门禁状态与研究沙盒标识的 Markdown/HTML 报告及汇总/权益曲线/确认/分红/被拒订单/分基金拆解 CSV；页面 6 与页面 8 增加下载入口且拒绝覆盖既有文件。完整 pytest 5028 passed, 1 warning in 1540.31s（25:40），0 failed、0 skipped、exit 0；正式库与前瞻资产前后快照完全一致，三门禁保持 False。**

## 1. 设计边界与复用

- 纯内存导出：`report_export.py` 只读取调用方传入的回测结果与汇总对象，不打开数据库、不调用 `init_db`、不写 `fund_nav_daily`/`daily_return`，不修改既有回测核心模块。
- 所有输出强制携带研究沙盒标识：Markdown/HTML 正文与汇总 CSV 均包含 `research_only=True`、`is_formal_advice=False`；报告门禁表与汇总 CSV 均带三项业务门禁状态、`gate_source`、`gate_version`。
- fail-closed：空曲线、逐日对账非 True、最终对账未通过、研究标识被篡改、起止日期/终值/总费用/总收益率/初始资金/分红/申赎分红笔数/被拒与在途数量与结果不一致、拆解明细缺字段/含负值/合计不一致、门禁映射缺键或非布尔、非法标题/格式/前缀/输出目录，一律抛 `FundRuleError` 或 `FundBacktestError`；缺失数值在 Markdown/HTML 显示 `N/A`、在 CSV 输出空值，不填 0。
- 文件导出不覆盖既有文件：先完成全部文本生成与目标存在性检查，若任一目标已存在则抛 `FileExistsError`，不产生半截文件。

## 2. `app/fund_backtest/report_export.py` 新增 API

- 常量：`REPORT_NOTE`（研究沙盒报告声明）、`DEFAULT_TITLE`（场外基金回测报告（研究沙盒））。
- 校验：`validate_report_inputs(result, summary)` 校验类型、研究标识、`all_reconcile_ok`、逐日 `reconcile_ok`、`final_reconcile.ok`、权益曲线与终值/总费用一致性、汇总与结果字段一致性；`_validate_breakdown(breakdown, result)` 校验 `by_fund` 明细字段完整、非负有限、研究标识、`fund_codes` 一致、`totals` 与明细合计一致，并与回测结果的费用/分红/被拒/确认/分红笔数交叉校验；`_normalize_gate_state` 校验门禁布尔键。
- Markdown：`render_backtest_report_markdown(result, summary, *, title=..., breakdown=None, generated_at=None, gate_state=None)`，含门禁状态、核心指标、订单与权益概况、可选分基金拆解、限制说明。
- HTML：`render_backtest_report_html(...)`，所有动态文本（标题、时间、基金代码、说明等）经 `html.escape` 转义，含内联样式、门禁表、指标表、订单概况、可选拆解、限制与页脚。
- CSV：`build_summary_csv`（单行汇总，含全部汇总字段与门禁列）、`build_equity_curve_csv`、`build_confirmations_csv`、`build_dividends_csv`、`build_rejected_orders_csv`、`build_breakdown_csv`；布尔值输出 `true/false`，`None` 输出空；非有限数值 fail-closed。
- 文件导出：`export_backtest_report(result, summary, out_dir, *, formats=("md","html","csv"), prefix="fund_backtest_report", title=..., breakdown=None, generated_at=None, gate_state=None) -> dict[str, Path]`；支持 `md`/`markdown`/`html`/`csv`，CSV 输出汇总/权益/确认/分红/被拒订单（带 breakdown 时追加拆解 CSV）；拒绝非法前缀（含路径分隔符或 `..`）、空格式/未知格式、空输出目录、非目录目标与既有文件覆盖。
- 导出：`app/fund_backtest/__init__.py` 新增 `render_backtest_report_markdown`、`render_backtest_report_html`、`build_summary_csv`、`build_equity_curve_csv`、`build_confirmations_csv`、`build_dividends_csv`、`build_rejected_orders_csv`、`build_breakdown_csv`、`export_backtest_report`、`validate_report_inputs`。

## 3. 页面集成

- `dashboard/pages/6_场外基金回测.py`：在既有标签页后新增“报告导出”标签页，提供 Markdown 报告、HTML 报告、汇总 CSV、权益曲线 CSV、确认流水 CSV、分红流水 CSV、被拒订单 CSV 下载；保留既有汇总 JSON 下载与门禁/研究标识文案；导出异常捕获 `FundRuleError/FundBacktestError` 并通过 `st.error` 展示。
- `dashboard/pages/8_多基金组合定投回测.py`：同样新增“报告导出”标签页，额外生成并下载分基金拆解 CSV，并在 Markdown/HTML 报告中附带 `breakdown` 分基金拆解；保留既有组合汇总 JSON 下载与门禁/研究标识文案。
- 页面不调用 `init_db`、不写库；所有下载内容均带研究沙盒标识，不含任何禁止的买卖建议措辞。

## 4. 守卫测试白名单同步

按手册要求，向 `app/fund_backtest/` 新增 `report_export.py` 后同步更新 3 个历史守卫测试的允许文件名集合（仅在原集合中追加 `"report_export.py"`，不放宽任何其他断言）：
- `tests/test_3b4_3_data_quality.py`
- `tests/test_research_3b3_fund_data.py`
- `tests/test_research_3b4_1_critical_sources.py`（两处）

## 5. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-15 专项测试 | **10 passed in 16.17s**（exit 0） | `reports/evidence/phase3B15/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11 + 3B-12 + 3B-14） | **379 passed in 27.80s**（exit 0） | `reports/evidence/phase3B15/related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5028 passed, 1 warning in 1540.31s (0:25:40)**（0 failed, 0 skipped, exit 0） | `reports/evidence/phase3B15/full_pytest.log` |

专项覆盖：Markdown 指标/门禁/研究标识/拆解/无违禁词；短样本 `None` 指标显示 `N/A` 不显示 0；HTML 动态文本转义（`<script>`/`<img>`）与章节完整性；汇总/权益曲线/确认/分红/被拒订单/分基金拆解 CSV 解析值与结果一致（`None` 为空、布尔为 `true/false`）；文件导出生成全部目标并拒绝覆盖既有文件；非法格式/空前缀/路径穿越/非目录/非法标题/非法门禁映射/缺字段拆解 fail-closed；篡改汇总终值、费用、研究标识、对账、起止日期、笔数、总收益率、结果终值/曲线终值/费用、拆解标识/明细/合计等全部 fail-closed；页面 6 与页面 8 静态编译、导出函数与按钮存在、无违禁措辞、保留研究沙盒标识。

## 6. 安全与证据

- 正式库前后只读快照一致：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`、401,489,920 字节、mtime_ns `1797570560352060800`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `067521d7cf14a0b81f27481b1995ce612e0033d70614cac609312d70d73f8d5d`、82 个响应文件、`response_set_sha256=14970ee4be2cd6ad4317d3fae3c11399922e3c80311f715cc37ee8cbfeca10c4`（阶段内未改动，包含此前已提交的 12-21/12-22 前瞻观察数据）。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未改动 23:00 前瞻采集任务、registry、原始响应与样本数量；未执行任何数据库迁移；未修改既有回测核心模块；完整 pytest 后未出现证据 PDF 等额外工作区副作用。

## 7. 已知限制

1. 本阶段报告导出仅消费内存回测结果，不做报告持久化归档、邮件推送或 PDF 生成；后续阶段再评估。
2. 报告与 CSV 为研究沙盒展示格式，不包含交易建议、目标价或正式排名结论；门禁仍由全局静态门禁控制。
3. 分基金拆解报告仅在调用方传入 `portfolio_breakdown` 时输出（页面 8 已接入）；单基金页面 6 不生成拆解章节。
4. 导出文件采用 UTF-8、CSV 使用 LF 换行；HTML 为离线自包含样式，不含外部资源。
5. 持有期锁定/滚动持有基金、管理费/托管费显式核对等仍为后续场外回测进阶项。

## 8. 本轮文件清单

- 新增：`app/fund_backtest/report_export.py`
- 新增：`tests/test_3b15_report_export.py`
- 修改：`app/fund_backtest/__init__.py`（导出新增报告 API）
- 修改：`dashboard/pages/6_场外基金回测.py`、`dashboard/pages/8_多基金组合定投回测.py`（新增“报告导出”标签页）
- 修改（仅白名单追加）：`tests/test_3b4_3_data_quality.py`、`tests/test_research_3b3_fund_data.py`、`tests/test_research_3b4_1_critical_sources.py`
- 新增证据：`reports/evidence/phase3B15/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B15_report_export.md`；修改：`CHANGELOG.md`
