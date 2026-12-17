# 阶段 3B-9.18 场外基金筛选与可解释评分体系（第一版）

- 执行日期：2026-12-17（Asia/Shanghai）
- 基线提交：`1a16c26d7129c1da369cb1840a281686094cdf80`
- 范围：建立第一版可配置场外基金筛选与 0–100 可解释研究评分；复用既有数据质量、收益、风险、同类比较与基准评估能力；不生成买卖指令、不连接支付宝、不执行交易、不开发资金分配、不开放任何正式排名/回测/完全可复现门禁。
- 结论：**新增专项 15 passed；完整 pytest（无 `--deselect`/skip）4745 passed, 1 warning in 1548.20s（25:48），0 failed、0 skipped、exit 0；正式样本（临时副本只读运行）79 只基金/86 个份额，评分 scored=17、provisional=55、insufficient_data=7；正式库/前瞻资产前后指纹一致；未修改正式数据库、历史净值、前瞻 registry/原始响应、样本数量或 DSH 23:00 定时任务。**

## 1. 现有筛选和评分能力盘点

### 1.1 已有能力（本轮直接复用）

| 能力 | 现有实现 | 本轮用法 |
|---|---|---|
| 场外基金样本/分类 | `app/fund/research/data_access.py::load_universe()`；`classification.py` 的产品分类、投资子类型、peer_key | 构建研究池与类型组；默认不纳入清盘/场内 ETF；不改变样本数量 |
| 单份额/基金本体分析 | `engine.py::analyze_fund()`、`merge_by_fund()`、`analyze_universe()` | 复用其 `returns`/`annualized_return`/`risk`/`stability`/`quality` 输出，不重新实现收益指标 |
| 收益/风险/稳定性指标 | `indicators.py::compute_nav_indicators()`、`compute_money_indicators()` | 直接读取 3B-9.17 已修复的窗口收益、年化、最大回撤、波动率、滚动正收益比例、货币基金每万份收益/7日年化 |
| 数据质量 | `data_access.py::audit_nav_series()` 的 `QualityReport` | 读取 null/非正/非有限/重复/缺口/acc 代理资格等 |
| 同类比较 | `peer_engine.py`、`peer_comparison.py::series_span()/common_window()/window_return()`、`engine.py::peer_analysis()` | 按相同 peer_key 构造共同历史区间与同类相对分位；区间不一致直接阻断 |
| 基准评估 | `benchmark_engine/service.py::assess_fund_benchmark()`、`compute_range()`、`composite_benchmark.py` | 只读取基准是否可用/阻断状态；本轮不计算基准超额收益 |
| 规模/申赎原始表 | `fund_aum_history`、`fund_subscription_status` | 新增只读读取器，显式暴露规模可信度和状态未知，不改数据 |
| 既有研究输出 | `engine.py::analyze_universe()`、`practical_report.py` | 作为 record 输入与报告字段来源 |

### 1.2 盘点缺口

- `tests/test_3b5_0_research_framework.py` 明确原有评分只是 `design_only`：`generates_ranking=False`、`generates_signals=False`，没有可运行的评分代码、筛选代码或批量研究结果接口。
- 原有 `peer_analysis()` 只提供成员级描述性列表，不构成可执行的同类相对评分；原有 `max_drawdown` 可能是分段降级结果；`acc_nav` 是描述性累计净值代理，不是官方复权总回报。
- 原有研究池 79 只基金/86 份额中，规模表只有 683 行且为平台观测口径（多数 C 级、`point_in_time_usable=false`），申赎状态表只有 12 行；不能把它们伪装成完整、PIT 可用字段。
- 原有基准评估对多数基金 `blocked`（无复合基准登记/证据不足）；不能把同类排名包装成 Alpha 或基准超额收益。

## 2. 评分体系设计及各维度权重

### 2.1 净值型基金（`scoring_profile="net_value_v1"`）

总权重 **100**：`return` 25 + `risk_control` 25 + `stability` 20 + `peer_relative` 15 + `data_quality_verifiability` 15。

| 维度 | 权重 | 使用指标/公式 | 可用条件与缺失处理 |
|---|---:|---|---|
| 中长期收益表现 `return` | 25 | 复用 `returns.ret_6m/ret_12m/ret_36m`；`25 × [0.2×clip(r6/scale_6m) + 0.3×clip(r12/scale_12m) + 0.5×clip(r36/scale_36m)]`，clip 到 0–1；不使用 1/3 月短期收益计分 | 三个窗口 **必须全部** status=ok 且返回值有限；任一缺失/不可算 → 整个维度 unavailable，不把缺失当 0；记录实际起止日期、样本数、源路径 |
| 风险控制与最大回撤 `risk_control` | 25 | 复用 `risk.max_drawdown.value`（非负数值）和 `risk.volatility.value`（要求 `annualized=True`）；`25 × [0.6×clip(1−mdd/scale_mdd) + 0.4×clip(1−vol/scale_vol)]` | 最大回撤 status=ok、`degraded=False`、`complete_interval is not False` 才可用；否则 unavailable 并标记 `max_drawdown_degraded=True`，不得当完整历史最大回撤。波动率未年化/不可用 → unavailable；不使用未年化值替代 |
| 收益稳定性 `stability` | 20 | 复用 `stability.rolling_positive_ratio_90d.value`；`20 × clip(ratio)` | 要求 status=ok、`samples≥5`；有效滚动窗口不足 → unavailable/不评正常分；记录窗口样本数 |
| 同类相对表现 `peer_relative` | 15 | 同 `peer_key`、同类型、成员≥5、`verifiable_group=True`、所有成员共同区间内 `window_return` 均 status=ok，且所有成员 `actual_start_date`/`actual_end_date` **完全一致**；`percentile=(组内收益≤本基金收益的成员数−1)/(n−1)`，`15×percentile` | 任何成员缺数据、组不可验证、成员<5、实际起止日期不一致 → unavailable，不跨区间比较；明确 `not_alpha=True`、`excess_return_status="not_available"`；同类相对不是 Alpha，不替代基准超额收益 |
| 数据质量与可验证性 `data_quality_verifiability` | 15 | `15 × [0.4×integrity + 0.3×clip(span_days/1095) + 0.3×continuity]`；`integrity=clip(1−issue_count/(2×rows))`；issue_count 含 null/非正/非有限 unit 与 acc、冲突重复值；`continuity=1`（gap_count=0）否则 `clip(1−gap_count/3)` | rows/date_min/date_max 缺失或非法 → unavailable；质量分只衡量已知可得字段，**不是 PIT 验证或正式投资资格**；始终披露 `continuity_verification=cannot_verify`、`pit_verified=False`、`formal_research_qualified=False` |

绝对量表（研究分档约定，不是收益预测或优化后的因子）按类型隔离：

| 量表组 | 类型 | 6月收益 cap / 12月 cap / 36月 cap | 最大回撤 cap / 年化波动 cap |
|---|---|---|---|
| `equity_like` | 股票型基金、指数型基金、QDII基金 | 0.15 / 0.30 / 0.90 | 0.35 / 0.30 |
| `balanced` | 混合型基金 | 0.08 / 0.15 / 0.45 | 0.15 / 0.15 |
| `bond` | 债券型基金 | 0.04 / 0.08 / 0.24 | 0.05 / 0.06 |

> 收益率来自 `acc_nav_cumulative_proxy`（描述性累计净值代理，非官方复权总回报）；`unit_nav` 不参与评分。绝对量表是透明的研究分档约定，不宣称统计最优或未来有效性；不计算风险调整收益（Sharpe/Sortino/Calmar）作为独立维度，避免缺失无风险利率时伪造数值。

### 2.2 货币基金独立评分（`scoring_profile="money_market_v1"`）

货币基金**不使用** unit_nav/acc_nav、净值型收益/回撤/波动率/同类净值排名；采用独立权重合计 100：

| 维度 | 权重 | 公式 | 口径披露 |
|---|---:|---|---|
| 货币收益表现 `yield_performance` | 40 | 复用 `stats.cumulative_per_10k_近1年/近3年.as_return_pct`；`40 × [0.6×clip(1年折算%/3.0) + 0.4×clip(3年折算%/9.0)]` | 每万份收益金额累加/10000 的近似折算，未计复利/再投资，**不是官方收益率**；1年/3年任一段不可用 → 维度 unavailable |
| 货币收益稳定性 `yield_stability` | 25 | 复用 `stats.seven_day_annual` 的 min/max；`25 × clip(1−(max−min)/3.0)` | 7日年化为滚动参考值，不是已实现收益或承诺收益；区间统计缺失 → unavailable |
| 数据质量与可验证性 `data_quality_verifiability` | 35 | `35 × [0.4×integrity + 0.3×clip(span_days/1095) + 0.3×continuity]`；integrity 使用 `null_per_10k`/`null_seven_day` 与 rows；continuity 使用 gap_count | 仍是 PIT/连续性未验证、非正式投资资格 |

货币基金没有纳入净值型 `risk_control`/`peer_relative`；其独立分数不能与净值型分数直接比较。本轮 7 只样本货币基金全部可独立评分（7 scored），但它们不参加净值型同类相对评分。

### 2.3 评分结果解释字段

- `score`：当前已可用维度的原始加权得分之和；不把可用维度归一化为 100。
- `max_available_score`：当前数据条件下可获得的最高分（可用维度权重之和）。
- `coverage_ratio`：`max_available_score / 100`（货币基金同样按独立权重 100）。
- `scoring_status`：`scored` / `provisional` / `insufficient_data`，含义见第 3 节。
- `unavailable_dimensions`：不可用维度 key 列表；`unavailable_reasons`：逐项原因。
- `dimension_scores`：每个维度的 `weight`/`max_score`/`status`/`score`/`basis`/`reason`；basis 含源指标路径、指标值、数据日期、样本数、公式、量表和限制。
- `limitations`：数据/口径/方法/资格限制；`strengths` / `risks`：由维度得分与不可用原因生成的可解释摘要（不是买卖建议）。
- `key_metrics`：关键收益/年化/回撤/波动/稳定性/货币收益指标及日期，支持逐项追溯到既有指标输出。
- `formal_research_qualified=False`、`readiness.ready_for_backtest=False`、`readiness.ready_for_formal_ranking=False`、`ranking_generated=False`、`investment_advice=False`、`is_forecast=False` 始终为 False/不可用；`excess_return=None`、`excess_return_status="not_available"`。

## 3. 数据不足和覆盖率机制

### 3.1 核心规则

1. 维度缺失时不赋 0：不可用维度的 `score=None`（不是 0），并列入 `unavailable_dimensions`，附带原因；`max_available_score` 只累加可用维度权重。
2. 不把部分覆盖归一化为 100：
   - `score` 始终是原始得分之和；`score_is_normalized=False`。
   - 部分覆盖时 `score ≤ max_available_score`，`coverage_ratio < 1`；报告/接口不输出“按可用维度换算的 100 分”。
3. 状态：
   - `scored`：所有维度可用，coverage=1.0，score 为 100 分制原始总分；仍只是研究评分，不是正式投资资格。
   - `provisional`：核心维度（净值型 `return` / 货币 `yield_performance`）可用，coverage≥0.60 但存在不可用维度；`score` 为部分原始得分，**不可当完整分/正式分**。
   - `insufficient_data`：核心维度不可用或 coverage<0.60；`score=None`；即使某些维度有参考分，也不输出正式分数。
4. 数据不足不判“表现差”：筛选条件遇到不可用数据返回 `insufficient_data`，不返回 `fail`；只有已知数值明确不满足阈值才是 `fail`。
5. PIT 未验证、连续性 `cannot_verify`、支付宝状态 unknown 等不会是“通过数据质量分获得正式资格”的理由；`formal_research_qualified` 恒为 False，正式门禁不开放。
6. 所有不可用/限制均进入 `limitations` 和 `risks`，报告能解释为什么某基金未评分或缺少某维度。

### 3.2 质量不合格的评分限制

- 净值型 record 若 `quality.rows<=0`、`acc_usable_as_total_return=False`、`null_acc>0`、非正/非有限 acc、同日冲突重复等：`return`/`risk_control`/`stability`/`peer_relative` 全部 unavailable（reason 含“净值质量不合格”），只剩数据质量维度可能可观察；核心 return 不可用 → `insufficient_data`、`score=None`。不拿“看起来正常”的收益值绕过质量检查。
- 最大回撤 `degraded=True` 或 `complete_interval=False`：风险维度 unavailable，basis 保留降级状态/原因/无效值计数，limitations/risks 明确“最大回撤为分段可观测结果，不得当作完整历史最大回撤”；不会用降级回撤得到正常风险分。
- `stability` 有效样本<5 → unavailable；年化波动率 `annualized` 非 True → unavailable（不用未年化值替代）。

## 4. 不同基金类型的隔离规则

### 4.1 类型组映射（`classify_type_group`）

至少区分：`股票型基金`、`混合型基金`、`债券型基金`、`指数型基金`、`QDII基金`、`货币基金`、`其他无法明确分类`。

- 股票型：`fund_type_l1` 含“股票”或产品结构 active_equity + 股票类型。
- 混合型：`fund_type_l1` 含“混合”等（不把“股票型”当混合）；active_equity 混合偏股按库字段归混合型。
- 债券型：`bond_pure`/`bond_mixed` 或 `fund_type_l1` 含“债券”。
- 指数型：ordinary_index/etf_linked 或 `fund_type_l1` 含“指数”；LOF 指数型按其 `fund_type_l1`/子类型隔离；产品结构 LOF 不改成普通指数基金。
- QDII：product_class qdii 或 `fund_type_l1` 含 QDII。
- 货币基金：product_class money_market 或类型含“货币”。
- 无法确认（缺失/unknown/其他）：归 `其他无法明确分类`；**不进入任何评分组**，评分返回 `scoring_profile="unclassified"`、`scoring_status="insufficient_data"`、`score=None`、所有维度 unavailable、`max_available_score=0`；不自动猜成股票/混合等。

### 4.2 比较范围隔离

- 筛选支持 `type_groups` / `product_classes` / `investment_subtypes`；未知类型在筛选中是 `insufficient_data`，不是“表现差”。
- 同类相对维度的 peer context 必须同时满足：同 `type_group`、同 `peer_key`（已包含产品类别/子类型/指数族等既有分组）、≥5 个成员、`verifiable_group=True`、成员 acc 代理资格成立、共同区间内 `window_return` 均 ok、所有成员实际采用起止日期一致；任一条件不满足就不给同类相对分。
- 不生成跨类型排名：`score_funds` 保持输入顺序，`cross_type_comparison_allowed=False`，`summary_by_type_group` 只做类型内汇总，不输出全局 rank；报告示例不做推荐名单。
- 货币基金独立评分，且 `returns_metrics_applicable=False`、`uses_nav_metrics=False`；货币筛选与净值型筛选条件不混用指标（未年化/净值窗口条件对货币基金不会返回 pass/fail，按不可用处理；类型过滤显式区分）。
- 基准不可用时 `excess_return=None`/`excess_return_status="not_available"`；同类相对分的 basis 明确 `not_alpha=True`、`excess_return_status="not_available"`，绝不以同类分位替代基准超额收益。

## 5. 实际修改的代码和接口

### 5.1 新增文件

- `app/fund/research/scoring.py`（新增，唯一生产实现）：复用既有指标/质量/同类/基准输出的筛选与评分模块。**未修改既有收益、风险、数据质量、同类比较实现**；只新增只读消费层与报告接口。
- `tests/test_3b9_18_scoring.py`（新增，15 项专项测试，全部使用人工 record 或 `tmp_path` 临时 SQLite）。
- `reports/phase3B9_18_fund_screening_scoring.md`（本报告）、`reports/evidence/phase3B9_18/`。
- `CHANGELOG.md`（追加本轮记录）。

### 5.2 公开接口

| 接口 | 作用 |
|---|---|
| `classify_type_group(record) -> str` | 可解释的类型组映射；未知返回“其他无法明确分类” |
| `screen_fund(record, config=None, *, peer_context=None) -> dict` | 单基金可配置筛选结果；含 `screening_status`、`conditions`、`passed_conditions`、`failed_conditions`、`insufficient_conditions`、`fail_reasons`、`insufficient_reasons` |
| `screen_funds(records, config=None, *, peer_contexts=None) -> dict` | 批量筛选；summary 内置 pass/fail/insufficient 三桶及三组结果列表；`ranking_generated=False` |
| `score_fund(record, *, peer_context=None, config=None) -> dict` | 单基金可解释评分；含 score/max_available_score/coverage_ratio/scoring_status/unavailable_dimensions/limitations/dimension_scores/key_metrics/strengths/risks |
| `score_funds(records, *, peer_contexts=None, config=None) -> dict` | 批量评分；按类型汇总、不跨类型排名；全部门禁标志 false |
| `load_aum_info(db_path, *, fund_id=None, share_class_id=None) -> dict` | 只读最新规模：单位归一化亿元、报告日期、source、evidence/credibility、detail 中 PIT/period_end 证据；优先份额级最新记录 |
| `load_subscription_info(db_path, *, share_class_id=None) -> dict` | 只读最新申赎状态/日期/限额/支付宝状态（unknown 保持 unknown） |
| `build_scoring_records(db_path=None)` | 复用 `analyze_universe()` + `load_universe()` 构建基金本体 record，附规模/申赎/基准状态；不写库 |
| `build_peer_contexts(records, db_path=None)` | 构造相同 peer_key 共同区间同类上下文；不一致/代理受限/成员不足则 eligible=False |
| `run_screening_and_scoring(db_path=None, *, screen_config=None)` | 一键批量筛选+评分；输出 `universe`、`screening`、`scoring`、`gate`（三项正式门禁 false） |
| CLI `python -m app.fund.research.scoring --db <path> --screen-config <json/json文件> --out <json>` | 可直接运行的命令行入口（只读数据库）；不提供交易/下单/支付宝接口 |

### 5.3 可配置筛选条件

`screen_fund`/`screen_funds` 的配置键（均为可选；未配置的条件不参与判断）：

- 类型/子类型：`product_classes`、`type_groups`、`investment_subtypes`
- 成立/长度：`established_before`、`min_history_days`、`min_nav_rows`
- 数据质量：`require_quality_ok`
- 收益：`return_min` / `return_max`（dict，可配置 `ret_1m/ret_3m/ret_6m/ret_12m/ret_36m`）、`annualized_min` / `annualized_max`
- 风险/稳定性：`max_drawdown_max`、`volatility_max`、`stability_min`
- 同类/基准：`require_peer_available`、`require_benchmark_available`
- 规模：`aum_min`、`aum_max`、`min_aum_credibility`（A/B/C/D 排序）、`require_aum_point_in_time`
- 申赎：`require_subscription_known`、`purchase_status_allowed`、`redeem_status_allowed`、`require_alipay_known`

筛选总体状态规则：任一条件 `fail` → `fail`；否则任一条件 `insufficient_data` → `insufficient_data`；否则 `pass`。逐条件保留 `actual`、`expected`、`source`、`reason`，并在结果中保存原始条件桶，便于解释“不符合”或“暂时无法判断”。

## 6. 样本评分结果及典型案例

### 6.1 样本与运行方式

- 使用正式数据库的**临时副本** `D:\ymy\Temp\b918_prod_readonly_copy.db` 运行（`run_screening_and_scoring` 仅 SELECT）；正式库文件指纹前后未变（见第 8 节）。
- 样本：现有默认场外研究池（非清盘、不含场内 ETF），共 **86 个份额、79 只基金本体**；产品类别分布：`active_equity 15`、`bond_mixed 2`、`bond_pure 14`、`etf_linked 23`、`money_market 7`、`ordinary_index 16`、`lof 9`（份额计数）。类型组：股票型 2、混合型 15、债券型 17、指数型 38、货币 7；无 QDII/未知类型被强行归组。
- 示例筛选配置（仅用于展示筛选三类状态，不是推荐条件，文件见 `reports/evidence/phase3B9_18/demo_screen_config.json`）：`type_groups=[股票型,混合型,债券型,指数型]`、`min_history_days=1095`、`require_quality_ok=true`、`return_min={"ret_36m":0}`、`max_drawdown_max=0.35`、`volatility_max=0.40`、`stability_min=0.50`；不要求 peer/benchmark 一定可用（可空缺时评分降级披露）。
- **筛选结果（示例配置）**：`pass=17`、`fail=59`、`insufficient_data=3`（total=79）。类型分布：债券型 13 pass/3 fail/1 insufficient；指数型 0 pass/37 fail/1 insufficient；混合型 3 pass/11 fail/1 insufficient；股票型 1 pass/1 fail；货币基金 7 因示例配置的 `type_groups` 未包含其类型而 fail，这不是货币评分失败，货币基金另行独立评分。
- **评分结果**：`scored=17`、`provisional=55`、`insufficient_data=7`（total=79）。
  - 按类型：混合型 15（provisional 15）；债券型 17（provisional 16、insufficient 1）；指数型 38（scored 10、provisional 22、insufficient 6）；货币基金 7（scored 7，独立量表）；股票型 2（provisional 2）。
  - 不可用维度出现次数：`peer_relative 62`、`return 7`、`risk_control 5`、`stability 1`。其中 peer_relative 的不可用主要来自同类组不足 5 只、组不可验证、成员 acc 代理资格不成立、成员实际采用起止日期不一致等；它不是 0 分，也不降低 max_available_score 之外的归一化。
- 完整逐基金明细（含 `dimension_scores`、basis、dates、样本数、limitations、strengths/risks、筛选逐条件结果）：`reports/evidence/phase3B9_18/sample_scoring_results.json`；运行摘要：`sample_run.log`。

### 6.2 可复核的典型案例（均为历史描述性样例，不是推荐名单）

| 基金 | 类型 | 评分状态 / 得分 / 可得分 / 覆盖率 | 维度事实（来自结果） | 解释 / 限制 |
|---|---|---|---|---|
| `110020` 易方达沪深300ETF联接 | 指数型基金 | `scored`，`score=46.5983`，`max_available=100`，coverage=1.0 | return 2.7243/25；risk_control 3.42/25；stability 10.454/20；peer_relative 15.0/15；data_quality 15.0/15 | 数据完整、同类相对分位最高且质量满分；但本类型绝对量表中历史收益/回撤波动得分低（2023-11-17 起 36 个月实际收益 0.196149，样本 729 点；历史收益不是未来预测）。示例筛选因 `max_drawdown_max` 条件不过而 fail：**分数完整≠通过筛选**。 |
| `000015` 华夏纯债债券 | 债券型基金 | `provisional`，`score=49.6402`，`max_available=85`，coverage=0.85 | return 6.7253/25；risk_control 10.8189/25；stability 17.096/20；peer_relative unavailable；quality 15/15 | 同类相对不可用原因：成员 `000005` 的 `acc_nav` 代理资格不成立（实际原因字符串：`成员 000005 acc_nav 代理资格不成立`）；仅 85 分可用，49.6402 是原始已得分，不可归一化为 49.64/85 的“完整分”。示例筛选 pass。 |
| `000005` 嘉实增强信用债券 | 债券型基金 | `insufficient_data`，`score=None`，`max_available=15`，coverage=0.15 | return/risk_control/stability/peer_relative 均 unavailable（原因含“净值质量不合格：acc_nav 代理资格不成立”）；quality 15/15 | 没有任何净值型正常评分；质量维度 15 分只是可用观察，不构成正式总分。示例筛选 `require_quality_ok` 为 fail，同时 `return_min.ret_36m`/`max_drawdown_max` 条件为 insufficient；缺失不等于 0 分，也不被误判为表现差。 |
| `000001` 华夏成长混合 | 混合型基金 | `provisional`，`score=25.205`，`max_available=60`，coverage=0.60 | return 0.981/25；risk_control unavailable；stability 10.724/20；peer_relative unavailable；quality 13.5/15 | 最大回撤 `degraded=True`/`complete_interval=False` → 风险维度不可用并在 limitations/risks 明确披露，绝不当完整最大回撤；同类组仅 3 个成员（<5）→ 同类相对不可用；覆盖率恰好 60% 仍只能 provisional。 |
| `000300` 德邦德利货币 | 货币基金 | `scored`，`score=51.5432`，`max_available=100`，coverage=1.0 | `yield_performance` 16.5432/40；`yield_stability` 0.0/25；`data_quality_verifiability` 35/35 | 使用货币独立评分（每万份收益累计近似折算 + 7日年化区间），不用 NAV 指标、不与净值型基金比较；strengths 仅“数据质量较高”，risks 指出 7 日年化区间波动较大；高分不是收益保证。 |

> 说明：上述分数是透明阈值/权重下的历史研究评分，不是收益预测、排名、Alpha、投资建议；完整样本结果中有 55/79 为 provisional（主要因同类相对不可用），7/79 insufficient_data（主要是核心收益不可用/数据质量受限），不能对外称“79 只基金全部完成评分”。

## 7. 专项测试与完整测试结果

### 7.1 新增专项测试（`tests/test_3b9_18_scoring.py`，15 项）

覆盖用户要求的全部场景：

1. 权重合计正确（100）、正常基金完整评分结构、原始加权得分不归一化。
2. 缺失维度 score=None、不计 0；provisional 的 score≤max_available_score，coverage/max_available 正确。
3. 核心收益缺失、覆盖率<60% 时 `insufficient_data` 且 `score=None`。
4. 类型组映射（股票/混合/债券/指数/QDII/货币）与未知类型不可评分；跨类型 peer context 被阻断，同类成员 actual 日期不一致/成员<5 阻断。
5. 货币基金独立 rubric（40/25/35），不使用 NAV 指标、不参与净值型同类排名。
6. 基准不可用不伪造 excess return/Alpha；screening 的 benchmark 条件返回 insufficient_data。
7. 最大回撤 degraded/complete_interval=False 披露、风险维度 unavailable；筛选条件 insufficient_data、不 fail。
8. 净值质量不合格（acc 代理资格不成立/非正 acc）使评分受限、score=None，筛选 `require_quality_ok` fail。
9. 可重复计算（同输入连续两次结果完全相等、不修改输入）、评分 basis 可追溯到原始指标路径/值/日期。
10. 筛选 pass/fail/insufficient 三态、多条件阈值、类型/子类型隔离、批量三桶输出。
11. 回撤/波动/稳定性/同类/基准条件分别 pass/fail/insufficient；有效窗口不足与波动率未年化不误判。
12. 规模（AUM）上下限/可信度等级/PIT 条件与缺失→insufficient；申赎状态/支付宝 unknown 条件。
13. 临时 DB 读取最新份额级规模（优先于基金级）/申赎信息；端到端 `run_screening_and_scoring` 只读、样本计数不变。
14. 临时库历史行/文件字节哈希在质量摘要和分析调用前后不变；未写数据库。
15. 以上共 15 passed（无 skip）。

### 7.2 结果与命令

均使用 `Set-Location D:\ymy\jj-agent`、`PYTHONUTF8=1`、`.\.venv\Scripts\python.exe -m pytest ... -q -p no:cacheprovider`：

| 轮次 | 范围 | 结果 | 证据 |
|---|---|---|---|
| RED | 新增专项（实现前） | 模块不存在，pytest collection `ImportError: cannot import name 'scoring'`，1 error，exit 2（1.44s） | `reports/evidence/phase3B9_18/red_new_tests.log` |
| GREEN | `tests\test_3b9_18_scoring.py` | **15 passed in 15.78s**，exit 0 | `green_new_tests.log` |
| 实际样本只读副本 | `D:\ymy\Temp\b918_prod_readonly_copy.db`，示例配置 | 79 funds / 86 shares；screening pass=17/fail=59/insufficient=3；scoring scored=17/provisional=55/insufficient=7；临时运行耗时约 112s | `sample_scoring_results.json`、`sample_run.log` |
| 完整测试（无 `--deselect`/skip） | 全量 | **4745 passed, 1 warning in 1548.20s (0:25:48)**；0 failed，0 skipped，exit 0 | `full_pytest.log` |

### 7.3 完整 pytest 验收说明

- 完整命令只带 `-q -p no:cacheprovider`，未使用 `--deselect`、`-k` 或 skip；完整日志保留在 `reports/evidence/phase3B9_18/full_pytest.log`。
- 结果详见日志末行；正式库/前瞻指纹在完整测试后复核见第 8 节。

## 8. 正式数据库和前瞻资产前后指纹

仅只读访问正式库；未执行迁移、未写入、未修改历史净值/前瞻 registry/原始响应。正式样本评分是在临时副本上运行，不以任何方式写正式库。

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
| 前瞻 registry SHA256 | `9fa0098eca79d0da55b08c3e73f1f9654e5ee16c84362f616c0d4e483da966b1` | 同左（完全一致） |
| responses 文件数 / 集合哈希 | 52 / `c691ba7415b2288ebca48da3abd187a30ee62c9cb92b0c321f9be875c43c111a` | 同左（完全一致） |
| 三门禁 | 均 False | 均 False（ready_for_backtest / ready_for_formal_ranking / benchmark_fully_reproducible） |

前后整对象比较：**完全相等**（`EQUAL_TO_BEFORE True`）。`prod_forward_before.json` 已在运行前保存；`prod_forward_after.json` 在完整测试后生成比对。

## 9. 仍未解决的问题及影响

1. **PIT/历史时点可得性与连续性未验证**：现有 `continuity_verification=cannot_verify`、`pit_verified=False`；评分只是历史描述性研究分，不是正式投资研究资格、回测可用性或未来业绩预测。`ready_for_backtest`/`ready_for_formal_ranking`/`benchmark_fully_reproducible` 保持 False。
2. **收益口径仍是累计净值代理**：`acc_nav_cumulative_proxy` 不是官方复权总回报；分红记录不完整，未用分红修复历史值；收益/回撤基于原值。高质量总回报仍需官方复权净值/完整分红证据。
3. **基准不可用/超收益未实现**：多数基金无复合基准登记或证据不足；本轮只披露 `excess_return_status="not_available"`，不计算基准超额收益；同类相对分位不是 Alpha，不能互相替代。后续即使基准证据到位，也应先解决 PIT/共同区间/权重证据再接 Alpha。
4. **数据覆盖率仍有限**：正式池 79 只中仅 17 只 scored（10 指数 + 7 货币），55 只 provisional 主要因同类相对不可用（同类成员<5/组不可验证/成员实际日期不一致/成员 acc 资格不成立）；7 只 insufficient_data（核心收益/质量受限）。不可把 provisional 分数当完整 100 分或正式排名；也不应因为数据不足就认定基金表现差。
5. **规模数据为 C 级平台观测日期（非 PIT）**：`fund_aum_history` 683 行来自平台观测；detail 多数 `point_in_time_usable=false`、`period_end_verified=false`。本轮只把规模/可信度用于可配置筛选与披露，不把规模大小当作收益因子；规模缺失为 insufficient_data（非 fail）。申赎状态只有 12 行且支付宝状态 unknown；不能代表全部份额或实时可交易性，更不连接支付宝。
6. **绝对量表是研究分档约定，不是校准过的预测因子**：收益/回撤/波动率 cap 与货币收益上限均由本轮显式设定，未经统计拟合/交叉验证/前瞻检验；权重（25/25/20/15/15；货币 40/25/35）是可解释第一版，不是最优权重。更换阈值会改变分数；不能把分数差异解释为统计显著性。
7. **风险调整收益/下行风险未纳入独立评分**：Sharpe/Sortino/Calmar 依赖无风险利率或基准，当前缺失故不用；风险维度只使用最大回撤 + 年化波动率；downside volatility 仅在底层 key_metrics/indicators 存在，未强行纳入。后续需要可靠无风险利率与基准再扩展。
8. **样本范围限制**：默认场外研究池排除清盘与场内 ETF（79 只/86 份额），不是全市场；样本存在存续偏差/筛选偏差，不能外推到全市场或未来。本轮未修改样本数量、未增加任何基金。
9. **货币基金独立评分未做同类相对分位/净值风险**：只用每万份收益累计近似折算与 7日年化区间；7日年化是参考值不是已实现收益，金额累加/10000 未考虑复利，不能与净值型收益/回撤/波动比较；也不构成货币基金安全性排名。
10. **脚本运行成本**：正式样本在临时副本上运行约 112s（包含既有 analyze_universe 与逐基金只读基准评估）；若直接连接真实库需仍坚持只读并接受耗时。正式库未执行任何迁移；3B-9.15 迁移工具仍待人工授权，`--apply` 未运行。
11. **DSE 23:00 任务、前瞻 registry/原始响应、正式库、样本数量未改动**；本轮不进入 3B-9.18 之后的自动交易/资金分配/评分优化阶段。

（完）
