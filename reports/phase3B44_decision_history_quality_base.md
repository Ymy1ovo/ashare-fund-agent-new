# 阶段 3B-44 第二阶段基础能力补齐：置信度证据分解、同类组可靠性、历史判断快照与后续净值验证骨架

- 执行日期：2026-12-24（Asia/Shanghai）
- 基线提交：`693f5e26d4c820aebfaa2c1274ffb80a89aa4d01`（3B-43 已通过 Muse 独立验收）
- 范围：按用户评估结论（功能建设通过、工程质量通过；正式投资决策能力尚未达到；数据完整性仍需继续建设），补齐第二阶段最基础的 4 类能力，不改变第一阶段既有逻辑、不写正式数据库、不注册定时任务。
- 结论：**第二阶段基础能力已落地并通过测试，但尚不能宣称“正式投资决策能力已达到”**：置信度分解、同类组可靠性分层、历史判断快照留档/读取/对比、后续净值只读验证骨架均已可用；真实库中 2026-12-24 快照之后尚无后续净值，验证结果诚实返回 `insufficient_horizon`；真实 28 个同类组可靠性分布为 `blocked=7 / low=9 / medium=12 / high=0`，高阶可靠性仍需更长样本与更多可验证组分验证。

## 1. 本轮新增能力

### 1.1 置信度证据分解（`confidence_components`）

- `app/fund_research_workbench/decision_brief.py`：单基金研究判断卡 `decision` 新增 `confidence_components`：
  - 总体数据质量等级、序列质量等级、来源质量等级；
  - 核心证据检查明细（非货币：`ret_12m_ok`、`max_drawdown_available`、`annualized_volatility_ok`；货币：`seven_day_annual_ok`、`per_10k_yield_ok`）与 `core_evidence_all_ok`；
  - 高/中优先级风险限制数量；可计算/不可计算/不适用指标数量；
  - 固定 `calibration_rule` 说明（high/medium/low 的置信度口径）。
- 页面 7 研究判断卡与页面 13 速览同步展示置信度证据分解摘要。

### 1.2 同类组划分可靠性分层（`reliability_level` / `reliability_reasons`）

- `app/fund_research_workbench/peer_group_decision.py`：同类组发现列表与整组判断 `group_meta` 新增：
  - `reliability_level`：`blocked`（peer_key 缺失/`unknown` 或 `verifiable_group=False`）、`low`（来源未知、基准置信度 none/low、成员 <2）、`high`（基准置信度 high 且成员 ≥5 且来源为 benchmark/tracking_index/product_type）、其余 `medium`；
  - `reliability_reasons`：逐条列出扣分/阻断原因（如成员数不足 5、分组来源非跟踪指数/基准等）。
- 页面 7 整组摘要、页面 13 同类组下拉与速览展示可靠性等级与原因。

### 1.3 研究判断历史快照留档、读取与变化对比

- 新增 `app/fund_research_workbench/decision_history.py`：
  - `make_snapshot_payload` / `archive_decision_snapshot`：支持 `single` / `batch` / `peer_group` 三种判断快照，写入独立目录（默认 `reports/decision_snapshots`），JSON 只追加、拒绝覆盖；
  - `list_decision_snapshots` / `load_decision_snapshot` / `validate_snapshot_id`：只读扫描/加载，非法文件名/ID/损坏 JSON fail-closed；
  - `compare_decision_snapshots`：逐实体对比判断档位、置信度、风险标记增删、缺失核心指标增删、理由变化，输出 `overall_stability`、`explanation_required`、`posture_changed_count`、`confidence_changed_count`、`evidence_changed_count` 等；同 ID 返回 `invalid_request`，跨类型返回 `not_comparable`。
- 新增 CLI `scripts/archive_decision_snapshot.py`：`--code` / `--codes` / `--peer-key` 三选一归档，支持 `--date`、`--db`、`--out-dir`；失败/重复归档退出 1 不覆盖。
- `app/api/fund_research.py` 新增 3 个只读端点（总数 17 → 20）：
  - `GET /api/fund-research/decision-snapshots`（列表）
  - `GET /api/fund-research/decision-snapshots/compare?left_id=&right_id=`（对比）
  - `GET /api/fund-research/decision-snapshots/{snapshot_id}?include_validation=true`（详情，可选后续净值验证）
- 入口页 13 的 API 清单同步追加 3 个端点与 `include_validation` 说明。

### 1.4 历史判断快照 vs 后续实际净值只读验证骨架

- 新增 `app/fund_research_workbench/decision_validation.py`：`validate_snapshot_against_nav` 只读查询 `fund_nav_daily`（`nav_kind='net_value'`，`nav_date > snapshot_date`），优先 `acc_nav`、回退 `unit_nav`：
  - 每个实体至少 `min_observations=20` 条后续有效净值才返回 `descriptive_available`（首末日期、累计变化、最大回撤，显式 `descriptive_only=True`、`cannot_prove_predictive_value=True`）；
  - 不足时显式返回 `insufficient_horizon` 与观察条数，不推测判断有效性；份额不在库返回 `no_data`。
- 验证输出携带 `research_only=True`、`is_formal_advice=False`、三门禁 `gates`、限制说明；不构成正式投资建议。

## 2. 真实快照与真实库冒烟

- 真实归档快照（只写 `reports/decision_snapshots`，不写库）：
  - 单基金：`decision_snapshot_2026-12-24_single_001ff1da459c`（`001938`，`research_ready`）
  - 同类组：`decision_snapshot_2026-12-24_peer_group_46b0fb3ca4c9`（`active_equity|中证800`，3 只成员，组可靠性 `medium`）
- 真实库冒烟（`reports/evidence/phase3B44/real_db_smoke.log`）：
  - 快照列表 200、`count=2`；详情 200（`phase=3B-44`、`type=single`、`key=001938`）；
  - `include_validation=true` 200：单基金与同类组 3 只成员均返回 `insufficient_horizon`（`observations=0`），顶层 `insufficient_evidence`（快照日 2026-12-24 晚于库内最新净值日，诚实不推测）；
  - 跨类型对比 400、同 ID 对比 400；端点总数 20；同类组 28 组，可靠性分布 `blocked=7 / low=9 / medium=12 / high=0`；
  - `research_only=true`、`is_formal_advice=false`、三门禁 False、`db_unchanged=true`。

## 3. 如何查看/复现

- 归档单只基金：`PYTHONUTF8=1 .venv/Scripts/python.exe scripts/archive_decision_snapshot.py --date 2026-12-24 --code 001938`
- 归档同类组：`PYTHONUTF8=1 .venv/Scripts/python.exe scripts/archive_decision_snapshot.py --date 2026-12-24 --peer-key "active_equity|中证800"`
- 启动 API：`.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000`
  - `GET /api/fund-research/decision-snapshots`
  - `GET /api/fund-research/decision-snapshots/{snapshot_id}?include_validation=true`
  - `GET /api/fund-research/decision-snapshots/compare?left_id=...&right_id=...`
- 页面 7 / 13：查看置信度证据分解、同类组可靠性等级；用户指南 `reports/non_technical_user_guide.md` 已新增“路径 E”。

## 4. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-44 专项 + 判断卡/批量/同类组/入口页/API 关联测试 | **29 passed, 1 warning in 101.17s** | `reports/evidence/phase3B44/green_new_tests.log` |
| 相关回归（43 个测试文件：3B-4.3~3B-44 + 既有 API/组合测试） | **540 passed, 1 warning in 177.71s (0:02:57)** | `reports/evidence/phase3B44/related_history.log` |
| 真实库只读冒烟 | 见第 2 节（`db_unchanged=true`、三门禁 False） | `reports/evidence/phase3B44/real_db_smoke.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5147 passed, 1 warning in 1609.20s (0:26:49)** | `reports/evidence/phase3B44/full_pytest.log` |

## 5. 安全与证据

- 正式库前后只读快照：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `385ce4a15dc8353a9a1d0a237257af43d5014ce0841a2f858be4e67db4066734`、402,255,872 字节、mtime_ns `1798009926208566500`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `05a7251ca7332e2db2e25d86ace1c8a25022f366287b1030b8ab6c84d1a12e04`、102 个响应文件、`response_set_sha256=b0e666a2830f5ae22a8eb81a2866abb6908b236b864a41a757fdd78612388c9b`（前后一致）。
- 三项业务门禁保持 `false`（`source=static_closed`、`gate_version=3B-9.23.v1`）。
- 未执行数据库迁移；未注册或修改定时任务（23:00 前瞻定时任务保持已删除状态）；未新增任何写库端点。
- 所有新增输出均携带 `research_only=True`、`is_formal_advice=False`；扫描无 8 个违禁买卖建议词。

## 6. 尚未完成与后续方向（诚实边界）

- “正式投资决策能力已达到”仍不成立：历史判断快照仅有当前 2026-12-24 的真实样本，后续净值验证需随着新净值落库并按日积累至少 20 条后才能看到描述性结果；长期稳定性（跨多日/多市场阶段）也需持续归档对比。
- 同类组可靠性当前无 `high` 组（真实库 28 组中 medium 12、low 9、blocked 7），需要更多基准信息完整且成员 ≥5 的可验证组分；本次仅把规则和分层显式化，不通过修改数据抬升等级。
- 数据完整性缺口（基金基准映射、费率阶梯、现金分红/复权、分钟/交易日历等）仍按既有阶段显式保留，不伪造、不填 0。
- 后续可扩展：将历史快照归档接入页面按钮/定时手动脚本、按时间窗口批量生成稳定性统计、把后续净值验证扩展为多窗口对照（仍保持描述性与研究沙盒边界）。

## 7. 本轮文件清单

- 修改：`app/fund_research_workbench/decision_brief.py`（置信度证据分解）
- 修改：`app/fund_research_workbench/peer_group_decision.py`（同类组可靠性分层）
- 新增：`app/fund_research_workbench/decision_history.py`（历史快照归档/读取/对比）
- 新增：`app/fund_research_workbench/decision_validation.py`（后续净值只读验证骨架）
- 修改：`app/fund_research_workbench/__init__.py`（导出）
- 修改：`app/api/fund_research.py`（3 个只读端点，总数 20）
- 修改：`dashboard/pages/7_基金筛选与对比.py`、`dashboard/pages/13_研究入口与使用指南.py`
- 新增：`scripts/archive_decision_snapshot.py`
- 修改：`reports/non_technical_user_guide.md`
- 新增：`tests/test_3b44_decision_history_and_quality.py`（4 项）；修改：`tests/test_3b29_api_discovery_health.py`（端点数 17→20）
- 新增真实快照：`reports/decision_snapshots/decision_snapshot_2026-12-24_single_001ff1da459c.json`、`reports/decision_snapshots/decision_snapshot_2026-12-24_peer_group_46b0fb3ca4c9.json`
- 新增证据：`reports/evidence/phase3B44/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`real_db_smoke.log`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B44_decision_history_quality_base.md`；修改：`CHANGELOG.md`
