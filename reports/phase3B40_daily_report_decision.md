# 阶段 3B-40 P2 产品化（十七）：研究判断摘要接入每日研究日报与入口页速览

- 执行日期：2026-12-24（Asia/Shanghai）
- 基线提交：`e6ebe8439c29c772d8e7ef2bead096ed81f06530`（3B-39 与 2026-12-24 前瞻补跑之后）
- 范围：每日研究日报支持可选 `decision_codes`（1 只单基金或 2-10 只同组批量），payload 增加 `decision_summary`，Markdown 增加“研究判断摘要”节；API `/daily-report`、CLI `generate_daily_research_report.py`、页面 9 与页面 13 入口页同步接入；新增专项测试 `tests/test_3b40_daily_report_decision_integration.py`。未修改正式数据库、无迁移；已删除原定时任务，未重新注册定时任务；三门禁保持 False。
- 结论：**研究判断摘要已接入每日研究日报与入口页：日报可按需附加单基金或同组批量判断摘要，API/CLI 对非法/跨组/不存在代码分别返回 400/404 且不写库；入口页可按需读取单只或同组判断速览；完整 pytest 5135 passed, 1 warning in 1817.16s (0:30:17)；正式库/前瞻/门禁前后快照 `formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `385ce4a15dc8353a9a1d0a237257af43d5014ce0841a2f858be4e67db4066734`、402,255,872 字节、mtime_ns `1798009926208566500`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。**

## 1. 变更内容

- `app/fund_research_workbench/daily_report.py`：
  - `build_daily_research_report(..., decision_codes=None)` 支持单个代码（单基金判断卡）或逗号/空格分隔的多代码（同组批量判断摘要）；输出 `decision_summary`（`type`/`status`/`reason`/`result`），未传代码时为 `None`（旧日报行为不变）。
  - `render_daily_report_markdown` 在存在 `decision_summary` 时追加“## 研究判断摘要”节：单基金显示判断/置信度/关键理由/风险标记/改变条件；批量显示同类组、判断分布、按输入顺序的明细表与下一步核查；错误状态显式展示，不改写旧日报缺省输出。
  - `key_notes` 增加判断摘要提醒；不输出违禁买卖建议词。
- `app/api/fund_research.py`：`GET /api/fund-research/daily-report` 新增可选查询参数 `decision_codes`；批量 cross-group/invalid→400、不存在→404；正常返回完整日报 payload（含 `decision_summary`），并带 `research_only`/`is_formal_advice`/门禁状态。
- `scripts/generate_daily_research_report.py`：新增 `--decision-codes`；若判断摘要状态非 `found/ok`，打印错误并退出 1，不写日报文件。
- `dashboard/pages/9_每日研究日报.py`：新增可选“研究判断代码”输入框；生成日报时一并渲染/下载判断摘要，异常状态显示 warning。
- `dashboard/pages/13_研究入口与使用指南.py`：新增“研究判断速览（按需加载）”，支持单只判断卡与同组批量摘要速览；同步页面 9 操作路径与 API 描述。
- `reports/non_technical_user_guide.md`：同步页面 9 说明。
- 新增 `tests/test_3b40_daily_report_decision_integration.py`（4 项）：
  - 默认日报不含判断摘要且旧输出不变；单基金判断摘要嵌入 payload/Markdown；
  - 同组批量摘要嵌入；跨组/非法/不存在显式状态；
  - API 200/400/404、只读库 SHA256 不变；页面 9/13 静态检查；CLI 正常导出与失败不写文件；
  - 入口页 `summarize_decision_input` 单只/批量/跨组/空输入行为。

## 2. 安全边界

- 不写正式数据库、不迁移；判断摘要复用 3B-38/3B-39 只读模块（内部 `?mode=ro`）。
- 所有输出带 `research_only=True`、`is_formal_advice=False` 与三门禁状态；不输出 8 个违禁买卖建议词。
- 原 23:00 定时任务已删除，本阶段未重新注册定时任务；未改动前瞻资产。
- 旧日报（无 `decision_summary` 字段）仍可按原样渲染与归档读取，向后兼容。

## 3. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-40 专项 + 日报/历史/入口/API 关联测试 | **23 passed, 1 warning in 45.56s**（exit 0） | `reports/evidence/phase3B40/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11~3B-40 + 既有 API/组合测试） | **528 passed, 1 warning in 138.34s (0:02:18)** | `reports/evidence/phase3B40/related_history.log` |
| 真实库只读冒烟（日报 + 001938 单只 / 000001+000021+519066 批量 / 跨组拒绝） | **单只 001938 `research_ready`；批量 000001/000021/519066 `research_ready=2 / conditional_research=1`；跨组 `000001,000051` 400；`db_unchanged=true`；三门禁 False** | `reports/evidence/phase3B40/real_db_smoke.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5135 passed, 1 warning in 1817.16s (0:30:17)** | `reports/evidence/phase3B40/full_pytest.log` |

## 4. 安全与证据

- 正式库前后只读快照：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `385ce4a15dc8353a9a1d0a237257af43d5014ce0841a2f858be4e67db4066734`、402,255,872 字节、mtime_ns `1798009926208566500`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `05a7251ca7332e2db2e25d86ace1c8a25022f366287b1030b8ab6c84d1a12e04`、102 个响应文件、`response_set_sha256=b0e666a2830f5ae22a8eb81a2866abb6908b236b864a41a757fdd78612388c9b`（来自 2026-12-24 补跑，前后一致）。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未执行数据库迁移；未重新注册定时任务。

## 5. 已知限制

1. 判断摘要为按需附加项，未传 `decision_codes` 时日报不自动计算全市场判断（避免逐只计算导致日报变慢）。
2. 批量判断仍限 2～10 只且必须同一可验证 `peer_key`；跨组/货币混选拒绝。
3. 日报归档/历史接口保持向后兼容：旧日报无判断摘要，新日报含 `decision_summary`；历史列表摘要字段暂不额外拆列。

## 6. 本轮文件清单

- 修改：`app/fund_research_workbench/daily_report.py`
- 修改：`app/api/fund_research.py`
- 修改：`scripts/generate_daily_research_report.py`
- 修改：`dashboard/pages/9_每日研究日报.py`
- 修改：`dashboard/pages/13_研究入口与使用指南.py`
- 修改：`reports/non_technical_user_guide.md`
- 新增：`tests/test_3b40_daily_report_decision_integration.py`
- 新增证据：`reports/evidence/phase3B40/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`real_db_smoke.log`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B40_daily_report_decision.md`；修改：`CHANGELOG.md`
