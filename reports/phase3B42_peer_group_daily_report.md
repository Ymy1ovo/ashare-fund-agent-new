# 阶段 3B-42 P2 产品化（十九）：同类组整组研究判断接入每日研究日报与入口页速览

- 执行日期：2026-12-24（Asia/Shanghai）
- 基线提交：`20ab2ccc8e45a30abb841000493996222bac7a65`（3B-41 已通过 Muse 独立验收）
- 范围：每日研究日报新增可选 `decision_peer_key`（按同类组自动整组判断），payload 增加 `decision_summary` 类型 `peer_group`，Markdown 增加对应研究判断摘要节；API `/daily-report`、CLI `generate_daily_research_report.py`、页面 9、页面 13 入口页速览同步支持 `peer_key`；新增专项测试 `tests/test_3b42_peer_group_daily_report.py`。未修改正式数据库、无迁移；未注册定时任务；三门禁保持 False。
- 结论：**同类组整组研究判断已接入日报与入口页：`decision_peer_key` 自动复用 3B-41 整组判断，日报/Markdown/API/CLI/页面 13 均可按 peer_key 获取整组摘要；`decision_codes` 与 `decision_peer_key` 同时提供时 400/退出 1 拒绝；完整 pytest 5141 passed, 1 warning in 1783.24s (0:29:43)；正式库/前瞻/门禁前后快照 `formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `385ce4a15dc8353a9a1d0a237257af43d5014ce0841a2f858be4e67db4066734`、402,255,872 字节、mtime_ns `1798009926208566500`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。**

## 1. 变更内容

- `app/fund_research_workbench/daily_report.py`：
  - `build_daily_research_report(..., decision_peer_key=None)`：与 `decision_codes` 互斥（同时提供抛出 `WorkbenchDataError`）；`decision_peer_key` 调用 `build_peer_group_decision`，`decision_summary.type=peer_group`，`status/reason/result` 显式保留。
  - `_decision_note` / `render_daily_report_markdown` 支持 `peer_group` 类型，展示同类组、判断分布、按 `fund_code` 升序的成员表与组内下一步核查；旧日报（无 `decision_summary`）保持原样。
- `app/api/fund_research.py`：`GET /api/fund-research/daily-report` 新增 `decision_peer_key` 查询参数；只有 `decision_peer_key` 时 200 返回整组摘要，`decision_codes` 与 `decision_peer_key` 同时提供返回 400；不存在 404、unknown/单成员/超限 400；API 描述同步。
- `scripts/generate_daily_research_report.py`：新增 `--decision-peer-key`；与 `--decision-codes` 同时提供或摘要状态异常时退出 1 且不写日报。
- `dashboard/pages/9_每日研究日报.py`：新增可选同类组 `peer_key` 输入框。
- `dashboard/pages/13_研究入口与使用指南.py`：`summarize_decision_input` 支持含 `|` 的 `peer_key` 自动整组判断速览；页面说明同步。
- `reports/non_technical_user_guide.md`：同步页面 9 说明。
- 新增 `tests/test_3b42_peer_group_daily_report.py`（3 项）：
  - 日报按 peer_key 生成整组判断摘要；codes+peer_key 互斥拒绝；单成员/unknown/不存在状态；
  - API 200/400/404、只读库 SHA256 不变；CLI 正常导出与互斥失败不写文件；
  - 页面 9/13 静态检查与入口页 `summarize_decision_input` 按 peer_key 返回整组速览。

## 2. 安全边界

- 不写正式数据库、不迁移；整组判断复用 3B-41 只读模块与 3B-39 批量判断（内部 `?mode=ro`）。
- 所有输出带 `research_only=True`、`is_formal_advice=False` 与三门禁状态；不输出 8 个违禁买卖建议词。
- 未注册定时任务；未改动前瞻资产；旧日报向后兼容。

## 3. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-42 专项 + 日报/同类组/入口/API 关联测试（3B-42/3B-40/3B-41/3B-27/3B-29） | **15 passed, 1 warning in 68.55s (0:01:08)** | `reports/evidence/phase3B42/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11~3B-42 + 既有 API/组合测试） | **534 passed, 1 warning in 163.17s (0:02:43)** | `reports/evidence/phase3B42/related_history.log` |
| 真实库只读冒烟（日报按 peer_key 整组判断 + 错误路径） | **`active_equity|中证800` 日报整组摘要 200（peer_group / ok / `research_ready=2 / conditional_research=1`）；codes+peer_key 400、不存在 404、unknown 400；`db_unchanged=true`；三门禁 False** | `reports/evidence/phase3B42/real_db_smoke.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5141 passed, 1 warning in 1783.24s (0:29:43)** | `reports/evidence/phase3B42/full_pytest.log` |

## 4. 安全与证据

- 正式库前后只读快照：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `385ce4a15dc8353a9a1d0a237257af43d5014ce0841a2f858be4e67db4066734`、402,255,872 字节、mtime_ns `1798009926208566500`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `05a7251ca7332e2db2e25d86ace1c8a25022f366287b1030b8ab6c84d1a12e04`、102 个响应文件、`response_set_sha256=b0e666a2830f5ae22a8eb81a2866abb6908b236b864a41a757fdd78612388c9b`（前后一致）。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未执行数据库迁移；未注册或修改定时任务。

## 5. 已知限制

1. 日报中 `decision_codes` 与 `decision_peer_key` 互斥；API/CLI 明确拒绝同时提供，页面 9 显示错误。
2. 整组判断沿袭 3B-41 规则：只取每只基金主份额、同组 2～10 只、unknown/超限拒绝，不排名。
3. 旧日报无 `decision_summary` 时输出保持不变。

## 6. 本轮文件清单

- 修改：`app/fund_research_workbench/daily_report.py`
- 修改：`app/api/fund_research.py`
- 修改：`scripts/generate_daily_research_report.py`
- 修改：`dashboard/pages/9_每日研究日报.py`
- 修改：`dashboard/pages/13_研究入口与使用指南.py`
- 修改：`reports/non_technical_user_guide.md`
- 新增：`tests/test_3b42_peer_group_daily_report.py`
- 新增证据：`reports/evidence/phase3B42/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`real_db_smoke.log`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B42_peer_group_daily_report.md`；修改：`CHANGELOG.md`
