# 阶段 3B-29 P2 产品化（十二）：只读 API 发现/健康检查与入口页缺键 N/A 修复

- 执行日期：2026-12-23（Asia/Shanghai）
- 基线提交：`f1937031158e7cb39b20cecb3af8c6fb2caa4497`（3B-28 已通过 Muse 独立验收）
- 范围：在 `/api/fund-research` 新增只读端点发现 `GET /endpoints` 与只读数据库健康检查 `GET /health`；修复 3B-28 非阻塞建议（入口页摘要缺键统一显示 `N/A`，不填 0）；新增专项测试 `tests/test_3b29_api_discovery_health.py`。未修改正式数据库、无迁移；未改动 23:00 前瞻采集任务；三门禁保持 False。
- 结论：**只读 API 现提供端点发现与 `?mode=ro` 健康检查；入口页摘要计数缺键/None 统一显示 `N/A`；完整 pytest 5097 passed, 1 warning in 1493.91s（24:53），0 failed、0 skipped、exit 0；正式库与前瞻资产前后快照完全一致，三门禁保持 False。**

## 1. 变更内容

- `app/api/fund_research.py`：
  - 新增 `API_ENDPOINTS`（9 个端点）与 `GET /api/fund-research/endpoints`：返回 `api_prefix`、`count`、`endpoints`（method/path/description/`read_only=True`/`writes_database=False`），并携带 `research_only=True`、`is_formal_advice=False`、`notice`、`gates`。
  - 新增 `GET /api/fund-research/health`：通过 `ro_session`（SQLite URI `?mode=ro` + `PRAGMA query_only=ON`）执行 `SELECT 1`，返回 `status=ok`、`read_only=True`、`database_file`、`probe_ok` 与 flags/gates；缺库/只读连接失败/非 SQLite 异常返回 503，不创建数据库文件。
- `dashboard/pages/13_研究入口与使用指南.py`：
  - 新增 `format_summary_metric(value, thousands=False)` 与 `audit_summary_metrics(audit)`：计数缺键/None 统一显示 `N/A`，不填 0；实际值 0 正常显示 `0`。
  - 页面 API 端点清单同步补充 `/endpoints` 与 `/health`（共 9 个）。
- 未改动正式库、前瞻 registry/响应、23:00 任务、既有 API 业务逻辑与工作台核心逻辑。

## 2. 安全边界

- 全部只读：`/health` 复用 `ro_session` 只读连接；`/endpoints` 为静态元数据；均不写库、不创建缺失数据库。
- 所有响应显式携带 `research_only=True`、`is_formal_advice=False` 与 `gates`（三项门禁 False、`source=static_closed`、`gate_version=3B-9.23.v1`）。
- 错误响应仅返回 `detail` 文本，不泄露内部堆栈；缺库返回 503 且不产生文件。
- 页面缺键展示 `N/A`，不伪造 0；无违禁买卖建议词。

## 3. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-29 专项测试 | **3 passed, 1 warning in 15.92s**（exit 0） | `reports/evidence/phase3B29/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11~3B-29 + 既有 API/组合测试） | **490 passed, 1 warning in 69.40s (0:01:09)**（exit 0） | `reports/evidence/phase3B29/related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5097 passed, 1 warning in 1493.91s (0:24:53)**（0 failed, 0 skipped, exit 0） | `reports/evidence/phase3B29/full_pytest.log` |

专项覆盖：`/endpoints` 返回 9 个端点、全部 `read_only=True`/`writes_database=False`、flags/三门禁；`/health` 对临时库返回 `ok`、`read_only=True`、`probe_ok=True`、flags/三门禁且临时库 SHA256 不变；缺库 `/health` 返回 503 且不创建文件；页面缺键 `audit_summary_metrics({})` 五项均为 `N/A`，正常值格式化正确，页面源码包含新端点与 `N/A` 逻辑。

## 4. 安全与证据

- 正式库前后只读快照一致：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`、401,489,920 字节、mtime_ns `1797570560352060800`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `4f6233e98178fc217a1687a94478a82e3ec5f16f1d9c797a768ad69eb03068d3`、92 个响应文件、`response_set_sha256=4919c9ac6d95ba1c4e336bf31a7effcb2bad960ea6a9e936e0d779829b351583`。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未改动 23:00 前瞻采集任务、registry、原始响应与样本数量；未执行任何数据库迁移；完整 pytest 后未出现额外工作区副作用。

## 5. 已知限制

1. `/health` 仅执行 `SELECT 1` 只读探活，不校验业务表完整性；完整数据覆盖仍以 `/data-gap-audit` 为准。
2. `/endpoints` 为静态端点清单，需在新增/删除路由时同步维护 `API_ENDPOINTS`。
3. 未提供认证/限流层，默认按本机研究服务使用；不暴露任何交易/下单接口。

## 6. 本轮文件清单

- 修改：`app/api/fund_research.py`（新增 `/endpoints`、`/health`）
- 修改：`dashboard/pages/13_研究入口与使用指南.py`（缺键 `N/A` 修复 + API 清单补充）
- 新增：`tests/test_3b29_api_discovery_health.py`
- 新增证据：`reports/evidence/phase3B29/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B29_api_discovery_health.md`；修改：`CHANGELOG.md`
