# 阶段 3B-9.12 第一批 0A：测试与数据安全护栏

- 执行日期：2026-12-17（Asia/Shanghai）
- 基线 HEAD：`c3fa12cef1ca06ab8c42549b1241519bef7d2312`
- 范围：测试隔离、测试断言、测试 fixture/配置；未改业务代码、正式数据库、前瞻数据与归档、调度任务、基金样本、业务门禁。
- 最终结论：**完整 pytest（无排除项、无跳过）4596 passed，0 failed，0 skipped，exit 0**；正式库 SHA256、大小、mtime、integrity_check 全部未变；默认测试外网连接被运行时守卫阻断，静态扫描无真实网络 API 调用。

## 1. 修改文件清单

| 文件 | 类型 | 说明 |
|---|---|---|
| `tests/conftest.py` | 修改 | SHA256 内容指纹守卫；强制正式库只读连接；外网阻断与收尾校验；新增只读查询 helper；新增 `temp_db_copy` fixture |
| `tests/test_3b6_2_3_0_3_h30184_repair.py` | 修改 | `test_transaction_rollback_on_wrong_scope` 改用独立临时副本并验证真实修改后的回滚 |
| `tests/test_3b6_2_3_2_1_1_calendar_fix.py` | 修改 | `test_szse_month_vs_day_cross_check` 改用离线 fixture，删除真实外网调用与 skip 兜底 |
| `tests/test_3b5_5_quality_framework.py` | 修改 | `test_sharpe_never_zero_filled` 改为验证真实 `build_practical_report` 的实际 Sharpe 输出 |
| `tests/test_test_isolation_guards.py` | 新增 | 3 个护栏回归测试：内容指纹、强制只读、临时副本隔离 |
| `tests/fixtures/szse_day_2018-06-18.json` | 新增 | 深交所单日接口 2018-06-18 非交易日响应的离线固化 fixture |
| `tests/test_3b6_0_2_1_raw_quality_and_basis.py` | 修改 | 4 个正式库只读断言改用只读专用连接，消除 `BEGIN IMMEDIATE` 写事务 |
| `tests/test_3b6_0_2_2_effective_observations.py` | 修改 | 5 个正式库只读断言改用只读专用连接 |
| `tests/test_3b6_0_2_3_finite_positive_close.py` | 修改 | 5 个正式库只读断言改用只读专用连接 |
| `reports/phase3B9_12_0A_test_isolation.md` | 新增 | 本报告 |
| `reports/evidence/phase3B9_12_0A/` | 新增 | 各轮测试日志、数据库前后指纹、静态扫描与守卫探针输出 |
| `CHANGELOG.md` | 修改 | 追加 3B-9.12 0A 记录 |

未修改 `app/`、`data/`、`registry.json`、任何原始响应 `.bin`/`.meta.json`、DSH 任务配置、基金样本或门禁值。

## 2. 问题、原风险与修复方式

### 2.1 直写正式库的测试

**对象：** `tests/test_3b6_2_3_0_3_h30184_repair.py::test_transaction_rollback_on_wrong_scope`

**原来的风险：**

- 用普通 `sqlite3.connect(ROOT / "data" / "fund_agent.db")` 以可写方式打开正式业务库。
- 虽然 `WHERE trade_date='NOT_EXIST'` 预期命中 0 行且异常回滚，但一旦条件写错、连接配置异常或回滚逻辑失效，就可能直接写正式库。
- 原测试的事务只命中 0 行，没有真实改变任何值，因此不能证明“发生错误写入后回滚确实恢复了数据”。

**修复：**

- 改用 `temp_db_copy` fixture：用 `mode=ro` 源连接 + SQLite backup API 将正式库完整复制到 pytest `tmp_path` 下的临时文件，只把 `db_module.settings` 指向副本；副本可写。
- 测试明确断言副本路径不是正式库路径。
- 在副本上故意让错误范围命中两条真实记录（`H30184` 的 `2004-01-01` 与 `2013-06-28`），真实执行 `UPDATE quality_status='rejected', quality_note='__wrong_scope__'`；因 `rowcount == 2 != 1` 抛出 `RuntimeError`；随后断言两条记录全部恢复原值、总行数不变。
- 该用例现在能发现“错误范围命中多行”“异常时没有回滚”“回滚没有恢复原值”三类错误；所有写操作只发生在临时副本。

### 2.2 默认测试访问真实外网

**对象：** `tests/test_3b6_2_3_2_1_1_calendar_fix.py::test_szse_month_vs_day_cross_check`

**原来的风险：**

- 直接 `urllib.request.urlopen` 访问 `www.szse.cn` 真实接口，默认全量测试依赖外部网络。
- `except Exception: pytest.skip(...)` 会把网络不可用、接口变化等失败静默降级为跳过，无法区分“验证通过”和“根本未验证”。

**修复：**

- 删除真实网络调用及 skip 兜底。
- 新增离线 fixture `tests/fixtures/szse_day_2018-06-18.json`：固化原测试所验证的单日接口响应摘要（`code=0`、`data={}`；文件内 `_meta` 记录 date、purpose、source_url）。该 fixture 不是原始抓包文件，本轮未重新联网。
- 保留交叉验证核心逻辑：读取现有月度原始归档 `reports/evidence/phase3B6_2_3_2_1_1/szse_monthly/2018-06.json`，取 `2018-06-18` 的 `jybz=="0"`；读取单日 fixture 并断言 `code==0` 且数据为空；再分别计算两边的“是否交易日”布尔值，断言均为 False 且一致。
- 验证范围：离线复核两个固化来源对该日状态的一致性；不再验证深交所接口当前在线可用性（这属于外部联网测试，不是默认单元测试范围）。

**额外运行时护栏（`tests/conftest.py`）：**

- `pytest_configure` 在测试进程内包装 `socket.getaddrinfo`、`socket.socket.connect`、`socket.socket.connect_ex`。
- 非 loopback（仅允许 `localhost`、`127.0.0.1`、`::1` 及非 IP 的本机地址形态）的外部解析/连接抛出 `RuntimeError: 默认测试禁止真实外网连接…`，并记录到 `_BLOCKED_NETWORK_CONNECTIONS`。
- `default_network_guard` session autouse fixture 收尾断言记录列表为空；即使测试代码吞掉异常或 `skip`，只要尝试过外网连接，整个测试会话最终也会失败。

### 2.3 正式数据库安全守卫与只读强制

**对象：** `tests/conftest.py`

**原来的风险：**

- 只检查 `mtime_ns` 与文件大小；同大小、恢复 mtime 的内容变化会被漏掉；未核对 SHA256 与 `integrity_check`。
- 大量历史测试通过 `get_connection()`（默认参数）、`get_cal_connection()` 或内部默认路径访问正式库，连接对象本身可写；即使多数只做 SELECT，也没有代码级只读约束。
- 没有可复用的“真实数据可写临时副本”fixture，需要测试真实库数据的用例容易直接连正式库。

**修复：**

1. **SHA256 内容指纹守卫**
   - `production_db_fingerprint()` 计算 `exists`、`sha256`、`size`、`mtime_ns`、`integrity_check`（以 `mode=ro` 执行完整性检查）。
   - `production_db_guard` 在测试执行前抓取指纹，整轮结束后调用 `assert_production_db_unchanged()` 对比；任一字段变化即抛 `AssertionError`，消息列出 before/after 字段值。
   - 每次运行比较的是“本轮测试开始前 vs 结束后”的实际指纹，没有写死预期哈希可被更新；不提供“改常量使失败消失”的路径。
2. **测试进程级强制只读**
   - `pytest_configure` 包装 `sqlite3.connect`：任何目标路径解析后等于正式库的普通路径、`Path` 或 SQLite URI，一律改用规范化 `mode=ro` URI 打开，并执行 `PRAGMA query_only = ON`。
   - 覆盖无参 `get_connection()`、`cl.get_cal_connection()`、`build_practical_report("...")` 内部默认连接等隐式打开路径，不依赖每个测试自觉传只读参数。
   - 临时库、内存库与 `temp_db_copy` 不受影响，保持可写；测试结束恢复原始 `sqlite3.connect`。
3. **显式临时库 fixture 与 helper**
   - `temp_db`：保持原语义，补充断言临时路径不等于正式库路径。
   - 新增 `temp_db_copy`：只读备份正式库到 `tmp_path/production_copy.db`，返回可写副本并将 `db_module.settings` 重定向至副本；调用方只可写副本。
   - 新增 `readonly_production_connection()`：给纯只读断言用的 `mode=ro` 上下文连接，`row_factory=sqlite3.Row`，不会执行 `BEGIN IMMEDIATE`。
4. **边界**
   - `PRODUCTION_DB_PATH` 在 conftest 导入时固定解析；不因测试内 monkeypatch 而改变保护对象。
   - 指纹文件读取不受 `sqlite3.connect` 包装影响；只读执行 `PRAGMA integrity_check` 不修改文件内容/mtime。

### 2.4 全量运行时新发现：14 个测试以写事务打开正式库

**现象与风险：**

- 第一次完整运行（无 `--deselect`）出现 **14 failed, 4582 passed, 1 warning**，全部位于三个历史测试文件：
  - `tests/test_3b6_0_2_1_raw_quality_and_basis.py`：4 个
  - `tests/test_3b6_0_2_2_effective_observations.py`：5 个
  - `tests/test_3b6_0_2_3_finite_positive_close.py`：5 个
- 失败原因统一为 `sqlite3.OperationalError: attempt to write a readonly database`，发生在 `app/fund/index_layer.py:111` 的 `conn.execute("BEGIN IMMEDIATE")`。
- 这些测试实际只做 `SELECT`/只读评估，却调用了无参 `get_index_connection()`；该连接函数默认打开正式库并执行 `BEGIN IMMEDIATE`（写事务入口）。若不加只读守卫，它们在正常测试中会以可写事务打开正式库；本轮守卫生效后被拦截，**正式库未被改动**。

**修复：**

- 在 `tests/conftest.py` 增加 `readonly_production_connection()`。
- 只把 3 个文件中 **无参** `get_index_connection()` 断言改为 `readonly_production_connection()`；共 14 处：
  - `test_3b6_0_2_1_raw_quality_and_basis.py::test_K_production_all_indices_unknown`、`test_L_production_composites_none_reproducible`、`test_M_production_index_rows_unchanged`、`test_N_production_basis_not_touched_by_tests`
  - `test_3b6_0_2_2_effective_observations.py::test_G_production_composites_none_reproducible`、`test_H_production_indices_all_unknown`、`test_H2_production_index_rows_unchanged`、`test_H3_production_all_indices_assessed_unavailable`、`test_H4_stale_component_flag_does_not_leak`
  - `test_3b6_0_2_3_finite_positive_close.py::test_production_no_infinite_close`、`test_production_zero_close_never_counted`、`test_production_index_rows_unchanged`、`test_production_indices_all_unknown`、`test_production_composites_none_reproducible`
- 带临时库路径参数的 `get_index_connection(path)` 调用保持不变，继续在临时库上验证写入/评估逻辑。
- 三个文件重跑 **78 passed in 29.57s**；最终全量 **0 failed**。

### 2.5 Sharpe 空断言

**对象：** `tests/test_3b5_5_quality_framework.py::test_sharpe_never_zero_filled`

**原来的风险：**

- `build_indicator_grades(build_practical_report("022010", db) and {字面量字典})` 中，报告对象为真值，`and` 永远返回后面的硬编码字典；实际 Sharpe 输出完全未参与评级。
- 即使真实报告返回 `status="ok"` 或 `value=0`，原测试仍会通过，不能保护“不得 0 填充”。

**修复：**

- 调用真实 `report = build_practical_report("022010", db)`，断言 `report["status"] == "found"`。
- 从真实报告读取 `report["7_return_risk"]["risk_adjusted"]["sharpe"]`，断言状态属于 `not_available`/`insufficient_data` 且 `value is None`。
- 将该真实 Sharpe 结果传入 `grade_sharpe(actual_sharpe)`，断言评级为 `LEVEL_D`、`status != "ok"`、`value is None`，且 `limitation` 明确包含“0”和“冒充”。
- 同时断言报告内已集成的 `5_indicator_grades.indicators.sharpe` 为 `LEVEL_D`、`value is None`。
- 该测试在改写后立即通过，是因为生产端现有 Sharpe 输出与评级已正确；修复对象是空断言测试本身，未修改业务评级代码。

## 3. 新增与修改测试用例

### 3.1 新增 `tests/test_test_isolation_guards.py`（3 个）

1. `test_fingerprint_detects_content_change_with_same_size_and_mtime`
   - 临时 SQLite 写入 `aaaa`，取指纹；同长度改为 `bbbb` 后用 `os.utime` 恢复原 mtime。
   - 断言 size、mtime 不变、SHA256 变化、`integrity_check=="ok"`；断言 `assert_production_db_unchanged()` 抛出包含“发生变化”的 `AssertionError`。
   - 证明 SHA256 守卫能捕获仅靠 size/mtime 无法发现的内容变化。
2. `test_production_connection_is_forced_readonly_in_tests`
   - 测试进程内调用 `sqlite3.connect(PRODUCTION_DB_PATH)`，断言 `PRAGMA query_only == 1` 且 `PRAGMA database_list` 文件路径等于正式库。
   - 只读连接，不执行任何写 SQL；证明包装器对正式库强制只读。
3. `test_temp_db_copy_is_writable_and_isolated_from_production`
   - 使用 `temp_db_copy`：断言副本路径不等于正式库；通过 `sqlite3` 与 `db_module.get_connection()` 向副本写入探针表两行；断言副本可读回 2 行；断言正式库指纹前后完全一致。
   - 证明副本可写且设置重定向生效，同时不触碰正式库。

### 3.2 修改的既有测试

- `test_3b6_2_3_0_3_h30184_repair.py::test_transaction_rollback_on_wrong_scope`
- `test_3b6_2_3_2_1_1_calendar_fix.py::test_szse_month_vs_day_cross_check`
- `test_3b5_5_quality_framework.py::test_sharpe_never_zero_filled`
- 上述 3.4 节列出的 14 个索引层正式库只读断言（仅替换连接方式，不改断言）

## 4. 各轮测试命令与结果

以下命令均在 `D:\ymy\jj-agent` 下、`PYTHONUTF8=1`，使用 `.\.venv\Scripts\python.exe`。

### 4.1 先失败阶段（RED）

**命令 A：**
```powershell
python -m pytest tests\test_test_isolation_guards.py "tests/test_3b6_2_3_0_3_h30184_repair.py::test_transaction_rollback_on_wrong_scope" "tests/test_3b6_2_3_2_1_1_calendar_fix.py::test_szse_month_vs_day_cross_check" "tests/test_3b5_5_quality_framework.py::test_sharpe_never_zero_filled" -q -p no:cacheprovider
```
**结果：** `1 error in 2.19s`，exit 2；`test_test_isolation_guards.py` 因 `PRODUCTION_DB_PATH` 尚未实现而 `ImportError`。

**命令 B（观察其余三个目标）：**
```powershell
python -m pytest "tests/test_3b6_2_3_0_3_h30184_repair.py::test_transaction_rollback_on_wrong_scope" "tests/test_3b6_2_3_2_1_1_calendar_fix.py::test_szse_month_vs_day_cross_check" "tests/test_3b5_5_quality_framework.py::test_sharpe_never_zero_filled" -q -p no:cacheprovider
```
**结果：** `1 failed, 1 passed, 1 error in 4.30s`，exit 1。
- 回滚测试：`ERROR`，`temp_db_copy` fixture 尚未实现。
- 日历测试：`FAILED`，离线 fixture 文件尚不存在（`FileNotFoundError`）。
- Sharpe 测试：`PASSED`（生产端行为本已正确，仅测试断言空转；改写后立即通过，未改生产代码）。

### 4.2 目标测试（GREEN）

```powershell
python -m pytest tests\test_test_isolation_guards.py "tests/test_3b6_2_3_0_3_h30184_repair.py::test_transaction_rollback_on_wrong_scope" "tests/test_3b6_2_3_2_1_1_calendar_fix.py::test_szse_month_vs_day_cross_check" "tests/test_3b5_5_quality_framework.py::test_sharpe_never_zero_filled" -q -p no:cacheprovider
```
**结果：** `6 passed in 29.18s`，exit 0。

### 4.3 相关历史测试

```powershell
python -m pytest tests\test_test_isolation_guards.py tests\test_3b6_2_3_0_3_h30184_repair.py tests\test_3b6_2_3_2_1_1_calendar_fix.py tests\test_3b5_5_quality_framework.py tests\test_3b6_2_3_2_1_calendar.py tests\test_3b6_2_3_2_1_2_calendar_full.py tests\test_3b6_2_3_2_1_2_1_sse_crossyear.py tests\test_3b6_2_3_2_1_2_1_1_evidence_basis.py tests\test_3b4_3_data_quality.py tests\test_3b4_4_data_gap.py tests\test_3b5_0_research_framework.py tests\test_3b5_3_2_fk_serialization.py tests\test_3b5_3_user_ingest.py tests\test_3b5_4_multi_type.py tests\test_3b5_5_1_peer_annualized.py tests\test_3b6_0_1_1_index_verify.py tests\test_3b6_0_1_benchmark_audit.py tests\test_3b6_0_2_index_layer.py tests\test_3b6_1_0_1_audit_fix.py tests\test_3b6_1_0_2_consistency.py tests\test_3b6_1_0_3_coverage.py tests\test_3b6_1_0_audit.py tests\test_3b6_1_1_1_raw_csv_scan.py tests\test_3b6_1_1_bond_yield.py tests\test_3b6_1_2_benchmark_audit.py -q -p no:cacheprovider
```
**结果：** `946 passed in 416.37s (0:06:56)`，exit 0。

### 4.4 第一次完整测试（发现 14 个写事务风险）

```powershell
python -m pytest -q -p no:cacheprovider
```
**结果：** `14 failed, 4582 passed, 1 warning in 1341.47s (0:22:21)`，exit 1。
- 无 `--deselect`、无 `--ignore`、无跳过。
- 14 个失败均为 2.4 节所述 `BEGIN IMMEDIATE` / `attempt to write a readonly database`，由新只读守卫触发；正式库未改变。
- 当日志保存在 `reports/evidence/phase3B9_12_0A/full_pytest.log`，未删除失败证据。

### 4.5 修复 14 个写事务后的相关三文件

```powershell
python -m pytest tests\test_3b6_0_2_1_raw_quality_and_basis.py tests\test_3b6_0_2_2_effective_observations.py tests\test_3b6_0_2_3_finite_positive_close.py -q -p no:cacheprovider
```
**结果：** `78 passed in 29.57s`，exit 0。

### 4.6 最终完整测试（最终代码，无排除项）

```powershell
python -m pytest -q -p no:cacheprovider
```
**结果：** `4596 passed, 1 warning in 1249.67s (0:20:49)`，exit 0。
- 日志：`reports/evidence/phase3B9_12_0A/full_pytest_final.log`
- 唯一 warning：`.venv/Lib/site-packages/fastapi/testclient.py` 的 StarletteDeprecationWarning（httpx/testclient，既有依赖警告，不是失败或跳过）。

### 4.7 全量结果汇总

| 项目 | 最终完整运行 |
|---|---:|
| passed | **4596** |
| failed | **0** |
| skipped | **0** |
| errors | **0** |
| deselected | **0** |
| warnings | 1（StarletteDeprecationWarning，既有依赖） |
| exit code | 0 |
| 耗时 | 1249.67s（20:49） |

## 5. 正式数据库前后指纹

| 项目 | 修改前 | 全量测试后 | 是否变化 |
|---|---|---|---|
| SHA256 | `e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b` | 同左 | 否 |
| 文件大小 | 401,461,248 字节 | 同左 | 否 |
| mtime_ns | 1796087364436571000 | 同左 | 否 |
| `PRAGMA integrity_check` | `ok` | 同左 | 否 |
| `fund_nav_daily.daily_return` 非空 | 0 | 同左 | 否 |
| `acc_nav` 缺失（净值型） | 83 | 同左 | 否 |

- `db_before.json` 与 `db_after.json` 整对象比较：完全相等。
- 全量测试过程中测试进程对正式库的所有连接均被强制为只读；未执行任何业务写入。
- 前瞻注册表 `data/forward_observation/registry.json` `git hash-object` = `c130e310803058f8876f4e446e82f9014bf0742b`，等于 `HEAD` 中对象哈希；未修改。任何 `.bin`/`.meta.json` 未动（Git 工作区无 data 变更）。
- 三项业务门禁仍为 `ready_for_backtest=False`、`ready_for_formal_ranking=False`、`benchmark_fully_reproducible=False`。
- 未修改 `app/` 下任何业务代码；未修改 DSH 调度任务、样本数量或其他业务配置。

## 6. 外网访问检查结果

1. **源码修复**
   - `tests/test_3b6_2_3_2_1_1_calendar_fix.py` 已删除 `urllib.request` 与 `urlopen`；不再有真实联网测试或网络 skip。
2. **静态 AST 扫描**（排除 conftest 守卫自身；结果保存于 `static_isolation_scan.txt`）
   - `tests/` 中活跃网络 API 调用（`urllib.request.urlopen`、`requests.get/post/request`、`httpx.get/post/request/Client`、`socket.create_connection` 等）数量：**0**。
   - 关键字扫描 `urllib.request|urlopen(|requests.(get|post|request)(|httpx.(get|post|request|Client)(|socket.create_connection(`：**无命中**（剩余 `http://` 字样仅出现在测试数据/字符串断言中，不是调用）。
   - 直接 `sqlite3.connect` 提及正式库路径的调用：21 处，全部为显式 `mode=ro` 或被 conftest 强制只读守卫覆盖；无参 `get_index_connection()` 调用：**0**。
3. **运行时守卫**
   - 完整测试会话在 `default_network_guard` 下运行；外部连接/解析会被立即拒绝并记录，若记录非空 session fixture 收尾会 `AssertionError`。最终全量 exit 0 表明没有发生任何被拦截的外网尝试，也没有测试以 `except`/skip 隐藏外网访问。
   - 独立守卫探针输出（`guard_runtime_probe.txt`）：
     - `NETWORK_GUARD=BLOCKED 默认测试禁止真实外网连接：('example.com', 443)`
     - `PROD_QUERY_ONLY 1`
4. **边界说明**
   - 网络守卫在 pytest 当前进程生效；测试中启动的子进程（仅本地 `git cat-file`、超时测试子进程等）不受同一 Python socket 包装约束，但源码检查确认没有外部网络调用。
   - 深交所接口本轮未做在线实时验证（默认测试改为离线 fixture）；这不影响默认测试无外网访问的结论。

## 7. 仍未解决的测试隔离问题与风险

- 默认 pytest 进程内：**未发现遗留的“可写打开正式库”或“默认访问真实外网”测试**；所有已知问题已修复并通过最终全量。
- 残余风险（不阻塞本轮验收，后续 CI 阶段可加固）：
  1. 运行时守卫依赖 pytest 正常加载 `tests/conftest.py`。若绕过 pytest 直接以脚本方式执行测试函数，或以后新增显式关闭 conftest 的运行方式，不会获得该层进程内保护；应通过标准 pytest 入口运行。
  2. 一些历史测试仍通过无参 `get_connection()`/默认设置读取正式库；在 pytest 下已被强制只读，不会写库；但这不是源码显式 `mode=ro`，可读性上不如 `readonly_production_connection()` 明确。后续新增测试应优先用只读 helper 或 `temp_db_copy`。
  3. `temp_db_copy` 会按需复制约 400MB 正式库，增加少量测试时间（当前相关测试 29 秒级）；这是隔离换来的成本，不是失败。
  4. 仓库当前未配置 CI（无 GitHub Actions 等）；本轮未新增 CI。后续若启用 CI，建议直接运行标准全量 pytest，以继承 conftest 的 SHA256/只读/外网守卫。
  5. 本轮不审也不修 `0B` 的数据写入业务代码、算法、回测及调度；按用户指令停在本批 0A。

## 8. 结论

阶段 3B-9.12 第一批 0A 已完成：直写正式库测试迁移到临时副本、真实联网测试改为离线 fixture、正式库守卫升级为 SHA256 + size + mtime + integrity_check、测试进程强制正式库只读、Sharpe 空断言改为真实输出校验，并额外清理 14 个以 `BEGIN IMMEDIATE` 写事务访问正式库的只读断言。最终完整 pytest 无排除项 **4596 passed / 0 failed / 0 skipped**，正式库与冻结业务资产未发生变化。

（完）
