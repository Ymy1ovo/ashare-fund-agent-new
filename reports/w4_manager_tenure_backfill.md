# W4 数据补证：按 F10 经理变动页补录任职区间并收敛 11 条经理任职质量记录

- 执行日期：2026-12-25（Asia/Shanghai）
- 基线提交：`9767182`（W3：tracking_index 回填与同类组 high 2 组）
- 用户授权：用户 2026-12-25 回复“你先做能做的吧”，延续已授权的证据补录与 W3 后续数据治理。
- 边界：独立备份后事务写入；仅补齐 `fund_manager_history` 缺失的经理任职区间，不覆盖已有 A-/既有来源记录（自然键冲突跳过）；只使用 F10 `jjjl` 经理变动一览页证据（第三方 C 级，含 URL/fetched_at/page_sha256）；不伪造数据、不填 0；未改 `app/gates.py`；不宣称可正式投资。

## 1. 背景与证据

- W2 后剩余 16 条质量非 ok 记录中，有 11 条为 `manager_tenure_unknown`（信息级）：原始备注为“接口只给现任经理，任职起止日期无数据源，按 NULL 保存”。它们对应 11 个份额代码，但实际只涉及 **8 个唯一基金**（161725/012414、007300/007301、000015/000016 各为同一基金的不同份额）。
- 此前 3B-4.4 已通过基金管理人公告补录部分 A- 级经理任职记录（21 行），但 3 条接入时的质量记录从未复核，且部分基金（如 161005、000478）仍无任职起始日。
- 新增模块 `app/fund_research_workbench/f10_manager_backfill.py` 与 CLI `scripts/backfill_manager_tenure.py`：
  - 解析 F10 经理变动表（起始期/截止期/基金经理/任职期间/任职回报）；
  - 同一经理在连续区间内合并为一段任职（起始取最早区间，截止取最新区间；“至今”→`end_date=None`），避免把团队增聘/退出的区间边界误当成个人任职起始；
  - `--collect --from-quality` 从质量记录自动推导 8 个唯一基金代码；采集结果保存于 `reports/evidence/w4_manager_tenure_2026-12-25/manager_tenure_evidence_2026-12-25.json`；
  - 采集结果：**8 个基金、23 条合并任职区间、errors=0、skipped=0、validation valid**。
- 专项 `tests/test_w2_manager_tenure.py` 覆盖连续区间合并、自然键跳过已有 A- 记录、备份写入、幂等、非法日期拒绝；与更新后的质量复核测试 `tests/test_w2_quality_reconciliation.py` 合计 **3 passed in 26.98s**。

## 2. 正式库写入（先备份后事务）

1. **经理任职回填**（`scripts/backfill_manager_tenure.py --manifest ... --apply`）：
   - dry-run：`planned_insert=14`、`skip_existing=9`（已有 A- 公告记录与 xueqiu 空日期记录按自然键跳过，保留原记录）、`conflict=0`；
   - 独立备份：`data/backups/fund_agent.backup_w4_manager_tenure_20261225_171532.db`，SHA256 `23b77fbdfb336aa0d7189b9d3462f291e465fd01b9345015f7ba6787bd15a221`（与 W3 后正式库一致），`integrity_check=ok`；
   - 事务插入 **14 条**（`source=fundf10.eastmoney.com/jjjl`、`evidence_level=C`、`change_type=tenure_history`、detail 保留页面 URL/fetched_at/page_sha256/合并期间/免责声明）；
   - 应用后：`fund_manager_history` 21→35 行，DB 414,072,832 字节、SHA256 `76c0484377d1f47dba212f532c931ec3672d9c7cdc3193e89c35b3dda7a49ea3`、`integrity_check=ok`；幂等复跑 `skip_existing=23`、`planned_insert=0`。
2. **质量记录复核**（`scripts/reconcile_quality_records.py` 扩展 `manager_tenure_unknown` 分支，仅当对应基金已有带 `start_date` 的现任/历史经理记录时收敛）：
   - dry-run：`planned_resolve=11`、`remaining_non_ok=5`；
   - 独立备份：`data/backups/fund_agent.backup_w4_quality_20261225_171615.db`，SHA256 `76c0484377d1f47dba212f532c931ec3672d9c7cdc3193e89c35b3dda7a49ea3`，`integrity_check=ok`；
   - 事务更新 **11 条** `manager_tenure_unknown` → `ok`（保留原明细并追加复核时间、带日期记录数/来源/证据等级）；非 ok **16→5**；
   - 最终库：414,076,928 字节、SHA256 `1678f86abbfe238e5ffe2713a29589251dcc679026f28df2de9fe92182116f9b`、`integrity_check=ok`；内容指纹 `db_fingerprint().sha256 = 32ca693f6d402bd6e097086135d1743a282258a3bd3fd6c750744a04b79418e1`。

- 质量记录最终分布：`ok=29 / missing=2 / warning=3`（非 ok=5）：
  - 1 条 `liquidated_fund_list_missing`（warning，清盘名录）；
  - 1 条 `alipay_purchasable_unknown`（info，支付宝可购买状态）；
  - 3 条 `nav_gap_over_15d`（warning，真实历史缺口 050002 / 000001 / 000037，保持原状）。
- 数据只增不删：本轮仅 `fund_manager_history` 新增 14 行与 `fund_data_quality` 11 行复核更新；`fund_master`/`fund_nav_daily`/`fund_fee_rules` 等其余业务表未改；已有 A- 公告记录保留。

## 3. 就绪度与优先级复检（as_of 2026-12-25）

- `audit_formal_readiness.py`：仍 `status=blocked`、阻塞 **4 项**（与 W3 一致，quality 数量减少但未清零）：
  - 通过：`nav_freshness`（滞后 1 天）、`stability_samples`（3/3 stable）、`peer_reliability`（2/28 high）；
  - 未通过：`gates_open`（静态关闭）、`validation_samples`（0/3，等待后续净值积累）、`data_completeness_p1`（3 项）、`data_quality_non_ok`（**5 条**，W2/W3 为 16 条）。
- `audit_completeness_priorities.py`：P1=3 / P2=2 / P3=1：
  - P1：`fee:purchase_redeem_coverage` 24（均为终止份额）、`audit:holding_period_structured_data`、`peer:reliability_blocked_low` 15（blocked 4 / low 11）；
  - P2：`data:quality_non_ok` **16→5**、`fee:sales_service_coverage` 23；
  - P3：`audit:portfolio_holdings_empty`。
- 结论：数据质量缺口显著收敛，但正式投资就绪仍为 `blocked`；不宣称可正式投资。

## 4. 测试与证据

| 范围 | 结果 | 证据 |
| --- | --- | --- |
| 经理任职解析/回填 + 质量复核专项（`tests/test_w2_manager_tenure.py`、`tests/test_w2_quality_reconciliation.py`） | **3 passed in 26.98s** | 本次执行 |
| 相关回归（23 个测试文件：经理、质量、tracking、3B-23/27/29/35/41/46/47、3B-6.0.1、指纹/行数基线等） | **603 passed, 1 warning in 214.61s (0:03:34)** | `reports/evidence/w4_manager_tenure_2026-12-25/related_tests.log` |
| 语法编译 `python -m compileall -q app scripts dashboard tests` | 退出码 0 | 本次执行 |
| 经理证据/计划/应用、质量复核计划/应用 | 8 基金、23 区间、14 插入、11 条质量收敛 | `reports/evidence/w4_manager_tenure_2026-12-25/` |
| 复检输出 | priorities/readiness、db_state_final | 同目录 `priorities_after_w4.*`、`readiness_after_w4.*`、`db_state_final.json` |

- 历史基线同步：4 个内容指纹测试更新为 `32ca693f...`；`fund_nav_daily=312935`、`has_tracking_index` 动态断言沿用 W2/W3 口径。
- 本步为数据治理维护，未跑约 24 分钟完整 pytest；正式收口前需补跑。

## 5. 文件清单

- 新增：`app/fund_research_workbench/f10_manager_backfill.py`、`scripts/backfill_manager_tenure.py`、`tests/test_w2_manager_tenure.py`
- 修改：`scripts/reconcile_quality_records.py`（新增 `manager_tenure_unknown` 复核分支）、`tests/test_w2_quality_reconciliation.py`（临时库经理任职用例）
- 修改（基线同步）：4 个指纹测试（`test_3b6_1_0_3_2_snapshot.py`、`test_3b6_1_1_1_raw_csv_scan.py`、`test_3b6_1_1_bond_yield.py`、`test_3b6_1_2_benchmark_audit.py`）
- 正式库（gitignore）：`data/fund_agent.db` 两个独立备份后事务更新；备份 `data/backups/fund_agent.backup_w4_manager_tenure_20261225_171532.db`、`data/backups/fund_agent.backup_w4_quality_20261225_171615.db`
- 新增证据：`reports/evidence/w4_manager_tenure_2026-12-25/`；报告 `reports/w4_manager_tenure_backfill.md`；修改 `CHANGELOG.md`

## 6. 剩余缺口与下一步

1. **P1 持有期结构化规则**（12 个特征份额，需官方合同/招募书 + 迁移建表）；销售服务费 4 个活跃 `---` 份额需官方合同；24 个终止份额费率缺口需官方公告或保留。
2. **剩余 5 条质量记录**：清盘名录、支付宝状态、3 条历史 NAV 缺口，均为真实不可由当前源补齐的缺口，保持显式记录；不通过改状态清零。
3. **验证样本**：需等后续真实净值累计 ≥20 条（预计 2026-01 下旬），不能补造；今晚 23:00 流水线继续自动运行。
4. **2027 交易日历**：年底前按官方休市安排补充；三门禁保持关闭，待全部就绪后人工评审。
