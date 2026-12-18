# 阶段 3B-9.23 回测运行时门禁强制执行与正式估值标签安全治理

- 执行日期：2026-12-18（Asia/Shanghai）
- 基线提交：`a5eb34d7d5740409acef41454bd2bc6e0e045c8e`（执行前本地/GitHub/Gitee 三方一致）
- 范围：审计并强制执行回测/验证/重放/API 的业务门禁；治理历史正式标签的展示兼容。**不修改正式数据库、不打开任何门禁、不改组合表/前瞻数据/23:00 定时任务、不删历史记录。**
- 结论：**三项业务门禁保持 False 且成为运行时强制门禁；正式回测/正式验证/正式重放/正式标记脚本在门禁关闭或未知时 fail closed 并返回结构化阻断原因；明确标记的研究沙盒仍可运行但不得输出正式结论；历史 `formal_valuation=true` 等旧字段原样保留（不删不伪造），API/报告新增当前门禁判断后不再把历史 True 解释为当前正式有效；完整 pytest 4842 passed, 1 warning in 1660.92s（27:40），0 failed、0 skipped、exit 0。**

## 1. 审计结果：门禁调用链与绕过点（修复前）

### 1.1 门禁事实来源（修复前）

- `app/fund/benchmark_engine/service.py::overall_gate()` 与 `app/fund/benchmark_engine/integration.py::gate_state()` 各自硬编码三门禁 False，**全仓无调用方**（`overall_gate()/gate_state()` 调用搜索为 0）。
- `app/fund/research/engine.py::_gate()`、`scoring.py`（3 处）、`peer_engine.py`、`practical_report.py::GATE`、`ingest_user_funds._impl::gate()`、`tr_history_quality.py`、`app/portfolio/analysis.py` readiness、`app/fund/research/__main__.py` 各自硬编码 False——报告之间靠人工保持一致，无运行时消费者。
- 结论：修复前不存在被生产路径消费的门禁事实来源；报告里的 False 只是展示，不阻断任何执行。

### 1.2 回测执行入口（修复前）

| 入口 | 是否读业务门禁 | 正式标签来源 | 绕过方式 |
|---|---|---|---|
| `BacktestEngine`（`app/backtest/engine.py`） | 否 | 初始化即 `accounting_basis=formal_receivable`、`formal_valuation=True`（公司行为禁用时才降级） | 任意调用方构造默认配置即可得到正式估值结果 |
| `scripts/run_backtest.py` | 否 | 直接运行引擎并 `save_result` 落库 | 无任何门禁参数/检查 |
| `app/validation/runner.py::run_validation` | 否 | `_require_formal` 只校验结果的会计双字段，不读业务三门禁 | 门禁关闭仍可产出正式验证结论（通过/有条件通过） |
| `app/replay/runner.py::replay_backtest/replay_validation` | 否 | 只校验会计双字段与 `accounting_version` | 与业务门禁脱钩，可在正式库打正式重放标记 |
| `scripts/replay_*.py` | 否 | 透传重放库函数 | 无门禁参数 |
| `scripts/finalize_replay_records.py` | 否 | 直接 `UPDATE ... accounting_version=ca-v2-receivable` | **最直接的绕过**：不运行回测即可给历史记录打正式会计标记 |
| `scripts/report_backtest_3a.py` | 否 | 展示账本核对“通过” | 易被误读为正式通过（报告已声明仅验证引擎） |

### 1.3 API 与历史结果（修复前）

- `app/backtest/api.py::get_run/list_runs` 把 `summary_json` 里的 `formal_valuation` 提升为顶层字段；`formal_valuation_of` 的规则是“显式 True 或 `accounting_basis=formal_receivable` 即 True”，与业务三门禁无关。历史记录只要会计口径正式就显示正式，与当前门禁无关。
- `app/main.py` 的 `/api/backtests*`、`/api/validations*` 只读接口直接返回历史结论（`通过/有条件通过`、`validation_status`），不带当前门禁判断。
- `app/validation/audit.py::audit_trace` 返回每条内部回测的 `formal_valuation` 布尔与审计完整性状态，不区分历史会计标签与当前业务门禁有效性。
- `app/validation/runner.py::decide_conclusion()` 是纯证据函数，只返回通过/有条件通过/不通过三值，本身不读门禁（运行时由 runner 降级，见下）。

### 1.4 历史记录现状（只读统计，正式库）

执行前只读快照（`formal_before.json`）：正式库 59 表（55 原表+4 组合表，组合四表均为 0 行），`backtest_runs` 共 **507** 条：`summary_json` 中 `formal_valuation=True` 且 `accounting_basis=formal_receivable` 的 **496** 条，缺失标记 11 条，`formal_valuation=False` 0 条。`validation_runs`：success 60 条（不通过 36、有条件通过 24），failed 4 条。也就是说历史库里绝大多数回测都带正式会计标签，但业务三门禁始终 False——修复前这些标签会被 API 直接当作当前正式有效展示。

## 2. 本阶段修复：统一门禁与运行时强制

### 2.1 唯一事实来源 `app/gates.py`（新增）

- `GATE_KEYS`：`ready_for_backtest`、`ready_for_formal_ranking`、`benchmark_fully_reproducible`；`GATE_VERSION="3B-9.23.v1"`。
- `get_gate_state(provider=None)` 是全仓唯一读取入口：默认无注入时返回静态关闭状态（source=`static_closed`，status=`ok`，三门禁 False）。
- Provider 可注入（参数或 `gate_provider_override` 上下文），用于测试与受控调用；**缺字段、非布尔、非映射或 provider 抛错一律 fail closed**：返回 status=`unknown` 且三门禁全部 False，不保留局部 True，不把未知解释为 True。
- `require_gate/require_gates` 未开放/未知时抛 `GateBlockedError`，携带 `blocked_gates`、`required_gates`、`purpose`、完整 `gate_state`，且有 `as_dict()` 结构化输出。
- `assess_historical_run(summary)`：保留历史会计字段（`historical_accounting_basis/historical_formal_valuation/historical_is_formal_run`），另行给出 `current_gates/current_formal_valid/effective_formal_valuation/formal_status/block_reasons`。
- `report_gate_dict()` 每次调用重新读取当前状态，供报告使用，不在导入时冻结。

### 2.2 既有报告入口统一委托

- `overall_gate()`（benchmark service）与 `gate_state()`（integration）改为委托 `app.gates`，不再各自硬编码；返回仍包含既有三键（overall 额外保留 note 并新增 status/source/gate_version）。
- 研究/组合报告的硬编码门禁字典全部改为每次调用 `report_gate_dict()`：`app/fund/research/engine.py`（`_gate`、`analyze_universe`）、`scoring.py`（3 处 readiness/gate）、`peer_engine.py`、`practical_report.py`（`GATE` 常量改为 `_gate_report()` 实时函数，旧常量保留兼容）、`tr_history_quality.py`、`ingest_user_funds/_impl.py::gate()`、`app/portfolio/analysis.py` readiness、`app/fund/research/__main__.py`。
- 复查结果：`app/` 内 `"ready_for_*": False` 字面量只剩 `app/gates.py` 一处（静态关闭策略）；无任何 `True` 硬编码门禁。

### 2.3 回测引擎与配置

- `BacktestConfig.execution_mode` 新增 `formal|research_sandbox`（默认 `formal` 保持既有库调用语义；不进入 `as_dict/params_hash`，避免改变历史配置哈希与输入哈希）。
- `BacktestEngine.__init__`：formal 模式在加载日历前调用 `require_gate("ready_for_backtest")`，未知/关闭直接阻断；sandbox 记录门禁快照后继续运行，但结果固定 `accounting_basis=research_sandbox`、`formal_valuation=False`。
- `BacktestResult` 新增 `execution_mode/gate_state/effective_formal_valuation`；`effective` 当且仅当 formal 模式+正式会计口径+门禁 ok 且 ready_for_backtest=True。`as_meta()` 同步输出。
- `save_result` 落盘 summary 新增 `execution_mode/gate_state/effective_formal_valuation/gate_assessment`；sandbox 结果强制 `formal_valuation=False`。历史兼容字段 `accounting_basis/formal_valuation` 仍按会计口径落盘，不因业务门禁改写历史语义。
- 回测报告在头部输出执行模式、会计口径、历史正式标记、当前正式有效与三门禁状态；未正式有效时明确写“当前门禁未开放正式回测：本报告为研究沙盒结果（非正式估值）”，并声明账本核对通过只代表账目自洽。

### 2.4 验证入口

- `ValidationConfig.execution_mode` 新增 `formal|research_sandbox`（默认 `formal`；同样不进入 `params_hash`，历史 config_hash 不受影响）；`build_backtest_config` 透传到各内部回测。
- `run_validation()` 公开入口在加锁/落库前：formal 模式调用 `require_gate("ready_for_backtest")`，关闭/未知直接抛 `GateBlockedError` 且不创建验证记录；sandbox 放行。
- `_run_validation_unlocked` 同样在正式模式开头复查门禁（防内部直调绕过）。
- 沙盒模式：内部回测跳过 `_require_formal` 与正式审计登记（登记函数本身要求正式口径），验证记录仍正常保存网格/窗口/压力等研究证据，但 `decide_conclusion` 的通过/有条件通过被降级为 `研究结果（非正式）`，并在 notes/summary 中记录 `execution_mode/gate_state/formal_valid=False` 与门禁说明。
- `ValidationResult` 新增 `execution_mode/gate_state/formal_valid`（默认按沙盒/非正式构造，不默认声称正式）。
- 验证报告：头部输出三门禁与执行模式；非正式有效时结论区强制显示 `研究结果（非正式）`，即使底层证据结论为通过也不会输出正式通过。

### 2.5 重放入口与清单

- `replay_backtest/replay_validation` 新增 `execution_mode="formal"`（默认保持既有正式重放语义）与 `gate_provider`：正式模式在登记 attempt 前先读源记录再复查门禁，阻断时返回 `status=failed` 且 `reason/extra` 带结构化门禁信息，不新建回测/验证记录、不打正式标记。
- 沙盒重放：引擎以 sandbox 运行，跳过正式口径白名单与正式标记（不调用 `_stamp_replay_record/_stamp_replay_validation`、不关闭 supersession），attempt 终态为新增的 `research_success`（`STATUS_RESEARCH_SUCCESS`，不计入成功重放映射，不会当作正式成功跳过后续正式重放）。
- `replay_many` 透传执行模式与门禁 provider；单条门禁阻断不拖垮批量。
- `backtest_manifest/validation_manifest` 记录新增 `gate_assessment/current_gates/current_formal_valid/effective_formal_valuation/formal_status/formal_block_reasons`，原 `classification/replayable` 语义不变（参数可证明性仍是重放前置，执行时再过门禁）。

### 2.6 API 历史展示降级（不改历史数据）

- `app/backtest/api.py::get_run/list_runs`：保留兼容字段 `accounting_basis/formal_valuation`（历史会计标签），新增 `gate_assessment` 及平铺字段 `historical_*/current_gates/current_formal_valid/effective_formal_valuation/formal_status/formal_block_reasons`。门禁关闭时历史 True 仍可见，但 `current_formal_valid=False`、状态为 `historical_formal_but_current_gate_closed`。
- `app/main.py` 验证列表/详情：每条新增 `current_gates/current_formal_valid/effective_formal_valuation/formal_status/display_conclusion/stored_conclusion`；`conclusion` 原字段保留历史值，`display_conclusion` 在非当前有效时把通过/有条件通过降级为 `研究结果（非正式）`。内部回测列表逐条附加当前门禁评估。
- `app/validation/audit.py::audit_trace`：每条 link 新增 `current_formal_valid/current_gates`（按会计正式+当前门禁判断），顶层新增 `current_gates/current_formal_valid`；原 `audit_status/validation_status/accounting_version` 不变。

### 2.7 脚本入口

- `scripts/run_backtest.py`：新增 `--execution-mode`（默认 `research_sandbox`）；`--execution-mode formal` 时在 `init_db()` 之前复查门禁，阻断返回 exit 2 与结构化 JSON。输出新增执行模式/当前有效/门禁快照。
- `scripts/run_validation.py`：同样新增 `--execution-mode`（默认沙盒），formal 先于 `init_db()` 复查门禁，运行期再由 `run_validation` 复查；输出带执行模式与门禁状态。
- `scripts/replay_3a3_2.py` / `scripts/replay_validation_3a3_2.py`：新增 `--execution-mode`（默认沙盒）透传库函数；固定对照的内存回测显式 sandbox；成功判定接受 `research_success` 并以 RSCH 标记打印。
- `scripts/finalize_replay_records.py`：非 dry-run 写标记前复查 `ready_for_backtest`，关闭时 exit 2 且不打开数据库连接、不执行任何 UPDATE（dry-run 只读路径不变）。这是本阶段关闭的一条历史直写绕过通道。
- `scripts/report_backtest_3a.py`：限制说明新增“账本核对通过 ≠ 正式通过、历史标签以当前门禁判断为准”。

## 3. 历史标签兼容处理清单

| 历史字段/来源 | 本阶段处理 | 是否改库 |
|---|---|---|
| `backtest_runs.summary_json.formal_valuation/accounting_basis` | 原样保留；API 另加当前门禁评估；存储层只对新沙盒结果写 False | 否 |
| `backtest_runs.accounting_version` | 不回填；清单分类不变，仅新增当前有效字段 | 否 |
| `validation_runs.status/conclusion` | 原样保留；API 增加 `stored_conclusion/display_conclusion` 与当前有效判断 | 否 |
| `validation_runs.summary_json`（新记录） | 新增 execution_mode/gate_state/formal_valid 留痕 | 仅新记录 |
| `validation_backtest_runs.formal_valuation`（审计登记） | 正式登记要求不变；沙盒验证不进入正式审计登记 | 否 |
| `replay_attempts.status` | 新增 `research_success` 终态，与正式 `success` 分离 | 仅新尝试 |
| `overall_gate/gate_state` 及各报告硬编码 | 改为委托 `app.gates` 实时状态 | 否（代码） |
| `scripts/finalize_replay_records` 直写标记 | 写前门禁复查，关闭时拒绝 | 否（未执行） |

未对正式数据库执行任何批量 UPDATE/DELETE；历史记录不删除、不伪造参数或验证结果。后续如需历史数据迁移治理（例如给旧记录补当前门禁评估列），应单独提出方案并另行授权，本阶段不做。

## 4. 专项测试覆盖（任务要求逐项对应）

新增 `tests/test_3b9_23_gate_enforcement.py`（23 项，全部临时 SQLite / 注入 provider）：

1. 三门禁全 False 时正式回测被阻断：`test_default_gate_state_is_closed_and_single_source`、`test_formal_backtest_engine_blocked_when_gates_closed`。
2. 沙盒仍能运行且明确非正式：`test_research_sandbox_runs_and_is_explicitly_non_formal`。
3. 门禁读取失败拒绝正式执行：`test_gate_read_failure_blocks_formal_but_sandbox_still_runs`、参数化未知用例。
4. 状态未知拒绝正式执行：缺字段/非布尔 `1`/非映射参数化用例（全部按 False+unknown）。
5. API 不把历史 True 当当前正式：`test_api_historical_formal_true_is_not_currently_formal`（含列表接口与 DB 原文不变断言）。
6. 验证入口不能绕过：`test_run_validation_formal_blocked_by_closed_gates`（断言不落验证记录）、沙盒降级、重放正式阻断、三个脚本阻断。
7. 报告区分研究/正式：回测报告与验证报告用例。
8. 历史不删除/不伪造：API 用例断言 DB `summary_json` 前后字节不变；重放阻断断言源记录数不变。
9. 不同门禁组合：仅 ready_for_backtest 开放时正式回测可运行但正式排名仍阻断；`require_gates` 组合阻断原因精确到键。
10. 状态变化可追溯：`test_gate_state_traceable_snapshot_changes_with_provider` + 结果/落盘 `gate_state`（source/gate_version/status）断言；验证/回测 summary 留痕。

测试结果：

| 范围 | 结果 | 证据 |
|---|---|---|
| 门禁专项 RED | `app.gates` 不存在（collection error，exit 2） | `red_new_tests.log` |
| 门禁专项 GREEN | **23 passed in 21.10s** | `green_new_tests.log` |
| 相关历史回归（回测/验证/重放/审计/API/公司行为等 15 文件） | **462 passed, 1 warning in 281.44s** | `related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **FULL_PYTEST_RESULT** | `full_pytest.log` |

说明：11 个既有正式口径测试文件新增了显式自动夹具（打开三门禁作为测试前置条件），仅恢复其原有“门禁开放”假设，不修改任何断言；生产默认关闭由本专项覆盖。夹具使用进程级 provider 注入，子线程场景同样可见。

## 5. 正式数据库与门禁保护证据

测试与全部离线回归前后，正式库只读快照完全一致（`formal_before.json` → `formal_after.json`，`unchanged` 七项均为 true）：

- SHA256：`5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`（3B-9.22 迁移后基线，本阶段不变）
- 大小：401,489,920 字节；`mtime_ns=1797570560352060800`；integrity `ok`；journal_mode `delete`；无 WAL/SHM/journal 侧车
- 59 张表；组合四表均为 0 行；关键表行数不变（fund_nav_daily 245,656，净值最大日期 2026-11-23）
- 历史标签计数不变：backtest 507 条中 formal_true/basis_formal 各 496、missing 11；validation 状态/结论分布不变
- 三门禁：`get_gate_state()` 与 `overall_gate()` 均返回三项 False、status=`ok`、source=`static_closed`、gate_version=`3B-9.23.v1`（见 `formal_after.json` 的 `gates_after`）

- 前瞻 registry 与 62 个响应归档集合哈希前后一致（见 `formal_before.json` 与最终指纹日志）。
- 三项门禁执行前后均为 False（`app.gates` 默认静态关闭；`overall_gate/gate_state` 委托同一来源）。
- DSH 23:00 前瞻定时任务未修改（本阶段仅只读查看配置）。
- 组合四表保持 0 行，未创建真实组合数据。

## 6. 仍未解决的问题及影响

1. **门禁没有可切换的持久化来源**：当前唯一事实来源是代码内静态关闭策略（`app.gates._static_closed_provider`）。本阶段按要求不打开任何门禁；将来若要开放，必须修改该策略并走独立授权/审计，运行时入口会自动生效，无需再改各入口。
2. **历史记录的当前有效性是运行时评估**：API 按当前门禁实时降级展示，不落库。若将来门禁打开，历史正式会计记录会自动恢复为当前有效——这正是“以当前门禁为准”的预期语义；如需冻结历史时点判断，应另行设计数据迁移（不在本阶段）。
3. **`decide_conclusion` 纯函数仍返回三值**：它只表达证据结论，正式输出由 runner 按执行模式降级、报告按当前有效性再次降级；直接调用该纯函数并把返回值当正式结论的自定义调用方仍需走 `run_validation` 公开入口。
4. **直接调用 `_run_validation_unlocked` 或审计登记函数属于内部接口**：公开入口已强制门禁，内部函数在正式模式也会复查门禁；沙盒模式不进入正式审计登记。外部代码不应绕过公开入口。
5. **旧脚本默认模式变化**：`run_backtest.py/run_validation.py/replay_*.py` 默认改为研究沙盒；需要正式执行的调用方必须显式传 `--execution-mode formal`，且门禁开放后才会成功。自动化调用若依赖旧默认正式行为，需要同步更新参数。
6. **报告中的账本核对“通过”**：仅代表会计账目自洽，报告已明确声明不代表正式回测通过；正式有效性看执行模式与门禁快照。

（完）
