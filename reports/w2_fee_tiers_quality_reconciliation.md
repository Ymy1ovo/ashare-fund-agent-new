# W2 数据补证：F10 交易费率阶梯补全、质量记录复核与同类组证据审计

- 执行日期：2026-12-25（Asia/Shanghai）
- 基线提交：`cbf45f6`（W1：初始刷新与每日流水线；其上为 `f6b078f` 3B-47）
- 授权与边界：延续用户授权，在备份与历史值保护前提下做证据补录；不伪造数据、不填 0；不修改 `app/gates.py`（三门禁保持 `false` / `static_closed`）；不宣称已可正式投资；既有未跟踪目录 `reports/evidence/phase3B6_2_3_4_6_0/logs/_raw/` 未触碰。
- 结论：**交易费率双覆盖 69→125/149（活跃非终止份额 86/86 全覆盖），缺 24 个份额全部为终止份额且 F10 无阶梯表；质量记录非 ok 29→16（13 条已由费率补录解决的旧记录复核收敛，保留原明细并追加证据）；同类组 high 仍为 0/28，已收集 41 个指数类份额的 F10 跟踪标的证据但本轮未写库。**

## 1. 交易费率阶梯补录（W2-1）

### 1.1 解析修复（`f10_tier_backfill.py`）

- 3B-35 遗留：F10 页面中 C 类份额申购费率表常为 `--- | 0.00%`，货币基金为 `本基金不收取赎回费用。 | 0.00%` 或 `--- | 0.00%`；原解析器把 `---`/“不收取”当无法解析而跳过，导致 10 个活跃份额缺 purchase、7 个货币基金缺 purchase+redemption。
- 本次新增 `_is_explicit_zero_text`：仅当费率列解析为 `0.00%` 且文本为 `---/--/-/—` 或含“不收取/不收费/免收/不收赎回/不收申购”时，生成显式零费规则：
  - purchase：`lower_bound=0.0, upper_bound=None, rate=0.0`；
  - redemption：`holding_days_min=0, holding_days_max=None, rate=0.0`；
  - 每条保留 `zero_fee_evidence` 原文（例如 `F10费率页申购费率表显示「---」/「0.00%」`），并在 `detail` 中记录页面 URL / fetched_at / page_sha256 / 第三方 C 级免责声明。
- 固定费用行（“每笔1000元”）、后端申购/后端赎回表、特殊强制赎回条款（1%）仍跳过不硬填；未填任何无证据的 0。
- 测试：`tests/test_3b35_f10_tier_backfill.py` 新增 `test_parse_explicit_zero_fee_flat_rows`（覆盖 purchase `---`、redemption “不收取”、redemption `---`、特殊条款跳过与 manifest 校验），该文件 **5 passed**。

### 1.2 证据采集与回填

- 采集范围：`list_tier_gap_codes(..., include_terminated=True)` 共 80 个缺失份额（17 个非终止 + 63 个终止），逐份额抓取 F10 `jjfl` 页面（无重试网络错误；一次通过）。
- 证据：`reports/evidence/w2_fee_tiers_2026-12-25/f10_tier_evidence_all_2026-12-25.json`
  - 解析成功 56 个份额：248 条 items（purchase 93、redemption 155；其中 88 条为显式零费），`validation.valid=true`、`error_count=0`；
  - 24 个份额 F10 页面无申购/赎回阶梯表（`未解析到申购/赎回阶梯表`，全部为终止份额：000007/000022/000023/000026/000027/000050/000052/000060/000062/000091/000092/000093/020025/020027/020028/020029/020035/020036/240021/501003/501020/501033/501035/501055），不填 0；
  - skipped 31 条：固定费用 24、特殊条款/无法解析 7。
- dry-run 计划（`f10_tier_plan_dryrun_2026-12-25.json`）：`planned_insert=224`、`skip_existing=24`（10 个已有 redemption 的活跃份额对应 24 条 redemption 跳过）、`conflict=0`。
- 正式写入（`scripts/apply_tier_backfill.py --apply --backup-prefix fund_agent.backup_w2_fee_tiers`）：
  - 独立备份：`data/backups/fund_agent.backup_w2_fee_tiers_20261225_144338.db`，413,810,688 字节，SHA256 `10654dcbeee0dae7891c5cfca86e34c7407b72f4094c08e2da1df0aa3f6fe6fe`（与 W1 后正式库一致），`integrity_check=ok`；
  - 事务插入 224 条（purchase 93、redemption 131；其中零费 78 条），失败回滚；应用后 DB 414,052,352 字节、SHA256 `86e43b03235b3fbbd05c468d947423bc36576e48c3cf7eafdefdc0de6ce9759a`、`integrity_check=ok`；结果：`reports/evidence/w2_fee_tiers_2026-12-25/f10_tier_apply_result_2026-12-25.json`。
- 覆盖变化（`fund_fee_rules`）：
  | 口径 | 补录前 | 补录后 |
  | --- | --- | --- |
  | purchase 覆盖份额 / 行数 | 69 / 174 | **125 / 267** |
  | redemption 覆盖份额 / 行数 | 79 / 266 | **125 / 397** |
  | purchase+redemption 双覆盖份额 | 69/149 | **125/149** |
  | 非终止份额双覆盖 | 69/86 | **86/86** |
  | 缺失双覆盖份额（全部 terminated） | 80 | **24** |
  | management / custody / sales_service | 149 / 149 / 126 | 149 / 149 / 126（本轮未动） |
- 历史值保护：仅新增行，不改既有费率；`fund_nav_daily` 等其余表未变；新行全部 `evidence_level=C`、`source=fundf10.eastmoney.com`。

## 2. 旧质量记录复核收敛（W2-2）

- 新增 `scripts/reconcile_quality_records.py`（默认 dry-run；`--apply` 先独立备份并校验，再事务更新）与 `tests/test_w2_quality_reconciliation.py`（临时库测试通过）。
- 规则：仅当当前数据库已有直接证据时，才把对应旧质量记录更新为 `ok` 并在 `detail` 保留原文 + 追加复核时间/证据：
  - 12 条 `redemption_fee_missing`：对应份额均已有 redemption 费率规则（其中 000198 由本轮零费回填补齐）；
  - 1 条全局 `redemption_fee_tier_missing`：库内已有 125 个份额、664 条 purchase/redemption 阶梯规则。
  - 未改变 `fund_fee_rules`/净值数据；未改写其余无证据记录。
- dry-run / 正式写入证据：`reports/evidence/w2_quality_reconciliation_2026-12-25/quality_plan_dryrun_2026-12-25.json`、`quality_apply_result_2026-12-25.json`：
  - 备份：`data/backups/fund_agent.backup_w2_quality_20261225_144630.db`，414,052,352 字节，SHA256 `86e43b03235b3fbbd05c468d947423bc36576e48c3cf7eafdefdc0de6ce9759a`，`integrity_check=ok`；
  - 更新 13 条，`non_ok` **29→16**；最终库 414,052,352 字节，SHA256 `3770f007b5748262714a62fe09b04e867e1c128f06cae33611943efcbc9e4d00`，`integrity_check=ok`；
  - 最终内容指纹 `db_fingerprint().sha256 = b1c66e073511f66065c80cec54f6c30dde5401ef2488f9c26079a0ceb2bb6de0`。
- 剩余 16 条非 ok（均保持原状）：
  - 11 条 `manager_tenure_unknown`（info，经理任职起止日期未补）；
  - 1 条 `liquidated_fund_list_missing`（warning，清盘名录）；
  - 1 条 `alipay_purchasable_unknown`（info，支付宝可购买状态）；
  - 3 条 `nav_gap_over_15d`（warning，真实历史缺口：050002 2003-08-26→09-26 31 天；000001 2002-02-08→02-25 17 天；000037 2013-06-20→2020-04-22）。
- 连带基线更新：W1 刷新后旧内容指纹测试 4 个（`test_3b6_1_*`）与旧 `fund_nav_daily=245656` 行数基线 10 个测试文件（两处重叠）更新为当前真实指纹 `b1c66e07...` 与真实行数 `312935`；备份文件复算仍为旧值。

## 3. 同类组可靠性证据审计（W2-3，只读未写库）

- 现状：28 个同类组，blocked=7 / low=9 / medium=12 / high=0；高可靠性条件为 `benchmark_confidence=high`、成员数 ≥5、`grouping_source` 属于 benchmark/tracking_index/product_type。
- 只读采集 F10 `jbgk` 页“跟踪标的”字段（证据：`reports/evidence/w2_peer_tracking_index_2026-12-25/tracking_index_evidence_2026-12-25.json`）：
  - 研究池指数类（ordinary_index / etf_linked / lof index）41 个份额的 `tracking_index` 当前均为 NULL；F10 页面 41/41 均返回跟踪标的，其中 37 个可识别为 high 置信度指数族，4 个科创50（011608/011610/011612/013810，文本“上证科创板50成份指数”）因既有别名表未收录而识别为 unknown；
  - 两个成员数=5 的组 `etf_linked|broad|沪深300`（000051/000613/000961/002987/110020）与 `ordinary_index|broad|中证500`（000478/000962/001050/001351/001556）目前均 medium，唯一原因为无 tracking_index、使用含权重复合基准导致 benchmark_confidence=medium；若按 F10 证据系统性回填 tracking_index，预计可形成至少 2 个 high 组。
- 本轮**未写入** `fund_master.tracking_index`：该字段影响分类/同类组与多个历史结论，属单独数据治理决策；且历史测试 `test_3b6_0_1_benchmark_audit.py` 明确断言 `live.has_tracking_index == 0`。证据已备，待用户确认是否授权“系统性回填全部指数类 tracking_index（含 4 个科创50别名处理）”后再实施。

## 4. 本轮未完成/仍待补证

- **持有期结构化规则**：`fund_holding_period_rules` 表不存在，优先级审计口径的 12 个名称提示份额（本次按名称含持有期/滚动持有/最短持有/定开扫描为 19 个份额）仍无结构化天数；禁止从名称推断，需官方合同/招募书逐条证据 + 迁移建表。
- **销售服务费**：缺失 23 个份额（19 个终止 + 4 个活跃 000001/000021/000005/001883，F10 运作费用页显示 `---`）；未以 `---` 直接填 0，需官方合同确认无销售服务费后再补。
- **经理任职/清盘名录/支付宝状态**：剩余 13 条 missing；需要新数据源/证据，未改写。
- **交易日历 2027**：akshare 日历源最大日期仍为 2026-12-31；需在年底前按官方 2027 休市安排补充日历（本轮未改表，避免未经正式回源直接写入）。
- **完整 pytest**：本步为数据治理维护，未跑约 24 分钟完整 pytest；已跑专项与相关回归（见第 5 节）。正式收口前需补跑。

## 5. 测试与证据

| 范围 | 结果 | 证据 |
| --- | --- | --- |
| F10 阶梯专项（`tests/test_3b35_f10_tier_backfill.py`） | **5 passed in 14.70s** | 本次记录 / `reports/evidence/w2_data_evidence_2026-12-25/related_tests.log` |
| 质量复核专项（`tests/test_w2_quality_reconciliation.py`） | **1 passed in 13.76s** | 同上 |
| 相关回归（20 个测试文件：3B-23/3B-27/3B-29/3B-35/3B-46/3B-47、指纹/行数基线、3B-6.0.1 等） | **596 passed, 1 warning in 172.47s (0:02:52)** | `reports/evidence/w2_data_evidence_2026-12-25/related_tests.log` |
| 语法编译 `python -m compileall -q app scripts dashboard tests` | 退出码 0 | 本次执行 |
| 费率证据/计划/应用 | 80 份额请求、56 解析、248 items、224 插入、24 跳过、0 冲突 | `reports/evidence/w2_fee_tiers_2026-12-25/` |
| 质量复核干跑/应用 | 29→16，更新 13，备份/完整性 ok | `reports/evidence/w2_quality_reconciliation_2026-12-25/` |
| 刷新后审计 | priorities 与 readiness 输出 | `reports/evidence/w2_data_evidence_2026-12-25/priorities_after_w2.*`、`readiness_after_w2.*`、`fee_coverage_after.json`、`quality_records_after.json`、`db_state_final.json` |
| 同类组跟踪标的证据 | 41 份额、41 成功、37 识别、4 科创50 未识别 | `reports/evidence/w2_peer_tracking_index_2026-12-25/tracking_index_evidence_2026-12-25.json` |

## 6. 就绪度复检（as_of 2026-12-25）

- `status=blocked`，阻塞项仍为 5 个；`nav_freshness`（滞后 1 天）与 `stability_samples`（3/3 stable）通过。
- 数据完整性优先级（P1=3 / P2=3 / P3=1）：
  - `fee:purchase_redeem_coverage` P1 计数 **80→24**（剩余全部为终止份额），因此该项仍未清零；
  - `audit:holding_period_structured_data` P1 未变；
  - `peer:reliability_blocked_low` P1 未变（blocked 7/low 9/medium 12/high 0）；
  - `data:quality_non_ok` P2 计数 **29→16**；
  - `fee:sales_service_coverage` P2 23 未变；
  - `peer:no_high_reliability_group` P2 未变；
  - `audit:portfolio_holdings_empty` P3 未变。
- 结论：本轮实质改善费率覆盖与质量记录真实性，但正式投资就绪仍为 `blocked`；不宣称可正式投资。

## 7. 文件清单

- 修改：`app/fund_research_workbench/f10_tier_backfill.py`（显式零费平档解析与证据字段）
- 修改：`tests/test_3b35_f10_tier_backfill.py`（新增零费解析测试）；新增 `scripts/reconcile_quality_records.py`、`tests/test_w2_quality_reconciliation.py`
- 修改（基线同步）：`tests/test_3b6_1_0_3_2_snapshot.py`、`tests/test_3b6_1_1_1_raw_csv_scan.py`、`tests/test_3b6_1_1_bond_yield.py`、`tests/test_3b6_1_2_benchmark_audit.py`（内容指纹 → `b1c66e07...`）；`tests/test_3b6_1_1_1_raw_csv_scan.py`、`tests/test_3b6_1_1_bond_yield.py`、`tests/test_3b6_2_1_benchmark_taxonomy.py`、`tests/test_3b6_2_3_0_3_h30184_repair.py`、`tests/test_3b6_2_3_0_4_placeholder.py`、`tests/test_3b6_2_3_1_0_1_fix.py`、`tests/test_3b6_2_3_1_0_2_evidence_fix.py`、`tests/test_3b6_2_3_1_0_3_1_proxy_start.py`、`tests/test_3b6_2_3_1_0_3_consistency.py`、`tests/test_3b6_2_3_1_0_total_return.py`（NAV 行数 245656→312935）
- 新增证据：`reports/evidence/w2_fee_tiers_2026-12-25/`、`reports/evidence/w2_quality_reconciliation_2026-12-25/`、`reports/evidence/w2_peer_tracking_index_2026-12-25/`、`reports/evidence/w2_data_evidence_2026-12-25/`
- 正式库（gitignore）：`data/fund_agent.db` 经两次备份后事务更新（`fund_fee_rules` +224 行、`fund_data_quality` 13 行复核为 ok）；备份位于 `data/backups/fund_agent.backup_w2_*.db`
- 新增报告：`reports/w2_fee_tiers_quality_reconciliation.md`；修改：`CHANGELOG.md`

## 8. 下一步

1. 待你确认后实施指数类 `tracking_index` 系统性回填（含 4 个科创50别名），再复检同类组 high 数量；不通过改数据抬等级。
2. 持有期结构化规则（12 个提示份额）与销售服务费 4 个活跃 `---` 份额：按官方合同/公告证据逐条补录并建表/加证据字段。
3. 经理任职、清盘名录、支付宝状态：寻找可追溯数据源或保留缺口；3 条历史 NAV 缺口保持 warning。
4. 年底前同步 2027 年交易日历；每日 23:00 流水线继续积累净值与验证窗口。
