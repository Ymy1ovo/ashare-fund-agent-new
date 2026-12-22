# 阶段 3B-23 P2 产品化（六）：数据覆盖只读审计与补强准备

- 执行日期：2026-12-22（Asia/Shanghai）
- 基线提交：`b63b8c8e1464f9bd6defe80942f913f1c37376e2`（3B-22 已通过独立验收；开工前核对）
- 范围：新增 `app/fund_research_workbench/data_gap_audit.py`、`scripts/audit_fund_data_coverage.py`、专项测试 `tests/test_3b23_data_gap_audit.py`；`app/fund_backtest/adapter.py` 增加对可选结构化持有期表 `fund_holding_period_rules` 的只读支持；`__init__.py` 导出审计 API；顺手修复 3B-22 非阻塞项（自选代码正则改为 ASCII `[0-9]{6}`，测试实际校验页面 6～12 存在）。未修改正式数据库、无迁移；未改动 23:00 前瞻采集任务；三门禁保持 False。
- 结论：**数据覆盖只读审计与补强准备已落地：可重复只读审计基金/份额/净值/费率覆盖、持有期结构化缺口、组合表行数与数据质量，输出 Markdown/JSON（拒绝覆盖）；适配层在存在结构化持有期表时优先使用其规则，缺表仍沿用显式配置/名称提示 fail-closed；正式库审计结果显示 120 基金/149 份额/245,656 净值，年度管理费+托管费仅覆盖 12/149 份额，持有期名称提示 12 个但无结构化表且 min_holding 全 NULL，组合表 0 行，年度费率列全 NULL。本阶段不伪造数据、不写正式库；实际补录需官方来源证据、备份与迁移授权。完整 pytest 5083 passed, 1 warning in 1751.63s（29:11），0 failed、0 skipped、exit 0；正式库与前瞻资产前后快照完全一致，三门禁保持 False。**

## 1. 正式库只读审计结果（2026-12-22）

审计证据：`reports/evidence/phase3B23/formal_audit/formal_data_gap_audit_2026-12-22.{md,json}`（只读生成，正式库 SHA256 前后不变）。

- 数据规模：基金主数据 120 只、份额类别 149 个、净值 245,656 条、最新净值日期 `2026-11-23`、分红 376 条。
- 费率覆盖（按份额类别去重）：purchase 8、redemption 11、management 12、custody 12、sales_service 12；purchase+redemption 双覆盖 8；management+custody 双覆盖 12（`000015/000016/000051/000198/000478/007300/007301/012414/110020/110022/161005/161725`）。
- 持有期：结构化表 `fund_holding_period_rules` 不存在（available=False、规则数 N/A）；名称含持有期/滚动持有/最短持有/定开特征份额 12 个；`fund_share_classes.min_holding` 非空 0。
- 组合：`portfolio`/`portfolio_holding` 表存在，均为 0 行（用户数据缺口，不伪造）。
- 数据质量：`fund_data_quality` 存在，非 ok 计数见审计 JSON。
- 缺口清单（4 项）：
  1. `management_custody_fee_coverage`（warning）：12/149 份额具备管理费+托管费规则；
  2. `holding_period_structured_data`（warning）：12 个名称提示份额但无结构化持有期数据；
  3. `portfolio_holdings_empty`（info）：组合与持仓均为 0 行；
  4. `annual_fee_share_class_columns`（info）：`fund_share_classes` 年度费率三列全 NULL。

## 2. 代码变更与补强准备

- 新增 `app/fund_research_workbench/data_gap_audit.py`：
  - `audit_data_coverage(db_path, *, generated_at=None)`：只读（`ro_session`，mode=ro + query_only）审计数据规模、费率覆盖、持有期结构化/名称提示、组合表、数据质量并生成缺口列表；必需表缺失 fail-closed；缺失项显式 None/列表不填 0。
  - `render_data_gap_audit_markdown(payload)`：校验研究标识/结构并渲染 Markdown（数据规模、费率覆盖、持有期与组合、缺口表、限制）。
  - `export_data_gap_audit(payload, out_dir, *, prefix="fund_data_gap_audit")`：写出 Markdown/JSON，拒绝覆盖与非法路径/空目录。
- 新增 `scripts/audit_fund_data_coverage.py`：CLI `--db/--out-dir/--prefix`，只读审计并写出报告；失败返回 1。
- 修改 `app/fund_backtest/adapter.py`：`build_rule_from_db` 在无显式持有期覆盖时，若存在可选表 `fund_holding_period_rules` 则按 `share_class_id` 只读加载并校验 `(holding_period_mode, holding_period_days)`（重复/非法规则 fail-closed；名称提示为 none 冲突 fail-closed）；显式覆盖仍优先；缺表时保持既有名称提示 fail-closed / 默认 none 行为。
- 修改 `app/fund_research_workbench/__init__.py`：导出 `DATA_GAP_NOTE`、`audit_data_coverage`、`export_data_gap_audit`、`render_data_gap_audit_markdown`。
- 顺手修复 3B-22 非阻塞项：`user_config._CODE_RE` 改为 `^[0-9]{6}$`（拒绝全角数字）；`tests/test_3b22_user_config.py` 增加全角代码拒绝用例，并将页面 6～12 存在性断言改为真实检查文件存在。
- **未执行正式库补录**：仓库无新增官方费率/持有期来源数据，且正式库写入需备份、来源证据与迁移授权；本阶段不伪造、不填 0、不修改正式库。补录路径已写入缺口建议：年度费率从官方公告/费率页补录 `fund_fee_rules`；持有期补 `fund_holding_period_rules` 结构化规则或显式手工配置；组合持仓由用户维护或在页面 11 手工 JSON 输入。

## 3. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-23 专项测试 | **4 passed in 13.58s**（exit 0） | `reports/evidence/phase3B23/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11~3B-23） | **454 passed in 50.03s**（exit 0） | `reports/evidence/phase3B23/related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5083 passed, 1 warning in 1751.63s (0:29:11)**（0 failed, 0 skipped, exit 0） | `reports/evidence/phase3B23/full_pytest.log` |

专项覆盖：临时 SQLite 审计计数/缺口/只读 SHA256 不变；缺表/缺库/非法 payload fail-closed；结构化持有期表检测与适配层读取（显式覆盖优先、非法模式/重复规则 fail-closed、无表仍按名称提示 fail-closed）；导出拒绝覆盖/非法前缀/空目录；CLI 成功与失败返回；3B-22 全角自选代码拒绝与页面文件真实存在断言。

## 4. 安全与证据

- 正式库前后只读快照一致：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`、401,489,920 字节、mtime_ns `1797570560352060800`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致：registry SHA256 `067521d7cf14a0b81f27481b1995ce612e0033d70614cac609312d70d73f8d5d`、82 个响应文件、`response_set_sha256=14970ee4be2cd6ad4317d3fae3c11399922e3c80311f715cc37ee8cbfeca10c4`。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未改动 23:00 前瞻采集任务、registry、原始响应与样本数量；未执行任何数据库迁移；未修改既有 `daily_report.py`、`daily_report_history.py`、`risk_alerts.py`、`user_config.py` 逻辑（仅 ASCII 正则硬化）、`data_access_ro.py`、`service.py`、`fees.py/ledger.py/engine.py/metrics.py/holding.py/report_export.py/portfolio.py/models.py`；完整 pytest 后未出现额外工作区副作用。

## 5. 已知限制

1. 本阶段只做只读审计与代码准备，未对正式库执行任何补录/迁移；年度费率与持有期结构化数据仍需官方来源证据、备份与明确迁移授权后另行实施。
2. `fund_holding_period_rules` 为可选表；当前正式库不存在，实际仍按名称提示 fail-closed 或显式配置运行；表结构约定为 `share_class_id, holding_period_mode, holding_period_days`（可含 source 等审计列）。
3. 组合持仓 0 行为用户数据缺口，系统不生成示例持仓；页面 11 支持手工 JSON 输入。
4. 审计报告为时点快照，后续数据变化需重新运行 CLI 生成新文件（拒绝覆盖旧文件，需新前缀/目录）。

## 6. 本轮文件清单

- 新增：`app/fund_research_workbench/data_gap_audit.py`
- 新增：`scripts/audit_fund_data_coverage.py`
- 新增：`tests/test_3b23_data_gap_audit.py`
- 修改：`app/fund_backtest/adapter.py`、`app/fund_research_workbench/__init__.py`、`app/fund_research_workbench/user_config.py`、`tests/test_3b22_user_config.py`
- 新增证据：`reports/evidence/phase3B23/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`formal_audit/formal_data_gap_audit_2026-12-22.{md,json}`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B23_data_gap_audit.md`；修改：`CHANGELOG.md`
