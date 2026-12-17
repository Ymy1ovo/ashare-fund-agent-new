# 阶段 3B-9.17 基金收益计算可靠性治理

- 执行日期：2026-12-17（Asia/Shanghai）
- 基线 HEAD：`40c547697844c4fc5798ab2e950ab56488a2414b`
- 范围：场外基金收益窗口、日期对齐、缺口/异常值、累计净值代理、年化、同类窗口与基准比较；不开发收益率字段填充、评分、买卖信号或资金分配。
- 结论：**新增专项 22 passed；受影响专项+历史联合回归 793 passed；完整 pytest（无 `--deselect`）4730 passed, 1 warning in 1315.52s（21:55），0 failed、0 skipped、exit 0；正式库与前瞻资产前后指纹完全一致；未修改历史净值、未执行数据库迁移、未开放任何门禁。**

## 1. 原有收益计算链路及问题

### 1.1 计算链路

- 数据读取/质量：`app/fund/research/data_access.py::audit_nav_series()` 读取 `fund_nav_daily`（只读），去重排序并生成 `NavSeries` / `QualityReport`；`load_nav_series()` 按份额代码加载。
- 指标：`app/fund/research/indicators.py::compute_nav_indicators()`：
  - 窗口：`_window_return()` 及 `WINDOWS = ret_1m/ret_3m/ret_6m/ret_12m/ret_36m`；
  - 年化：`_annualized()`（成立以来自然日复合年化）；
  - 风险/波动/回撤：`_daily_returns()`、`_volatility()`、`_max_drawdown()`、`_rolling_stability()`；
  - 默认口径 `field_name="acc_nav"`；`engine.py` 同时计算 `unit_nav` 对照。
- 同类比较：`peer_comparison.py::window_return()`、`rolling_windows()`、`annualized_from_return()`；`peer_engine.py` 汇总共同区间与超额收益只读判定。
- 基准：`app/fund/composite_benchmark.py::assess_index_component()` / `evaluate_composite()`；`app/fund/benchmark_engine/engine.py::compute_daily_benchmark()` / `compute_range()` 与 `service.py::assess_fund_benchmark()`。
- TR 原型：`app/fund/research/tr_history_quality.py::compute_returns()` / `compute_cumulative()` / `compute_annualized()`（研究/诊断原型，不属于正式准入收益序列）。
- 报告：`engine.py::analyze_fund()`、`practical_report.py` 展示收益/年化/限制；质量分级 `quality.py` 消费收益节点。`daily_return` 字段仍不由本轮写入（正式库保持全空）。

### 1.2 已确认问题与根因

| # | 真实问题 | 根因 | 影响 |
|---|---|---|---|
| 1 | 近 1/3/6/12/36 月窗口用固定 30/91/182/365/1095 个自然日近似，并用“目标日必须恰好有净值”判定；周末/节假日目标日把正常基金判为 `insufficient_data` | `indicators.py` 的 `WINDOWS` 与 `_window_return()` 旧实现 | 真实样本 11/11 `ret_36m` 因 2023-11-19 周日被错杀；长周期筛选系统性排除 |
| 2 | 窗口端点精确匹配，非交易日没有“目标日之前最近有效交易日”的规则 | 旧 `_window_return()`/`window_return()` 用字典精确命中；滚动稳定性也用精确 `target in index` | 正常数据误报样本不足；无法区分节假日与真缺口 |
| 3 | 窗口只检查首尾值，忽略区间内部 `acc_nav` 缺失/0/负/Inf/NaN | 旧 `_window_return()` 只校验首尾与 gap，不检查区间内所有有效值；`data_access` 只统计 `null_acc` 和非正 unit，不统计非正/非有限 acc、冲突重复 | 内部异常值可被带进区间收益/年化/回撤，回撤 `degraded` 也可能错误为 False |
| 4 | `acc_nav` 被无条件当成“含分红再投资的官方总回报代理”，但 `acc_usable_as_total_return` 仅输出不执行；旧定义还要求 `acc != unit` 才为 True | `data_access.py` 旧代理定义与 `indicators.py` 固定文案；`has_dividend_effect` 被混作代理资格 | 可能把不完整/异常累计净值当完整总回报；无分红的完整序列反而被误标不可用 |
| 5 | 基准引擎 `_component_daily_return()` 取“最近一个有效前值”时不检查间隔阈值 | 旧 `_previous_point_date()` 返回任意早的最近有效点，随后直接算 `close_day/close_prev - 1` | 基准跨 40/60 天长缺口被当作单日收益；累计收益/基准比较虚高或失真 |
| 6 | `compute_range()` 只返回逐日状态，无统一区间收益结构；旧复合基准 `assess_index_component()` 只看有效行数/口径，不识别超阈值缺口 | `composite_benchmark.py` 旧 `assess_index_component()` 无缺口检查；`compute_range()` 无累计汇总 | 基准数据不完整仍可能显示可复现/生成看似正常的累计收益；无法追踪实际使用日期/缺口 |
| 7 | TR 原型 `compute_cumulative()`/`compute_annualized()` 对 `compute_returns()` 已阻断的缺口后收益仍直接连乘/按条数年化 | 旧函数只接收 `returns` 列表，未检查前后收益是否首尾相接 | 跨缺口累计/年化失真；虽然 TR 未接入正式门禁，但仍是收益计算入口 |
| 8 | 指标结果缺少统一的可追溯字段（实际采用的起止净值日期、有效样本数、缺口天数、计算方法） | 旧 `_window_return()`/`_annualized()`/`window_return()` 各自返回不同字段 | 无法验证收益用了哪天、多少有效点、是否跨缺口，也不利报告披露 |
| 9 | 历史/重复异常：`data_access` 对同日冲突重复保留第一条但不阻断；`acc_nav` 异常未显式标记 | 旧 `audit_nav_series()` 仅去重并计数 duplicate，无冲突值检测；无 nonpositive/nonfinite acc 统计 | 可能用第一条冲掉冲突值；质量等级/收益代理资格失真 |

已确认但**本轮未修改**（不属于本次收益计算链路修复或会改变既有覆盖规则）：货币基金每万份收益的短历史/缺口统计（`_money_stats` 仅按切片非空判定）、代表份额选择一致性、基准证据版本绑定的全部历史问题（本轮仅修缺口与可追溯结构）。已在第 9 节列为剩余风险。

## 2. 实际修改的代码

| 文件 | 修改内容 | 目的 |
|---|---|---|
| `app/fund/return_contract.py`（新增） | `MAX_GAP_DAYS_FOR_RETURN=15`、`subtract_months()`（日历月回退，月末钳制）、`make_return_result()`（统一字段 + 兼容旧 `value` 字段） | 统一收益结果结构与日历月计算；供指标/同类/基准共用常量 |
| `app/fund/research/data_access.py` | `QualityReport` 新增 `nonpositive_acc`、`nonfinite_unit`、`nonfinite_acc`、`duplicate_value_conflicts` 及对应 flags；`acc_usable_as_total_return` 改为“完整、无缺失、无冲突重复、有限正数 acc”即 True（不再要求 `has_dividend_effect`）；`MAX_GAP_DAYS_FOR_RETURN` 从统一常量导入 | 让累计净值代理资格可检查、可观察；异常值/冲突重复不再静默 |
| `app/fund/research/indicators.py` | `WINDOWS` 改为日历月（1/3/6/12/36）；新增 `_valid_nav_value()`、`_align_endpoint()`；`_window_return()` 取目标日前最近真实有效净值并记录 requested/actual 日期/样本数/缺口；检查区间内部缺失/非有限/非正/冲突重复；年化窗口 → `annualized_return`（≥365 天）否则 None；`_annualized()` 加统一结构及非正/非有限/空值检查；`_daily_returns()` 两端均要求有限正数；`_max_drawdown()` 将非正/非有限计入 degraded/invalid；`_rolling_stability()` 的起点目标日也取最近有效净值；`compute_nav_indicators()` 增加 `return_basis`/`is_official_total_return`/`acc_usable_as_total_return`/`return_proxy_status`，acc 代理资格不成立时所有 acc 收益/年化显式限制为不可算 | 修复窗口错杀、内部异常、代理误标、统一结构 |
| `app/fund/research/peer_comparison.py` | `has_gap_between()` 改为半开区间（端点相接不误判）；`window_return()` 目标起止日取最近真实有效净值、检查缺口/内部缺失/冲突重复，并返回统一字段；`rolling_windows()` 对目标起止日做相同对齐并记录 requested/actual 日期；补回并保留 `annualized_from_return()` 旧接口 | 基金区间/同类滚动窗口日期对齐与缺口阻断一致 |
| `app/fund/benchmark_engine/engine.py` | `_component_daily_return()` 增加 `gap_days > 15` 阻断；`compute_range()` 增加区间汇总（基期真实点位验证、仅复利首日之后的每日权重收益、任一交易日不可算则区间不可算、带 requested/actual/sample/missing/method/reason），保留原逐日结果/状态计数；多版本缺绑定分支也补统一不可算字段 | 基准不跨长缺口计单日/累计收益；可追溯起止与有效样本 |
| `app/fund/composite_benchmark.py` | `assess_index_component()` 增加有效行情日期范围、最大间隔、超阈值缺口计数；存在缺口 → `available=0` 并给明确原因；`evaluate_composite()` 因而自动将含缺口组件判不可复现 | 基准数据不完整不生成可复现状态 |
| `app/fund/research/tr_history_quality.py` | 新增 `_returns_are_continuous()`；`compute_cumulative()` 遇到非连续/异常收益返回 `[]`；`compute_annualized()` 遇到非连续返回 None | TR 原型不跨阻断缺口累计/年化 |
| `app/fund/research/engine.py` / `practical_report.py` | 质量摘要补 nonpositive/nonfinite/duplicate_conflicts；准入等级将非正/非有限/冲突冲突计入降级；报告主要收益口径文案改为“累计净值收益代理（非官方复权总回报）” | 让报告/质量分级与真实口径一致 |
| `tests/test_3b9_17_return_reliability.py`（新增） | 22 项专项测试（见第 7 节） | TDD；全部临时库/隔离数据 |
| `tests/test_3b5_1_fund_research.py` | 更新一项与旧规则冲突的测试：目标起点缺失时按新规则取之前最近真实有效净值，并断言 requested/actual 日期与数值；同时断言真正无可用起点仍 insufficient_data | 旧断言“不向前后找替代值”与新任务明确要求的最近有效日规则冲突；未降低断言，改为更具体的正确性断言 |
| `reports/phase3B9_17_return_reliability.md`、`reports/evidence/phase3B9_17/`、`CHANGELOG.md` | 报告、证据、变更记录 | 交付 |

未修改：`data/fund_agent.db` 历史记录、`fund_nav_daily`、`daily_return` 历史值、前瞻 registry/原始响应归档、基金样本、DSH 23:00 任务、三门禁；未开发评分/买卖信号/资金分配。

## 3. 收益率口径与公式

### 3.1 单位净值收益（price-only，不是完整总回报）

- 公式：`R_unit = unit_end / unit_start - 1`。
- 标签：`return_basis="unit_nav_price_only"`、`is_official_total_return=False`、`return_field_note` 明确“不含分红、不能直接当完整总回报”。
- 不把 `unit_nav` 收益当作总回报；它只用于单位净值观察/对照。

### 3.2 累计净值收益（描述性代理，不是官方复权总回报）

- 公式：`R_acc = acc_end / acc_start - 1`（另一独立接口的累计净值原值）。
- 标签：`return_basis="acc_nav_cumulative_proxy"`、`is_official_total_return=False`；`return_field_note` 明确“累计净值收益代理，不是官方复权总回报；分红/折算口径仍需独立证据核验”。
- 适用条件（`acc_usable_as_total_return`）：该份额 `acc_nav` 全部非空、有限正数、无冲突重复、`duplicate_dates=0`、非正/非有限计数为 0；满足才可作为描述性代理（无分红且 acc==unit 的完整序列也可，因无分红时两者应相等）；不满足则所有 acc 收益/年化显式 `insufficient_data`、`return_value=None`、`value=None`、reason 指明“acc_nav 代理资格不成立”。
- 不声称 `acc_nav` 是官方复权/分红再投资总回报；不根据不完整分红记录修复历史收益（`dividend_repair_used=False` 保持）。

### 3.3 区间/窗口收益（指标）

- 日历月窗口：`target_start = subtract_months(actual_end, months)`；月末无对应日取月末最后一天（如 2024-03-31 回退 1 月 → 2024-02-29）；不是固定 30 天。
- `actual_end` = 序列最后一个真实净值点日期（且该点字段必须有效）；`actual_start` = 目标日之前最近一个真实净值点（有效字段）；`R = value_actual_end / value_actual_start - 1`。
- 返回值保留旧 `value`/`value_pct`/`start_date`/`end_date`/`window_days`，并新增 `return_value`、`annualized_return`、`requested_start_date`、`requested_end_date`、`actual_start_date`、`actual_end_date`、`window_months`、`actual_span_days`、`sample_count`、`missing_days`、`calculation_method`、`reason`、`gaps`、`invalid_value_count` 等。
- `sample_count` = 实际采用区间 `[actual_start, actual_end]` 内该字段有效（有限正数）的净值观察点数（含两端）；`missing_days` = 区间内超阈值缺口自然日天数之和（无缺口 0；不等于周末自然日）；`invalid_value_count` = 区间内该字段缺失/非有限/非正点数。
- 年化（窗口结果）：仅当实际跨度 ≥365 天且 `1+R>0` 时给出 `annualized_return = (1+R)^(365.25/actual_span_days)-1`；不足 1 年返回 None 并标 `annualization_status=insufficient_data`（不外推）。

### 3.4 成立以来年化收益

- 首尾均为真实净值点且正数；`span_days ≥365`；`annualized = (v_end/v_first)^(365.25/span_days)-1`；`span_days<365` 返回 `insufficient_data`（reason “不足 1 年”），`value`/`annualized_return`/`return_value` 均为 None。
- `return_value` = 累计简单收益 `v_end/v_first-1`；`value`/`annualized_return` = 年化值（保持旧 `value` 语义）；`sample_count` = 有效净值点；`missing_days` = 超阈值缺口日和；`calculation_method="natural_days_compound_annualized"`，保留旧 `method="自然日间隔复合年化"`。
- 区间内任一 `field_name` 为空 → `insufficient_data`（不忽略缺失）；任一非空但非有限/非正 → `insufficient_data`（不忽略异常）；任一 gap>15 天 → `insufficient_data`。

### 3.5 同类 `window_return` / 滚动窗口

- `window_return(series,start_iso,end_iso)`：起点/终点均取目标日之前最近真实有效净值；`R=v_actual_end/v_actual_start-1`；输出同统一结构（`return_value`、`annualized_return` 仅跨度≥365 天时按现有 365 天/年公式、`requested_*`、`actual_*`、`sample_count`、`missing_days`、`calculation_method`、`reason`）；区间内部超阈值缺口/缺失/异常/冲突重复一律 `insufficient_data`、不返回数值。
- `rolling_windows()`：按 `step_days` 生成目标起止日，起点/终点都对齐到之前最近真实有效净值；记录 requested/actual 日期；跨缺口/含异常值的窗口跳过并计数（`skipped_align`/`skipped_gap`/`skipped_invalid`），不跨缺口累计。
- `rolling_positive_ratio_90d`（稳定性比例）：同样按目标日之前最近有效净值对齐起点，缺口与异常值窗口跳过计数；不是收益率本身。

### 3.6 TR 原型（仅诊断/研究范围，不是正式收益序列）

- `compute_returns()` 既有规则不变（相邻有效收盘、gap>15、非有限/非正、占位/填充/回溯阻断）。
- `compute_cumulative(returns)`：仅当收益记录首尾相接（`previous.date == current.prev_date`）且每条有限/ret>-1 时 `cum_t=Π(1+ret_t)-1`；不连续返回 `[]`（不可算），不把分段连乘成区间累计。
- `compute_annualized(returns)`：连续时沿用既有 `Π(1+ret)^(252/n)-1`；不连续/不足/非正返回 None。

### 3.7 复合基准日收益与区间汇总

- 单日成分：`r_i,t = close_i,t / close_i,prev - 1`，`prev` 必须是严格早于 `t` 的真实有效点且间隔 `≤15` 天；`gap_days>15` → 该成分缺失/不可算；不发生前向填充。
- 单日基准：`r_b,t = Σ w_i,t × r_i,t`（现有版本/权重证据/口径校验不变）；任一成分缺数据 → `partial/blocked`、`benchmark_daily_return=None`，不输出看似完整的值。
- 区间汇总（`compute_range()` 新增）：以区间首日真实收盘点为基期，**仅复利首日之后**的每日基准收益：`R_range = Π_{t>start}(1+r_b,t)-1`；首日单日收益相对其前一交易日，不计入区间。若任一后续交易日为 `blocked/partial` 或缺失（含调用方传入的 `calendar` 中不存在的基准日）→ `status=insufficient_data`、`return_value=None`，不跨缺口累计；`sample_count` = 参与复利的有效日数，`missing_days` = 不可算日数；`actual_start_date`/`actual_end_date` 记录实际基期/终点，`annualized_return` 仅区间≥365 天按 365.25 日/年计算，否则 None。
- 复合基准组件 `assess_index_component()`：在原有有效行数/收益口径校验后检查有效行情日期缺口；存在 gap>15 天 → `available=0`，reason 指明缺口，`date_min`/`date_max`/`max_gap_days`/`gap_count_over_threshold` 可供追踪；`evaluate_composite()` 因此不把含缺口组件判为可复现。

## 4. 日期窗口如何对齐

1. 窗口终点：取序列最后一个真实净值日（指标窗口/成立以来）；`window_return`/滚动窗口终点取目标日之前最近真实有效净值日。
2. 窗口起点：`subtract_months(end_date, months)` 的日历月目标日；在该日及之前寻找最近真实净值点；若该点字段缺失/非有限/非正 → 不采用；若目标日落在超过 15 天的缺口内、或距最近净值日超过 15 天且之后无数据（不能确认为周末/节假日）→ `insufficient_data` 并说明缺口/过远。
3. 周末/节假日正常情况：目标日无净值记录但前后间隔 ≤15 天且前一个真实点有效 → 采用之前最近有效点；实际使用日期写入 `actual_start_date`/`actual_end_date`（兼容字段 `start_date`/`end_date`），目标日期保留在 `requested_start_date`/`requested_end_date`。
4. 自然日只用于计算实际日期跨度和年化分母；不再以“自然日相减后无精确端点”判断数据不足，也不把自然日差当作交易日缺失。
5. 所有结果记录 `window_months`、`actual_span_days`、`sample_count`、`missing_days`、`calculation_method`、`status`、`reason`，可复核实际起止与有效样本。
6. 旧 `window_days` 字段保留为历史标签（30/91/182/365/1095）仅兼容旧调用方；不再用于实际日期计算，权威字段为 `window_months`/`actual_start_date`/`actual_end_date`/`actual_span_days`。

## 5. 数据缺口/异常值处理

- 阈值：`MAX_GAP_DAYS_FOR_RETURN = 15` 自然日（相邻真实观察日间隔 >15 即超阈值缺口；等于15允许）。
- 孔洞不填充：不插值、不前向填充、不补 0、不删原始数据；缺失日期没有生成的收益/净值点。
- 基金窗口：目标日落在缺口内或距最近净值过远 → `insufficient_data`（带 `missing_days`/`gaps`）；实际区间内部存在超阈值缺口 → `insufficient_data`；区间内字段有缺失/非有限/非正 → `insufficient_data`，`invalid_value_count` 与 `sample_count` 明确；不计算任何数值（`return_value=None`, `value=None`）。
- 年化/波动/回撤：年化遇缺口/缺失/非正/非有限一律不输出年化；`_daily_returns()` 两端（前值/当期）都必须有限正数，否则跳过并计数；最大回撤按异常缺口/缺失/非正/非有限切分连续段，`degraded=True`/`complete_interval=False`（`invalid_value_count` 计入），不把内部 0/负值当完整路径；`acc_usable_as_total_return=False`。
- 复权口径：`acc_nav` 代理资格不成立时，所有 acc 收益/年化限制为不可算，reason 指明“acc_nav 代理”；`unit_nav` 口径独立，不受 acc 缺失影响；不同份额按 `share_class_id` 独立读取/计算，不跨份额串数据。
- 重复：读取审计保留 `duplicate_dates` 及新增 `duplicate_value_conflicts`；同日同值重复仍可幂等折叠，但任何 `duplicate_dates>0` 使 acc 代理资格不成立（保守）；同日不同值冲突 → 在计算前直接 `insufficient_data`，不采用第一条或最后一条。
- 质量等级 ≠ PIT：本轮只修数值/日期/缺口可靠性；`continuity_verification` 仍 `cannot_verify`，不证明基金历史时点可得性；不写 `daily_return`，不改变 PIT/门禁。
- 基准：日收益禁止跨 gap>15；`compute_range()` 汇总要求区间首日真实有效 + 每个后续交易日可算，任一缺失/阻断则 `return_value=None`；组件 `assess_index_component()` 含 gap>15 → `available=0`；复合基准不再把含缺口组件判可复现。

## 6. 基准如何对齐

- 基准日收益按指数自身真实交易日期逐日检查；`prev` 取严格早于当前日的真实有效点，并强制 gap≤15；当前日缺数据直接记 `missing_components`，不把不同日期拼成单日。
- `compute_range()` 接收可选 `calendar`（调用方传入基金与基准可对齐的日期集合）；逐日结果只对 `calendar ∩ [start,end]` 的日期计算；区间汇总要求 `results` 首尾分别覆盖请求的 `start_date`/`end_date`，且首日之后每一天都 `STATUS_COMPUTABLE`；`calendar` 中基准缺失的日期会使区间 `return_value=None`、`missing_days≥1`，不能跳过累计。
- 基准起始日基期：验证该日所有指数成分有真实有限正收盘点位；通过等价的“前一日同收盘”探测复用现有版本/权重证据/口径校验，但探测点不进入任何收益；首日单日收益不计入区间收益。
- 版本/权重/口径证据规则保持既有 `compute_daily_benchmark()` 逻辑（不改变门禁、不放松证据要求）；`composite_benchmark.assess_index_component()` 与 `evaluate_composite()` 只读数据库，不写正式库。
- 复合基准组件缺口：有效日期范围/最大间隔/缺口数量记录在组件 verdict；有超阈值缺口 → 不可用/不可复现，不生成“看似正常”的收益数值。

## 7. 专项测试与完整测试结果

新增 `tests/test_3b9_17_return_reliability.py` 22 项（全部隔离 fixture/tmp_path，除只读临时构造外不访问正式库）：

1. 正常连续净值窗口收益与统一字段结构、公式一致。
2. 日历月 1/3/6/12/36 月窗口、周末目标（2024-03-30 周六→实际 2024-03-29；2023-04-30 周日→实际 2023-04-28）。
3. 春节休市目标日 2024-02-15 → 之前真实有效 2024-02-08。
4. 内部 20+ 天缺口阻断并报告 `missing_days`/gaps/`sample_count`。
5. 区间内部缺失 `acc_nav` 阻断（旧实现会返回 ok）。
6. acc 为 0、-1、Inf、NaN 时阻断收益、年化，回撤 `degraded=True`/`complete_interval=False`/`invalid_value_count≥1`（4 个参数化）。
7. `acc_nav` 代理规则：有分红与无分红完整序列均可作描述性代理（`acc_usable_as_total_return=True`），明确非官方总回报，文案不再说“含分红再投资”；unit 口径独立且不是总回报。
8. acc 缺失/冲突重复 → 所有 acc 窗口（含窗口外异常）与年化受限，不以第一条/最后一条蒙混；unit 仍可算。
9. 年化 365 天边界/短于 1 年不可算/统一结构（requested/actual/sample/missing/return_value/annualized_return）。
10. 同类窗口周末目标（周六起点→周五，周日终点→周五）、未来过远终点不可算。
11. 同类窗口内部空值/40 天缺口阻断并报告。
12. 同类滚动窗口周末终点对齐到之前真实净值日，记录 requested/actual。
13. 不同份额 A/C 独立计算且未互串，临时库历史行逐字段未修改。
14. 基准日收益跨 19 天长缺口阻断。
15. `compute_range` 区间汇总跨缺口/日历缺少基准日 → `return_value=None`、`missing_days≥1`；连续区间按首日后每日复利正确 0.21（不是把首日的前一日收益算进去）。
16. 复合基准组件含 58 天缺口 → `available=0`、`max_gap_days>15`；两组件复合基准 `is_reproducible=False` 且原因含缺口。
17. TR 原型：跨缺口 `compute_cumulative==[]`、`compute_annualized is None`；连续段累计仍正确。

### 测试命令与结果

均在 `D:\ymy\jj-agent`，`PYTHONUTF8=1`，`.\.venv\Scripts\python.exe -m pytest ... -q -p no:cacheprovider`：

| 轮次 | 范围 | 结果 | 日志 |
|---|---|---|---|
| RED（实现前） | 新增专项 | **21 failed in 16.10s**，exit 1 | `red_new_tests.log` |
| 专项 | `tests\test_3b9_17_return_reliability.py` | **22 passed in 14.32s**，exit 0 | `green_new_tests.log` |
| 受影响专项+历史联合回归 | 新增专项 + `test_3b5_1_fund_research`、`test_3b5_4_multi_type`、`test_3b5_5_quality_framework`、`test_3b5_5_1_peer_annualized`、`test_3b6_0_4_peer_comparison`、`test_3b7_0_benchmark_engine`、`test_3b6_0_2_1_raw_quality_and_basis`、`test_3b6_0_2_2_effective_observations`、`test_3b6_0_2_3_finite_positive_close`、`test_3b6_0_2_index_layer`、`test_3b9_6_nav_view`、`test_3b4_3_data_quality`、`test_3b6_2_3_3_tr_quality`、`test_3b6_2_3_3_1_semantics_fix` | **793 passed in 274.23s (0:04:34)**，exit 0 | `related_history.log` |
| 完整测试（无 `--deselect`） | 全量 | **4730 passed, 1 warning in 1315.52s (0:21:55)**；0 failed，0 skipped，exit 0 | `full_pytest.log` |

真实样本只读核验（`reports/evidence/phase3B9_17/real_sample_readonly_check.log`）：使用 `sqlite3 mode=ro` 读取既有 `reports/phase3B5_1_sample_run.json` 中 11 只净值型样本（`000015, 000016, 000051, 000478, 007300, 007301, 110020, 110022, 161005, 012414, 161725`），修复后 `ret_36m` **11/11 ok**，实际起点均为 `2023-11-17`（目标周年 2023-11-19 为周日），实际终点 `2026-11-18`；`acc_usable_as_total_return=True` 11/11，`ret_12m` 11/11 ok。该核验只读，未写正式库/历史净值/原始归档。

## 8. 正式数据库与前瞻资产前后指纹

仅只读访问正式库（无迁移、无写入、无历史值改动）：

| 项目 | 前 | 后 |
|---|---|---|
| 正式库 SHA256 | `e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b` | 同左（完全一致） |
| 大小（字节） | 401,461,248 | 同左（完全一致） |
| mtime_ns | 1796087364436571000 | 同左（完全一致） |
| `integrity_check` | `ok` | `ok` |
| `fund_nav_daily` 行数 | 245,656 | 245,656 |
| `fund_master` / `fund_share_classes` | 120 / 149 | 120 / 149 |
| `daily_return` 非空 | 0 | 0 |
| `acc_nav` 缺失（净值型） | 83 | 83 |
| `fund_aum_history` / NULL report_date | 683 / 0 | 683 / 0 |

- 前瞻 `registry.json` SHA256：`9fa0098eca79d0da55b08c3e73f1f9654e5ee16c84362f616c0d4e483da966b1`（前：同值，后：同值）；`responses/` 文件数 52；响应/元数据文件集合哈希 `c691ba7415b2288ebca48da3abd187a30ee62c9cb92b0c321f9be875c43c111a`（前：同值，后：同值）。
- 三项门禁保持 `ready_for_backtest=False`、`ready_for_formal_ranking=False`、`benchmark_fully_reproducible=False`。
- `prod_forward_before.json` 与最终后验 `prod_forward_after.json` 整对象比较：**完全相等**（`EQUAL_TO_BEFORE True`）。

## 9. 仍未解决的问题及影响

1. **未清洗正式库历史净值**：历史 245,656 行保持原样；本轮只修计算/读取质量边界，不修改存量数据。历史若含异常值会在读取质量层标记并阻断相关计算，而不是被修改。
2. **累计净值为描述性代理**：`acc_nav` 不是官方复权总回报，分红/折算口径仍依赖外部证据；本轮强制质量代理资格和标签，但无法证明每笔分红/折算处理完整；高精度总回报仍需官方复权净值/分红完整证据或后续数据合同。
3. **真实样本的 36 个月改善仅验证状态与日期**：11/11 `ret_36m` 恢复 ok 并记录实际日期，但数值仍需 ChatGPT/人工复核；未用本次结果生成排名/信号。
4. **基金实际公布日历仍 cannot_verify**：周末/节假日仅以“距前有效点≤15天且不在异常缺口”判断，无法证明某日真的开市；15 天阈值是既有约定，未来有真实公布日历后应替换/叠加该规则。
5. **基准数据完整性仍受上游证据限制**：门禁仍 false；正式库 10 个指数收益口径仍 unknown，复合基准仍全部不可复现；本轮只保证即使后续证据到位，长缺口也不会被当连续收益。`compute_range()` 要求调用方给出一致可对齐的 `calendar`/起止日期，尚无自动从基金净值日期生成基准日历的 API（本轮未开发；可用现有 `calendar` 参数配合基金实际日期，缺失基准日会被阻断）。
6. **每日基准区间汇总仅对通过全部版本/权重/证据校验的可用区间给出数值**；多版本 `components_by_version` 已兼容，未提供时整段阻断（保持既有禁令）。
7. **TR 仍是研究/诊断原型**：`compute_cumulative` 不连续返回 `[]`、`compute_annualized` 返回 None；未接入正式收益序列/门禁，且 annualization 仍按 252 条数（连续时沿用既有公式），未按实际交易日历重构。
8. **货币基金指标未在本轮扩展**：`_money_stats` 的短历史/缺口问题未改（其口径为每万份收益，不属于本次净值窗口修复）；`daily_return` 字段仍不写。
9. **部分既有指标（波动/回撤）在 acc 代理受限时仍可能输出分段描述值**：`max_drawdown` 已显式降级（complete_interval=False、invalid_value_count），但 `volatility` 的年化资格未与 acc 代理资格全面联动；本轮重点收益/年化窗口已限制，后续可把代理限制统一贯穿所有风险指标。
10. **真实库未执行任何迁移/未修改历史数据**；正式库仍为旧 `fund_aum_history.report_date NOT NULL` 结构（3B-9.15 迁移工具仍待人工授权），本轮未运行 `--apply`。

（完）
