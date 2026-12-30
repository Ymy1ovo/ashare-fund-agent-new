# W22 定期开放基金开放/封闭期日历表与封闭期赎回费口径实现（E1–E4；501055 暂不写入）

- 执行日期：2026-12-30（Asia/Shanghai）
- 基线提交：`a19c2da`（W21：501055 封闭期口径只读评估）
- 用户要求：“2，3两项吧”——授权按 E1–E4 设计并实现日历表与回测引擎支持后再补录 501055；并暂缓新任务、等待每日 09:00 流水线累计 `validation_samples`（门禁保持关闭）。
- 边界：仅实现通用开放/封闭期日历 schema、回填模块与回测引擎语义，并幂等迁移正式库结构；**不写入 501055 任何日历/费率行**（2021-03-13 公告原文仍缺）、不伪造数据、不用固定天数近似封闭期、不推断历史生效区间；未改 `app/gates.py`（三门禁保持 `false / static_closed`）；所有输出 `research_only=True`、`is_formal_advice=False`，不宣称可正式投资。

## 1. 实现内容（E2–E4）

### 1.1 迁移与表结构
- 新增 `migrations/phasew22_open_closed_periods.sql`：`CREATE TABLE IF NOT EXISTS fund_open_closed_periods`（`period_id`、`share_class_id` 外键、`period_kind ∈ {closed, open}`、闭区间 `start_date/end_date`（CHECK `start<=end`）、`announcement_id/announcement_date`、`source/source_name/source_url`、`evidence_level ∈ {A,A-,B,C}`、`evidence_sha256`、`clause_quote`、`detail`、`ingested_at`、`UNIQUE(share_class_id,period_kind,start_date,end_date)`）+ 索引 `idx_fund_ocp_share_kind`、`idx_fund_ocp_dates`。
- 新增 `app/fund/migration_w22.py::ensure_w22_schema`：幂等执行 SQL 并查 PRAGMA 给 `fund_fee_rules` 补 `closed_period_full INTEGER`（旧行保持 NULL）；已注册到 `app/fund/migration.py::ensure_fund_schema`；`app/fund/ingest_user_funds/_impl.py` 的指纹 `_FP_TABLES/_FP_ORDER` 纳入 `fund_open_closed_periods(period_id)`（覆盖 12 表）。
- 未改既有表列/历史数据（仅新增列且旧行为 NULL）。

### 1.2 回填模块与校验（E1/E3/E4）
- 新增 `app/fund/regular_open_backfill.py`（+ CLI `scripts/backfill_regular_open_periods.py`）：
  - 清单校验：`phase=W22`、`research_only=true`、`is_formal_advice=false`、`allowed_sources` 白名单（`csrc.eid.official_pdf`→`eid.csrc.gov.cn`）、A 级官方 PDF 文档（`pdf_sha256/text_sha256` 64hex、`pdf_bytes/page_count`、提取文本页标记数一致、逐页 `quote_flat` 必须命中对应页）；`periods` 必须闭区间连续、不重叠、开闭交替且同时含 closed/open；`open` 期必须有 `doc_label` 且 `clause_quote` 出现在对应文档全文，推导 `closed` 期须有 `derivation_note`；申购档位首档 lower=0、相邻衔接、末档仅可 null，若末档 upper 有限必须在 `detail.fixed_fee_tiers` 提供相同下限的固定金额档（固定费仅 detail）；赎回档必须恰为 `closed_period_full=false/true` 两档（rate∈[0,0.10]，禁止 `holding_days_min/max`）；`detail.disclaimer` 必含“不构成正式投资建议”、`effective_from/to` 必须为 null。
  - 计划（只读）：按 `share_class_code` 映射并校验 `fund_code` 一致；已有日历/申赎费率完全相同则幂等跳过，部分/冲突/缺份额/基金代码不符一律 `status=conflict`（fail-closed，不覆盖）。
  - 应用：`apply=True` 先独立备份并校验 SHA256=写前库、`integrity_check=ok`、`foreign_key_check=0`，再幂等建表、`BEGIN IMMEDIATE` 事务写入日历行与费率行（写前二次检查目标份额无已有行），异常回滚；写后校验 integrity/FK 并返回 `after_summary`。无插入时 `applied=True` 且无新备份。

### 1.3 回测模型/引擎/适配器
- `app/fund_backtest/models.py`：新增 `OpenClosedPeriod`（日期/类型校验）、`normalize_open_closed_periods`（排序、不重叠、连续无空档、开闭交替）、`open_closed_period_for_date`、`ensure_open_period_for_trade`（登记日历时仅开放期可交易，封闭期/不在覆盖范围立即 fail-closed）、`closed_period_full_held`（存在 closed 期满足 `start_date > 买入申请日` 且 `end_date < 赎回申请日` → 满一个封闭期）；`FeeTier` 新增 `closed_period_full: bool|None`（与 `holding_days_min/max` 互斥）及 `matches_closed_period`；`FundRuleSpec` 新增 `open_closed_periods` 与 `redeem_fee_basis ∈ {holding_days, closed_period}`（`closed_period` 必须有日历且赎回档恰为两档）。
- `app/fund_backtest/fees.py`：`resolve_redeem_fee(..., full_closed_period=None)`——`closed_period` 基准按满/不满封闭期选档（缺 bool fail-closed），`holding_days` 基准保持原逻辑并拒绝该参数。
- `app/fund_backtest/ledger.py`：`submit_purchase`/`submit_redeem` 在登记日历后强制校验开放期（封闭期/越界订单进入 rejected_orders）；`confirm_redeem` 按份额 `lot.trade_date` 与 `pending.trade_date` 计算 FIFO 批次的 `closed_period_full` 并传给费率解析，`closed_period` 基准下在 `lot_consumptions` 增加 `closed_period_full` 字段（持有天数基准不变）。
- `app/fund_backtest/adapter.py`：`load_fund_fee_tiers` 动态检测 `holding_days_basis/closed_period_full` 列（旧库无列时按 NULL 兼容）；新增 `load_open_closed_periods`（旧库无表返回空）；`build_rule_from_db` 读取日历并按赎回档设置 `redeem_fee_basis`（混用/缺列/缺日历 fail-closed）；`__init__.py` 导出新类型与函数。

### 1.4 测试
- 新增 `tests/test_w22_regular_open_calendar.py`（7 项）：
  1. 迁移幂等（ensure_fund_schema/ensure_w22_schema、表/索引/补列、旧库仅 fund_fee_rules 补列一次）；
  2. 模型/规则校验（非法期间/重叠/空档/同类型相邻、FeeTier 互斥、FundRuleSpec 基准与两档约束、纯函数 FIFO 跨封闭期判定）；
  3. 纯引擎：封闭期申赎拒绝、覆盖范围外 fail-closed、同开放期买入赎回 1.5%、跨完整封闭期 0%、FIFO 混合（旧批 0%/新批 1.5%）；
  4. 清单校验与 15 类篡改拒绝；
  5. 临时库 dry-run 零写入 → apply 备份 SHA=写前 → 写后 summary → 幂等 → 适配器只读读取与端到端回测 → 冲突 fail-closed 不覆盖；
  6. 缺份额/基金代码不符 conflict；
  7. 正式库只读守卫（新表/新列存在、日历 0 行、501055 PR 仍 0 行、既有 3 条 501055 费用不变、DB SHA 测试前后不变）。

## 2. 正式库幂等迁移（仅结构，不写业务行）

- 迁移前（`db_state_before_w22.json`）：415,096,832 字节、SHA256 `9849a9943f7bdb50a8a7adf36101a0760ea38f1ddb34a626a321f437479a50b7`（= W21 终态）、`integrity_check=ok`、FK 0、表数 60；无 `fund_open_closed_periods`、`fund_fee_rules` 无 `closed_period_full`；核心行数 `fund_master=120`、`fund_share_classes=149`、`fund_nav_daily=313,203`、`fund_dividends=376`、`fund_manager_history=35`、`fund_aum_history=683`、`fund_fee_rules=1,200`、`fund_subscription_status=12`、`fund_lifecycle_events=49`、`fund_data_quality=34`、`fund_holding_period_rules=12`。
- 独立备份：`data/backups/fund_agent.backup_w22_open_closed_schema_20261230_094503.db`，SHA256 `9849a994…`（= 写前库）、`integrity_check=ok`、FK 0。
- 应用 `ensure_w22_schema`：首次返回 `created=True, rows=0, fund_fee_rules_added_columns=["closed_period_full"]`；第二次幂等返回 `created=False, rows=0, fund_fee_rules_added_columns=[]`。
- 迁移后（`db_state_after_w22.json`）：415,117,312 字节、SHA256 `db20630ba3536e3715e9218f7622f2a791adc703a556371e9d839a11b40bcf9f`、mtime_ns `1798595111629835600`、`integrity_check=ok`、FK 0、**表数 61**、`fund_open_closed_periods` 存在且 **0 行**、`fund_fee_rules.closed_period_full` 存在；其余 11 个核心表行数全部与迁移前一致（`fund_fee_rules` 仍 1,200 行）。
- 指纹：`db_fingerprint` 表集合扩展为 12 表（加入 `fund_open_closed_periods`），迁移前指纹 `daf59ea0…`（新表按 @no-table 计入）→ 迁移后 `ba2d93b1…`；W21 快照的旧口径 `2a350735…` 因算法新增表键不可直接比较；DB 文件写前 SHA 与 W21 终态 `9849a994…` 完全一致，证明除新增表/列外未改任何业务数据。
- 迁移结果 JSON：`w22_schema_migration_result_2026-12-30.json`。

## 3. 501055 状态（保持缺口，未写任何行）

- `w22_501055_readiness_2026-12-30.json`：501055（share_class_id=83）日历行 **0**、PR 行 **0**、`fund_holding_period_rules` 行 **0**；既有费用 `management` 477（1.5% C）、`custody` 478（0.25% C）、`sales_service` 1101（0.0 A）不变。
- 结论：E2/E3/E4 已实现并就绪；**E1 仍待 2021-03-13 第二开放期公告官方原文**（CSRC EID 详情 28 条 / FB 12 / FC 20 均未收录；W21 候选起始日 2021-03-15 仅为待核实候选，按纪律不得提前落库）。待取得原文后，按 W22 格式生成 501055 清单（4 段日历 + 2 申购档 + 2 赎回 closed_period 档），dry-run → 独立备份 → apply → 复检。

## 4. 审计、优先级与就绪度复检（as_of 2026-12-30）

- 覆盖审计 `audit_w22.*`：PR 142/149（缺 7）、SS 146/149（缺 3）、终止 SS 60/63、holding_period 结构化 12/12（未覆盖提示 0）、quality missing 2/ok 29/warning 3（非 ok 5）、`gaps` 仅 `portfolio_holdings_empty`——与 W21 一致（501055 未写入、迁移仅加表/列无业务行）。
- 3B-46 优先级 `priorities_w22/`：P1=1（`peer:reliability_blocked_low` 11）、P2=3（`data:quality_non_ok` 5、`fee:purchase_redeem_coverage` 7、`fee:sales_service_coverage` 3）、P3=1，项目总数 5。
- 3B-47 就绪度 `readiness_w22/`：仍 `blocked` 4 项（`gates_open`、`validation_samples` 0/3、`data_completeness_p1` 1 项、`data_quality_non_ok` 5 条）；通过 nav_freshness 滞后 1 天（最新 2026-12-29）、stability 3/3、peer high 3/25；三门禁 `false / static_closed`；按用户第 3 项要求继续等待每日 09:00 流水线累计验证样本（下次 2026-12-31 09:00）。

## 5. 测试与校验

| 范围 | 结果 | 证据 |
| --- | --- | --- |
| W22 专项 `tests/test_w22_regular_open_calendar.py`（含正式库只读） | **7 passed in 17.22s** | 本次执行 |
| 既有回测/持有期专项（9 文件：3B-10.1–10.4、3B-12、3B-14、3B-16、W7、W9） | **132 passed in 31.88s** | 本次执行 |
| 相关回归（44 文件：W22/W19/W16/W15/W13/W12/W11/W10/W9/W8/W7/W6/W5/W2×3、3B-4.3/4.4、3B-10.1–10.4、3B-11–16、3B-23/28/29/31–35、3B-46/47、基金数据层、3B-4.2 接入、3B-5.3.1/5.3.2、隔离守卫、每日流水线） | **540 passed, 1 warning in 207.10s (0:03:27)** | `reports/evidence/w22_regular_open_calendar_2026-12-30/related_tests.log` |
| 语法编译 `python -m compileall -q app scripts dashboard tests` | 退出码 0 | 本次执行 |
| 违禁词扫描（代码/测试/报告/CHANGELOG/证据） | 0 命中 | 本次执行 |

- 完整 pytest 最近一次为 W20（5232 passed in 1662.35s）；本轮修改了回测引擎/适配器，已跑 W22 专项 + 既有回测/持有期专项 + 44 文件相关回归，完整全量回归可在下轮收口补跑。

## 6. 文件清单

- 新增：`migrations/phasew22_open_closed_periods.sql`、`app/fund/migration_w22.py`、`app/fund/regular_open_backfill.py`、`scripts/backfill_regular_open_periods.py`、`tests/test_w22_regular_open_calendar.py`、`reports/w22_regular_open_calendar_engine.md`
- 修改：`app/fund/migration.py`、`app/fund/ingest_user_funds/_impl.py`、`app/fund_backtest/models.py`、`app/fund_backtest/fees.py`、`app/fund_backtest/ledger.py`、`app/fund_backtest/adapter.py`、`app/fund_backtest/__init__.py`、`CHANGELOG.md`
- 新增证据：`reports/evidence/w22_regular_open_calendar_2026-12-30/`（`db_state_before/after_w22.json`、`w22_schema_migration_result_2026-12-30.json`、`w22_501055_readiness_2026-12-30.json`、`audit_w22.*`、`priorities_w22/`、`readiness_w22/`、`related_tests.log`）
- 正式库（gitignore）：独立备份 `data/backups/fund_agent.backup_w22_open_closed_schema_20261230_094503.db` 后幂等迁移（新增 1 表 + 1 列，0 业务行写入）

## 7. 说明与后续

1. E1–E4 通用能力已落地：开放/封闭期日历表、封闭期赎回费基准（满/不满封闭期）、FIFO 分份额判定、仅开放期申赎、fail-closed 校验/备份/事务写入与测试；**未近似固定天数**。
2. 501055 仍保持 PR 缺口（PR 7/SS 3 显式保留）：待通过官方渠道正常取得 2021-03-13 公告原文后，再创建 W22 清单、dry-run、独立备份后写入并复检；不使用候选日期 2021-03-15 提前落库。
3. 门禁保持 `false / static_closed`；`validation_samples` 继续随每日 09:00 流水线自然累计，不提前开门禁；反爬类缺口（000026/27、000062）保持显式。
