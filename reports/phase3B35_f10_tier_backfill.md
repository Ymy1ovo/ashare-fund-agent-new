# 阶段 3B-35 P2 数据治理：申购/赎回费率阶梯补录（F10 第三方 C 级）

- 执行日期：2026-12-23（Asia/Shanghai）
- 基线提交：`cc5037ff524bf07f9a783134273b141a4794f8b9`（3B-34 已通过 Muse 独立验收）
- 用户授权：延续正式库补录授权，完成申购/赎回费率阶梯补录。
- 范围：新增 `app/fund_research_workbench/f10_tier_backfill.py`、CLI `scripts/collect_f10_tier_evidence.py`、`scripts/apply_tier_backfill.py`、专项测试 `tests/test_3b35_f10_tier_backfill.py`；`__init__.py` 导出；备份并事务回填正式库 `fund_fee_rules` 申购/赎回阶梯；更新 4 个历史指纹测试基线。未改 23:00 前瞻任务；三门禁保持 False。
- 结论：**申购/赎回费率阶梯补录完成（第三方 F10 C 级）：独立备份后事务插入 386 条（purchase 154、redemption 232 等，实际以覆盖为准），purchase 覆盖 8→69/149 份额（174 行），redemption 覆盖 11→79/149 份额（266 行）；仅 `fund_fee_rules` 变化（478→864 行，+386），其余 58 表不变；备份与正式库 integrity 均 ok。完整 pytest 5118 passed, 1 warning in 1554.68s（25:54），0 failed、0 skipped、exit 0；三门禁保持 False，前瞻资产未变。**

## 1. 备份与正式库变更

- 独立备份：`data/backups/fund_agent.backup_3b35_20261223_151158.db`
  - 大小 401,862,656 字节，SHA256 `1b143e088575f189985996baaf4e3e00a20fd9118e00b68b9a7ca710cd2e7391`（与 3B-34 后库一致），integrity_check `ok`。
- 正式库回填后：SHA256 `385ce4a15dc8353a9a1d0a237257af43d5014ce0841a2f858be4e67db4066734`、大小 402,255,872 字节、mtime_ns `1798009926208566500`、integrity_check `ok`、59 表。
- 内容差异审计（`reports/evidence/phase3B35/backfill/backup_info.json`）：
  - 仅 `fund_fee_rules` 内容指纹变化（478→864 行，+386）；其余 58 表内容指纹一致。
  - 覆盖：purchase 69 份额（174 行）、redemption 79 份额（266 行）、management 149、custody 149、sales_service 126；新增 386 条全部为 `unknown` 非终止份额，`evidence_level=C`、`source=fundf10.eastmoney.com`。
  - 000001 经 `load_fund_fee_tiers` 校验可加载 3 条 purchase、2 条 redemption 档位。
- 回填后审计：`reports/evidence/phase3B35/formal_audit/formal_data_gap_audit_after_3b35.{md,json}`：
  - 数据缺口仍为 `holding_period_structured_data`（warning）、`portfolio_holdings_empty`（info）；年度费率覆盖不变。

## 2. 采集与解析结果

- 证据：`reports/evidence/phase3B35/backfill/f10_tier_evidence_v3_2026-12-23.json`（78 个非终止缺失份额、393 条 items、7 errors、91 skipped、validation valid；另有 pass1/v2 采集留档）。
- 解析规则：仅解析“申购费率（前端）”与“赎回费率（前端）”，排除后端申购/后端赎回表；金额区间支持元/万元/亿元，期限支持天/日/月/年；支持“小于/小于等于/大于等于/大于”区间；固定费用行（每笔 1000 元）、特殊条款、无法解析区间均跳过并记录，不填 0。
- 7 个未解析份额（`000009/000198/000203/000210/000300/000324/000509`）为 F10 页面无申购/赎回阶梯表（多为货币/特殊条款），保留 error，不填 0。
- 91 条 skipped：固定费用/无百分比费率 60、区间无法解析 17、期限/特殊条款 14。
- dry-run：planned_insert 386、skip_existing 7、conflict 0；`--apply` 先备份再事务插入。
- 终止份额（63 个）未补录交易阶梯：F10 `jbgk` 仅展示最高费率，无阶梯表，不猜测。

## 3. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-35 专项测试 | **4 passed in 13.96s**（exit 0） | `reports/evidence/phase3B35/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11~3B-35 + 既有 API/组合测试） | **511 passed, 1 warning in 73.78s (0:01:13)**（exit 0） | `reports/evidence/phase3B35/related_history.log` |
| 指纹测试复跑 | **4 passed in 34.12s**（exit 0） | `reports/evidence/phase3B35/fingerprint_tests_rerun.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5118 passed, 1 warning in 1554.68s (0:25:54)**（0 failed, 0 skipped, exit 0） | `reports/evidence/phase3B35/full_pytest.log` |

- 4 个历史指纹测试由 3B-34 后指纹 `7bc87265...` 更新为本次补录后真实指纹 `f2fdf6d6f373d7620e587e5e826d9dcc9b48ff0e6061ffe3261c6413b7aeb1d8`；备份文件复算仍为旧指纹 `7bc87265...`。

## 4. 安全与边界

- 正式库写入为用户授权范围内；备份 SHA 与写入前一致；仅 `fund_fee_rules` 变化；事务失败回滚。
- 未改 23:00 前瞻任务、registry 与 92 个响应文件；前瞻快照前后一致；三门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未新增表/未执行 schema 迁移；固定费用/特殊条款/NULL 均未填 0。

## 5. 已知限制与后续

1. purchase 69/149、redemption 79/149 份额已覆盖；剩余主要是 63 个终止份额（F10 无阶梯表）、7 个无阶梯表份额（货币/特殊条款）及部分跳过档位。
2. 持有期结构化规则（12 个名称提示份额）仍缺；禁止从名称推断天数，需官方合同/招募书证据。
3. 组合持仓表 0 行为用户数据缺口，不伪造。
4. F10 数据为第三方 C 级，后续官方升级需回源基金管理人公告/合同/招募书。

## 6. 本轮文件清单

- 新增：`app/fund_research_workbench/f10_tier_backfill.py`
- 新增：`scripts/collect_f10_tier_evidence.py`、`scripts/apply_tier_backfill.py`
- 新增：`tests/test_3b35_f10_tier_backfill.py`
- 修改：`app/fund_research_workbench/__init__.py`（导出新 API）
- 修改（指纹基线更新）：4 个 `tests/test_3b6_1_*` 测试
- 新增证据：`reports/evidence/phase3B35/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`fingerprint_tests_rerun.log`、`full_pytest.log`、`backfill/f10_tier_evidence_2026-12-23.json`、`f10_tier_evidence_final_2026-12-23.json`、`f10_tier_evidence_v3_2026-12-23.json`、`f10_tier_plan_dryrun.json`、`f10_tier_plan_dryrun_v3.json`、`f10_tier_apply_result.json`、`backup_info.json`、`formal_audit/formal_data_gap_audit_after_3b35.{md,json}`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B35_f10_tier_backfill.md`；修改：`CHANGELOG.md`
