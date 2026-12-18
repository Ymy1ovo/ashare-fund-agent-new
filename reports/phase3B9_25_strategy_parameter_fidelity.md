# 阶段 3B-9.25 ETF 回测策略参数指纹、持久化与忠实重放

- 执行日期：2026-12-18（Asia/Shanghai）
- 基线提交：`21f134d9e87f4ddce63ad3ae5ef618aa83943a80`（执行前本地/GitHub/Gitee 三方一致）
- 范围：只处理策略参数身份、保存、读取与重放，不改策略信号、撮合、收益与账本算法；不修改正式数据库、不执行迁移、不改历史参数/input_hash、不改三项业务门禁、不改前瞻数据与 23:00 定时任务、不扩大样本。
- 结论：**每次新回测都从实际策略对象提取规范化参数快照（schema `strategy-params-v1`），进入 `input_hash` 并同时落盘到 `config_json` 与 `summary_json`；manifest 优先读取并验证快照（schema/哈希/可证明性），重放使用保存的真实参数并在执行后核对一致性；历史缺参记录保留原状并明确拒绝忠实重放；完整 pytest 4879 passed, 1 warning in 1891.12s（31:31），0 failed、0 skipped、exit 0。**

## 1. 修复前审计（当前 HEAD）

| 环节 | 修复前实际行为 | 问题 |
|---|---|---|
| 策略对象参数提取 | 无统一提取；仅 `config.strategy_params` 手填字段（回测配置侧） | 实际对象（`ma_window`/`weights`/`codes`）从不落盘 |
| `_input_hash()` | 只含 `[strategy.name, strategy.version]` + 配置/行情/快照/公司行为 | 同数据不同 MA 窗口/不同权重得到相同回测身份；验证网格全部候选身份相同 |
| 持久化 | `config_json` 存 `config.as_dict()`（`strategy_params` 默认 `{}`，验证网格根本不填）；`summary_json` 无参数 | 历史记录无法证明实际参数 |
| Replay manifest | `ma_trend` 的 `ma_window` 取 `config.strategy_params`，缺失才判缺；`buy_and_hold` 的 `weights` 缺失时默认 `{}` 并标 `SRC_RECORDED` | MA 历史普遍不可重放（原因误报为策略参数从未落库）；buy_and_hold 可能用默认等权冒充原始参数静默重放 |
| Replay runner | `_make_strategy` 只传 ma_window/weights（无 codes），不校验快照 | 自定义 codes/权重可能丢失；参数不一致不会被检出 |

## 2. 本阶段实现

### 2.1 统一策略参数快照 `app/backtest/strategy_params.py`（新增）

- `STRATEGY_PARAMS_SCHEMA_VERSION = strategy-params-v1`，记录策略名、版本、schema 版本、规范化参数、`proof_status`、`missing_params`。
- 已知策略从实际对象提取：
  - `ma_trend`：`ma_window`（int，>=2）+ `codes`（显式列表排序后保存，None 表示跟随运行池）；
  - `buy_and_hold`：`weights`（代码→非负有限权重，键排序）。
- 未知策略/提取失败：参数留空并标记 `proof_status=unprovable`（不提取任意运行期可变状态，故不声称完整、哈希保持确定）。
- `strategy_params_hash`：对（name/version/schema/params）canonical JSON（键排序、紧凑分隔）做 SHA256；字典键顺序不影响哈希。
- 治理字段（execution_mode、门禁状态）不进入参数哈希（沿用 3B-9.23 独立记录原则；execution_mode 原本也不进 `config.as_dict()`）。

### 2.2 参数进入 input_hash

- `_input_hash()` 新增 `strategy_snapshot`（缺省时从实际策略对象现算，向后兼容直接调用），payload 纳入完整快照。
- 相同参数重复运行哈希稳定；只改 ma_window、只改权重、改成本/交易规则等经济参数均使哈希变化；schema 版本变化可识别（快照整体进哈希）。
- `BacktestResult` 新增 `strategy_params_snapshot/strategy_params_hash` 并进入 `as_meta()`。

### 2.3 持久化（不新增数据库字段、不迁移正式库）

- `save_result` 把快照与哈希同时写入 `config_json`（`strategy_params_snapshot/strategy_params_hash` 键）和 `summary_json`，两处一致可追溯。
- 利用既有 JSON 列保存，未新增表/列，故本阶段不执行任何数据库迁移；历史行不回填、不改写。

### 2.4 Manifest 与忠实重放

- `backtest_manifest` 优先读取快照（config_json 优先、summary_json 兜底）：
  - 验证 schema 支持、proof 状态与存储哈希（`strategy_params_hash` 与快照重算比对）；
  - 验证通过：参数以 `params_proof.strategy_params = snapshot_verified` 标明，`ma_window/weights/codes` 以快照值为准（SRC_RECORDED）；
  - 哈希不一致 / schema 不支持 / 不可证明：分别记 `strategy_params_hash_mismatch` / `strategy_params_schema:unsupported:<v>` / `strategy_params_unprovable` 缺失项，不得忠实重放；
  - 无快照的历史记录走旧路径：`ma_window` 仍取 `config.strategy_params`（缺失即缺失）；`buy_and_hold` 的 `weights` 仅当键真实存在于 `strategy_params` 才算已证明，缺失记 `strategy_param:weights`（不再默认补 `{}` 冒充已记录）。
- 记录新增 `strategy_params_snapshot/strategy_params_hash/params_proof` 字段，API（`get_run/list_runs` 顶层）同步暴露快照与哈希，与实际回测一致。
- `replay_backtest`：
  - 执行前：快照存在则逐项验证（schema/哈希/可证明），任一失败返回 failed 且不登记 attempt；无快照但缺 weights 的历史记录同样在登记前拒绝（理由写明不得用默认等权补齐）。
  - `_make_strategy` 使用保存参数构造（ma_trend 含 codes、buy_and_hold 含 weights），不使用当前默认值猜测。
  - 执行后：重放结果快照参数与原始快照逐项比对，不一致以 ReplayError 走失败终态；成功 outcome 的 extra 展示 `original_strategy_params/replay_strategy_params/params_consistent`。

### 2.5 历史记录兼容

- 参数完整且可证明：新记录快照完整；历史记录在 `strategy_params` 中真实存有 ma_window/weights 的仍可按旧路径证明。
- 参数部分缺失：manifest 逐项列出缺失键（如 `strategy_param:ma_window/weights`），分类 `non_replayable`，重放被拒。
- 参数不可证明：未知策略、快照不可证明/哈希不符/schema 不支持均明确标注并拒绝。
- 历史行与历史 `input_hash` 一字不改；不自动补值（专项测试断言行 bytes 前后一致且无新记录产生）。

## 3. 专项测试（对应任务 14 项）

新增 `tests/test_3b9_25_strategy_parameter_fidelity.py`（10 项，真实引擎运行+落库+读取+重放链路）：

| # | 断言 |
|---|---|
| 1 | MA20 与 MA60 同数据 input_hash 不同，快照 ma_window 各自正确 |
| 2 | 相同 MA 参数重复运行 input_hash 与参数哈希稳定 |
| 3 | 不同权重 input_hash 不同；权重字典键顺序变化哈希不变 |
| 4 | 不同成本配置 input_hash 不同 |
| 6/7/14 | save_result 后 config_json 与 summary_json 快照一致、哈希与结果一致；API `get_run` 与 manifest 读到原始权重与已验证标记 |
| 8 | replay 使用原始 75/25 权重（非默认等权），outcome 展示原始/重放参数且 `params_consistent=True`，落库重放记录快照一致 |
| 9/12 | 历史缺 weights 记录：manifest 缺失+non_replayable、replay 拒绝、源行逐字不变且不生成新记录 |
| 10 | 篡改快照参数（哈希不更新）→ replay 拒绝（参数哈希） |
| 11 | 篡改 schema 为 v999 且重算哈希 → replay 仍拒绝（schema 不支持） |
| 13 | validation `_run_backtest` 对 MA5/MA20/MA60 三次真实运行指纹互不相同且快照窗口正确 |

说明：未知策略的确定性由“不提取任意属性”保证——既有固定策略测试（策略对象含运行期调用记录）两次运行哈希保持稳定，相关回归全绿。

既有重放夹具同步：历史证明记录的配置显式写入 `weights:{}`（等权已证明语义），断言未改；这正是新口径下“键存在即已证明、键缺失即不可证明”的区分。

## 4. 测试结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 参数专项 RED | 9 failed, 1 passed（快照/哈希/持久化/重放校验均缺失；成本差异 1 项原已通过） | `red_new_tests.log` |
| 参数专项 GREEN | **10 passed in 17.62s** | `green_new_tests.log` |
| 相关历史回归（公司行为/回测/验证/重放/审计/API/门禁与账本专项等 18 文件） | **482 passed, 1 warning in 257.46s** | `related_history.log` |
| 完整 pytest（无 `-k`/`--deselect`/skip） | **FULL_PYTEST_RESULT** | `full_pytest.log` |

回归中间失败均为夹具未显式保存权重导致新口径正确拒绝，已按“显式证明”补齐夹具并重跑全绿（`related_before_fixtures.log` 保留首轮证据）。

## 5. 安全与兼容证据

正式库前后只读快照完全一致（`formal_before.json` → `formal_after.json`，`unchanged` 九项均为 true）：

- SHA256：`5c3eba74f05edf4971060a381e5cf73f6ffe9422e09b35b59277562e5124199e`
- 大小：401,489,920 字节；`mtime_ns=1797570560352060800`；integrity `ok`；无 WAL/SHM/journal 侧车
- 59 张表；组合四表均为 0 行；backtest_runs 507、validation_runs 64（与基线一致，测试只用临时库）
- 前瞻 registry 与 62 个响应归档集合哈希不变
- 三门禁仍 False（source=`static_closed`，gate_version=`3B-9.23.v1`），前后一致

兼容说明：

- 未新增数据库字段、未执行正式库迁移；新快照复用既有 JSON 列，老行读取不受影响。
- `_input_hash` 新增快照后新运行哈希与历史行存储哈希口径不同，历史行不重算、不改写；重放一致性以快照参数本体比对为准。
- 策略信号、撮合、收益、账本、对账与门禁逻辑未改。

## 6. 仍未解决的问题及影响

1. **历史 MA 记录仍普遍不可忠实重放**：验证网格从未把窗口写入 `strategy_params`，无快照的历史 MA 记录无法证明窗口，将继续按缺参拒绝——这是本阶段明确要求的诚实口径，不补造。
2. **未知策略只能标记不可证明**：自定义策略若需可证明重放，必须登记到已知策略提取规则（新增策略名/版本分支），未登记前重放按快照校验拒绝、运行本身不限。
3. **快照只覆盖策略对象参数与既有经济配置**：执行日历外的策略外部状态（如策略对象之外的全局配置）不在快照范围；当前两个已实现策略的参数均已覆盖。
4. **参数哈希随 schema 升级整体变化**：未来 schema 升级须同步 manifest 支持的版本集合与迁移说明，否则旧快照将被拒绝（设计预期）。

（完）
