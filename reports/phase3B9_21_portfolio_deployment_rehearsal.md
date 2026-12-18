# 阶段 3B-9.21 组合工作台正式数据库迁移演练与部署准备

- 执行日期：2026-12-18（Asia/Shanghai）
- 基线提交：`89c522f4d488d34aaa3217980f2146fee3145f77`
- 范围：**只在正式数据库的隔离副本上完成组合表迁移、幂等/失败回滚、备份恢复、工作台 CRUD/CSV/快照/分析全流程、Streamlit 两种入口真实启动验收。** 不执行正式数据库迁移，不修改正式库/基金数据/前瞻资产/门禁/DSH 23:00 定时任务。
- 结论：**副本迁移成功且幂等；注入失败后目标库完整回滚、字节与迁移前一致；原 55 张表逐表内容哈希一致；工作台完整演练 `ALL_STEPS_OK`；直接页面入口与旧 `dashboard/app.py` 入口均真实启动并通过 Playwright 验证；完整 pytest `4802 passed, 1 warning in 1253.69s (0:20:53)`，0 failed、0 skipped、exit 0；正式库前后指纹完全一致。**
- 演练中发现并修复的缺陷：`ensure_portfolio_schema()` 原用 `executescript` 直接执行 SQL，**SQL 中途失败不会原子回滚**（实测留下 4 张组合表 + 1 张半成品表），且 `changed` 永远返回 True。已改为显式 `BEGIN IMMEDIATE … COMMIT` 事务 + 幂等检测；CLI 在迁移异常时用已验证备份兜底恢复。该修复只影响迁移函数与 CLI，不改组合表结构/组合分析算法/工作台页面/API。

## 1. 迁移方案核实（实际代码，不只是文档）

核对了 `app/portfolio/migration.py`、`app/portfolio/migration_cli.py`、`app/portfolio/store.py`、`app/portfolio/analysis.py`、`dashboard/pages/5_组合分析.py`、`reports/phase3B9_19_1_migration_safety.md`。

### 1.1 组合表结构（`migrations/phase3b9_19_portfolio.sql`，未改动）

| 表 | 关键列 | 约束/索引/外键 |
|---|---|---|
| `portfolio` | portfolio_id PK AUTOINCREMENT、portfolio_name NOT NULL、currency NOT NULL DEFAULT 'CNY'、created_at、updated_at | — |
| `portfolio_holding` | holding_id PK、portfolio_id NOT NULL、fund_code、fund_name、share_code、shares、market_value、cost_amount、cost_nav、purchase_date、redeem_fee_rate、recorded_at、fund_id、share_class_id、match_status DEFAULT 'unmatched'、match_reason | 8 个 CHECK（fund_code/share_code 6 位数字 GLOB、shares/market_value/cost_amount≥0、cost_nav>0、redeem_fee_rate 0–1、shares/market_value 至少一项非空）；FK portfolio_id→portfolio(portfolio_id) ON DELETE CASCADE；索引 `idx_portfolio_holding_portfolio(portfolio_id)`、`idx_portfolio_holding_fund(fund_code, share_code)` |
| `portfolio_snapshot` | snapshot_id PK、portfolio_id NOT NULL、snapshot_date NOT NULL、note、created_at | FK portfolio_id→portfolio ON DELETE CASCADE；索引 `idx_portfolio_snapshot_portfolio(portfolio_id, snapshot_date)` |
| `portfolio_snapshot_holding` | snapshot_holding_id PK、snapshot_id NOT NULL、original_holding_id、fund_code、fund_name、share_code、shares、market_value、cost_amount、cost_nav、purchase_date、redeem_fee_rate、recorded_at、fund_id、share_class_id、match_status、match_reason | 6 个 CHECK（份额/市值/成本非负、成本净值>0、费率0–1、份额与市值至少一项）；FK snapshot_id→portfolio_snapshot ON DELETE CASCADE；索引 `idx_portfolio_snapshot_holding_snapshot(snapshot_id)` |

全部 `CREATE TABLE/INDEX IF NOT EXISTS`，只增 4 张新表，不 ALTER/DROP/UPDATE 任何原有表。

### 1.2 迁移/备份/恢复实际流程与安全保护

- `ensure_portfolio_schema(db_path)`：必须显式路径（`None`/空字符串抛 `PortfolioMigrationError`）；本轮修复后先检查 4 张组合表是否已存在：全部存在 → 返回 `changed=False, already_initialized=True` 不写库；否则显式 `BEGIN IMMEDIATE; <迁移 SQL>; COMMIT;` 执行，中途任何 SQL 失败由 `get_connection` 异常回滚，不留下半成品表；返回 `changed=True, already_initialized=False` 与各表行数。拒绝迁移 SQL 自带 BEGIN。
- `migration_cli --apply --db PATH`：无默认 `--db`；未提供或指向配置的正式库（含相对/规范化/硬链接/junction 等别名，`Path.resolve` + `os.path.samefile`）→ 退出码 2 拒绝；先 `create_verified_backup` 复制备份（`<db>.portfolio_backup_<时间戳>`）并用 `verify_backup_file` 校验存在/非空/SQLite 文件头/只读打开/`PRAGMA integrity_check=ok`；验证失败拒绝迁移；迁移抛 `sqlite3.Error` 时调用新增 `restore_verified_backup` 把已验证备份复制回目标并再次校验（兜底恢复）；成功输出 `backup_verified=true`。
- `migration_cli --check`：只读（SQLite `mode=ro`）；`store._conn` 在组合表缺失时抛 `PortfolioSchemaMissingError`，页面显示未初始化提示，不自动迁移。
- 工作台页面源码不含 `init_db(`/`ensure_portfolio_schema`/迁移调用；旧 `dashboard/app.py` 保留原有 `init_db()`（ETF 基础表，不创建组合表），本轮未修改。

## 2. 正式库隔离副本建立（SQLite 官方 backup API）

- 只读打开正式库 `data/fund_agent.db`（`file:…?mode=ro`，`PRAGMA temp_store=MEMORY`），用 `src.backup(dst)` 复制到独立演练目录 `logs/b921_rehearsal/rehearsal_copy.db`（`logs/` 在 .gitignore，不提交副本）；后续所有迁移/CRUD/页面/冒烟只针对该副本与临时 SQLite。
- 副本初始状态：大小 401,461,248 字节，SHA256 `401e1904fa248f70bef981e08ea6b28e21c11eb31cb76f5c9eb9f926853c6348`，integrity `ok`，55 张表，无 `portfolio*` 表，`fund_nav_daily` 245,656 行、最大净值日期 2026-11-23。

## 3. 正式库迁移前只读快照（`formal_before.json`）

| 项目 | 迁移前（只读） |
|---|---|
| 正式库 SHA256 | `e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b` |
| 文件大小 | 401,461,248 字节 |
| mtime_ns | 1796087364436571000 |
| integrity_check | ok |
| 表数量 / 索引数量 / 触发器 / 视图 | 55 / 133 / 0 / 0 |
| 组合表是否存在 | 无（`portfolio_tables_present=[]`） |
| 关键基金表行数 | `fund_master` 120、`fund_share_classes` 149、`fund_nav_daily` 245,656（net_value 214,466；money_yield 31,190）、`fund_aum_history` 683、`fund_fee_rules` 90、`fund_subscription_status` 12 |
| 基金净值最大日期 | 2026-11-23（net_value 2001-12-18~2026-11-23；money_yield 2013-03-25~2026-11-23） |
| 前瞻 registry SHA256 | `c01499f125fb6446ef410412716e7071d8c8ae996f2f7df8b243ef8187601dda` |
| 响应归档 | 62 个文件，集合哈希 `e00902b25f4dabe3d41241d92938b787cfd568d82427b52112b957c695698` |

完整 55 张表的列定义、建表 SQL、索引清单、行数见 `reports/evidence/phase3B9_21/formal_before.json`。

## 4. 副本迁移结果与前后对比

执行（只针对副本）：

```
.\.venv\Scripts\python.exe -m app.portfolio.migration_cli --apply --db logs\b921_rehearsal\rehearsal_copy.db --backup-dir logs\b921_rehearsal\backups
```

输出：exit 0，`backup_verified=true`、`backup_integrity_check=ok`、`changed=true`、`already_initialized=false`、四张表行数均为 0，备份文件 `rehearsal_copy.db.portfolio_backup_20261218_112414_673123`（输出见 `migration_apply_1.json`）。

### 4.1 结构对比

| 项目 | 迁移前副本 | 迁移后副本 |
|---|---|---|
| 表数量 | 55 | **59**（新增 `portfolio`、`portfolio_holding`、`portfolio_snapshot`、`portfolio_snapshot_holding`） |
| 组合索引 | 0 | 4 个：`idx_portfolio_holding_fund`、`idx_portfolio_holding_portfolio`、`idx_portfolio_snapshot_holding_snapshot`、`idx_portfolio_snapshot_portfolio` |
| 组合外键 | 0 | 3 个：`portfolio_holding.portfolio_id→portfolio.portfolio_id ON DELETE CASCADE`、`portfolio_snapshot.portfolio_id→portfolio.portfolio_id ON DELETE CASCADE`、`portfolio_snapshot_holding.snapshot_id→portfolio_snapshot.snapshot_id ON DELETE CASCADE` |
| CHECK 约束 | — | `portfolio_holding` 8 个、`portfolio_snapshot_holding` 6 个（测试验证非法代码/负市值/无主组合插入被拒绝，删组合级联清理持仓/快照/快照持仓） |
| `PRAGMA foreign_key_check` | 空 | 空 |
| `PRAGMA integrity_check` | ok | ok |
| 原有 55 张表结构 | 基线 | **逐表 SQL 与列定义完全一致（0 差异）** |
| 原有索引 | 133 | 133 个原有索引未变，仅新增 4 个组合索引 |

### 4.2 关键表数据对比

- 迁移后原有 55 张表行数全部与迁移前一致（0 差异），`fund_nav_daily` 仍 245,656 行、最大净值日期仍 2026-11-23。
- 逐表内容哈希对比：对原 55 张表按 `ORDER BY rowid` 计算全部行内容的 SHA256，迁移前备份与迁移后副本 **55/55 完全一致，0 差异**（`compare_and_idempotent.log`）。
- 组合表迁移后（工作台演练前）四表行数均为 0，无任何基金数据被复制或改写。

## 5. 备份与恢复结果

- CLI `--apply` 生成的备份 `rehearsal_copy.db.portfolio_backup_20261218_112414_673123` 经 `verify_backup_file`：存在、SQLite 文件头、只读可打开、`integrity_check=ok`。
- 实际恢复验证：把该迁移前备份复制为 `logs/b921_rehearsal/restored_from_backup.db`，其 SHA256 `401e1904fa248f70bef981e08ea6b28e21c11eb31cb76f5c9eb9f926853c6348` 与备份及迁移前副本完全一致；恢复库 `integrity_check=ok`、55 张表、无 `portfolio*` 表、`fund_nav_daily` 245,656 行、最大日期 2026-11-23（`failure_rollback_probe.log`）。
- 失败恢复演练：把未迁移副本复制为 `failure_probe_copy.db`，注入迁移 SQL 中途失败（在正确迁移 SQL 后追加一个建表语句 + 非法 SQL），经 `--apply` 等价流程：
  - 迁移抛 `OperationalError`；
  - 目标库显式事务回滚 + 已验证备份兜底恢复；
  - 恢复后 SHA256 与失败前完全一致（`401e1904…`），`integrity_check=ok`，55 张表，**没有任何 `portfolio*` 或半成品 `migration_probe_partial` 表**。
  - 说明：修复前同一探针实测会留下 `portfolio`、`portfolio_holding`、`portfolio_snapshot`、`portfolio_snapshot_holding`、`broken_sql` 5 张表（`logs/b921_rehearsal/03_atomicity_probe.py`），这是本轮修复的缺陷证据；修复后专项测试 `test_ensure_portfolio_schema_is_atomic_on_mid_sql_failure` 与 `test_cli_apply_failure_restores_backup_and_target_is_unchanged` 均验证失败后无任何半成品表且字节不变。

## 6. 迁移幂等性测试

对已迁移副本再次执行相同 `--apply --db … --backup-dir …`：

- exit 0；输出 `changed=false`、`already_initialized=true`；四张表行数仍均为 0；
- 二次迁移前后副本文件 SHA256 完全一致（字节未变），表数量仍 59，`integrity_check=ok`；
- CLI 仍会为二次执行创建一份新的已验证备份（预期：每次 `--apply` 都先备份），不修改目标库；
- 专项 `test_ensure_portfolio_schema_idempotent_reports_changed` 验证在已有组合数据（1 条组合）时二次调用 `changed=False`、表集合与文件字节不变、数据保留。

## 7. 工作台完整演练（迁移后的隔离副本，真实 Streamlit `AppTest` 驱动页面）

脚本 `07_workbench_rehearsal.py` 用 `AppTest.from_file("dashboard/pages/5_组合分析.py")` 将页面数据库 settings 指向迁移后的副本 `rehearsal_copy.db`（正式库未连接写入），逐步执行并断言，日志 `workbench_rehearsal.log`（末行 `ALL_STEPS_OK`），结构化结果 `workbench_rehearsal_result.json`：

1. **初始空状态**：副本无组合，页面显示空引导（portfolios=0）。
2. **创建测试组合**：页面表单创建 `3B-9.21 演练组合（模拟持仓）`，币种 CNY，portfolio_id=1。
3. **表单添加 4 只不同类型真实基金**（模拟持仓，非真实账户）：
   - `110020` 易方达沪深300ETF联接（指数型）21,178.75 份，市值 35,000；
   - `110022` 易方达消费行业股票（股票型）6,644.52 份，市值 20,000；
   - `000015` 华夏纯债债券（债券型）12,488.29 份，市值 20,000；
   - `000001` 华夏成长混合（混合型）7,142.86 份，市值 10,000；
   4 条全部 `match_status=matched`（真实主数据匹配，未伪造）。
4. **CSV 模板下载**：页面存在“下载 CSV 模板”按钮（`pf_csv_template_download`）；模板列为 `fund_code,fund_name,share_code,shares,market_value,cost_amount,cost_nav,purchase_date,redeem_fee_rate,recorded_at`。
5. **合法 CSV 预览与确认导入**：上传 `legal_holdings.csv`（`000051` 华夏沪深300ETF联接，市值 25,000）→ 页面显示“待导入预览”与“确认导入 1 条持仓（原子提交）”，未确认前持仓仍为 4 条；点击确认后持仓 5 条，`000051` 出现并匹配成功。
6. **含错误行 CSV 整批拦截**：上传含合法行 `000198` + 错误行 `BAD` 的 CSV → 页面显示错误、不出现确认导入按钮；持仓仍 5 条，`BAD` 未写入、合法行 `000198` 也未被写入（整批拦截，无部分成功）。
7. **修改组合名称和币种**：页面保存后 `portfolio_name="3B-9.21 演练组合（模拟持仓·已更新）"`、`currency="USD"`。
8. **创建快照 A**（修改前）：`snapshot_date=2026-11-18`，note `演练快照A（修改前）`，5 条持仓。
9. **修改持仓**：`110020` 市值 35,000→38,000（页面编辑表单提交后数据库生效）。
10. **删除持仓二次确认**：点击 `000051` 删除 → 仅进入确认状态（持仓仍 5 条，页面显示确认提示）；点击确认后删除成功，持仓 4 条（`110020`、`110022`、`000015`、`000001`）。
11. **创建快照 B**（修改后）：`snapshot_date=2026-12-18`，note `演练快照B（修改后）`，4 条持仓。
12. **快照比较**：页面显示“比较两个历史快照的持仓变化”，差异状态：`110020=变更`、`000051=移除`、`110022/000015/000001=未变`。
13. **快照不被当前修改污染**：再次把当前 `110020` 市值改为 40,000 后，快照 A 中 `110020` 仍 35,000、快照 B 仍 38,000、当前为 40,000。
14. **组合结构与分析展示**：最终页面指标 `组合总市值（元）=90,000.00`、已知市值覆盖率 100.00%、最大单只权重 44.44%、前三大集中度 88.89%、近1月 -0.49%、近3月 -7.12%、近6月 -6.89%、近12月 -7.35%、累计收益（回溯）118.78%、年化收益 5.88%、年化波动率 13.72%、最大回撤 30.37%、下行风险 10.57%、最差区间 2015-06-12~2016-01-28；页面文案检查全部通过：`静态权重回溯，不代表真实账户历史收益。`、`收益相关性不等于底层股票持仓重叠`、`压力测试是静态假设情景，不是收益预测。`、相关系数矩阵、单基金 -5/-10/-20% 压力情景、股票型/指数型同步 -10% 情景、历史快照区域均存在。
15. **最终副本状态**：59 张表，组合 1、当前持仓 4、快照 2、快照持仓 9（快照 A 5 + 快照 B 4），integrity ok；副本最终 SHA256 `3369730dea542613de8ab25766727b03a6e1a321d4ddd3dd737edf833305f00b`，大小 401,489,920 字节。

> 说明：演练中曾因脚本自身两次小错误（日志函数参数冲突、断言把 metric 标签当成文本）在副本上产生过残留数据；已从迁移前备份重建干净副本、重新执行 `--apply` 并完整重跑，最终结果以 `ALL_STEPS_OK` 这轮为准。

## 8. Streamlit 实际启动证据与两种部署入口

### 8.1 直接启动 `dashboard/pages/5_组合分析.py`（隔离包装入口，数据库指向迁移后副本）

- 包装入口 `smoke_entry.py` 仅将 settings 数据库替换为 `logs/b921_rehearsal/rehearsal_copy.db` 后 `runpy.run_path` 执行页面脚本；未修改页面代码。
- 启动：`.\.venv\Scripts\python.exe -m streamlit run logs\b921_rehearsal\smoke_entry.py --server.headless true --server.port 8771 --server.address 127.0.0.1 --browser.gatherUsageStats false`
- 启动日志：`Uvicorn server started on 127.0.0.1:8771`；`GET /_stcore/health` → **200 ok**（`streamlit_direct_page.log`）。
- 系统 Python Playwright 1.62 headless Chromium 访问：`title=True`、`stException=0`；页面文本包含“3B-9.21 演练组合”“110020”“历史快照”“静态权重回溯”；截图 `streamlit_direct_page_top.png`（`streamlit_direct_page.log` / `streamlit_direct_playwright.log`）。
- **重启验证**：停止 8771 进程（确认端口无监听），重新用同一命令启动 → health 200 ok；再次 Playwright 访问 `title=True`、`stException=0`，演练组合/110020/历史快照仍在（`000051` 已在演练中删除，不在当前持仓是预期）；重启前后副本数据库状态（组合、持仓、快照、integrity、表数）规范化比较完全一致，`RESTART_STATE_IDENTICAL_AFTER_JSON_NORMALIZATION True`（`before_restart_state.json` / `after_restart_state.json` / `restart_persistence_check.log`）。重启前后副本 SHA256 保持 `3369730d…` 未变。

### 8.2 通过现有 `dashboard/app.py` 启动

- 因不能修改旧入口，构造隔离运行目录 `logs/b921_rehearsal/`：主包装 `smoke_legacy_entry.py` 仅把数据库 settings 指向副本后用 `dataclasses.replace(settings, database_path=副本)` 保留所有设置字段，`runpy.run_path` 执行**原样复制的 `dashboard/app.py`**；并在主脚本同级 `pages/5_组合分析.py` 放入页面转发副本（让 Streamlit 自动发现页面导航；原页面文件未改）。
- 启动：`streamlit run logs\b921_rehearsal\smoke_legacy_entry.py --server.headless true --server.port 8772 --server.address 127.0.0.1 --browser.gatherUsageStats false` → `Uvicorn server started on 127.0.0.1:8772`，health **200 ok**（`streamlit_legacy_entry.log`）。
- Playwright 访问：首页 `stException=0`、标题“A股基金量化分析 Agent · 阶段1B”正常；侧边栏出现“组合分析”导航链接；点击后进入“场外基金组合分析工作台”，`stException=0`，显示演练组合、持仓 110020、静态权重回溯警示、相关系数矩阵、压力测试、历史快照（`streamlit_legacy_playwright.log`、`streamlit_legacy_portfolio_text.txt`、截图 `streamlit_legacy_entry_home.png` / `streamlit_legacy_entry_portfolio.png`）。
- **两种入口的初始化行为与安全差异**：
  - 直接页面入口（`streamlit run dashboard/pages/5_组合分析.py` 或经包装指向该页）：只读取组合表/基金数据；页面自身**不调用 `init_db()`、不调用迁移**；组合表不存在时显示“尚未初始化”安全提示。
  - 旧入口 `dashboard/app.py`：入口第 26 行原有 `init_db()` 会被执行（并 `setup_logging("dashboard.log")`）；`init_db()` 只负责 ETF/回测等既有基础表（幂等 CREATE/补列），**不会创建组合表**。本轮未修改该既有初始化逻辑；包装运行前后演练副本 SHA256 仍为 `3369730d…`、表数 59、组合行数 1（未被改写）。如要求运行期间绝对不执行任何 init_db，应使用直接页面入口。
- 两种入口的 Streamlit 进程在验证完成后均已停止，端口 8771/8772 无监听；`logs/b921_rehearsal/` 为 gitignore 目录，未提交。

截图：

![直接页面入口](<D:/ymy/jj-agent/reports/evidence/phase3B9_21/streamlit_direct_page_top.png>)
![旧入口首页与组合分析导航](<D:/ymy/jj-agent/reports/evidence/phase3B9_21/streamlit_legacy_entry_home.png>)
![旧入口导航后的组合工作台](<D:/ymy/jj-agent/reports/evidence/phase3B9_21/streamlit_legacy_entry_portfolio.png>)

## 9. 专项测试与完整 pytest

新增 `tests/test_3b9_21_migration_rehearsal.py`（6 项，全部 tmp_path 临时 SQLite，不连接正式库）：

1. `ensure_portfolio_schema` SQL 中途失败原子回滚：失败后无任何半成品表、原数据与文件字节不变；恢复正确 SQL 后可迁移。
2. 幂等：首次 `changed=True/already_initialized=False`；已有数据时二次 `changed=False/already_initialized=True`、表集合与文件字节不变、数据保留。
3. CLI `--apply` 迁移失败：退出码非零、输出含 `error`、目标库字节与 seed 数据不变且无半成品表；备份存在可验证，复制恢复后 SHA256 一致、integrity ok、seed 数据一致。
4. CLI `--apply` 成功后再执行：第一次 `changed=True/backup_verified=True`、备份 SHA 等于迁移前、原 seed 数据保留；第二次 `changed=False`、目标文件字节不变、产生第二份备份。
5. 迁移后 `--check` 只读（退出码 0、`initialized=True`、文件 SHA 不变）。
6. 组合表外键与 CHECK：非法基金代码/负市值/无主组合被拒绝；删除组合级联清理持仓、快照、快照持仓。

结果（`D:\ymy\jj-agent`，`PYTHONUTF8=1`，`.\.venv\Scripts\python.exe -m pytest … -q -p no:cacheprovider`）：

| 范围 | 结果 | 日志 |
|---|---|---|
| 新增迁移演练专项（修复前 RED） | 4 failed, 2 passed（原子性失败/半成品表、`already_initialized` 缺失、CLI 失败未恢复目标、二次 `changed` 仍 True） | `red_new_tests.log` |
| 新增迁移演练专项（修复后） | **6 passed in 11.55s**，exit 0 | `green_new_tests.log` |
| 组合/迁移安全/工作台/演练专项联合回归 | **49 passed, 1 warning in 51.07s**，exit 0 | `related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **4802 passed, 1 warning in 1253.69s (0:20:53)**；failed=0、skipped=0、deselected=0，exit 0 | `full_pytest.log` |

完整测试唯一 warning 为既有 Starlette/httpx 弃用提示。

## 10. 正式数据库未被修改的证据

正式库只读快照前后整对象比较 **完全一致**（`FORMAL_SNAPSHOT_IDENTICAL True`）：

| 项目 | 迁移前（`formal_before.json`） | 演练后（`formal_after.json`） |
|---|---|---|
| SHA256 | `e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b` | 同左 |
| 大小 | 401,461,248 字节 | 同左 |
| mtime_ns | 1796087364436571000 | 同左 |
| integrity_check | ok | ok |
| 表数量 / 索引数量 | 55 / 133 | 55 / 133 |
| 组合表 | 无 | **无（`portfolio_tables_present=[]`）** |
| `fund_nav_daily` 行数 / 最大日期 | 245,656 / 2026-11-23 | 245,656 / 2026-11-23 |
| 所有表行数 | 基线 | 完全相同（0 差异） |
| 前瞻 registry SHA256 | `c01499f125fb6446ef410412716e7071d8c8ae996f2f7df8b243ef8187601dda` | 同左 |
| 响应归档文件数 / 集合哈希 | 62 / `e00902b25f4dabe3d41241d41d92938b787cfd568d82427b52112b957c695698` | 同左 |
| 三门禁 | `ready_for_backtest=False`、`ready_for_formal_ranking=False`、`benchmark_fully_reproducible=False` | 均 False |

- 本轮没有对正式库执行迁移/建表/写入/删除；没有在正式库上调用 `migration_cli --apply`（所有 `--apply` 均针对 `logs/b921_rehearsal/…` 临时副本）；正式库仅以 `mode=ro` 只读访问/backup 复制。
- 未修改基金净值、基金主数据、历史行情、前瞻观察数据、前瞻 registry、原始响应归档、基金样本数量、DSH 23:00 定时采集任务；未连接支付宝，未采集账户凭据，未生成申赎/交易指令。
- 未修改组合表结构/组合分析算法/组合 API/工作台页面/旧 Dashboard 的 ETF 初始化逻辑；本轮代码改动仅为 `app/portfolio/migration.py`（原子事务+幂等 changed 检测）与 `app/portfolio/migration_cli.py`（迁移失败时用已验证备份兜底恢复）及新增专项测试/报告。

## 11. 目前是否具备正式部署条件及所需授权/操作

**结论：技术上已具备正式库迁移的演练依据，但本轮未获得正式库迁移授权，正式库仍未迁移、尚不能在正式库上实际使用组合工作台；正式部署/正式迁移必须等待用户明确授权后另行执行。**

已满足的部署准备条件：

- 隔离副本完整迁移成功，4 张组合表/4 个索引/3 个外键/CHECK 约束验证通过，原有 55 张表结构与内容逐表一致，integrity ok；
- 迁移幂等（二次 `--apply` 字节不变、`changed=False`）；
- SQL 中途失败原子回滚 + CLI 失败备份恢复均实测通过，备份恢复可得到迁移前完全一致的副本；
- 迁移后的副本上工作台完整 CRUD、CSV 模板/合法导入/错误整批拦截、快照创建/比较/不被污染、结构/收益风险/相关性/压力展示全部通过；
- 直接页面入口与旧 `dashboard/app.py` 入口均真实启动并通过 Playwright 冒烟，重启后数据仍在。

正式部署仍需用户明确授权与操作（本轮未执行）：

1. **用户对正式数据库 `data/fund_agent.db` 执行组合表迁移的明确授权**（本阶段禁止；授权前不得对正式库运行 `migration_cli --apply`）。
2. 获授权后：先完整备份正式库并验证 `integrity_check=ok`；在授权窗口内由操作者显式运行迁移（现有 CLI 仍禁止目标等于配置正式库路径，需要经批准的受控迁移流程/授权参数或单独批准的操作步骤——当前 CLI 无生产迁移绕过参数，不能通过现有 `--apply` 直接迁移正式库）；迁移后核对 59 张表、4 个组合索引、原有 55 张表内容一致、integrity ok；再次执行验证幂等。
3. 部署/运行工作台：建议直接 `streamlit run "dashboard/pages/5_组合分析.py"`（不执行任何 init_db）；若使用旧 `dashboard/app.py` 入口，需知悉其原有 `init_db()` 会幂等初始化 ETF 基础表（不创建组合表、本轮未改）。正式环境如对外暴露 Streamlit 需另行配置访问控制（项目当前无认证框架）。
4. 正式库迁移后应使用真实主数据验证工作台（当前演练用真实基金代码但持仓金额/份额为**模拟持仓**，不代表真实账户或推荐）；同时保留正式库迁移前备份以便回滚。

## 12. 仍未解决的问题及影响

1. **正式库尚未迁移**：正式库当前仍无组合表，组合工作台在正式库上会显示“组合数据库表尚未初始化”，这是本阶段安全边界要求；正式库实际使用等待用户授权后按上节流程执行。
2. **正式库迁移的操作路径受 3B-9.19.1 CLI 保护限制**：`migration_cli --apply` 明确拒绝目标等于配置正式库路径（含别名），且没有绕过参数。本轮没有修改这一保护，也未新增生产迁移参数；授权后需由用户/操作者通过经批准的方式（例如受控修改配置指向副本或单独批准的受控流程）执行，不可绕过现有安全保护。
3. **演练副本是假设持仓**：使用真实基金代码（110020/110022/000015/000001/000051）与模拟份额/市值/成本，仅用于验证功能，不代表真实账户或投资建议。
4. **旧入口 `dashboard/app.py` 的既有 `init_db()` 未改**：通过旧入口启动会执行其原有 ETF 基础表初始化（幂等、不创建组合表、实测不改变演练副本内容）；直接页面入口不调用 init_db/迁移。若生产要求绝不触发 init_db，应使用直接页面入口。
5. **组合分析固有限制不变**：组合历史收益为静态权重回溯/快照权重回溯，不代表真实账户历史收益；acc_nav 为累计净值代理非官方复权总回报；相关性不代表底层股票持仓重叠；含货币基金/未匹配/缺失市值时收益风险不可算；无交易/申赎/支付宝连接。门禁保持 false。
6. **演练副本与备份保留在本地 `logs/b921_rehearsal/`（gitignore）**：包含正式库的隔离副本与备份，仅用于本次演练证据，未提交 Git；如需长期保留请本地留存，部署前勿将其误当成正式库或误拷贝覆盖正式库。

（完）
