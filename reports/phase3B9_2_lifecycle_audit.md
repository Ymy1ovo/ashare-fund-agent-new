# Phase3B9.2 生命周期审计报告（只读取证）

- 审计对象：D:/ymy/jj-agent/data/fund_agent.db（只读 URI `file:data/fund_agent.db?mode=ro`，工作目录 D:/ymy/jj-agent）
- DB 现值：SHA256 `e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b`，大小 401461248 字节，mtime 2026-12-01 09:09:24
- 审计方式：全部只读 SELECT/PRAGMA；未写入 data，未导入任何数据；reports/evidence 仅清单清点，未新增归档
- 背景真值（直接采用，不重复验证）：fund_master 120（terminated 41/unknown 79，terminated_date 非空 0）；events 49（terminated 41/established 8，无合并/转型/分拆类）；NAV 245656 行/86 份额；share_classes 149；交易日历齐；三门禁全 False；12 个 TR 官方日度 unknown、基准未复现、费率有效期缺失引用前序结论

## 1. 数据库现状统计（每数附查询口径）

| # | 指标 | 值 | 查询口径 |
|---|---|---|---|
| 1 | 基金本体总数 | 120 | `SELECT COUNT(*) FROM fund_master` |
| 2 | 份额总数 | 149（覆盖 120 本体，即每本体至少 1 份额） | `SELECT COUNT(*) FROM fund_share_classes`；`COUNT(DISTINCT fund_id)=120` |
| 3 | 有成立日期数 | 78/120；按状态：terminated 0/41，unknown 78/79（缺 1 为 fund_id 22 天弘余额宝货币） | `WHERE established_date IS NOT NULL AND established_date!=''` 分组 `lifecycle_status` |
| 4 | 有终止日期数 | master 口径 0/120；events 口径 terminated 事件中**数据库记录的** event_date 有 29/41（空 12，未经官方原件确认是否为真实生效日），announcement_date 41/41 | master：`WHERE terminated_date IS NOT NULL AND terminated_date!=''`=0；events：`WHERE event_type='terminated'` 分组统计 event_date/announcement_date 非空 |
| 5 | 有清算日期数 | 0（schema 无该列，无法记录） | `PRAGMA table_info(fund_master)`/`fund_share_classes`/`fund_lifecycle_events` 均无 `liquidation_date` 列 |
| 6 | 有生命周期事件数 | 去重基金 49/120；事件 49 条 | `COUNT(DISTINCT fund_id) FROM fund_lifecycle_events`=49；8 established 对应 fund 8 个 + 41 terminated 对应 41 个，无交集 |
| 7 | 事件类型分布 | established 8，terminated 41；merger/transformation/split/pause/suspend/name/code 类 0 | `GROUP BY event_type FROM fund_lifecycle_events`（仅 2 类） |
| 8 | 有清算公告/清算报告归档数 | 本地归档 0；DB 内 URL 41/41（全第三方转载，无官方原件、无 SHA、无本地 PDF） | `ls reports/evidence` 清点：命中“清算/终止”均为交易日历与基准条款文件，无 41 基金 PDF；DB：`announcement_url NONNULL=41/41`，域名全为 `pdf.dfcfw.com`，`evidence_level='B'` 41 条且 detail 逐条声明“未经管理人官网或交易所官网逐条回源验证” |
| 9 | 有终止前历史净值数 | 0/41；41 基金名下份额净值行全部为 0；最后净值日期 41/41 空 | 逐 fund_id：`fund_share_classes→fund_nav_daily` 按 share_class_id 统计，41 基金 `nav_n=0, MAX(nav_date)=NULL`；反向验证：`fund_nav_daily` 245656 行去重 86 份额，其 JOIN fund_master 状态 100% 为 unknown（79 只 unknown 状态基金有净值记录，41 只 terminated 基金 0 覆盖；有净值记录不等于已确认存续） |
| 10 | 能确认合并去向数 | 0 | `fund_lifecycle_events.successor_fund_id IS NOT NULL`=0；`fund_master` 无 `successor_fund_id` 列 |
| 11 | 状态 unknown 数 | 79/120 | `GROUP BY lifecycle_status`：terminated 41，unknown 79 |
| 12 | 事件日期与公告日期冲突数 | 0（定义 announcement_date < event_date 为冲突，比较对象均为**数据库记录值**，非官方确认事件生效日）；另：announcement=event 0 条，announcement>event 29 条，event_date 空 12 条 | `WHERE announcement_date < event_date`=0 行；`=`=0 行 |
| 13 | 事件证据等级分布 | B 41（全部 terminated，来源 `dfcfw.announcement.calibrated`）；third_party 8（全部 established，来源 `akshare.fund_individual_basic_info_xq`，URL/公告日期全空） | `GROUP BY evidence_level/source` |

补充口径：NAV 总量 245656 行口径 `SELECT COUNT(*) FROM fund_nav_daily`；去重份额 86 口径 `COUNT(DISTINCT share_class_id)`；份额表 terminated_date 非空 0/149。

## 2. 生命周期事件类型区分（11 类逐类可识别度）

库内 `event_type` 仅 2 值，可识别度结论为“绝大部分无法区分”，如下逐类说明。要求重点三句先给结论：

- 合并不等于清盘：库无法区分。无 merger 类事件，`successor_fund_id` 全空 41/41，detail 内 41 条标题虽有“清算报告/合同终止”字样但无“合并/并入”字样字段，合并去向不可确认。
- 转型不等于消失：库无法区分。无 transformation 类事件，无“转型前后代码/名称对照”字段，无法识别转型续存。
- A/C 转换不等于本体终止：库无法区分。本体口径 120 vs 份额口径 149 已证明多份额存在，但 41 terminated 基金的份额事件、份额转换记录均为 0，`fund_share_classes.terminated_date` 全空，不能用本体 terminated 推断某份额转换。

| 要求类别 | 库可识别度 | 依据 |
|---|---|---|
| 正常存续 | 弱可识别（反推） | 无 active 类；仅能以 `lifecycle_status='unknown'` + 有 NAV（79/79 全有）反推疑似存续，非显式存续事件；`unknown` 仅表示生命周期状态尚未得到充分证据确认，有净值记录不能单独证明正常存续 |
| 暂停申赎 | 无法识别 | 无 pause/suspend 类事件；NAV 表 `nav_status` 列存在但本次审计 41 终止基金无 NAV 行可供检验，unknown 状态基金该列分布未纳入本次口径（不编造） |
| 合同终止 | 部分可识别（仅标题文本） | 41 terminated 事件 announcement 标题含“合同终止/清算报告”；但 `event_type` 不分子类，终止与清盘报告混在同一 `terminated` 值内 |
| 清算 | 部分可识别（仅标题文本） | 同上；且库无 `liquidation_date` 列，清算起止日、清算期是否公布净值均不可查 |
| 合并 | 无法识别 | 无 merger 类；`successor_fund_id` 全空；detail 无合并字段 |
| 转型 | 无法识别 | 无 transformation 类；无前后代码对照 |
| 份额终止/转换 | 无法识别 | 份额表 `terminated_date` 全空 0/149；无份额级事件 |
| 名称变更 | 无法识别 | 无 rename 类；仅 `fund_name/full_name` 当前值，无历史名称表 |
| 代码变更 | 无法识别 | 无 code-change 类；`fund_code_primary` 单值，无历史代码表 |
| 无法确认 | 可识别（即 unknown） | `lifecycle_status='unknown'` 79 条即“无法确认”集合；其中 78 有成立日期、79 全有 NAV，但仍缺官方存续证明 |

## 3. 历史清盘基金数据源调查

- 已有归档清点：`reports/evidence/` 下无任何针对 41 终止基金的清算/终止 PDF 原件或 SHA 记录。关键词（清算/终止/terminat/liquidat）命中文件均为交易日历 DOM 与基准条款 JSON，与基金清盘无关。缺口 = 41/41 无本地归档。
- 41 条 DB URL 实际是“第三方转载线索”而非证据原件：域名 `pdf.dfcfw.com`（东方财富转载），`evidence_level='B'` 且 detail 逐条自声明未经官网回源验证；无管理人官网 URL、无证监会指定披露渠道 URL、无 SHA、无抓取时间 `fetched_at`（全空）、无 `event_fingerprint`（全空）。
- 缺口官方来源路径（仅指路，不承诺回测）：基金管理人官网“信息披露/临时公告”栏→合同终止公告→清算报告；证监会指定披露渠道（巨潮/中证报/上证报/证券时报渠道的法定披露原文）；交易所基金公告栏（如 LOF/ETF 相关）。每份需同时固定：事件生效日期（合同终止日/最后运作日）vs 公告发布日期（不得混用）、PDF 原件 SHA256、抓取时间、来源 URL。
- 第三方使用边界：东方财富/天天基金/新浪基金等仅作“发现线索”（找公告标题与日期），不得把第三方现存列表当历史名录，不得把转载 PDF 当原件定级为 A。

## 4. 证据链与净值完整性（全量 41 + 抽样说明）

- 全量 41 逐基金明细见矩阵 `phase3B9_2_lifecycle_coverage_matrix.csv`（本体口径 120 行，含口径说明行）。每行含：代码/名称/状态/成立/终止/清算/事件类型/最后净值日期/官方原件/证据等级/去向/未解决问题。
- 总体：**数据库记录的** event_date 有 29/41（缺 12：fund 24/26/29/30/34/37/39/40/48/59/60/61，仅有 announcement_date）；announcement_date 41/41 全有；URL 41/41 全有（第三方）；SHA 0/41；官方原件 0/41；证据等级 B 41/41；日期冲突 0/41；最终去向可确认 0/41。29 条可比较记录中，数据库记录的 announcement_date 晚于数据库记录的 event_date；由于官方原件 0/41，尚不能确认这些 event_date 均为真实生效日期（合同终止日/最后运作日）。12 条因 event_date 缺失无法比对，保持 unknown，不得用公告日期回填生效日期。
- 净值：41 终止基金最后净值日期 41/41 空（名下份额 NAV 行数 0）；净值缺口 = 终止前全部缺失；清算期是否继续公布无法判断（无数据）；终止前收益不可计算（无数据，不得推断）。反向全量统计：NAV 245656 行 / 86 份额全部归属 `lifecycle_status='unknown'` 的 79 只基金（有净值记录不等于已确认存续），41 只 terminated 基金净值为 0、覆盖率为 0。
- 抽样复核（3 条，原文 detail 已含标题）：fund 23（000007 鹏华国有企业债，event 2018-08-08/ann 2018-10-09，清算报告）；fund 31（000091 信诚新双盈分级，event 2020-06-23/ann 2020-07-23，合同终止公告）；fund 41（010080 中欧优势成长，event 2026-01-20/ann 2026-07-31，二次清算报告；该组日期为库内原文，审计不作修正，但日期需回源核验，当前仅有第三方转载线索，不能作为官方确认的事件日期）。三条 URL/SHA/证据等级状态与全量一致（有 URL、无 SHA、B 级）。

## 附：门禁（只读确认，未触碰逻辑）

`app/fund/benchmark_engine/service.py::overall_gate()` 返回 `ready_for_backtest=False, ready_for_formal_ranking=False, benchmark_fully_reproducible=False`，三门禁全 False。与本次审计无冲突。
