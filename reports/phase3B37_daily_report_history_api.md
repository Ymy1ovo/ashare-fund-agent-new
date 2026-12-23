# 阶段 3B-37 P2 产品化（十四）：每日研究日报历史只读 API（列表/查看/对比）

- 执行日期：2026-12-23（Asia/Shanghai）
- 基线提交：`9804d7c8085d9dd3833ed08e0a502c2b8b1542d8`（3B-36 已通过 Muse 独立验收）
- 范围：在 `/api/fund-research` 新增 3 个历史研究日报只读端点，复用 3B-19 `daily_report_history` 的列表/加载/对比与 `render_daily_report_markdown`；入口页与端点发现清单同步为 13 个端点；新增专项测试 `tests/test_3b37_daily_report_history_api.py`。未修改正式数据库、无迁移；未改动 23:00 前瞻采集任务；三门禁保持 False。
- 结论：**每日研究日报历史只读 API 已完成：只读扫描 `reports/daily_research`，支持列表、指定日期查看（可选 Markdown）与两日摘要对比；缺目录返回空列表、非法日期/同日对比 400、缺失日报 404、损坏/非目录 503；完整 pytest 5124 passed, 1 warning in 1721.28s (0:28:41)；正式库/前瞻/门禁前后快照 `formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `385ce4a15dc8353a9a1d0a237257af43d5014ce0841a2f858be4e67db4066734`、402,255,872 字节、mtime_ns `1798009926208566500`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。**

## 1. 变更内容

- `app/api/fund_research.py`：
  - 新增 `GET /api/fund-research/daily-report/history`：只读调用 `list_daily_reports(history_dir, allow_missing=True)`，返回 `directory_exists`、`count`、`reports`；条目中的 `json_path`/`markdown_path` 仅返回文件名，不泄露绝对路径；缺目录返回 200 空列表。
  - 新增 `GET /api/fund-research/daily-report/history/compare?date_a=&date_b=`：校验日期与不同日期后调用 `compare_daily_reports`，返回数据摘要与前瞻摘要变化；日期非法/同日 400、缺失 404、损坏或目录异常 503。
  - 新增 `GET /api/fund-research/daily-report/history/{report_date}`（可选 `include_markdown`）：只读加载指定日期日报 payload，可选追加 `render_daily_report_markdown` 文本；日期非法 400、缺失 404、损坏 503。
  - 所有成功响应合并 `_flags()`（`research_only=True`、`is_formal_advice=False`、三门禁 `gates`）。
  - `API_ENDPOINTS` 增加上述 3 个端点（共 13 个）。
- `dashboard/pages/13_研究入口与使用指南.py`：页面 API 端点清单同步加入 3 个历史日报端点（共 13 个）。
- `tests/test_3b29_api_discovery_health.py`：端点发现断言同步为 13 个并加入 3 个新路径。
- 新增 `tests/test_3b37_daily_report_history_api.py`（3 项测试）：
  - 列表与详情：临时库 + 临时历史目录归档两日日报；验证 200、倒序、flags/三门禁、路径仅文件名、详情 payload、`include_markdown=true` 返回 Markdown、库 SHA256 不变；
  - 对比与错误映射：验证两日摘要变化、非法日期 400、同日 400、缺失 404；
  - 缺目录/损坏 JSON/非目录路径：验证缺目录空列表 200、缺失 404、损坏 503、目录为文件 503。

## 2. 安全边界

- 全部只读：历史日报目录只读扫描，不写数据库、不修改/覆盖既有日报；不创建缺失目录。
- 所有成功响应携带 `research_only=True`、`is_formal_advice=False` 与 `gates`（三项门禁 False、`source=static_closed`、`gate_version=3B-9.23.v1`）。
- 错误响应仅返回 `detail` 文本，不泄露堆栈；列表不返回绝对路径。
- 未输出违禁买卖建议词；未改动 23:00 前瞻任务、registry、响应文件。

## 3. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-37 专项 + 入口/API 关联测试（3B-37/3B-29/3B-27/3B-19） | **13 passed, 1 warning in 19.37s**（exit 0） | `reports/evidence/phase3B37/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11~3B-37 + 既有 API/组合测试） | **517 passed, 1 warning in 93.78s (0:01:33)** | `reports/evidence/phase3B37/related_history.log` |
| 真实库只读冒烟（历史列表/详情/对比） | **列表 200（count=0, directory_exists=false）/ 详情 404 / 对比 404 / `db_unchanged=true` / 三门禁 False** | `reports/evidence/phase3B37/real_db_smoke.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5124 passed, 1 warning in 1721.28s (0:28:41)** | `reports/evidence/phase3B37/full_pytest.log` |

## 4. 安全与证据

- 正式库前后只读快照：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `385ce4a15dc8353a9a1d0a237257af43d5014ce0841a2f858be4e67db4066734`、402,255,872 字节、mtime_ns `1798009926208566500`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `4f6233e98178fc217a1687a94478a82e3ec5f16f1d9c797a768ad69eb03068d3`、92 个响应文件、`response_set_sha256=4919c9ac6d95ba1c4e336bf31a7effcb2bad960ea6a9e936e0d779829b351583`。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未执行数据库迁移；未改动 23:00 前瞻采集任务。

## 5. 已知限制

1. 历史日报目录固定为项目根目录 `reports/daily_research`，API 不接受客户端传入任意路径，避免路径穿越。
2. 列表返回的 `json_path`/`markdown_path` 仅文件名；如需完整路径请在本机页面 10 查看。
3. 历史日报归档仍由既有页面/CLI 生成，本阶段只提供只读 API，不提供归档写入接口。
4. 端点未提供认证/限流，默认按本机研究服务使用；不暴露任何交易/下单接口。

## 6. 本轮文件清单

- 修改：`app/api/fund_research.py`（新增 3 个历史日报只读端点，`API_ENDPOINTS` 13 个）
- 修改：`dashboard/pages/13_研究入口与使用指南.py`（端点清单 13 个）
- 修改：`tests/test_3b29_api_discovery_health.py`（端点数量/路径断言）
- 新增：`tests/test_3b37_daily_report_history_api.py`
- 新增证据：`reports/evidence/phase3B37/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`real_db_smoke.log`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B37_daily_report_history_api.md`；修改：`CHANGELOG.md`
