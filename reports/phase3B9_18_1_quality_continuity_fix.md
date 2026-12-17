# 阶段 3B-9.18.1 数据质量评分连续性验证边界修正

- 执行日期：2026-12-17（Asia/Shanghai）
- 基线提交：`c7f236cf515f3b0838d3e051896bf11d162901cd`
- 问题：`app/fund/research/scoring.py` 的净值型与货币基金数据质量维度在 `gap_count_over_threshold=0` 时直接把连续性子项设为 1.0；即使 `continuity_verification=cannot_verify`，未验证连续性仍可获得满分子项，评分偏乐观。
- 结论：**新增专项 8 passed；联合专项（3B-9.18 + 3B-9.18.1）23 passed；完整 pytest（无 `--deselect`/`-k`/skip）4753 passed, 1 warning in 2043.84s（34:03），0 failed、0 skipped、0 deselected、exit 0；79 只样本 scored 17→0、provisional 55→69、insufficient_data 7→10；正式库与前瞻资产前后指纹一致；未修改收益、风险、同类计算逻辑，未修改正式数据库/历史净值/前瞻资产/样本数量/门禁/定时任务。**

## 1. 修改了什么

### 1.1 生产代码

仅修改 `app/fund/research/scoring.py` 的数据质量维度与评分汇总（partial 维度支持）：

| 位置 | 修改 |
|---|---|
| `_continuity_assessment()`（新增） | 分类连续性证据：`verified_no_gap`、`verified_with_gap`、`unverified`、`verification_data_missing`；只有显式 verified 状态且 gap 证据有效时才给连续性子分 |
| `_quality_partial_score()`（新增） | 统一净值型/货币基金计算：连续性未验证或证据缺失时排除连续性子项（40% 完整性 + 30% 历史跨度），维度状态为 `partial`，有效最高分下调为权重的 70%；已验证时按原规则（无缺口=1.0，有缺口=`clip(1-gap_count/3)`） |
| `_dim_nav_quality()` | 改用上述助手；basis 新增 `continuity_status`、`continuity_component_included`、`continuity_reason`、`excluded_components`、`partial`、`effective_max_score`，`components.continuity=None`（不是 0）若未验证；source_paths 增加 `quality.continuity_verification`、`quality.gap_count_over_threshold` |
| `_dim_money_quality()` | 同上（权重 35，未验证时有效最高分 24.5）；不使用净值型指标 |
| `_ok_dim()` | 支持 `max_score` 有效上限与 `status="partial"`/`partial=True`；旧调用默认 max_score=weight、status=ok，不改变其他维度 |
| `_finalize()` | `max_available_score` 改为汇总可用维度的有效 `max_score`（partial 只计 10.5/24.5，不计完整 15/35）；存在 partial 时不能是 `scored`；partial 维度不列入 `unavailable_dimensions`，但写入 `partial_dimension_count` 与 limitations；未验证/缺失/已验证有缺口/已验证无缺口四类在 limitations 中区分披露；不重新归一化 |
| `_explain()` | partial 数据质量维度的 strengths 不再声称“连续性较高”，改述为完整性/历史跨度子项；ratio 使用有效 max_score |

未修改：收益窗口/风险/同类相对/基准计算逻辑、筛选阈值逻辑（筛选的 `require_quality_ok` 仍只判断既有净值质量阻断条件；本轮只修正评分连续性边界）。

### 1.2 连续性四类状态

| 状态分类 | 触发条件 | 连续性子分 | 维度处理 |
|---|---|---|---|
| `verified_no_gap` | `continuity_verification` 为显式 verified（`verified`/`continuity_verified`/`verified_continuity`/`verify` 或 True）且 `gap_count_over_threshold=0`（整数且≥0） | 1.0 | 维度 `ok`，有效最高分=完整权重 |
| `verified_with_gap` | verified 且 gap_count≥1 | `clip(1-gap_count/3)`（1→0.6667，3→0） | 维度 `ok`，仍按完整权重计入可得最高分；子项随缺口下降 |
| `unverified` | 状态为 `cannot_verify`、`unknown`、`unverified` 等未知/未验证字符串（包括无法识别的值） | 不计分（`components.continuity=None`，不是 0） | 维度 `partial`，有效最高分=权重的 70%（净值型 10.5/15，货币型 24.5/35） |
| `verification_data_missing` | `continuity_verification` 缺失/None/空字符串；或已声明 verified 但 `gap_count_over_threshold` 缺失/None/bool/非整数/负数 | 不计分（None） | 维度 `partial`，有效最高分=权重的 70% |

关键边界：
- `cannot_verify` + `gap_count=0` 不再进入满分分支（旧实现错误点）。
- 已声明 verified 但缺 gap_count 不默认无缺口。
- gap_count 缺失与验证状态缺失可区分：`cannot_verify` 且 gap 缺失归 `unverified`；状态缺失归 `verification_data_missing`。
- 未验证时不是把连续性记 0 分：子项为 `None` 并排除；数据质量维度保留可验证的完整性/跨度部分计分。

### 1.3 评分汇总如何更新

- `score`：仅累计结果为 scored/provisional 时输出可用维度（含 partial）实际原始得分；insufficient_data 时为 None。
- `max_available_score`：可用维度有效 max_score 之和。正常净值型（peer 可用、cannot_verify）由 100 降为 95.5；货币型由 100 降为 89.5；同类不可用时由 85 降为 80.5。
- `coverage_ratio`：`max_available_score/100`。净值型上述情形分别为 0.955/0.805；货币型 0.895。
- `scoring_status`：任何 partial 存在时不能是 scored；核心维度可用且覆盖率≥60%→provisional；核心不可用或覆盖率<60%→insufficient_data。
- `unavailable_dimensions`：只列 status=unavailable 的维度；partial 不列入，但计入 `partial_dimension_count`，且 limitations/risks 明确披露部分计分和原因。
- `dimension_scores`：质量维度保留 `weight`（完整权重）与 `max_score`（有效上限）两个字段，避免把部分计分误读为完整分。
- 不对可用维度重新归一化：`score_is_normalized=False` 保持不变；score≤max_available_score 始终可核验。

## 2. 连续性未验证的基金现在如何计分

以真实样本（数据层统一给出 `continuity_verification=cannot_verify`）为例：

- 净值型：数据质量维度 `status=partial`，`max_score=10.5`（完整性 6 分上限 + 历史跨度 4.5 分上限），连续性 4.5 分子项不计入、不当 0 分；若完整性/跨度均满，质量分由旧 15.0 变为 10.5。
- 货币型：数据质量维度 `status=partial`，`max_score=24.5`（完整性上限 14 + 跨度上限 10.5），连续性 10.5 分子项不计入；完整性/跨度均满时质量分由旧 35.0 变为 24.5。
- 其他维度的计算与分数不变；总分变化仅来自质量子项收紧，筛选结果在示例配置下不变（示例筛选未把质量连续性作为连续值条件）。
- 所有 79 只真实样本质量维度均为 partial（79/79），因为现有数据访问层对净值型与货币型的 `continuity_verification` 都固定为 `cannot_verify`。在获得真实公布日历并把验证状态改为 verified 之前，任何样本都不能通过连续性子项拿到满分，也不能成为 scored（覆盖率上限分别为净值型 95.5、货币型 89.5）。
- 若未来数据层提供 verified+gap_count 证据：无缺口恢复完整子分；有缺口按 `1-gap/3` 下降（净值型每缺口 -1.5 分、货币型每缺口 -3.5 分），维度仍可 ok，但 limitations 会披露已验证有缺口。

## 3. 原来 79 只基金的评分分布变化

在正式库临时副本上用与 3B-9.18 相同示例筛选配置复算；正式库未写。输入样本仍为 79 只基金/86 份额，筛选逻辑未改。

| 指标 | 3B-9.18（旧） | 3B-9.18.1（新） | 变化 |
|---|---:|---:|---|
| screening pass/fail/insufficient_data | 17 / 59 / 3 | 17 / 59 / 3 | 不变（筛选未改） |
| scoring scored | 17 | 0 | -17（全部转 provisional） |
| scoring provisional | 55 | 69 | +14 |
| scoring insufficient_data | 7 | 10 | +3 |
| 不可用维度次数（peer_relative/return/risk_control/stability） | 62 / 7 / 5 / 1 | 62 / 7 / 5 / 1 | 不变 |
| 数据质量维度 partial | 0 | 79 | +79（全部 cannot_verify） |

状态迁移（旧→新）：
- `scored→provisional`：17 只（10 只指数型 + 7 只货币基金；这些在旧版覆盖率 100%，新版因质量 partial 覆盖率降为净值型 0.955 或货币型 0.895）。
- `provisional→insufficient_data`：3 只（`000001` 华夏成长混合、`000037` 广发景宁纯债、`050002` 博时裕富沪深300指数）；旧版因风险维度不可用+同类不可用，覆盖率恰为 60%（旧 max 60）而 provisional；新版质量 partial 后 max 降为 55.5、coverage 0.555<60%，且 score=None。这不是表现变差，而是数据可用性收紧。
- `provisional→provisional`：52 只；`insufficient_data→insufficient_data`：7 只。

分数变化（两版都有数值分者）：净值型统一 -4.5 分（旧连续性子项为满分 4.5 被撤下；样本中旧连续性均为 1.0/gap=0），货币型统一 -10.5 分；例如 `110020` 46.5983→42.0983（Q 15.0→10.5，max 100→95.5，scored→provisional）；`000015` 49.6402→45.1402（max 85→80.5）；`000300` 51.5432→41.0432（Q 35.0→24.5，max 100→89.5）。

完整新结果：`reports/evidence/phase3B9_18_1/sample_scoring_results.json`；运行摘要与对比：`sample_run.log`。

## 4. 新增测试及全量测试结果

### 4.1 新增专项（`tests/test_3b9_18_1_quality_continuity.py`，8 项）

均通过实际 `score_fund()` 验证（复用 3B-9.18 的 record 构造器，不访问正式库）：

1. 净值型 `cannot_verify` + gap=0：连续性 None、partial、质量 max=10.5、总 max=95.5/coverage=0.955、provisional、limitations 披露。
2. 净值型未知状态 `unknown`：归 unverified、partial。
3. 货币型 `cannot_verify` + gap=0：质量 max=24.5、总 max=89.5/coverage=0.895、provisional。
4. gap_count 缺失：verified 但缺 gap→`verification_data_missing`、partial；continuity_verification 缺失→`verification_data_missing`；货币型 cannot_verify+缺 gap→`unverified`。
5. 已验证且无缺口：连续性=1.0，净值型与货币型均可 scored/覆盖率 1.0。
6. 已验证有缺口：gap=1 连续性=2/3、gap=3 为 0，质量分依次下降 1.5/3.0（净值型），维度仍 ok。
7. 部分计分边界：核心收益可用但风险+同类不可用时，质量 partial 10.5 使总 max=55.5/coverage=0.555→insufficient_data、score=None；partial 不列入 unavailable_dimensions。
8. 可追溯/不归一化：输入不被修改、每维 score≤有效 max_score、总分=可用维度实际分之和、max_available=有效 max 之和、`score_is_normalized=False`、连续性为 None 不是 0、limitations 含“部分计分”。

同时更新了 3B-9.18 既有专项中与旧满分假设冲突的 6 个测试期望（normal/money 由 scored 改为 provisional，各 max/coverage 按 partial 质量下调 4.5/10.5 分），未降低断言强度；新增文件另行锁定边界。

### 4.2 结果与命令

工作目录 `D:\ymy\jj-agent`，`PYTHONUTF8=1`，`.\.venv\Scripts\python.exe -m pytest ... -q -p no:cacheprovider`：

| 轮次 | 范围 | 结果 | 证据 |
|---|---|---|---|
| RED | 新增 8 项（实现前） | **8 failed in 15.09s**，exit 1（旧实现：cannot_verify 得 ok/满分、无 continuity_status 等） | `red_new_tests.log` |
| GREEN | 新增 8 项 | **8 passed in 10.79s**，exit 0 | `green_new_tests.log` |
| 联合专项 | 3B-9.18（15）+3B-9.18.1（8） | **23 passed in 18.96s**，exit 0（更新后） | `related_history.log` |
| 完整 pytest（无 `--deselect`/`-k`） | 全量 | **4753 passed, 1 warning in 2043.84s (0:34:03)**；failed=0、skipped=0、deselected=0，exit 0；唯一 warning 为既有 StarletteDeprecationWarning | `full_pytest.log` |

## 5. 数据安全核验结果

仅只读访问正式库；样本评分使用 `D:\ymy\Temp\b9181_prod_readonly_copy.db` 临时副本；未执行迁移、未修改历史净值/前瞻 registry/原始响应、样本数量或定时任务。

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

前后整对象比较：**完全相等**（`EQUAL_TO_BEFORE True`）。

## 6. 仍未解决的问题及影响

1. **真实数据仍无已验证连续性**：现有数据访问层对净值型/货币型固定 `cannot_verify`（无真实基金公布日历）。在接入公布日历并产生 verified 证据前，79 只样本质量维度全部 partial、无一 scored（净值型覆盖率上限 95.5%、货币型 89.5%）。这是保守收紧，不是样本表现变化；不得为恢复旧分数而把 cannot_verify 改回满分。
2. **verified 的取值集合是约定**：当前认可 `verified`/`continuity_verified`/`verified_continuity`/`verify`/True；若上游未来使用其他字符串（如 `verified_continuity_ok`），会按 unverified 保守处理（partial），需要同步更新集合与测试，不能静默放行。
3. **仅部分计分不等于维度可用性完整**：partial 维度不进入 unavailable_dimensions，但会使整体不能 scored；下游若只看 `unavailable_dimensions` 可能漏掉 partial，必须同时看 `status`/`partial_dimension_count`/`max_available_score`。本轮已在 limitations 与维度字段显式披露。
4. **完整性子项仍默认缺失计数为 0**：`_dim_nav_quality` 对缺失的 issue 字段用 `or 0`；本轮范围是连续性边界，未改完整性证据 policy。若上游质量摘要缺失 issue_counts，应另行收紧（无关本轮问题，列为后续风险）。
5. **筛选与评分口径不同**：筛选 `require_quality_ok` 仍按旧阻断条件（rows/acc 代理/空值等），不因 cannot_verify 而把所有基金筛为 fail；连续性收紧只影响评分覆盖率与状态。示例筛选结果不变（17/59/3），这是预期行为而非遗漏。
6. **正式门禁未开放**：评分仍为研究第一版；PIT、官方复权总回报、基准证据、同类组可验证性等限制不变。不生成排名、Alpha、买卖指令或资金分配。

（完）
