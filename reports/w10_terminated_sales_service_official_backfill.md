# W10 终止份额销售服务费官方证据补录（CSRC EID 官方 PDF，11/19 终止份额）

- 执行日期：2026-12-26（Asia/Shanghai）
- 基线提交：`4354391`（W9：持有期结构化规则 12 份额回源 CSRC EID 官方招募说明书 A 级）
- 用户要求：“进行下一步的动作吧”，延续已授权的数据治理与费用缺口补证；本轮针对 W8 后剩余 19 个终止份额的销售服务费缺口（3B-46 P2 `fee:sales_service_coverage`=19），使用 CSRC 资本市场统一信息披露平台（EID）官方披露 PDF 进行补证。
- 边界：独立备份、校验 SHA256/integrity/foreign_key_check 后事务插入；仅补官方证据可证的单一份额终止基金，不伪造数据、不无证据填 0、不推断历史生效区间；未覆盖份额保持缺口；未修改 `app/gates.py`（三门禁保持 `false / static_closed`）；不宣称可正式投资；不触碰既有未跟踪 `reports/evidence/phase3B6_2_3_4_6_0/logs/_raw/`。

## 1. 官方证据来源（CSRC EID）与补录结果（11/19）

- 通过 CSRC 资本市场统一信息披露平台 `eid.csrc.gov.cn` 公开接口：
  - 基金定位：`POST /fund/disclose/validate_fund.do`（`cFundCode=<基金代码>`）→ `fundId`；
  - 法律文件检索：`GET /fund/disclose/fund_detail_search.do?cFundCode=<fundId>` 与分年 `GET /fund/disclose/advanced_search_report.do`（DataTables `aoData`，`reportType` 按 `FA/FB/FC` 分年检索 2005–2026）；
  - PDF 下载：`GET /fund/disclose/instance_show_pdf_id.do?instanceid=<instanceid>`（`application/pdf`）；
  - 官方原文直接下载，不绕验证码/反爬；PDF 保存字节数、页数、SHA256，提取全文带 `=== PAGE n ===` 保存于 `reports/evidence/w10_terminated_sales_service_2026-12-26/texts/`，条款摘录逐页校验存在性。证据等级 **A**（官方监管披露平台原始 PDF，`source=csrc.eid.official_pdf`、`announcement_id=CSRC-EID-<instance>`）。
- 19 个终止缺口份额中，11 个单一份额基金取得官方证据（招募说明书/基金合同“基金费用的种类”不含销售服务费，其中 9 个另有同期官方基金产品资料概要费用表交叉印证，4 个概表明示“销售服务费 无/0/0.00%”），登记 `rate=0.0`（`is_annual=1`、`tier_order=0`、`rate_original=0.0`、`effective_from/to=NULL`）。证据清单：`terminated_sales_service_evidence_2026-12-26.json`（11 规则 / 20 官方 PDF）。

| 份额代码 | 基金名称 | 主证据（CSRC EID 官方 PDF） | 交叉印证（官方产品概要） | 证据口径与关键页 |
| --- | --- | --- | --- | --- |
| 000007 | 鹏华国有企业债债券型 | 基金合同更新 2018-03-23（inst **203778**，82 页，474,888 B，`270568eeb3f0`） | — | 合同第十五部分费用种类 8 项不含销售服务费；全文无“销售服务费”；p50、p51 摘录；EID 未收录招募说明书 |
| 010059 | 东方红鼎元3个月定开混合发起式 | 招募说明书更新 2024-06-14（inst **1095488**，141 页，732,348 B，`9a22a8185570`） | 概要更新 2024-06-14（inst **1095489**，4 页，q=p3） | 招募书 p71 费用种类 9 项不含；概要费用表仅管理费 0.90%/托管费 0.05% 等、无销售服务费；单一份额 |
| 010080 | 中欧优势成长3个月定开混合发起式 | 招募说明书更新 2025-07-08（inst **1311263**，141 页，607,372 B，`8dbc80eb015c`） | 概要更新 2025-06-03（inst **1292557**，7 页，q=p4） | 招募书 p68 费用种类 10 项不含；全文唯一“销售服务费”在 p80 侧袋通用模板（非现行收费）；概要费用表无销售服务费 |
| 501000 | 国金鑫新灵活配置混合（LOF） | 招募说明书更新 2024-02-06（inst **1036162**，140 页，1,516,542 B，`97b4d6a91e8a`） | 概要更新 2024-02-06（inst **1036117**，4 页，q=p3） | 招募书 p87 费用种类 11 项不含；p98 侧袋模板一处提及；概要费用表明示“销售服务费 无 0.00%” |
| 501002 | 长信价值优选混合 | 招募说明书更新 2023-08-28（inst **953821**，161 页，1,412,468 B，`9c129416ec4c`） | 概要更新 2023-08-28（inst **953822**，4 页，q=p3） | 招募书 p78 费用种类 10 项不含；概要费用表仅管理费 1.20%/托管费 0.10%、无销售服务费 |
| 501023 | 鹏华港股通中证香港中小企业指数（LOF） | 招募说明书更新 2021-09-14（inst **639870**，112 页，889,752 B，`1395657531ec`） | 概要更新 2021-09-23（inst **642188**，5 页，q=p4） | 招募书 p70 费用种类 12 项不含；概要费用表列“销售服务费 0” |
| 501027 | 国泰融信灵活配置混合（LOF） | 招募说明书更新 2022-10-25（inst **800811**，117 页，623,614 B，`27630342f4e2`） | 概要更新 2022-10-25（inst **800688**，5 页，q=p4） | 招募书 p65 费用种类 10 项不含；概要费用表仅管理费 0.90%/托管费 0.25% 及其他费用、无销售服务费 |
| 501033 | 银华惠安定开混合 | 招募说明书更新 2019-04-26（inst **131356**，131 页，3,562,322 B，`514ce754c251`） | — | 招募书 p82 费用种类 10 项不含；EID 无概要；披露日晚于 2019-04-03 终止决议，但内容截止 2019-03-17（决议前），为 EID 唯一完整招募书，限制已披露 |
| 501055 | 财通多策略福佑定开混合发起式 | 招募说明书更新 2020-12-17（inst **513942**，167 页，1,869,043 B，`c30b8c9fd64c`） | 概要更新 2020-12-17（inst **513944**，6 页，q=p4） | 采用终止前最近一期文档；招募书 p105 费用种类 9 项不含；概要费用表明示“销售服务费 0.00%”；另核对 2021-06-26 清算期更新（597905/597789）一致 |
| 501069 | 华宝标普中国A股质量价值指数（LOF） | 招募说明书更新 2022-09-28（inst **795338**，101 页，1,232,467 B，`3fd21df81249`） | 概要更新 2022-09-28（inst **795331**，4 页，q=p3） | 招募书 p56 费用种类 11 项不含；概要费用表仅管理费 0.75%/托管费 0.10%、无销售服务费 |
| 501072 | 国金标普中国A股低波红利指数增强（LOF） | 招募说明书更新 2021-03-31（inst **558889**，148 页，1,649,009 B，`f4ef9dbf8f88`） | 概要更新 2021-03-31（inst **558926**，5 页，q=p4） | 招募书 p85 费用种类 11 项不含；概要费用表明示“销售服务费 无” |

- 共同限制（同时写入 manifest `limitations` 与每条 detail）：
  - 0 费率依据为官方招募说明书/基金合同“基金费用的种类”未列示销售服务费（排除性证据）及官方产品资料概要费用表交叉印证；除 501000/501023/501055/501072 概要明示无/0 外，并非招募书逐字写明“销售服务费为 0%”；仅适用于对应单一份额基金（不泛化至分级/多份额基金）。
  - 010080 p80、501000 p98 招募书“侧袋机制”通用模板出现“销售服务费”字样，但“基金费用的种类”与产品资料概要费用表均未将销售服务费列为现行收费项目，判定为不收取并保留原始页提示。
  - 000007 仅有 EID 基金合同、无招募说明书；501033 招募书披露时点晚于终止决议但内容截止日在决议前；501055 采用终止前 2020-12-17 版本并核对清算期更新。
  - 所有登记不设 `effective_from/effective_to`（不推断历史生效区间或调整日期）。

## 2. 未覆盖的 8 个终止份额（保持缺口，fail-closed）

| 份额代码 | 基金名称 | 原因 | 说明 |
| --- | --- | --- | --- |
| 000091 | 信诚新双盈分级债券 | `parent_share_code_not_separately_specified` | EID 招募说明书（inst 265817，2020-05-28）明确：新双盈 A（**000092**）年销售服务费率 **0.4%**（p45），新双盈 B（**000093**）不收取；000091 为主代码/母份额（库内净值恒 1.0），招募书未单列其销售服务费率，F10 亦为 `---`；不把 A/B 费率套用到母代码，保持缺口 |
| 000060 | 国联安中证股债动态策略指数 | `no_eid_fund_specific_documents` | EID 按年 `FA/FB/FC` 检索均为 0 条基金层面文件；detail 页仅返回管理人近期全公司公告 |
| 000062 | 银华量化智慧动力灵活配置混合 | `no_eid_fund_specific_documents` | EID 仅 2019-07-06 剩余财产分配公告（inst 131603），无招募书/合同/年报/费率文件 |
| 020025 | 国泰中小板300成长ETF联接 | `no_eid_fund_specific_documents` | EID 按年检索为 0 条；detail 页仅返回管理人近期全公司公告 |
| 020029 | 国泰创利债券 | `no_eid_fund_specific_documents` | EID 按年检索为 0 条；同上 |
| 501003 | 长信量化优选混合 | `no_eid_fund_specific_documents` | EID 按年检索为 0 条；同上 |
| 501020 | 国泰中证国有企业改革指数 | `no_eid_fund_specific_documents` | EID 按年检索为 0 条；同上 |
| 501035 | 创金合信鼎鑫睿选定开混合 | `no_eid_fund_specific_documents` | EID 按年检索为 0 条；同上 |

- 探测证据落盘：`eid_doc_lists.json`（19 基金 detail 页全部文档）、`eid_fa_docs_all_19.json`（2005–2026 分年 `FA` 检索结果）、`eid_fb_fc_docs_7.json`（7 个无招募书基金 `FB/FC` 分年探测）、`initial_25fund_eid_probe.json`（W10 初始 25 个申购赎回+销售服务费并集基金探测）。未用 F10 摘要或第三方页面强行补齐。

## 3. 实现与 fail-closed 约束

- 新增 `app/fund/terminated_sales_service_backfill.py` 与 CLI `scripts/backfill_terminated_sales_service.py`（默认干跑；`--apply` 写库）：
  - 清单校验：研究标识、合法基金/份额代码、`fee_type=sales_service`、`is_annual=1`、`0<=rate<1`、`evidence_level=A`、`source=csrc.eid.official_pdf`、`source_url` 与 `eid_instance_id`/`announcement_id=CSRC-EID-*` 强一致；文档类型限定 `csrc_eid_prospectus_update`/`csrc_eid_fund_contract`/`csrc_eid_product_brief`；校验 PDF 字节数/页数/SHA256、提取文本 SHA256（基准目录内、防越界）、逐页 `quote_flat` 存在性（缺页标记即拒绝）；`detail.disclaimer` 必含“不构成正式投资建议”，`effective_from/effective_to` 必须为 null；
  - 计划（只读）：按份额代码解析 `share_class_id`，校验主基金代码一致、`lifecycle_status='terminated'`、该基金仅 1 个份额类别（多份额需额外类别映射，直接 fail-closed）；已有相同 sales_service 规则幂等跳过，冲突/缺失/非终止/多份额均 conflict；
  - 写入：`--apply` 先独立备份并校验备份 SHA=写前库 SHA、写前库与备份 `integrity_check=ok`、`foreign_key_check` 空；`BEGIN IMMEDIATE` 事务插入 `fund_fee_rules`（`tier_order=0`、`lower/upper_bound=NULL`、`holding_days_min/max=NULL`、`effective_from/to=NULL`、`announcement_id=CSRC-EID-*`）；写前二次检查冲突，异常回滚。
- 新增 `tests/test_w10_terminated_sales_service.py`（6 项）：真实清单与 20 份官方文档/条款校验、篡改与非法字段拒绝、干跑零写入+备份校验+插入 11 行+幂等、已有冲突 fail-closed 不覆盖、缺份额/主代码不符/非终止/多份额冲突、审计覆盖与 P2 优先级变化。未修改 schema/建表、未修改 `app/gates.py`。

## 4. 正式库写入结果（先备份、后事务）

1. **dry-run**（`w10_sales_service_plan_dryrun_2026-12-26.json`）：`status=ok`、`valid=true`、`planned_insert=11`、`skip_existing=0`、`conflict=0`。
2. **独立备份**：`data/backups/fund_agent.backup_w10_terminated_sales_service_20261226_170820.db`，SHA256 `252a0a5cbca137f1afc8fac61c9e8fe502fed384db7bb6927927404c70452629`（与 W9 后正式库一致）、414,224,384 字节、`integrity_check=ok`、`foreign_key_violations=0`。
3. **事务插入 11 行**（`w10_sales_service_apply_result_2026-12-26.json`）：`inserted_count=11`、`after_summary: planned_insert=0 / skip_existing=11 / conflict=0`。
4. **写入后库状态**（`db_state_final.json`）：
   - 414,281,728 字节、SHA256 `af178ff045edf41f142daacc4ad0d1abcb0f659c15816d9876f928063dd75e78`、`integrity_check=ok`、`foreign_key_violations=0`、表数 60；
   - `fund_fee_rules` 1,092→**1,103** 行；`sales_service` 行/份额 130→**141**（141 行/141 份额）；覆盖分布 terminated 44/63→**55/63**、unknown 86/86 保持；
   - 其余核心表行数未变：`fund_master=120`、`fund_share_classes=149`、`fund_nav_daily=312,998`（最新 `2026-12-25`）、`fund_holding_period_rules=12`、`fund_data_quality=34`、`trade_calendar=9,040`；管理费/托管费 149/149、申购 267 行/125 份额、赎回 397 行/125 份额不变；
   - 11 个目标行全部 `rate=0.0`、`rate_original=0.0`、`is_annual=1`、`tier_order=0`、`source=csrc.eid.official_pdf`、`evidence_level=A`、`announcement_id=CSRC-EID-*`、`source_url` 为 EID 链接、`fetched_at=manifest.generated_at`、`effective_from/to=NULL`；
   - 11 表内容指纹 `12e0f35f…`→`76ad50b2ab87e93b68bcebe5ad425a28b74d5fa3fcd8c0cfd111d2fd2638f6df`，仅 `fund_fee_rules` 表摘要变化（其余 10 表不变）；
   - 应用后幂等干跑（`w10_sales_service_idempotency_check_2026-12-26.json`）：`planned_insert=0`、`skip_existing=11`、`conflict=0`。
5. 仍缺 `sales_service` 的 8 份额：`000060, 000062, 000091, 020025, 020029, 501003, 501020, 501035`（与 manifest `residual_gaps` 一致）。

## 5. 审计与就绪度复检（as_of 2026-12-26）

- 数据覆盖审计（`audit_before_w10.*` 与 `audit_after_w10.*`）：
  - `gaps` 前后均仅 `portfolio_holdings_empty`（用户组合缺口）；
  - `fee_coverage.sales_service_classes` 130→**141**（总份额 149，覆盖 94.6%）；`purchase_redeem_both_classes` 125、管理/托管 149 不变；
  - `lifecycle_coverage.by_status.terminated`：份额 63、管理+托管 63、`sales_service_classes` 44→**55**、`sales_service_missing_classes` 19→**8**；unknown 侧 86/86 不变；holding_period 12/12 覆盖不变。
- 3B-46 优先级（`before_w10_priorities/` vs `after_w10_priorities/`）：P1=2（`fee:purchase_redeem_coverage` 24、`peer:reliability_blocked_low` 15 不变）；P2=2（`data:quality_non_ok` 5、`fee:sales_service_coverage` **19→8**）；P3=1（`audit:portfolio_holdings_empty`）；item_count=5 不变。
- 3B-47 正式就绪度（`before_w10_readiness/` vs `after_w10_readiness/`）：仍 `blocked` 4 项（`gates_open`、`validation_samples` 0/3、`data_completeness_p1` 2 项、`data_quality_non_ok` 5 条）；通过项：`nav_freshness`（滞后 1 天）、`stability_samples`（3/3）、`peer_reliability`（high 2/28，blocked 4/low 11/medium 11）；三门禁保持 `false / static_closed`，不宣称可正式投资。

## 6. 测试与证据

| 范围 | 结果 | 证据 |
| --- | --- | --- |
| W10 专项 `tests/test_w10_terminated_sales_service.py` | **6 passed in 17.51s** | 本次执行 |
| 应用后相关回归（26 文件：W10/W9/W8/W7/W6、3B-23/28/46/47、3B-16、基金数据层、3B-5.3.1、3B-6.0.1/6.0.2/6.1.0/6.1.1/6.1.2、3B-4.3/4.4、隔离守卫、3B-31/32/33/34/35 费用相关） | **491 passed, 1 warning in 160.27s (0:02:40)** | `reports/evidence/w10_terminated_sales_service_2026-12-26/related_tests.log` |
| 语法编译 `python -m compileall -q app scripts dashboard tests` | 退出码 0 | 本次执行 |

- 本步为数据治理维护，未跑约 24 分钟完整 pytest；正式收口前需补跑完整 pytest。

## 7. 文件清单

- 新增：`app/fund/terminated_sales_service_backfill.py`、`scripts/backfill_terminated_sales_service.py`、`tests/test_w10_terminated_sales_service.py`
- 新增证据：`reports/evidence/w10_terminated_sales_service_2026-12-26/`（`terminated_sales_service_evidence_2026-12-26.json`、`texts/` 22 份官方 PDF 提取文本、EID 探测与元数据 JSON、dry-run/apply/idempotency、前后审计/优先级/就绪度、`db_state_final.json`、`related_tests.log`）
- 正式库（gitignore）：`data/fund_agent.db` 备份后事务插入 11 条 `fund_fee_rules`（sales_service）；备份 `data/backups/fund_agent.backup_w10_terminated_sales_service_20261226_170820.db`
- 报告：`reports/w10_terminated_sales_service_official_backfill.md`；修改 `CHANGELOG.md`

## 8. 说明与后续

1. 销售服务费缺口从 19 降至 8；剩余 8 中 000091 为分级基金母代码/A、B 子份额类别映射问题，其余 7 只在 CSRC EID 无基金层面法律文件/定期报告，未取得官方证据前保持缺口，不用第三方摘要强行填 0。
2. 后续可在不绕过验证码/反爬的前提下：对 7 只无 EID 文件基金检索基金管理人官网历史法律文件；对 000091 单独确认母份额口径；再处理 P1 `fee:purchase_redeem_coverage` 的 24 个终止份额（17 基金）申购/赎回费缺口。
3. 三门禁保持关闭、`research_only=True`、`is_formal_advice=False`，不宣称可正式投资；其余缺口（P1 同类组 blocked/low 15、24 份额申赎费、P2 质量 5 条、验证样本 0/3）保持显式。
