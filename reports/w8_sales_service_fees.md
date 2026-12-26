# W8 数据补证：4 个活跃份额销售服务费官方 PDF 证据补录（活跃侧 86/86 全覆盖）

- 执行日期：2026-12-26（Asia/Shanghai）
- 基线提交：`a83f5e0`（W7：持有期结构化规则补证与审计口径修正）
- 用户要求：“继续进入下一步吧”，延续已授权的证据补录与数据治理，推进剩余缺口中的销售服务费补证。
- 边界：独立备份、校验 SHA256/integrity 后事务写入；只使用基金管理人官网原始披露 PDF（记录 PDF SHA256、页数、提取文本 SHA256、页码与条款）；不伪造数据、无证据不填 0、不推断历史生效区间；未改 `app/gates.py`（三门禁保持 `false / static_closed`）；不宣称可正式投资；不触碰既有未跟踪 `reports/evidence/phase3B6_2_3_4_6_0/logs/_raw/`。

## 1. 背景与官方证据

- W2 后 `fund_fee_rules` 销售服务费覆盖 126/149 份额；缺失 23 个 = **4 个非终止（活跃）份额**（000001/000005/000021/001883，均为单一份额/plain 份额）+ **19 个终止份额**。W2 明确 F10 运作费用页对 4 个活跃份额显示 `---`，未据此直接填 0，要求官方合同/招募说明书证据后再补。
- 本轮新增证据目录：`reports/evidence/w8_sales_service_2026-12-26/`
  - `sales_service_evidence_2026-12-26.json`（4 条规则、6 份官方 PDF 文档元数据与条款摘录）
  - `texts/`：6 份官方 PDF 的提取全文（带 `=== PAGE n ===` 页标记，供条款逐页复核）
  - 证据等级口径：**A** = 基金管理人官网原始披露 PDF（PDF SHA256 + 提取文本 SHA256）；A- = 经第三方公告库转录官方原文（W7）；C = 第三方平台/检索摘要（如 F10 `---`）。本轮 4 份额均为 **A**。
- 未使用任何非官方摘要直接造数；F10 `---` 仅作为与官方文件一致性的交叉印证写进 detail，不作为唯一依据。

| 份额 | 基金/类别 | 官方证据文档（来源：基金管理人官网） | 条款页与摘录要点 | 结论 |
| --- | --- | --- | --- | --- |
| 000001 | 华夏成长混合（A/前端主份额） | ① 华夏成长证券投资基金 **2024 年年度报告**（2025-03-31，61 页，2,123,867 B，PDF SHA `73df44b0…`，`texts/000001_annual_2024.txt`）<br>② 华夏成长证券投资基金（华夏成长混合B）**基金产品资料概要更新(2024-12-30)**（6 页，439,040 B，PDF SHA `1c5ea2cd…`，`texts/000001_brief_2024-12-30.txt`） | ① p19 利润表 `3.销售服务费 - -`；p36 关联方交易 `7.4.10.2.3 销售服务费 无。`；p18 应付销售服务费 `- -`<br>② p4 基金运作相关费用表仅列管理费 1.20%、托管费 0.20%、审计费、信息披露费、其他费用；无销售服务费行 | `sales_service rate=0.0`（`is_annual=1`）；官方年报实际费用 0 + 现行费用表未列，属官方证据组合 |
| 000005 | 嘉实增强信用定期开放债券（单一份额） | 嘉实增强信用定期开放债券型证券投资基金 **更新招募说明书（2023年11月09日更新）**（126 页，1,871,493 B，PDF SHA `97b6a4de…`，`texts/000005_prospectus_2023-11-09.txt`）；经嘉实官网公开接口 `funcNo=741021&ad_id=499325` 取得 | p77 第十九章“基金的费用与税收”：基金费用种类仅列 9 项（管理费、托管费、信息披露费、会计师/律师/诉讼费、持有人大会费、证券交易费、银行汇划费、开户/账户维护费、其他），不含销售服务费；全文无销售服务费计提条款 | `sales_service rate=0.0`；官方招募说明书费用种类排除 |
| 000021 | 华夏优势增长混合（A/前端主份额） | ① 华夏优势增长混合型证券投资基金 **基金产品资料概要更新**（编制 2026-09-18、送出 2026-09-21，5 页，178,213 B，PDF SHA `7804b85b…`，`texts/000021_brief_2026-09-21.txt`）<br>② 华夏优势增长混合型证券投资基金 **招募说明书（更新）**（2026-09-21，165 页，1,921,430 B，PDF SHA `1ebc3ccc…`，`texts/000021_prospectus_2026-09-21.txt`） | ① p3 基金运作相关费用表仅列管理费 1.20%、托管费 0.20%、审计费、信息披露费、其他费用；无销售服务费行<br>② p128 费用种类（1）-（4）延续至 p129（5）-（8），不含销售服务费；p129 载明“在中国证监会允许的前提下，本基金可以从基金财产中计提销售服务费，具体计提方法、计提标准在招募说明书或相关公告中载明” | `sales_service rate=0.0`（当前无费率/未计提）；未来若经公告增设须另行迁移更新 |
| 001883 | 中欧新动力混合 **E 类**（官网基金详情页标题：中欧新动力混合（LOF）E(001883)） | 中欧新动力混合型证券投资基金（LOF） **更新招募说明书（2026年11月）**（131 页，596,792 B，PDF SHA `fef76bff…`，`texts/001883_prospectus_2026-11.txt`） | p80：`3、基金的销售服务费 本基金 A 类、E 类基金份额不收取销售服务费，C 类基金份额的销售服务费年费率为 0.80%…`；p88：T 类年销售服务费率 0.40% | 仅 E 类 `rate=0.0`；不可泛化到 C/T 类 |

- 证据局限（同时写入 manifest `limitations` 与每条规则 `detail`）：
  - 000001 年报复核的是 2024 年度实际费用，现行费率由 2024-12-30 产品资料概要更新费用表交叉印证（该概要文件简称标注华夏成长混合B，含 000001_000002 两代码）；未下载 2026-05-29 最新 A 类概要原文，但全基金 2024 年报费用为 `无/--` 且无销售服务费份额。
  - 000005 招募说明书为 2023-11-09 更新版；未取得更新版，F10 运作费用页显示 `---`。
  - 000021 招募说明书载明未来经允许可计提销售服务费并在公告中载明；本登记为当前现行 0 费率，未来公告增设需更新。
  - 001883 仅 E 类不收取；同日材料显示 C 类 0.80%、T 类 0.40%，不能套用到 C/T 类。
  - 所有新行 `effective_from/effective_to` 保持 NULL，不推断历史生效日。

## 2. 回填实现与安全约束

- 新增 `app/fund/sales_service_backfill.py` 与 CLI `scripts/backfill_sales_service_fees.py`（默认干跑；`--apply` 写库）：
  - 清单校验：`research_only=true / is_formal_advice=false`、份额/基金代码 6 位、`fee_type='sales_service'`、`is_annual=1`、`rate` 有限且 `[0,1)`、证据等级合法、来源 URL 合法；
  - 文档校验：`pdf_bytes/page_count/pdf_sha256/text_sha256` 合法、文本文件不越界存在且 SHA256 匹配、每个 `quote_flat` 必须出现在对应 `=== PAGE n ===` 页提取文本中；
  - 计划（只读）：按 `share_class_code` 解析 `share_class_id` 并校验 `fund_master.fund_code_primary` 一致；已有同份额 sales_service 规则时，完全相同跳过、任何差异冲突 fail-closed（不覆盖历史值）；缺份额/错基金代码冲突；
  - 写入：`--apply` 先复制独立备份并校验备份 SHA256=原库 SHA256、备份 `PRAGMA integrity_check=ok`、写前库 `integrity_check=ok`，再 `BEGIN IMMEDIATE` 事务插入 `fund_fee_rules`（20 列，含 `rate=0.0 / rate_original=0.0 / tier_order=0 / is_annual=1 / source_name / source_url / fetched_at / evidence_level='A' / detail`），异常回滚；不新增表/不改 schema、不改既有费率。
- 新增 `tests/test_w8_sales_service_fees.py`（6 项）：真实官方清单与文本/条款校验、篡改与非法字段拒绝、干跑零写入、备份校验+事务写入+幂等、既有冲突不覆盖、缺份额/基金代码不符冲突、审计覆盖与优先级项变化。

## 3. 正式库写入结果（先备份、后事务）

1. **dry-run**（`w8_sales_service_plan_dryrun_2026-12-26.json`）：`status=ok`、`valid=true`、`planned_insert=4`、`skip_existing=0`、`conflict=0`。
2. **独立备份**：`data/backups/fund_agent.backup_w8_sales_service_20261226_144808.db`，SHA256 `cbd9f2521dc0ab6b8076b319855e97f7693b530320de4372935c4815b5628895`（与写入前正式库一致）、414,150,656 字节、`integrity_check=ok`。
3. **事务插入 4 行**（`w8_sales_service_apply_result_2026-12-26.json`）：`inserted_count=4`、`after_summary: planned_insert=0 / skip_existing=4 / conflict=0`；`fund_fee_rules` 1,088→**1,092** 行，sales_service 行/覆盖份额 126→**130**。
4. **写入后库状态**（`db_state_final.json`）：
   - 414,171,136 字节、SHA256 `8f2d80ce03197ff76b6256fd146fadd034e543fc8c652e97cdea47472547178d`、`integrity_check=ok`、`foreign_key_check=[]`、`foreign_key_violations=0`；
   - 4 条新增规则：
     - 000001 `rate=0.0`、`source=chinaamc.com.official_pdf`、`evidence_level=A`；
     - 000005 `rate=0.0`、`source=jsfund.cn.official_pdf`、`evidence_level=A`；
     - 000021 `rate=0.0`、`source=chinaamc.com.official_pdf`、`evidence_level=A`；
     - 001883 `rate=0.0`、`source=zofund.com.official_pdf`、`evidence_level=A`；
     - 均 `is_annual=1`、`tier_order=0`、`lower_bound/upper_bound/holding_days_min/max/effective_from/to=NULL`，`detail` 含文档/条款/PDF SHA/免责声明；
   - 其余核心表行数未变：`fund_master=120`、`fund_share_classes=149`、`fund_nav_daily=312,998`（最新 `2026-12-25`）、`fund_manager_history=35`、`fund_aum_history=683`、`fund_dividends=376`、`fund_holding_period_rules=12`、`fund_data_quality=34`、`trade_calendar=9,040`；仅 `fund_fee_rules` +4；
   - 内容指纹（11 张 `fund_*` 表）：`f2a48fba3f3960e85aa336573df654a4677629de45b4613b0fd331955c687a0b`（因 `fund_fee_rules` 增加 4 行而变化，属真实数据变更）；
   - 应用后干跑幂等（`w8_sales_service_idempotency_check_2026-12-26.json`）：`planned_insert=0`、`skip_existing=4`、`conflict=0`。

## 4. 审计、优先级与就绪度复检（as_of 2026-12-26）

- **数据覆盖审计（3B-23，前后以写入前备份/当前正式库只读对比）**：
  - `sales_service_classes`：**126→130**/149；按生命周期：非终止 `unknown` 份额 0 缺失（**82/86→86/86 全覆盖**）；终止份额保持 44/63（缺 19）。
  - `purchase_classes=125`、`redemption_classes=125`、`purchase_redeem_both_classes=125`、`management_classes=149`、`custody_classes=149` 未变；`gaps` 保持仅 `portfolio_holdings_empty`（用户组合缺口）；`data_quality non_ok=5` 未变；持有期结构化规则 12 未变。
- **数据完整性优先级（3B-46）**：前后 P1=2 / P2=2 / P3=1（5 项）：
  - P1：`fee:purchase_redeem_coverage` 24（全部终止份额）、`peer:reliability_blocked_low` 15；
  - P2：`data:quality_non_ok` 5、`fee:sales_service_coverage` **23→19**（剩余全部为终止份额）；
  - P3：`audit:portfolio_holdings_empty`。
- **正式决策就绪度（3B-47）**：前后均 `status=blocked`、`blocking_reason_count=4`：
  - 通过：`nav_freshness`（滞后 1 天）、`stability_samples`（3/3 stable）、`peer_reliability`（high=2/28）；
  - 未通过：`gates_open`（静态门禁关闭）、`validation_samples`（0/3，等待后续真实净值）、`data_completeness_p1`（P1 2 项：申购赎回费率 24 + 同类组 blocked/low 15）、`data_quality_non_ok`（5 条）。
  - 三门禁保持关闭；本步不宣称可正式投资。

## 5. 测试与证据

| 范围 | 结果 | 证据 |
| --- | --- | --- |
| W8 专项 `tests/test_w8_sales_service_fees.py` | **6 passed in 14.94s** | 本次执行 |
| 应用后相关回归（24 文件：W8/W7/W6、费率/质量/生命周期/数据覆盖、3B-23/28/46/47、3B-4.3/4.4、3B-6.0.1/6.0.2/6.1.0/6.1.1/6.1.2、基金数据层、3B-5.3.1、隔离守卫） | **527 passed, 1 warning in 207.19s (0:03:27)** | `reports/evidence/w8_sales_service_2026-12-26/related_tests.log` |
| 语法编译 `python -m compileall -q app scripts dashboard tests` | 退出码 0 | 本次执行 |

- 本步为数据治理维护，未跑约 24 分钟完整 pytest；历史精确基线已由 W6 追加式不变量兜底，正式收口前需补跑完整 pytest。

## 6. 文件清单

- 新增：`app/fund/sales_service_backfill.py`、`scripts/backfill_sales_service_fees.py`、`tests/test_w8_sales_service_fees.py`
- 新增证据：`reports/evidence/w8_sales_service_2026-12-26/`（`sales_service_evidence_2026-12-26.json`、`texts/` 6 份官方 PDF 提取文本、dry-run/apply/idempotency、前后审计/优先级/就绪度、`db_state_final.json`、`related_tests.log`）
- 正式库（gitignore）：`data/fund_agent.db` 备份后事务新增 4 行 `fund_fee_rules`；备份 `data/backups/fund_agent.backup_w8_sales_service_20261226_144808.db`
- 报告：`reports/w8_sales_service_fees.md`；修改 `CHANGELOG.md`

## 7. 剩余缺口与后续

1. **销售服务费剩余 19 个终止份额**：需历史招募说明书/基金合同证据；本步未以 F10/摘要强行填 0。
2. **P1 申购/赎回费率双覆盖缺 24 个终止份额（17 基金）**：需官方历史公告/招募说明书中的申购赎回费阶梯；P1 同类组 blocked/low 15 组属 unknown/复合基准或单成员，按 fail-closed 保留。
3. **剩余 P2/P3**：5 条质量记录（1 清盘名录、1 支付宝状态、3 历史 NAV 缺口）、销售服务费 19 终止份额、用户组合持仓为空（不可伪造）。
4. **验证样本**：`validation_samples` 0/3，需 09:00 每日流水线继续积累；三门禁保持关闭，待全量就绪后人工评审。