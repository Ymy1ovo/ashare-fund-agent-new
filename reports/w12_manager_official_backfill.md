# W12 剩余终止份额费用缺口管理人官网历史法律文件补录（A 级，10 份额 55 行 + 3 份额销售服务费 0.0）

- 执行日期：2026-12-28（Asia/Shanghai）
- 基线提交：`2a314fd`（W11：5 个终止份额申购/赎回费 CSRC EID 官方证据补录）
- 用户要求：“继续”，延续已授权的数据治理与费用缺口补证；本轮针对 W11 后剩余 19 个申购/赎回双覆盖缺口份额（000007、000091、501055 与 11 只无 EID 文件基金的 16 份额）及 8 个销售服务费缺口份额，回源基金管理人官网公开历史法律文件 PDF 补录可证部分。
- 边界：官方基金管理人网站公开 PDF（长盛/鹏华/国联安/国泰 4 家，7 份招募说明书），不绕验证码/WAF/请求签名反爬；独立备份并校验 SHA256/integrity/foreign_key_check 后事务插入；仅补官方证据可证且申购+赎回双侧均可结构化的终止份额；不伪造数据、不无证据填 0、不推断历史生效区间；固定金额/养老金/场内差异仅存 detail；未覆盖份额保持缺口；未修改 `app/gates.py`（三门禁保持 `false / static_closed`）；不宣称可正式投资；不触碰既有未跟踪 `reports/evidence/phase3B6_2_3_4_6_0/logs/_raw/` 与晨间流水线产物。

## 1. 管理人官网探测结果（4 家成功、7 份官方 PDF、10 份额）

- 来源与落盘清单（PDF/文本 SHA256、页数、字节数、逐页条款校验见主 manifest；提取全文保存于 `reports/evidence/w12_manager_official_2026-12-28/texts/`）：

| 文档标签 | 管理人 | 日期 | 标题 | 页数 | 字节 | PDF SHA256 前缀 | 文本 SHA256 前缀 | 来源 URL |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 000050_prospectus_2017-04-26_csfunds | 长盛基金 | 2017-04-26 | 长盛纯债债券型证券投资基金招募说明书更新 | 124 | 1,551,329 | `a34a6a917b28` | `60bb42331b5f` | `https://www.csfunds.com.cn/upload/resources/file/2017/04/26/65024.pdf` |
| 000007_prospectus_2018-04-20_phfund | 鹏华基金 | 2018-04-20 | 鹏华国有企业债债券型证券投资基金更新的招募说明书 | 102 | 584,193 | `a89392c19b55` | `d87b65ae9e41` | `https://www.phfund.com.cn/common/resource/annc/20180420/20180420090014.pdf` |
| 000060_prospectus_2017-02-08_cpicfunds | 国联安基金 | 2017-02-08 | 国联安中证股债动态策略指数证券投资基金招募说明书（更新） | 132 | 738,242 | `6957f409278c` | `08b23ffd3cee` | `https://www.cpicfunds.com/webimages/upload2012/2017/08/01/164653911_268_a883dcea-84d8-38a0-a308-aa7ef2edc56d.pdf` |
| 020027_prospectus_2018-03-15_gtfund | 国泰基金 | 2018-03-15 | 国泰信用债券型证券投资基金更新招募说明书（2018年第一号） | 111 | 881,454 | `419bc43367af` | `bdd1aeb93fe9` | `https://st.gtfund.com/report/2018/03/.../20180316...pdf` |
| 020029_prospectus_2017-08-14_gtfund | 国泰基金 | 2017-08-14 | 国泰创利债券型证券投资基金更新招募说明书（2017年第一号） | 101 | 802,455 | `d140cc2715dc` | `44a01521f6fa` | `http://www.gtfund.com/upload/pdf/2017-08-14-092951-...pdf` |
| 020035_prospectus_2018-04-19_gtfund | 国泰基金 | 2018-04-19 | 国泰上证5年期国债ETF联接基金更新招募说明书（2018年第一号） | 112 | 818,738 | `38558d2cc957` | `ef2de90ae6e5` | `https://st.gtfund.com/report/2018/04/.../20180420...pdf` |
| 501020_prospectus_2017-11-13_gtfund | 国泰基金 | 2017-11-13 | 国泰中证国有企业改革指数证券投资基金（LOF）更新招募说明书（2017年第一号） | 108 | 780,563 | `5cd13bd27199` | `198081f4465a` | `http://www.gtfund.com/upload/pdf/2017-11-13-091737-...pdf` |

- 官网检索路径（未绕反爬）：
  - 长盛基金官网公告检索 API（`loadDt`，`CatalogID=995`）检索“长盛纯债”得到 68 条去重历史公告，命中 2017-04-26 更新招募说明书（文章 ID 121965，PDF 65024）；证据 `changsheng_000050_announcements.json`、`changsheng_000050_prospectus_meta.json`。
  - 鹏华基金官网信息披露检索 000007 得到 2018-04-20 更新招募说明书。
  - 国联安/国联基金官网产品页 `/product/000060/index.shtml` 法律文件/基金公告列表得到 2017-02-08 更新招募说明书。
  - 国泰基金官网（e.gtfund.com 搜索/公告页）得到 020027、020029、020035、501020 四份更新招募说明书 PDF；文件落盘于 `st.gtfund.com` / `www.gtfund.com`，两域名均纳入白名单。
  - 元数据明细见 `manager_sources_batch2.json`；多份额类别映射见 `eid_detail_class_labels_w12_all.json`（CSRC EID 详情页净值日报官方标签：000050 A / 000052 C、020027 A / 020028 C、020035 A / 020036 C；单一份额基金无类别拆分）。
- 已探测但不写库（不绕反爬、不无证据填 0）：
  - 华宝 240021：官方 2015-07-02 更新招募说明书（111 页，1,490,047 B，`829b9ebd3a0c`）显示 A/T 按持有时间动态升级、T 类不开放申购（仅开放赎回）；DB 仅收录 240021（T 类，销售服务费 0.01%），无独立申购档位。不把“不开放申购”误记为 0 费率，跳过；提取文本保留于 `texts/240021_prospectus_2015-07-02_fsfund.txt` 作为探测留档，未加入 manifest。
  - 长信 501003：浏览器可见官网 2018-05-11 更新招募说明书 URL，但直接下载返回 HTTP 403 Forbidden（产品页亦 403/406），未取得原文，不写库。
  - 创金合信 501035：官网检索到的招募书/合同/年报均为 `.doc/.docx`（非 PDF），不在本轮 PDF 证据口径内，不写库。
  - 银华 000062 官网连续 HTTP 521；宏利 000026/000027 官网 412/WAF 挑战（浏览器仅见空白/返回首页）；国泰 020025 官网全站检索/公告下拉/报告页未找到联接基金历史法律文件；均未绕过，保持缺口。

## 2. 申购/赎回费补录结果（10 份额 / 55 行，全 A 级）

- 写入 10 个终止份额、3 只基金 7 份招募说明书，共 **55 行** `fund_fee_rules`（23 行 purchase + 32 行 redemption），全部 `evidence_level=A`、`is_annual=0`、`effective_from/to=NULL`、`rate_original=rate`、`rate_platform/platform_name=NULL`：

| 份额代码 | 类别映射与官方文档 | 关键页 | 申购主档位（rate 为小数） | 赎回主档位（持有天数下限含、上限不含） | 固定金额/养老金/特殊口径（仅 detail） | 行数 |
| --- | --- | --- | --- | --- | --- | --- |
| 000050 | A 类（EID 净值日报：长盛纯债债券A(000050)）；长盛 2017-04-26，文章 121965 / PDF 65024，`a34a6a917b28` | p57–59 | 0.008（<50万）；0.005（50–200万）；0.003（200–500万） | 0.001（<365天）；0.0005（365–730天）；0（≥730天；1年/2年按365/730天近似） | M≥500万每笔1000元；养老金专享 0.24%/0.15%/0.09%+1000元仅存 `detail.pension_rates` | 6（3+3） |
| 000052 | C 类（EID 净值日报：长盛纯债债券C(000052)）；同上文档 | p57–59 | 单档 0（C 类不收申购费） | 0.003（<30日）；0（≥30日） | 无固定档位 | 3（1+2） |
| 000007 | 单一份额（未分级）；鹏华 2018-04-20，`a89392c19b55` | p44–45 | 0.008（<100万）；0.004（100–500万） | 0.015（<7天）；0.0075（7–30天）；0.005（30–90天/3个月）；0.003（90–180天/6个月）；0.001（180–730天/2年）；0（≥730天） | 500万≤M每笔1000元；直销养老金 0.32%/0.12%+1000元仅存 `detail.pension_rates`；月/年按30/90/180/730天近似 | 8（2+6） |
| 000060 | 单一份额（未分级）；国联安 2017-02-08，`6957f409278c` | p43、p75 | 0.015（<100万）；0.007（100–500万） | 0.005（<365天/1年）；0.003（365–730天/2年）；0（≥730天；按365/730天近似） | 500万(含)以上每笔1000元；网上直销优惠以公告为准不写入主档位 | 5（2+3） |
| 020027 | A 类（EID 净值日报：国泰信用债券A类(020027)）；国泰 2018-03-15，`419bc43367af` | p49–50 | 0.008（<50万）；0.005（50–200万）；0.003（200–500万） | 0.001（<365天）；0.0005（365–730天）；0（≥730天；招募书明示1年=365日、2年=730日） | M≥500万每笔1000元；养老金专享 0.32%/0.15%/0.06%+1000元仅存 `detail.pension_rates` | 6（3+3） |
| 020028 | C 类（EID 净值日报：国泰信用债券C类(020028)）；同上文档 | p49–50 | 单档 0 | 0.001（<30天）；0（≥30天） | 无固定档位 | 3（1+2） |
| 020029 | 单一份额（未分级）；国泰 2017-08-14，`d140cc2715dc` | p47–48、p67 | 0.008（<100万）；0.005（100–200万）；0.003（200–500万） | 0.001（<30日）；0.0005（30–180日）；0（≥180日） | 500万≤M每笔1000元；养老金 0.32%/0.15%/0.06%+1000元仅存 `detail.pension_rates`；p48 注“原国泰6个月短期理财份额转型后无赎回费”存 `detail.legacy_note` | 6（3+3） |
| 020035 | A 类（EID 净值日报：国泰上证5年期国债ETF联接A(020035)）；国泰 2018-04-19，`38558d2cc957` | p46–47 | 0.005（<50万）；0.004（50–100万）；0.003（100–200万）；0.0015（200–500万） | 0.015（<7日）；0.001（7–365日）；0.0005（365–730日）；0（≥730日） | M≥500万每笔1000元；1年=365日、2年=730日 | 8（4+4） |
| 020036 | C 类（EID 净值日报：国泰上证5年期国债ETF联接C(020036)）；同上文档 | p46–47 | 单档 0 | 0.015（<7日）；0.001（7–30日）；0（≥30日） | 无固定档位 | 4（1+3） |
| 501020 | 单一份额（未分级；LOF）；国泰 2017-11-13，`5cd13bd27199` | p42–43、p65 | 0.012（<50万）；0.008（50–100万）；0.005（100–500万）（场外） | 0.005（<365日）；0.0025（365–730日）；0（≥730日）（场外） | M≥500万每笔1,000元；`detail.venue_note` 披露场内申购 0 费用、场内赎回固定 0.50% 不按持有期，主档位取场外标准费率 | 6（3+3） |

- 新增 A 级来源行分布：`csfunds.com.cn.official_pdf` purchase 4 / redemption 5（2 份额）；`phfund.com.cn.official_pdf` 2/6（1 份额）；`cpicfunds.com.official_pdf` 2/3（1 份额）；`gtfund.com.official_pdf` 15/18（6 份额）。
- 口径与限制（同步写入 manifest `limitations` 与每行 detail）：
  - 金额档位下限含、上限不含（`lower_inclusive=1, upper_inclusive=0`）；持有天数档位下限含、上限不含（`holding_days_min_inclusive=1, holding_days_max_inclusive=0`，末档 max=NULL）；rate 为小数（0.008=0.80%）；
  - 固定金额档位（每笔 1000 元）因 `fund_fee_rules` 无固定金额字段且 `FeeTier.rate` 限定 `[0, 0.10]`，不伪造百分比行，仅记录于 `detail.fixed_fee_tiers` 并在 detail 披露；M≥固定门槛区间回测匹配时可能无档位命中并 fail-closed，不外推比例档位；
  - 养老金客户专享申购档位不重复写重叠行，仅记录 `detail.pension_rates`；020029 历史转型份额免赎回费仅记录 `detail.legacy_note`；501020 场内外差异仅记录 `detail.venue_note`；
  - 招募书以月/年表述且未明示日折算的边界（000007 的 3个月/6个月/2年；000050 的 1年/2年；000060 的 1年/2年）按 1个月=30天、3个月=90天、6个月=180天、1年=365天、2年=730天近似并逐条 note/detail/报告披露（与 W7/W11 口径一致）；020027/020035/020036 招募书明示 1年=365日、2年=730日；
  - 多份额类别映射由 CSRC EID 详情页净值日报官方标签确认（`eid_detail_class_labels_w12_all.json`），不跨份额类别泛化；所有规则不设 `effective_from/effective_to`（不推断历史生效区间）。

## 3. 销售服务费补录（3 份额，rate=0.0，A 级）

- 复用 W8 既有模块 `app/fund/sales_service_backfill.py` 与 CLI `scripts/backfill_sales_service_fees.py`（清单 `w12_sales_service_evidence_2026-12-28.json`，备份前缀 `fund_agent.backup_w12_manager_sales_service`），写入 3 个单一份额终止基金，全部 `is_annual=1`、`rate=0.0`、`evidence_level=A`、`effective_from/to=NULL`：

| 份额代码 | 基金 | 官方证据文档与页 | 证据口径 | basis |
| --- | --- | --- | --- | --- |
| 000060 | 国联安中证股债动态策略指数 | 招募书 2017-02-08 p75 基金费用种类 11 项：第 10 项仅载明“在中国证监会规定允许的前提下，本基金可以从基金财产中计提销售服务费，具体计提方法、计提标准在招募说明书或相关公告中载明”，未列现行费率 | 按现行不收取（0）登记并披露未来可增设限制 | `prospectus_fee_types_future_sales_service_no_current_rate` |
| 020029 | 国泰创利债券 | 招募书 2017-08-14 p67 基金费用种类 9 项不含销售服务费 | 费用种类排除，计提章节无销售服务费条款 | `prospectus_fee_types_exclusion` |
| 501020 | 国泰中证国有企业改革指数（LOF） | 招募书 2017-11-13 p65 基金费用种类 11 项（含上市费/年费、指数许可使用费、仲裁费）不含销售服务费 | 费用种类排除，计提章节无销售服务费条款 | `prospectus_fee_types_exclusion` |

- 均按单一份额基金登记，不将 0 费率泛化至其他份额类别。

## 4. 未覆盖的剩余缺口（保持缺口，fail-closed）

- 申购/赎回双覆盖缺口 19→**9** 份额（全部终止份额）：

| 份额代码 | 基金 | 原因代码 | 说明 |
| --- | --- | --- | --- |
| 000026 / 000027 | 泰达宏利信用合利定期开放债券 | `manager_site_blocked_waf` | 宏利基金官网 412/WAF 挑战，浏览器仅见空白/返回首页，未取得官方 PDF |
| 000062 | 银华量化智慧动力灵活配置混合 | `manager_site_blocked_521` | 银华基金官网连续返回 HTTP 521，站点不可达/拦截 |
| 000091 | 信诚新双盈分级债券（母代码） | `parent_share_code_not_separately_specified` | 子份额 000092/000093 已补录，母代码未单列费率 |
| 020025 | 国泰中小板300成长ETF联接 | `manager_site_not_found` | 国泰基金官网全站检索/公告下拉/报告页均未找到联接基金历史法律文件 |
| 240021 | 华宝兴业活期通货币 | `t_class_not_open_for_subscription` | A/T 按持有时间动态升级；T 类（240021，销售服务费 0.01%）不开放申购、仅开放赎回，无独立申购费档；不把“不开放申购”记为 0 费率 |
| 501003 | 长信量化优选混合 | `manager_pdf_download_blocked_403` | 官网产品页与更新招募说明书 URL 直接下载返回 HTTP 403/406，未取得原文 |
| 501035 | 创金合信鼎鑫睿选定开混合 | `manager_docs_not_pdf` | 官网仅提供 `.doc/.docx` 历史文件，无 PDF，不在本轮 PDF 证据口径内 |
| 501055 | 财通多策略福佑定开混合发起式 | `redemption_depends_on_closed_period_calendar` | 赎回费按“持有不满/满一个封闭期”，封闭期+开放期=18个月且开放期 5-20 工作日，非固定天数，不近似 |

- 销售服务费缺口 8→**5** 份额：000062、000091、020025、501003、501035（原因同上表）。

## 5. 实现与 fail-closed 约束

- 新增 `app/fund/manager_fee_backfill.py` 与 CLI `scripts/backfill_manager_fees.py`（默认干跑；`--apply --out`；默认清单 W12，备份前缀 `fund_agent.backup_w12_manager_official_fees`）：
  - 白名单官方管理人域名：`csfunds.com.cn.official_pdf`→`www.csfunds.com.cn`、`phfund.com.cn.official_pdf`→`www.phfund.com.cn`、`cpicfunds.com.official_pdf`→`www.cpicfunds.com`、`gtfund.com.official_pdf`→`www.gtfund.com`/`st.gtfund.com`、`fsfund.com.official_pdf`→`www.fsfund.com`；manifest `allowed_sources` 与已知白名单必须一致，未知来源或域名不符拒绝；
  - 复用 W11 档位连续性/固定档位披露/类别映射校验 helpers；校验文档 PDF SHA256、提取文本 SHA256 与逐页 `quote_flat` 出现在提取文本对应页；每份额必须同时含非空 `purchase_tiers` 与 `redemption_tiers`（双侧原子写入），档位 `tier_order` 连续、首档从 0 开始、相邻档位首尾衔接、末档允许无上限、rate∈[0,0.10]；申购末档 upper 有限时必须在 `detail.fixed_fee_tiers` 披露对应固定金额档位；
  - 计划（只读）：按份额解析 `share_class_id`，校验主基金代码、`lifecycle_status='terminated'`、多份额强制 `class_mapping`；已有 purchase+redemption 行且与期望完全一致则幂等跳过；部分已有/任一冲突/缺份额/非终止/多份额缺映射均 conflict，不覆盖历史值；
  - 写入：`--apply` 先独立备份并校验备份 SHA=写前库 SHA、写前库与备份 `integrity_check=ok`、`foreign_key_check` 空；`BEGIN IMMEDIATE` 事务插入，写前二次检查目标份额不存在 purchase/redemption 行，异常回滚；
  - 销售服务费 3 条复用 W8 既有 `sales_service_backfill` 模块与 CLI（同样独立备份、校验、事务、幂等、冲突 fail-closed）；
  - 未修改 schema/建表、未修改 `app/gates.py`。
- 新增 `tests/test_w12_manager_fees.py`（7 项）：真实清单 10 份额/55 行 + 3 项销售服务费 manifest 校验；篡改/非法档位/固定档位缺失/类别映射/非白名单来源拒绝；干跑零写入+备份校验+55 行写入+幂等；销售服务费 W8 清单 apply 幂等；既有冲突 fail-closed 不覆盖；缺份额/主代码不符/非终止/部分已有/多份额缺映射冲突；覆盖审计与优先级变化（19→9、8→5、P1 2→1、PR 降 P2）。

## 6. 正式库两步写入结果（先备份、后事务）

1. **PR dry-run**（`w12_manager_fee_plan_dryrun_2026-12-28.json`）：`status=ok`、`valid=true`、`planned_insert_shares=10`、`planned_insert_rows=55`（23 purchase + 32 redemption）、`conflict=0`。
2. **PR 独立备份**：`data/backups/fund_agent.backup_w12_manager_official_fees_20261228_105137.db`，SHA256 `4e0ece664a7e0dd50ba4ca702da350b2cf1bc6c9d4bc5f9654374830befc0c06`（与 W11 最终库一致）、414,437,376 字节、`integrity_check=ok`、`foreign_key_violations=0`、表数 60、`fund_fee_rules=1,125`。
3. **PR 事务插入 10 份额/55 行**（`w12_manager_fee_apply_result_2026-12-28.json`）：`inserted_shares=10`、`inserted_rows=55`；写后库 SHA256 `a280ad6be93ed601a1f20667898939d6577bf7dd7d1f1635e61dc1f3ae40ae09`、414,892,032 字节、`integrity_check=ok`、`foreign_key_violations=0`；after_summary `planned_insert=0 / skip_existing_shares=10 / skip_existing_rows=55 / conflict=0`。
4. **销售服务费 dry-run**（`w12_manager_sales_service_plan_dryrun_2026-12-28.json`）：`planned_insert=3`、`skip_existing=0`、`conflict=0`。
5. **销售服务费独立备份**：`data/backups/fund_agent.backup_w12_manager_sales_service_20261228_105205.db`，SHA256 `a280ad6b…`（与 PR 后库一致）、414,892,032 字节、`integrity_check=ok`。
6. **销售服务费事务插入 3 行**（`w12_manager_sales_service_apply_result_2026-12-28.json`）：`inserted_count=3`；写后库 SHA256 `1f181323d255332b900747633997bdf8e673f47800f133b109f86e2aa4c1bf2e`、414,912,512 字节、`integrity_check=ok`、`foreign_key_violations=0`；after_summary `planned_insert=0 / skip_existing=3 / conflict=0`。
7. **写入后库状态**（`db_state_final.json`）：
   - 414,912,512 字节、SHA256 `1f181323d255332b900747633997bdf8e673f47800f133b109f86e2aa4c1bf2e`、`integrity_check=ok`、`foreign_key_violations=0`、表数 60；
   - `fund_fee_rules` 1,125→**1,183**（+55 PR +3 SS）：`purchase` 278 行/130 份额→**301 行/140 份额**；`redemption` 408 行/130 份额→**440 行/140 份额**；`sales_service` 141 行/141 份额→**144 行/144 份额**；`management` 149、`custody` 149 不变；
   - A 级新增来源：`csfunds.com.cn.official_pdf` purchase 4 / redemption 5（2 份额）；`phfund.com.cn.official_pdf` 2/6（1 份额）；`cpicfunds.com.official_pdf` 2/3（1 份额）与 sales_service 1（000060）；`gtfund.com.official_pdf` 15/18（6 份额）与 sales_service 2（020029/501020）；原 `csrc.eid.official_pdf` purchase 11/redemption 11（5 份额）与原 F10 C 级 267/397 行未被触碰；
   - 目标行数：000050 6、000052 3、000007 8、000060 5、020027 6、020028 3、020029 6、020035 8、020036 4、501020 6（合计 55 行）+ sales_service 3 行（000060/020029/501020）；
   - 其余核心表行数未变：`fund_master=120`、`fund_share_classes=149`、`fund_nav_daily=312,998`（最新 `2026-12-25`）、`fund_holding_period_rules=12`、`fund_data_quality=34`、`trade_calendar=9,040`；
   - 11 表内容指纹 `f76ec764…`→`ac0815936cff953e6d86c0c7595a38ffc2874e9279dcd5402c45473968ece312`，仅 `fund_fee_rules` 表摘要变化；
   - 应用后幂等复跑：PR `planned_insert_shares=0 / skip_existing_shares=10 / skip_existing_rows=55 / conflict=0`（`w12_manager_fee_idempotency_check_2026-12-28.json`）；SS `planned_insert=0 / skip_existing=3 / conflict=0`（`w12_manager_sales_service_idempotency_check_2026-12-28.json`）。

## 7. 审计与就绪度复检（as_of 2026-12-28）

- 数据覆盖审计（`audit_before_w12.*` vs `audit_after_w12.*`）：
  - `gaps` 前后均仅 `portfolio_holdings_empty`（用户组合缺口）；
  - `fee_coverage`：purchase 130→**140**、redemption 130→**140**、purchase+redemption 双覆盖 130→**140**（总份额 149，双覆盖缺 19→**9**）；sales_service 141→**144**；management+custody 149、holding_period 12/12 覆盖不变；
  - 终止份额销售服务费覆盖 55/63→**58/63**（缺 8→**5**）；非终止份额管理+托管 86/86、销售服务费 86/86 不变。
- 3B-46 优先级（`before_w12_priorities/` vs `after_w12_priorities/`）：
  - 变更前：P1=2（`fee:purchase_redeem_coverage` 19、`peer:reliability_blocked_low` 15）、P2=2（`data:quality_non_ok` 5、`fee:sales_service_coverage` 8）、P3=1，item_count=5；
  - 变更后：**P1=1**（仅 `peer:reliability_blocked_low` 15）、**P2=3**（`data:quality_non_ok` 5、`fee:purchase_redeem_coverage` **9**（9/149≈6.0%≤10%，由 P1 降为 P2）、`fee:sales_service_coverage` **5**）、P3=1，item_count=5。
- 3B-47 正式就绪度（`before_w12_readiness/` vs `after_w12_readiness/`）：
  - 仍 `blocked` 4 项：`gates_open`、`validation_samples` 0/3、`data_completeness_p1` **1 项（仅 `peer:reliability_blocked_low`，原 2 项）**、`data_quality_non_ok` 5 条；
  - 通过项：`nav_freshness`（滞后 3 天，最新 2026-12-25，as_of 2026-12-28 ≤5 天）、`stability_samples` 3/3 stable、`peer_reliability` high 2/28；
  - 三门禁保持 `false / static_closed`，不宣称可正式投资。

## 8. 测试与证据

| 范围 | 结果 | 证据 |
| --- | --- | --- |
| W12 专项 `tests/test_w12_manager_fees.py` | **7 passed in 19.85s** | 本次执行 |
| 应用后相关回归（28 文件：W12/W11/W10/W9/W8/W7/W6、3B-23/28/46/47、3B-16、基金数据层、3B-5.3.1、3B-6.0.1/6.0.2/6.1.0/6.1.1/6.1.2、3B-4.3/4.4、隔离守卫、3B-31/32/33/34/35 费用相关） | **504 passed, 1 warning in 159.27s (0:02:39)** | `reports/evidence/w12_manager_official_2026-12-28/related_tests.log` |
| 语法编译 `python -m compileall -q app scripts dashboard tests` | 退出码 0 | 本次执行 |

- 本步为数据治理维护，未跑约 24 分钟完整 pytest；正式收口前需补跑完整 pytest。

## 9. 文件清单

- 新增代码：`app/fund/manager_fee_backfill.py`、`scripts/backfill_manager_fees.py`、`tests/test_w12_manager_fees.py`
- 新增证据：`reports/evidence/w12_manager_official_2026-12-28/`：
  - `manager_fee_evidence_2026-12-28.json`（PR 主 manifest，10 份额/55 行）、`w12_sales_service_evidence_2026-12-28.json`（销售服务费 manifest，3 项）
  - `texts/` 8 份官方 PDF 提取全文（7 份写入证据 + 1 份 240021 探测留档；PDF 二进制不入库，保留 PDF/文本 SHA256 与逐页条款校验）
  - `changsheng_000050_announcements.json`、`changsheng_000050_prospectus_meta.json`、`manager_sources_batch2.json`、`eid_detail_class_labels_w12_all.json`
  - PR/SS 的 dry-run、apply、idempotency JSON
  - `audit_before_w12.*`、`audit_after_w12.*`、`before_w12_priorities/`、`after_w12_priorities/`、`before_w12_readiness/`、`after_w12_readiness/`、`db_state_final.json`、`related_tests.log`
- 正式库（gitignore）：`data/fund_agent.db` 两次独立备份后事务写入（PR 55 行 + SS 3 行）；备份 `data/backups/fund_agent.backup_w12_manager_official_fees_20261228_105137.db`、`data/backups/fund_agent.backup_w12_manager_sales_service_20261228_105205.db`
- 报告：`reports/w12_manager_official_backfill.md`；修改 `CHANGELOG.md`

## 10. 说明与后续

1. 申购/赎回双覆盖缺口 19→9（覆盖 140/149），销售服务费缺口 8→5（覆盖 144/149）；3B-46 P1 由 2 项降为 1 项（仅 `peer:reliability_blocked_low` 15），`fee:purchase_redeem_coverage` 降至 P2（count=9）。
2. 剩余缺口均显式保留：宏利 412/WAF、银华 521、长信 403、创金合信仅 `.doc/.docx`、国泰 020025 官网未找到、华宝 240021 T 类不开放申购、000091 母代码未单列、501055 封闭期实际日历；不绕反爬、不无证据填 0、不近似封闭期。
3. 后续可做：对阻断/未找到管理人站点保留人工核验或官方替代证据（不绕反爬）；创金合信 `.doc/.docx` 是否纳入证据口径需单独评估解析与校验方案；501055 封闭期口径评估；其余缺口（P1 同类组 blocked/low 15、P2 质量 5 条、销售服务费 5 份额、验证样本 0/3）保持显式；正式收口前补跑完整 pytest。
4. 三门禁保持关闭、`research_only=True`、`is_formal_advice=False`，不宣称可正式投资。
