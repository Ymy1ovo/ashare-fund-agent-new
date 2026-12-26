# W7 数据补证：持有期/定期开放结构化规则补录与审计口径修正

- 执行日期：2026-12-26（Asia/Shanghai）
- 基线提交：`64b87d5`（W6：历史数据库基线测试改为追加式不变量）
- 用户要求：继续推进 W7（持有期结构化规则补证）
- 边界：独立备份后事务写入；不从基金名称推断天数、不伪造数据、不填 0；保留历史值；未改 `app/gates.py`；三门禁保持 `false / static_closed`；不宣称可正式投资。所有研究输出 `research_only=True`、`is_formal_advice=False`。

## 1. 证据来源与 12 份额规则

证据清单：`reports/evidence/w7_holding_period_2026-12-26/holding_period_evidence_2026-12-26.json`（含条款摘录、公告 ID/日期/URL、全文 SHA256、近似说明与限制）。

| 基金主代码 | 份额代码 | 基金名称 | rule_kind | mode / days | 期限口径 | 证据等级 | 公告 ID / 日期 | 全文证据 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 000053 | 000053 | 鹏华永诚一年定开债券 | regular_open | none / 0 | 封闭期12个月 + 开放期5~20个工作日（基金层面，不是按份额锁定） | A- | AN202609041828989108 / 2026-09-04 | `texts/000053_AN202609041828989108.txt` 93,912 字符，SHA256 `3719fc05…` |
| 010006 | 010006、010007 | 南方誉鼎一年持有期混合 | holding_period | lock / 365 | 每份锁定期至次年年度对日前一日，届满下一个工作日起可赎回 | A- | AN202510101759324313 / 2025-10-10 | `texts/010006_AN202510101759324313.txt` 113,970 字符，SHA256 `97bf4b87…` |
| 010046 | 010046、010047 | 博时金福安一年持有期混合 | holding_period | lock / 365 | 每份最短持有期一年，起始日起一年后的年度对应日（非工作日顺延） | A- | AN202309281600186514 / 2023-09-28 | `texts/010046_AN202309281600186514.txt` 120,136 字符，SHA256 `3ac9f8d4…` |
| 010074 | 010074、010075 | 南方誉隆一年持有期混合 | holding_period | lock / 365 | 每份锁定期至次年年度对日前一日，届满下一个工作日起可赎回 | C | AN202301171582068102 / 2023-01-17 | 未取得全文（联网检索摘要） |
| 010078 | 010078、010079 | 博时恒荣一年持有期混合 | holding_period | lock / 365 | 每份最短持有期一年，起始日起一年后的对应日（非工作日顺延） | C | AN202209301578788934 / 2022-09-30 | 未取得全文（联网检索摘要） |
| 010096 | 010096、010097、010098 | 博远鑫享三个月持有期债券 | holding_period | lock / 90 | 每份最短持有期3个自然月对应日，到期下一工作日起可赎回 | C | AN202403191627111162 / 2024-03-19 | 未取得全文（联网检索摘要） |

- **A- 全文证据**：3 只基金（5 个份额）通过东方财富公告库 API 分页取得招募说明书原文转录，全文保存在 `texts/` 并以 UTF-8 文本 SHA256 写入清单与数据库 `evidence_sha256`。经第三方公告库转录而非管理人官网原件，证据等级记 `A-`。已校验 `clause_quote` 按“；”拆分的各条释义均逐字出现在保存全文中（000053 2/2、010006 2/2、010046 3/3）。
- **C 检索摘要证据**：010074/010078/010096 在采集期间 Eastmoney 公告正文接口返回 `RemoteDisconnected`（限流/断连），PDF 下载地址返回反爬 HTML（已删除，不冒充 PDF）。改用联网检索摘要记录条文要点，证据等级记 `C`、`full_text_verified=false`、`evidence_sha256=NULL`，并在清单与数据库 `detail` 中记录 `search_query`、检索日期与未获全文原因；待接口恢复后回源升级。
- **口径近似与限制**（写入每条 `detail` 与报告）：
  - 一年锁定期按 365 自然日近似（合同为年度对日/对应日 + 非工作日顺延，闰年或顺延存在约 1~2 日误差）；
  - 三个月持有期按 90 自然日近似（合同为 3 个自然月对应日，实际约 89~92 天，误差约 ±2 日）；
  - 000053 为基金层面定期开放，不是按份额最短持有期；当前引擎仅有 `none/lock/rolling`，因此结构化记录为 `rule_kind=regular_open`、`holding_period_mode=none`、`holding_period_days=0`，并保留 `closed_period_months=12`、`open_window_min_business_days=5`、`open_window_max_business_days=20`。该记录用于数据覆盖审计与显式披露，**不得**解读为该基金无流动性约束，也不伪造为 `lock/rolling`。
- 清单还声明 `research_only=true`、`is_formal_advice=false`，8 个违禁词扫描未命中。

## 2. 迁移、回填与审计口径修正

- 新增 `migrations/phasew7_holding_period_rules.sql`：`CREATE TABLE IF NOT EXISTS fund_holding_period_rules`（`share_class_id` 唯一外键、CHECK 约束校验 mode/days/rule_kind/evidence_level；`regular_open` 只允许 `none/0`；`none` 必须 0 天、`lock/rolling` 必须正天数；索引 `idx_fund_hp_rules_mode/kind`）。
- 新增 `app/fund/migration_w7.py` 并在 `ensure_fund_schema` 末尾幂等执行（`FUND_TABLES` 核心 10 表口径不变）。`db_fingerprint` 将 `fund_holding_period_rules` 纳入内容指纹，覆盖 11 张 `fund_*` 表。
- 新增 `app/fund/holding_period_backfill.py` 与 CLI `scripts/backfill_holding_period_rules.py`：
  - 校验清单结构、mode/days 一致性、公告/摘录/证据等级字段、`full_text_file` 不越界且 `text_sha256` 与全文一致；
  - 按 `share_class_code` 映射 `share_class_id`，并校验与清单 `fund_code`（主基金代码）一致，防止 A/C 或错码误写；
  - 默认 dry-run；`--apply` 先独立复制备份并校验备份 SHA 与原库一致且 `PRAGMA integrity_check=ok`，再事务插入；已有相同规则幂等跳过，已有冲突规则 fail-closed 不覆盖历史值。
- **审计口径修正** `app/fund_research_workbench/data_gap_audit.py`：
  - 修正前缺口条件含 `or hint_codes or (min_holding_nonnull == 0)`：即使有结构化规则也永远报缺口，且把 `fund_share_classes.min_holding`（语义为“最低持有份额”，不是持有期天数）误当持有期数据；
  - 修正后按“名称含 持有期/滚动持有/最短持有/定开 的份额是否被 `fund_holding_period_rules` 中有效规则（按 `share_class_id`）覆盖”判定，缺口条件为 `表缺失 / 规则数=0 / 有效规则数=0 / 存在未覆盖提示份额`；
  - payload 新增 `structured_valid_rule_count`、`structured_covered_hint_classes/codes`、`uncovered_hint_classes/codes`，Markdown 增加对应行，并在 limitations 明示 `min_holding` 语义。
- 新增 `tests/test_w7_holding_period_rules.py`（11 项）：迁移幂等与 CHECK/UNIQUE/外键约束、真实清单与全文 SHA 校验、非法清单拒绝、dry-run 零写入、备份+事务写入+幂等、冲突/缺份额/主代码不符 fail-closed、审计覆盖与缺口消失、adapter 读取结构化规则与 hint+none fail-closed。

## 3. 正式库写入结果（先备份、后事务、可复现）

1. **dry-run**（`w7_holding_period_plan_dryrun_2026-12-26.json`）：`status=ok`、`valid=true`、`planned_insert=12`、`skip_existing=0`、`conflict=0`、`error_count=0`。
2. **独立备份**：`data/backups/fund_agent.backup_w7_holding_period_20261226_141423.db`，SHA256 `ef29349eeb42348405124594dee3b25ea653d491368cab25c5fab603165f950d`（与写入前正式库一致）、414,101,504 字节、`integrity_check=ok`。
3. **事务写入 12 行**（`w7_holding_period_apply_result_2026-12-26.json`）：`inserted_count=12`、`after_summary: planned_insert=0 / skip_existing=12 / conflict=0`；应用后表 0→12 行（表总数 59→60）。
4. **写入后库状态**（`db_state_final.json`）：
   - 414,150,656 字节、SHA256 `cbd9f2521dc0ab6b8076b319855e97f7693b530320de4372935c4815b5628895`、`integrity_check=ok`、`foreign_key_check=[]`、`foreign_key_violations=0`；
   - 12 条规则映射：000053 `regular_open none/0`（A-）、010006/010007/010046/010047 `lock/365`（A-）、010074/010075/010078/010079 `lock/365`（C）、010096/010097/010098 `lock/90`（C）；
   - 其余核心表行数未变：`fund_master=120`、`fund_share_classes=149`、`fund_nav_daily=312,998`（最新 `2026-12-25`）、`fund_fee_rules=1,088`、`fund_manager_history=35`、`fund_aum_history=683`、`fund_dividends=376`、`fund_data_quality=34`、`trade_calendar=9,040`；
   - 内容指纹：W5 基线（仅核心 10 表）`08f1336ecddcf8596fbe0222ef12fa804d5c3834a08ce1be5ee98ae7fe769ced`；W7 后 11 表指纹 `43e1a1a3612fe7abe8b6e748107e5fdc32be8373f40fde0e1666401e7677509c`；用 `db_state_final.json` 逐表摘要按原 10 表重算仍为 `08f1336e…`，证明核心 10 表内容未变，仅新增规则表；
   - 应用后干跑幂等检查（`w7_holding_period_idempotency_check_2026-12-26.json`）：`planned_insert=0`、`skip_existing=12`、`conflict=0`。

## 4. 审计、优先级与就绪度复检（as_of 2026-12-26）

以备份库作为 W7 前基线、当前正式库作为 W7 后状态，仅读审计：

- **数据覆盖审计（3B-23）**：
  - W7 前：`gaps=2`（`holding_period_structured_data` warning、`portfolio_holdings_empty` info）；`structured_table_available=false`、`name_hint_classes=12`、`uncovered_hint_classes=12`、`min_holding_nonnull_count=0`；
  - W7 后：`gaps=1`（仅 `portfolio_holdings_empty` info）；`structured_table_available=true`、`structured_rule_count=12`、`structured_valid_rule_count=12`、`structured_covered_hint_classes=12`、`uncovered_hint_classes=0`，`min_holding_nonnull_count` 仍为 0 但不再误作持有期缺口。
- **数据完整性优先级（3B-46）**：W7 前 P1=3 / P2=2 / P3=1（6 项，P1 含 `audit:holding_period_structured_data`）；W7 后 **P1=2 / P2=2 / P3=1（5 项）**：
  - P1：`fee:purchase_redeem_coverage` 24（均为终止份额）、`peer:reliability_blocked_low` 15；
  - P2：`data:quality_non_ok` 5、`fee:sales_service_coverage` 23；
  - P3：`audit:portfolio_holdings_empty`。
- **正式决策就绪度（3B-47）**：前后均 `status=blocked`、`blocking_reason_count=4`：
  - 通过：`nav_freshness`（最新 2026-12-25，滞后 1 天 ≤5）、`stability_samples`（3/3 stable）、`peer_reliability`（high=2/28；blocked=4 / low=11 / medium=11）；
  - 未通过：`gates_open`（静态门禁关闭）、`validation_samples`（0/3 已验证序列，等待后续真实净值积累）、`data_completeness_p1`（P1 3→2 项）、`data_quality_non_ok`（5 条）。
  - 三门禁保持关闭；本步仅数据治理，不宣称可正式投资。

## 5. 测试与证据

| 范围 | 结果 | 证据 |
| --- | --- | --- |
| W7 专项 `tests/test_w7_holding_period_rules.py` | **11 passed in 21.65s** | 本次执行 |
| 应用前相关（9 文件：W7、W6、3B-23/28/46/47、3B-16、基金数据层、3B-5.3.1） | **109 passed, 1 warning in 64.69s** | 本次执行 |
| 应用后相关回归（25 文件：W7/W6、审计/优先级/就绪度、基金数据层/指纹/FK/接入、3B-4.3/4.4、3B-6.0.1/6.0.2/6.1.0/6.1.1/6.1.2、隔离守卫等） | **662 passed, 1 warning in 362.22s (0:06:02)** | `reports/evidence/w7_holding_period_2026-12-26/related_tests.log` |
| 语法编译 `python -m compileall -q app scripts dashboard tests` | 退出码 0 | 本次执行 |

- 本步为数据治理维护，未跑约 24 分钟完整 pytest；历史精确指纹测试已由 W6 追加式不变量兜底。正式收口前需补跑全量 pytest。

## 6. 文件清单

- 新增：`migrations/phasew7_holding_period_rules.sql`、`app/fund/migration_w7.py`、`app/fund/holding_period_backfill.py`、`scripts/backfill_holding_period_rules.py`、`tests/test_w7_holding_period_rules.py`
- 修改：`app/fund/migration.py`（`ensure_fund_schema` 幂等建 W7 表）、`app/fund/ingest_user_funds/_impl.py`（指纹纳入新表）、`app/fund_research_workbench/data_gap_audit.py`（持有期覆盖审计口径）
- 新增证据：`reports/evidence/w7_holding_period_2026-12-26/`（清单、3 份全文、dry-run/应用/幂等结果、前后审计与优先级/就绪度、`db_state_final.json`、`related_tests.log`）
- 正式库（gitignore）：`data/fund_agent.db` 备份后事务新增 12 行；备份 `data/backups/fund_agent.backup_w7_holding_period_20261226_141423.db`
- 报告：`reports/w7_holding_period_rules.md`；修改 `CHANGELOG.md`

## 7. 剩余缺口与后续

1. **证据升级**：010074/010075、010078/010079、010096/010097/010098 当前为 C 级检索摘要；待 Eastmoney 公告正文接口恢复后回源保存招募说明书全文、校验 SHA256，并以受控迁移更新证据等级（不静默覆盖）。
2. **引擎口径**：`regular_open`（000053 等）尚未有专门回测模式；一年=365天、三个月=90天为近似，闰年/非工作日/月对应日存在 1~2 日误差；后续若实现自然月/工作日顺延规则，需显式版本化升级。
3. **剩余 P1/P2 缺口**：P1 申购/赎回费率双覆盖缺 24 个终止份额；P1 同类组 blocked/low 15 组；P2 销售服务费缺 23 个份额（4 个活跃 `---` + 19 个终止）；P2 剩余 5 条质量记录（1 清盘名录、1 支付宝状态、3 条历史 NAV 缺口）均保持显式，不通过改数据清零。
4. **验证样本**：`validation_samples` 仍 0/3，需等待后续真实净值累计；09:00 每日流水线继续按前一日收盘运行；三门禁保持关闭。