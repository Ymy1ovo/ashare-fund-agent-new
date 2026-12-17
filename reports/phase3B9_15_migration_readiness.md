# 阶段 3B-9.15 第一批 0B-2.1：数据库升级安全准备与显式迁移 CLI

- 执行日期：2026-12-17（Asia/Shanghai）
- 基线 HEAD：`028ef8d9812e778f8a3e492e56ba7dedbcdeccdc`
- 范围：检查迁移调用链；新增显式人工迁移 CLI（`--check` / `--dry-run` / `--apply` / `--verify` / `--restore` / `--help`）；旧库兼容与迁移安全测试；正式库只读检查。
- 结论：**正式库当前需要迁移，但本轮没有执行任何正式库迁移**；正式库 SHA256、大小、mtime_ns、integrity_check 前后完全一致；完整 pytest（无 `--deselect`）**4634 passed, 0 failed, 0 skipped, 1 warning in 1684.14s（28:04），exit 0**；前瞻 registry 与原始归档未变；三门禁保持 False。

## 0. 最终七问回答

1. **正式数据库目前是否需要迁移？**
   **需要。** 只读 `--check` 显示：`fund_aum_history.report_date` 仍为 `TEXT NOT NULL`（`notnull=1`），`uq_fund_aum_natural` 索引仍为旧定义（`COALESCE(fund_id,-1), COALESCE(share_class_id,-1), report_date, source`，不含 `COALESCE(report_date, '__UNKNOWN__')`），表内 683 行、`report_date IS NULL` 为 0 行。`needs_migration=true`，`--verify` 返回 `verified=false`（exit 1）。
2. **迁移具体会修改什么？**
   只重建 `fund_aum_history` 一张表：把 `report_date` 从 `TEXT NOT NULL` 改为可空 `TEXT`（其余列、类型、约束、CHECK 不变）；重建三个索引 `idx_fund_aum_report`、`uq_fund_aum_natural`、`idx_fund_aum_evidence`，其中唯一索引改为 `COALESCE(fund_id,-1), COALESCE(share_class_id,-1), COALESCE(report_date,'__UNKNOWN__'), source`；按 `aum_id` 原样复制全部 14 列、683 行（含全部历史值、`aum_id`、`ingested_at`、`detail` 等）。不修改其他表、不修改任何历史字段值、不重写 `ingested_at`、不改 `fund_nav_daily` / `daily_return` / 前瞻资产。
3. **迁移前如何备份？**
   `--apply` 在迁移前强制自动备份：默认写入数据库同目录 `backups/<db_stem>_before_3b9_15_<UTC时间戳>.db`（已有同名则追加序号，不覆盖）；rollback journal 模式使用 `shutil.copy2` 原样复制（字节一致），WAL 模式使用 SQLite 在线备份 API；备份完成后先验证 `PRAGMA integrity_check == ok` 且 `fund_aum_history` 行数与源库一致，备份失败则不迁移。输出 JSON 的 `backup` 字段给出备份绝对/相对路径。也可人工先复制一份备份后再执行。
4. **迁移失败如何恢复？**
   迁移在 `BEGIN IMMEDIATE` 单事务内完成；事务内异常由 `get_connection` 回滚。CLI 捕获异常后**自动从刚创建的备份恢复目标库**（`restore_backup`：先验证备份完整，再覆盖目标并清理 `-wal/-shm/-journal`），输出 `failed=true, restored=true, backup, error, restore_error, before/after`。也可显式手工恢复：`python -m app.fund.migration_cli --restore <备份路径> --db <目标库>`（先验证备份可读、`integrity_check=ok` 且存在 `fund_aum_history` 表）。
5. **如何确认迁移成功？**
   执行 `python -m app.fund.migration_cli --verify --db <目标库>`，返回 exit 0 且 JSON `verified=true`；检查项包括 `table_exists`、`report_date_nullable`、`unique_index_ok`（含 `COALESCE(report_date`）、`report_index_ok`、`evidence_index_ok`、`needs_migration_false`、`integrity_check == "ok"`。`--apply` 成功时还会输出 `verification.passed=true`、`rows_before/rows_after`、`rows_preserved=true`、`aum_ids_preserved=true`、`schema_ok=true`、`indexes_ok=true`、迁移前后 SHA256/大小/mtime_ns 与 `backup` 路径；随后 `--check` 返回 `needs_migration=false`。
6. **新代码在迁移前是否会遇到 AUM NULL 写入错误？**
   **会（但现在是明确、可读、无副作用的错误，不会静默失败或自动改库）。** 旧库 `report_date NOT NULL` 时写入 `report_date=NULL` 会被 SQLite 拒绝；`repository.add_aum` 在写入前检查 schema，若 `report_date` 仍为 NOT NULL 且本次为 NULL，抛出 `MigrationRequiredError`，消息明确提示运行 `python -m app.fund.migration_cli --check --db <路径>` 与备份后 `--apply`；库内容与字节不变。旧库上写入**明确报告期**（非 NULL）仍可正常工作，不强制先迁移。迁移完成后写入 NULL 与重复未知报告期幂等正常。
7. **迁移是否已经在正式库执行？**
   **没有。** 本轮仅对正式库运行了只读 `--check`、`--dry-run`、`--verify`；没有运行 `--apply`；正式库 SHA256/大小/mtime_ns/integrity_check 前后完全一致；所有 `--apply` 测试均使用 `tmp_path` 临时数据库。

## 1. 迁移调用链检查结果

| 入口/调用点 | 现状（本轮修改后） | 结论 |
|---|---|---|
| `app/fund/migration.py::ensure_fund_schema` | 执行基础 SQL；新建库 `fund_aum_history.report_date` 已可空（3B-9.14 修改）；对已有表 `CREATE TABLE IF NOT EXISTS` 不改变结构 | 新库无需重建；旧库不会被它迁移 |
| `app/fund/migration_3b4_4.py::ensure_3b4_4_schema` | **本轮移除了末尾对 `ensure_aum_report_date_nullable(conn)` 的自动调用**；现在只做 3B-4.4 补列与索引，返回结构不变 | 消除隐式时间语义迁移风险；`ingest_3b4_4.run_all` 调用它也不会再自动重建 `fund_aum_history` |
| `app/fund/migration_3b9_14.py::ensure_aum_report_date_nullable` | 保留为显式库函数；新增 `MigrationRequiredError`、`inspect_aum_report_date()`；`_migrate` 对未知列/缺 `report_date` 拒绝自动重建 | 只由显式调用者（CLI `--apply` 或测试）触发 |
| `app/fund/migration_3b9_14.py::ensure_temporal_schema` | 保留为显式库函数（按路径调用 `ensure_aum_report_date_nullable`）；无自动调用方 | 不随程序启动执行 |
| `app/fund/migration_cli.py`（新增） | 独立 CLI：`--check` / `--dry-run` / `--apply` / `--verify` / `--restore` / `--help`；无动作只打印帮助；所有只读动作以 `mode=ro` 打开 | 唯一推荐的人工迁移入口 |
| `app/fund/repository.py::add_aum` | `report_date=None` 时检查 `PRAGMA table_info(fund_aum_history)`；若旧 schema `notnull==1` 抛出 `MigrationRequiredError`，不写库、不自动迁移 | 旧库兼容：明确失败并给出迁移指引；非 NULL 写入仍可用 |
| `app/fund/ingest.py::ingest_aum` | 调用 `self.funds.add_aum`，缺失/空报告期传 `None`（3B-9.14） | 迁移前旧库写 NULL 得到清晰迁移错误；迁移后可写 NULL |
| `app/fund/ingest_3b4_4.py::ingest_aum` / `run_all` | `run_all` 只调用 `ensure_3b4_4_schema`（不再自动时间迁移）；`ingest_aum` 写入源 JSON 的明确报告期或 NULL（若源缺失） | 旧库非 NULL 写入可用；NULL 且旧库会触发 `MigrationRequiredError` |
| `scripts/ingest_3b4_fund_sample.py` | 3B-9.14 已改为 `report_date=None` | 在旧库上运行会得到迁移提示（不再伪造当天日期） |
| `app/database/db.py::init_db` / `app/main.py` lifespan | 只初始化 ETF schema；不调用任何 `app.fund` 迁移 | 程序启动不会自动迁移正式库 |
| `app/fund/migration_3b4_4.py` 其余调用方（测试） | 临时库测试使用 `ensure_fund_schema`（新建库已可空）+ `ensure_3b4_4_schema`（补列） | 无重复迁移；顺序一致：基础 schema → 3b4_2 → 3b4_4 补列 → 显式 CLI `--apply` |

**发现的隐式迁移风险与处置：** 3B-9.14 曾在 `ensure_3b4_4_schema` 末尾自动调用 `ensure_aum_report_date_nullable(conn)`，任何调用 3B-4.4 schema 入口（包括 `ingest_3b4_4.run_all`）的路径都会自动重建正式库 `fund_aum_history`。本轮已移除该自动调用；`ensure_3b4_4_schema` 只补列/索引，不再改变 `report_date` 可空性。专项测试验证：对旧 schema 临时库调用 `ensure_3b4_4_schema` 后 `report_date` 仍为 NOT NULL、行不变、`inspect_aum_report_date()["needs_migration"]` 仍为 True。

**重复/漏迁移风险：**

- 重复：`_migrate` 在 `report_date` 已可空且索引已含 `COALESCE(report_date`、`idx_fund_aum_report`、`idx_fund_aum_evidence` 均存在时直接返回 `changed=False`；CLI `--apply` 在 `needs_migration=false` 时直接返回 `already_migrated=true`，不备份、不写库、不改字节。
- 漏迁移：`--check` 检测 `report_date_notnull`、`unique_index_missing_coalesce_report_date`、缺失索引；`--verify` 对旧库返回 `verified=false`（exit 1）。
- 顺序：CLI `--apply` 内部 `_migrate` 若发现旧库缺少 3B-4.4 的额外列会自动补齐后重建；若出现白名单之外的未知列则拒绝迁移（`MigrationRequiredError`），不静默丢列。

## 2. 新增 CLI 使用说明

模块：`app/fund/migration_cli.py`；入口：`python -m app.fund.migration_cli`。

```bash
# 只读检查当前 schema 是否需要迁移
python -m app.fund.migration_cli --check --db data/fund_agent.db

# 只读展示迁移计划（不修改数据库）
python -m app.fund.migration_cli --dry-run --db data/fund_agent.db

# 只读验证迁移结果（已迁移返回 exit 0；未迁移返回 exit 1）
python -m app.fund.migration_cli --verify --db data/fund_agent.db

# 显式执行迁移（先备份；单事务；失败自动回滚并恢复备份）——仅人工确认后使用
python -m app.fund.migration_cli --apply --db data/fund_agent.db

# 从备份恢复（显式恢复）
python -m app.fund.migration_cli --restore backups/fund_agent_before_3b9_15_YYYYMMDDTHHMMSSZ.db --db data/fund_agent.db

# 帮助
python -m app.fund.migration_cli --help
```

行为要点：

- 不提供动作（只传 `--db` 或无参数）只打印帮助并返回 0，不迁移。
- `--check` / `--dry-run` / `--verify` 只读打开（SQLite URI `mode=ro`），不写字节。
- `--apply` 先做 `db_fingerprint`（SHA256、大小、mtime_ns、integrity_check）→ 检查 → 快照全部历史行/列 → 强制备份并验证备份 → 单事务重建并事务内验证 → 提交 → 只读复核 → 输出前后指纹、备份路径与验证结果。任何失败：事务回滚 + 自动从备份恢复 + 输出 `restored=true` 与非零退出码。
- `--restore` 先验证备份 `integrity_check=ok` 且包含 `fund_aum_history`，再覆盖目标库（清理 `-wal/-shm/-journal`）；属于显式破坏性恢复操作，仅人工使用。
- `--check` 只要检查成功即 exit 0（结果看 JSON `needs_migration`）；`--verify` 未通过返回 exit 1；`--apply` 失败返回 exit 1。

## 3. 修改文件清单

| 文件 | 类型 | 修改内容 |
|---|---|---|
| `app/fund/migration_cli.py` | 新增 | 显式人工迁移 CLI（`--check`/`--dry-run`/`--apply`/`--verify`/`--restore`/`--help`），指纹、备份、恢复、事务内/后验证 |
| `app/fund/migration_3b9_14.py` | 修改 | 新增 `MigrationRequiredError`、`inspect_aum_report_date()`（只读检查）；`_migrate` 对缺 `report_date` 或未知列拒绝重建 |
| `app/fund/migration_3b4_4.py` | 修改 | 移除 `ensure_3b4_4_schema` 末尾对 `ensure_aum_report_date_nullable` 的自动调用（消除隐式迁移） |
| `app/fund/repository.py` | 修改 | `add_aum` 在旧 schema（`report_date NOT NULL`）写入 NULL 前抛出 `MigrationRequiredError`，不写库、不自动迁移 |
| `tests/test_3b9_15_migration_cli.py` | 新增 | 12 项临时库测试（见第 5 节） |
| `reports/phase3B9_15_migration_readiness.md` | 新增 | 本报告 |
| `reports/evidence/phase3B9_15/` | 新增 | 各轮测试日志、正式库只读检查 JSON、正式库/前瞻资产前后指纹 |
| `CHANGELOG.md` | 修改 | 追加 3B-9.15 记录 |

未修改：`data/fund_agent.db`、`data/forward_observation/`、任何 `fund_nav_daily`/`daily_return` 数据、前瞻样本、DSH 任务、业务门禁、任何业务计算/回测代码。

## 4. 正式库只读检查结果（本轮未迁移）

检查方式：仅运行 CLI 只读动作 `--check`、`--dry-run`、`--verify --db data/fund_agent.db`（SQLite URI `mode=ro`）；未运行 `--apply`。输出保存在 `reports/evidence/phase3B9_15/prod_check.json`、`prod_dry_run.json`、`prod_verify_before.json`。

| 项目 | 结果 |
|---|---|
| `fund_aum_history.report_date` | `TEXT NOT NULL`（`notnull=1`） |
| 当前唯一索引 `uq_fund_aum_natural` | `CREATE UNIQUE INDEX uq_fund_aum_natural ON fund_aum_history(COALESCE(fund_id, -1), COALESCE(share_class_id, -1), report_date, source)`（旧定义，不含 `COALESCE(report_date, …)`） |
| 当前索引 `idx_fund_aum_report` / `idx_fund_aum_evidence` | 存在 |
| `fund_aum_history` 行数 | 683 |
| `report_date IS NULL` 行数 | 0 |
| `--check` | `needs_migration=true`，exit 0 |
| `--dry-run` | `changed=false`，8 步计划，exit 0 |
| `--verify` | `verified=false`（`report_date_nullable=false`、`unique_index_ok=false`、`needs_migration_false=false`、`integrity_check=ok`），exit 1 |
| 正式库 SHA256 | `e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b` |
| 大小 | 401,461,248 字节 |
| mtime_ns | 1796087364436571000 |
| `PRAGMA integrity_check` | `ok` |
| `daily_return` 非空 / `acc_nav` 缺失 | 0 / 83 |
| 只读检查前后 `prod_before.json` vs `prod_after_readonly_checks.json` | **完全相等** |

## 5. 新增测试与结果

新增 `tests/test_3b9_15_migration_cli.py` 共 **12 项**（全部 `tmp_path` 临时 SQLite，不联网、不触碰正式库）：

1. `test_check_detects_old_not_null_schema_without_modifying` — 旧 NOT NULL 临时库（2 行历史数据）`--check` 准确发现 `needs_migration=true`、`report_date_notnull=true`、旧唯一索引原因；检查前后指纹不变。
2. `test_dry_run_shows_plan_and_changes_no_database_bytes` — `--dry-run` 输出计划，SHA256/大小/mtime_ns 完全不变，表结构/行不变。
3. `test_default_and_help_do_not_migrate` — 只传 `--db` 或 `--help` 只打印帮助不迁移，数据库不变。
4. `test_apply_on_temp_old_db_migrates_with_backup_and_verification` — 临时旧库 `--apply` 成功：先备份、迁移后 `report_date` 可空、三索引正确、列顺序与两行历史数据/`aum_id`（7、12）保留、新插入 `aum_id>12`、同源未知报告期唯一约束生效；`verification.passed=true`、`schema_ok=true`、`indexes_ok=true`、`rows_preserved=true`、前后指纹记录；备份可读且为旧结构旧行；`--verify` exit 0、`--check` `needs_migration=false`。
5. `test_apply_second_time_is_noop_and_does_not_change_bytes` — 已迁移库再次 `--apply`：`changed=false, already_migrated=true`，指纹不变。
6. `test_migrated_temp_db_accepts_null_report_date_and_unknown_is_idempotent` — 迁移后 `ingest_aum(report_date=None/"")` 写 NULL；重复同基金/来源未知报告期幂等不新增不覆盖；`latest_aum` 不把未知当最新。
7. `test_backup_can_be_restored_to_old_state` — `--restore` 用备份恢复后回到旧 NOT NULL 结构、原两行数据、integrity ok；`--verify` 返回未通过。
8. `test_apply_failure_rolls_back_and_restores_backup` — monkeypatch 注入迁移后异常：`--apply` 返回非零、`failed=true`、`restored=true`、`backup` 存在；schema/rows/integrity/指纹回到迁移前（SHA 与 before 完全一致），无临时表残留。
9. `test_fresh_new_schema_needs_no_migration_and_apply_is_noop` — 新建库 `--check` `needs_migration=false`、`--verify` true、`--apply` no-op 指纹不变。
10. `test_ensure_3b4_4_schema_does_not_implicitly_migrate_old_db` — 旧库调用 `ensure_3b4_4_schema` 后 `report_date` 仍 NOT NULL、行不变、`needs_migration` 仍 true（无隐式迁移）。
11. `test_add_aum_on_old_schema_null_raises_clear_migration_required` — 旧库写 NULL 抛 `MigrationRequiredError`，消息含 `migration_cli` 与 `--apply`，库指纹/行不变；旧库写明确报告期 `2024-06-30` 仍成功。
12. `test_apply_refuses_missing_aum_table` — 缺 `fund_aum_history` 表的库 `--apply` 返回失败、不迁移、指纹不变。

### 测试命令与结果

均在 `D:\ymy\jj-agent`，`PYTHONUTF8=1`，`.\.venv\Scripts\python.exe -m pytest ... -q -p no:cacheprovider`：

| 轮次 | 范围 | 结果 | 日志 |
|---|---|---|---|
| RED（实现前） | `tests\test_3b9_15_migration_cli.py` | `1 error in 1.34s`（`ImportError: MigrationRequiredError`），exit 2 | `red_new_tests.log` |
| 新增专项 | `tests\test_3b9_15_migration_cli.py` | **12 passed in 15.40s**，exit 0 | `green_new_tests.log` |
| 相关历史 | `test_3b9_14_temporal_semantics`、`test_3b9_13_incremental_refresh`、`test_3b4_4_data_gap`、`test_fund_data_layer`、`test_3b5_3_user_ingest`、`test_3b5_3_1_atomic`、`test_3b5_3_2_fk_serialization`、`test_3b5_4_multi_type`、`test_ingest_3b4_2` | **301 passed in 213.08s (0:03:33)**，exit 0 | `related_history.log` |
| 完整测试（无 `--deselect`） | 全量 | **4634 passed, 1 warning in 1684.14s (0:28:04)**；0 failed，0 skipped，exit 0 | `full_pytest.log` |

## 6. 正式库与前瞻资产最终核对

- 正式库 SHA256：`e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b`
- 大小：401,461,248 字节；`mtime_ns`：1796087364436571000；`integrity_check=ok`
- `fund_aum_history` 683 行、`report_date IS NULL` 0 行、`report_date NOT NULL` 仍为 1；`fund_nav_daily` 245,656 行、`daily_return` 非空 0、`acc_nav` 缺失 83
- `prod_before.json` 与全量测试后指纹文件 `prod_after_full_tests.json` 比较：**完全相等**（`EQUAL_TO_BEFORE True`）
- 前瞻 `registry.json` SHA256：`9fa0098eca79d0da55b08c3e73f1f9654e5ee16c84362f616c0d4e483da966b1`；`responses/` 文件数 52；响应/元数据文件集合哈希：`c691ba7415b2288ebca48da3abd187a30ee62c9cb92b0c321f9be875c43c111a`（前后一致）
- 三项业务门禁：`ready_for_backtest=False`、`ready_for_formal_ranking=False`、`benchmark_fully_reproducible=False`

## 7. 未解决问题与风险

1. **正式库仍未迁移**：按本轮边界只准备工具，未执行 `--apply`；需要人工验收授权后在备份基础上执行。在此之前旧库写 AUM `report_date=NULL` 会得到 `MigrationRequiredError`（明确失败，不自动迁移、不伪造日期）；非 NULL 写入正常。
2. **并发写入**：`--apply` 假定迁移期间没有其他进程写入目标库。非 WAL 模式备份使用 `shutil.copy2` 原样复制（保证可逐字节恢复），建议执行前暂停/停止其他写进程；WAL 模式改用 SQLite backup API。CLI 本身不提供锁服务。
3. **备份位置**：默认 `backups/` 位于数据库同目录（`data/backups/`）；这些文件不应提交到 Git（现有 `.gitignore` 若未忽略，请人工注意不要误提交大备份文件）。本轮所有备份测试均在 `tmp_path` 内，未在正式 `data/backups/` 生成备份。
4. **`--restore` 是显式破坏性恢复**：会用备份覆盖目标库；本轮仅测试临时库，未对正式库运行。
5. **`--check` exit code 0**：即使 `needs_migration=true` 也返回 0（结果在 JSON 字段）；自动化脚本应解析 `needs_migration`；`--verify` 在未迁移时返回 exit 1。
6. **旧库未知列保护**：`_migrate` 仅允许白名单列（14 列）；若未来正式库有白名单外的新列，迁移会拒绝而不是静默丢列，需要先更新迁移定义。
7. **历史 naive 时间/其他模块时间语义**：沿用 3B-9.14 的范围，本轮未扩大修改。

（完）
