# 阶段 3B-46 多窗口后续净值观察与数据完整性优先级审计

- 执行日期：2026-12-25（Asia/Shanghai）
- 基线提交：`91b7cf634c6753aed701337e615507a6b4ab45e6`（3B-45 已通过 Muse 独立验收）
- 范围：在 3B-44/45 基础上补齐多窗口后续净值描述性观察（20/60/120 条窗口），新增数据完整性与验证样本优先级只读审计（模块 + API + CLI + 页面 13 入口）；不写正式数据库、不迁移、不恢复 23:00 定时任务、不修改 `app/quant`/`app/data`。
- 结论：**多窗口验证与优先级审计能力已落地并通过测试**；但真实库最新净值仍停留在 2026-11-23（距 2026-12-25 滞后 32 天），2026-12-24 快照之后无任何新净值，多窗口验证诚实返回 `insufficient_horizon`/`insufficient_evidence`；3 份单日快照稳定性仍为 `insufficient_history`。优先级审计真实输出 9 项（P1=4 / P2=4 / P3=1），明确把“净值数据滞后”“费率缺口”“持有期结构化缺失”“同类组可靠性 blocked/low”列为优先核查项；本轮不自动补数、不伪造数据、不填 0。“正式投资决策能力已达到”仍不成立。

## 1. 本轮新增能力

### 1.1 多窗口后续净值描述性观察（`decision_validation.py`）

- 新增 `validate_snapshot_multi_window(snapshot, db_path, windows=(20,60,120))`：
  - 对每个实体读取快照日期之后的 `fund_nav_daily`（`nav_kind='net_value'`，`acc_nav` 优先、回退 `unit_nav`），按首个 N 条有效净值分别计算窗口累计变化与窗口内最大回撤；
  - 每个窗口状态为 `descriptive_available`（观察 ≥N）或 `insufficient_horizon`（不足 N，附实际观察条数与原因）；
  - 实体状态 `descriptive_available` / `partial_descriptive` / `insufficient_horizon` / `no_data`；顶层状态 `descriptive_available` / `partial_descriptive` / `insufficient_evidence` / `no_entities`；`window_summary` 按窗口汇总可用实体数；
  - 所有输出带 `descriptive_only=True`、`cannot_prove_predictive_value=True`、研究沙盒 flags、三门禁 `gates` 与限制说明；
  - `windows` 非法（空、非正整数、非序列）fail-closed 抛 `WorkbenchDataError`。
- 原 `validate_snapshot_against_nav` 行为保持兼容（单窗口阈值口径，至少 20 条观察后使用全部后续净值）。
- API 快照详情 `?include_validation=true` 在保留 `nav_validation` 的同时新增 `nav_validation_windows`；页面 13 详情展示窗口状态摘要；用户指南同步。

### 1.2 数据完整性与验证样本优先级审计（`data_completeness_priority.py`）

- 新增 `build_data_completeness_priorities(db_path, history_dir=None, as_of_date=None)`：
  - 复用 3B-23 `audit_data_coverage`（费率/持有期/组合/数据质量缺口）、3B-41 `list_peer_groups`（同类组可靠性分布）与 3B-45 `summarize_decision_stability`（快照跨日样本）；
  - 输出按 P1/P2/P3 排序的只读工作清单，每条包含 `item_id`、`priority`、`category`、`title`、`count`、`detail`、`why_it_matters`、`next_action`、`can_auto_fix=False`、`evidence_required`，并汇总 `priority_counts`、`next_priority_ids`、`peer_reliability_summary`、`snapshot_stability_summary`；
  - 覆盖：申购/赎回与销售服务费覆盖、持有期结构化缺失、净值新鲜度滞后天数、同类组 blocked/low 与无 high 组、历史快照序列不足、数据质量非 ok、用户组合持仓为空等；
  - 不自动写入正式库、不补数、不填 0；`as_of_date` 仅用于净值滞后提示；输出带 `research_only=True`、`is_formal_advice=False`、三门禁 `gates`。
- 新增只读 API `GET /api/fund-research/data-completeness-priorities`（端点总数 21 → 22），缺库/表缺失等异常返回 503。
- 新增 CLI `scripts/audit_completeness_priorities.py`：支持 `--format markdown|json`、`--as-of`、`--snapshot-dir`、`--out-dir`（写入 `completeness_priorities.md/.json`，拒绝覆盖）。
- 页面 13 新增“数据完整性与验证样本优先级（只读）”按钮区，展示 P1/P2/P3 计数与逐项下一步；API 清单同步 22 个端点；页脚更新为阶段 3B-46。

## 2. 真实审计与真实库冒烟

- 真实 CLI 输出（`reports/evidence/phase3B46/real_priorities_cli.md`）：`as_of_date=2026-12-25`，项目总数 **9**，`P1=4 / P2=4 / P3=1`：
  - **P1**：`fee:purchase_redeem_coverage`（purchase+redemption 双覆盖 69/149，缺 80 个份额）、`audit:holding_period_structured_data`（名称含持有期/定开特征 12 个份额；结构化表不可用，规则数 N/A；`min_holding` 非空 0）、`data:nav_freshness`（最新净值 2026-11-23，距 2026-12-25 滞后 32 天）、`peer:reliability_blocked_low`（28 组：blocked=7 / low=9 / medium=12 / high=0，blocked+low=16）。
  - **P2**：`data:quality_non_ok`（29 条：missing 26 / ok 5 / warning 3）、`history:insufficient_series`（3 份快照 / 3 个序列 / 历史不足 3）、`fee:sales_service_coverage`（覆盖 126/149，缺 23 个份额）、`peer:no_high_reliability_group`（high=0，medium=12 仅适合描述性对照）。
  - **P3**：`audit:portfolio_holdings_empty`（portfolio=0 行、portfolio_holding=0 行，用户数据不伪造）。
- 真实库冒烟（`reports/evidence/phase3B46/real_db_smoke.log`）：
  - 端点 22；优先级 API 200（`phase=3B-46`、`as_of_date=2026-12-25`、`item_count=9`、`P1=4/P2=4/P3=1`）；`audit_summary`：120 只基金 / 149 份额 / 245,656 条净值 / 最新净值 2026-11-23 / 376 条分红；
  - 000509 快照 `include_validation=true` 200：原 `nav_validation=insufficient_evidence` / 实体 `insufficient_horizon`；`nav_validation_windows` phase 3B-46、status `insufficient_evidence`、windows `[20,60,120]`，三个窗口 `window_summary` 均 `insufficient_evidence`（0 可用 / 1 不足），实体 `total_post_snapshot_observations=0`；
  - `research_only=true`、`is_formal_advice=false`、三门禁 False、`db_unchanged=true`。

## 3. 如何查看/复现

- CLI 优先级：`PYTHONUTF8=1 .venv\Scripts\python.exe scripts/audit_completeness_priorities.py --format markdown`（可加 `--out-dir` 导出）
- API：`GET /api/fund-research/data-completeness-priorities`；快照详情 `GET /api/fund-research/decision-snapshots/{snapshot_id}?include_validation=true` 同时返回 `nav_validation` 与 `nav_validation_windows`
- 页面 13：点击“读取数据完整性优先级”；查看快照详情勾选 `include_validation` 时显示多窗口观察摘要
- 用户指南路径 F 已更新。

## 4. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-46 专项 + 3B-44/45/入口页/判断卡/同类组/API 关联测试 | **24 passed, 1 warning in 85.59s (0:01:25)** | `reports/evidence/phase3B46/green_new_tests.log` |
| 相关回归（45 个测试文件：3B-4.3~3B-46 + 既有 API/组合测试） | **546 passed, 1 warning in 184.37s (0:03:04)** | `reports/evidence/phase3B46/related_history.log` |
| 真实库只读冒烟 | 见第 2 节（`db_unchanged=true`、三门禁 False） | `reports/evidence/phase3B46/real_db_smoke.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5153 passed, 1 warning in 1812.81s (0:30:12)** | `reports/evidence/phase3B46/full_pytest.log` |

## 5. 安全与证据

- 正式库前后只读快照：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `385ce4a15dc8353a9a1d0a237257af43d5014ce0841a2f858be4e67db4066734`、402,255,872 字节、mtime_ns `1798009926208566500`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `05a7251ca7332e2db2e25d86ace1c8a25022f366287b1030b8ab6c84d1a12e04`、102 个响应文件、`response_set_sha256=b0e666a2830f5ae22a8eb81a2866abb6908b236b864a41a757fdd78612388c9b`（前后一致）。
- 三项业务门禁保持 `false`（`source=static_closed`、`gate_version=3B-9.23.v1`）。
- 未执行数据库迁移；未注册或修改定时任务（23:00 前瞻定时任务保持已删除状态）；未新增任何写库端点；优先级审计只读，不自动补数。
- 所有新增输出均携带 `research_only=True`、`is_formal_advice=False`；扫描无 8 个违禁买卖建议词。

## 6. 尚未完成与后续方向（诚实边界）

- **验证样本积累受数据新鲜度阻塞**：正式库最新净值 2026-11-23，2026-12-24 快照之后没有新净值；必须先有新净值落库（且补数需明确授权与来源证据）才可能从 `insufficient_horizon` 进入描述性结果；本轮不伪造净值、不手工填值。
- 3 份真实快照均为单日 2026-12-24，稳定性仍全部为 `insufficient_history`；需按日手动归档积累，不能事后补造历史判断。
- 同类组可靠性仍无 `high` 组（blocked 7 / low 9 / medium 12 / high 0）；数据完整性缺口（申赎费率缺 80 份额、销售服务费缺 23 份额、持有期结构化缺失、数据质量 29 条非 ok、组合持仓为空）显式保留，按 P1/P2/P3 清单核查补证。
- 后续可扩展：待新净值入库后自动重跑多窗口验证；按 P1 清单补齐官方费率/持有期/基准证据；继续按日归档快照；仍保持描述性边界与三门禁关闭。

## 7. 本轮文件清单

- 修改：`app/fund_research_workbench/decision_validation.py`（多窗口观察）
- 新增：`app/fund_research_workbench/data_completeness_priority.py`（数据完整性优先级审计）
- 修改：`app/fund_research_workbench/__init__.py`（导出）
- 修改：`app/api/fund_research.py`（`/data-completeness-priorities`，端点 21→22；详情增加 `nav_validation_windows`）
- 新增：`scripts/audit_completeness_priorities.py`（只读优先级 CLI）
- 修改：`dashboard/pages/13_研究入口与使用指南.py`（多窗口摘要、优先级按钮、端点清单）
- 修改：`reports/non_technical_user_guide.md`（路径 F 更新）
- 新增：`tests/test_3b46_validation_windows_and_priority.py`（3 项）；修改：`tests/test_3b29_api_discovery_health.py`（端点数 21→22）
- 新增证据：`reports/evidence/phase3B46/`（`real_priorities_cli.md`、`real_db_smoke.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`rehearsal_scripts/`）
- 新增报告：`reports/phase3B46_validation_windows_priority.md`；修改：`CHANGELOG.md`
