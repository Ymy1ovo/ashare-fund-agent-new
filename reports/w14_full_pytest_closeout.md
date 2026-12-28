# W14 完整 pytest 回归收口与只读状态复检（5219 passed，正式库未变）

- 执行日期：2026-12-28（Asia/Shanghai）
- 基线提交：`26dcf36`（W13：同类组可靠性只读盘点与两处分类名称匹配缺口修复）
- 用户要求：“继续下一步吧”，延续 W13 报告与独立复核建议（正式收口前补跑完整 pytest，验证样本继续等待每日流水线累计）。
- 边界：只读回归收口与只读复检；未改代码/测试/正式库（全量 5219 项零失败，无需修复）、无新增备份；未改 `app/gates.py`（三门禁保持 `false / static_closed`）、未改 schema；不宣称可正式投资；不触碰既有未跟踪 `reports/evidence/phase3B6_2_3_4_6_0/logs/_raw/` 与晨间流水线产物。

## 1. 完整 pytest 结果

- 命令：`PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest -q`
- 结果：**5219 passed, 1 warning in 1812.14s (0:30:12)**，退出码 0；0 failed / 0 skipped / 0 error。
- 唯一 warning：`.venv/Lib/site-packages/fastapi/testclient.py:1` 的 `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead`（第三方依赖提示）。
- 对比上次完整回归（3B-47，2026-12-25）：5159 passed in 1474.30s；本轮 +60 项（W4–W13 新增专项与关联测试），全部通过，无历史基线漂移。
- 完整日志：`reports/evidence/w14_full_pytest_2026-12-28/full_pytest.log`。

## 2. 正式库与只读状态复检（as_of 2026-12-28）

- 正式库前后快照完全一致（`db_state_before_w14.json` vs `db_state_after_w14.json`，9/9 字段比较一致）：
  - 414,912,512 字节、SHA256 `1f181323d255332b900747633997bdf8e673f47800f133b109f86e2aa4c1bf2e`、`mtime_ns=1798426332609551600`（未变）、`integrity_check=ok`、`foreign_key_violations=0`、表数 60、最新净值 `2026-12-25`；
  - 11 表内容指纹 `ac0815936cff953e6d86c0c7595a38ffc2874e9279dcd5402c45473968ece312`，行数 `fund_master=120`、`fund_share_classes=149`、`fund_nav_daily=312,998`、`fund_fee_rules=1,183`、`fund_data_quality=34`、`fund_holding_period_rules=12` 等全部不变；
  - 说明：测试隔离守卫生效，完整回归未对正式库产生任何写入。
- 数据覆盖审计（`audit_w14.*`）：与 W13 一致——`gaps` 仅 `portfolio_holdings_empty`；purchase 140/149、redemption 140/149、双覆盖 140/149；management/custody 149/149；sales_service 144/149；holding_period 结构化 12/12。
- 3B-46 优先级（`priorities_w14/`）：P1=1（`peer:reliability_blocked_low` 12，同类组 25 = blocked 4 / low 8 / medium 11 / high 2）、P2=3（`data:quality_non_ok` 5、`fee:purchase_redeem_coverage` 9、`fee:sales_service_coverage` 5）、P3=1（`audit:portfolio_holdings_empty`），item_count=5；与 W13 后一致。
- 3B-47 正式就绪度（`readiness_w14/`）：仍 `blocked` 4 项（`gates_open` 静态关闭、`validation_samples` 0/3、`data_completeness_p1` 1 项 `peer:reliability_blocked_low`、`data_quality_non_ok` 5 条）；通过项：`nav_freshness` 滞后 3 天（最新 2026-12-25）、`stability_samples` 3/3 stable、`peer_reliability` high 2/25；三门禁保持 `false / static_closed`，不宣称可正式投资。
- 每日任务核对：Windows 任务 `JjAgentDailyPipeline` 状态 `Ready`；12-27（周日）09:00 按规则跳过，下次 2026-12-29 09:00 处理 2026-12-28 收盘数据；`validation_samples` 继续等待每日流水线自然累计，勿提前开门禁。

## 3. 校验结果

| 项目 | 结果 | 证据 |
| --- | --- | --- |
| 完整 pytest | **5219 passed, 1 warning in 1812.14s (0:30:12)**，exit 0 | `reports/evidence/w14_full_pytest_2026-12-28/full_pytest.log` |
| DB 前后快照对比 | 9/9 字段一致，正式库未变、无写入 | `db_state_before_w14.json`、`db_state_after_w14.json` |
| 覆盖/优先级/就绪度 | 与 W13 一致，readiness `blocked` 4 项 | `audit_w14.*`、`priorities_w14/`、`readiness_w14/` |
| 语法编译 `python -m compileall -q app scripts dashboard tests` | 退出码 0 | 本次执行 |
| 违禁词扫描 | 报告/CHANGELOG/证据 0 命中 | 本次执行 |

- 本次未修改代码/测试/正式库，无新备份；未跑其他写库操作。

## 4. 文件清单

- 新增：`reports/w14_full_pytest_closeout.md`
- 新增证据：`reports/evidence/w14_full_pytest_2026-12-28/`（`full_pytest.log`、`db_state_before_w14.json`、`db_state_after_w14.json`、`audit_w14.json`/`.md`、`priorities_w14/`、`readiness_w14/`）
- 修改：`CHANGELOG.md`；未修改代码/测试/DB

## 5. 说明与后续

1. 全量回归收口完成（5219 passed、exit 0）；W1–W13 数据治理与分类修复未引入回归或旧基线漂移。
2. 正式就绪度仍 `blocked` 4 项：三门禁静态关闭；`validation_samples` 0/3 只能等每日 09:00 流水线累计；P1 剩余 12 组同类组限制需用户决策分类政策或扩展研究池；P2 质量 5 条与费用残余 9+5 保持显式。
3. 后续可选：用户决策分类政策调整或 `.doc/.docx` 证据口径/封闭期口径评估；等待每日流水线与跨日复检；三门禁保持关闭，`research_only=True`、`is_formal_advice=False`，不宣称可正式投资。
