# 阶段 3B-25 P2 产品化（八）：场外基金详情只读 API（FastAPI）

- 执行日期：2026-12-22（Asia/Shanghai）
- 基线提交：`9d5e8fcfd0934aa70efbd6f2918c59614703cae5`（3B-24 已通过 Muse 独立验收）
- 范围：在既有 `/api/fund-research` 路由中新增单基金详情只读端点 `GET /api/fund-research/funds/{code}`；新增专项测试 `tests/test_3b25_fund_detail_api.py`。未修改正式数据库、无迁移；未改动 23:00 前瞻采集任务；三门禁保持 False。
- 结论：**单基金详情只读 API 已落地：复用 3B-13 只读工作台 `build_fund_detail`（SQLite URI `?mode=ro` + `PRAGMA query_only=ON`），返回基金基本信息、份额列表、代表份额、分类、指标摘要、研究评分、净值/货币收益走势、分红历史、费率/规模/申赎摘要与限制说明；全部响应携带 `research_only=True / is_formal_advice=False` 与 `gates` 三项门禁；非法代码 400、不存在 404、缺库 503，不提供写入/交易接口。完整 pytest 5088 passed, 1 warning in 1339.96s（22:19），0 failed、0 skipped、exit 0；正式库与前瞻资产前后快照完全一致，三门禁保持 False。**

## 1. 端点说明

- `GET /api/fund-research/funds/{code}`：
  - 路径参数 `code`：6 位 ASCII 数字基金本体或份额代码；非 6 位数字返回 400。
  - 可选查询参数 `share_code`：指定份额代码（6 位数字）；格式非法或不属于该基金返回 400。
  - 响应：`{**detail, **_flags()}`，包含 `phase`、`status`、`basic_info`、`classification`、`shares`、`selected_share_code`、`representative_share_code`、`metrics_summary`、`money_metrics_summary`、`score`、`nav_series`/`money_series`、`dividend_history`、`fee_info`、`aum_info`、`subscription_info`、`limitations`，并统一携带 `research_only=True`、`is_formal_advice=False`、`notice` 与 `gates`。
  - 状态映射：`invalid_code` → 400；`not_found` → 404；`found`/`no_nav_data`/`terminated`/`excluded_product` 按详情状态返回 200 并保留原因；数据库缺失或只读读取失败 → 503。
  - 只读复用 `app/fund_research_workbench/service.py::build_fund_detail`，底层 `ro_session` 使用 `?mode=ro` 且 `PRAGMA query_only=ON`；不写库、不补造数据、不填 0。

## 2. 安全边界

- 全部只读：复用 `ro_session` 只读连接；不新增任何 INSERT/UPDATE/DELETE/commit/execute 写语句；不提供交易/下单接口。
- 所有响应显式携带 `research_only=True`、`is_formal_advice=False` 与 `gates`（三项门禁均为 False，`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 错误响应仅返回 `detail` 文本，不泄露内部堆栈；缺失库/表 fail-closed 返回 503。
- 测试仅使用 `tmp_path` 临时 SQLite，不触碰正式库；调用前后临时 DB SHA256 不变。

## 3. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-25 专项测试 | **2 passed, 1 warning in 14.79s**（exit 0） | `reports/evidence/phase3B25/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11~3B-25 + 既有 API/组合测试） | **481 passed, 1 warning in 58.22s**（exit 0） | `reports/evidence/phase3B25/related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5088 passed, 1 warning in 1339.96s (0:22:19)**（0 failed, 0 skipped, exit 0） | `reports/evidence/phase3B25/full_pytest.log` |

专项覆盖：合法基金详情 200 且返回基本信息/份额/代表份额/flags/三门禁；指定 `share_code` 正常返回；非法路径代码 400；不存在代码 404；非法/不属于该基金的 `share_code` 400；缺失库 503；调用前后临时 DB SHA256 不变。

## 4. 安全与证据

- 正式库前后只读快照一致：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`、401,489,920 字节、mtime_ns `1797570560352060800`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `067521d7cf14a0b81f27481b1995ce612e0033d70614cac609312d70d73f8d5d`、82 个响应文件、`response_set_sha256=14970ee4be2cd6ad4317d3fae3c11399922e3c80311f715cc37ee8cbfeca10c4`。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未改动 23:00 前瞻采集任务、registry、原始响应与样本数量；未执行任何数据库迁移；未修改既有 `app/api/portfolio.py`、`app/fund_backtest/*`、`app/fund_research_workbench/*` 核心逻辑；完整 pytest 后未出现额外工作区副作用。

## 5. 已知限制

1. 本端点只提供单基金详情，不做正式排名、买卖信号或投资建议；`score` 为研究评分，不是正式排名依据。
2. 详情响应包含净值/货币收益时间序列，单次响应体可能较大；后续如需要可分页或增加轻量摘要参数。
3. 未提供认证/限流层，默认按本机研究服务使用；不暴露任何交易/下单接口。
4. 实用报告（3B-5.5）与回测组合导出等既有能力仍通过既有工作台/页面使用；后续可评估新增报告只读端点（需保持 `?mode=ro` 只读连接）。

## 6. 本轮文件清单

- 修改：`app/api/fund_research.py`（新增 `GET /funds/{code}` 只读详情路由）
- 新增：`tests/test_3b25_fund_detail_api.py`
- 新增证据：`reports/evidence/phase3B25/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B25_fund_detail_api.md`；修改：`CHANGELOG.md`
