# 阶段 3B-45 历史研究判断快照产品化：稳定性汇总、手动批量归档与页面只读入口

- 执行日期：2026-12-24（Asia/Shanghai）
- 基线提交：`bc3b73c9ef694e33079694e9b60edfd742d47f17`（3B-44 已通过 Muse 独立验收）
- 范围：把 3B-44 的历史判断快照基础能力接入页面 13 只读入口，新增手动批量归档 CLI 与按类型/key 的稳定性汇总模块/API；不写正式数据库、不恢复 23:00 定时任务、不修改 `app/quant`/`app/data`。
- 结论：**历史判断快照已形成“手动归档 → 只读列表/详情/对比 → 稳定性汇总”的日常可用闭环**；真实库现有 3 份 2026-12-24 快照（000509、001938、`active_equity|中证800`），因只有单日样本，3 个判断序列的稳定性结果均诚实返回 `insufficient_history`；跨日样本必须按日向前积累，不能事后补造历史判断（避免前视偏差）。“正式投资决策能力已达到”仍不成立。

## 1. 本轮新增能力

### 1.1 稳定性汇总（`decision_stability.py` + API）

- 新增 `app/fund_research_workbench/decision_stability.py`：`summarize_decision_stability` 只读扫描快照目录，按 `(snapshot_type, snapshot_key)` 分组并按日期顺序对比相邻快照：
  - 每个序列输出 `point_count`、首末日期、`transition_count`、`posture_changed_count`、`confidence_changed_count`、`evidence_changed_count`、`explanation_required_count`、`unexplained_change_count`、`needs_attention` 与 `status`；
  - `status` 语义：`insufficient_history`（同一对象 <2 个快照日）、`changed_unexplained`（存在档位/置信度变化但无风险标记/缺失指标变化）、`changed_explained`（有变化且有证据变化）、`stable`（无档位/置信度/证据变化）；
  - 顶层 `summary` 汇总序列数、快照数、异常快照数、稳定/变化/历史不足序列数、变化次数与待解释变化数；损坏 JSON 计入 `invalid_snapshot_count`，非法文件名仍按 fail-closed 整单报错；
  - 输出带 `research_only=True`、`is_formal_advice=False`、三门禁 `gates`、`ranking_generated=False` 与限制说明。
- `app/api/fund_research.py` 新增只读端点 `GET /api/fund-research/decision-snapshots/stability`（端点总数 20 → 21），缺目录返回空汇总、非法文件名/读取异常 503、成功才合并 `_flags()`；入口页清单同步。

### 1.2 手动批量归档 CLI（`scripts/archive_daily_decision_snapshots.py`）

- 支持 `--code`（可重复）、`--codes`（可重复，逗号/空格分隔批量判断）、`--peer-key`（可重复）、`--peer-groups`（归档所有可整组判断的同类组）、`--date`、`--db`、`--out-dir`。
- 单次目标自动去重；已存在快照记 `skipped-exists` 并继续（幂等重复运行返回 0，不覆盖），生成失败/异常记 `errors` 并返回 1；最后输出 `summary: archived=... skipped=... errors=...`。
- 仅手动运行，不注册定时任务、不写数据库；单条归档仍可继续使用 3B-44 的 `scripts/archive_decision_snapshot.py`（重复返回 1）。

### 1.3 页面 13 只读快照区与用户指南

- 页面 13 新增“历史研究判断快照（只读）”区：勾选“显示历史判断快照列表（只读）”后：
  - 展示快照总数/有效/异常数、稳定性汇总指标（判断序列、稳定序列、历史不足、待解释变化）与逐序列状态；
  - 可选择一份快照查看详情，可选 `include_validation` 只读查看快照日后实际净值观察；
  - 有 ≥2 份有效快照时，可选择左右快照只读对比档位/置信度/风险标记/缺失指标变化；不可对比时显示原因；
  - 新增纯助手 `default_snapshot_dir()` 与 `snapshot_entry_label()`，便于测试与复用。
- API 清单追加 `/stability`（21 个端点）；页面页脚更新为阶段 3B-45；用户指南路径 E 增补批量归档、`/stability` 与页面 13 入口说明。

## 2. 真实批量归档与真实库冒烟

- 真实手动批量归档命令：
  `PYTHONUTF8=1 .venv/Scripts/python.exe scripts/archive_daily_decision_snapshots.py --date 2026-12-24 --code 001938 --code 000509 --peer-key "active_equity|中证800"`
  结果：`archived=1 skipped=2 errors=0`（exit 0）；新归档 `decision_snapshot_2026-12-24_single_8e4511af8e55`（000509），已存在的 001938 与 `active_equity|中证800` 跳过不覆盖；`reports/decision_snapshots` 共 3 份 JSON。
- 真实库冒烟（`reports/evidence/phase3B45/real_db_smoke.log`）：
  - 快照列表 200、`count=3`（keys：000509 / 001938 / active_equity|中证800）；
  - 稳定性汇总 200、`phase=3B-45`、`directory_exists=true`、`series_count=3`、`snapshot_count=3`、`insufficient_history_series_count=3`、`unexplained_change_count=0`，3 个序列均 `point_count=1 / status=insufficient_history`；
  - 000509 详情 200（`phase=3B-44`、`type=single`、`posture=research_ready`），`include_validation=true` 返回 `insufficient_evidence` / `insufficient_horizon`（无快照后净值观察）；
  - 同类型不同 key 对比（001938 vs 000509）200，`overall_stability=changed`、`added=1 / removed=1`（不同判断对象，说明不代表同一对象稳定性）；
  - 端点总数 21；`research_only=true`、`is_formal_advice=false`、三门禁 False、`db_unchanged=true`。

## 3. 如何查看/复现

- 手动批量归档：`PYTHONUTF8=1 .venv/Scripts/python.exe scripts/archive_daily_decision_snapshots.py --date 2026-12-24 --code 001938 --code 000509 --peer-groups`
- 启动 API：`.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000`
  - `GET /api/fund-research/decision-snapshots`
  - `GET /api/fund-research/decision-snapshots/stability`
  - `GET /api/fund-research/decision-snapshots/{snapshot_id}?include_validation=true`
  - `GET /api/fund-research/decision-snapshots/compare?left_id=...&right_id=...`
- 页面 13：勾选“显示历史判断快照列表（只读）”，查看稳定性汇总、单份详情（可勾选后续净值观察）与两份对比。

## 4. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-45 专项 + 3B-44/入口页/判断卡/同类组/API 关联测试 | **21 passed, 1 warning in 77.07s (0:01:17)** | `reports/evidence/phase3B45/green_new_tests.log` |
| 相关回归（44 个测试文件：3B-4.3~3B-45 + 既有 API/组合测试） | **543 passed, 1 warning in 178.44s (0:02:58)** | `reports/evidence/phase3B45/related_history.log` |
| 真实库只读冒烟 | 见第 2 节（`db_unchanged=true`、三门禁 False） | `reports/evidence/phase3B45/real_db_smoke.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5150 passed, 1 warning in 1853.08s (0:30:53)** | `reports/evidence/phase3B45/full_pytest.log` |

## 5. 安全与证据

- 正式库前后只读快照：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `385ce4a15dc8353a9a1d0a237257af43d5014ce0841a2f858be4e67db4066734`、402,255,872 字节、mtime_ns `1798009926208566500`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `05a7251ca7332e2db2e25d86ace1c8a25022f366287b1030b8ab6c84d1a12e04`、102 个响应文件、`response_set_sha256=b0e666a2830f5ae22a8eb81a2866abb6908b236b864a41a757fdd78612388c9b`（前后一致）。
- 三项业务门禁保持 `false`（`source=static_closed`、`gate_version=3B-9.23.v1`）。
- 未执行数据库迁移；未注册或修改定时任务（23:00 前瞻定时任务保持已删除状态）；未新增任何写库端点；新增快照写入独立 `reports/decision_snapshots`。
- 所有新增输出均携带 `research_only=True`、`is_formal_advice=False`；扫描无 8 个违禁买卖建议词。

## 6. 尚未完成与后续方向（诚实边界）

- 真实库目前仅有 2026-12-24 单日快照，稳定性全部为 `insufficient_history`；真实稳定性变化需要后续每日手动归档积累，不能事后补造历史判断。
- 真实库尚无 2026-12-24 之后的新净值，后续净值验证仍为 `insufficient_horizon`；待净值入库 ≥20 条后再观察描述性变化。
- 同类组可靠性仍无 `high` 组（28 组中 blocked 7/low 9/medium 12/high 0）；数据完整性缺口仍显式保留，不伪造、不填 0。
- 后续可扩展：多窗口后续验证对照（如 20/60/120 条观察）、稳定性窗口筛选、页面快照导出/筛选；仍保持描述性与研究沙盒边界，三门禁保持关闭。

## 7. 本轮文件清单

- 新增：`app/fund_research_workbench/decision_stability.py`（稳定性汇总）
- 修改：`app/fund_research_workbench/__init__.py`（导出）
- 修改：`app/api/fund_research.py`（`/decision-snapshots/stability`，端点 20→21）
- 新增：`scripts/archive_daily_decision_snapshots.py`（手动批量归档 CLI）
- 修改：`dashboard/pages/13_研究入口与使用指南.py`（只读快照区、稳定性、详情/对比、端点清单）
- 修改：`reports/non_technical_user_guide.md`（路径 E 更新）
- 新增：`tests/test_3b45_decision_snapshot_product.py`（3 项）；修改：`tests/test_3b29_api_discovery_health.py`（端点数 20→21）
- 新增真实快照：`reports/decision_snapshots/decision_snapshot_2026-12-24_single_8e4511af8e55.json`（000509）
- 新增证据：`reports/evidence/phase3B45/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`real_db_smoke.log`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B45_decision_snapshot_product.md`；修改：`CHANGELOG.md`
