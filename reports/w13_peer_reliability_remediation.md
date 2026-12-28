# W13 同类组可靠性只读盘点与两处分类名称匹配缺口修复（blocked+low 15→12，不写库）

- 执行日期：2026-12-28（Asia/Shanghai）
- 基线提交：`d9359b0`（W12：管理人官网历史法律文件费用补录）
- 用户要求：“继续吧”，延续已授权的数据治理路径；按 W13 方案对 3B-46 唯一 P1 项 `peer:reliability_blocked_low`（15 组）做只读盘点、证据核对，并仅修复有明确证据的分类名称匹配缺口。
- 边界：只读审计与只读复算；**不写正式库**（无备份、无事务写入）；不修改可靠性等级阈值、不改 `_group_reliability`、不修改 `normalize_benchmark` 复合基准拒绝规则、不修改 `app/gates.py`（三门禁保持 `false / static_closed`）；不伪造数据/成员、不无证据填 0；不宣称可正式投资；不触碰既有未跟踪 `reports/evidence/phase3B6_2_3_4_6_0/logs/_raw/` 与晨间流水线产物。

## 1. 只读盘点：变更前 15 组（blocked 4 + low 11）逐组根因

- 全量同类组（研究池非终止场外基金，`load_universe_ro` 默认口径）：**28 组** = blocked 4 / low 11 / medium 11 / high 2；`valid_for_batch_decision` 14 组；`blocked+low` **15 组**（38 个成员条目）。
- 逐组输入与根因见 `reports/evidence/w13_peer_reliability_2026-12-28/peer_inputs_audit_2026-12-28.json`（含每个成员的 `fund_master.benchmark`、`tracking_index`、`normalize_benchmark` 结果与 W2 F10 证据 URL/SHA）：

| 根因 | 组数（变更前） | 组键与成员数 | 本轮修复 | 说明 |
| --- | --- | --- | --- | --- |
| `classification_name_keyword_gap` | 3（均 low） | `etf_linked\|broad\|科创50`（1，011610）；`ordinary_index\|broad\|上证50`（1，005880）；`ordinary_index\|unknown\|科创50`（1，013810） | **是** | ETF 联接官方简称变体未识别 + 宽基关键词缺「科创50」；另影响 `etf_linked\|unknown\|科创50`（2，011608/011612，原 medium） |
| `composite_or_unrecognized_benchmark_refusal` | 2（均 blocked） | `active_equity\|unknown`（4：000006/000029/012344/110022）；`lof\|active\|unknown`（3：001889/002592/161005） | 否 | `fund_master.benchmark` 均已存在；`normalize_benchmark` 对多指数族复合基准/未收录指数族按规则返回 unknown，不猜、不强行归组 |
| `bond_bucket_schema_unavailable` | 2（均 blocked） | `bond_mixed\|unknown`（2：000003/000067）；`bond_pure\|unknown`（12：000005/000014/000015/000024/000028/000032/000037/000045/000047/000053/000054/000107） | 否 | `peer_group_key` 对 bond_pure/bond_mixed 固定写 `\|unknown`；库内无久期/信用/转债桶结构化数据 |
| `money_market_deposit_benchmark_not_index_family` | 1（low） | `money_market`（7：000009/000198/000203/000210/000300/000324/000509） | 否 | peer_key 有效且成员 7 只；基准为存款利率表述（非指数族），grouping_source=unknown / conf=none → low；`000198` benchmark 为空 |
| `singleton_member_count` | 7（均 low） | `active_equity\|中证A500`（000011）、`etf_linked\|sector\|中证全指半导体`（007300）、`lof\|active\|中债综合`（000673）、`lof\|active\|沪深300`（001888）、`lof\|index\|sector\|中证白酒`（161725）、`ordinary_index\|broad\|创业板指`（001879）、`ordinary_index\|unknown\|上证50`（004746） | 否 | 成员仅 1 只，研究池无同指数/同基准其他成员；等待成员扩展，不伪造成员 |

- 数据回填核对结论：15 组涉及 38 个成员中，仅 `000198` 天弘余额宝 `fund_master.benchmark` 为空，其余成员 `benchmark` 均已存在；指数类 `tracking_index` 已在 W3 按 F10 证据回填（本批 5 只受影响指数联接基金均有 W2 F10 `jbgk` URL/page_sha256 留档、W3 归一为 `科创50`/`上证50` 族）。因此：**本轮不存在可通过回填 benchmark/tracking_index 合法改变分组的缺口**；`000198` 即使补填基准（存款利率表述）也不会改变 `money_market` 低可靠性口径，本轮不写库。

## 2. 本轮代码修复（仅两处分类名称匹配缺口，不改阈值/不改数据）

- 修改 `app/fund/research/classification.py`：
  1. `classify_fund` 的 ETF 联接名称识别由仅「ETF联接」扩展为「ETF联接 / ETF发起联接 / ETF发起式联接」（去空格后匹配），并在 `basis` 记录实际命中 token；
     - 证据基金：`005880` 建信上证50ETF发起联接（全称「建信上证50交易型开放式指数证券投资基金发起式联接基金」）、`013810` 广发科创50ETF发起式联接（全称「广发上证科创板50成份交易型开放式指数证券投资基金发起式联接基金」），原被误判 `ordinary_index`；
  2. `BROAD_KEYWORDS` 增加「科创50」别名（原仅有「科创板」）；
     - 证据基金：`011608`（易方达上证科创50ETF联接）、`011610`（华泰柏瑞科创板50ETF联接）、`011612`（华夏科创50ETF联接）、`013810`（广发科创50ETF发起式联接），`tracking_index` 均为 `上证科创板50成份指数`（W3 归一为 `科创50`，confidence=high）；原 `011608/011612` 因简称含「科创50」但不含「科创板」被判 `unknown`，与 `011610` 被拆成两组。
- 未改动：`_group_reliability` 等级阈值/规则、`normalize_benchmark` 多指数族拒归组、`peer_group_key` 债券 `|unknown` 口径、`money_market` 来源/置信度口径、数据库任何字段、`app/gates.py`。
- 证据文件：`w13_fix_evidence_2026-12-28.json`（5 只基金修复前后 `product_class`/`index_scope`/`peer_key`、W2 F10 jbgk URL/page_sha256、规则变更与未改守卫清单）。

## 3. 同类组变化（只读复算）

| 指标 | W13 前 | W13 后 |
| --- | --- | --- |
| 同类组总数 | 28 | **25** |
| high 可靠性组 | 2 | **2**（不变：`etf_linked\|broad\|沪深300` n=5、`ordinary_index\|broad\|中证500` n=5） |
| medium | 11 | **11** |
| low | 11 | **8** |
| blocked | 4 | **4** |
| blocked + low | 15 | **12** |
| valid_for_batch_decision | 14 | 14 |

- 受影响 5 只基金与组键变化：

| 份额代码 | 基金简称 | 修复前 group / 级别 | 修复后 group / 级别 |
| --- | --- | --- | --- |
| 005880 | 建信上证50ETF发起联接 | `ordinary_index\|broad\|上证50`（n=1，low） | `etf_linked\|broad\|上证50`（n=3→4，medium） |
| 013810 | 广发科创50ETF发起式联接 | `ordinary_index\|unknown\|科创50`（n=1，low） | `etf_linked\|broad\|科创50`（n=4，medium） |
| 011610 | 华泰柏瑞科创板50ETF联接 | `etf_linked\|broad\|科创50`（n=1，low） | 并入 `etf_linked\|broad\|科创50`（n=4，medium） |
| 011608 | 易方达上证科创50ETF联接 | `etf_linked\|unknown\|科创50`（n=2，medium） | 并入 `etf_linked\|broad\|科创50`（n=4，medium） |
| 011612 | 华夏科创50ETF联接 | `etf_linked\|unknown\|科创50`（n=2，medium） | 并入 `etf_linked\|broad\|科创50`（n=4，medium） |

- 移除组键：`etf_linked|unknown|科创50`、`ordinary_index|broad|上证50`、`ordinary_index|unknown|科创50`；无新增组键。
- 剩余 12 组（blocked 4 + low 8）全部保持原口径 fail-closed，未通过改数据/改阈值抬升等级。

## 4. 审计与就绪度复检（as_of 2026-12-28，DB 未变）

- 正式库未变（`db_state_after_w13.json`）：414,912,512 字节、SHA256 `1f181323d255332b900747633997bdf8e673f47800f133b109f86e2aa4c1bf2e`、`integrity_check=ok`、`foreign_key_violations=0`、表数 60；11 表内容指纹 `ac0815936cff953e6d86c0c7595a38ffc2874e9279dcd5402c45473968ece312`；`unchanged_vs_w12=true`；本轮只读、无新增备份。
- 数据覆盖审计（`audit_before_w13.*` vs `audit_after_w13.*`）：完全一致（`gaps` 仅 `portfolio_holdings_empty`；PR 双覆盖 140/149、SS 144/149 不变）。
- 3B-46 优先级（`before_w13_priorities/` vs `after_w13_priorities/`）：P1 仅 `peer:reliability_blocked_low` **15→12**（同类组 28→25：blocked 4 / low 8 / medium 11 / high 2，仍 P1）；P2=3（`data:quality_non_ok` 5、`fee:purchase_redeem_coverage` 9、`fee:sales_service_coverage` 5）；P3=1；item_count=5。
- 3B-47 就绪度（`before_w13_readiness/` vs `after_w13_readiness/`）：仍 `blocked` 4 项（`gates_open`、`validation_samples` 0/3、`data_completeness_p1` 1 项 `peer:reliability_blocked_low`、`data_quality_non_ok` 5 条）；通过项：`nav_freshness` 滞后 3 天（最新 2026-12-25）、`stability_samples` 3/3 stable、`peer_reliability` high **2/25**（原 2/28）；三门禁保持 `false / static_closed`。
- 未执行的政策选项（需用户单独授权与评估，本轮不做）：主动权益/LOF 复合基准按主权重归组；债券久期/信用/转债桶结构化数据与 schema；货币基金按 product_type 分组；单成员组等待研究池成员扩展；`000198` benchmark 补录（不影响分组）。

## 5. 测试与证据

| 范围 | 结果 | 证据 |
| --- | --- | --- |
| W13 专项 `tests/test_w13_peer_reliability_remediation.py`（5 项：ETF 简称变体/科创50 宽基别名与族归一/真实库 25 组与 fail-closed/政策限制不变/3B-46 计数 12 与 DB 只读不变） | **5 passed in 16.70s** | 本次执行 |
| 应用后相关回归（25 文件：W13、W2 tracking、3B-5.0/5.1/5.3/5.3.1/5.4/5.5.1/5.5 quality、3B-6.0.4/6.0.4.1、3B-6.1.0.3.2/6.1.1.1/6.1.1/6.1.2、3B-23/28/29/41/42/46/47、W12、隔离守卫） | **666 passed, 1 warning in 377.92s (0:06:17)** | `reports/evidence/w13_peer_reliability_2026-12-28/related_tests.log` |
| 语法编译 `python -m compileall -q app scripts dashboard tests` | 退出码 0 | 本次执行 |

- 本步为数据治理只读盘点与分类匹配修复，未跑约 24 分钟完整 pytest；正式收口前需补跑完整 pytest。

## 6. 文件清单

- 修改：`app/fund/research/classification.py`、`CHANGELOG.md`
- 新增：`tests/test_w13_peer_reliability_remediation.py`、`reports/w13_peer_reliability_remediation.md`
- 新增证据：`reports/evidence/w13_peer_reliability_2026-12-28/`（`peer_groups_before_w13.json`、`peer_groups_after_w13.json`、`peer_inputs_audit_2026-12-28.json`、`w13_fix_evidence_2026-12-28.json`、`audit_before_w13.*`、`audit_after_w13.*`、`before_w13_priorities/`、`after_w13_priorities/`、`before_w13_readiness/`、`after_w13_readiness/`、`db_state_after_w13.json`、`related_tests.log`）
- 正式库：未写入、未新增备份（DB SHA 与 W12 最终库完全一致）

## 7. 说明与后续

1. `peer:reliability_blocked_low` 从 15 组降至 12 组（同类组 28→25，high 仍 2 组），修复来源为两处有官方全称/跟踪指数证据的名称匹配缺口，不含阈值/数据调整。
2. 剩余 12 组分别受复合基准拒绝归组规则（2 blocked）、债券久期桶缺失（2 blocked）、货币基金基准口径（1 low）与单成员约束（7 low）限制；若需继续下降，必须由用户决策是否调整分类政策或扩展研究池，并单独评估影响。
3. 后续可做：在用户授权下评估分类政策变更；等待每日流水线累计多窗口验证样本（`validation_samples` 0/3）；正式收口前补跑完整 pytest。三门禁保持关闭、`research_only=True`、`is_formal_advice=False`，不宣称可正式投资。
