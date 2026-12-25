# 正式决策就绪度审计（研究沙盒，只读）

> 研究沙盒正式决策就绪度审计：仅检查门禁、数据新鲜度、多窗口后续验证样本、快照稳定性、同类组可靠性与数据完整性；不打开门禁、不修改正式库，不构成正式投资建议或交易指令。

- 阶段/策略版本：3B-47 / 3B-47.v1
- as_of_date：2026-12-25
- 就绪状态：`blocked`；ready_for_formal_investment=False

## 检查清单

| 检查 | 结果 | 要求 | 详情 |
| --- | --- | --- | --- |
| gates_open 三项业务门禁全部开启 | 未通过 | ready_for_backtest / ready_for_formal_ranking / benchmark_fully_reproducible 全部为 true | 当前静态门禁保持关闭；本审计不修改 app/gates.py |
| nav_freshness 正式库净值数据新鲜度 | 未通过 | as_of_date 与最新净值日滞后 ≤ 5 天 | 最新净值 2026-11-23，as_of_date 2026-12-25，滞后 32 天 |
| validation_samples 多窗口后续净值验证样本 | 未通过 | 至少 1 个判断序列最新快照在 20/60/120 条窗口中至少有 1 个 descriptive_available | 已验证序列 0/3，可用窗口对 0 个 |
| stability_samples 跨日判断快照稳定性样本 | 未通过 | 至少 1 个序列具有 ≥2 个快照日且状态为 stable 或 changed_explained | 可用稳定序列 0/3；状态分布 {'insufficient_history': 3} |
| peer_reliability 同类组高可靠性覆盖 | 未通过 | 至少 1 个 high 可靠性同类组 | high 可靠性同类组 0/28 |
| data_completeness_p1 数据完整性 P1 项清零 | 未通过 | 数据完整性优先级 P1 项 = 0 | P1 项 4 个：['fee:purchase_redeem_coverage', 'audit:holding_period_structured_data', 'data:nav_freshness', 'peer:reliability_blocked_low'] |
| data_quality_non_ok 数据质量非 ok 记录清零 | 未通过 | fund_data_quality 非 ok 记录 = 0 | 非 ok 记录 29 条 |

## 阻塞原因

- gates_open: 当前静态门禁保持关闭；本审计不修改 app/gates.py
- nav_freshness: 最新净值 2026-11-23，as_of_date 2026-12-25，滞后 32 天
- validation_samples: 已验证序列 0/3，可用窗口对 0 个
- stability_samples: 可用稳定序列 0/3；状态分布 {'insufficient_history': 3}
- peer_reliability: high 可靠性同类组 0/28
- data_completeness_p1: P1 项 4 个：['fee:purchase_redeem_coverage', 'audit:holding_period_structured_data', 'data:nav_freshness', 'peer:reliability_blocked_low']
- data_quality_non_ok: 非 ok 记录 29 条

## 限制

- 本审计只判断证据是否满足预设就绪条件，不修改门禁静态策略；门禁开启必须另行审计与授权
- 不自动补数据、不写正式库、不伪造数据；P1 项需官方来源与授权后补录
- 即使全部检查通过，仍需人工复核并单独评审门禁放行，不构成正式投资建议或交易指令

