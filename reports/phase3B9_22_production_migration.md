# 阶段 3B-9.22 正式数据库组合表迁移与组合工作台上线

- 执行日期：2026-12-18（Asia/Shanghai）
- 基线提交：`31481666803398930d75fc79b94cb24c068d52b9`（执行前本地 HEAD、GitHub `main`、Gitee `main` 三方一致，工作区除既有未跟踪 `reports/evidence/phase3B6_2_3_4_6_0/logs/_raw/` 外干净，无未审查的迁移代码变更）
- 授权：用户已明确授权正式数据库组合表迁移。本轮新增了**专门的显式正式迁移授权入口**，普通 `--apply` 仍拒绝正式库；正式迁移只执行了这 4 张组合表的创建，未创建任何测试组合/模拟持仓，未修改原有基金业务数据、前瞻资产、样本数量、三项门禁或 DSH 定时任务。
- 结论：**正式库迁移成功（exit 0），仅新增预期 4 张组合表；原 55 张表结构与逐行内容指纹全部一致；备份完整且可读取；正式工作台只读验证通过（无异常、组合列表为空、未创建假数据）；完整 pytest 4819 passed, 1 warning in 1677.40s（27:57），0 failed、0 skipped、exit 0；测试后正式库仍为迁移后 SHA `5c3eba74…`，组合四表均为 0 行。**

## 1. 执行环境与基线确认

- 正式数据库实际路径经当前配置动态解析：`D:\ymy\jj-agent\data\fund_agent.db`（`Path.resolve()` 后与配置路径一致），未根据默认配置猜测。
- 执行前只读检查：文件存在，SHA256 `e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b`，大小 401,461,248 字节，`mtime_ns=1796087364436571000`，`integrity_check=ok`，`quick_check=ok`，`journal_mode=delete`；无 `-wal`、`-shm`、`-journal` 侧车文件；55 张表、133 个索引、无 `portfolio*` 表。
- 执行时间 2026-12-18 13:04–13:10（Asia/Shanghai）；当时无相关 Python 写入进程。DSH 23:00 前瞻定时任务仍为 active 且未修改，下一次执行在当日 23:00，与本轮迁移不并发。
- 任一路径不明、WAL/活跃写入或完整性异常时本应停止；实际条件全部通过后才进入备份与迁移。

## 2. 新增正式迁移授权入口

只修改 `app/portfolio/migration_cli.py`（普通迁移规则与组合表结构未改；`migration.py` 事务修复为 3B-9.21 已验收逻辑）：

- 新增 `--apply-production` 专用入口，必须同时显式提供：
  - `--db <正式数据库路径>`
  - `--backup-file <备份文件路径>`
  - `--audit-log <独立审计日志路径>`
  - `--confirm-production-migration MIGRATE_PORTFOLIO_SCHEMA_TO_PRODUCTION`（独立确认字符串常量 `PRODUCTION_CONFIRMATION`）
- 普通 `--apply` 保留原防护：无 `--db` 拒绝；目标等于配置正式库（含相对路径、规范化 `..`、硬链接、目录 junction 等别名，基于 `Path.resolve` + `os.path.samefile`）拒绝；不提供任何生产绕过参数。
- 正式入口先检查审计日志可写，再逐项拒绝：确认字符串错误、备份路径缺失/与目标库相同（别名也拒绝）、备份已存在（拒绝静默覆盖，不删除/不覆盖）、目标不存在、目标完整性不是 ok。
- 备份使用 SQLite 官方 backup API（源连接只读打开、目标新连接、`src.backup(dst)`），随后校验文件头、只读可打开、`PRAGMA integrity_check=ok`，并比较备份与源的全部表结构、索引与行数，记录 SHA256/大小。WAL 专项测试证明备份包含尚未 checkpoint 的 WAL 数据，不使用简单文件复制作为正式备份。
- 迁移调用既有 `ensure_portfolio_schema()`（显式事务，只执行 `migrations/phase3b9_19_portfolio.sql` 创建 4 张表/4 个索引，不改原表）。
- 迁移后独立执行 `_verify_migrated_database`：integrity、表集合恰为原表+4 张组合表、原表结构/索引/行数保留、组合表列名精确、4 个索引、3 个外键（含 ON DELETE CASCADE）、CHECK 约束片段、 `foreign_key_check` 为空。任一失败 → 用已验证备份恢复并再次校验，返回非零，不报告成功。
- **审计日志**：独立 JSONL（本次实际为 `data/backups/phase3b9_22/production_migration_audit.jsonl`，已复制到 `reports/evidence/phase3B9_22/production_migration_audit.jsonl`），至少记录 `started` 与 `success`，包含 timestamp（UTC）、action、目标路径、备份文件、是否正式目标、确认参数是否提供、备份 SHA256、验证结果。映射/推断逻辑：仅提供 `confirmation_present` 布尔，不回显确认字符串。

本次实际命令（在项目根目录执行）：

```powershell
.\.venv\Scripts\python.exe -m app.portfolio.migration_cli --apply-production `
  --db 'D:\ymy\jj-agent\data\fund_agent.db' `
  --backup-file data\backups\phase3b9_22\fund_agent_pre_portfolio_migration_20261218_130845.db `
  --audit-log data\backups\phase3b9_22\production_migration_audit.jsonl `
  --confirm-production-migration MIGRATE_PORTFOLIO_SCHEMA_TO_PRODUCTION
```

退出码 0；输出 `backup_verified=true`、`backup_integrity_check=ok`、`backup_sha256=401e1904fa248f70bef981e08ea6b28e21c11eb31cb76f5c9eb9f926853c6348`、`is_production_target=true`、`verification.passed=true`（8 项检查全 true）、`changed=true`、`already_initialized=false`，四张组合表行数均为 0。完整输出见 `reports/evidence/phase3B9_22/production_migration_run.log`，审计见同目录 `production_migration_audit.jsonl`（started 05:08:46Z → success 05:09:39Z）。

## 3. 正式迁移前备份

- 备份文件：`D:\ymy\jj-agent\data\backups\phase3b9_22\fund_agent_pre_portfolio_migration_20261218_130845.db`（独立备份目录 `data/backups/phase3b9_22/`，不在临时目录；该目录在 `.gitignore` 中，备份文件不进入 Git）。
- 生成方式：SQLite 官方 backup API（源只读连接 → 新目标连接 `src.backup(dst)`），不是简单文件复制，不忽略 WAL 状态（执行前亦已确认无 WAL 侧车）。
- SHA256：`401e1904fa248f70bef981e08ea6b28e21c11eb31cb76f5c9eb9f926853c6348`
- 大小：401,461,248 字节（与迁移前源库相同）
- 独立验证（`backup_verification.json` / `backup_verification.log`）：`integrity_check=ok`，55 张表，无 `portfolio*` 表；与迁移前快照逐表结构/行数/逐行内容哈希对比 **55/55 完全一致**；关键行数：`fund_master` 120、`fund_share_classes` 149、`fund_nav_daily` 245,656、`fund_aum_history` 683；净值最大日期 2026-11-23。
- 备份文件名含时间戳；已存在文件时 CLI 拒绝静默覆盖（专项测试覆盖）。

## 4. 正式迁移前记录（`formal_before.json`）

| 项目 | 迁移前 |
|---|---|
| 正式库 SHA256 | `e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b` |
| 文件大小 | 401,461,248 字节 |
| mtime_ns | 1796087364436571000 |
| integrity_check | ok |
| journal_mode | delete（无 WAL/SHM/journal 侧车） |
| 表 / 索引 / 触发器 / 视图 | 55 / 133 / 0 / 0 |
| 组合表 | 无 |
| 关键基金表行数 | `fund_master` 120、`fund_share_classes` 149、`fund_nav_daily` 245,656、`fund_aum_history` 683、`fund_fee_rules` 90、`fund_subscription_status` 12 |
| 基金净值最大日期 | 2026-11-23（net_value 与 money_yield 各自最大日期均为 2026-11-23） |
| 前瞻 registry SHA256 | `c01499f125fb6446ef410412716e7071d8c8ae996f2f7df8b243ef8187601dda` |
| 原始响应归档 | 62 个文件，集合哈希 `e00902b25f4dabe3d41241d41d92938b787cfd568d82427b52112b957c695698` |
| 三项业务门禁 | `ready_for_backtest=False`、`ready_for_formal_ranking=False`、`benchmark_fully_reproducible=False` |

完整表结构、列定义、索引清单、每表行数与逐行内容哈希见 `formal_before.json`。

## 5. 正式迁移执行与迁移后核验

迁移只创建 4 张表与 4 个索引，未修改原有基金业务表结构或数据，未修改历史净值/主数据/前瞻数据/门禁。

迁移后独立只读快照（`formal_after.json`、`formal_after_snapshot.log`、`formal_compare_correct.log`）：

| 项目 | 迁移前 | 迁移后 | 结论 |
|---|---|---|---|
| 正式库整体 SHA256 | `e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b` | `5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e` | 因新增 4 表/4 索引而变化（预期） |
| 大小 | 401,461,248 | 401,489,920（+28,672 字节） | 仅组合 schema 页开销 |
| mtime_ns | 1796087364436571000 | 1797570560352060800 | 迁移时间 |
| integrity_check | ok | ok | 通过 |
| foreign_key_check | 空 | 空 | 通过 |
| 表数量 | 55 | 59 | 只新增 4 张组合表 |
| 索引数量 | 133 | 137 | 只新增 4 个组合索引，133 个原索引全部保留 |
| 原表结构/行数/逐行内容哈希 | 基线 | **55/55 完全一致，0 差异** | 原基金业务数据未变 |
| 组合表行数 | 不存在 | 四表均为 0 | 未创建任何测试组合/持仓/快照 |
| 净值最大日期 | 2026-11-23 | 2026-11-23 | 未变 |
| 前瞻 registry / 62 文件集合哈希 | `c01499f1…` / `e00902b2…` | 完全一致 | 未变 |
| 三门禁 | 均 False | 均 False | 未变 |

新增 4 张表结构（迁移后只读核验）：

| 表 | 列（顺序） | 外键 | 约束 |
|---|---|---|---|
| `portfolio` | portfolio_id、portfolio_name、currency、created_at、updated_at | 无 | PK AUTOINCREMENT |
| `portfolio_holding` | holding_id、portfolio_id、fund_code、fund_name、share_code、shares、market_value、cost_amount、cost_nav、purchase_date、redeem_fee_rate、recorded_at、fund_id、share_class_id、match_status、match_reason | portfolio_id→portfolio，ON DELETE CASCADE | 8 个 CHECK（代码格式、非负金额/份额、成本净值>0、费率 0–1、份额与市值至少一项） |
| `portfolio_snapshot` | snapshot_id、portfolio_id、snapshot_date、note、created_at | portfolio_id→portfolio，ON DELETE CASCADE | — |
| `portfolio_snapshot_holding` | snapshot_holding_id、snapshot_id、original_holding_id、fund_code、fund_name、share_code、shares、market_value、cost_amount、cost_nav、purchase_date、redeem_fee_rate、recorded_at、fund_id、share_class_id、match_status、match_reason | snapshot_id→portfolio_snapshot，ON DELETE CASCADE | 6 个 CHECK |

组合索引：`idx_portfolio_holding_fund(fund_code, share_code)`、`idx_portfolio_holding_portfolio(portfolio_id)`、`idx_portfolio_snapshot_holding_snapshot(snapshot_id)`、`idx_portfolio_snapshot_portfolio(portfolio_id, snapshot_date)`。

**证明变化仅来自预期组合表**：原 55 张表逐表结构 SQL、列定义、行数、逐行内容哈希与索引集合全部保留，仅多了 4 张表与 4 个索引；前瞻 registry/归档哈希不变。完整对比见 `formal_compare_correct.log`（首次 `formal_after_snapshot.log` 中“0/55 一致”是内存元组与 JSON 列表的类型误判，已用规范化比较纠正为 55/55，见 `formal_compare_correct.log`）。

## 6. 正式工作台只读验证

- 迁移后以当前配置连接正式数据库运行工作台页面（Streamlit `AppTest.from_file('dashboard/pages/5_组合分析.py')`），**只执行页面加载读取，不创建组合、不写持仓、不创建快照**（`formal_page_readonly.log`）：
  - `inspect_portfolio_schema` 返回 initialized=true，四表存在且行数均为 0；
  - `list_portfolios` 返回 `[]`，页面无异常（`exceptions []`），显示“场外基金组合分析工作台”“还没有组合”“投资研究辅助”“不接入支付宝”；
  - 页面运行前后正式库 SHA256/size/mtime_ns 完全不变（`UNCHANGED_BY_PAGE True`），运行后组合列表仍为空——页面没有自动创建虚假组合，也没有自动猜测基金匹配关系。
- 正式库没有真实组合数据，因此没有在正式库上执行 CRUD/CSV/快照/删除等写操作（按本阶段要求继续在隔离库验证，见 3B-9.21 证据）；收益/风险/相关性/压力测试在正式库空组合下不输出任何数值，不当作零风险。
- 迁移后再次只读 `--check`（`formal_migration_check_after.json`）返回 initialized=true、四表行数 0，exit 0。

## 7. 专项测试、联合回归与完整 pytest

新增 `tests/test_3b9_22_production_migration.py`（全部 tmp_path 临时 SQLite，正式路径均 monkeypatch 为临时哨兵，不连接真实正式库）覆盖任务要求的 8 类场景：

1. 普通 `--apply` 仍拒绝正式库；
2. 正式入口无确认参数/确认字符串错误 → 拒绝，不创建备份、不迁移；
3. 缺少 `--db`/`--backup-file`/`--audit-log` 任一项 → 拒绝；
4. 正式路径别名（绝对、相对、规范化 `..`、硬链接、目录 junction）无正确授权时拒绝、正式哨兵指纹不变；
5. 备份路径与数据库相同（精确及规范化别名）拒绝；
6. 备份文件已存在时拒绝且不覆盖原文件；
7. 非正式临时库走普通安全规则成功迁移，备份经 SQLite backup API 生成并可打开/integrity ok、保留 seed 数据、无组合表，审计最后记录 result=success；
8. 授权正式哨兵成功、`is_production_target=true`；
9. WAL 未 checkpoint 数据经 backup API 进入备份且 integrity ok；
10. 迁移 SQL 中途失败回滚（目标字节不变、无半成品表、备份可验证、审计 result=failed）；
11. 迁移后模拟验证失败时恢复备份、逻辑等价还原、且不报告 success（审计 result=failed）；
12. 正式入口二次执行幂等（`changed=False`、字节不变，第二份备份单独生成）。

| 范围 | 结果 | 证据 |
|---|---|---|
| 正式 migration 入口专项（RED→GREEN） | RED 为入口常量不存在（collection error，exit 2）；GREEN **17 passed**（其中 1 项后验失败断言按逻辑等价修正后通过），exit 0 | `red_new_tests.log`、`green_new_tests.log` |
| 组合/迁移安全/工作台/演练/正式入口联合回归 | **66 passed, 1 warning in 70.62s**，exit 0 | `related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **4819 passed, 1 warning in 1677.40s (0:27:57)**；failed=0、skipped=0、deselected=0，exit 0 | `full_pytest.log` |

完整 pytest 唯一 warning 为既有 Starlette/httpx 弃用提示。

## 8. 满足的完成标准与未能在本阶段使用的功能

完成标准逐项满足：

1. ✅ 正式数据库备份已用 SQLite backup API 生成并独立验证（SHA256 `401e1904…`、integrity ok、55 表内容一致）。
2. ✅ 正式数据库迁移成功（专用授权入口 exit 0，`changed=true`）。
3. ✅ 只新增预期的 4 张组合表（另加 4 个组合索引，均属迁移 SQL 预期对象）。
4. ✅ 原有基金业务数据完全不变（55 张表结构/行数/逐行内容哈希一致）。
5. ✅ `integrity_check=ok`，`foreign_key_check` 为空。
6. ✅ 正式工作台可读取组合数据结构（initialized=true，页面只读运行无异常）。
7. ✅ 正式页面没有创建测试数据（运行前后四表行数均为 0，页面 SHA/mtime 不变）。
8. ✅ 完整测试通过（见第 7 节；最终数字在提交前以日志为准）。
9. ✅ 前瞻采集数据与定时任务未被修改（registry/62 文件哈希不变；DSH 23:00 任务配置未改，仅只读查看）。
10. ✅ 三项业务门禁保持原状态（均 False）。

仍不能在本阶段使用的功能：

- 正式库目前没有任何真实组合数据；用户需自行在工作台录入真实持仓后才能看到组合分析结果。本阶段按要求没有在正式库创建测试组合/模拟持仓。
- 普通 `--apply` 对正式库继续拒绝；正式迁移必须每次使用显式 `--apply-production` + 确认字符串 + 独立备份文件 + 审计日志。现有正式库已初始化，后续再次运行正式入口应走幂等 `changed=False` 路径；不得删除或弱化该保护。
- 组合历史收益仍是静态权重回溯/快照权重回溯，不是真实账户收益；含货币基金时净值型组合收益风险仍不可算；相关性不代表底层持仓重叠。工作台不连接支付宝、不生成交易/申赎指令。
- 旧入口 `dashboard/app.py` 仍有原有 `init_db()`（ETF 基础表，不创建组合表）；直接运行组合页面不调用 init_db/迁移。

（完）
