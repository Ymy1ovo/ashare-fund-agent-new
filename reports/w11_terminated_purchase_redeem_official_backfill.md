# W11 终止份额申购/赎回费官方证据补录（CSRC EID 官方 PDF，5/24 终止份额）

- 执行日期：2026-12-28（Asia/Shanghai）
- 基线提交：`86fbb90`（W10：11 个终止份额销售服务费 CSRC EID 官方证据补录）
- 用户要求：“继续能做的部分吧”，延续已授权的数据治理与费用缺口补证；本轮针对 3B-46 P1 `fee:purchase_redeem_coverage` 的 24 个终止份额（17 只基金）申购/赎回费双覆盖缺口，使用 CSRC 资本市场统一信息披露平台（EID）官方披露 PDF 补录可证部分。
- 边界：独立备份、校验 SHA256/integrity/foreign_key_check 后事务插入；仅补官方证据可证、且申购+赎回双侧均可结构化的终止份额；不伪造数据、不无证据填 0、不推断历史生效区间；固定金额档位不伪造百分比行、只存 detail；未覆盖份额保持缺口；未修改 `app/gates.py`（三门禁保持 `false / static_closed`）；不宣称可正式投资；不触碰既有未跟踪 `reports/evidence/phase3B6_2_3_4_6_0/logs/_raw/` 与晨间流水线产物。

## 1. 官方证据来源与补录结果（5/24 份额）

- 延续 W10 的 CSRC EID 路径（`validate_fund.do` → `fund_detail_search.do` / 分年 `advanced_search_report.do` → `instance_show_pdf_id.do?instanceid=...`），对 17 只 PR 缺口基金逐一探测；本轮新下载 000022 官方招募说明书（instance 260395），复用 W10 已下载并校验的 000091/501033 招募说明书（instance 265817/131356），提取全文保存于 `reports/evidence/w11_terminated_purchase_redeem_2026-12-28/texts/`（PDF 字节数/页数/SHA256、文本 SHA256、逐页条款校验）。
- 补录 5 个终止份额（3 只基金，共 22 行 `fund_fee_rules`：11 行 purchase + 11 行 redemption），全部为 **A 级 / csrc.eid.official_pdf**、`is_annual=0`、`effective_from/to=NULL`：

| 份额代码 | 类别映射与官方证据 | 主文档（CSRC EID 官方 PDF） | 关键页 | 写入档位（rate 为小数） | 固定金额/特殊口径（仅 detail） |
| --- | --- | --- | --- | --- | --- |
| 000022 | A 类（前端收费）；EID 详情页净值日报标签“南方中债中期票据指数债券发起A(000022)”（`eid_detail_class_labels.json`） | 南方中票招募说明书（2017年第2号更新，inst **260395**，2017-12-08，143 页，1,407,979 B，`3bfd92528ade`） | p74、p75 | 申购：M<100万 0.005；100万≤M<500万 0.003。赎回：N<365 天 0.001；365≤N<730 天 0.0005；N≥730 天 0 | M≥500万 每笔 1000 元（p74）；1 年=365 天 |
| 000023 | C 类（计提销售服务费）；EID 详情页标签“南方中债中期票据指数债券发起C(000023)” | 同上（inst 260395） | p74、p75 | 申购：单档 rate 0（C 类不收申购费）。赎回：T<90 天 0.003；T≥90 天 0 | 无固定档位 |
| 000092 | 新双盈 A 子份额；招募书 p21 明确“新双盈A（基金代码：000092）”（`prospectus_share_code_mapping`） | 信诚新双盈分级债券更新招募说明书（2020年5月，inst **265817**，2020-05-28，87 页，919,946 B，`695e20a1b8b1`） | p21、p25、p26 | 申购：单档 rate 0；赎回：单档 rate 0 | 无固定档位 |
| 000093 | 新双盈 B 子份额；招募书 p21 明确“新双盈B（基金代码：000093）” | 同上（inst 265817） | p21、p25、p26 | 申购：M<100万 0.006；100万≤M<200万 0.004；200万≤M<500万 0.002。赎回：单档 rate 0 | M≥500万 每笔 1000 元（p25） |
| 501033 | 单一份额（未分级，LOF） | 银华惠安定期开放混合更新招募说明书（2019年第1号，inst **131356**，2019-04-26，131 页，3,562,322 B，`514ce754c251`） | p50、p51 | 申购（非养老金标准）：M<50万 0.015；50-100万 0.012；100-200万 0.010；200-500万 0.006。赎回：Y<7天 0.015；7-30天 0.0075；30-180天 0.005；Y≥180天 0 | 非养老金 M≥500万 每笔 1000 元；直销养老金客户专享档位 0.0045/0.0036/0.0030/0.0018（含 1000 元/笔）仅存 `detail.pension_rates` |

- 口径与限制（同步写入 manifest `limitations` 与每行 detail）：
  - 金额档位下限含、上限不含（`lower_inclusive=1, upper_inclusive=0`）；持有天数档位下限含、上限不含（`holding_days_min_inclusive=1, holding_days_max_inclusive=0`，末档 max=NULL）；rate 为小数（0.005=0.50%），`rate_original=rate`、`rate_platform/platform_name=NULL`；
  - 固定金额档位（M≥500万每笔 1000 元）因 `fund_fee_rules` 无固定金额字段且 `FeeTier.rate` 限定 `[0, 0.10]`，不写伪造百分比行，仅记录于各规则 `detail.fixed_fee_tiers` 并披露；M≥500万区间在回测费率匹配时可能无档位命中并 fail-closed，不应外推比例档位；
  - 501033 非养老金标准费率写入主档位，养老金专享优惠档位不重复写重叠行、仅记录 `detail.pension_rates`；招募书披露日 2019-04-26 晚于终止决议 2019-04-03，但内容截止日 2019-03-17（决议前），按终止前规则登记并披露；
  - 000022/000023 招募书正文未印代码，类别映射依赖 CSRC EID 基金详情页官方净值日报标签（基金详情页 `fund_detail_search.do?cFundCode=3392`，标签与来源保存于 `eid_detail_class_labels.json`）；000092/000093 由招募书 p21 募集段明确基金代码；
  - 所有规则不设 `effective_from/effective_to`（不推断历史生效区间）。

## 2. 未覆盖的 19 个终止份额（保持缺口，fail-closed）

| 份额代码 | 基金 | 原因 | 说明 |
| --- | --- | --- | --- |
| 000007 | 鹏华国有企业债债券型 | `eid_contract_no_specific_rates` | EID 仅有 2018 基金合同/托管协议（inst 203778）；合同仅称申赎费率由管理人决定并在招募说明书写明，无具体费率表；EID 无该基金招募说明书 |
| 000091 | 信诚新双盈分级债券（母代码） | `parent_share_code_not_separately_specified` | 招募书仅按新双盈 A（000092）/B（000093）披露费率；000091 母份额库内净值恒 1.0，未单列费率，未回填（子份额已补录） |
| 501055 | 财通多策略福佑定开混合发起式 | `redemption_depends_on_closed_period_calendar` | 招募书 p69-p70 申购费率可解析（M<100万1.50%、100-300万1.00%、300-500万0.50%、≥500万每笔1000元），但赎回费仅分“持有不满一个封闭期1.50% / 持有满一个封闭期0”，封闭期+开放期=18个月且开放期5-20工作日，非固定天数；为保证双侧原子覆盖且不近似错误，本轮不写入 501055 |
| 000026 / 000027 | 泰达宏利信用合利定开债 | `no_eid_fund_specific_documents` | EID 分年 FA 检索 0 条 |
| 000050 / 000052 | 长盛纯债债券 | `no_eid_fund_specific_documents` | EID 分年 FA 检索 0 条 |
| 000060 | 国联安中证股债动态策略指数 | `no_eid_fund_specific_documents` | W10 已探测 EID FA/FB/FC 均 0 条 |
| 000062 | 银华量化智慧动力灵活配置混合 | `no_eid_fund_specific_documents` | EID 仅 2019-07-06 剩余财产分配公告，无招募书/合同/费率文件 |
| 020025 | 国泰中小板300成长ETF联接 | `no_eid_fund_specific_documents` | W10 已探测 EID FA/FB/FC 均 0 条 |
| 020027 / 020028 | 国泰信用债券 | `no_eid_fund_specific_documents` | EID 分年 FA 检索 0 条 |
| 020029 | 国泰创利债券 | `no_eid_fund_specific_documents` | W10 已探测 EID FA/FB/FC 均 0 条 |
| 020035 / 020036 | 国泰上证5年期国债ETF联接 | `no_eid_fund_specific_documents` | EID 分年 FA 检索 0 条 |
| 240021 | 华宝兴业活期通货币 | `no_eid_fund_specific_documents` | EID 分年 FA 检索 0 条 |
| 501003 | 长信量化优选混合 | `no_eid_fund_specific_documents` | W10 已探测 EID FA/FB/FC 均 0 条 |
| 501020 | 国泰中证国有企业改革指数 | `no_eid_fund_specific_documents` | W10 已探测 EID FA/FB/FC 均 0 条 |
| 501035 | 创金合信鼎鑫睿选定开混合 | `no_eid_fund_specific_documents` | W10 已探测 EID FA/FB/FC 均 0 条 |

- 探测证据落盘：`w11_eid_fa_docs_extra.json`（6 个额外基金的 EID 分年 FA 文档清单：000022 20 条、其余 5 只均为 0 条）、`eid_000022_probe.json`（000022 招募书元数据）、`eid_detail_class_labels.json`（000022/000023 与 000091/000092/000093 的 EID 详情页标签与来源 URL）。

## 3. 实现与 fail-closed 约束

- 新增 `app/fund/terminated_purchase_redeem_backfill.py` 与 CLI `scripts/backfill_terminated_purchase_redeem_fees.py`（默认干跑；`--apply` 写库）：
  - 清单校验：研究标识、基金/份额代码、`source=csrc.eid.official_pdf`、`evidence_level=A`、EID URL/instance/announcement_id 强一致；文档 PDF/文本 SHA256、逐页 `quote_flat` 校验；`detail.disclaimer` 必含“不构成正式投资建议”，`effective_from/to` 必须为 null；
  - 档位校验：每条规则必须同时含非空 `purchase_tiers` 与 `redemption_tiers`（双侧原子写入）；`tier_order` 连续从 0 开始；申购档首档 lower=0、相邻档位首尾衔接、仅末档允许 upper=null、rate∈[0,0.10]；赎回档首档 min=0、相邻天数衔接、仅末档允许 max=null、rate∈[0,0.10]；若申购末档 upper_bound 有限，必须在 `detail.fixed_fee_tiers` 中存在 `lower_bound==末档 upper` 的固定金额档位说明（防止静默丢失档位）；
  - 类别映射校验：`class_mapping` 支持 `eid_detail_daily_nav_label`（要求 `evidence_file` 在基准目录内且含 quote）与 `prospectus_share_code_mapping`（要求 `evidence_doc_label` 匹配规则文档且 quote 出现在该文档 quotes）；`plan` 阶段对多份额基金强制要求 class_mapping；
  - 计划（只读）：按份额解析 share_class_id，校验主基金代码、`lifecycle_status='terminated'`、多份额映射；已有 purchase+redemption 行且与期望完全一致则幂等跳过；部分已有/任一冲突/缺份额/非终止/多份额缺映射均 conflict，不覆盖历史值；
  - 写入：`--apply` 先独立备份并校验备份 SHA=写前库 SHA、写前库与备份 `integrity_check=ok`、`foreign_key_check` 空；`BEGIN IMMEDIATE` 事务写入 22 行，写前二次检查目标份额不存在 purchase/redemption 行，异常回滚。
- 新增 `tests/test_w11_terminated_purchase_redeem.py`（6 项）：真实清单与 3 份官方文档/22 行档位校验、30 余项篡改与非法档位/固定档位/类别映射拒绝、干跑零写入+备份校验+22 行写入+幂等、既有冲突 fail-closed 不覆盖、缺份额/主代码不符/非终止/部分已有/多份额缺映射冲突、覆盖审计与 P1 优先级变化。未修改 schema/建表、未修改 `app/gates.py`。

## 4. 正式库写入结果（先备份、后事务）

1. **dry-run**（`w11_purchase_redeem_plan_dryrun_2026-12-28.json`）：`status=ok`、`valid=true`、`planned_insert_shares=5`、`planned_insert_rows=22`、`conflict=0`。
2. **独立备份**：`data/backups/fund_agent.backup_w11_terminated_purchase_redeem_20261228_091838.db`，SHA256 `af178ff045edf41f142daacc4ad0d1abcb0f659c15816d9876f928063dd75e78`（与 W10 后正式库一致）、414,281,728 字节、`integrity_check=ok`、`foreign_key_violations=0`。
3. **事务插入 5 份额/22 行**（`w11_purchase_redeem_apply_result_2026-12-28.json`）：`inserted_shares=5`、`inserted_rows=22`、`after_summary: planned_insert=0 / skip_existing_shares=5 / skip_existing_rows=22 / conflict=0`。
4. **写入后库状态**（`db_state_final.json`）：
   - 414,437,376 字节、SHA256 `4e0ece664a7e0dd50ba4ca702da350b2cf1bc6c9d4bc5f9654374830befc0c06`、`integrity_check=ok`、`foreign_key_violations=0`、表数 60；
   - `fund_fee_rules` 1,103→**1,125** 行；`purchase` 267 行/125 份额→**278 行/130 份额**；`redemption` 397 行/125 份额→**408 行/130 份额**；其中新增 A 级 `csrc.eid.official_pdf` purchase 11 行/5 份额、redemption 11 行/5 份额；原 F10 C 级 267/397 行未被触碰；
   - `management` 149、`custody` 149、`sales_service` 141 均不变；目标行明细：000022 2 purchase+3 redemption、000023 1+2、000092 1+1、000093 3+1、501033 4+4；
   - 其余核心表行数未变：`fund_master=120`、`fund_share_classes=149`、`fund_nav_daily=312,998`（最新 `2026-12-25`）、`fund_holding_period_rules=12`、`fund_data_quality=34`、`trade_calendar=9,040`；
   - 11 表内容指纹 `76ad50b2…`→`f76ec764591b1f0a416e973833f38799fe13864f915f893222afaaaef0ca4129`，仅 `fund_fee_rules` 表摘要变化；
   - 应用后幂等干跑（`w11_purchase_redeem_idempotency_check_2026-12-28.json`）：`planned_insert_shares=0`、`skip_existing_shares=5`、`skip_existing_rows=22`、`conflict=0`。

## 5. 审计与就绪度复检（as_of 2026-12-28）

- 数据覆盖审计（`audit_before_w11.*` 与 `audit_after_w11.*`）：
  - `gaps` 前后均仅 `portfolio_holdings_empty`（用户组合缺口）；
  - `fee_coverage.purchase_classes` 125→**130**、`redemption_classes` 125→**130**、`purchase_redeem_both_classes` 125→**130**（总份额 149，双覆盖缺 24→**19**）；管理/托管 149、`sales_service_classes=141` 不变；
  - 终止份额销售服务费覆盖 55/63、缺 8 不变；holding_period 12/12 覆盖不变。
- 3B-46 优先级（`before_w11_priorities/` vs `after_w11_priorities/`）：P1 `fee:purchase_redeem_coverage` **24→19**（19/149≈12.8% 仍 P1）、`peer:reliability_blocked_low` 15 不变；P2 `data:quality_non_ok` 5、`fee:sales_service_coverage` 8 不变；P3 `audit:portfolio_holdings_empty`；P1=2/P2=2/P3=1、item_count=5 不变。
- 3B-47 正式就绪度（`before_w11_readiness/` vs `after_w11_readiness/`）：仍 `blocked` 4 项（`gates_open`、`validation_samples` 0/3、`data_completeness_p1` 2 项、`data_quality_non_ok` 5 条）；通过项：`nav_freshness`（滞后 3 天，截至 2026-12-25，as_of 2026-12-28 ≤5 天）、`stability_samples` 3/3、`peer_reliability` high 2/28；三门禁保持 `false / static_closed`，不宣称可正式投资。

## 6. 测试与证据

| 范围 | 结果 | 证据 |
| --- | --- | --- |
| W11 专项 `tests/test_w11_terminated_purchase_redeem.py` | **6 passed in 18.19s** | 本次执行 |
| 应用后相关回归（27 文件：W11/W10/W9/W8/W7/W6、3B-23/28/46/47、3B-16、基金数据层、3B-5.3.1、3B-6.0.1/6.0.2/6.1.0/6.1.1/6.1.2、3B-4.3/4.4、隔离守卫、3B-31/32/33/34/35 费用相关） | **497 passed, 1 warning in 158.26s (0:02:38)** | `reports/evidence/w11_terminated_purchase_redeem_2026-12-28/related_tests.log` |
| 语法编译 `python -m compileall -q app scripts dashboard tests` | 退出码 0 | 本次执行 |

- 本步为数据治理维护，未跑约 24 分钟完整 pytest；正式收口前需补跑完整 pytest。

## 7. 文件清单

- 新增：`app/fund/terminated_purchase_redeem_backfill.py`、`scripts/backfill_terminated_purchase_redeem_fees.py`、`tests/test_w11_terminated_purchase_redeem.py`
- 新增证据：`reports/evidence/w11_terminated_purchase_redeem_2026-12-28/`（`terminated_purchase_redeem_evidence_2026-12-28.json`、`texts/` 3 份官方 PDF 提取文本、W11 探测与类别映射 JSON、dry-run/apply/idempotency、前后审计/优先级/就绪度、`db_state_final.json`、`related_tests.log`）
- 正式库（gitignore）：`data/fund_agent.db` 备份后事务插入 22 条 `fund_fee_rules`（purchase/redemption）；备份 `data/backups/fund_agent.backup_w11_terminated_purchase_redeem_20261228_091838.db`
- 报告：`reports/w11_terminated_purchase_redeem_official_backfill.md`；修改 `CHANGELOG.md`

## 8. 说明与后续

1. 申购/赎回双覆盖缺口 24→19；剩余 19 中 000007（合同无具体费率）、000091（分级母代码）与 11 只无 EID 文件基金（16 份额）在现有官方 EID 路径下不可证；501055 赎回费依赖实际封闭期日历（非固定天数），不近似、留待 schema 支持封闭期口径或另取得可结构化官方说明后再处理。
2. 后续可做：对 11 只无 EID 文件基金尝试管理人官网历史法律文件（不绕反爬）；对 501055 评估封闭期天数口径；其余缺口（P1 同类组 blocked/low 15、P2 销售服务费 8、质量 5 条、验证样本 0/3）保持显式；正式收口前补跑完整 pytest。
3. 三门禁保持关闭、`research_only=True`、`is_formal_advice=False`，不宣称可正式投资。
