# 阶段 3B-36 P2 产品化（十三）：基金实用报告只读摘要 API 与只读连接上下文

- 执行日期：2026-12-23（Asia/Shanghai）
- 基线提交：`38bfc983679b53d3a05e88918b952b16e32954b1`（3B-35 已通过 Muse 独立验收）
- 范围：新增全局只读连接上下文 `readonly_db_mode()`；在 `/api/fund-research` 新增 `GET /funds/{code}/report`（复用 3B-5.5 `build_practical_report`，可选返回 Markdown）；入口页与端点发现清单同步为 10 个端点；新增专项测试 `tests/test_3b36_fund_report_api.py`。未修改正式数据库、无迁移；未改动 23:00 前瞻采集任务；三门禁保持 False。
- 结论：**只读实用报告摘要 API 已完成，请求期间底层 `get_connection` 切换为 SQLite `?mode=ro` + `PRAGMA query_only=ON`，不创建缺失数据库、不写正式库；真实库 000001 只读冒烟返回 200 且库 SHA256 不变；完整 pytest 5121 passed, 1 warning in 1918.57s (0:31:58)；正式库/前瞻/门禁前后快照 `formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `385ce4a15dc8353a9a1d0a237257af43d5014ce0841a2f858be4e67db4066734`、402,255,872 字节、mtime_ns `1798009926208566500`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。**

## 1. 变更内容

- `app/database/db.py`：
  - 新增 `_READONLY_DB_MODE: ContextVar[bool]` 与 `@contextmanager readonly_db_mode()`。
  - `get_connection(db_path)` 在只读上下文激活时：先校验数据库文件存在（缺失抛 `sqlite3.OperationalError`，不创建文件/目录），使用 SQLite URI `file:<abs>?mode=ro`（`uri=True`）连接，设置 `row_factory`、`PRAGMA query_only=ON`、`PRAGMA temp_store=MEMORY`、`PRAGMA busy_timeout=5000`；跳过 `ensure_runtime_dirs()` 与目录创建。
  - 非只读分支保持原有逻辑不变（默认行为完全兼容）。
- `app/api/fund_research.py`：
  - 新增路由 `GET /api/fund-research/funds/{code}/report`（可选查询参数 `include_markdown`，默认 false）。
  - 六位数字代码校验失败返回 400；数据库文件不存在返回 503；在 `readonly_db_mode()` 上下文内调用 `build_practical_report(code, db_path)`；捕获 `WorkbenchDataError / sqlite3.Error / OSError / ValueError` 返回 503。
  - 报告 `status=invalid_code` 返回 400、`not_found` 返回 404；成功响应合并 `_flags()`（`research_only=True`、`is_formal_advice=False`、三门禁 `gates`）；`include_markdown=true` 时附加 `markdown=report_to_markdown(doc)`。
  - `API_ENDPOINTS` 增加该端点（共 10 个）。
- `dashboard/pages/13_研究入口与使用指南.py`：页面 API 端点清单同步加入 `/api/fund-research/funds/{code}/report`（共 10 个）。
- `tests/test_3b29_api_discovery_health.py`：端点发现断言同步为 10 个并加入新路径。
- 新增 `tests/test_3b36_fund_report_api.py`（3 项测试）：
  - 只读上下文拒绝写入（`query_only=1`、INSERT 抛错）、退出上下文恢复可写、缺失库抛错且不创建文件；
  - 临时库报告 API：200/flags/三门禁/`1_basic_info`/`12_limitations`/`gate`、`include_markdown=true` 返回 Markdown、非法代码 400、不存在 404、库 SHA256 前后不变；
  - 缺失数据库返回 503 且不创建文件。

## 2. 安全边界

- 只读保证：API 请求在 `readonly_db_mode()` 内执行，所有 `get_connection` 均以 `?mode=ro` + `PRAGMA query_only=ON` 打开；不写库、不迁移、不创建缺失库。
- 所有成功响应携带 `research_only=True`、`is_formal_advice=False` 与 `gates`（三项门禁 False、`source=static_closed`、`gate_version=3B-9.23.v1`）。
- 错误响应仅返回 `detail` 文本，不泄露堆栈；缺库 503 不产生文件。
- 未输出违禁买卖建议词；未改动 23:00 前瞻任务、registry、响应文件。

## 3. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-36 专项 + 入口/API 关联测试（3B-36/3B-29/3B-27/3B-28） | **10 passed, 1 warning in 23.66s**（exit 0） | `reports/evidence/phase3B36/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11~3B-36 + 既有 API/组合测试） | **514 passed, 1 warning in 135.34s (0:02:15)**（exit 0） | `reports/evidence/phase3B36/related_history.log` |
| 真实库只读冒烟（000001，`include_markdown=true`） | **200 / `db_unchanged=true` / 三门禁 False / Markdown 首行 `# 研究报告：华夏成长混合（000001）`** | `reports/evidence/phase3B36/real_db_smoke.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5121 passed, 1 warning in 1918.57s (0:31:58)** | `reports/evidence/phase3B36/full_pytest.log` |

## 4. 安全与证据

- 正式库前后只读快照：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `385ce4a15dc8353a9a1d0a237257af43d5014ce0841a2f858be4e67db4066734`、402,255,872 字节、mtime_ns `1798009926208566500`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `4f6233e98178fc217a1687a94478a82e3ec5f16f1d9c797a768ad69eb03068d3`、92 个响应文件、`response_set_sha256=4919c9ac6d95ba1c4e336bf31a7effcb2bad960ea6a9e936e0d779829b351583`。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未执行数据库迁移；未改动 23:00 前瞻采集任务。

## 5. 已知限制

1. `readonly_db_mode()` 是上下文级开关，依赖 `get_connection` 的连接创建路径；若未来代码直接 `sqlite3.connect` 需自行保证只读。
2. 报告内容沿用 3B-5.5 `build_practical_report` 的现有口径与限制，数据缺口（持有期结构化规则、组合持仓）仍按原样显式展示，不补造。
3. 端点未提供认证/限流，默认按本机研究服务使用；不暴露任何交易/下单接口。
4. 端点发现清单为静态维护，新增路由时需同步 `API_ENDPOINTS` 与入口页。

## 6. 本轮文件清单

- 修改：`app/database/db.py`（新增 `readonly_db_mode()` 与只读连接分支）
- 修改：`app/api/fund_research.py`（新增 `/funds/{code}/report`，`API_ENDPOINTS` 10 个）
- 修改：`dashboard/pages/13_研究入口与使用指南.py`（端点清单 10 个）
- 修改：`tests/test_3b29_api_discovery_health.py`（端点数量/路径断言）
- 新增：`tests/test_3b36_fund_report_api.py`
- 新增证据：`reports/evidence/phase3B36/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`real_db_smoke.log`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B36_fund_report_api.md`；修改：`CHANGELOG.md`
