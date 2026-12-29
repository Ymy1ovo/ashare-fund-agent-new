# W16 创金合信官网 501035 历史 OOXML（.doc/.docx）费用证据补录（PR 8 行 + SS 1 行；缺口 9→8 与 5→4）

- 执行日期：2026-12-29（Asia/Shanghai）
- 基线提交：`9f9381a`（W15；当日 09:04 每日流水线 `0336819` 已先行自动提交）
- 用户要求：“继续后面的步骤吧”，延续 W15 报告/独立复核建议（推进 `501035` 官方 doc/docx 证据口径、顺带修正 W15 非阻塞文案瑕疵）。
- 边界：仅从基金管理人官网 `www.cjhxfund.com` 公开披露文件取数，未绕过验证码/WAF/登录/反爬；仅补官方 OOXML 证据可证部分；不伪造数据、不无证据填 0、不推断历史生效区间；固定金额/特定投资群体费率仅存 detail；每步独立备份并校验 SHA256/integrity/FK 后事务写入；未改 `app/gates.py`/schema；不提交未跟踪晨间流水线文件与 `_raw/`；不宣称可正式投资。

## 1. 官方证据来源（OOXML `.doc/.docx`，非 PDF）

- 检索路径：官网“产品公告”页 `https://www.cjhxfund.com/main/home/productAnn/index.shtml` 关键词「鼎鑫睿选」返回 6 页 55 条记录（2017-04-14～2019-06-04，`product_code=501035`）；按基金代码 `501035` 搜索返回 0 条（接口按标题关键词匹配）；页面/直链均直接可访问，无登录/验证码/WAF。
- 格式核验：501035 历史法律文件官网均为 `.doc/.docx`（未见 PDF）；下载的 4 份文件头魔数均为 `504b0304`（OOXML ZIP 容器），使用标准库 `zipfile + XML` 只读提取 `word/document.xml` 段落/表格文本（一块一行，无 PDF 页概念，改按块号 `block_start/block_end` 逐条校验引文）。原始二进制不入库（仅保留 SHA256/字节数与提取文本），`sources/` 在提交前移除。

| 用途 | 官方文档 | 日期 | 官方 URL | 格式/字节/文件 SHA256 前缀 | 提取文本 SHA256 前缀 / 块数 |
| --- | --- | --- | --- | --- | --- |
| 主证据（申购/赎回费 + 销售服务费排除） | 创金合信鼎鑫睿选定期开放混合型证券投资基金（LOF）（2019年第1号）招募说明书（更新） | 2019-02-20（截止日 2019-01-07） | `https://www.cjhxfund.com/upload/20190219/20190219110238968.doc` | `.doc`(OOXML) 140,312 B / `c466bcbbdf26` | `09233b1d9554` / 1,824 块 |
| 交叉核对（费率档位一致） | 同基金（2018年第2号）招募说明书（更新） | 2018-08-20 | `https://www.cjhxfund.com/upload/20180817/20180817131910841.doc` | `.doc`(OOXML) 163,467 B / `53f93a7729d1` | `1e3ef81355b7` / 1,825 块 |
| 交叉核对（费用种类排除） | 同基金基金合同（2018年3月修订） | 2018-03-28 | `https://www.cjhxfund.com/upload/20180328/20180328090007835.docx` | `.docx` 110,384 B / `ddfa52150358` | `b6cdc556a08d` / 1,303 块 |
| 终止时点核对 | 关于基金合同终止及基金财产清算的公告 | 2019-02-19 | `https://www.cjhxfund.com/upload/20190219/20190219095755352.docx` | `.docx` 22,707 B / `bdda31036dd5` | `303f4a798201` / 47 块 |

- 主清单：`manager_docx_fee_evidence_2026-12-29.json`（`phase=W16`，允许来源 `cjhxfund.com.official_docx` → `www.cjhxfund.com`，`evidence_level=A`，`announcement_id=CJHXFUND-20190219110238968`）；销售服务费清单：`w16_sales_service_evidence_2026-12-29.json`（`phase=W16`，`rate=0.0`，A 级）。引文块范围：申购费率 blocks 666–674、赎回费率 blocks 675–685、特定投资群体 blocks 660–665、费用种类排除 blocks 1100–1126（在清单中记录 `quote_flat` 并校验落在对应块范围拼接文本内）。
- 披露时点限制（已写入每行 detail 与 manifest limitations）：2019-02-20 更新招募说明书披露日晚于 2019-02-19 终止公告，但内容截止日 2019-01-07 在终止前、最后运作日 2019-02-25（2019-02-26 起清算）；已与 2018-08-20 更新招募说明书交叉核对申购/赎回档位完全一致；仍不设 `effective_from/effective_to`。

## 2. 501035 补录规则（单一份额；share_class_id=78、fund_id=56、terminated）

- **申购/赎回费（8 行：3 purchase + 5 redemption，A 级）**：
  - 申购主档位（场外其他投资者/非特定投资群体；场内比照场外，blocks 672–673）：`[0,100万) 1.5%`、`[100万,200万) 1.0%`、`[200万,500万) 0.6%`；`500万元(含)以上 按笔固定收取1,000元` 仅存 `detail.fixed_fee_tiers`（不伪造百分比行）。
  - 特定投资群体（直销中心：全国社保/基本养老/企业年金等，blocks 660–665）：`0.15%/0.10%/0.06%/1,000元` 仅存 `detail.special_investor_rates`，不重复写重叠主档位。
  - 赎回主档位（场外；场内比照场外费率，blocks 675–685）：`[0,7日) 1.50%`、`[7,30日) 0.75%`、`[30,180日) 0.50%`、`[180,365日) 0.25%`、`[365日,∞) 0`；按招募书「日」口径，无月/年折算，下限含上限不含，末档 max=NULL。
- **销售服务费（1 行，rate=0.0，A 级）**：2019 招募说明书第十五部分 blocks 1100–1126 基金费用种类 11 项（管理费、托管费、上市费及年费、信息披露费、会计师/律师/诉讼/仲裁费、持有人大会费、证券/期货交易费、银行汇划费、账户开户/维护费、收益分配费用、其他）不含销售服务费；计提方法仅管理费 1.5%、托管费 0.25% 及第 3–11 项实际支出；全文无销售服务费条款；2018-03-28 基金合同费用种类交叉核对一致。`basis=prospectus_fee_types_exclusion`。
- 既有 501035 管理费 1.5%/托管费 0.25%（F10 C 级）未触碰；新增 9 行全部 `source=cjhxfund.com.official_docx`、`evidence_level=A`、`effective_from/to=NULL`。

## 3. 实现与兼容

- 扩展 `app/fund/manager_fee_backfill.py`：`VALID_PHASES=("W12","W16")`；白名单新增 `cjhxfund.com.official_docx`（域名 `www.cjhxfund.com`）；文档支持 `file_format="docx_ooxml"`（`file_bytes/file_sha256/file_extension∈{doc,docx}` + `quotes[{block_start,block_end,quote_flat}]` 对提取文本块校验），PDF 路径保持原逻辑；detail 记录 `source_type=official_manager_docx_ooxml`、`file_format/file_extension/file_bytes/file_sha256`。
- 扩展 `app/fund/sales_service_backfill.py`：支持 `W8/W16` 与同一 `docx_ooxml` 文档/块引文校验；PDF 路径保持原逻辑。
- `app/fund_research_workbench/peer_group_decision.py`：顺带完成 W15 复核非阻塞文案小修（`reasons` 文案“基准置信度”→“分组/基准置信度”，仅文案、不影响判定值）。
- 新增 `tests/test_w16_cjhx_501035_docx.py`（4 项）：真实清单与 8+1 行档位/固定档位/特定群体/交叉核对/块引文校验；11 类篡改拒绝（非官方域、来源名、文件/文本 SHA、扩展名、block_end 越界、假 quote、缺固定档、错误 phase 等）；临时库 PR+SS 备份/写入/幂等/冲突不覆盖/审计覆盖；正式库只读确认 9 行与幂等 skip。
- 兼容性：W8/W12 既有 13 项测试在扩展后全部通过，PDF 清单与行为不变。

## 4. 正式库两步写入（均先独立备份、校验 SHA/integrity/FK、事务）

1. **PR dry-run**（`w16_manager_fee_plan_dryrun_2026-12-29.json`）：`status=ok`、`valid=true`、`planned_insert_shares=1`、`planned_insert_rows=8`、`conflict=0`。
2. **PR 独立备份**：`data/backups/fund_agent.backup_w16_cjhx_501035_pr_20261229_101202.db`，SHA256 `a0b245e39b64bd9557c64198b2e6f9988acf64301ec7470431581d3c524ff743`（= 写前正式库，414,928,896 字节）、`integrity_check=ok`、FK 0 → 事务插入 8 行；写后库 SHA `59333f186001e0ba1fcae7f3ba34f5bb9c23956f4ca79a6ad017bb86374a407f`、415,002,624 字节、integrity ok、FK 0；after_summary `skip_existing_shares=1 / skip_existing_rows=8 / planned_insert=0`。
3. **销售服务费 dry-run**（`w16_sales_service_plan_dryrun_2026-12-29.json`）：`planned_insert=1`、`skip_existing=0`、`conflict=0`。
4. **销售服务费独立备份**：`data/backups/fund_agent.backup_w16_cjhx_501035_ss_20261229_101221.db`，SHA256 `59333f18…`（= PR 写后库）、integrity ok → 事务插入 1 行；**最终库** 415,010,816 字节、SHA256 `6a59f505aab269c87ab3bf534a614ed13ddcd9c8c9d76b098b629336bd19782c`、`integrity_check=ok`、FK 0、表数 60；after_summary `skip_existing=1 / planned_insert=0`。
5. **写入后状态**（`w16_db_diff_2026-12-29.json`）：
   - `fund_fee_rules` 1,183→**1,192**（+8 PR +1 SS）：`purchase` 301 行/140 份额→**304/141**，`redemption` 440/140→**445/141**，`sales_service` 144/144→**145/145**；`management` 149、`custody` 149 不变；`cjhxfund.com.official_docx` 分布：purchase 3/1、redemption 5/1、sales_service 1/1（全 A 级）；
   - 其余核心表行数不变：`fund_master=120`、`fund_share_classes=149`、`fund_nav_daily=313,118`（最新 `2026-12-28`）、`fund_manager_history=35`、`fund_aum_history=683`、`fund_lifecycle_events=49`、`fund_data_quality=34`、`fund_holding_period_rules=12`、`trade_calendar=9,040`；
   - 11 表内容指纹 `17ece9a5…`→`bf7ae4d914b087b3cec33d63097f06cee68ba31454536c77e268187c6ece37e6`，仅 `fund_fee_rules` 表摘要变化；
   - 幂等复跑（`w16_*_idempotency_check_2026-12-29.json`）：PR `skip_existing_shares=1 / skip_existing_rows=8 / planned_insert=0`；SS `skip_existing=1 / planned_insert=0`。

## 5. 审计与就绪度复检（as_of 2026-12-29）

- 数据覆盖审计（`audit_before_w16.*` vs `audit_after_w16.*`）：
  - purchase 140→**141**、redemption 140→**141**、purchase+redemption 双覆盖 140→**141**（总份额 149，双覆盖缺 9→**8**）；sales_service 144→**145**（缺 5→**4**）；终止份额销售服务覆盖 58/63→**59/63**（缺 4）；management/custody 149、holding_period 12/12 不变；`gaps` 仍仅 `portfolio_holdings_empty`。
- 3B-46 优先级（`before_w16_priorities/` vs `after_w16_priorities/`）：P1 `peer:reliability_blocked_low` 11 不变；P2=3：`data:quality_non_ok` 5、`fee:purchase_redeem_coverage` **9→8**、`fee:sales_service_coverage` **5→4**；P3=1；item_count=5。
- 3B-47 就绪度（`before_w16_readiness/` vs `after_w16_readiness/`）：仍 `blocked` 4 项（`gates_open`、`validation_samples` 0/3、`data_completeness_p1` 1 项 `peer:reliability_blocked_low`、`data_quality_non_ok` 5 条）；通过项：`nav_freshness` 滞后 1 天（最新 2026-12-28）、`stability_samples` 3/3 stable、`peer_reliability` high 3/25；三门禁保持 `false / static_closed`，不宣称可正式投资。
- 残余费用缺口：PR 缺 **8** 份额（000026/000027 宏利 412/WAF、000062 银华 521、000091 分级母代码未单列、020025 国泰官网未找到、240021 华宝 T 类不开放、501003 长信 PDF 403、501055 封闭期日历）；SS 缺 **4** 份额（000062、000091、020025、501003）；`501035` 已从双方缺口移除。

## 6. 测试与校验

| 范围 | 结果 | 证据 |
| --- | --- | --- |
| W16 专项 `tests/test_w16_cjhx_501035_docx.py`（4 项） | **4 passed in 16.61s** | 本次执行 |
| W8+W12 既有专项（PDF 向后兼容） | **13 passed in 27.34s** | 本次执行 |
| 相关回归（39 文件：W16/W15/W13/W12/W11/W10/W9/W8/W7/W6/W5/W2、3B-4.3/4.4、3B-23/28/29/31–35、3B-41/42/44/46/47、3B-5.0/5.1、3B-6.0.4/6.0.4.1、3B-6.1.0.3.2/6.1.1.1/6.1.1/6.1.2、隔离守卫、每日流水线） | **663 passed, 1 warning in 186.24s (0:03:06)** | `reports/evidence/w16_cjhx_501035_2026-12-29/related_tests.log` |
| 语法编译 `python -m compileall -q app scripts dashboard tests` | 退出码 0 | 本次执行 |
| 违禁词扫描 | 0 命中 | 本次执行 |

- 完整 pytest 最近一次为 W15（2026-12-29，5223 passed in 1694.06s）；本轮为 W16 维护增量，未重跑约 28 分钟完整 pytest。

## 7. 文件清单

- 修改：`app/fund/manager_fee_backfill.py`、`app/fund/sales_service_backfill.py`、`app/fund_research_workbench/peer_group_decision.py`（文案小修）、`CHANGELOG.md`
- 新增：`tests/test_w16_cjhx_501035_docx.py`、`reports/w16_cjhx_501035_ooxml_backfill.md`
- 新增证据：`reports/evidence/w16_cjhx_501035_2026-12-29/`（`texts/` 4 份官方 OOXML 提取文本、`doc_probe_2026-12-29.json`、`manager_docx_fee_evidence_2026-12-29.json`、`w16_sales_service_evidence_2026-12-29.json`、PR/SS dryrun/apply/idempotency、`w16_db_diff_2026-12-29.json`、`db_state_before/after_w16.json`、`audit_before/after_w16.*`、`before/after_w16_priorities/`、`before/after_w16_readiness/`、`related_tests.log`；原始 doc/docx 二进制不入库）
- 正式库（gitignore）：两次独立备份后事务插入 8+1 行；备份 `data/backups/fund_agent.backup_w16_cjhx_501035_pr_20261229_101202.db`、`data/backups/fund_agent.backup_w16_cjhx_501035_ss_20261229_101221.db`

## 8. 说明与后续

1. 501035 官方 OOXML 证据补录完成：PR 双覆盖缺 9→8（覆盖 141/149），SS 缺 5→4（覆盖 145/149）；数据来自创金合信官网 2019-02-20 更新招募说明书（与 2018-08 招募书、2018-03 基金合同交叉核对），块号级引文与文件/文本 SHA256 可复核。
2. 残余缺口（PR 8 / SS 4）均显式保留：501003 官网 PDF 403、501055 封闭期实际日历、000026/27 412/WAF、000062 521、020025 官网未找到、240021 T 类不开放、000091 母代码未单列；不绕反爬、不填 0。
3. 就绪度仍 `blocked` 4 项：三门禁静态关闭；`validation_samples` 0/3 待每日 09:00 流水线自然累计；P1 剩余 11 组同类组限制保持显式；不宣称可正式投资。
