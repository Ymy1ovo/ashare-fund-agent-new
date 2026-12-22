# 阶段 3B-18 P2 产品化（一）：每日基金研究日报生成（只读研究沙盒）

- 执行日期：2026-12-22（Asia/Shanghai）
- 基线提交：`3f9ffe201f80d10e3d85f42c834be9019383b0f8`（3B-17 已通过独立验收；开工前核对）
- 范围：新增 `app/fund_research_workbench/daily_report.py`、`scripts/generate_daily_research_report.py`、`dashboard/pages/9_每日研究日报.py`、专项测试 `tests/test_3b18_daily_report.py`；在 `app/fund_research_workbench/__init__.py` 导出 API。未修改正式数据库、无迁移；未改动 23:00 前瞻采集任务；三门禁保持 False。
- 结论：**每日基金研究日报已落地：数据库以 SQLite URI `?mode=ro` + `PRAGMA query_only=ON` 只读汇总基金/份额/净值/费率/分红/数据质量；前瞻目录只读汇总 registry 观察总数、前瞻观察数、报告日新增、最新前瞻净值日期、滞后天数、未来观察数与响应归档数；缺失数据显式 N/A/不可用不填 0；输出 Markdown/JSON（研究沙盒标识与门禁状态），导出到指定目录并拒绝覆盖既有文件；CLI 与 Streamlit 页面 9 可生成/下载。完整 pytest 5060 passed, 1 warning in 1479.98s（24:39），0 failed、0 skipped、exit 0；正式库与前瞻资产前后快照完全一致，三门禁保持 False。**

## 1. 数据口径与边界

- 数据库只读：复用 `app.fund_research_workbench.data_access_ro.ro_session`（SQLite URI `?mode=ro` + `PRAGMA query_only=ON`），不建表、不迁移、不写 `data/fund_agent.db`；必需表 `fund_master/fund_share_classes/fund_nav_daily/fund_fee_rules/fund_dividends` 缺失即 fail-closed；可选 `fund_data_quality` 缺失时标记 `quality_available=False`、计数为 `None`（不伪造 0）。
- 前瞻只读：读取 `data/forward_observation/registry.json`（schema_version=1）及 `responses/` 文件计数/日期目录，不修改 registry、响应归档、样本数量或 23:00 采集任务；观察项缺 `fund_code/nav_date/observation_class/first_observed_at_utc/forward_observation_eligible` 或日期非法即 fail-closed。
- 前瞻统计口径：`latest_observation_nav_date` / `latest_forward_nav_date` 仅统计 `nav_date <= report_date` 的观察；`future_nav_observations` 单独计数 `nav_date > report_date`；`lag_days = report_date - latest_forward_nav_date`（无前瞻观察时为 None）；报告日新增按 `first_observed_at_utc` 的 UTC 日期前缀与 `report_date` 匹配。
- 所有输出显式 `research_only=True / is_formal_advice=False`、沙盒声明与三项业务门禁状态；不输出任何正式买卖建议或申赎操作指引；缺失/不可用显示 N/A 或“不可用”，不填 0。

## 2. `app/fund_research_workbench/daily_report.py` 新增 API

- 常量：`PHASE="3B-18"`、`RESEARCH_ONLY=True`、`IS_FORMAL_ADVICE=False`、`DAILY_REPORT_NOTE`、`REQUIRED_TABLES`。
- `load_data_summary(db_path, *, report_date)`：只读汇总基金主数据数、份额数、净值条数、最新净值日期、报告日净值条数、最新净值日份额数、费率规则总数与分布、分红条数与最新除息日、数据质量状态计数与非 ok 数。
- `load_forward_summary(forward_root, *, report_date)`：只读汇总 registry 观察总数、类别分布、前瞻观察数、前瞻合格数、前瞻基金列表、最新观察/前瞻净值日期、滞后天数、未来观察数、报告日新增观察列表、响应文件数与日期目录。
- `build_daily_research_report(db_path, *, report_date, forward_root=None, require_forward=False, generated_at=None)`：构建日报 payload；`forward_root` 缺省/不可用且 `require_forward=False` 时标记 `available=False` 与原因（不伪造 0），`require_forward=True` 抛 `WorkbenchDataError`；包含 `gates`、`data_summary`、`forward_summary`、`key_notes`、`limitations`。
- `render_daily_report_markdown(payload)`：校验研究标识、报告日期、门禁布尔键与必需摘要字段，输出门禁表、数据摘要表、前瞻观察表/报告日新增观察表、关键提醒与限制；动态文本 Markdown 单元格转义。
- `export_daily_report(payload, out_dir, *, prefix=None)`：输出 `{prefix}.md` 与 `{prefix}.json`（默认 `daily_research_report_{report_date}`）；先校验/生成全部文本并检查目标存在性，已存在抛 `FileExistsError` 拒绝覆盖；拒绝非法前缀（含路径分隔符/`..`）与非法输出目录；不触碰数据库。
- 导出：`app/fund_research_workbench/__init__.py` 新增 `DAILY_REPORT_NOTE`、`build_daily_research_report`、`export_daily_report`、`load_data_summary`、`load_forward_summary`、`render_daily_report_markdown`。

## 3. CLI 与页面

- `scripts/generate_daily_research_report.py`：参数 `--date`（默认本机今天）、`--db`（默认 `data/fund_agent.db`）、`--forward-root`（默认 `data/forward_observation`）、`--out-dir`（默认 `reports/daily_research`）、`--require-forward`；失败输出错误并返回非 0；仅写输出目录，不写正式库。
- `dashboard/pages/9_每日研究日报.py`：只读研究沙盒页面，日期/前瞻目录输入 + “生成每日研究日报”按钮；生成后展示 Markdown 并提供 Markdown/JSON 下载；展示门禁横幅与研究沙盒标识；不调用 `init_db`、不写库；初始渲染不加载 70MB registry（点击后才读取）。
- 真实库只读烟测（不落盘）：`report_date=2026-12-22` 成功生成（约 1.12s），数据库汇总 120 只基金 / 149 份额 / 245,656 条净值 / 90 条费率 / 376 条分红 / 29 条非 ok 数据质量记录；前瞻 23,469 条观察、34 条前瞻观察、报告日新增 5 条、最新前瞻净值日期 2026-12-21、滞后 1 天、82 个响应文件。

## 4. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-18 专项测试 | **9 passed in 13.77s**（exit 0） | `reports/evidence/phase3B18/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11~3B-18） | **431 passed in 37.58s**（exit 0） | `reports/evidence/phase3B18/related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5060 passed, 1 warning in 1479.98s (0:24:39)**（0 failed, 0 skipped, exit 0） | `reports/evidence/phase3B18/full_pytest.log` |

专项覆盖：数据摘要计数/只读 SHA256 不变/缺必需表/非法日期/缺数据质量表不伪造 0；前瞻摘要计数/类别/前瞻基金/截至报告日最新净值/滞后天数/未来观察/报告日新增/响应文件；缺失前瞻目录 available=False 与 require_forward=True fail-closed；损坏 registry/非法观察项/非法日期 fail-closed；payload 研究标识/门禁/关键提醒与 Markdown 内容/无违禁建议词；非法 payload fail-closed；Markdown/JSON 导出内容一致、拒绝覆盖、非法前缀/空目录/文件目标 fail-closed；CLI `main` 临时参数成功与失败路径；页面 9 静态检查与 Streamlit AppTest 无异常渲染。

## 5. 安全与证据

- 正式库前后只读快照一致：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`、401,489,920 字节、mtime_ns `1797570560352060800`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `067521d7cf14a0b81f27481b1995ce612e0033d70614cac609312d70d73f8d5d`、82 个响应文件、`response_set_sha256=14970ee4be2cd6ad4317d3fae3c11399922e3c80311f715cc37ee8cbfeca10c4`。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未改动 23:00 前瞻采集任务、registry、原始响应与样本数量；未执行任何数据库迁移；未修改既有 `app/fund_backtest/*`、`app/fund_research_workbench/data_access_ro.py`、`service.py`；完整 pytest 后未出现额外工作区副作用。

## 6. 已知限制

1. 前瞻新增按 `first_observed_at_utc` 的 UTC 日期统计，与 Asia/Shanghai 自然日存在时区边界差异；`lag_days` 按自然日差值计算。
2. 日报为数据与前瞻观察汇总，不计算收益率排名、不生成申赎信号；数据质量仅做计数提示，不自动修复数据。
3. 历史日报归档与对比查看尚未实现（`export_daily_report` 仅写指定目录并拒绝覆盖）；后续 P2 阶段可继续做只追加历史索引/列表/对比。
4. 页面 9 默认读取项目 `data/forward_observation`，registry 约 70MB，点击生成时读取约 1 秒；未点击时不加载。
5. 持仓偏离与风险预警需用户持仓/阈值配置，留待后续阶段评估；三门禁仍保持关闭。

## 7. 本轮文件清单

- 新增：`app/fund_research_workbench/daily_report.py`
- 新增：`scripts/generate_daily_research_report.py`
- 新增：`dashboard/pages/9_每日研究日报.py`
- 新增：`tests/test_3b18_daily_report.py`
- 修改：`app/fund_research_workbench/__init__.py`
- 新增证据：`reports/evidence/phase3B18/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B18_daily_report.md`；修改：`CHANGELOG.md`
