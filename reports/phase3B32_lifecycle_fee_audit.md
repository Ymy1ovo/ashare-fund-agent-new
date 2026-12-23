# 阶段 3B-32 P2 数据治理：数据覆盖审计生命周期分层口径

- 执行日期：2026-12-23（Asia/Shanghai）
- 基线提交：`d422f3d2523839f51b2166bfb74fad2d6f3682e4`（3B-31 已通过 Muse 独立验收）
- 范围：增强 `app/fund_research_workbench/data_gap_audit.py` 的只读数据覆盖审计，新增按 `lifecycle_status` 分层的年度费率覆盖统计与缺口说明；新增专项测试 `tests/test_3b32_lifecycle_fee_audit.py`；只读生成补录后正式审计报告 `reports/evidence/phase3B32/formal_audit/`。未修改正式数据库、无迁移；未改动 23:00 前瞻采集任务；三门禁保持 False。
- 结论：**数据覆盖审计已支持生命周期分层口径：区分非终止（unknown）与终止（terminated）份额的年度费率覆盖，非终止份额管理+托管覆盖 86/86、销售服务 82/86；终止份额管理+托管 39/63（24 个终止份额无费率页/未补录，不填 0）；`management_custody_fee_coverage` 缺口在非终止份额全覆盖时降级为 info，非终止仍有缺失时保持 warning。完整 pytest 5107 passed, 1 warning in 1785.20s（29:45），0 failed、0 skipped、exit 0；正式库与前瞻资产前后快照完全一致，三门禁保持 False。**

## 1. 正式库只读审计结果（3B-31 补录后）

证据：`reports/evidence/phase3B32/formal_audit/formal_data_gap_audit_after_3b32.{md,json}`。

- 数据规模：120 基金 / 149 份额 / 245,656 净值 / 最新净值 2026-11-23 / 376 分红。
- 年度费率覆盖：management 125、custody 125、sales_service 113、purchase 8、redemption 11；management+custody 双覆盖 125/149。
- 生命周期分层：
  - `unknown`（非终止）：86 份额，管理+托管 86/86（缺 0），销售服务 82/86（缺 4）。
  - `terminated`（终止）：63 份额，管理+托管 39/63（缺 24），销售服务 31/63（缺 32）。
- 缺口状态：
  - `management_custody_fee_coverage`：**info**（“年度管理费/托管费仅终止份额缺失”，总覆盖 125/149；非终止 86/86 已覆盖；终止 39/63）。
  - `holding_period_structured_data`：仍为 warning（12 个名称提示份额，结构化表不可用，禁止从名称推断天数）。
  - `portfolio_holdings_empty`、`annual_fee_share_class_columns`：仍为 info。
- 旧库（无 `lifecycle_status` 列）保持向后兼容：`lifecycle_coverage.available=False`，缺口逻辑回退为原 warning 口径。

## 2. 代码变更

- `app/fund_research_workbench/data_gap_audit.py`：
  - 检测 `fund_master.lifecycle_status` 列，新增 `lifecycle_coverage` 字段：`by_status`（各状态份额数、管理+托管覆盖/缺失、销售服务覆盖/缺失）与 `non_terminated` 汇总。
  - `management_custody_fee_coverage` 缺口逻辑：非终止份额全部覆盖时降级 info 并说明终止份额缺失；非终止仍有缺失时保持 warning 并给出非终止缺失数；无 lifecycle 列时保持旧逻辑。
  - `render_data_gap_audit_markdown` 新增“生命周期分层费率覆盖”表格与非终止份额汇总行。
- 未修改正式库、未修改 `fund_fee_rules` 数据、未改前瞻任务。

## 3. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-32 专项 + 3B-23 回归 | **7 passed in 14.54s**（exit 0） | `reports/evidence/phase3B32/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11~3B-32 + 既有 API/组合测试） | **500 passed, 1 warning in 74.56s (0:01:14)**（exit 0） | `reports/evidence/phase3B32/related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5107 passed, 1 warning in 1785.20s (0:29:45)**（0 failed, 0 skipped, exit 0） | `reports/evidence/phase3B32/full_pytest.log` |

专项覆盖：非终止全覆盖+终止缺失 → 缺口 info 且 detail 含 2/2 与 0/1、Markdown 含生命周期表；非终止缺失 → 保持 warning 且含“非终止份额 1/2，缺 1 个”；无 lifecycle 列 → `available=False`、回退旧 warning 口径、Markdown 不含生命周期节；临时 DB SHA256 不变。

## 4. 安全与证据

- 正式库前后只读快照一致（基线为 3B-31 补录后库）：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `aae913b7862add0a78a98c35d163819106ce9550f81d50aa04776573f499cbbe`、401,793,024 字节、mtime_ns `1797995661556743500`、integrity `ok`、59 表。
- 前瞻资产前后一致：registry SHA256 `4f6233e98178fc217a1687a94478a82e3ec5f16f1d9c797a768ad69eb03068d3`、92 个响应文件、`response_set_sha256=4919c9ac6d95ba1c4e336bf31a7effcb2bad960ea6a9e936e0d779829b351583`。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未改动 23:00 前瞻采集任务、registry、原始响应与样本数量；未执行任何数据库迁移或写入。

## 5. 已知限制

1. 生命周期状态来自正式库 `fund_master.lifecycle_status`（当前为 unknown/terminated），不代表完整存续状态名录。
2. 24 个终止份额年度费率、12 个持有期名称提示份额的结构化规则仍未补录；后续补录需官方历史来源证据与授权。
3. 非终止份额销售服务费 82/86，4 个份额 F10 页面显示 `---`，未填 0。

## 6. 本轮文件清单

- 修改：`app/fund_research_workbench/data_gap_audit.py`
- 新增：`tests/test_3b32_lifecycle_fee_audit.py`
- 新增证据：`reports/evidence/phase3B32/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`formal_audit/formal_data_gap_audit_after_3b32.{md,json}`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B32_lifecycle_fee_audit.md`；修改：`CHANGELOG.md`
