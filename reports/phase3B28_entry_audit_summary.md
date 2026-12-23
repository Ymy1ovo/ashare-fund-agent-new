# 阶段 3B-28 P2 产品化（十一）：入口页按需只读数据覆盖摘要

- 执行日期：2026-12-23（Asia/Shanghai）
- 基线提交：`0af9ab6cd2a8d043f010a51c53479037c8ad851e`（2026-12-23 前瞻观察补跑提交）
- 范围：在 `dashboard/pages/13_研究入口与使用指南.py` 增加按需只读数据覆盖摘要（按钮触发），复用 3B-23 `audit_data_coverage`（`?mode=ro` + `PRAGMA query_only=ON`）；新增专项测试 `tests/test_3b28_entry_audit_summary.py`。未修改正式数据库、无迁移；未改动 23:00 前瞻采集任务；三门禁保持 False。
- 结论：**页面 13 现在支持按需读取只读数据覆盖摘要：点击后汇总基金本体数、份额数、净值记录数、最新净值日与缺口数，并列出缺口明细；底层严格只读、不写库、不伪造、不填 0；缺库/读取失败 fail-closed 显示错误原因。完整 pytest 5094 passed, 1 warning in 1555.75s（25:55），0 failed、0 skipped、exit 0；正式库与前瞻资产前后快照完全一致，三门禁保持 False。**

## 1. 页面变更

- `dashboard/pages/13_研究入口与使用指南.py`：
  - 新增 `load_audit_summary(db_path)`，复用 `audit_data_coverage`（底层 `ro_session`：SQLite URI `?mode=ro` + `PRAGMA query_only=ON`）。
  - 新增“只读数据覆盖摘要（按需加载）”区域与按钮“读取只读数据覆盖摘要”；未点击时不访问数据库，保持页面轻量。
  - 点击后展示：基金本体数、份额数、净值记录数、最新净值日、缺口数，以及 `severity / gap_id / title / detail` 缺口明细；标注审计生成时间、`research_only`、`is_formal_advice` 与“缺口显式列出，不伪造、不填 0”。
  - 捕获 `WorkbenchDataError` 与其他异常，页面显示可理解错误信息，不泄露内部堆栈。
  - 未引入任何写入/采集/交易接口；仍保留原门禁状态、页面导航、操作路径与只读 API 清单。

## 2. 安全边界

- 只读：复用 `audit_data_coverage` → `ro_session` 只读连接；页面不导入 `init_db`，无 INSERT/UPDATE/DELETE/commit/写文件操作。
- 所有展示保持 `research_only=True`、`is_formal_advice=False` 与三门禁关闭；不包含任何违禁买卖建议词。
- 缺库/只读读取失败时页面 `st.error` 显示“只读数据覆盖摘要读取失败”，不伪造 0 值、不展示虚假数据。
- 测试仅使用 `tmp_path` 临时 SQLite，调用前后临时 DB SHA256 不变。

## 3. 测试与结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 3B-28 专项测试 | **2 passed in 14.71s**（exit 0） | `reports/evidence/phase3B28/green_new_tests.log` |
| 相关回归（3 个守卫白名单 + 3B-10.1~10.4 + 3B-11~3B-28 + 既有 API/组合测试） | **487 passed, 1 warning in 71.34s (0:01:11)**（exit 0） | `reports/evidence/phase3B28/related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **5094 passed, 1 warning in 1555.75s (0:25:55)**（0 failed, 0 skipped, exit 0） | `reports/evidence/phase3B28/full_pytest.log` |

专项覆盖：页面静态包含摘要/只读审计/失败处理文案，不含 `init_db` 与 8 个违禁词；AppTest 初次渲染无异常无错误，点击按钮后无异常无错误，指标含基金本体数/份额数/净值记录/最新净值日/缺口数，最新净值日为 `2026-12-22`，缺口明细含 `management_custody_fee_coverage` 与 `holding_period_structured_data`；调用前后临时 DB SHA256 不变；缺库时点击按钮显示“只读数据覆盖摘要读取失败”。

## 4. 安全与证据

- 正式库前后只读快照一致：`formal_before.json` → `formal_after.json`，`unchanged` 中 `sha256/size/mtime_ns/integrity_check/forward/gates` 全部为 `true`；SHA256 `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`、401,489,920 字节、mtime_ns `1797570560352060800`、integrity `ok`、59 张表（`data/fund_agent.db` 未修改）。
- 前瞻资产前后一致（基线含 2026-12-23 上午补跑结果）：registry SHA256 `4f6233e98178fc217a1687a94478a82e3ec5f16f1d9c797a768ad69eb03068d3`、92 个响应文件、`response_set_sha256=4919c9ac6d95ba1c4e336bf31a7effcb2bad960ea6a9e936e0d779829b351583`。
- 三项业务门禁保持 `false`（`source=static_closed`，`gate_version=3B-9.23.v1`）。
- 未改动 23:00 前瞻采集任务、registry、原始响应与样本数量；未执行任何数据库迁移；未修改既有 API/回测/工作台核心逻辑；完整 pytest 后未出现额外工作区副作用。

## 5. 已知限制

1. 摘要为按需加载，不在页面初次打开时自动读取数据库；如需实时刷新可再次点击按钮。
2. 摘要展示的是 3B-23 审计口径的数据规模与缺口；缺口补录仍需官方来源证据、备份与明确迁移授权。
3. 未提供认证/限流层，默认按本机研究服务使用；不暴露任何交易/下单接口。

## 6. 本轮文件清单

- 修改：`dashboard/pages/13_研究入口与使用指南.py`（新增按需只读数据覆盖摘要）
- 新增：`tests/test_3b28_entry_audit_summary.py`
- 新增证据：`reports/evidence/phase3B28/`（`formal_before.json`、`formal_after.json`、`formal_after_snapshot.log`、`green_new_tests.log`、`related_history.log`、`full_pytest.log`、`rehearsal_scripts/01_snapshot.py`、`02_final_snapshot.py`）
- 新增报告：`reports/phase3B28_entry_audit_summary.md`；修改：`CHANGELOG.md`
