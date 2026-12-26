# 非技术用户操作指南（场外基金研究沙盒）

> 适用版本：阶段 3B-27 完成后的研究沙盒。本系统仅用于历史数据研究、筛选对比、回测与风险观察，**不构成任何正式投资建议**，三项业务门禁保持关闭，不接入支付宝或任何交易接口。

## 1. 启动系统（只需一次）

1. 打开 Windows 开始菜单，搜索并打开 **PowerShell**。
2. 依次输入下面两行命令（每行回车一次）：

```powershell
cd D:\ymy\jj-agent
.venv\Scripts\python.exe -m streamlit run dashboard/app.py
```

3. 浏览器会自动打开 `http://localhost:8501`（如未自动打开，请手动输入该地址）。
4. 左侧边栏是页面导航，页面 6～13 为本指南主要使用的功能页。

## 2. 页面导航

- **页面 6 场外基金回测**：选择基金、设置区间与费率，运行回测，查看确认流水/被拒订单/分红，并下载 Markdown/HTML/CSV 报告；支持持有期锁定/滚动持有与年度管理费/托管费显式核对。
- **页面 7 基金筛选与对比**：按条件筛选研究池、查看单只基金详情、生成不依赖持仓的研究判断卡（展示置信度证据分解）与批量判断摘要（按代码或按同类组自动，整组摘要展示同类组划分可靠性）、同组多基金对比；只过滤不排序、不生成正式排名。
- **页面 8 多基金组合定投回测**：多基金共享初始现金池，按计划定投/单笔申购，查看分基金拆解、年度费率核对与报告下载。
- **页面 9 每日研究日报**：选择报告日期，可选填写 1 只单基金 / 2-10 只同组研究判断代码，或直接填写同类组 `peer_key` 自动整组判断，点击“生成每日研究日报”，可勾选同时归档到 `reports/daily_research`（拒绝覆盖），查看数据库汇总、前瞻观察新增与滞后、研究判断摘要，下载 Markdown/JSON。
- **页面 10 历史研究日报**：输入历史日报目录，加载列表，查看某日日报或选择两个日期对比数据/前瞻摘要变化。
- **页面 11 持仓偏离与风险预警**：只读选择组合（或手工粘贴持仓 JSON），可选粘贴指标/目标权重 JSON，设置阈值后点击“评估风险预警”，查看事件与下载 Markdown/JSON。
- **页面 12 用户配置**：设置风险偏好、投资期限、可接受回撤、自选基金与风险预警默认阈值，保存后形成独立配置与历史记录。
- **页面 13 研究入口与使用指南**：集中查看三项业务门禁状态、页面 6～12 导航、常用操作路径、只读 API 端点与数据安全说明；可按代码/同类组 peer_key 读取研究判断速览，也可展开可整组判断的同类组列表直接选择；勾选“显示历史判断快照列表（只读）”可查看稳定性汇总、单份详情（可选后续净值观察与多窗口摘要）与两份对比；点击“读取数据完整性优先级”可查看 P1/P2/P3 缺口优先级；点击“读取正式决策就绪度”可查看 7 项就绪检查与阻塞原因（不打开门禁）。原 23:00 前瞻定时任务已删除，当前前瞻观察仅手动运行 runner。

## 3. 常见操作路径

### 路径 A：查看今天的研究日报
1. 进入页面 9。
2. 确认“报告日期”与“前瞻观察目录（只读）”后点击“生成每日研究日报”。
3. 页面展示日报内容；点击“下载 Markdown 日报”或“下载 JSON 日报”保存到本地。

### 路径 B：对比两天日报
1. 先将两份日报 JSON/Markdown 放入同一历史日报目录（默认 `reports/daily_research`）。
2. 进入页面 10，点击“加载历史列表”。
3. 选择“对比日期 A”和“对比日期 B”，点击“对比两份日报”，查看数据摘要变化与前瞻摘要变化。

### 路径 C：检查持仓风险
1. 进入页面 11。
2. 若已有组合，选择组合；没有组合时在“手工持仓 JSON”填入类似：
   `[{"fund_code":"000001","weight":0.5},{"fund_code":"000051","weight":0.3}]`
3. 如有风险指标，可在“风险指标 JSON”填入 `max_drawdown`、`annualized_volatility`、`latest_nav_date`；缺失项会显式标记 missing，不填 0。
4. 调整阈值后点击“评估风险预警”，查看事件并下载结果。

### 路径 D：保存个人研究参数
1. 进入页面 12。
2. 选择风险偏好，填写投资期限、可接受最大回撤、自选基金代码（6 位数字，逗号分隔）及风险预警阈值。
3. 点击“保存配置”；配置只写入 `data/user_config/current.json` 与只追加的 `data/user_config/history.jsonl`，不写入正式数据库。

### 路径 E：归档与对比历史研究判断（3B-44～3B-45 基础能力）
1. 归档单只基金判断快照（只追加、拒绝覆盖，不写数据库）：
   `PYTHONUTF8=1 .venv\Scripts\python.exe scripts/archive_decision_snapshot.py --date 2026-12-24 --code 001938`
2. 归档同类组整组判断快照：
   `PYTHONUTF8=1 .venv\Scripts\python.exe scripts/archive_decision_snapshot.py --date 2026-12-24 --peer-key "active_equity|中证800"`
3. 手动批量归档（重复跳过、不恢复定时任务）：
   `PYTHONUTF8=1 .venv\Scripts\python.exe scripts/archive_daily_decision_snapshots.py --date 2026-12-24 --code 001938 --peer-groups`
4. 只读查看历史快照/对比/稳定性（API，需先启动 `uvicorn app.main:app --host 127.0.0.1 --port 8000`）：
   - `GET /api/fund-research/decision-snapshots`（列表）
   - `GET /api/fund-research/decision-snapshots/{snapshot_id}?include_validation=true`（详情 + 快照日后实际净值描述性观察）
   - `GET /api/fund-research/decision-snapshots/compare?left_id=...&right_id=...`（档位/置信度/风险限制/缺失指标变化）
   - `GET /api/fund-research/decision-snapshots/stability`（按类型/key 分组稳定性汇总，单快照返回 `insufficient_history`）
5. 页面 13 勾选“显示历史判断快照列表（只读）”可直接查看稳定性汇总、单份详情与两份对比。
6. 说明：历史快照默认存放在 `reports/decision_snapshots`；置信度分解仅说明证据充分度，同类组可靠性分 `blocked/low/medium/high`；后续净值观察不足 20 条时返回 `insufficient_horizon`，不推测判断有效性；稳定性汇总对“档位/置信度变化但无证据变化”标记待解释。

### 路径 F：多窗口后续验证与数据完整性优先级（3B-46）
1. 快照详情 `GET /api/fund-research/decision-snapshots/{snapshot_id}?include_validation=true` 除原有 `nav_validation` 外，还返回 `nav_validation_windows`：按快照日后首个 20/60/120 条有效净值分别计算描述性变化与回撤；不足窗口显示 `insufficient_horizon`，部分窗口可用显示 `partial_descriptive`。
2. 只读优先级 API：`GET /api/fund-research/data-completeness-priorities`，汇总 P1/P2/P3 清单（净值新鲜度滞后、同类组可靠性 blocked/low、费率/持有期缺口、快照历史不足等）。
3. 命令行查看/导出：
   `PYTHONUTF8=1 .venv\Scripts\python.exe scripts/audit_completeness_priorities.py --format markdown`
   （可加 `--out-dir 目录` 导出 `completeness_priorities.md/.json`，拒绝覆盖）
4. 页面 13 点击“读取数据完整性优先级”直接查看。
5. 说明：优先级仅用于排定数据核查/补证顺序，不自动写入正式库、不伪造数据、不填 0；P1 不代表正式投资建议。

### 路径 G：正式决策就绪度审计（3B-47，只读）
1. API：`GET /api/fund-research/formal-readiness`，返回 7 项检查：三门禁开启、净值新鲜度（≤5 天）、多窗口验证样本、跨日快照稳定性、high 可靠性同类组、数据完整性 P1 清零、数据质量非 ok 清零；当前任一项不满足即 `status=blocked`、`ready_for_formal_investment=false`。
2. CLI：
   `PYTHONUTF8=1 .venv\Scripts\python.exe scripts\audit_formal_readiness.py --format markdown`
   （可加 `--out-dir 目录` 导出 `formal_readiness.md/.json`，拒绝覆盖）
3. 页面 13 点击“读取正式决策就绪度”查看检查清单与阻塞原因。
4. 说明：本审计只评估证据是否满足预设就绪条件，**不修改 `app/gates.py` 静态门禁、不自动补数、不输出正式投资建议或交易指令**；即使全部通过仍需人工复核并单独评审门禁放行。

### 路径 H：每日收盘数据流水线与定时任务（W1，授权写入）
1. 每天 **09:00** 由 Windows 计划任务 `JjAgentDailyPipeline` 自动执行 `scripts/daily_formal_pipeline.py --previous-day`：逻辑取前一日；若前一日是交易日则备份正式库 → 研究池非终止份额净值增量刷新（保留历史值）→ 5 只样本基金前瞻观察采集（该逻辑日 21:00 后未采集时）→ 归档默认判断快照（001938、000509、active_equity|中证800，快照日期为前一交易日）→ 只读复核正式决策就绪度 → 写 `reports/daily_pipeline/` 摘要并尽力提交推送；前一日为非交易日（周末/节假日）则自动跳过并退出 0。
2. 手动运行（定时任务等价）：`PYTHONUTF8=1 .venv\Scripts\python.exe scripts\daily_formal_pipeline.py --previous-day`；如需指定日期用 `--date YYYY-MM-DD`（与 `--previous-day` 互斥）；`--include-terminated` 可刷新全部 149 份额；`--skip-forward` / `--skip-snapshots` / `--no-git` 等用于单步排障。
3. 日志：`logs/daily_pipeline.log`；最近摘要：`reports/daily_pipeline/latest.json`；每日备份保留最近 3 份于 `data/backups/fund_agent_before_daily_pipeline_*.db`。
4. 重新注册任务：`powershell -ExecutionPolicy Bypass -File scripts/register_daily_task.ps1`（非交易日自动跳过并退出 0；失败按份额显式记录，不伪造数据、不填 0）。
5. 说明：该流水线不修改 `app/gates.py`，不改变研究沙盒标识；页面与 API 对正式库仍只读。

## 4. 数据与安全说明

- 页面与 API 对正式数据库 `data/fund_agent.db` 全程只读打开（SQLite URI `?mode=ro`）；页面 12 仅写独立用户配置目录；唯一授权写入路径为 `scripts/daily_formal_pipeline.py`（执行前备份、单份额事务、历史值保护，授权日期 2026-12-25）。
- 数据缺失、费率缺失或规则缺失时系统会明确提示或阻断（fail-closed），不会填默认 0 或伪造数据。
- 所有页面与输出带 `research_only=True`、`is_formal_advice=False` 研究沙盒标识；三项业务门禁保持关闭。
- 原 Antigravity 23:00 前瞻采集任务已删除；现由 Windows 计划任务 `JjAgentDailyPipeline` 每天 09:00 以 `--previous-day` 统一执行前一交易日的数据刷新、前瞻观察与快照归档（Interactive only，需用户已登录 Windows；周末/节假日自动跳过）。
- 研究判断历史快照只追加不覆盖；历史快照只用于稳定性与变化追踪，不构成正式投资建议或交易指令。

## 5. 常见问题

1. **页面提示缺少费率/持有期/年度费率**：说明库内该基金缺少对应规则，页面不会自动假设；可在回测页显式输入持有期规则或查看缺失提示，年度费率缺失会显示 N/A。
2. **页面 9 生成较慢**：前瞻 registry 约 70MB，首次读取约 1 秒，属正常。
3. **组合列表为空**：正式库组合表当前可能没有记录，可在页面 11 使用手工持仓 JSON，或按项目原有组合管理流程自行维护组合表。
4. **端口被占用**：关闭已打开的其他 Streamlit 窗口，或在启动命令末尾追加 `--server.port 8502` 换端口。
