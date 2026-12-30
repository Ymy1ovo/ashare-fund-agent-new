# W23 完整 pytest 回归收口与只读状态复检（5239 passed，正式库未变）

- 执行日期：2026-12-30（Asia/Shanghai）
- 基线提交：`c92dda6`（W22：定期开放基金开放/封闭期日历表与封闭期赎回费口径实现）
- 用户要求：“继续后面的步骤吧”，延续 W22/Muse 复核建议（W22 大改回测引擎核心，收口时补跑完整 pytest 并复检只读状态）。
- 边界：只读回归收口与只读复检；未改代码/测试/正式库（全量零失败，无需修复）、无新增备份；未改 `app/gates.py`（三门禁保持 `false / static_closed`）；所有输出 `research_only=True`、`is_formal_advice=False`，不宣称可正式投资；不触碰既有未跟踪 `reports/evidence/phase3B6_2_3_4_6_0/logs/_raw/` 与晨间流水线产物。

## 1. 完整 pytest 结果

- 命令：`PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest -q`
- 结果：**5239 passed, 1 warning in 2172.11s (0:36:12)**，退出码 0；0 failed / 0 skipped / 0 error。
- 唯一 warning：`.venv/Lib/site-packages/fastapi/testclient.py:1` 的 `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead`（第三方依赖提示）。
- 对比：W20 完整回归 5232 passed；本轮 +7 = W22 新增 `tests/test_w22_regular_open_calendar.py` 7 项全部通过；W22 对 `models.py`/`fees.py`/`ledger.py`/`adapter.py` 的扩展、迁移 `fund_open_closed_periods` 与 `closed_period_full` 列、回填模块与 CLI 均无回归或历史基线漂移（耗时较上次 27:42 增加约 8 分钟，属运行环境波动，无失败/跳过）。
- 完整日志：`reports/evidence/w23_full_pytest_2026-12-30/full_pytest_w23.log`。
- 既有测试副作用说明：本次全量运行期间，既有 `tests/test_3b6_2_3_0_official_evidence.py::test_api_name_mismatch_fails` 调用 `scripts/audit_3b6_2_3_0_evidence.verify_index("000300")` 在线下载并覆盖了受版本控制的 `reports/evidence/phase3B6_2_3_0/index_methodology/000300_factsheet.pdf`（451,156→454,679 字节，10:15:38），属既有测试副作用、非 W22 回归；收口时已 `git checkout --` 恢复至 HEAD 版本（blob `22e120c8…`），工作区仅保留 `_raw/` 与 W23 证据。建议下轮将该测试改为离线或写入临时目录。

## 2. 正式库与只读状态复检（as_of 2026-12-30）

- 正式库前后快照完全一致（`db_state_before_w23.json` vs `db_state_after_w23.json`）：
  - 415,117,312 字节、SHA256 `db20630ba3536e3715e9218f7622f2a791adc703a556371e9d839a11b40bcf9f`、`mtime_ns=1798595111629835600`（前后一致）、`integrity_check=ok`、`foreign_key_violations=0`、表数 **61**、最新净值 `2026-12-29`、`fund_nav_daily=313,203`、`fund_fee_rules=1,200`、`fund_open_closed_periods=0` 行；
  - 12 表内容指纹 `ba2d93b1d6effa581249069fbefb871c40110be275611d01322139e7c8e5bfbb`，`fingerprint_row_counts` 与 `fingerprint_table_digests` 前后逐项相等；
  - 完整回归期间测试隔离守卫生效，未对正式库产生任何写入；501055 仍 0 日历行 / 0 PR 行，既有 management 477（1.5% C）/custody 478（0.25% C）/sales_service 1101（0.0 A）不变。
- 数据覆盖审计（`audit_w23.*`）：与 W22 终态一致——PR 142/149（缺 7）、SS 146/149（缺 3）、终止 SS 60/63（缺 3）、holding_period 12/12、`fund_data_quality` missing 2 / ok 29 / warning 3（非 ok 5）、`gaps` 仅 `portfolio_holdings_empty`（info）。
- 3B-46 优先级（`priorities_w23/`）：P1=1（`peer:reliability_blocked_low` 11，同类组 25 = blocked 4 / low 7 / medium 11 / high 3）、P2=3（`data:quality_non_ok` 5、`fee:purchase_redeem_coverage` 7、`fee:sales_service_coverage` 3）、P3=1（`audit:portfolio_holdings_empty`），项目总数 5。
- 3B-47 正式就绪度（`readiness_w23/`）：仍 `blocked` 4 项（`gates_open` 静态关闭、`validation_samples` 0/3、`data_completeness_p1` 1 项 `peer:reliability_blocked_low`、`data_quality_non_ok` 5 条）；通过项：`nav_freshness` 滞后 1 天（最新 2026-12-29）、`stability_samples` 3/3 stable、`peer_reliability` high 3/25；三门禁保持 `false / static_closed`。
- 定时任务：`JjAgentDailyPipeline` 状态 Ready，上次 2026-12-30 09:00 成功（LastTaskResult 0，提交 `7ea5bcb`），下次 2026-12-31 09:00 处理 12-30 收盘；按用户第 3 项要求，`validation_samples` 继续等待每日流水线自然累计，不提前开门禁。

## 3. 校验结果

| 项目 | 结果 | 证据 |
| --- | --- | --- |
| 完整 pytest | **5239 passed, 1 warning in 2172.11s (0:36:12)**，exit 0 | `reports/evidence/w23_full_pytest_2026-12-30/full_pytest_w23.log` |
| DB 前后快照对比 | 全部关键字段一致，正式库未变、无写入 | `db_state_before_w23.json`、`db_state_after_w23.json` |
| 覆盖/优先级/就绪度 | 与 W22 一致，readiness `blocked` 4 项 | `audit_w23.*`、`priorities_w23/`、`readiness_w23/` |
| 语法编译 `python -m compileall -q app scripts dashboard tests` | 退出码 0 | 本次执行 |
| 违禁词扫描 | 报告/CHANGELOG/证据 0 命中 | 本次执行 |

- 本次未修改代码/测试/正式库，无新备份；工作区仅既有未跟踪 `_raw/`。

## 4. 文件清单

- 新增：`reports/w23_full_pytest_closeout.md`
- 新增证据：`reports/evidence/w23_full_pytest_2026-12-30/`（`full_pytest_w23.log`、`db_state_before_w23.json`、`db_state_after_w23.json`、`audit_w23.json`/`.md`、`priorities_w23/`、`readiness_w23/`）
- 修改：`CHANGELOG.md`；未修改代码/测试/DB

## 5. 说明与后续

1. W22 后完整回归收口完成（5239 passed、exit 0）：日历表、回填模块、封闭期赎回费引擎与适配器扩展向后兼容，未引入回归或基线漂移；正式库保持 W22 结构迁移终态不变。
2. 501055 仍保持 PR 缺口（PR 142/149 缺 7、SS 146/149 缺 3）：E2–E4 已就绪，待取得 2021-03-13 第二开放期公告官方原文补 E1 后，按 W22 清单格式 dry-run → 独立备份 → apply → 复检；不提前写入候选日期 2021-03-15。
3. 三门禁保持关闭；`validation_samples` 0/3 继续等每日 09:00 流水线累计；反爬类缺口（000026/27、000062 等）保持显式；不宣称可正式投资。
