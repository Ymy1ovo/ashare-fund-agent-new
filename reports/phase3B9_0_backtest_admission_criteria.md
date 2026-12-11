# 阶段3B9_0 回测准入统一规则

- 适用：场外公募指数基金、ETF联接、主动权益、债券、货币A与C份额，不含场内ETF
- 数据库只读：data/fund_agent.db
- 门禁：app/fund/benchmark_engine/service.py overall_gate三项保持False
- 原则：缺一即阻断，不得降门槛，不得用描述结论替代准入证据

---

## 1 十二项准入

### 1 净值完整性

- fund_nav_daily须覆盖目标份额全历史，nav_status为normal，nav_gap_over_15d为0或已归因
- money_yield与net_value不得混算，unit_nav空须与货币口径一致
- 当前：86份额245656行，warning有3条缺口，42份额分红完整性未验证，故全样本未达标

### 2 清盘与幸存者偏差

- fund_master lifecycle_status须全明确，fund_lifecycle_events须覆盖全部终止与转型
- fund_data_quality中liquidated_fund_list_missing须为0
- 当前：terminated 41对事件terminated 41，但71本体无事件，missing 1条封板，故阻断

### 3 生命周期事件

- established与terminated日期加announcement_date齐备，evidence非third_party为主
- 当前：49条中third_party 8条，71本体无记录，故阻断

### 4 经理任职历史

- fund_manager_history须覆盖目标基金全历史，start与end连续，evidence为A-及以上
- 任职期不得外推全历史
- 当前：仅9基金21条，区间2016至2023，manager_tenure_unknown 11条，故阻断


### 5 费用与持有阶梯

- fund_fee_rules须覆盖目标份额全部fee_type，tier_order连续，rate加holding_days_min加max齐备
- effective_from与effective_to闭环，evidence为A-及以上，137无规则须为0
- 当前：90条中79无生效，90无到期，申赎销售0生效，137份额无规则，故阻断

### 6 A与C差异

- fund_share_classes三费须非空，sales_service_fee区分A与C，purchase与redemption分档须分份额
- 当前：三费149全空，仅约12份额有规则，A 53与C 10无法分成本，故阻断

### 7 场外确认规则

- 申购确认日、赎回到账、15点截止、节假日顺延须有产品级参数表
- fund_subscription_status中alipay_purchasable不得为unknown
- 当前：12条全unknown，故阻断

### 8 交易日历与15点截止

- A股用market_calendar_day stock与trade_calendar，债与港股须用各自官方日历，不得套用
- 15点后申赎计入下一交易日须在引擎硬编码并测试
- 当前：债与港股官方日历未取得，tr_candidate_quality已明示不得套用，故涉债港股阻断


### 9 基准口径与有效期

- benchmark_composite须is_complete与is_reproducible全1，component中cash与bond须有可用序列
- weight与weight_evidence须有生效区间，恒生等指数须完成映射
- 当前：15条全0，34成分中cash与bond全不可用，012344恒生未映射，故全部阻断

### 10 规模等因子时点可用性

- fund_aum_history须覆盖目标基金逐季或逐日，report_date加disclosed_at区分发布与报告期
- 因子只能用当时已披露值，不得用最新值回填历史
- 当前：仅8基金683条，多数年份每年约48条，无法全样本逐日还原，故阻断

### 11 来源与质量等级

- 合同级强于平台转述，benchmark须有合同原文，tracking_index不得全空
- fund_data_quality中missing须为0，指数须A级或B级无警告
- 当前：benchmark 78条为平台转述，tracking全空120，quality有missing 7类，指数10个B级带警告，故阻断

### 12 前视偏差与泄漏检查

- real_history_start不得为unknown，point_in_time_proven须为真，return_basis须明确
- TR 12候选须formal_series_admitted为1，费用与规模须逐日当时可知
- 当前：TR 12条real_history_start全unknown，formal全0，index_master return_basis全unknown，故阻断

---

## 2 五个层级严格区分

- 可以计算：指单表结构层诊断通过，如记录数与升序与非空检查，可在合成数据或受限范围做公式验证，不代表可用真实历史下结论
- 可以研究：指RESEARCH_CANDIDATE或DESCRIPTIVE_ONLY，在范围过滤加unknown声明下做人工描述，不得称回测
- 可以回测：指十二项全部达标加三门禁中ready_for_backtest为真，当前0策略达标，任何自称回测数字一律视为违规
- 可以正式排名：指回测达标上再加同类可验证组达5本体以上加基准全复现加成本精确，ready_for_formal_ranking为真，当前0组达标
- 可用于人工投资辅助：指排名达标上再加合同级证据加持续披露加人工复核，仅输出文字框架与风险提示，不输出买卖建议，当前仅允许描述性辅助

禁止混用：不得用可以计算代替可以研究，不得用可以研究代替可以回测，不得用回测代替排名，不得用排名代替投资建议。

