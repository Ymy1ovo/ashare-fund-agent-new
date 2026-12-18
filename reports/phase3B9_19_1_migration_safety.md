# 阶段 3B-9.19.1 组合数据库迁移 CLI 安全修复

- 执行日期：2026-12-18（Asia/Shanghai）
- 基线提交：`dbc34dc04be5aecdc3fdad32102acd895149078a`
- 范围：**只修复组合迁移 CLI 的默认目标/正式库防护/备份验证/只读检查与 `ensure_portfolio_schema` 显式路径要求**；不扩展组合分析，不改组合表结构、现有 API/分析算法、基金样本、前瞻资产或 DSH 23:00 定时任务。
- 结论：**新增迁移安全专项 13 passed；组合+迁移安全联合回归 24 passed；完整 pytest（无 `--deselect`/`-k`/skip）4777 passed, 1 warning in 1492.89s（24:52），0 failed、0 skipped、exit 0；正式库/前瞻资产指纹前后完全一致；三项业务门禁 false；未修改正式数据库、未执行正式库迁移。**

## 1. 修复的问题与边界

原 `app/portfolio/migration_cli.py`：

```
parser.add_argument("--db", default=str(settings.database_path))
```

- 操作者执行 `--apply` 未给 `--db` 时，默认目标就是配置的正式数据库；会直接创建组合表，违反本阶段禁止通过 CLI 迁移正式库的约束。
- `ensure_portfolio_schema(db_path=None)` 会经 `get_connection(None)` 回退到 `settings.database_path`，同样可能写正式库。
- `--apply` 仅 `shutil.copy2` 备份，没有检查备份存在、可打开、`PRAGMA integrity_check=ok`；备份损坏/不可读时仍继续迁移。
- `--check` 经 `get_connection` 普通可写连接，本阶段要求确认其绝对只读、指纹不变。

修复后规则：

1. `--apply` 的 `--db` 默认改为 `None`；缺失或空白时返回退出码 **2**（非零），不创建备份、不迁移、不触碰配置数据库。
2. `--apply` 在迁移前比较目标与配置数据库：
   - 用 `Path.resolve(strict=False)` + `os.path.samefile`（存在时）+ 大小写规范化绝对路径；
   - 拦截绝对路径、相对路径、含 `..` 的规范化路径、硬链接、目录 junction/符号链接等指向同一文件的别名；
   - 目标与 `settings.database_path` 或当前 `app.config.settings.database_path` 同一文件 → 拒绝并非零退出。
   - 没有 `--allow-production`、`--force` 等绕过参数。
3. `ensure_portfolio_schema()` 增加显式路径要求：`None`/空字符串直接抛 `PortfolioMigrationError(ValueError)`，**不会调用 `get_connection` 或回退正式库**。所有调用者（含测试）必须显式给临时/副本路径。
4. `--apply` 迁移前必须成功创建并验证备份：
   - 目标文件必须已存在且为文件（不存在 → 拒绝，不自动创建）；
   - 复制备份到指定备份目录或目标父目录，文件名 `*.portfolio_backup_<时间戳>`；
   - 验证备份存在、非空、SQLite 文件头、可用只读连接打开、`PRAGMA integrity_check == "ok"`；
   - 备份复制失败/损坏/验证失败 → 返回 2，**不执行 `ensure_portfolio_schema`**，目标数据库不改。
5. `--check` 保持只读检查：
   - `inspect_portfolio_schema` 改用 SQLite `mode=ro` 只读连接；
   - 不给 `--db` 时只读检查配置数据库，仍不写任何字节；
   - 目标不存在时返回 `initialized=false`，不创建数据库/文件。
6. 组合表 SQL、组合 API、分析算法、组合存储、前瞻采集逻辑未修改。

## 2. 修改的文件

| 文件 | 修改 |
|---|---|
| `app/portfolio/migration.py` | 新增 `PortfolioMigrationError`、`_canonical_path`/`paths_equivalent`（resolve+samefile+规范化）；`require_explicit_migration_path`；`ensure_portfolio_schema` 拒绝 None/空路径；`inspect_portfolio_schema` 使用 SQLite `mode=ro` 只读查询，缺失/不可读时不创建/不写 |
| `app/portfolio/migration_cli.py` | `--db` 无默认正式库；`validate_apply_target` 显式路径 + 同一文件路径别名/正式库拦截；`verify_backup_file` 校验存在/非空/SQLite 头/只读打开/integrity；`create_verified_backup` 复制失败或验证失败拒绝迁移；`--check` 仍只读；错误输出 JSON 返回非零退出码 2；成功输出包含 `backup_verified=true`/`backup_integrity_check="ok"` |
| `tests/test_3b9_19_1_migration_safety.py` | 新增 13 项专项测试（全部 tmp_path 临时 SQLite；正式数据库路径用临时哨兵 monkeypatch，不连接/写真实正式库） |
| `reports/phase3B9_19_1_migration_safety.md`、`reports/evidence/phase3B9_19_1/`、`CHANGELOG.md` | 报告/证据/变更记录 |

未修改：`migrations/phase3b9_19_portfolio.sql`、`app/portfolio/store.py`、`app/portfolio/analysis.py`、`app/api/portfolio.py`、`app/main.py`、基金数据、前瞻 registry、原始响应归档、DSH 任务、门禁。

## 3. 新增专项测试及结果

测试文件：`tests/test_3b9_19_1_migration_safety.py`

全部用临时 SQLite，并在每个测试中把 `migration_cli.settings`/`app.config.settings`/`app.database.db.settings` monkeypatch 为临时哨兵 `formal_sentinel.db`（不是真实 `data/fund_agent.db`）；哨兵文件前后指纹必须不变。覆盖：

1. `--apply` 不带 `--db`：退出码非零、错误输出含数据库/`--db`、正式哨兵 SHA/size/mtime/integrity 不变、没有组合表。
2. `--apply --db` 正式路径绝对/相对/规范化 `..`/硬链接/Windows 目录 junction 别名：全部拒绝非零、正式哨兵指纹不变、无组合表、无备份。
3. `ensure_portfolio_schema()` 不传路径、空字符串：抛 `PortfolioMigrationError`；正式哨兵指纹不变、无组合表。
4. `--apply --db` 临时数据库：成功；备份存在且为 sqlite 文件、`integrity_check=ok`、保留迁移前 seed 行；目标数据库通过迁移获得 4 张组合表且 seed 行/完整性保持；正式哨兵不变；备份路径不等于目标/正式。
5. 备份被损坏（monkeypatch `shutil.copy2` 写入非 SQLite 字节）：退出码非零、不迁移、无组合表、目标与正式指纹不变。
6. 备份复制失败（monkeypatch `shutil.copy2` 抛 OSError）：退出码非零、不迁移、目标/正式指纹不变。
7. `--apply` 目标数据库不存在：拒绝、不自动创建目标文件、正式指纹不变。
8. `--check` 不带/带 `--db`：退出码 0、返回 JSON；检查前后正式/临时数据库 SHA/size/mtime/integrity 完全不变；不创建缺失数据库。

测试结果（`D:\ymy\jj-agent`，`PYTHONUTF8=1`，`.\.venv\Scripts\python.exe -m pytest ... -q -p no:cacheprovider`）：

| 范围 | 结果 | 证据 |
|---|---|---|
| 迁移安全专项 | **13 passed in 17.54s**，exit 0 | `reports/evidence/phase3B9_19_1/green_new_tests.log` |
| 组合专项 + 迁移安全专项联合回归 | **24 passed, 1 warning in 32.00s**，exit 0 | `related_history.log` |
| 完整 pytest（无 `--deselect`/`-k`/skip） | **4777 passed, 1 warning in 1492.89s (0:24:52)**；failed=0、skipped=0、deselected=0，exit 0 | `full_pytest.log` |

完整 pytest 未使用 `-k`、`--deselect` 或 skip；0 failed、0 skipped、0 deselected；唯一 warning 为既有 Starlette/httpx 弃用提示。

## 4. 正式数据库、前瞻资产与门禁核验

本轮没有连接/写入真实正式数据库用于测试；正式库只做了只读指纹。未执行正式数据库迁移（组合表迁移仅在测试 tmp_path 哨兵/临时数据库执行）。未修改前瞻 registry 和响应归档；未改变基金样本数量、三项业务门禁或 DSH 23:00 定时任务。

| 项目 | 前（`prod_forward_before.json`） | 后（`prod_forward_after.json`） |
|---|---|---|
| 正式库 SHA256 | `e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b` | 同左（完全一致） |
| 大小（字节） | 401,461,248 | 同左（完全一致） |
| mtime_ns | 1796087364436571000 | 同左（完全一致） |
| integrity_check | ok | ok |
| fund_nav_daily 行数 | 245,656 | 245,656 |
| fund_master / fund_share_classes | 120 / 149 | 120 / 149 |
| daily_return 非空 | 0 | 0 |
| acc_nav 缺失（净值型） | 83 | 83 |
| fund_aum_history / NULL report_date | 683 / 0 | 683 / 0 |
| 前瞻 registry SHA256 | `c01499f125fb6446ef410412716e7071d8c8ae996f2f7df8b243ef8187601dda` | 同左（完全一致） |
| responses 文件数 / 集合哈希 | 62 / `e00902b25f4dabe3d41241d41d92938b787cfd568d82427b52112b957c695698` | 同左（完全一致） |
| 三项业务门禁 | 均 False | 均 False（ready_for_backtest / ready_for_formal_ranking / benchmark_fully_reproducible） |

前后整对象比较：**完全相等（EQUAL_TO_BEFORE True）**。

## 5. 仍未解决的问题及影响

1. **只读检查/函数层默认安全边界**：`ensure_portfolio_schema()` 现只拒绝未显式路径；显式传入正式库路径仍由调用者承担责任（CLI 已禁止正式库并校验路径别名，业务/测试不直接对正式库调用）；后续若需要函数层也强制拒绝正式配置路径，可在调用方统一再做配置路径拦截。
2. **备份验证范围**：CLI 验证备份存在、非空、SQLite 文件头、可读与 `integrity_check=ok`；不验证业务表/行数是否与迁移前逐字节相同（由 SQLite 完整性和 copy 过程保证，专项测试验证 seed 行保留）；后续跨平台若出现文件锁/复制扩展属性问题，应在备份目录权限和磁盘空间上做前置检查。
3. **符号链接权限**：Windows 普通权限环境无法创建文件 symlink，因此专项测试用硬链接与目录 junction 覆盖真实路径别名，并同时使用 `Path.resolve`/`os.path.samefile` 代码检查；在允许符号链接的平台会被同一逻辑拦截。
4. **`--check` 只读但不认证**：它仅做 SQLite schema 只读检查，不是完整性审计或权限系统；--apply 仍由操作者显式执行，备份保留在备份目录供人工恢复；没有生产库迁移白名单/绕过开关（符合本阶段要求）。
5. **原有限制仍在**：组合表结构/算法/API 未变，仍保留 3B-9.19 的静态权重回溯、货币基金不并入净值型风险、无底层持仓穿透等限制；正式库组合表仍未迁移，普通 API 在正式库上需先由授权操作者显式迁移。

（完）
