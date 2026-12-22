# 场外基金数据覆盖审计（研究沙盒）

> 数据覆盖审计仅用于研究沙盒：缺失项显式列出、不填 0、不伪造数据；补录正式库需独立备份、来源证据与明确迁移授权。

- research_only: True
- is_formal_advice: False
- generated_at: 2026-12-22T16:12:18+08:00

## 数据规模

| 指标 | 值 |
| --- | --- |
| 基金主数据（只） | 120 |
| 份额类别（个） | 149 |
| 净值条数 | 245656 |
| 最新净值日期 | 2026-11-23 |
| 分红条数 | 376 |

## 费率覆盖

| 费率类型 | 覆盖份额数 |
| --- | --- |
| purchase | 8 |
| redemption | 11 |
| management | 12 |
| custody | 12 |
| sales_service | 12 |
| purchase+redemption 双覆盖 | 8 |
| management+custody 双覆盖 | 12 |

- 年度费率覆盖份额：000015、000016、000051、000198、000478、007300、007301、012414、110020、110022、161005、161725

## 持有期与组合

| 项目 | 值 |
| --- | --- |
| 结构化持有期表可用 | False |
| 结构化持有期规则数 | N/A |
| 名称提示份额数 | 12 |
| min_holding 非空份额数 | 0 |
| 组合表可用 | True |
| 组合数 | 0 |
| 持仓记录数 | 0 |

## 数据缺口

| 缺口 | 级别 | 标题 | 详情 | 建议 |
| --- | --- | --- | --- | --- |
| management_custody_fee_coverage | warning | 年度管理费/托管费覆盖不足 | 仅 12/149 个份额同时具备 management+custody 规则 | 从官方公告/费率页补录 fund_fee_rules 并保留来源证据；补录正式库前需备份与明确迁移授权；缺失项页面 fail-closed 显示 N/A |
| holding_period_structured_data | warning | 持有期天数缺少结构化数据 | 名称含持有期/定开特征份额 12 个；结构化表 available=False，规则数=None；min_holding 非空=0 | 补充 fund_holding_period_rules 结构化规则或显式手工配置；禁止从名称推断天数 |
| portfolio_holdings_empty | info | 组合持仓表为空 | portfolio=0 行，portfolio_holding=0 行 | 组合持仓为用户数据，不伪造；由用户维护组合表或在页面 11 手工输入持仓 JSON |
| annual_fee_share_class_columns | info | 份额表年度费率列全为空 | fund_share_classes.management_fee/custody_fee/sales_service_fee 均 NULL | 年度费率以 fund_fee_rules 为准；如需冗余列可由后续数据治理补录并交叉核对 |

## 限制

- 本审计只读检查，不写入正式库、不自动补录数据。
- 年度费率覆盖缺口需从官方公告/费率页补录并保留来源证据；持有期天数需结构化数据源。
- 组合持仓表为 0 行时属于用户数据缺口，不伪造示例持仓。
