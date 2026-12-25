# W1 初始正式库增量刷新与每日流水线定时任务

- 执行日期：2026-12-25（Asia/Shanghai）
- 基线提交：`f6b078f`（阶段 3B-47 正式决策就绪度只读审计）
- 授权：用户于 2026-12-25 明确授权在备份与历史值保护前提下写入正式库做增量刷新/证据补录，并要求建立能稳定运行的每日定时任务，允许联网取数。
- 边界：不修改 `app/gates.py`（三项业务门禁保持 false / `static_closed`）；不重建或覆盖正式库、不伪造数据、不填 0；所有研究输出保持 `research_only=True`、`is_formal_advice=False`；不宣称已可正式投资。既有未跟踪目录 `reports/evidence/phase3B6_2_3_4_6_0/logs/_raw/` 未触碰。

## 1. 正式库初始增量刷新（as_of 2026-12-25）

### 1.1 刷新前与备份

- 备份文件（SQLite backup API 生成）：
  - `data/backups/fund_agent_before_daily_pipeline_20261225_132749.db`：任何写入前的原始快照，402,255,872 字节，SHA256 `5a135dc500af82289ad1c9f57669860ed0d06e111c3dd126d3051d0bd6bfb5cf`，`integrity_check=ok`，`fund_nav_daily=245,656` 行，最新净值日 `2026-11-23`（与 3B-47 报告记录一致；3B-47 记录的原文件 SHA256 为 `385ce4a1...`，备份经 SQLite 复制后物理 SHA 不同属正常，逻辑内容一致）。
  - `data/backups/fund_agent_before_daily_pipeline_20261225_132813.db`：149 份额全量刷新前的备份（已包含 000001 单份额冒烟写入的 23 行，402,259,968 字节）。
- 库内基础规模：基金本体 120、份额 149（`lifecycle_status` 缺失/非终止 86、`terminated` 63）；既有其他备份未删除。

### 1.2 首次全量刷新（149 份额）与异常处理

- 单份额 000001 冒烟（13:27:48）：新增 23 行，净值行 245,656 → 245,679。
- 首次全量刷新（`scripts/daily_formal_pipeline.py --include-terminated --skip-forward --no-git --no-backup`，13:28:11–13:33:15）：
  - 请求 149 份额：`refreshed=143`、`already_present=1`（000001）、`rejected=3`（000005 / 000049 / 000091，数据源累计净值含 NaN 被解析器按 fail-closed 拒绝）、`failed=2`（020025 / 240021，终止份额，数据源返回 HTML 触发 `JSParseException`）。
  - `rows_written=63,226`，净值行 245,679 → 308,905，最新净值日 `2026-12-24`。
- 根因修复（不伪造数据）：000005 数据源含 83 条历史 `acc_nav=NaN`，库内对应位置为 NULL。`app/fund/ingest_user_funds/_impl.py` 增加 `_finite_or_none`，在默认取数函数中把 NaN/±Inf 归一为 `None`（缺失语义，不填 0）；`parse_nav_payload` 的 fail-closed 规则未放宽。
- 5 份额异常复跑（`--only-codes "000005,000049,000091,020025,240021" --include-terminated --skip-forward --skip-snapshots --skip-readiness --no-git --no-backup`，13:36:19–13:36:27）：
  - 000005 新增 23 行（至 2026-12-24，共 3,363 行）；000049 新增 2,265 行（至 2023-01-17，共 2,265 行）；000091 新增 1,742 行（至 2020-06-22，共 1,742 行）；`rows_written=4,030`。
  - 020025 / 240021 仍失败（数据源 HTML，0 行，未写入）。
- 幂等全量复跑（最终摘要来源，13:42:17–13:46:35，`--include-terminated --skip-forward --no-git --no-backup`）：
  - 请求 149：`already_present=147`、`failed=2`（020025 / 240021），`rows_written=0`；快照归档 `skipped=3`；就绪度 `blocked=5`；退出码 0。确认重复运行不重复写入。
- 性能修复：`UserFundIngestor` 新增 `skip_fingerprint: bool = False` 开关，批量刷新路径跳过逐份额 `db_fingerprint`（正式库上每次约 5.8 秒），默认行为保持不变；单份额调用仍返回真实指纹。

### 1.3 刷新后正式库状态

- `data/fund_agent.db`：413,810,688 字节（约 394.6 MiB），SHA256 `10654dcbeee0dae7891c5cfca86e34c7407b72f4094c08e2da1df0aa3f6fe6fe`，`integrity_check=ok`。
- `fund_nav_daily`：312,935 行（较刷新前 +67,279），最新净值日 `2026-12-24`；`2026-12-21`～`2026-12-24` 每日 85 只份额有净值。
- 特殊份额现状：000005 共 3,363 行（2013-03-08～2026-12-24）；000049 共 2,265 行（2013-03-19～2023-01-17）；000091 共 1,742 行（2013-05-09～2020-06-22）；020025、240021 仍 0 行（终止份额，数据源 HTML 失败，显式记录在 summary，未写入）。
- 数据只增不删：未删除旧指标版本/旧净值，未补造分红或成交数据，未用 0 填充缺失值。

### 1.4 判断快照归档（2026-12-25）

- 默认归档 3 份（只追加不覆盖，13:33:03～13:33:15）：
  - `reports/decision_snapshots/decision_snapshot_2026-12-25_single_001ff1da459c.json`（single / 001938）
  - `reports/decision_snapshots/decision_snapshot_2026-12-25_single_8e4511af8e55.json`（single / 000509）
  - `reports/decision_snapshots/decision_snapshot_2026-12-25_peer_group_46b0fb3ca4c9.json`（peer_group / active_equity|中证800）
- 2026-12-24 的 3 份既有快照保留不动。

## 2. 净值新鲜度口径修复

- 问题：`data_completeness_priority.py` 原逻辑对 `lag_days > 0` 即生成 P1 `data:nav_freshness`，而 `formal_readiness.py` 门槛为滞后 ≤ 5 天；刷新后滞后 1 天仍出现虚假 P1。
- 修复：新增共享常量 `NAV_FRESHNESS_MAX_LAG_DAYS = 5`；优先级清单仅在 `lag_days > 5` 时记 P1；`formal_readiness` 复用同一常量，避免两处口径漂移。

## 3. 正式决策就绪度复检（as_of 2026-12-25，只读）

- CLI：`scripts/audit_formal_readiness.py --as-of 2026-12-25 --format markdown|json`；结果 `status=blocked`、`ready_for_formal_investment=false`、阻塞项 **5 个**（刷新前 7 个）。
- 7 项检查结果：
  | 检查 | 结果 | 当前值 |
  | --- | --- | --- |
  | `gates_open` | 未通过 | 三门禁全部 False（`source=static_closed`，未改 `app/gates.py`） |
  | `nav_freshness` | **通过** | 最新净值 2026-12-24，滞后 1 天（阈值 ≤5） |
  | `validation_samples` | 未通过 | 已验证序列 0/3，可用窗口对 0 |
  | `stability_samples` | **通过** | 可用稳定序列 3/3，状态分布 `stable=3`（跨 12-24 / 12-25 快照） |
  | `peer_reliability` | 未通过 | high 可靠性同类组 0/28（blocked 7 / low 9 / medium 12 / high 0） |
  | `data_completeness_p1` | 未通过 | P1 项 3 个：`fee:purchase_redeem_coverage`、`audit:holding_period_structured_data`、`peer:reliability_blocked_low` |
  | `data_quality_non_ok` | 未通过 | 非 ok 记录 29 条 |
- 结论：净值新鲜度与跨日快照稳定性已达标，但**仍未达到正式投资条件**；验证样本需由后续真实净值自然积累，不能事后补造。

## 4. 每日流水线与 Windows 定时任务

- 入口：`scripts/daily_formal_pipeline.py`（可手动运行，亦可被计划任务调用）。
- 步骤：交易日判断（`trade_calendar`；超过日历最大日期时用工作日回退，非交易日跳过并退出 0）→ 备份正式库（仅保留本流水线 `daily_pipeline` 备份最近 3 份）→ 研究池净值增量刷新（默认排除 `terminated`，即 86 份额；`--include-terminated` 可刷新全部 149）→ 前瞻观察采集（5 只样本基金若当日 21:00 CST 后已采集则跳过）→ 默认快照归档（001938、000509、active_equity|中证800）→ 只读就绪度复检 → 写 `reports/daily_pipeline/daily_pipeline_<date>.json` 与 `latest.json`、追加 `logs/daily_pipeline.log` → 默认对 `data/forward_observation`、`reports/decision_snapshots`、`reports/daily_pipeline` 自动提交并尽力推送 origin / GitHub（`--no-git` 可关闭；GitHub 走 `127.0.0.1:7897` 代理，失败不使流水线失败）。
- 本次手动运行使用 `--skip-forward`（当时为下午，未到 21:00 后前瞻采集窗口）、`--no-git`、`--no-backup`；今晚 23:00 的计划任务将按默认流程执行前瞻采集与快照。
- 定时任务（Windows Task Scheduler）：
  - 名称：`JjAgentDailyPipeline`；触发：每天 23:00（`Next Run Time 2026-12-25 23:00:00`）；状态 `Ready`。
  - 动作：`D:\ymy\jj-agent\.venv\Scripts\python.exe D:\ymy\jj-agent\scripts\daily_formal_pipeline.py`。
  - 设置：`StartWhenAvailable=True`、`DisallowStartIfOnBatteries=False`、`StopIfGoingOnBatteries=False`、`ExecutionTimeLimit=PT3H`、`MultipleInstances=IgnoreNew`、`RunLevel=Limited`；`LogonType=Interactive`（非管理员无法注册 S4U，需用户已登录 Windows；如需注销后运行需管理员配置或存储密码）。
  - 注册脚本：`scripts/register_daily_task.ps1`；任务查询/设置证据：`reports/evidence/phase3B48_w1/scheduled_task.txt`、`scheduled_task_settings.txt`。
  - 选用 `python.exe` 而非 `pythonw.exe`：本机实测 `pythonw.exe` 通过 `Start-Process` 返回退出码不稳定（始终为 1），`python.exe` 退出码可被计划任务准确记录；任务执行时会出现约 5 分钟控制台窗口。
- 已知边界：`trade_calendar` 最大日期 2026-12-31，之后按工作日回退判断（节假日可能多归档快照，次日刷新会自然补齐，不影响历史值）；020025/240021 为终止份额且数据源 HTML，仍会每日记为 failed；默认流水线只刷 86 个非终止份额，终止份额需手动 `--include-terminated`。

## 5. 测试与证据

| 范围 | 结果 | 证据 |
| --- | --- | --- |
| 专项 + 关联回归（7 个测试文件：daily pipeline、3B-9.13 增量刷新、3B-9.9 前瞻观察、3B-46、3B-47、3B-29 API、3B-27 入口页） | **67 passed, 1 warning in 39.86s** | `reports/evidence/phase3B48_w1/targeted_tests.log` |
| 语法编译 `python -m compileall -q app scripts dashboard tests` | 退出码 0 | 本次执行记录 |
| 新增测试 | `tests/test_daily_formal_pipeline.py`（4 项：非交易日跳过、编排与失败摘要、`skip_fingerprint` 开关、NaN/Inf 清洗） | 同上 |
| 真实库历史流程记录 | `reports/evidence/phase3B48_w1/daily_pipeline.log`、`daily_pipeline_summary.json` | 同左 |
| 刷新前后库状态 | `db_before.json`、`db_after.json` | 同左 |
| 就绪度复检 | `readiness_after_w1.md`、`readiness_after_w1.json` | 同左 |
| 定时任务 | `scheduled_task.txt`、`scheduled_task_settings.txt` | 同左 |

- 说明：本步为授权维护/数据准备，未运行 24 分钟完整 pytest；若需要可按项目标准补跑完整 pytest。

## 6. 距离正式投资仍缺什么（诚实边界）

1. **门禁放行**：`app/gates.py` 保持静态关闭，本步未修改；后续需独立评审与人工复核。
2. **多窗口验证样本**：3 个判断序列 0/3 达标；需后续真实净值积累至少 20 条观察后重新评估，不能事后补造。
3. **数据完整性 P1（3 项）**：申赎费率覆盖（69/149 双覆盖，缺 80 份额）、持有期结构化规则缺失、同类组 blocked/low（16/28）；补录须有官方证据，不填 0、不伪造。
4. **同类组 high 可靠性**：当前 0/28，需补基准/成员证据后重审。
5. **数据质量非 ok 29 条**：需逐条核查（不得改数据抬等级）。

## 7. 文件清单

- 修改：`app/fund/ingest_user_funds/_impl.py`（`skip_fingerprint` 开关、NaN/Inf 归 None）、`app/fund_research_workbench/data_completeness_priority.py` 与 `formal_readiness.py`（共享新鲜度阈值 5 天）。
- 新增：`scripts/daily_formal_pipeline.py`、`scripts/register_daily_task.ps1`、`tests/test_daily_formal_pipeline.py`。
- 新增：`reports/daily_pipeline/daily_pipeline_2026-12-25.json`、`latest.json`；2026-12-25 三份判断快照；`reports/evidence/phase3B48_w1/`。
- 修改：`reports/non_technical_user_guide.md`（路径 H 与授权写入/定时任务说明）、`CHANGELOG.md`。
- 正式库：`data/fund_agent.db` 已按授权增量刷新（gitignore，不纳入 Git）；备份位于 `data/backups/fund_agent_before_daily_pipeline_*.db`（gitignore）。
