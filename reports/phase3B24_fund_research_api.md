# 阶段 3B-24 P2 产品化（七）：场外基金研究只读 API（FastAPI）

- 执行日期：2026-12-22（Asia/Shanghai）
- 基线提交：`88f40162df34c95d0f6939c1d5cdcfb514e3a341`（3B-23 已通过独立验收；开工前核对）
- 范围：新增 `app/api/fund_research.py`（FastAPI 路由），在 `app/main.py` 注册；新增专项测试 `tests/test_3b24_fund_research_api.py`。未修改正式数据库、无迁移；未改动 23:00 前瞻采集任务；三门禁保持 False。
- 结论：**场外基金研究只读 API 已落地：提供门禁状态、只读基金列表、数据覆盖审计、每日研究日报与纯内存风险预警评估端点；全部返回 `research_only=True / is_formal_advice=False` 与门禁状态；只读复用 `mode=ro` 加载器，不提供任何写入/交易/下单接口；非法参数/缺失库按 400/503 fail-closed。完整 pytest 5086 passed, 1 warning in 1475.50s（24:35），0 failed、0 skipped、exit 0；正式库与前瞻资产前后快照完全一致，三门禁保持 False。**

## 1. 端点清单（前缀 `/api/fund-research`）

- `GET /gates`：返回研究沙盒标识、说明与三项业务门禁（`report_gate_dict()`，全 False）。
- `GET /funds`：只读复用 `list_funds_for_backtest`，返回基金数、基金元数据与 `holding_period_hint`；DB 缺失/读取失败返回 503。
- `GET /data-gap-audit`：只读复用 `audit_data_coverage`，返回数据规模、费率覆盖、持有期、组合表、数据质量与缺口清单；缺失库/表返回 503。
- `GET /daily-report?report_date=YYYY-MM-DD&include_forward=false`：复用 `build_daily_research_report`；默认不读取 70MB 前瞻 registry，`include_forward=true` 时读取数据库同目录 `forward_observation/`（只读，缺失时 `available=False` 不伪造 0）；非法日期返回 400，缺库/表返回 503。
- `POST /risk-alerts/evaluate`：请求体 `holdings`（必填）、可选 `metrics_by_fund`、`target_weights`、`config`、`as_of_date`；纯内存调用 3B-20 引擎；未知字段 422，非法配置/持仓/指标 400；缺失指标显式 missing 不填 0。

## 2. 安全边界

- 全部只读：DB 访问复用 `list_funds_for_backtest` / `ro_session`（SQLite URI `?mode=ro` + `PRAGMA query_only=ON`）；风险预警为纯内存计算；不提供写入/交易/下单接口；`app/main.py` 仅新增 router 注册，未改既有路由逻辑。
- 所有响应显式携带 `research_only=True`、`is_formal_advice=False` 与 `gates` 三项门禁状态（`/data-gap-audit`、`/risk-alerts/evaluate` 在路由层合并 `_flags()`；`/daily-report` 与 `/gates`、`/funds` 均包含 `gates`）。
- 请求模型 `ConfigDict(extra="forbid")` 拒绝未知字段（如 `auto_trade` 返回 422）；错误响应不泄露内部堆栈。
- 测试仅使用 `tmp_path` 临时 SQLite 与临时前瞻目录，不触碰正式库。

## 3. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-24 专项测试 | **3 passed, 1 warning in 14.00s**（exit 0） | `reports/evidence/phase3B24/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11~3B-24 + 既有 API/组合测试） | **479 passed, 1 warning in 57.69s**（exit 0） | `reports/evidence/phase3B24/related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5086 passed, 1 warning in 1475.50s (0:24:35)**（0 failed, 0 skipped, exit 0） | `reports/evidence/phase3B24/full_pytest.log` |

专项覆盖：`/gates` 研究标识与三门禁 false；`/funds` 临时库只读列表与字段；`/data-gap-audit` 审计计数/缺口与三门禁；`/daily-report` 默认不含前瞻、`include_forward=true` 临时 registry 统计、非法日期 400、缺参数 422、三门禁；`/risk-alerts/evaluate` 集中度/偏离/回撤/波动/滞后事件、空指标 missing、未知字段 422、非法配置/持仓 400、三门禁；全部 5 个端点均断言 `gates` 三项 false、`source=static_closed`、`gate_version=3B-9.23.v1`；缺库 503；调用前后临时 DB SHA256 不变。

## 4. 安全与证据

- 正式库前后只读快照一致：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`、401,489,920 字节、mtime_ns `1797570560352060800`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `067521d7cf14a0b81f27481b1995ce612e0033d70614cac609312d70d73f8d5d`、82 个响应文件、`response_set_sha256=14970ee4be2cd6ad4317d3fae3c11399922e3c80311f715cc37ee8cbfeca10c4`。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未改动 23:00 前瞻采集任务、registry、原始响应与样本数量；未执行任何数据库迁移；未修改既有 `app/api/portfolio.py`、`app/fund_backtest/*`、`app/fund_research_workbench/*` 核心逻辑；完整 pytest 后未出现额外工作区副作用。

## 5. 已知限制

1. `/daily-report` 默认不加载 70MB 前瞻 registry；需要前瞻摘要时传 `include_forward=true`（读取数据库同目录 `forward_observation/`）。
2. `/funds` 返回列表与元数据，不做正式排名或买卖信号；`/risk-alerts/evaluate` 需调用方提供指标 JSON，缺失显式 missing。
3. 未提供认证/限流层，默认按本机研究服务使用；不暴露任何交易/下单接口。
4. 后续如需补录正式库数据，仍需官方来源证据、备份与明确迁移授权（3B-23 审计已量化缺口）。

## 6. 本轮文件清单

- 新增：`app/api/fund_research.py`
- 新增：`tests/test_3b24_fund_research_api.py`
- 修改：`app/main.py`（注册只读路由）
- 新增证据：`reports/evidence/phase3B24/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B24_fund_research_api.md`；修改：`CHANGELOG.md`

## 7. 独立验收修复记录

- 首轮 Muse 独立验收【打回】：`/data-gap-audit` 与 `/risk-alerts/evaluate` 响应缺少三门禁 `gates`。
- 最小修复：两路由响应合并 `_flags()`（携带 `gates`），专项测试对全部 5 个端点统一断言 `gates` 三项 false、`source=static_closed`、`gate_version=3B-9.23.v1`；未改下层引擎与数据层。
- 修复后复跑：专项 `3 passed in 14.00s`、相关 `479 passed in 57.69s`、完整 `5086 passed in 1475.50s (0:24:35)`；正式库/前瞻/三门禁快照仍一致。
