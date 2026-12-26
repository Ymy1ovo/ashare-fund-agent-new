# W9 证据升级：持有期结构化规则 12 份额回源至 CSRC 官方招募说明书（全部 A 级）

- 执行日期：2026-12-26（Asia/Shanghai）
- 基线提交：`a1b18ae`（W8：4 个活跃份额销售服务费官方 PDF 补录）
- 用户要求：“继续下一步吧”，延续已授权的证据补全与数据治理；本轮优先落实 W7 报告首项后续——将持有期 C 级检索摘要证据回源升级为官方原文，并同步把 W7 中 A-（第三方转录）证据统一升级为 CSRC 监管披露平台官方 PDF。
- 边界：独立备份、校验 SHA256/integrity/foreign_key_check 后事务更新；仅升级证据字段，不改结构规则；不伪造数据、不删除 W7 历史证据（完整保存在 `detail.previous_evidence`）；未改 `app/gates.py`（三门禁保持 `false / static_closed`）；不宣称可正式投资；不触碰既有未跟踪 `reports/evidence/phase3B6_2_3_4_6_0/logs/_raw/`。

## 1. 官方证据来源（CSRC 资本市场统一信息披露平台）

- 通过中国证监会资本市场统一信息披露平台 `eid.csrc.gov.cn` 公开接口定位基金并下载最新官方招募说明书 PDF：
  - 基金定位：`POST /fund/disclose/validate_fund.do`（`cFundCode=基金代码`）→ `fund_detail_search.do?cFundCode=<fundId>` 解析招募说明书更新链接；
  - 文件下载：`GET /fund/disclose/instance_show_pdf_id.do?instanceid=<instanceid>`（`application/pdf`）；
  - 官方原文直接下载而非第三方转录，PDF 保存 SHA256、字节数、页数；提取全文带 `=== PAGE n ===` 标记保存于 `reports/evidence/w9_holding_period_eid_2026-12-26/texts/`，条款摘录逐页校验存在性。证据等级定为 **A**（官方法定披露平台原始 PDF）。
- 证据清单：`reports/evidence/w9_holding_period_eid_2026-12-26/holding_period_eid_evidence_2026-12-26.json`（6 基金/12 份额）。

| 基金主代码 | 份额 | 官方招募说明书（EID instance） | 日期 / 页数 / 字节 / PDF SHA256 | 结构规则（保持不变） | 关键条款页与要点 |
| --- | --- | --- | --- | --- | --- |
| 000053 | 000053 | 鹏华永诚一年定期开放债券型证券投资基金更新的招募说明书（instance **1574448**） | 2026-09-04 / 90 页 / 801,188 B / `8b5e661a…` | `regular_open`；`none/0`；封闭期 12 个月 + 开放期 5~20 个工作日 | p7 释义 33/34：封闭期为每一开放期结束之日次日（含）起一年，封闭期内不办理申赎且不上市；开放期不少于 5 个、不超过 20 个工作日；p23 第八部分同义重述 |
| 010006 | 010006、010007 | 南方誉鼎一年持有期混合型证券投资基金招募说明书（2025年10月更新，instance **1364659**） | 2025-10-10 / 124 页 / 630,071 B / `46cc8760…` | `holding_period`；`lock/365`；年度对日前一日 | p8 释义 37-39：每份份额锁定期从合同生效日/申购申请日起至次年年度对日的前一日；锁定期届满后的下一个工作日起赎回 |
| 010046 | 010046、010047 | 博时金福安一年持有期混合型发起式基金中基金（FOF）更新招募说明书（instance **978020**） | 2023-09-28 / 141 页 / 1,119,040 B / `f04e4ea3…` | `holding_period`；`lock/365`；年度对应日 | p9 释义 37-39：每份份额最短持有期一年，到期日为起始日一年后的年度对应日（无对应日/非工作日顺延）；到期日之前（不含当日）不能赎回，期满后（含当日）可赎回 |
| 010074 | 010074、010075 | 南方誉隆一年持有期混合型证券投资基金招募说明书（更新，instance **836908**） | 2023-01-17 / 168 页 / 777,143 B / `80983959…` | `holding_period`；`lock/365`；年度对日前一日 | p8 释义 38-40：锁定期从合同生效日/申购申请日起至次年年度对日前一日；锁定期届满后的下一个工作日起可赎回（截止日 2022-12-19） |
| 010078 | 010078、010079 | 博时恒荣一年持有期混合型证券投资基金更新招募说明书（instance **797017**） | 2022-09-30 / 150 页 / 1,246,685 B / `e25c575b…` | `holding_period`；`lock/365`；年度对应日 | p9 释义 41-43：每份份额最短持有期一年，到期日之前（不含当日）不能赎回，期满后（含到期日当日）可赎回；p10 顺延条款延续 |
| 010096 | 010096、010097、010098 | 博远鑫享三个月持有期债券型证券投资基金招募说明书（更新）2024年第1号（instance **1045333**） | 2024-03-19 / 132 页 / 1,218,586 B / `bb237450…` | `holding_period`；`lock/90`（3 个自然月近似） | p9 释义 34：每份份额最短持有期三个月，至起始日次 3 个月的月度对日前一日止；p33：到期日下一个工作日起可提出赎回申请 |

- 与 W7 清单对照：6 份官方招募说明书的日期与 W7 公告日期完全一致（2026-09-04 / 2025-10-10 / 2023-09-28 / 2023-01-17 / 2022-09-30 / 2024-03-19），条款与 W7 已登记规则一致，无规则口径变更。
- 近似/限制继续保留于每条 detail：一年=365 自然日（闰年/非工作日顺延误差约 1~2 日）、三个月=90 自然日（实际 89~92 天误差约 ±2 日）、000053 为基金层面定期开放且当前引擎无 `regular_open` 模式（`none/0` 仅用于审计与显式披露，不当作无流动性约束）。

## 2. 升级实现与 fail-closed 约束

- 新增 `app/fund/holding_period_upgrade.py` 与 CLI `scripts/upgrade_holding_period_evidence.py`（默认干跑；`--apply` 写库）：
  - 清单校验：研究标识、6 位基金/份额代码、结构规则一致性、`source` 限定 `csrc.eid.official_pdf`、`evidence_level` 限定 `A`、EID URL 与 `eid_instance_id`/`announcement_id` 一致、文档 PDF 元数据/文本 SHA256/逐页 `quote_flat` 存在性；
  - 计划（只读）：按份额解析 `share_class_id` 并校验主基金代码；必须已有 `fund_holding_period_rules` 行；要求结构字段（mode/days/rule_kind/basis/closed/open window/effective dates）与清单完全一致，否则 `structural_rule_mismatch` conflict；仅允许旧来源为 W7 已知来源（`eastmoney.announcement.official_text` / `internet_search.summary`）升级，未知来源 conflict；已是目标来源且证据完全一致则 skip，若不一致则 `conflicting_target_evidence_exists` conflict；
  - 写入：`--apply` 先独立备份并校验备份 SHA=原库 SHA、备份与写前库 `integrity_check=ok`、`PRAGMA foreign_key_check` 空；`BEGIN IMMEDIATE` 内按计划快照二次校验（结构字段与旧证据字段未变、尚未被升级），仅 `UPDATE` 证据字段（source/source_name/source_url/announcement_id/evidence_level/clause_quote/evidence_sha256/detail/ingested_at），异常回滚；
  - 历史保护：新 `detail.previous_evidence` 保存旧 `evidence_level/source/source_name/source_url/announcement_id/clause_quote/evidence_sha256/detail`（W7 证据可追溯）；重复执行幂等跳过（比较 detail 时忽略 `previous_evidence`）。
- 新增 `tests/test_w9_holding_period_upgrade.py`（5 项）：真实清单/6 份官方文档/条款校验、篡改与非法字段拒绝、干跑零写入+备份校验+升级 12 行+历史保留+幂等、结构不一致/规则缺失/未知来源冲突 fail-closed、升级后审计覆盖与 adapter 读取不变。

## 3. 正式库写入结果（先备份、后事务）

1. **dry-run**（`upgrade_plan_dryrun_2026-12-26.json`）：`status=ok`、`valid=true`、`planned_upgrade=12`、`skip_existing=0`、`conflict=0`。
2. **独立备份**：`data/backups/fund_agent.backup_w9_holding_period_upgrade_20261226_161430.db`，SHA256 `8f2d80ce03197ff76b6256fd146fadd034e543fc8c652e97cdea47472547178d`（与 W8 后正式库一致）、414,171,136 字节、`integrity_check=ok`。
3. **事务升级 12 行**（`upgrade_apply_result_2026-12-26.json`）：`upgraded_count=12`、`after_summary: planned_upgrade=0 / skip_existing=12 / conflict=0`。
4. **写入后库状态**（`db_state_final.json`）：
   - 414,224,384 字节、SHA256 `252a0a5cbca137f1afc8fac61c9e8fe502fed384db7bb6927927404c70452629`、`integrity_check=ok`、`foreign_key_check=[]`、`foreign_key_violations=0`；
   - 持有期证据分布：**A / csrc.eid.official_pdf = 12**（W8 后为 A- 5 + C 7）；12 条规则全部 `announcement_id=CSRC-EID-*`、`source_url` 为 EID 链接、`evidence_sha256` 为官方 PDF SHA256、`detail` 含文档/条款/旧证据；
   - 结构字段未变：000053 `regular_open none/0`、010006/7、010046/7、010074/5、010078/9 `lock/365`、010096/7/8 `lock/90`；`fund_holding_period_rules` 行数仍 12；
   - 其余核心表行数未变：`fund_master=120`、`fund_share_classes=149`、`fund_nav_daily=312,998`（最新 `2026-12-25`）、`fund_fee_rules=1,092`、`fund_data_quality=34`、`trade_calendar=9,040`；
   - 11 表内容指纹：`12e0f35f01f8cc8cd2098cacf33fda3f119ae3d7038ac6937cf066d416a40a07`（因持有期规则证据字段更新而变化；其余表内容未动）；
   - 应用后干跑幂等（`upgrade_idempotency_check_2026-12-26.json`）：`planned_upgrade=0`、`skip_existing=12`、`conflict=0`。

## 4. 审计与就绪度复检（as_of 2026-12-26）

- 数据覆盖审计（前后以备份/当前库只读对比）：`gaps` 均仅 `portfolio_holdings_empty`（用户组合缺口）；`holding_period` 结构化规则 12、有效规则 12、覆盖提示份额 12、未覆盖 0 不变；`sales_service_classes=130`、`purchase_redeem_both_classes=125` 等不变。
- 3B-46 优先级：P1=2（`fee:purchase_redeem_coverage` 24、`peer:reliability_blocked_low` 15）、P2=2（`data:quality_non_ok` 5、`fee:sales_service_coverage` 19）、P3=1（`audit:portfolio_holdings_empty`），item_count=5 不变。
- 3B-47 正式就绪度：仍 `blocked` 4 项（`gates_open`、`validation_samples` 0/3、`data_completeness_p1` 2 项、`data_quality_non_ok` 5 条）；`nav_freshness`（滞后 1 天）、`stability_samples`（3/3）、`peer_reliability`（high 2/28）通过；三门禁保持关闭；不宣称可正式投资。

## 5. 测试与证据

| 范围 | 结果 | 证据 |
| --- | --- | --- |
| W9 专项 `tests/test_w9_holding_period_upgrade.py` | **5 passed in 16.48s** | 本次执行 |
| 应用后相关回归（21 文件：W9/W8/W7/W6、3B-23/28/46/47、3B-16、基金数据层、3B-5.3.1、3B-6.0.1/6.0.2/6.1.0/6.1.1/6.1.2、3B-4.3/4.4、隔离守卫） | **537 passed, 1 warning in 192.10s (0:03:12)** | `reports/evidence/w9_holding_period_eid_2026-12-26/related_tests.log` |
| 语法编译 `python -m compileall -q app scripts dashboard tests` | 退出码 0 | 本次执行 |

- 本步为证据质量升级，未跑约 24 分钟完整 pytest；历史精确基线由 W6 追加式不变量兜底，正式收口前需补跑完整 pytest。

## 6. 文件清单

- 新增：`app/fund/holding_period_upgrade.py`、`scripts/upgrade_holding_period_evidence.py`、`tests/test_w9_holding_period_upgrade.py`
- 新增证据：`reports/evidence/w9_holding_period_eid_2026-12-26/`（`holding_period_eid_evidence_2026-12-26.json`、`texts/` 6 份官方 EID 招募说明书提取文本、dry-run/apply/idempotency、前后审计/优先级/就绪度、`db_state_final.json`、`related_tests.log`）
- 正式库（gitignore）：`data/fund_agent.db` 备份后事务更新 12 条 `fund_holding_period_rules` 证据字段；备份 `data/backups/fund_agent.backup_w9_holding_period_upgrade_20261226_161430.db`
- 报告：`reports/w9_holding_period_official_upgrade.md`；修改 `CHANGELOG.md`

## 7. 说明与后续

1. 本轮验证 CSRC 资本市场统一信息披露平台（`eid.csrc.gov.cn`）可作为**官方 PDF 来源**：后续可在不绕过任何验证码/反爬的前提下，按同一路径为 19 个终止份额销售服务费与 24 个终止份额申购/赎回费缺口检索历史招募说明书/基金合同并补证（先只读收集证据，再按 W8 模式备份写入）。
2. 持有期结构化规则证据已完成闭环：12/12 份额全部为官方监管披露 PDF（A 级），W7 历史证据保留在 `detail.previous_evidence`。
3. 其余缺口保持显式：P1 同类组 blocked/low 15 组、24 个终止份额申购赎回费率、19 个终止份额销售服务费、5 条质量记录、验证样本 0/3；三门禁保持关闭。