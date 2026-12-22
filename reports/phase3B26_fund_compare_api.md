# 阶段 3B-26 P2 产品化（九）：场外基金对比只读 API（FastAPI）

- 执行日期：2026-12-22（Asia/Shanghai）
- 基线提交：`15f7be99d78cfc5c1052e0540b89d2a31231ceff`（3B-25 已通过 Muse 独立验收）
- 范围：在既有 `/api/fund-research` 路由中新增多基金对比只读端点 `POST /api/fund-research/compare`；新增专项测试 `tests/test_3b26_fund_compare_api.py`。未修改正式数据库、无迁移；未改动 23:00 前瞻采集任务；三门禁保持 False。
- 结论：**多基金对比只读 API 已落地：复用 3B-13 只读工作台 `build_comparison`（SQLite URI `?mode=ro` + `PRAGMA query_only=ON`），仅允许同一 `peer_key` 同类组在共同历史区间按 `acc_nav` 描述性对比，不生成正式排名、超额收益或申赎信号；全部响应携带 `research_only=True / is_formal_advice=False` 与 `gates` 三项门禁；非法请求 400、未知字段 422、缺库 503。完整 pytest 5090 passed, 1 warning in 1601.79s（26:41），0 failed、0 skipped、exit 0；正式库与前瞻资产前后快照完全一致，三门禁保持 False。**

## 1. 端点说明

- `POST /api/fund-research/compare`：
  - 请求体（`ConfigDict(extra="forbid")`）：`codes`（必填，至少 2 个 6 位数字代码，不可重复）、可选 `start_date`/`end_date`（`YYYY-MM-DD`）。
  - 响应：`{**payload, **_flags()}`，包含 `phase`、`query`、`status`、`reason`、`comparison_basis`、`same_peer_group`、`peer_key`、`cross_group_comparison_allowed=False`、`ranking_generated=False`、`excess_return_status="not_available"`、`common_window`、`funds`、`curves`、`limitations`，并统一携带 `research_only=True`、`is_formal_advice=False`、`notice` 与 `gates`。
  - 状态映射：`invalid_request`/`invalid_code`（少于 2 只、重复、格式非法、日期非法或起止倒置）→ 400；`ok`/`not_comparable`/`insufficient_data` 等业务阻断状态返回 200 并保留 `status` 与原因；数据库缺失或只读读取失败 → 503。
  - 只读复用 `app/fund_research_workbench/service.py::build_comparison`，底层 `ro_session` 使用 `?mode=ro` 且 `PRAGMA query_only=ON`；不写库、不补造数据、不填 0。

## 2. 安全边界

- 全部只读：复用 `ro_session` 只读连接；不新增任何 INSERT/UPDATE/DELETE/commit/execute 写语句；不提供交易/下单接口。
- 所有响应显式携带 `research_only=True`、`is_formal_advice=False` 与 `gates`（三项门禁均为 False，`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 对比规则 fail-closed：不同 `peer_key` 返回 `not_comparable`；货币基金与净值型不混比；缺口/缺失/异常值阻断计算；不生成排名或买卖建议。
- 错误响应仅返回 `detail` 文本，不泄露内部堆栈；测试仅使用 `tmp_path` 临时 SQLite，调用前后临时 DB SHA256 不变。

## 3. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-26 专项测试 | **2 passed, 1 warning in 13.58s**（exit 0） | `reports/evidence/phase3B26/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11~3B-26 + 既有 API/组合测试） | **483 passed, 1 warning in 60.25s (0:01:00)**（exit 0） | `reports/evidence/phase3B26/related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5090 passed, 1 warning in 1601.79s (0:26:41)**（0 failed, 0 skipped, exit 0） | `reports/evidence/phase3B26/full_pytest.log` |

专项覆盖：同同类组两只基金对比 200 且返回 `status=ok`、`ranking_generated=False`、`same_peer_group=True`、`curves` 双份额、flags/三门禁；指定起止日期区间正常；不同同类组返回 `not_comparable` 且不生成排名；单只/重复/非法代码/非法日期/起止倒置 400；未知字段（`auto_trade`）422；缺失库 503；调用前后临时 DB SHA256 不变。

## 4. 安全与证据

- 正式库前后只读快照一致：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`、401,489,920 字节、mtime_ns `1797570560352060800`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `067521d7cf14a0b81f27481b1995ce612e0033d70614cac609312d70d73f8d5d`、82 个响应文件、`response_set_sha256=14970ee4be2cd6ad4317d3fae3c11399922e3c80311f715cc37ee8cbfeca10c4`。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未改动 23:00 前瞻采集任务、registry、原始响应与样本数量；未执行任何数据库迁移；未修改既有 `app/api/portfolio.py`、`app/fund_backtest/*`、`app/fund_research_workbench/*` 核心逻辑；完整 pytest 后未出现额外工作区副作用。

## 5. 已知限制

1. 对比仅限同一 `peer_key` 同类组、共同历史区间的描述性 `acc_nav` 对照；不做正式排名、超额收益、资金分配或买卖建议。
2. 响应包含归一化净值曲线，单次响应体随共同日期数增长；后续如页面消费需要可增加摘要/抽样参数。
3. 未提供认证/限流层，默认按本机研究服务使用；不暴露任何交易/下单接口。
4. 报告类只读端点（3B-5.5 实用报告）仍通过既有工作台/页面使用；后续如新增需保持 `?mode=ro` 只读连接。

## 6. 本轮文件清单

- 修改：`app/api/fund_research.py`（新增 `FundCompareRequest` 与 `POST /compare` 只读对比路由）
- 新增：`tests/test_3b26_fund_compare_api.py`
- 新增证据：`reports/evidence/phase3B26/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B26_fund_compare_api.md`；修改：`CHANGELOG.md`
