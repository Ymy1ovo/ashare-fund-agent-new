# W18 每日流水线自动提交残留修复与残余质量记录只读核验

- 执行日期：2026-12-29（Asia/Shanghai）
- 基线提交：`1cb6ce6`（W17：W16 后完整 pytest 回归收口）
- 用户要求：“你先做你能做的部分吧”，在无需分类政策决策/等待验证样本的前提下，处理当前可直接完成的维护项。
- 边界：只读正式库、不写库、无新备份；不改 `app/gates.py`/schema；未触碰既有未跟踪 `reports/evidence/phase3B6_2_3_4_6_0/logs/_raw/`；不宣称可正式投资。

## 1. 问题：流水线自动提交后立即产生工作区脏文件

- 现象：最近每次 09:00 流水线成功后，`reports/daily_pipeline/latest.json` 与 `reports/daily_pipeline/daily_pipeline_{date}.json` 都会立刻显示为已修改（今日 09:04 提交 `0336819` 后残留 2 个文件修改，仅多出 `"git"` 字段）。
- 根因：`scripts/daily_formal_pipeline.py` 在原逻辑中先 `_write_summary(summary)`（写入 status/finished_at 等业务字段）→ 调用 `_git_autocommit_push(day)` 提交并推送 → 再把 `summary["git"] = git_res` 并**第二次 `_write_summary(summary)`**，把受版本控制的 summary 文件在提交后再次改写，因此每轮流水线都会留下未提交修改。虽然次日提交会顺带带上前一日的 `git` 字段，但工作区永不干净，也干扰后续治理提交范围核对。
- 今日未提交差异已核对：仅新增 `git` 字段（`committed`/`pushes`），无业务数据差异；已用 `git checkout --` 恢复到 `0336819` 提交版本，未丢失任何刷新/快照/就绪度业务数据。

## 2. 修复

- 修改 `scripts/daily_formal_pipeline.py`：移除 `summary["git"] = ...` 与提交后的第二次 `_write_summary(summary)`；`git` 自动提交/推送结果继续通过 `_log("git: committed=... pushes=...")` 写入 `logs/daily_pipeline.log`（gitignored）及标准输出，成功与异常路径均记录；`--no-git` 行为不变；summary 文件在提交前已写入完整业务字段并随自动提交入库，提交后不再改写。
- 未修改 Windows 定时任务 `JjAgentDailyPipeline` 注册（仍每天 09:00 处理前一日收盘）；下次 2026-12-30 09:00 运行即可验证不再产生工作区脏文件。
- 新增测试 `tests/test_daily_formal_pipeline.py::test_git_result_logged_not_rewritten_into_tracked_summary`：mock `_git_autocommit_push`，断言其被调用时已写入的 `daily_pipeline_2026-12-25.json` 不含 `git` 字段、返回 `committed=True` 后 `daily_pipeline_2026-12-25.json` 与 `latest.json` 仍未出现 `git` 字段，且 `logs/pipeline.log` 记录 `git: committed=True` 与 `origin` 推送结果。

## 3. 残余质量记录只读核验（无状态变更）

- 当前 `fund_data_quality` 非 ok 仍 5 条（2 missing + 3 warning），W18 只读复核确认记录仍与库内现状一致，不伪造状态、不填充缺失行情：

| quality_id | record_key | status | 复核结果 |
| --- | --- | --- | --- |
| 61 | `global:liquidated_names` | missing | 清盘基金名录仍无完整官方名录数据源（`fund_lifecycle_events` 仅公告事件、非全量名录；survivorship_bias_unresolved 保持） |
| 63 | `global:alipay` | missing | 支付宝可购买状态仍无可靠证据，全部保持 unknown |
| 64 | `050002:gap` | warning | 050002 历史 NAV 仍存在 `2003-08-26 → 2003-09-26`（31 自然日）缺口 |
| 65 | `000001:gap` | warning | 000001 历史 NAV 仍存在 `2002-02-08 → 2002-02-25`（17 自然日，春节区间）缺口 |
| 66 | `000037:gap` | warning | 000037 历史 NAV 仍存在 `2013-06-20 → 2020-04-22`（2,498 自然日）缺口 |

- 证据：`reports/evidence/w18_pipeline_clean_2026-12-29/residual_quality_audit_2026-12-29.json`（逐条记录 + NAV 缺口核验明细）。

## 4. 校验与状态

| 项目 | 结果 | 证据 |
| --- | --- | --- |
| 流水线专项 `tests/test_daily_formal_pipeline.py`（含新增 W18 测试） | **6 passed in 14.56s** | 本次执行 |
| 语法编译 `python -m compileall -q app scripts dashboard tests` | 退出码 0 | 本次执行 |
| 违禁词扫描（代码/测试/报告/CHANGELOG/证据） | 0 命中 | 本次执行 |
| 正式库状态 | 未写入；415,010,816 字节、SHA `6a59f505…`、mtime_ns `1798510348256207500`、integrity ok、FK 0、60 表、最新净值 2026-12-28、`fund_nav_daily=313,118`、11 表指纹 `bf7ae4d9…` | `reports/evidence/w18_pipeline_clean_2026-12-29/db_state_w18.json` |
| 最近一次完整回归 | W17：5227 passed in 1683.82s（本次仅脚本/测试小修，未重跑全量） | `reports/evidence/w17_full_pytest_2026-12-29/full_pytest_w17.log` |

## 5. 文件清单

- 修改：`scripts/daily_formal_pipeline.py`、`tests/test_daily_formal_pipeline.py`、`CHANGELOG.md`
- 新增：`reports/w18_daily_pipeline_clean_autocommit.md`、`reports/evidence/w18_pipeline_clean_2026-12-29/`（`residual_quality_audit_2026-12-29.json`、`db_state_w18.json`）
- 工作区清理：`reports/daily_pipeline/latest.json`、`daily_pipeline_2026-12-28.json` 恢复为 `0336819` 提交版本（仅移除本地未提交的 `git` 字段，已随 W18 在工作区干净）
- 正式库：未写入、无新备份

## 6. 说明与后续

1. 修复了每轮流水线成功后工作区残留两个 summary 脏文件的长期维护问题；下次 12-30 09:00 自动运行可直接验证。
2. 残余质量 5 条经只读复核仍为真实缺口（2 缺数据源、3 历史 NAV >15 日缺口），按规则不填充行情、不伪造，保持显式。
3. 仍待用户决策或等待：P1 剩余 11 组同类组政策（复合基准/债券久期桶/扩池）、残余费用 PR 8 / SS 4（501055 需封闭期日历口径、501003 等反爬阻断）、`validation_samples` 0/3 靠每日 09:00 流水线自然累计；三门禁保持关闭、`research_only=True`、`is_formal_advice=False`，不宣称可正式投资。
