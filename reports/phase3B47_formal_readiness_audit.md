# 阶段 3B-47 正式决策就绪度只读审计与门禁前检查

- 执行日期：2026-12-25（Asia/Shanghai）
- 基线提交：`e1414d4d23c2c0df53b46cc5b95ce74a3651c2b7`（维护：registry 存储瘦身；其上为 3B-46 `2d06a67`）
- 范围：新增正式决策就绪度只读审计模块、只读 API、CLI 与页面 13 入口；把门禁状态、数据新鲜度、多窗口验证样本、跨日快照稳定性、同类组 high 可靠性、数据完整性 P1 与数据质量非 ok 记录收敛为 7 项可复算检查；**不修改 `app/gates.py` 静态门禁、不写正式库、不自动补数、不注册定时任务**。
- 结论：**当前正式决策就绪状态为 `blocked`，7/7 项均未通过**；本阶段不宣称“可正式投资”。本阶段的价值是把距离正式投资还差什么变成机器可复算的阻塞清单，后续可按清单逐项推进与复检。

## 1. 本轮新增能力

### 1.1 正式决策就绪度审计（`formal_readiness.py`）

- 新增 `build_formal_readiness(db_path, history_dir, as_of_date=None)`：
  - 复用 3B-46 `build_data_completeness_priorities`（数据覆盖/净值新鲜度/同类组可靠性/快照稳定性/P1 清单）、3B-45 `summarize_decision_stability`、3B-46 `validate_snapshot_multi_window` 与 `app/gates.py` 唯一门禁入口；
  - 7 项阻塞检查（全部 `blocking=True`，任一不满足即 `status=blocked`、`ready_for_formal_investment=False`）：
    1. `gates_open`：三项业务门禁全部 true（当前 `static_closed` 全 false）；
    2. `nav_freshness`：`as_of_date` 与最新净值日滞后 ≤ 5 天；
    3. `validation_samples`：至少 1 个判断序列最新快照在 20/60/120 窗口中至少有 1 个 `descriptive_available`；
    4. `stability_samples`：至少 1 个序列 ≥2 个快照日且状态为 `stable`/`changed_explained`；
    5. `peer_reliability`：至少 1 个 `high` 可靠性同类组；
    6. `data_completeness_p1`：数据完整性优先级 P1 项 = 0；
    7. `data_quality_non_ok`：`fund_data_quality` 非 ok 记录 = 0。
  - 任一项不满足均进入 `blocking_reasons`；单序列多窗口验证异常会显式记录 `error` 并判该项未通过（fail-closed）；
  - 输出带 `research_only=True`、`is_formal_advice=False`、当前门禁 `gates`、`policy_version=3B-47.v1` 与限制说明；本模块不触碰 `app/gates.py` 静态策略。
- 新增 `render_formal_readiness_markdown`（只读 Markdown 渲染，研究标识 fail-closed）。

### 1.2 API / CLI / 页面 13 / 用户指南

- `app/api/fund_research.py` 新增只读端点 `GET /api/fund-research/formal-readiness`（端点总数 22 → 23）；缺库/异常 503，成功合并 `_flags()`。
- 新增 CLI `scripts/audit_formal_readiness.py`：`--db`、`--snapshot-dir`、`--as-of`、`--format markdown|json`、`--out-dir`（写入 `formal_readiness.md/.json`，拒绝覆盖）。
- 页面 13 新增“正式决策就绪度（只读）”按钮区，展示状态、阻塞项数量与 7 项检查结果；API 清单同步 23 个端点；页脚更新为阶段 3B-47；用户指南新增路径 G。
- 测试：新增 `tests/test_3b47_formal_readiness.py`（3 项：真实规则 blocked、注入门禁/样本 ready 路径与异常 fail-closed、API/CLI/页面与只读）；更新 `tests/test_3b29_api_discovery_health.py`（端点数 23）与 `tests/test_3b46_validation_windows_and_priority.py`（端点数/页面阶段断言，保持历史测试与当前一致）。

## 2. 真实就绪度审计结果（as_of 2026-12-25）

- 真实 CLI 输出（`reports/evidence/phase3B47/real_readiness_cli.md`）：阶段 3B-47 / 策略 3B-47.v1，**状态 `blocked`，7/7 项未通过**：
  | 检查 | 结果 | 当前值 |
  | --- | --- | --- |
  | `gates_open` | 未通过 | 三门禁全部 False（`source=static_closed`） |
  | `nav_freshness` | 未通过 | 最新净值 2026-11-23，滞后 32 天（阈值 ≤5 天） |
  | `validation_samples` | 未通过 | 已验证序列 0/3，可用窗口对 0 |
  | `stability_samples` | 未通过 | 可用稳定序列 0/3（3 个序列均 `insufficient_history`） |
  | `peer_reliability` | 未通过 | high 可靠性同类组 0/28（blocked 7 / low 9 / medium 12 / high 0） |
  | `data_completeness_p1` | 未通过 | P1 项 4 个：申赎费率缺口、持有期结构化缺失、净值滞后、同类组 blocked/low |
  | `data_quality_non_ok` | 未通过 | 非 ok 记录 29 条 |
- 真实库冒烟（`reports/evidence/phase3B47/real_db_smoke.log`）：端点 23；`GET /api/fund-research/formal-readiness` 200；`phase=3B-47`、`status=blocked`、`ready_for_formal_investment=false`、`check_count=7`、`blocking_reason_count=7`；`research_only=true`、`is_formal_advice=false`、三门禁 False、`db_unchanged=true`。

## 3. 如何查看/复现

- CLI：`PYTHONUTF8=1 .venv\Scripts\python.exe scripts/audit_formal_readiness.py --as-of 2026-12-25 --format markdown`（可加 `--out-dir` 导出）
- API：`GET /api/fund-research/formal-readiness`
- 页面 13：点击“读取正式决策就绪度”查看 7 项检查与阻塞原因
- 用户指南路径 G 已更新。

## 4. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-47 专项 + 3B-44~46/入口页/判断卡/同类组/API 关联测试 | **27 passed, 1 warning in 91.54s (0:01:31)** | `reports/evidence/phase3B47/green_new_tests.log` |
| 相关回归（46 个测试文件：3B-4.3~3B-47 + 既有 API/组合测试） | **549 passed, 1 warning in 195.58s (0:03:15)** | `reports/evidence/phase3B47/related_history.log` |
| 真实库只读冒烟 | 见第 2 节（`db_unchanged=true`、三门禁 False） | `reports/evidence/phase3B47/real_db_smoke.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5159 passed, 1 warning in 1474.30s (0:24:34)** | `reports/evidence/phase3B47/full_pytest.log` |

## 5. 安全与证据

- 正式库前后只读快照：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `385ce4a15dc8353a9a1d0a237257af43d5014ce0841a2f858be4e67db4066734`、402,255,872 字节、mtime_ns `1798009926208566500`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `8f655eed8755d76648eb65778b395a27d0f08a8891f841251fe7b92f7c478f52`、112 个响应文件、`response_set_sha256=b5417655c096779e221344feab8fca2034bc9701ce6e26709df5d4f476ff4240`（前后一致）。
- 三项业务门禁保持 `false`（`source=static_closed`、`gate_version=3B-9.23.v1`）；本阶段未修改 `app/gates.py`。
- 未执行数据库迁移；未注册或修改定时任务（23:00 前瞻定时任务保持已删除状态）；未新增任何写库端点；就绪度审计只读。
- 所有新增输出均携带 `research_only=True`、`is_formal_advice=False`；扫描无 8 个违禁买卖建议词。

## 6. 距离“可正式投资”还差什么（诚实边界）

本阶段不改变“正式投资决策能力尚未达到”的结论。按就绪度清单，仍需按顺序解决：
1. **数据新鲜度**：正式库净值停在 2026-11-23（滞后 32 天）；需要你明确授权后走受控增量刷新（备份 + 单基金事务 + 历史值保护），本轮未写正式库。
2. **数据完整性 P1**：补齐申赎费率（69/149 双覆盖，缺 80 份额）、销售服务费（缺 23 份额）、持有期结构化规则（12 个名称提示份额）、基金基准映射/同类组可靠性；数据质量 29 条非 ok 需逐条核查；禁止伪造或填 0。
3. **验证样本与稳定性**：多窗口验证需要新净值入库后至少积累 20 条观察；快照稳定性需要按日手动归档跨日样本（当前 3 份均为 2026-12-24 单日）；不能事后补造历史判断。
4. **同类组 high 可靠性**：当前 0/28，需补基准/成员证据后重新审计，不通过改数据抬等级。
5. **门禁放行**：上述条件满足并通过人工复核后，仍需单独评审并明确修改 `app/gates.py` 静态策略；本阶段未打开任何门禁。

## 7. 本轮文件清单

- 新增：`app/fund_research_workbench/formal_readiness.py`（正式决策就绪度只读审计）
- 修改：`app/fund_research_workbench/__init__.py`（导出）
- 修改：`app/api/fund_research.py`（`/formal-readiness`，端点 22→23）
- 新增：`scripts/audit_formal_readiness.py`（只读就绪度 CLI）
- 修改：`dashboard/pages/13_研究入口与使用指南.py`（就绪度按钮、端点清单、阶段）
- 修改：`reports/non_technical_user_guide.md`（路径 G）
- 新增：`tests/test_3b47_formal_readiness.py`（3 项）；修改：`tests/test_3b29_api_discovery_health.py`（端点数 23）、`tests/test_3b46_validation_windows_and_priority.py`（端点数/页面阶段）
- 新增证据：`reports/evidence/phase3B47/`（`real_readiness_cli.md`、`real_db_smoke.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`rehearsal_scripts/`）
- 新增报告：`reports/phase3B47_formal_readiness_audit.md`；修改：`CHANGELOG.md`
