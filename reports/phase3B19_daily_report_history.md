# 阶段 3B-19 P2 产品化（二）：每日研究日报历史归档、列表与对比查看

- 执行日期：2026-12-22（Asia/Shanghai）
- 基线提交：`24414b4c085c9e560027e4b9b94ce4a9b45967d7`（3B-18 已通过独立验收；开工前核对）
- 范围：新增 `app/fund_research_workbench/daily_report_history.py`、`dashboard/pages/10_历史研究日报.py`、专项测试 `tests/test_3b19_daily_report_history.py`；在 `app/fund_research_workbench/__init__.py` 导出历史 API。未修改正式数据库、无迁移；未改动 23:00 前瞻采集任务；三门禁保持 False。
- 结论：**每日研究日报历史归档、列表与对比查看已落地：归档复用 `export_daily_report` 只追加写入并拒绝覆盖；只读扫描历史目录按报告日期倒序返回条目，损坏/缺 JSON 项显式标记 invalid 而非静默跳过，非法文件名 fail-closed；支持只读加载指定日期日报与对比两份日报的数据摘要/前瞻摘要变化（缺失为 None，不填 0）；页面 10 提供历史列表、查看与对比。完整 pytest 5065 passed, 1 warning in 1443.37s（24:03），0 failed、0 skipped、exit 0；正式库与前瞻资产前后快照完全一致，三门禁保持 False。**

## 1. 设计边界与口径

- 历史归档仅写指定目录（`daily_research_report_YYYY-MM-DD.md/.json`），不写正式库、不迁移；归档通过 3B-18 `export_daily_report` 实现只追加、拒绝覆盖既有文件。
- 历史列表/查看/对比仅只读扫描指定目录；不修改既有日报或前瞻资产；不修改 23:00 采集任务。
- 列表条目：`report_date`、`json_path`、`markdown_path`、`has_markdown`、`valid`、`error`、`generated_at`、`research_only`、`is_formal_advice`、`data_summary` 子集、`forward_summary` 子集；按 `report_date` 倒序。
- Fail-closed：历史目录不存在默认抛 `WorkbenchDataError`（页面使用 `allow_missing=True` 显示空目录提示）；路径非目录抛错；以 `daily_research_report_` 开头但文件名/日期非法的文件抛错；JSON 损坏、缺少 JSON、`report_date` 与文件名不一致或研究标识/门禁非法时条目标记 `valid=False` 与错误原因；加载/对比遇到缺失或非法日报直接抛错；对比日期相同/非法直接抛错。
- 对比口径：数值字段输出 `{a, b, delta=b-a}`；日期/布尔/字符串字段输出 `{a, b}`（不伪造 delta）；所有结果带 `research_only=True / is_formal_advice=False` 与沙盒说明。

## 2. `app/fund_research_workbench/daily_report_history.py` 新增 API

- 常量：`PHASE="3B-19"`、`RESEARCH_ONLY=True`、`IS_FORMAL_ADVICE=False`、`HISTORY_PREFIX="daily_research_report_"`、`HISTORY_NOTE`。
- `archive_daily_report(payload, history_dir, *, prefix=None) -> dict[str, Path]`：复用 `export_daily_report` 只追加归档，拒绝覆盖。
- `list_daily_reports(history_dir, *, allow_missing=False) -> list[dict]`：只读扫描目录，解析文件对，校验并汇总条目；损坏项标记 invalid。
- `load_daily_report(history_dir, report_date) -> dict`：只读加载指定日期 payload，复用 3B-18 `render_daily_report_markdown` 校验研究标识/门禁/摘要/日期。
- `compare_daily_reports(history_dir, date_a, date_b) -> dict`：只读对比 `data_summary`（基金/份额/净值/最新日期/报告日净值/费率/分红/质量非 ok）与 `forward_summary`（可用性/观察总数/前瞻观察/报告日新增/最新观察与前瞻净值日期/滞后天数/响应文件数）。
- 导出：`app/fund_research_workbench/__init__.py` 新增 `HISTORY_NOTE`、`HISTORY_PREFIX`、`archive_daily_report`、`compare_daily_reports`、`list_daily_reports`、`load_daily_report`。

## 3. 页面 10（`dashboard/pages/10_历史研究日报.py`）

- 只读研究沙盒页面：门禁横幅、研究沙盒标识；输入历史日报目录（默认 `reports/daily_research`）。
- 点击“加载历史列表”：显示历史条目表（日期/生成时间/有效/净值条数/报告日净值条数/前瞻观察数/报告日新增/最新前瞻净值/滞后天数/含 Markdown/错误）；空目录显示提示。
- 查看：选择有效日期后展示该日报 Markdown。
- 对比：选择两个有效日期，展示数据摘要变化表与前瞻摘要变化表（字段/A/B/变化）。
- 不调用 `init_db`、不写数据库/文件、不输出违禁建议措辞；初始渲染不读取任何历史文件（仅点击后扫描）。

## 4. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-19 专项测试 | **5 passed in 14.93s**（exit 0） | `reports/evidence/phase3B19/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11~3B-19） | **436 passed in 39.89s**（exit 0） | `reports/evidence/phase3B19/related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5065 passed, 1 warning in 1443.37s (0:24:03)**（0 failed, 0 skipped, exit 0） | `reports/evidence/phase3B19/full_pytest.log` |

专项覆盖：归档只追加拒绝覆盖（文件字节前后不变）；列表按日期倒序/字段完整/目录不存在 fail-closed 与 allow_missing 空列表/非目录 fail-closed；损坏 JSON 与仅 md 缺 JSON 标记 invalid、非法前缀文件名 fail-closed；加载指定日报与缺失/非法日期 fail-closed；对比数据/前瞻字段 a/b/delta 正确、同日/非法/缺失日期 fail-closed；页面 10 静态检查（无 init_db/违禁词、研究沙盒标识）与 Streamlit AppTest 初始渲染无异常。

## 5. 安全与证据

- 正式库前后只读快照一致：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`、401,489,920 字节、mtime_ns `1797570560352060800`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `067521d7cf14a0b81f27481b1995ce612e0033d70614cac609312d70d73f8d5d`、82 个响应文件、`response_set_sha256=14970ee4be2cd6ad4317d3fae3c11399922e3c80311f715cc37ee8cbfeca10c4`。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未改动 23:00 前瞻采集任务、registry、原始响应与样本数量；未执行任何数据库迁移；未修改既有 `daily_report.py`、`data_access_ro.py`、`service.py`、`app/fund_backtest/*`；完整 pytest 后未出现额外工作区副作用。

## 6. 已知限制

1. 历史归档为文件目录方案（非数据库表），仅按日期命名一份；同日期重复归档按既有规则拒绝覆盖，如需同日多版本需后续扩展唯一 ID 方案。
2. 列表扫描会校验文件名与 JSON 合法性；损坏文件标记 invalid 但不自动修复或删除。
3. 对比仅针对 `data_summary` 与 `forward_summary` 摘要字段，不做 Markdown 文本 diff 或逐基金明细对比。
4. 页面 10 初始渲染不加载历史列表（需点击“加载历史列表”）；AppTest 仅覆盖初始渲染，列表/查看/对比逻辑由模块专项测试覆盖。
5. 持仓偏离与风险预警需用户持仓/阈值配置，留待后续阶段评估；三门禁仍保持关闭。

## 7. 本轮文件清单

- 新增：`app/fund_research_workbench/daily_report_history.py`
- 新增：`dashboard/pages/10_历史研究日报.py`
- 新增：`tests/test_3b19_daily_report_history.py`
- 修改：`app/fund_research_workbench/__init__.py`
- 新增证据：`reports/evidence/phase3B19/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B19_daily_report_history.md`；修改：`CHANGELOG.md`
