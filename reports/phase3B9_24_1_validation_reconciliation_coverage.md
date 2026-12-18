# 阶段 3B-9.24.1 验证流程全部内部回测账本对账覆盖补齐

- 执行日期：2026-12-18（Asia/Shanghai）
- 基线提交：`40a351dadb0728eb1f8ae65d2e0ecbee44b5efa0`（执行前本地/GitHub/Gitee 三方一致）
- 范围：只补验证流程的对账覆盖（regime / benchmark / insufficient 压力 / 最终汇总 fail closed），不改账本公式、不改策略参数/撮合/收益算法、不改正式数据库、历史记录、门禁、前瞻数据、23:00 定时任务或样本数量。
- 结论：**验证流程所有已完成的内部回测（样本内选参、样本外、Walk-Forward 训练/测试、市场环境分类、全部成功基准、全部已完成压力测试含 sparse_data 与 insufficient）都必须真实对账；任一已完成回测对账失败或缺 `reconciliation_ok`，最终汇总即为 False 且不得正式通过；完整 pytest 4869 passed, 1 warning in 1789.08s（29:49），0 failed、0 skipped、exit 0。**

## 1. 修复前审计（3B-9.24 验收遗漏）

| 路径 | 修复前行为 | 缺口 |
|---|---|---|
| `_build_regime_payload()` | 直接 `BacktestEngine.run()` + `risk_return_series()`，从不调用 `reconcile()` | regime 回测对账完全缺失，主回测成功可掩盖 regime 账本错误 |
| `_build_benchmarks_rows()` | 成功行带 `_run_backtest` 的 metrics（当时含真实对账字段），但最终汇总从不收集 `bench_rows` | 基准对账失败/缺字段不进最终结论 |
| `_run_data_stress()` insufficient | 回测成功后 `metrics = {}` 清空再返回行 | 对账状态随 metrics 一并丢失，最终汇总按“metrics 为空跳过”漏检 |
| `_run_validation_unlocked()` 汇总 | 只收集 IS/OOS/WF/stress 中“恰好含 `reconciliation_ok` 键”的 payload 再 `all(...)` | 缺字段即被过滤，等价于把缺失当成功；regime/benchmark 根本不在收集范围 |

## 2. 本阶段修复（仅 `app/validation/runner.py`）

### 2.1 统一收集器

- 新增上下文收集器 `_collect_reconciliations()` / `_record_reconciliation()`：`_run_validation_unlocked` 在审计绑定后开启收集，`_run_backtest` 每次完成内部回测后（计算 payload 后、正式阻断判定前）按审计上下文标签（role:scenario）登记其实测 `reconciliation_ok` 与错误列表。Walk-Forward 的全部候选训练回测也由此覆盖，不再只看最终选中的那一条。
- 新增统一汇总 `_summarize_validation_reconciliation(...)`，覆盖来源：
  - 收集器全部条目（IS/OOS/WF 全部候选/regime/benchmark/stress 的每次 `_run_backtest`）；
  - IS/OOS metrics（行级复核）；
  - WF 窗口：success 窗口的 train/test metrics 必须各自含键且为 True；failed 窗口若已保存 train payload 同样必须为 True；`insufficient_data` 窗口（未运行回测）不计入；
  - regime：`labels_available=True`（回测已完成）时顶层 `reconciliation_ok` 必须为 True；
  - benchmark：`status=success` 行的 metrics 必须含键且为 True；`insufficient_data`（覆盖不足、未完成）与 `failed`（异常未完成）行不计入对账要求，与“已完成但对账失败”明确区分；
  - stress：success 行 metrics 必须为 True；sparse_data 走同一规则；insufficient 行按顶层保存的独立对账字段判断。
- 汇总规则 fail closed：任一应检条目缺键、为 None 或不为 True，整体即 False；错误列表逐条带来源标签（如 `reconciliation_ok` 缺失、benchmark 本体错误）。最终 `decide_conclusion` 只接受该汇总布尔，summary/notes 同步落盘（沿用 3B-9.24 的 `reconciliation_ok/reconciliation_errors`）。

### 2.2 市场环境分类回测统一走 `_run_backtest`

- `_build_regime_payload` 不再直接构造引擎，改为调用 `_run_backtest(..., role=ROLE_REGIME, scenario_key=proxy)`：正式模式先真实对账（失败抛 `ValidationError`，regime 不再把它降级成 labels unavailable）再按既有顺序登记（存在性凭证先于关联，审计错误仍向外传播）；沙盒模式保留 payload 的失败状态并写入 payload 的 `reconciliation_ok/reconciliation`。
- regime payload 成功返回时新增顶层 `reconciliation_ok/reconciliation`（来自同一次真实对账）。

### 2.3 基准回测纳入汇总

- 基准成功行 metrics 本就来自 `_run_backtest` 的真实 payload；本阶段由统一汇总显式收集：成功行缺键或 False 均使整体失败（标签 `benchmark:<key>`）。
- 覆盖不足行（`insufficient_data`）与异常失败行（`failed`）不是已完成回测，不要求对账字段，避免与“已完成但对账失败”混淆；正式模式下 `_run_backtest` 自身的对账失败仍先抛 `ValidationError` 阻断。

### 2.4 insufficient 压力场景保留对账

- 指标隐藏行为保留：`sharpe_ratio/cagr` 判定后仍清空 `metrics`，对外仍为 `{}`。
- 清空前先独立保存 `reconciliation_ok/reconciliation` 并写入行顶层，同时记录 `backtest_completed`（`run_error is None` 且确有回测 payload）。
- 最终汇总读取行顶层字段：已完成但缺键/失败计失败；因样本不足没跑成的场景（`backtest_completed=False`）不计入，避免与已完成对账失败混淆。

## 3. 专项测试（对应任务 12 项）

新增 `tests/test_3b9_24_1_validation_reconciliation_coverage.py`（13 项）：

| # | 场景 | 路径与断言 |
|---|---|---|
| 1 | regime 对账成功真实进入 payload | 真实 `_regime_fixture` + 真实引擎/reconcile，断言 `reconciliation_ok is True` 且 errors 为空 |
| 2 | regime 对账失败、正式模式阻断 | 同 fixture + reconcile 打桩失败 → `_build_regime_payload` 抛 ValidationError（含“对账”） |
| 3 | regime 对账失败、沙盒保留状态 | sandbox 配置 + 打桩失败 → labels 正常但 `reconciliation_ok is False`、错误逐字保留 |
| 4 | benchmark 对账失败使最终汇总失败 | 真实 `_build_benchmarks_rows`（`_run_backtest` 边界打桩为失败 payload）→ 汇总 False 且错误带 benchmark 标签 |
| 5 | benchmark 缺 `reconciliation_ok` 使汇总失败 | 同上打桩空 payload → 成功行 metrics 为空 → 汇总 False 且错误点名缺字段 |
| 6 | insufficient 清空 metrics 后对账仍保留 | 真实 `_run_data_stress`（回测边界打桩）→ `metrics=={}` 但顶层对账 True，汇总可读为 True |
| 7 | WF 已完成窗口缺对账字段使汇总失败 | success 窗口 train_metrics 缺键 → False 且错误点名 train 与缺失字段 |
| 8 | stress 已完成回测对账失败使汇总失败 | cost 压力成功行 payload False → False 且错误带 stress 标签 |
| 9 | 全部 True 才允许汇总 True | 真实 regime payload + benchmark 成功行 + IS/OOS True → True |
| 10 | 主回测通过不能掩盖 regime 失败 | 真实 regime 构建（沙盒打桩失败）+ IS/OOS True → 汇总 False，`decide_conclusion` 非通过且理由含对账 |
| 11 | 主回测通过不能掩盖 benchmark 失败 | 真实 benchmark 构建（失败 payload）+ IS/OOS True → 汇总 False |
| 12 | 对账来自真实 reconcile | 成功用例走真实引擎与真实 `reconcile()`（无打桩断言 errors 为空）；收集器用例走真实 `_run_backtest` 路径，`_metrics_payload` 被打桩缺字段时收集器登记为 None 并使汇总失败，证明不是硬编码 True 蒙混 |

## 4. 测试结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 专项 RED（修复前） | 13 failed（统一汇总/收集器/regime 对账字段均不存在） | `red_new_tests.log` |
| 专项 GREEN | **13 passed in 25.37s** | `green_new_tests.log` |
| 相关历史回归（验证/重放/审计/公司行为/门禁与账本专项等 14 文件） | **509 passed, 1 warning in 230.88s** | `related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **FULL_PYTEST_RESULT** | `full_pytest.log` |

## 5. 安全与兼容证据

正式库前后只读快照完全一致（`formal_before.json` → `formal_after.json`，`unchanged` 九项均为 true）：

- SHA256：`5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`
- 大小：401,489,920 字节；`mtime_ns=1797570560352060800`；integrity `ok`；无 WAL/SHM/journal 侧车
- 59 张表；组合四表均为 0 行；backtest_runs 507、validation_runs 64（与基线一致，测试只用临时库）
- 净值最大日期 2026-11-23；前瞻 registry 与 62 个响应归档集合哈希不变
- 三门禁仍 False（source=`static_closed`，gate_version=`3B-9.23.v1`），前后一致

兼容说明（本阶段只改 `app/validation/runner.py`）：

- `_build_regime_payload` 对外签名与返回结构不变，只新增顶层对账字段；既有 regime 审计顺序（证据先于关联）、审计错误传播、labels 不可用降级路径保持不变（仅对账失败的正式阻断不再降级）。
- `_run_backtest` 新增收集登记，不改变其返回值与既有正式/沙盒语义。
- insufficient 行新增顶层键不影响既有 `metrics={}` 隐藏行为与判定逻辑。
- 未改账本公式、策略参数、撮合、收益算法与任何持久化结构。

## 6. 仍未解决的问题及影响

1. **汇总仍以行/payload 为复核单位（另有收集器全量登记）**：WF 未被窗口行保留的未选中候选靠收集器覆盖；若将来有绕过 `_run_backtest` 的直调引擎路径，必须同步登记收集器或补行级对账字段，否则汇总无法感知。
2. **失败/未完成行不计入对账要求**：benchmark 的 `failed` 行、WF 的 `insufficient_data` 窗口、insufficient 场景未跑成，均不是“已完成回测”；其业务失败另由既有状态/结论逻辑表达，不在本阶段对账汇总内。
3. **精确的逐条来源以收集器标签为准**：错误列表带 role:scenario 或行级标签，但不落逐条结果表；summary 只保存整体布尔与错误列表，逐条明细在当次运行的收集器与各行 payload 中。

（完）
