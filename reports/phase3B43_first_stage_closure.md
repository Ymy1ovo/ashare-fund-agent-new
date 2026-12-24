# 阶段 3B-43 第一阶段收口：日报归档闭环、入口页同类组联动与端到端验收

- 执行日期：2026-12-24（Asia/Shanghai）
- 基线提交：`ca0db4640484473411d34412897b099d96ffc436`（3B-42 已通过 Muse 独立验收）
- 范围：页面 9 新增“同时归档到历史日报目录”选项并实库归档一份带整组研究判断的真实日报；页面 13 新增同类组列表/选择联动并更新已删除定时任务说明；新增端到端收口测试 `tests/test_3b43_first_stage_closure.py`；同步用户指南；未修改正式数据库、无迁移；未注册定时任务；三门禁保持 False。
- 结论：**第一阶段核心目标收口完成：真实日报已归档到 `reports/daily_research`（2026-12-24，含 `active_equity|中证800` 整组判断摘要），历史日报列表/查看/对比实库链路打通；入口页可直接展开可整组判断的同类组列表并生成整组判断；端到端链路（同类组发现→整组判断→单基金→批量→日报→历史）测试通过；完整 pytest 5143 passed, 1 warning in 1526.05s (0:25:26)；正式库/前瞻/门禁前后快照 `formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `385ce4a15dc8353a9a1d0a237257af43d5014ce0841a2f858be4e67db4066734`、402,255,872 字节、mtime_ns `1798009926208566500`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。**

## 1. 本轮收口内容

- `dashboard/pages/9_每日研究日报.py`：
  - 新增 `default_history_dir()`（`reports/daily_research`）与“同时归档到历史日报目录（拒绝覆盖）”勾选项。
  - 生成日报后若勾选归档，调用 `export_daily_report` 写入历史目录；文件已存在时显式报错、不覆盖。
  - 真实归档：`reports/daily_research/daily_research_report_2026-12-24.md/.json`（由 CLI 生成，含 `decision_peer_key=active_equity|中证800` 整组判断摘要）。
- `dashboard/pages/13_研究入口与使用指南.py`：
  - 新增 `peer_group_choices(listing)` 与 `render_decision_summary(summary)`，复用页面 13 研究判断速览渲染。
  - 新增“显示可整组判断的同类组列表（只读）”勾选/下拉/按钮：从 `list_peer_groups` 读取可验证组（2～10 只）直接选择生成整组判断，无需手输 `peer_key`。
  - 更新数据与安全说明：原每日 23:00 前瞻定时任务已删除，当前前瞻观察仅通过手动运行 runner；页面/API 保持只读。
- `reports/non_technical_user_guide.md`：同步页面 9 归档选项与页面 13 同类组列表说明。
- 新增 `tests/test_3b43_first_stage_closure.py`（2 项）：
  - 端到端链路：同类组列表 → 整组判断 → 单基金判断 → 批量判断 → 日报（含整组摘要）→ 两日归档 → 历史列表/查看/对比，全部带 flags/gates 且库 SHA256 不变；
  - 页面 9/13 静态内容与 `peer_group_choices` / `summarize_decision_input` 整组速览验证。

## 2. 第一阶段目标完成清单

| 目标项 | 状态 | 说明 |
|---|---|---|
| 单基金研究判断卡 | ✅ | 三档判断 + 理由/风险/缺口/改变条件/边界，不依赖持仓 |
| 同组多基金批量判断 | ✅ | 2～10 只同 `peer_key`，输入顺序、不排名、不依赖持仓 |
| 同类组发现与自动整组判断 | ✅ | 28 组/13 组可整组判断，自动选主份额按 fund_code 升序 |
| 每日研究日报接入判断摘要 | ✅ | 单只/批量/整组三种方式，互斥校验，旧日报兼容 |
| 日报真实归档与历史闭环 | ✅ | 已归档 2026-12-24 真实日报；历史列表/查看/对比接口可用 |
| 入口页研究判断速览与同类组列表 | ✅ | 支持代码/手输 peer_key/列表选择整组 |
| 只读 API 与 CLI | ✅ | 17 个只读端点；单基金/批量/同类组/日报均有 CLI |
| 安全边界 | ✅ | 不写正式库、无迁移、三门禁 False、无违禁建议词 |
| 数据缺口显式化 | ✅ | 持有期官方规则 / 组合持仓 / 部分费率阶梯均显式保留，不伪造 |

非阻塞剩余：持有期结构化规则需官方合同/招募书；组合持仓属个人数据；部分终止/无阶梯表份额未猜测补录；原 23:00 定时任务已按用户要求删除，前瞻观察改为手动运行 runner。

## 3. 如何查看效果

- Streamlit 工作台：
  - `.venv\Scripts\python.exe -m streamlit run dashboard/app.py`
  - 页面 7：筛选/详情/对比 + 研究判断卡 + 按代码或同类组批量判断。
  - 页面 9：每日研究日报（可选判断代码/peer_key，可勾选归档到历史目录）。
  - 页面 13：研究入口/门禁/API 清单/研究判断速览/同类组列表。
- 只读 API：
  - `uvicorn app.main:app --host 127.0.0.1 --port 8000`
  - 示例：`GET /api/fund-research/funds/001938/decision`、`GET /api/fund-research/peer-groups`、`POST /api/fund-research/peer-groups/decision`、`GET /api/fund-research/daily-report/history`。
- CLI 示例：
  - `PYTHONUTF8=1 .venv/Scripts/python.exe scripts/generate_peer_group_decision.py --list`
  - `PYTHONUTF8=1 .venv/Scripts/python.exe scripts/generate_daily_research_report.py --date 2026-12-24 --decision-peer-key "active_equity|中证800"`

## 4. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-43 专项 + 日报/入口/API 关联测试 | **13 passed, 1 warning in 44.20s** | `reports/evidence/phase3B43/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11~3B-43 + 既有 API/组合测试） | **536 passed, 1 warning in 147.48s (0:02:27)** | `reports/evidence/phase3B43/related_history.log` |
| 真实库只读冒烟（历史日报列表/查看 + 同类组列表） | **历史日报列表 200（count=1）、详情 2026-12-24 200（peer_group / ok / `active_equity|中证800` / Markdown 含研究判断摘要）、同类组列表 28 组、`db_unchanged=true`、三门禁 False** | `reports/evidence/phase3B43/real_db_smoke.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5143 passed, 1 warning in 1526.05s (0:25:26)** | `reports/evidence/phase3B43/full_pytest.log` |

## 5. 安全与证据

- 正式库前后只读快照：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `385ce4a15dc8353a9a1d0a237257af43d5014ce0841a2f858be4e67db4066734`、402,255,872 字节、mtime_ns `1798009926208566500`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `05a7251ca7332e2db2e25d86ace1c8a25022f366287b1030b8ab6c84d1a12e04`、102 个响应文件、`response_set_sha256=b0e666a2830f5ae22a8eb81a2866abb6908b236b864a41a757fdd78612388c9b`（前后一致）。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未执行数据库迁移；未注册或修改定时任务。

## 6. 本轮文件清单

- 修改：`dashboard/pages/9_每日研究日报.py`
- 修改：`dashboard/pages/13_研究入口与使用指南.py`
- 修改：`reports/non_technical_user_guide.md`
- 新增：`tests/test_3b43_first_stage_closure.py`
- 新增：`reports/daily_research/daily_research_report_2026-12-24.md`、`.json`（真实归档日报）
- 新增证据：`reports/evidence/phase3B43/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`real_db_smoke.log`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B43_first_stage_closure.md`；修改：`CHANGELOG.md`
