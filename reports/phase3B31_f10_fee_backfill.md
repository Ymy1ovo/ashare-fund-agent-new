# 阶段 3B-31 P2 数据治理：年度费率数据补录（F10 第三方 C 级，备份后事务写入）

- 执行日期：2026-12-23（Asia/Shanghai）
- 基线提交：`71d0add62e0f20c26f9c15c3a2214138c8a2a16a`（3B-30 已通过 Muse 独立验收）
- 用户授权：用户明确回复“允许授权，你继续吧”，授权备份后对正式库执行数据补录；本次仅补录年度费率（management/custody/sales_service），不补持有期天数。
- 范围：新增 `app/fund_research_workbench/f10_fee_backfill.py`、CLI `scripts/collect_f10_fee_evidence.py`、`scripts/apply_fee_backfill.py`、专项测试 `tests/test_3b31_f10_fee_backfill.py`；`__init__.py` 导出；备份并事务回填正式库 `fund_fee_rules`；更新 4 个历史数据库指纹测试的基线指纹。未新增表、未改 23:00 前瞻采集任务；三门禁保持 False。
- 结论：**年度费率补录完成（第三方 F10 C 级）：独立备份正式库后，以事务方式向 `fund_fee_rules` 插入 327 条记录（management 113、custody 113、sales_service 101），management/custody 覆盖份额从 12→125/149，sales_service 从 12→113/149；仅 `fund_fee_rules` 变化（90→417 行），其余 58 表行数完全不变；备份完整性、正式库 integrity_check 均为 ok。完整 pytest 5104 passed, 1 warning in 1444.09s（24:04），0 failed、0 skipped、exit 0；三门禁保持 False，前瞻资产未变。**

## 1. 备份与正式库变更

- 独立备份：`data/backups/fund_agent.backup_3b31_20261223_111413.db`
  - 大小 401,489,920 字节，SHA256 `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`（与补录前正式库一致），integrity_check `ok`。
- 正式库补录后：SHA256 `aae913b7862add0a78a98c35d163819106ce9550f81d50aa04776573f499cbbe`、大小 401,793,024 字节、mtime_ns `1797995661556743500`、integrity_check `ok`、59 表。
- 表级差异审计（`reports/evidence/phase3B31/backfill/backup_info.json`）：
  - 仅 `fund_fee_rules` 变化：90 → 417 行（+327）；其余 58 张表行数完全一致。
  - 新增行全部 `evidence_level=C`、`source=fundf10.eastmoney.com`、`source_name=天天基金F10费率页`、`is_annual=1`、`rate_original=rate`，并保留 `source_url/fetched_at/detail`（含第三方免责声明与页面 SHA256）。
  - 费率覆盖：management 125、custody 125、sales_service 113、purchase 20、redemption 34；management+custody 双覆盖 12 → 125/149。
  - 证据等级分布：A- 11、C 406；未把第三方 C 级数据标为官方证据。
- 回填后只读审计：`reports/evidence/phase3B31/formal_audit/formal_data_gap_audit_after_3b31.{md,json}` 显示 management/custody 125/149、sales_service 113/149，持有期结构化缺口仍存在（12 个名称提示份额，未从名称推断天数）。

## 2. 采集与校验流程

- F10 页面：`http://fundf10.eastmoney.com/jjfl_{share_code}.html`（第三方平台，非官方原件）。
- 首次采集 137 个缺失年度费率份额：成功 85 个份额（247 条），52 个失败（多为 502/页面异常）；降速重试 3 轮后最终成功 113 个份额（327 条），剩余 24 个份额页面无年度费率字段（不填 0，保留在证据 errors 中）。
- 证据清单：`reports/evidence/phase3B31/backfill/f10_fee_evidence_2026-12-23.json`（含 `pass1` 首次采集留档、pages 快照 SHA256、errors 列表、validation）。
- dry-run 计划：`reports/evidence/phase3B31/backfill/f10_fee_plan_dryrun.json`（planned_insert=327、skip_existing=0、conflict=0）；正式应用结果：`f10_fee_apply_result.json`。
- 校验复用 3B-30 `validate_backfill_manifest`：严格校验代码/费率/来源/证据等级/重复键/零费率证据；`plan_backfill` 只读预演；`apply_backfill` 先备份并校验备份 SHA/完整性，再事务插入，失败回滚。

## 3. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-31 专项测试 | **3 passed in 14.46s**（exit 0） | `reports/evidence/phase3B31/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11~3B-31 + 既有 API/组合测试） | **497 passed, 1 warning in 70.34s (0:01:10)**（exit 0） | `reports/evidence/phase3B31/related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5104 passed, 1 warning in 1444.09s (0:24:04)**（0 failed, 0 skipped, exit 0） | `reports/evidence/phase3B31/full_pytest.log` |
| 指纹测试复跑 | **4 passed in 33.20s**（exit 0） | `reports/evidence/phase3B31/fingerprint_tests_rerun.log` |

- 首次完整 pytest 中 4 个历史指纹测试（3B-6.1.x）因正式库已授权补录而失败；已核对备份文件指纹仍为旧值 `115ac91eee7c...`，并将 4 处基线断言更新为补录后真实指纹 `e79025ddc49d...`；复跑通过后重跑完整 pytest 全绿（5104 passed）。
- 专项覆盖：F10 页面解析（数值/`---`/异常）、fake transport 采集、校验、dry-run 不写库、备份后事务写入、幂等跳过、冲突拒绝、CLI 失败返回。

## 4. 安全与边界

- 本次是用户明确授权后的正式库写入；写入前后均有独立备份与表级差异审计；仅修改 `fund_fee_rules`，未改其他 58 表。
- 未修改 `data/fund_agent.db` 以外业务代码核心逻辑；未新增表/未执行 schema 迁移；未改 23:00 前瞻采集任务、registry 与 92 个响应文件。
- 前瞻快照前后一致（registry `4f6233e9...`、92 文件、response_set `4919c9ac...`）；三门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 证据等级诚实标注：新增 327 条均为 F10 第三方 C 级，不是官方原件；未回填 24 个无字段份额、未填 0；未处理持有期结构化天数。

## 5. 已知限制与后续

1. 本次补录仅覆盖 F10 页面可解析的年度费率；24 个份额页面无费率字段、purchase/redemption 阶梯未补录，持有期结构化规则仍缺失。
2. F10 数据为第三方 C 级，后续如需升级为官方证据，需逐项回源基金管理人公告/合同/招募书（A-/A 级）。
3. 4 个历史指纹测试已更新为补录后新指纹；回滚时可使用备份 `data/backups/fund_agent.backup_3b31_20261223_111413.db`。
4. 三门禁继续关闭；不因数据覆盖改善而开启。

## 6. 本轮文件清单

- 新增：`app/fund_research_workbench/f10_fee_backfill.py`
- 新增：`scripts/collect_f10_fee_evidence.py`、`scripts/apply_fee_backfill.py`
- 新增：`tests/test_3b31_f10_fee_backfill.py`
- 修改：`app/fund_research_workbench/__init__.py`（导出新 API）
- 修改（指纹基线更新）：`tests/test_3b6_1_0_3_2_snapshot.py`、`tests/test_3b6_1_1_1_raw_csv_scan.py`、`tests/test_3b6_1_1_bond_yield.py`、`tests/test_3b6_1_2_benchmark_audit.py`
- 新增证据：`reports/evidence/phase3B31/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`fingerprint_tests_rerun.log`、`backfill/f10_fee_evidence_2026-12-23.json`、`f10_fee_evidence_2026-12-23_pass1.json`、`f10_fee_plan_dryrun.json`、`f10_fee_apply_result.json`、`backup_info.json`、`formal_audit/formal_data_gap_audit_after_3b31.{md,json}`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B31_f10_fee_backfill.md`；修改：`CHANGELOG.md`
