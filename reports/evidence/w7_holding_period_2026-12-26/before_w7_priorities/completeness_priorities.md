# 数据完整性与验证样本优先级（研究沙盒，只读）

> 数据完整性与验证样本优先级只读审计：所有缺口显式列出，不自动写入正式库、不伪造数据、不填 0；补录需来源可追溯与明确授权；不构成正式投资建议。

- as_of_date: 2026-12-26
- 项目总数：6；P1=3、P2=2、P3=1

## P1

| 项目 | 类别 | 数量 | 说明 | 下一步 |
| --- | --- | --- | --- | --- |
| fee:purchase_redeem_coverage | fee_coverage | 24 | purchase+redemption 双覆盖 125/149，缺 24 个份额 | 按官方公告/费率页补录 fund_fee_rules 并按需补生效日；不填 0 |
| audit:holding_period_structured_data | holding_period | N/A | 名称含持有期/定开特征份额 12 个；结构化表 available=False，规则数=None，有效规则数=None；已覆盖提示份额 0 个，未覆盖 12 个（000053、010006、010007、010046、010047、010074、010075、010078、010079、010096、010097、010098）；min_holding 非空=0（该列为最低持有份额，不是持有期天数） | 按份额补录 fund_holding_period_rules 并附官方证据；禁止从名称推断天数 |
| peer:reliability_blocked_low | peer_group_reliability | 15 | 同类组 28 组：blocked=4 / low=11 / medium=11 / high=2 | 补全基金基准映射/指数族或来源证据并等待成员扩展；禁止通过改数据抬升等级 |

## P2

| 项目 | 类别 | 数量 | 说明 | 下一步 |
| --- | --- | --- | --- | --- |
| data:quality_non_ok | data_quality | 5 | status_counts={'missing': 2, 'ok': 29, 'warning': 3} | 核对质量记录原因；不直接改写质量状态或伪造数据 |
| fee:sales_service_coverage | fee_coverage | 23 | sales_service 覆盖 126/149，缺 23 个份额 | 按官方费率页/公告补录销售服务费；不填 0 |

## P3

| 项目 | 类别 | 数量 | 说明 | 下一步 |
| --- | --- | --- | --- | --- |
| audit:portfolio_holdings_empty | portfolio | N/A | portfolio=0 行，portfolio_holding=0 行 | 组合持仓为用户数据，不伪造；由用户维护组合表或在页面 11 手工输入持仓 JSON |

## 限制

- 优先级仅基于只读数据覆盖审计、同类组可靠性与快照稳定性，不构成正式投资建议或收益预测
- 所有缺口保持显式，不自动写入正式库、不伪造数据、不填 0
- 数据补录必须来源可追溯并有明确授权；本模块只输出只读优先级
- as_of_date 与净值滞后天数仅用于提示数据新鲜度

