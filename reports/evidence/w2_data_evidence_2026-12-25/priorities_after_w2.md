# 数据完整性与验证样本优先级（研究沙盒，只读）

> 数据完整性与验证样本优先级只读审计：所有缺口显式列出，不自动写入正式库、不伪造数据、不填 0；补录需来源可追溯与明确授权；不构成正式投资建议。

- as_of_date: 2026-12-25
- 项目总数：7；P1=3、P2=3、P3=1

## P1

| 项目 | 类别 | 数量 | 说明 | 下一步 |
| --- | --- | --- | --- | --- |
| fee:purchase_redeem_coverage | fee_coverage | 24 | purchase+redemption 双覆盖 125/149，缺 24 个份额 | 按官方公告/费率页补录 fund_fee_rules 并按需补生效日；不填 0 |
| audit:holding_period_structured_data | holding_period | N/A | 名称含持有期/定开特征份额 12 个；结构化表 available=False，规则数=None；min_holding 非空=0 | 补充 fund_holding_period_rules 结构化规则或显式手工配置；禁止从名称推断天数 |
| peer:reliability_blocked_low | peer_group_reliability | 16 | 同类组 28 组：blocked=7 / low=9 / medium=12 / high=0 | 补全基金基准映射/指数族或来源证据并等待成员扩展；禁止通过改数据抬升等级 |

## P2

| 项目 | 类别 | 数量 | 说明 | 下一步 |
| --- | --- | --- | --- | --- |
| data:quality_non_ok | data_quality | 16 | status_counts={'missing': 13, 'ok': 18, 'warning': 3} | 核对质量记录原因；不直接改写质量状态或伪造数据 |
| fee:sales_service_coverage | fee_coverage | 23 | sales_service 覆盖 126/149，缺 23 个份额 | 按官方费率页/公告补录销售服务费；不填 0 |
| peer:no_high_reliability_group | peer_group_reliability | 12 | 当前 28 组中 high=0；medium=12 组仅适合描述性对照 | 补齐基准信息与成员数量后重新审计；不通过修改数据抬升可靠性 |

## P3

| 项目 | 类别 | 数量 | 说明 | 下一步 |
| --- | --- | --- | --- | --- |
| audit:portfolio_holdings_empty | portfolio | N/A | portfolio=0 行，portfolio_holding=0 行 | 组合持仓为用户数据，不伪造；由用户维护组合表或在页面 11 手工输入持仓 JSON |

## 限制

- 优先级仅基于只读数据覆盖审计、同类组可靠性与快照稳定性，不构成正式投资建议或收益预测
- 所有缺口保持显式，不自动写入正式库、不伪造数据、不填 0
- 数据补录必须来源可追溯并有明确授权；本模块只输出只读优先级
- as_of_date 与净值滞后天数仅用于提示数据新鲜度

