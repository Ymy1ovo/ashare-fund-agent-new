# 阶段 3B-33 P2 数据治理：终止份额年度费率补录（F10 jbgk 回退，备份后事务写入）

- 执行日期：2026-12-23（Asia/Shanghai）
- 基线提交：`0568b1afa02ddecd8fa9202cbffd781ff27f30c8`（3B-32 已通过 Muse 独立验收）
- 用户授权：延续 3B-31 的正式库补录授权，继续完成年度费率补录收尾。
- 范围：`app/fund_research_workbench/f10_fee_backfill.py` 增加 F10 `jbgk` 基本概况页回退（`jjfl` 费率页无年度费率字段时回退）；新增专项测试 `tests/test_3b33_terminated_f10_fallback.py`；备份并事务补录剩余 24 个终止份额年度费率；更新 4 个历史指纹测试基线。未改 23:00 前瞻任务；三门禁保持 False。
- 结论：**年度费率补录收尾完成：24 个终止份额通过 F10 `jbgk` 回退解析并补录 61 条（management 24、custody 24、sales_service 13），management/custody 覆盖达到 149/149（100%），sales_service 126/149；仅 `fund_fee_rules` 变化（417→478 行），其余 58 表行数不变；备份与正式库 integrity 均 ok。完整 pytest 5109 passed, 1 warning in 1472.46s（24:32），0 failed、0 skipped、exit 0；三门禁保持 False，前瞻资产未变。**

## 1. 备份与正式库变更

- 独立备份：`data/backups/fund_agent.backup_3b33_20261223_134945.db`
  - 大小 401,793,024 字节，SHA256 `aae913b7862add0a78a98c35d163819106ce9550f81d50aa04776573f499cbbe`（与 3B-31 补录后库一致），integrity_check `ok`。
- 正式库补录后：SHA256 `9e9069c42619de72cbf8f994084f2a78ef8aec443394cd79891f453abfc264e2`、大小 401,858,560 字节、mtime_ns `1798004993310895300`、integrity_check `ok`、59 表。
- 表级差异审计（`reports/evidence/phase3B33/backfill/backup_info.json`）：
  - 仅 `fund_fee_rules` 变化：417 → 478 行（+61）；其余 58 表行数完全一致。
  - 新增 61 条均为 F10 第三方 C 级：management 24、custody 24、sales_service 13；`rate=0` 项带显式 `zero_fee_evidence`。
  - 覆盖：management 149、custody 149、sales_service 126、purchase 20、redemption 34；management+custody 双覆盖 **149/149**。
- 补录后只读审计：`reports/evidence/phase3B33/formal_audit/formal_data_gap_audit_after_3b33.{md,json}`：
  - 生命周期分层：terminated 63（管理+托管 63/63、销售 44/63）；unknown 86（管理+托管 86/86、销售 82/86）。
  - `management_custody_fee_coverage` 缺口已消失；剩余缺口：`holding_period_structured_data`（warning，12 个名称提示）、`portfolio_holdings_empty`（info）、`annual_fee_share_class_columns`（info）。

## 2. 代码与流程

- `f10_fee_backfill.py`：`fetch_f10_page` 支持 `page=jjfl|jbgk`；`collect_f10_fee_evidence` 在 `jjfl` 无年度费率字段或请求失败时回退 `jbgk` 基本概况页，记录实际 `source_url`、`page_type`、`page_sha256`；两页均无数据时记录 error，不填 0。
- 采集：`reports/evidence/phase3B33/backfill/f10_fee_evidence_terminated_2026-12-23.json`（36 个仍缺年度费率字段的份额，85 条 items，0 errors，validation valid）。
- dry-run：`planned_insert=61、skip_existing=24、conflict=0`；`--apply` 先备份并校验，再事务插入；结果：`f10_fee_apply_result.json`。
- 证据等级仍如实标为 C（第三方平台，非官方原件）。

## 3. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-33 专项 + 3B-31 回归 | **5 passed in 14.05s**（exit 0） | `reports/evidence/phase3B33/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11~3B-33 + 既有 API/组合测试） | **502 passed, 1 warning in 72.87s (0:01:12)**（exit 0） | `reports/evidence/phase3B33/related_history.log` |
| 指纹测试复跑 | **4 passed in 33.74s**（exit 0） | `reports/evidence/phase3B33/fingerprint_tests_rerun.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5109 passed, 1 warning in 1472.46s (0:24:32)**（0 failed, 0 skipped, exit 0） | `reports/evidence/phase3B33/full_pytest.log` |

- 4 个历史指纹测试由 3B-31 后指纹 `e79025dd...` 更新为本次补录后真实指纹 `1813fe15484f3787fce7cf2d927b2eac6e337e2f24201ba8b36b60a5dae5372f`；备份文件复算仍为旧指纹 `e79025dd...`。

## 4. 安全与边界

- 正式库写入为用户授权范围内；备份存在且 SHA 与写入前一致；写入前后表级差异仅 `fund_fee_rules`；事务写入失败会回滚。
- 未改 23:00 前瞻任务、registry 与 92 个响应文件；前瞻快照前后一致；三门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未新增表/未执行 schema 迁移；未填 0（F10 `---` 跳过）。

## 5. 已知限制与后续

1. 年度费率 management/custody 已覆盖 149/149；sales_service 126/149（23 个份额 F10 显示 `---`，未填 0）。
2. purchase/redemption 阶梯覆盖仍为 8/11 份额，尚未补录。
3. 持有期结构化规则（12 个名称提示份额，其中 11 个终止、1 个非终止）仍缺；禁止从名称推断天数，需官方合同/招募书证据。
4. F10 数据为第三方 C 级，后续官方升级需回源基金管理人公告/合同/招募书。

## 6. 本轮文件清单

- 修改：`app/fund_research_workbench/f10_fee_backfill.py`
- 新增：`tests/test_3b33_terminated_f10_fallback.py`
- 修改（指纹基线更新）：4 个 `tests/test_3b6_1_*` 测试
- 新增证据：`reports/evidence/phase3B33/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`fingerprint_tests_rerun.log`、`full_pytest.log`、`backfill/f10_fee_evidence_terminated_2026-12-23.json`、`f10_fee_plan_dryrun.json`、`f10_fee_apply_result.json`、`backup_info.json`、`formal_audit/formal_data_gap_audit_after_3b33.{md,json}`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B33_terminated_f10_fallback.md`；修改：`CHANGELOG.md`
