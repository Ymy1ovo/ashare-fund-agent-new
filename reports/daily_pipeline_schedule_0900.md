# 每日流水线定时任务调整：每天 09:00 运行前一自然日收盘数据

- 执行日期：2026-12-26（Asia/Shanghai）
- 用户要求：定时任务改为每天 09:00 跑前一天的收盘数据。
- 变更范围：`scripts/daily_formal_pipeline.py`、`scripts/register_daily_task.ps1`、`tests/test_daily_formal_pipeline.py`、`reports/non_technical_user_guide.md`；Windows 计划任务 `JjAgentDailyPipeline` 重新注册；未改 `app/gates.py`、未改研究池数据/质量逻辑。

## 1. 行为变更

- `scripts/daily_formal_pipeline.py` 新增 `--previous-day` 参数与 `resolve_pipeline_day()`：
  - 09:00 定时任务以 `--previous-day` 运行：流水线逻辑日 = 执行日 - 1 天；
  - `--date YYYY-MM-DD` 与 `--previous-day` 互斥（显式日期优先，手动排障用）；
  - 不传参数时仍默认当天（保持原有手动行为）。
- 逻辑日含义（以 `--previous-day` 为例）：
  - 交易日判断校验的是**前一自然日**（`trade_calendar`；周六/周日/节假日自动跳过并退出 0）；
  - 备份正式库后刷新研究池非终止份额净值（此时前一交易日收盘净值已发布，会写入前一交易日）；
  - 前瞻观察：若前一逻辑日 21:00 CST 后 5 只样本基金均已采集则跳过；否则早间补采（`run_forward_all` 响应目录按执行日归档，登记表的净值日期取自响应 `nav_date`）；
  - 判断快照归档日期使用**前一交易日**（只追加不覆盖；若已存在则跳过）；
  - 就绪度复检 as_of 使用前一交易日，summary 写入 `reports/daily_pipeline/daily_pipeline_<前一交易日>.json` 与 `latest.json`；
  - 仅 `reports/daily_pipeline`、`reports/decision_snapshots`、`data/forward_observation` 自动提交并尽力推送（仍保持原行为）。
- `scripts/register_daily_task.ps1`：
  - 触发时间由每天 23:00 改为 **每天 09:00**；
  - 动作参数追加 `--previous-day`；
  - 设置保持 `StartWhenAvailable=True`、`DisallowStartIfOnBatteries=False`、`StopIfGoingOnBatteries=False`、`ExecutionTimeLimit=PT3H`、`MultipleInstances=IgnoreNew`、`RunLevel=Limited`、`LogonType=Interactive`。

## 2. 计划任务实际状态（重新注册后）

- 任务名：`JjAgentDailyPipeline`；State `Ready`；
- 动作：`D:\ymy\jj-agent\.venv\Scripts\python.exe D:\ymy\jj-agent\scripts\daily_formal_pipeline.py --previous-day`；
- 触发：daily，StartBoundary `2026-12-26T09:00:00`；查询时 `NextRunTime=2026-12-27 09:00:00`（今天 09:00 已过）；
- 历史：`LastRunTime=2026-12-25 23:00:00`、`LastTaskResult=0`（昨晚旧 23:00 任务成功，已处理 12-25 收盘并提交推送 `d4a78d2`）；
- 后续执行节奏：
  - 2026-12-27（周日）09:00：逻辑日 12-26（周六，非交易日）→ 自动跳过并退出 0；
  - 2026-12-28（周一）09:00：逻辑日 12-27（周日）→ 自动跳过；
  - 2026-12-29（周二）09:00：逻辑日 12-28（周一，交易日）→ 首次实际处理周一收盘数据；
  - 忽略 `NumberOfMissedRuns=1`（新触发器起始时间 12-26 09:00 已过，非执行失败）。

## 3. 测试与证据

| 范围 | 结果 | 证据 |
| --- | --- | --- |
| `tests/test_daily_formal_pipeline.py`（新增 `resolve_pipeline_day` 测试：今天/前一天/跨月） | **5 passed in 16.91s** | `reports/evidence/daily_pipeline_schedule_0900_2026-12-26/tests.log` |
| `compileall` | 退出码 0 | 本次执行 |
| 计划任务查询 | NextRun 2026-12-27 09:00、动作含 `--previous-day`、LastResult 0 | `reports/evidence/daily_pipeline_schedule_0900_2026-12-26/task_info.txt`、`task_settings.txt` |

## 4. 说明与注意

- 今晚（12-26）起不再有 23:00 任务；新任务每天 09:00 运行，Interactive only（需 Windows 已登录）。
- 09:00 运行时数据源盘后净值已发布；若个别基金源端延迟，后续交易日 09:00 增量刷新会补齐（幂等只增不删）。
- 前一天为非交易日时任务跳过且不写新交易日摘要；手动补跑仍可用 `--date YYYY-MM-DD`。
- 本变更未运行完整 pytest（仅流水线专项 5 项通过）；未写入正式库。
