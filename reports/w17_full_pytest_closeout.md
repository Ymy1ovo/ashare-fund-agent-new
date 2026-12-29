# W17 完整 pytest 回归收口与只读状态复检（5227 passed，正式库未变）

- 执行日期：2026-12-29（Asia/Shanghai）
- 基线提交：`0314bac`（W16：创金合信官网 501035 历史 OOXML 费用证据补录）
- 用户要求：“好吧，那继续后面的步骤吧”，延续 W16 报告/复核建议（正式收口前补跑完整 pytest 并复检只读状态）。
- 边界：只读回归收口与只读复检；未改代码/测试/正式库（全量零失败，无需修复）、无新增备份；未改 `app/gates.py`（三门禁保持 `false / static_closed`）、未改 schema；不宣称可正式投资；不触碰既有未跟踪 `reports/evidence/phase3B6_2_3_4_6_0/logs/_raw/` 与晨间流水线产物。

## 1. 完整 pytest 结果

- 命令：`PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest -q`
- 结果：**5227 passed, 1 warning in 1683.82s (0:28:03)**，退出码 0；0 failed / 0 skipped / 0 error。
- 唯一 warning：`.venv/Lib/site-packages/fastapi/testclient.py:1` 的 `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead`（第三方依赖提示）。
- 对比：W15 完整回归 5223 passed（W16 新增 4 项 = 5227）；覆盖 W16 的 `manager_fee_backfill.py`/`sales_service_backfill.py` OOXML 扩展、`peer_group_decision.py` 文案小修、501035 新增 9 行费用及今日 12-28 净值增量（313,118 行），无历史基线漂移。
- 完整日志：`reports/evidence/w17_full_pytest_2026-12-29/full_pytest_w17.log`。

## 2. 正式库与只读状态复检（as_of 2026-12-29）

- 正式库前后快照完全一致（`db_state_before_w17.json` vs `db_state_after_w17.json`）：
  - 415,010,816 字节、SHA256 `6a59f505aab269c87ab3bf534a614ed13ddcd9c8c9d76b098b629336bd19782c`、`mtime_ns=1798510348256207500`（未变）、`integrity_check=ok`、`foreign_key_violations=0`、表数 60、最新净值 `2026-12-28`、`fund_nav_daily=313,118`；
  - 11 表内容指纹 `bf7ae4d914b087b3cec33d63097f06cee68ba31454536c77e268187c6ece37e6`，行数 `fund_master=120`、`fund_share_classes=149`、`fund_fee_rules=1,192`、`fund_data_quality=34`、`fund_holding_period_rules=12` 等全部不变；
  - 完整回归期间测试隔离守卫生效，未对正式库产生任何写入。
- 数据覆盖审计（`audit_w17.*`）：与 W16 终态一致——`gaps` 仅 `portfolio_holdings_empty`；purchase 141/149、redemption 141/149、双覆盖 141/149；management/custody 149/149；sales_service 145/149；holding_period 结构化 12/12；终止份额销售服务覆盖 59/63（缺 4）。
- 3B-46 优先级（`priorities_w17/`）：P1=1（`peer:reliability_blocked_low` 11，同类组 25 = blocked 4 / low 7 / medium 11 / high 3）、P2=3（`data:quality_non_ok` 5、`fee:purchase_redeem_coverage` 8、`fee:sales_service_coverage` 4）、P3=1（`audit:portfolio_holdings_empty`），item_count=5。
- 3B-47 正式就绪度（`readiness_w17/`）：仍 `blocked` 4 项（`gates_open` 静态关闭、`validation_samples` 0/3、`data_completeness_p1` 1 项 `peer:reliability_blocked_low`、`data_quality_non_ok` 5 条）；通过项：`nav_freshness` 滞后 1 天（最新 2026-12-28）、`stability_samples` 3/3 stable、`peer_reliability` high 3/25；三门禁保持 `false / static_closed`。
- 定时任务：`JjAgentDailyPipeline` 状态 Ready，上次 2026-12-29 09:00 成功（LastTaskResult 0），下次 2026-12-30 09:00 处理 12-29 收盘；`validation_samples` 继续等待每日流水线自然累计。

## 3. 校验结果

| 项目 | 结果 | 证据 |
| --- | --- | --- |
| 完整 pytest | **5227 passed, 1 warning in 1683.82s (0:28:03)**，exit 0 | `reports/evidence/w17_full_pytest_2026-12-29/full_pytest_w17.log` |
| DB 前后快照对比 | 全部关键字段一致，正式库未变、无写入 | `db_state_before_w17.json`、`db_state_after_w17.json` |
| 覆盖/优先级/就绪度 | 与 W16 一致，readiness `blocked` 4 项 | `audit_w17.*`、`priorities_w17/`、`readiness_w17/` |
| 语法编译 `python -m compileall -q app scripts dashboard tests` | 退出码 0 | 本次执行 |
| 违禁词扫描 | 报告/CHANGELOG/证据 0 命中 | 本次执行 |

- 本次未修改代码/测试/正式库，无新备份。

## 4. 文件清单

- 新增：`reports/w17_full_pytest_closeout.md`
- 新增证据：`reports/evidence/w17_full_pytest_2026-12-29/`（`full_pytest_w17.log`、`db_state_before_w17.json`、`db_state_after_w17.json`、`audit_w17.json`/`.md`、`priorities_w17/`、`readiness_w17/`）
- 修改：`CHANGELOG.md`；未修改代码/测试/DB

## 5. 说明与后续

1. W16 后全量回归收口完成（5227 passed、exit 0）；W1–W16 数据治理、政策变更、OOXML 模块扩展与费用写入未引入回归或基线漂移。
2. 正式就绪度仍 `blocked` 4 项：三门禁静态关闭；`validation_samples` 0/3 只能等每日 09:00 流水线累计；P1 剩余 11 组同类组限制需用户决策分类政策或扩展研究池；P2 质量 5 条与残余费用 PR 8 / SS 4 保持显式。
3. 后续可选：`501055` 封闭期口径（需官方开放/封闭日历与规则口径）或等待官网可达后的残余缺口；等待每日流水线累计与跨日复检；三门禁保持关闭、`research_only=True`、`is_formal_advice=False`，不宣称可正式投资。
