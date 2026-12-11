# 阶段3B9_0 策略研究可行性报告

- 工作目录：D:/ymy/jj-agent
- 数据库：data/fund_agent.db，只读SELECT，不做任何写入
- 门禁引用：app/fund/benchmark_engine/service.py overall_gate
- 日期：2026-12-11
- 约束：不开发策略，不回测，不碰门禁，不编造数字

---

## 1 只读盘点总表

### 1.1 表行数与字段

- fund_master 120行：fund_code_primary，fund_name，fund_type_l1，fund_type_l2，benchmark，established_date，terminated_date，lifecycle_status，is_index_fund，tracking_index
- fund_nav_daily 245656行：share_class_id，nav_date，nav_kind，unit_nav，acc_nav，per_10k_yield，seven_day_annual，nav_status
- fund_share_classes 149行：share_class_code，share_class_type，is_primary，management_fee，custody_fee，sales_service_fee
- fund_fee_rules 90行：share_class_id，fee_type，tier_order，rate，holding_days_min，holding_days_max，effective_from，effective_to，evidence_level
- fund_lifecycle_events 49行：fund_id，event_type，event_date，announcement_date，evidence_level
- fund_manager_history 21行：fund_id，manager_name，start_date，end_date，tenure_days
- fund_aum_history 683行：fund_id，share_class_id，report_date，aum_total，shares_total，disclosed_at
- fund_dividends 376行：share_class_id，record_date，ex_date，pay_date，cash_per_share
- fund_data_quality 34行：table_name，record_key，check_name，status，detail
- benchmark_composite 15行：benchmark_name，benchmark_raw_text，is_complete，is_reproducible，missing_reason
- benchmark_composite_component 34行：composite_id，component_type，index_code，weight，data_available
- tr_candidate_master 12行：tr_code，price_index_code，mapping_verified，continuity_level，real_history_start
- tr_index_daily_raw 55942行：tr_code，trade_date，close，evidence_relative_path
- index_daily 50603行：index_code，trade_date，close，raw_basis，quality_status
- index_master 10行：index_code，index_name，return_basis，data_status
- market_calendar_day 9130行：market为stock，calendar_date，is_open
- trade_calendar 8797行：trade_date
- fund_subscription_status 12行：share_class_id，as_of_date，alipay_purchasable


### 1.2 覆盖区间与缺失

- fund_master：lifecycle_status中terminated 41，unknown 79。fund_type_l1空41行。established_date非空78，区间2001-12-18至2026-03-27。benchmark非空78，空42。tracking_index全空120。is_index_fund合计38。
- fund_nav_daily：区间2001-12-18至2026-11-23，共86份额。nav_kind中net_value 214466，money_yield 31190。nav_status全normal。unit_nav空31190，对应货币口径。
- fund_share_classes：A 53，C 10，E 3，plain 83。is_primary为1计120，为0计29。三费与上市终止日期149全空。与fee关联后137份额无规则，仅约12份额有规则。
- fund_fee_rules：purchase 20，redemption 34，management 12，custody 12，sales_service 12。evidence为C计79，为A-计11。effective_from空79。effective_to空90。申赎销售阶梯生效日全0，仅custody 8条与management 3条有生效日。持有下限空56条。
- fund_lifecycle_events：established 8，terminated 41。区间2005-11-16至2026-01-20。约49本体有事件，71本体无记录。evidence为B 41条，third_party 8条。清盘名单不全。
- fund_manager_history：仅9基金21条，18经理名。区间2016-04-16至2023-06-07。end_date空17。quality中manager_tenure_unknown缺失11条。
- fund_aum_history：仅8基金12份额683条。区间2005-12-31至2026-11-19。2010年47条，2020年后每年约48条。evidence为C 675条。
- fund_dividends：42份额376条，区间2002-06-26至2026-11-11。
- fund_data_quality：34条。missing含redemption_fee_missing 12条，redemption_fee_tier_missing 1条，liquidated_fund_list_missing 1条，manager_tenure_unknown 11条，alipay_purchasable_unknown 1条。warning含nav_gap_over_15d 3条。
- benchmark_composite：15条is_complete全0，is_reproducible全0。缺因含cash、bond_index、fixed_rate无序列，012344另含恒生指数未映射。component 34条中指数成分可用，cash与bond全不可用。
- tr_candidate_master：12条real_history_start全unknown，validated与formal全0。mapping_verified为1计10，为0计2。continuity中has_unresolved_suspicion 9条，verified_against_proxy 1条，unknown 2条。
- tr_candidate_quality：coverage为verified 9条，unknown 3条。continuity为has_unresolved_suspicion 8条。real_history_start全unknown。日历备注为A股代理，非官方发布，债与港股不得套用A股日历。
- tr_index_daily_raw：55942条，12代码，区间20040101至20261126，分代码3003至5563不等。
- index_daily：50603条，10代码，区间2004-01-01至2026-11-20。000012计5558，000300计5558，399997计4345，930930计2999，H30184计5316。index_master 10条return_basis全unknown。
- market_calendar_day：stock 9130条，区间2005-01-01至2026-12-31，开市6070。债与港股官方日历未取得。
- trade_calendar：8797条，区间1990-12-19至2026-12-31。
- fund_subscription_status：12条alipay_purchasable全unknown。

### 1.3 证据封板引用

- 基准可复现：reports/phase3B6_0_1_benchmark_coverage.md明确指数通过不等于基准可复现，当前0只可复现。DB中benchmark_composite 15条is_reproducible全0一致。
- TR的unknown：reports/phase3B6_2_3_3_candidate_matrix.md总览12只发布状态全unknown，时点全unknown，T4与T5为0，正式序列0只。reports/phase3B6_2_3_3_data_quality_report.md明确前三者不能推第四者。
- 研究池：reports/phase3B6_0_3_peer_coverage.md共26组，仅5组达5本体，仅4组可验证，bond_pure组14本体但键unknown评D。
- 数据质量：reports/phase3B6_0_2_data_quality.md中10指数B级，930930有56疑似缺口。reports/phase3B4_4_data_gap_research.md明确ready_for_next_stage为False，ready_for_backtest为False。
- 口径身份：index_master 10条return_basis全unknown，与reports/phase3B6_1_0_01_index_return_basis.md一致。


---

## 2 四问回答

### 2.1 哪些数据可用

- 净值本身可读：fund_nav_daily 245656行86份额，状态全normal，可做展示与描述统计，须注份额不全与货币口径差异。
- 价格指数可读：index_daily 50603行10代码，可做描述对照，但return_basis全unknown，不得当全收益用。
- TR原始返回可读：tr_index_daily_raw 55942行，可做结构诊断，不得当正式序列。
- 分红可读：376条42份额，可做事件标注，完整性未验证。
- 费率中11条A-生效日可用：custody 8条加management 3条，可做个案说明，不得推广到申赎阶梯。
- 规模中8基金683条可用：可做个案描述，不得做全样本因子。
- A股代理日历可用：market_calendar_day stock 9130条与trade_calendar 8797条，可做A股对齐，债与港股不得套用。

### 2.2 只能描述

- 同类比较只能描述：26组中仅3至5本体组勉强成组，纯债14本体但键unknown评D，描述须带可验证性说明。
- 经理任职只能描述：21条9基金，不得做任职归因。
- 生命周期只能描述：49条事件，不得做存活修正。
- 超额只能描述：15基准全不可复现，相对收益只能称相对公开价格指数偏离，不得称相对合同基准超额。
- 费用差异只能描述：A与C费率字段全空，规则仅约12份额，成本比较只能做条款文字描述，不得做扣费模拟。

### 2.3 可严谨研究

- 在限定下可做价格指数结构质量、TR结构诊断、净值缺口分布、费率证据等级、同类可验证性研究，均须带unknown声明与范围过滤。
- 当前无任何策略达BACKTEST_ELIGIBLE，原因见矩阵阻断条件。

### 2.4 缺失致严重偏差

- 清盘不全致幸存者偏差：41终止对49事件，71本体无事件，liquidated_fund_list_missing封板。
- 费率有效期不全致成本低估：effective_from空79，effective_to空90，申赎阶梯0生效，137份额无规则。
- 规模费率时点不可用致前视偏差：规模仅8基金，费率仅11条有日期，无法逐日还原当时可知信息。
- 基准不可复现致评价漂移：15基准0可复现，cash与bond成分0可用。
- TR官方日度unknown致口径不可证：12候选real_history_start全unknown，return_basis全unknown，债港股日历缺失。


---

## 3 A至E五类方向评估

### A 指数配置

- 结论：DESCRIPTIVE_ONLY，不可回测。
- 可用：index_daily 10代码50603行，trade_calendar 8797天，market_calendar_day开市6070天。
- 阻断：return_basis全unknown，债000012与港股930930涉非A股日历，官方日历未取得。TR 12候选全unknown，价格替代全收益会低估分红。
- 证据：index_master查询，tr_candidate_quality 12条，reports/phase3B6_0_2_data_quality.md，reports/phase3B6_2_3_3_candidate_matrix.md。
- 禁止落实：场外指数按15点截止与T加确认，不得按ETF盘中套利建模。

### B 联接选择

- 结论：BLOCKED为主，个别仅DESCRIPTIVE_ONLY。
- 可用：etf_linked broad沪深300有5本体可做数量描述，ordinary_index broad中证500有5本体。
- 阻断：15基准0可复现，联接cash权重5个点无序列，跟踪误差无法严谨计算。benchmark_composite 15条is_reproducible全0为直接证据。
- 证据：benchmark_composite与component 34条，reports/phase3B6_0_1_benchmark_coverage.md。
- 禁止落实：联接不得等同ETF套利。确认与到账规则在fund_subscription_status全unknown下无参数，只能文字提示风险。

### C 主动筛选

- 结论：BLOCKED。
- 可用：active_equity中证800有5本体可描述，沪深300有4本体，中证500有2本体。
- 阻断：经理仅9基金21条，持仓未接入，规模仅8基金，主动基准如110022与161005与012344全含不可复现成分，012344恒生未映射，清盘不全无法修正。
- 证据：fund_manager_history 21条，fund_aum_history 683条，benchmark 25至30号主动基准，reports/phase3B6_0_3_peer_coverage.md。
- 禁止落实：任职期不得外推全历史，无持仓不得推断暴露。

### D 债券筛选

- 结论：BLOCKED。
- 可用：纯债组14本体但键unknown评D，000012有5558行可做价格描述。
- 阻断：return_basis为unknown，H00012与N00012净价含息差异未解，官方债券日历未取得，久期信用转债字段全空，bond成分无序列。
- 证据：index_master 000012行，tr_candidate_quality债券2条unknown，peer_coverage中bond_pure评D。
- 禁止落实：无持仓不得推断久期信用，不得输出久期排序，只能输出缺失清单。

### E 多基金组合

- 结论：BLOCKED。
- 可用：86份额净值可做等权展示，须声明非投资建议。
- 阻断：需统一基准加统一成本加统一可投日期三者齐备，当前基准0可复现，费用137份额无规则且79无日期，到账确认全unknown，前视与幸存双偏差未解。
- 证据：fund_data_quality 34条，fund_fee_rules有效期，fund_subscription_status全unknown，benchmark 0可复现，lifecycle不全。
- 禁止落实：场外确认与赎回到账与15点截止必须建模，无参数来源故不得回测，只能做人工辅助文字框架。

---

## 4 明确禁止事项

1. 联接不等于ETF套利：联接按收盘净值确认，不存盘中套利。
2. 任职期不等于全历史：21条9基金不得外推产品全历史能力。
3. 无持仓不得推断久期信用：久期与信用与行业暴露一律标unknown，不得用名称推测。
4. 场外规则必须建模：确认日与到账与15点与节假日顺延缺一即不可回测，当前subscription全unknown。
5. 基准未复现不得称超额：只能称相对公开价格指数偏离描述。
6. TR的unknown不得绕过：历史记录存在不等于当时已发布，12候选real_history_start全unknown。

---

## 5 评级纪律

- 可研究仅指限定人工描述性研究，不等同可回测。
- 不虚增BACKTEST_ELIGIBLE，未来满足须逐项列证据编号与查询语句，否则仍为BLOCKED。
- 三门禁在app/fund/benchmark_engine/service.py overall_gate保持False，不得以报告结论视为开门。

