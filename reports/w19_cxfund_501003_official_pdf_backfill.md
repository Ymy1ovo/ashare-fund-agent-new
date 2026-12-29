# W19 长信基金官网 501003 历史招募说明书（官方 PDF）费用证据补录（PR 7 行 + SS 1 行；缺口 8→7 与 4→3）

- 执行日期：2026-12-29（Asia/Shanghai）
- 基线提交：`7a2d255`（W18）
- 用户要求：“继续吧”，延续 W16 复核与残余缺口清单（`501003` 此前脚本直连长信官网 PDF 返回 403；本轮通过普通浏览器界面正常访问官网详情页并加载/下载公开 PDF 后本地校验补录）。
- 边界：仅从基金管理人官网 `www.cxfund.com.cn` 公开披露文件取数，通过普通浏览器正常界面访问（未绕过验证码/WAF/登录/反爬）；仅补官方 PDF 证据可证部分；不伪造数据、不无证据填 0、不推断历史生效区间；固定金额与养老金特定客户费率仅存 detail；每步独立备份并校验 SHA256/integrity/FK 后事务写入；未改 `app/gates.py`/schema；不提交未跟踪晨间流水线文件与 `_raw/`；所有输出 `research_only=True`、`is_formal_advice=False`，不宣称可正式投资。

## 1. 官方证据来源（PDF）

- 访问路径：官网正确产品页 `https://www.cxfund.com.cn/products/hunhe/501003/index.html`（直接 `/product/501003/index.html` 返回 406）、法律文件列表页 `https://www.cxfund.com.cn/products/hunhe/501003/laws/index.html`、详情页 `https://www.cxfund.com.cn/contents/2018/5/11-4d312d8913244114b62d01c8815ce18f.html`。上述页面与 PDF 链接在普通浏览器中正常打开，PDF 返回 HTTP 200 `application/pdf` 并在浏览器沙盒下载；**未绕过验证码/WAF/登录/反爬**（此前脚本直连 403，本轮未绕过限制，只使用了浏览器正常获取的公开文件）。
- 文件核验：原始 PDF 963,315 字节、142 页、文件头魔数 `255044462d312e35`（`%PDF-1.5`）；PDF SHA256 `87f59633ff31ba45a13899bcb149e26c74c26fb5678c3603d91d584012af4fc7`。原始 PDF 二进制不入库，仅保留元数据、SHA256 与逐页提取文本 `texts/501003_prospectus_2018-05-11_cxfund.txt`（SHA256 `2ceae4ec67f963b5634212dfe40a20ebd5b63be0c5b080498516d225c3c69266`，142 个 `=== PAGE n ===` 页标记）。

| 用途 | 官方文档 | 日期 | 官方 URL | 格式/字节/文件 SHA256 前缀 | 提取文本 SHA256 前缀 / 页数 |
| --- | --- | --- | --- | --- | --- |
| 主证据（申购/赎回费 + 销售服务费排除 + 管理/托管费交叉核对） | 长信量化优选混合型证券投资基金（LOF）更新的招募说明书（2018年第【1】号） | 2018-05-11 | `https://www.cxfund.com.cn/upload/fck/userfiles/file/1525999747393-20180511zxlhyxhhxzqtzjj(LOF)gxdzmsms(2018nd[1]h).pdf` | PDF 963,315 B / `87f59633ff31` | `2ceae4ec67f9` / 142 页 |

- 其他可见版本（仅记录于 `doc_probe_2026-12-29.json`，未作为证据）：2017-09-27 招募说明书（`.../1506476284719-zhaoshu.pdf`）、2017-03-06 前身“长信中证上海改革发展主题指数型证券投资基金（LOF）”招募说明书（`.../2017-03-06-092908-ggfzzmsms.pdf`）。
- 清单：`manager_pdf_fee_evidence_2026-12-29.json`（`phase=W19`，允许来源 `cxfund.com.cn.official_pdf` → 域名 `www.cxfund.com.cn`，`source_name=长信基金管理有限责任公司官网披露 PDF`，`evidence_level=A`，`announcement_id=CXFUND-1525999747393`）；销售服务费清单 `w19_sales_service_evidence_2026-12-29.json`（`phase=W19`，`rate=0.0`，A 级，`basis=prospectus_fee_types_exclusion`）。逐页引文：p37（申购与赎回费率表）、p66（基金费用种类 10 项及管理费 1.2%/托管费 0.15%）。
- 披露时点限制（已写入 manifest limitations、每行 detail 与报告）：招募书正文载明“转型后的本基金基金合同生效日为 2017 年 9 月 28 日”；`fund_lifecycle_events` 记录终止事件（event_date `2018-08-07`、2018-09-28 清算报告，B 级）。2018-05-11 更新招募说明书为终止前最新一期，不设 `effective_from/effective_to`。

## 2. 501003 补录规则（单一份额；fund_id=51、share_class_id=73、terminated）

- **申购/赎回费（7 行：2 purchase + 5 redemption，A 级）**：
  - 申购主档位（p37：除养老金客户之外的其他投资者，场内外申购费率相同）：`[0,100万) 1.5%`、`[100万,500万) 1.0%`；`M≥500万 1000元/笔` 为固定金额档位，仅存 `detail.fixed_fee_tiers`（不伪造百分比行，回测匹配 fail-closed 不外推）。
  - 养老金客户（p37：通过直销中心申购并办理账户认证手续）：`0.075%/0.05%/1000元每笔` 仅存 `detail.pension_rates`，不重复写入重叠主档位。
  - 赎回主档位（p37：场内外赎回费率相同）：`[0,7日) 1.50%`、`[7,30日) 0.75%`、`[30,180日) 0.50%`、`[180,365日) 0.25%`、`[365日,∞) 0`；按招募书“日/月/年”口径，下限含、上限不含，末档 `holding_days_max=NULL`；招募书未明示月/年日折算，**6个月按180天、1年按365天近似**并在每条 note/detail 与 manifest limitations 逐条披露。
- **销售服务费（1 行，rate=0.0，A 级）**：p66 第十四部分“基金费用与税收”：基金费用种类共 10 项（基金管理人的管理费、基金托管人的托管费、信息披露费用、会计师/律师/诉讼/仲裁费、基金份额持有人大会费用、证券/期货交易费用、银行汇划费用、账户开户/维护费用、基金上市费用、其他费用）不含销售服务费；计提方法仅列管理费 1.2%、托管费 0.15% 及第 3–10 项实际支出；提取全文 `销售服务费` 出现 0 次。`basis=prospectus_fee_types_exclusion`。
- 既有 501003 管理费 1.2%（fee_rule_id=469）/托管费 0.15%（fee_rule_id=470）F10 C 级规则数值与 p66 一致，**未修改既有行**；新增 8 行（fee_rule_id=1193–1200）全部 `source=cxfund.com.cn.official_pdf`、`evidence_level=A`、`effective_from/to=NULL`（销售服务费 `announcement_id=NULL` 为既有 sales_service 模块设计，公告号与 PDF 元数据保留在 manifest/detail 中）。

## 3. 实现与兼容

- 扩展 `app/fund/manager_fee_backfill.py`：`VALID_PHASES=("W12","W16","W19")`；白名单新增 `cxfund.com.cn.official_pdf`（域名 `www.cxfund.com.cn`，来源名“长信基金管理有限责任公司官网披露 PDF”）。PDF 路径复用既有校验：`pdf_sha256`/`pdf_bytes`/`page_count` 格式校验、`text_file` 与 `text_sha256` 校验、逐页 `quotes[{page, quote_flat}]` 落在对应 `=== PAGE n ===` 页规范化文本内。
- 扩展 `app/fund/sales_service_backfill.py`：`VALID_PHASES=("W8","W16","W19")`；同一官方 PDF 来源与逐页引文校验；销售服务费 0 费率规则与既有 W8/W16 行为一致。
- 新增 `tests/test_w19_cxfund_501003_pdf.py`（4 项）：真实清单与 7+1 行档位/固定档位/养老金仅 detail/PDF 与文本 SHA/逐页引文校验；篡改拒绝（非官方域、来源名、`pdf_sha256` 格式、越页、假 quote、文本 SHA、缺固定档、错误 phase、SS 越页/文本 SHA）；临时库 PR+SS 独立备份/事务写入/幂等/冲突不覆盖/审计覆盖；正式库只读确认 501003 8 行与幂等 skip/库 SHA 不变。
- 兼容性：W8/W12/W16 既有 17 项测试在扩展后全部通过；W12/W16 PDF/OOXML 清单与行为不变。

## 4. 正式库两步写入（均先独立备份、校验 SHA/integrity/FK、事务）

1. **PR dry-run**（`w19_manager_fee_plan_dryrun_2026-12-29.json`）：`status=ok`、`valid=true`、`planned_insert_shares=1`、`planned_insert_rows=7`、`conflict=0`。
2. **PR 独立备份**：`data/backups/fund_agent.backup_w19_cxfund_501003_pr_20261229_184855.db`，SHA256 `6a59f505aab269c87ab3bf534a614ed13ddcd9c8c9d76b098b629336bd19782c`（= 写前正式库，415,010,816 字节）、`integrity_check=ok`、FK 0 → 事务插入 7 行；写后库 SHA `7cdf7c2146a646c57b4b4dc4895c9d78ba30c76841e41ff5a05f738dc31fb1d5`、415,080,448 字节、integrity ok、FK 0；after_summary `skip_existing_shares=1 / skip_existing_rows=7 / planned_insert=0`。
3. **销售服务费 dry-run**（`w19_sales_service_plan_dryrun_2026-12-29.json`）：`planned_insert=1`、`skip_existing=0`、`conflict=0`。
4. **销售服务费独立备份**：`data/backups/fund_agent.backup_w19_cxfund_501003_ss_20261229_184913.db`，SHA256 `7cdf7c2146a646c57b4b4dc4895c9d78ba30c76841e41ff5a05f738dc31fb1d5`（= PR 写后库）、integrity ok → 事务插入 1 行；**最终库** 415,084,544 字节、SHA256 `a02a173ac55235c2b9fb7df23df294bb819666f4b4fc8411b5d2c84dc965c20d`、mtime_ns `1798541362499316500`、`integrity_check=ok`、FK 0、表数 60；after_summary `skip_existing=1 / planned_insert=0`。
5. **写入后状态**（`w19_db_diff_2026-12-29.json`；写前/写后快照 `db_state_before_w19.json` / `db_state_after_w19.json`）：
   - `fund_fee_rules` 1,192→**1,200**（+7 PR +1 SS）：`purchase` 304 行/141 份额→**306/142**，`redemption` 445/141→**450/142**，`sales_service` 145/145→**146/146**；`management` 149、`custody` 149 不变；`cxfund.com.cn.official_pdf` 分布：purchase 2/1、redemption 5/1、sales_service 1/1（全 A 级）；
   - 其余核心表行数不变：`fund_master=120`、`fund_share_classes=149`、`fund_nav_daily=313,118`（最新 `2026-12-28`）、`fund_dividends=376`、`fund_manager_history=35`、`fund_aum_history=683`、`fund_subscription_status=12`、`fund_lifecycle_events=49`、`fund_data_quality=34`、`fund_holding_period_rules=12`、`trade_calendar=9,040`；
   - 11 表内容指纹 `bf7ae4d914b087b3cec33d63097f06cee68ba31454536c77e268187c6ece37e6`→`defa55f9af0b9214c42de175983a492d1a58b4d972fdf45616342f5cafcfd0b2`，仅 `fund_fee_rules` 表摘要变化；
   - 幂等复跑（`w19_manager_fee_idempotency_check_2026-12-29.json` / `w19_sales_service_idempotency_check_2026-12-29.json`）：PR `skip_existing_shares=1 / skip_existing_rows=7 / planned_insert=0`；SS `skip_existing=1 / planned_insert=0`。

## 5. 审计与就绪度复检（as_of 2026-12-29）

- 数据覆盖审计（`audit_before_w19.*` vs `audit_after_w19.*`）：
  - purchase 141→**142**、redemption 141→**142**、purchase+redemption 双覆盖 141→**142**（总份额 149，双覆盖缺 8→**7**）；sales_service 145→**146**（缺 4→**3**）；终止份额销售服务覆盖 59/63→**60/63**（缺 3）；management/custody 149、holding_period 12/12 不变；`gaps` 仍仅 `portfolio_holdings_empty`（info）。
- 3B-46 优先级（`before_w19_priorities/` vs `after_w19_priorities/`）：P1 `peer:reliability_blocked_low` 11 不变；P2=3：`data:quality_non_ok` 5、`fee:purchase_redeem_coverage` **8→7**、`fee:sales_service_coverage` **4→3**；P3=1；项目总数 5（P1=1、P2=3、P3=1）。
- 3B-47 就绪度（`before_w19_readiness/` vs `after_w19_readiness/`）：仍 `blocked` 4 项（`gates_open`、`validation_samples` 0/3、`data_completeness_p1` 1 项 `peer:reliability_blocked_low`、`data_quality_non_ok` 5 条）；通过项：`nav_freshness` 滞后 1 天（最新 2026-12-28）、`stability_samples` 3/3 stable、`peer_reliability` high 3/25；三门禁保持 `false / static_closed`，不宣称可正式投资。
- 残余费用缺口：
  - PR 缺 **7** 份额：`000026/000027`（宏利 412/WAF）、`000062`（银华 521）、`000091`（分级母代码未单列）、`020025`（国泰官网未找到联接基金文件）、`240021`（华宝 T 类不开放申购）、`501055`（封闭期实际日历，招募书按“不满/满一个封闭期”判定，非固定天数，暂不近似写入）；
  - SS 缺 **3** 份额：`000062`、`000091`、`020025`；
  - `501003` 已从双方缺口移除。

## 6. 测试与校验

| 范围 | 结果 | 证据 |
| --- | --- | --- |
| W19 专项 `tests/test_w19_cxfund_501003_pdf.py`（4 项，含正式库只读确认） | **4 passed in 17.66s** | 本次执行 |
| W8+W12+W16 既有专项（PDF/OOXML 向后兼容） | **17 passed in 28.16s** | 本次执行 |
| 相关回归（41 文件：W19/W16/W15/W13/W12/W11/W10/W9/W8/W7/W6/W5/W2×3、3B-4.3/4.4、3B-23/28/29/31–35、3B-41/42/44/46/47、3B-5.0/5.1、3B-6.0.4×3、3B-6.1.0.3.2/6.1.1.1/6.1.1/6.1.2、隔离守卫、每日流水线） | **700 passed, 1 warning in 193.59s (0:03:13)** | `reports/evidence/w19_cxfund_501003_2026-12-29/related_tests.log` |
| 语法编译 `python -m compileall -q app scripts dashboard tests` | 退出码 0 | 本次执行 |
| 违禁词扫描（修改/新增代码、测试、报告、CHANGELOG、证据目录） | 0 命中 | 本次执行 |

- 测试后正式库只读快照与写入后状态一致（SHA `a02a173a…`、415,084,544 字节、integrity ok、FK 0、60 表、11 表指纹 `defa55f9…`）。
- 完整 pytest 最近一次为 W17（2026-12-29，5227 passed in 1683.82s）；本轮为 W19 维护增量，未重跑约 28 分钟完整 pytest。

## 7. 文件清单

- 修改：`app/fund/manager_fee_backfill.py`、`app/fund/sales_service_backfill.py`、`CHANGELOG.md`
- 新增：`tests/test_w19_cxfund_501003_pdf.py`、`reports/w19_cxfund_501003_official_pdf_backfill.md`
- 新增证据：`reports/evidence/w19_cxfund_501003_2026-12-29/`（`texts/501003_prospectus_2018-05-11_cxfund.txt`、`doc_probe_2026-12-29.json`、`manager_pdf_fee_evidence_2026-12-29.json`、`w19_sales_service_evidence_2026-12-29.json`、PR/SS dryrun/apply/idempotency、`w19_db_diff_2026-12-29.json`、`db_state_before/after_w19.json`、`audit_before/after_w19.*`、`before/after_w19_priorities/`、`before/after_w19_readiness/`、`related_tests.log`；原始 PDF 二进制不入库）
- 正式库（gitignore）：两次独立备份后事务插入 7+1 行；备份 `data/backups/fund_agent.backup_w19_cxfund_501003_pr_20261229_184855.db`、`data/backups/fund_agent.backup_w19_cxfund_501003_ss_20261229_184913.db`

## 8. 说明与后续

1. 501003 官方 PDF 证据补录完成：PR 双覆盖缺 8→7（覆盖 142/149），SS 缺 4→3（覆盖 146/149），终止份额 SS 60/63；数据来自长信官网 2018-05-11 更新招募说明书（终止前最新一期，基金合同生效日 2017-09-28），PDF/文本 SHA256 与 p37/p66 逐页引文可复核；六个月=180 天、一年=365 天近似与固定金额/养老金费率仅 detail 均已逐条披露。
2. 残余缺口（PR 7 / SS 3）均显式保留：不绕反爬（000026/000027 412/WAF、000062 521）、不编造（000091 母代码、020025 官网未找到）、不推测（240021 T 类不开放、501055 封闭期动态日历）；不无证据填 0。
3. 就绪度仍 `blocked` 4 项：三门禁静态关闭；`validation_samples` 0/3 待每日 09:00 流水线自然累计；P1 剩余 11 组同类组限制保持显式；不宣称可正式投资。
