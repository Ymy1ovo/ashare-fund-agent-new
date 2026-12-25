# W3 同类组补证：按 F10 证据系统性回填 tracking_index 并复检高可靠性同类组

- 执行日期：2026-12-25（Asia/Shanghai）
- 基线提交：`1656c98`（W2：F10 费率阶梯补全与质量记录复核）
- 用户授权：用户 2026-12-25 回复“授权，你继续做吧”，明确授权系统性回填 `tracking_index` 并继续 W3 数据证据工作。
- 边界：独立备份后事务写入；仅填当前为空的 `fund_master.tracking_index`，不覆盖已有不同值（冲突 fail-closed）；只使用 F10 `jbgk` 页面已留档的“跟踪标的”证据（第三方 C 级，含 URL/fetched_at/page_sha256）；不伪造数据、不填 0；未改 `app/gates.py`；不宣称可正式投资。

## 1. 本次变更

### 1.1 科创50 官方全称别名

- F10 `jbgk` 对 4 只科创板指数基金返回跟踪标的“上证科创板50成份指数”，而现有 `BENCHMARK_ALIASES` 未收录该全称，`normalize_benchmark` 返回 unknown。
- 在 `app/fund/research/classification.py` 增加同义写法别名：
  - `上证科创板50成份指数` → `科创50`
  - `上证科创板50成份指数收益率` → `科创50`
  - `科创50指数` → `科创50`
- 不改变其他指数族判定规则；`normalize_benchmark` 对该文本返回 `family=科创50, confidence=high`。

### 1.2 回填脚本与测试

- 新增 `scripts/backfill_tracking_index.py`（默认 dry-run；`--apply` 先备份并校验 SHA/integrity，再单事务更新；只更新空值；同基金多份额值不一致/未知指数族/已有不同值均拒绝；幂等跳过）。
- 新增 `tests/test_w2_tracking_index_backfill.py`（2 项：科创50 别名 high 识别、dry-run/备份写入/幂等/冲突/未知族拒绝），临时库运行 **2 passed in 13.93s**。

## 2. 证据与回填结果

- 证据来源：`reports/evidence/w2_peer_tracking_index_2026-12-25/tracking_index_evidence_2026-12-25.json`（41 个指数类份额、41 个 F10 页面成功、41 条“跟踪标的”原文、URL/page_sha256/fetched_at；对应 38 个唯一基金）。
- dry-run（`reports/evidence/w3_tracking_index_2026-12-25/tracking_index_plan_dryrun_2026-12-25.json`）：
  - `planned_update=38`、`skip_existing=0`、`conflict=0`、`errors=[]`、`unknown_family_count=0`。
- 正式写入（`--apply --backup-prefix fund_agent.backup_w3_tracking_index`；结果 `tracking_index_apply_result_2026-12-25.json`）：
  - 独立备份：`data/backups/fund_agent.backup_w3_tracking_index_20261225_150211.db`，SHA256 `3770f007b5748262714a62fe09b04e867e1c128f06cae33611943efcbc9e4d00`（与 W2 后正式库一致），`integrity_check=ok`；
  - 事务更新 38 个基金的 `fund_master.tracking_index`（覆盖 41 个份额）；
  - 应用后 DB：414,060,544 字节，SHA256 `23b77fbdfb336aa0d7189b9d3462f291e465fd01b9345015f7ba6787bd15a221`，`integrity_check=ok`；幂等复跑 `skip_existing=38`、`planned_update=0`、`conflict=0`；
  - 最终内容指纹 `db_fingerprint().sha256 = 8fe04aa80e9739ca9bdb822976dc7f5bff9444663f495aa65ad0d958d6bc731e`。
- `tracking_index` 非空基金：0 → **38**；值分布：沪深300指数 9、中证500指数 8、上证50指数 6、中证A500指数 6、创业板指数(价格) 4、上证科创板50成份指数 4、中证全指半导体产品与设备指数 2、中证白酒指数 2（按份额计 41 个）。

## 3. 同类组可靠性变化（只读复检）

| 口径 | W2 前 | W3 后 |
| --- | --- | --- |
| 同类组总数 | 28 | 28 |
| high 可靠性组 | 0 | **2** |
| medium | 12 | 11 |
| low | 9 | 11 |
| blocked | 7 | 4 |
| 有 `tracking_index` 的组 | 0 | 全部指数类按 tracking_index 分组（high 组均为 `grouping_source=tracking_index, benchmark_confidence=high`） |

- 新达 high 的 2 个组（均满足成员数 ≥5、置信度 high、来源 tracking_index）：
  1. `etf_linked|broad|沪深300`：成员 000051 / 000613 / 000961 / 002987 / 110020（5 只）；
  2. `ordinary_index|broad|中证500`：成员 000478 / 000962 / 001050 / 001351 / 001556（5 只）。
- 仍 blocked 的 4 组：`active_equity|unknown`（4 只）、`bond_mixed|unknown`（2 只）、`bond_pure|unknown`（12 只）、`lof|active|unknown`（3 只）——原因为基准/指数族 unknown 或分组来源未知，不通过改数据强行归组。
- 4 只科创50 份额已正确识别为 `科创50` 族（family 置信度 high），但组内成员不足 5 只，未达 high；具体分布见 `reports/evidence/w3_tracking_index_2026-12-25/peer_groups_after_w3.json`。

## 4. 就绪度与优先级复检（as_of 2026-12-25）

- `audit_formal_readiness.py`：**阻塞项 5 → 4**；`peer_reliability` 由未通过变为 **通过（high 可靠性同类组 2/28）**。
  - 通过：`nav_freshness`（滞后 1 天）、`stability_samples`（3/3 stable）、`peer_reliability`（2/28 high）；
  - 未通过：`gates_open`（静态关闭）、`validation_samples`（0/3，等待后续净值积累）、`data_completeness_p1`（P1 3 项）、`data_quality_non_ok`（16 条）。
- `audit_completeness_priorities.py`：P1=3 / P2=2 / P3=1：
  - P1：`fee:purchase_redeem_coverage` 24（均为终止份额）、`audit:holding_period_structured_data`、`peer:reliability_blocked_low` 15（blocked 4 / low 11）；
  - P2：`data:quality_non_ok` 16、`fee:sales_service_coverage` 23；原 `peer:no_high_reliability_group` 已消失；
  - P3：`audit:portfolio_holdings_empty`。
- 结论：同类组高可靠性检查首次通过，但正式投资就绪仍为 `blocked`；不宣称可正式投资。

## 5. 测试与证据

| 范围 | 结果 | 证据 |
| --- | --- | --- |
| 跟踪标的回填专项（`tests/test_w2_tracking_index_backfill.py`） | **2 passed in 13.93s** | 本次执行 |
| 相关回归（22 个测试文件：tracking 回填、质量复核、3B-35、3B-23/27/29/41/46/47、3B-6.0.1、指纹/行数基线等） | **601 passed, 1 warning in 188.65s (0:03:08)** | `reports/evidence/w3_tracking_index_2026-12-25/related_tests.log` |
| 语法编译 `python -m compileall -q app scripts dashboard tests` | 退出码 0 | 本次执行 |
| 回填 dry-run / 应用 | 38 更新、0 冲突、0 错误；备份/完整性 ok；幂等 skip 38 | `reports/evidence/w3_tracking_index_2026-12-25/` |
| 审计输出 | 优先级与就绪度 JSON/Markdown、类别组摘要、DB 状态 | 同目录 `priorities_after_w3.*`、`readiness_after_w3.*`、`peer_groups_after_w3.json`、`db_state_final.json` |

- 历史基线同步：4 个内容指纹测试更新为 `8fe04aa8...`；`tests/test_3b6_0_1_benchmark_audit.py` 的 live `has_tracking_index` 断言由“恒为 0”改为与库内当前非空基金数实时一致（并断言 >0）；`fund_nav_daily=312935` 口径已在前一轮同步。
- 本步为数据治理维护，未跑约 24 分钟完整 pytest；正式收口前需补跑。

## 6. 文件清单

- 修改：`app/fund/research/classification.py`（科创50 全称别名）
- 新增：`scripts/backfill_tracking_index.py`、`tests/test_w2_tracking_index_backfill.py`
- 修改：`tests/test_3b6_0_1_benchmark_audit.py`（live tracking_index 数据驱动断言）、4 个指纹基线测试（`test_3b6_1_0_3_2_snapshot.py`、`test_3b6_1_1_1_raw_csv_scan.py`、`test_3b6_1_1_bond_yield.py`、`test_3b6_1_2_benchmark_audit.py`）
- 正式库（gitignore）：`data/fund_agent.db` 经备份后事务更新 38 个基金 `tracking_index`；备份 `data/backups/fund_agent.backup_w3_tracking_index_20261225_150211.db`
- 新增证据：`reports/evidence/w3_tracking_index_2026-12-25/`；报告：`reports/w3_tracking_index_backfill.md`；修改：`CHANGELOG.md`

## 7. 仍待继续（按优先级）

1. 持有期结构化规则（12 个特征份额，需官方合同/招募书证据 + 迁移建表）；销售服务费 4 个活跃 `---` 份额待官方合同确认。
2. 数据质量 16 条中 11 条经理任职未知可评估 F10 经理变动页回填；清盘名录/支付宝状态/3 条历史 NAV 缺口保留；24 个终止份额费率缺口需官方公告证据。
3. 同类组 blocked/low 15 组：unknown 基准与单成员组无法在不新增成员/不修改分类规则的前提下强行提升；保持 fail-closed。
4. 2027 交易日历与验证样本时间积累；每晚 23:00 流水线继续自动刷新与归档。
