# 阶段 3B-34 P2 数据治理：年度费率冗余列回填（fund_share_classes）

- 执行日期：2026-12-23（Asia/Shanghai）
- 基线提交：`da9ff5082610aab039d429a4ada686ab9ce547b5`（3B-33 已通过 Muse 独立验收）
- 用户授权：延续正式库补录授权，完成年度费率冗余列回填。
- 范围：`f10_fee_backfill.py` 新增 `plan_annual_fee_columns` / `apply_annual_fee_columns`；新增 CLI `scripts/backfill_annual_fee_columns.py`、专项测试 `tests/test_3b34_annual_fee_columns.py`；`__init__.py` 导出；备份并事务回填正式库 `fund_share_classes.management_fee/custody_fee/sales_service_fee`；更新 4 个历史指纹测试基线。未改 23:00 前瞻任务；三门禁保持 False。
- 结论：**年度费率冗余列回填完成：从 `fund_fee_rules` 回填 149 份额共 423 个字段（management_fee 149、custody_fee 149、sales_service_fee 125；NULL 费率保持 NULL 不填 0）；独立备份后事务更新 149 行，仅 `fund_share_classes` 内容变化，其余 58 表不变；审计中 `annual_fee_share_class_columns` 缺口消失。完整 pytest 5114 passed, 1 warning in 1473.30s（24:33），0 failed、0 skipped、exit 0；三门禁保持 False，前瞻资产未变。**

## 1. 备份与正式库变更

- 独立备份：`data/backups/fund_agent.backup_3b34_20261223_142526.db`
  - 大小 401,858,560 字节，SHA256 `9e9069c42619de72cbf8f994084f2a78ef8aec443394cd79891f453abfc264e2`（与 3B-33 补录后库一致），integrity_check `ok`。
- 正式库回填后：SHA256 `1b143e088575f189985996baaf4e3e00a20fd9118e00b68b9a7ca710cd2e7391`、大小 401,862,656 字节、mtime_ns `1798007133864043700`、integrity_check `ok`、59 表。
- 内容差异审计（`reports/evidence/phase3B34/backfill/backup_info.json`）：
  - 仅 `fund_share_classes` 表内容指纹变化（149 行）；其余 58 表内容指纹完全一致。
  - `fund_share_classes` 非空计数：management_fee 149、custody_fee 149、sales_service_fee 125（share_class_id=20 原 rate NULL 保持 NULL，不填 0）。
  - 回填来源为 `fund_fee_rules`（A- 11 条、C 级其余；无重复冲突费率）。
- 回填后审计：`reports/evidence/phase3B34/formal_audit/formal_data_gap_audit_after_3b34.{md,json}`：
  - 年度费率 management+custody 149/149、sales_service 126/149；
  - `annual_fee_share_class_columns` 缺口已消失；
  - 剩余缺口：`holding_period_structured_data`（warning，12 个名称提示）、`portfolio_holdings_empty`（info，用户数据）。

## 2. 代码与流程

- `plan_annual_fee_columns(db_path)`：只读检查 `fund_fee_rules` 年度费率，同一份额/类型出现多个不同费率时 fail-closed；NULL 费率跳过（保持 NULL）；生成待更新字段列表。
- `apply_annual_fee_columns(..., apply=False)`：默认 dry-run 不写库；`apply=True` 先独立备份并校验 SHA/integrity，再单事务 UPDATE `fund_share_classes` 三列，异常回滚；无更新时幂等返回且不再备份。
- CLI `scripts/backfill_annual_fee_columns.py`：`--db/--backup-dir/--backup-prefix/--out/--apply`；默认 dry-run。
- 首次 dry-run 发现 `fund_fee_rules` 中存在 rate NULL（110022 sales_service），已按“NULL 保持 NULL、不填 0”处理并补充测试。

## 3. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-34 专项测试 | **5 passed in 13.73s**（exit 0） | `reports/evidence/phase3B34/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11~3B-34 + 既有 API/组合测试） | **507 passed, 1 warning in 71.35s (0:01:11)**（exit 0） | `reports/evidence/phase3B34/related_history.log` |
| 指纹测试复跑 | **4 passed in 32.12s**（exit 0） | `reports/evidence/phase3B34/fingerprint_tests_rerun.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5114 passed, 1 warning in 1473.30s (0:24:33)**（0 failed, 0 skipped, exit 0） | `reports/evidence/phase3B34/full_pytest.log` |

- 4 个历史指纹测试由 3B-33 后指纹 `1813fe15...` 更新为本次回填后真实指纹 `7bc872655922ecaae2a5a1ce99867eddb582e8853a65a827924766148c38f0fd`；备份文件复算仍为旧指纹 `1813fe15...`。

## 4. 安全与边界

- 正式库写入为用户授权范围内；备份 SHA 与写入前一致；仅 `fund_share_classes` 内容变化；事务失败回滚。
- 未改 23:00 前瞻任务、registry 与 92 个响应文件；前瞻快照前后一致；三门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未新增表/未执行 schema 迁移；NULL 费率未填 0。

## 5. 已知限制与后续

1. 年度费率主表与冗余列已补齐（management/custody 149/149，sales_service 126/149，sales 缺失保持 NULL）。
2. purchase/redemption 费率阶梯覆盖仍为 8/11 份额，尚未补录。
3. 持有期结构化规则（12 个名称提示份额）仍缺；禁止从名称推断天数，需官方合同/招募书证据。
4. 组合持仓表 0 行为用户数据缺口，不伪造。

## 6. 本轮文件清单

- 修改：`app/fund_research_workbench/f10_fee_backfill.py`、`app/fund_research_workbench/__init__.py`
- 新增：`scripts/backfill_annual_fee_columns.py`、`tests/test_3b34_annual_fee_columns.py`
- 修改（指纹基线更新）：4 个 `tests/test_3b6_1_*` 测试
- 新增证据：`reports/evidence/phase3B34/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`fingerprint_tests_rerun.log`、`full_pytest.log`、`backfill/plan_dryrun.json`、`backfill/apply_result.json`、`backfill/backup_info.json`、`formal_audit/formal_data_gap_audit_after_3b34.{md,json}`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B34_annual_fee_columns.md`；修改：`CHANGELOG.md`
