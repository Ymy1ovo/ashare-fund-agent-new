# W20 完整 pytest 回归收口与只读状态复检（5232 passed，正式库未变）

- 执行日期：2026-12-29（Asia/Shanghai）
- 基线提交：`4592cfd`（W19：长信基金官网 501003 官方 PDF 费用证据补录）
- 用户要求：“继续后续的工作吧”，延续 W19 报告/复核建议（正式收口前补跑完整 pytest 并复检只读状态）。
- 边界：只读回归收口与只读复检；未改代码/测试/正式库（全量零失败，无需修复）、无新增备份；未改 `app/gates.py`（三门禁保持 `false / static_closed`）、未改 schema；所有输出 `research_only=True`、`is_formal_advice=False`，不宣称可正式投资；不触碰既有未跟踪 `reports/evidence/phase3B6_2_3_4_6_0/logs/_raw/` 与晨间流水线产物。

## 1. 完整 pytest 结果

- 命令：`PYTHONUTF8=1 .venv/Scripts/python.exe -m pytest -q`
- 结果：**5232 passed, 1 warning in 1662.35s (0:27:42)**，退出码 0；0 failed / 0 skipped / 0 error。
- 唯一 warning：`.venv/Lib/site-packages/fastapi/testclient.py:1` 的 `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead`（第三方依赖提示）。
- 对比：W17 完整回归 5227 passed（W15 为 5223）；本轮较 W17 +5 = W18 每日流水线新增 1 项（`test_git_result_logged_not_rewritten_into_tracked_summary`）+ W19 新增 `tests/test_w19_cxfund_501003_pdf.py` 4 项；覆盖 W18 流水线修复、W19 官方 PDF 模块白名单/phase 扩展、501003 新增 8 行费用（`fund_fee_rules` 1,200 行）与正式库当前状态，无历史基线漂移。
- 完整日志：`reports/evidence/w20_full_pytest_2026-12-29/full_pytest_w20.log`。

## 2. 正式库与只读状态复检（as_of 2026-12-29）

- 正式库前后快照完全一致（`db_state_before_w20.json` vs `db_state_after_w20.json`）：
  - 415,084,544 字节、SHA256 `a02a173ac55235c2b9fb7df23df294bb819666f4b4fc8411b5d2c84dc965c20d`、`mtime_ns=1798541362499316500`（前后一致）、`integrity_check=ok`、`foreign_key_violations=0`、表数 60、最新净值 `2026-12-28`、`fund_nav_daily=313,118`；
  - 11 表内容指纹 `defa55f9af0b9214c42de175983a492d1a58b4d972fdf45616342f5cafcfd0b2`，各表行数与表摘要前后完全一致（`fund_master=120`、`fund_share_classes=149`、`fund_fee_rules=1,200`、`fund_data_quality=34`、`fund_holding_period_rules=12` 等）；
  - 完整回归期间测试隔离守卫生效，未对正式库产生任何写入。
- 数据覆盖审计（`audit_w20.*`）：与 W19 终态一致——`gaps` 仅 `portfolio_holdings_empty`（info）；purchase 142/149、redemption 142/149、双覆盖 142/149（缺 7）；management/custody 149/149；sales_service 146/149（缺 3）；holding_period 结构化 12/12；终止份额销售服务覆盖 60/63（缺 3）；`fund_data_quality` 非 ok 5 条（missing 2 / ok 29 / warning 3）。
- 3B-46 优先级（`priorities_w20/`）：P1=1（`peer:reliability_blocked_low` 11，同类组 25 = blocked 4 / low 7 / medium 11 / high 3）、P2=3（`data:quality_non_ok` 5、`fee:purchase_redeem_coverage` 7、`fee:sales_service_coverage` 3）、P3=1（`audit:portfolio_holdings_empty`），项目总数 5。
- 3B-47 正式就绪度（`readiness_w20/`）：仍 `blocked` 4 项（`gates_open` 静态关闭、`validation_samples` 0/3、`data_completeness_p1` 1 项 `peer:reliability_blocked_low`、`data_quality_non_ok` 5 条）；通过项：`nav_freshness` 滞后 1 天（最新 2026-12-28）、`stability_samples` 3/3 stable、`peer_reliability` high 3/25；三门禁保持 `false / static_closed`。
- 定时任务：`JjAgentDailyPipeline` 状态 Ready（Enabled），上次 2026-12-29 09:00:01 成功（LastTaskResult 0），下次 2026-12-30 09:00:00 处理 12-29 收盘；`validation_samples` 继续等待每日流水线自然累计。

## 3. 校验结果

| 项目 | 结果 | 证据 |
| --- | --- | --- |
| 完整 pytest | **5232 passed, 1 warning in 1662.35s (0:27:42)**，exit 0 | `reports/evidence/w20_full_pytest_2026-12-29/full_pytest_w20.log` |
| DB 前后快照对比 | 全部关键字段一致，正式库未变、无写入 | `db_state_before_w20.json`、`db_state_after_w20.json` |
| 覆盖/优先级/就绪度 | 与 W19 一致，readiness `blocked` 4 项 | `audit_w20.*`、`priorities_w20/`、`readiness_w20/` |
| 语法编译 `python -m compileall -q app scripts dashboard tests` | 退出码 0 | 本次执行 |
| 违禁词扫描 | 报告/CHANGELOG/证据 0 命中 | 本次执行 |

- 本次未修改代码/测试/正式库，无新备份。

## 4. 文件清单

- 新增：`reports/w20_full_pytest_closeout.md`
- 新增证据：`reports/evidence/w20_full_pytest_2026-12-29/`（`full_pytest_w20.log`、`db_state_before_w20.json`、`db_state_after_w20.json`、`audit_w20.json`/`.md`、`priorities_w20/`、`readiness_w20/`）
- 修改：`CHANGELOG.md`；未修改代码/测试/DB

## 5. 说明与后续

1. W19 后全量回归收口完成（5232 passed、exit 0）；W18 流水线修复与 W19 官方 PDF 费用证据补录未引入回归或基线漂移，正式库保持 W19 终态不变。
2. 正式就绪度仍 `blocked` 4 项：三门禁静态关闭；`validation_samples` 0/3 只能等每日 09:00 流水线累计；P1 剩余 11 组同类组限制保持显式；P2 质量 5 条与残余费用 PR 7 / SS 3 保持显式。
3. 后续可选：`501055` 封闭期口径单独评估（需新日历证据标准，W10 EID 招募书文本已记录首个封闭期 2017-06-27 至 2018-12-13、开放期 5–20 工作日、赎回费按“不满/满一个封闭期”判定，非固定天数，暂不近似写入）；反爬类缺口（WAF/521）保持显式等待官网可达；等待每日流水线累计与跨日复检；三门禁保持关闭、`research_only=True`、`is_formal_advice=False`，不宣称可正式投资。
