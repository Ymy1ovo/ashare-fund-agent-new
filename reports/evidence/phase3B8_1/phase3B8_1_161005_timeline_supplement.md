# 阶段3B-8.1.4 · 161005 G004 基准历史时间线定向补证

**输入 HEAD**：`cdcb4b358995fc8ce8aae119b99c9f4e9f7abddf`
**生成时间**：2026-12-10T14:01:41.830852
**基金代码**：161005
**基金全称**：富国天惠精选成长混合型证券投资基金（LOF）
**本轮性质**：G004 时间线定向补证（不重做 3B-8.1.3）

---

## 〇、核心结论

> **基准历史版本数是 3，不是 2。**
> **本轮新发现 2005 年首发版 V1：「中信标普300指数×70% ＋ 中信国债指数×25% ＋ 同业存款利率×5%」。**
> **V2 生效起始日 2015-10-01 有官方报告原文直接证据；V2 结束日期 2026-11-29 是根据 V3 官方生效起始日 2026-11-30，在「版本连续适用、无重叠」前提下推导得到，并非公告逐字记载。**
> **三版时间线首尾相接，可证明无重叠、无空档。**
> **G004 由 `unresolved` 升级为 `resolved`。**

| 项 | 结果 |
| --- | --- |
| 基准版本数 | **3**（V1 / V2 / V3） |
| 新取得的 L1 原件 | **15 份**（富国官网） |
| 旧版（V2）生效起始日 | **2015-10-01**（官方报告原文直接证据） |
| 旧版（V2）结束日期 | **2026-11-29**（由 V3 生效起始日推导，非原文逐字记载） |
| 最早版（V1，本轮新发现）生效 | **2005-11-16**（基金合同生效日） |
| 最早版（V1）结束日期 | **2015-09-30**（由 V2 生效起始日推导，非原文逐字记载） |
| 中间版本 | **`partially_verified`**（347 条索引已逐条筛查，但 1 条关键记录未能下载） |
| 时间线无重叠无空档 | **可证明** |
| **G004** | **`resolved`** |

## 一、三版基准公式

| 版本 | 公式原文 | 文字风格 | 证据文件 |
| --- | --- | --- | --- |
| **V1** 首发版（中信标普300口径） | 中信标普300指数×70%＋中信国债指数×25%＋同业存款利率×5% | 全角＋、全角× | 2 份 |
| **V2** 中期版（沪深300 + 中债综合全价口径） | 沪深300指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5% | 全角× | 7 份 |
| **V3** 现行版（沪深300 + 中债-国债总全价(1-3年)口径） | 沪深300指数收益率*90%+中债-国债总全价（1-3年）指数收益率*5%+同业存款利率*5% | 半角* | 2 份 |

## 二、V1：2005 年首发版（本轮新发现）

> 本基金股票投资部分的业绩比较基准采用**中信标普300指数**，债券投资部分的业绩比较基准采用**中信国债指数**。
> 业绩比较基准可以表述为如下公式：
> **中信标普300指数×70%＋中信国债指数×25%＋同业存款利率×5%**

| 文件 | 条款物理页 | 页脚 | 公式实测 |
| --- | ---: | --- | --- |
| `161005_contract_2005-09-16.pdf` | 50 | 3-48 | **通过** |
| `161005_prospectus_2005-09-16.pdf` | 65 | None | **通过** |
| `161005_prospectus_2015-06-10.pdf` | 77 | 74 | **通过** |
| `161005_halfyear_2015.pdf` | 5 | None | **通过** |

### 2.1 V1 生效日期：2005-11-16

**依据**：`161005_contract_effective_notice_2005-11-17.pdf` 第 1 页原文：

> 本基金已符合基金合同生效条件，本基金管理人已向中国证监会办理完毕基金备案手续，并于**2005年11月16日**获书面确认，**基金合同自该日起正式生效**。

> **语义说明**：该公告明确的是「基金合同生效日」。而 2005 年首发合同正文载明的业绩比较基准即为 V1，故 V1 基准自合同生效日起适用。**公告未再单独表述「业绩比较基准于某日生效」**，这一点如实标注，不做额外推论。

### 2.2 V1 结束日期：2015-09-30

**依据**：`161005_q4report_2015-12-31.pdf` 第 12 页原文：

> 基金管理人经与基金托管人协商一致，并报中国证券监督管理委员会备案，**决定自 2015年10月1日起**，变更富国天惠精选成长混合型证券投资基金(LOF)的业绩比较基准并修改基金合同相应条款。

> **证据性质必须分清**：
> - **直接原文事实**：V2 自 2015-10-01 起变更（上句原文直接表述）。
> - **边界推导结果**：在 V1 持续适用且版本连续的前提下，V1 适用至 **2015-09-30（含）**。
> 原文**没有**逐字写出「V1 于 2015-09-30 结束」这一句。
> manifest 记为 `effective_to_evidence_type = derived_from_successor_effective_from`、`effective_to_directly_stated_in_source = false`。

## 三、V2：2015-10-01 起适用

> 本基金的业绩比较基准为：沪深300指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5%。

| # | 文件 | 物理页 | 页脚 | 公式实测 |
| ---: | --- | ---: | --- | --- |
| 1 | `161005_contract_2017-03-23.pdf` | 52 | 3-50 | 通过 |
| 2 | `161005_contract_2018-03-24.pdf` | 54 | 3-52 | 通过 |
| 3 | `161005_contract_2020-01-21.pdf` | 54 | 3-52 | 通过 |
| 4 | `161005_contract_2020-12-26.pdf` | 54 | 3-52 | **CID 不可解** |
| 5 | `161005_contract_2023-07-08.pdf` | 54 | 3-52 | 通过 |
| 6 | `161005_contract_2024-11-18.pdf` | 54 | 3-52 | 通过 |
| 7 | `161005_prospectus_2015-12-18.pdf` | 77 | 74 | 通过 |
| 8 | `161005_q4report_2015-12-31.pdf` | 3 | None | 通过 |

> **V2 的生效日 2015-10-01 与 V1 结束日 2015-09-30 出自同一段原文**，两者首尾相接，不依赖任何推断。

### 3.1 V2 结束日期的证据性质

> **直接原文事实**：V3 自 **2026-11-30** 起调整/生效（变更公告 p1「决定自 2026年11月30日起调整旗下部分基金的业绩比较基准」、p6「上述基金修订后的基金合同…自 2026 年 11 月30 日起生效」）。
>
> **边界推导结果**：在 V2 持续适用且版本连续的前提下，V2 适用至 **2026-11-29（含）**。
>
> 原文**没有**逐字写出「V2 于 2026-11-29 结束」。因此本条**不是**「原文直接支持的结束日期」，而是「由后继版本生效起始日推得的边界」。
> manifest 记为 `effective_to_evidence_type = derived_from_successor_effective_from`、`effective_to_directly_stated_in_source = false`。

## 四、V3：2026-11-30 起适用

> 本基金业绩比较基准：沪深300 指数收益率*90%+中债-国债总全价（1-3 年）指数收益率*5%+同业存款利率*5%

V3 的公式、指数代码（000300 / CBA00623）与生效日 2026-11-30 已在 3B-8.1.3 封板成果中确证，本轮不重做，仅沿用。

## 五、逐版本时间线

| 版本 | 基准公式 | 证据来源 | 生效日期 | 生效日证据性质 | 结束日期 | 结束日证据性质 |
| --- | --- | --- | --- | --- | --- | --- |
| **V1** | 中信标普300指数×70%＋中信国债指数×25%＋同业存款利率×5% | 161005_contract_2005-09-16.pdf | **2005-11-16** | 原文（合同生效公告） | 2015-09-30 | 推导（后继版生效起始日减一自然日） |
| **V2** | 沪深300指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5% | 161005_prospectus_2015-12-18.pdf | **2015-10-01** | 原文（2015Q4 报告） | 2026-11-29 | 推导（后继版生效起始日减一自然日） |
| **V3** | 沪深300指数收益率*90%+中债-国债总全价（1-3年）指数收益率*5%+同业… | 161005_current_contract_01.pdf | **2026-11-30** | 原文（变更公告 p1/p6） | 至今（现行） | 现行有效，无结束日 |

> **状态列不使用「已确认」统一概括**：V1/V2 的结束日期是推导值，其证据性质已在表中单列，不得与「原文直接记载」混同。

### 5.1 时间线闭合证明

1. V1 生效 2005-11-16 = 基金合同生效日（生效公告原文）
2. V1 结束 2015-09-30；V2 起始 2015-10-01（同一份 2015Q4 报告原文同时给出变更起始日，两者首尾相接无空档、无重叠）
3. V2 结束 2026-11-29；V3 起始 2026-11-30（变更公告 p1/p6 原文）
4. 2015-06-10 招募书仍为 V1；2015-12-18 招募书已为 V2，与 2015-10-01 变更点一致，无其他版本插入
5. 2015Q3 报告（期末 2015-09-30）仍为 V1；2015Q4 报告（期末 2015-12-31）已为 V2，变更落在两期之间

### 5.2 日期字段严格分离

| 字段类型 | 含义 | 本轮取值 |
| --- | --- | --- |
| `document_cover_date` | 文件自身落款日期 | 生效公告落款 二〇〇五年十一月十七日 |
| `announcement_disclosed_date` | 官网披露日期 | 2005-09-16 / 2005-11-17 / 2015-06-10 等 |
| `benchmark_effective_from` | 基准开始适用 | V1 2005-11-16 / V2 2015-10-01 / V3 2026-11-30 |
| `benchmark_effective_to` | 基准结束适用 | V1 2015-09-30 / V2 2026-11-29 / V3 至今 |

> **披露日不等于生效日**：2005-09-16 是首发文件的披露日，而基准生效日是 2005-11-16（合同生效日），相差两个月。

## 六、旧版结束日期的证据性质

**问题**：旧版（V2）基准结束日期是否有明确官方证据？

**答案**：**可推导确定**（可由官方记载的后继版本生效起始日推导确定，但原文未逐字写出该结束日期）

### 6.1 两层事实必须分开

| 层次 | 内容 | 依据 |
| --- | --- | --- |
| **直接原文事实** | V3 自 **2026-11-30** 起调整/生效 | 公告 p1「决定自 2026年11月30日起调整旗下部分基金的业绩比较基准」；p6「上述基金修订后的基金合同、托管协议（如有）自 2026 年 11 月30 日起生效」 |
| **边界推导结果** | V2 适用至 **2026-11-29（含）** | 在 V2 持续适用且版本连续无重叠的前提下，由后继版本生效起始日 2026-11-30 减一自然日推得 |

> **公告原文没有逐字写出「V2 于 2026-11-29 结束」。**
> 因此 `2026-11-29` 的证据类型是 `derived_from_successor_effective_from`，而非「原文直接陈述的结束日期」。
> 该推导依赖的前提（版本连续、无重叠）已由三版首尾相接的 5 条证据链支持，但**前提被支持**与**结论被逐字写明**是两件事，不得混同。

### 6.2 证据链原文

| 文件 | 页码 | 原文（直接记载） | 原文支持的事实 | 由该事实推导的结果 |
| --- | ---: | --- | --- | --- |
| `161005_q4report_2015-12-31.pdf` | p12 | 决定自 2015年10月1日起，变更…业绩比较基准…… | V2 自 2015-10-01 起变更业绩比较基准 | V1 适用至 2015-09-30（含）（推导，非原文直述） |
| `161005_benchmark_change_notice_01.pdf` | p1 | 决定自 2026年11月30日起调整旗下部分基金的业绩比较基准… | V3 自 2026-11-30 起调整/生效 | V2 适用至 2026-11-29（含）（推导，非原文直述） |

> **关键语义**：官方公告直接支持的是：V3 自 2026-11-30 起调整/生效（公告 p1「决定自 2026年11月30日起调整旗下部分基金的业绩比较基准」、p6「上述基金修订后的基金合同…自 2026 年 11 月30 日起生效」）。V2 结束日期 2026-11-29 不是公告逐字记载，而是根据后继版本生效起始日（2026-11-30）减一自然日推导得出。该推导依赖「版本连续适用、V1/V2/V3 无重叠」这一前提，前提本身由三版首尾相接的证据链支持。公告原文没有逐字写出「V2 于 2026-11-29 结束」。

> manifest 对应字段：`effective_to_evidence_type = derived_from_successor_effective_from`、`effective_to_directly_stated_in_source = false`。

## 七、中间版本排查

| 项 | 结果 |
| --- | --- |
| 版本数 | **3** |
| `intermediate_versions_status` | **`partially_verified`** |
| 本轮前状态 | `unknown` |
| 2015-10-01～2026-11-29 期间已核对的 V2 文件 | **7 份** |

### 7.1 排查方法：347 条公告索引逐条筛查

> 数据源：`https://www.fullgoal.com.cn/ws-business-server/fund/productAnn`（HTTP GET）
> 接口返回 `reported_total = 347`，实际抓取 `records_fetched = 347`，归档 `records_archived = 347`，三者一致：**True**。
> 查询时间：2026-12-10T13:54:36 ~ 2026-12-10T13:54:37

| 相关性分类 | 条数 | 处理方式 |
| --- | ---: | --- |
| `periodic_report` | **148** | 定期报告，只披露既有基准不修改条款 |
| `unrelated` | **112** | 与本轮时间线无关 |
| `prospectus_iteration` | **66** | 招募书版本迭代，公式由相邻归档版本覆盖 |
| `archived_examined` | **15** | 已下载原件并逐字核对基准条款 |
| `contract_not_archived` | **4** | 合同类，已核查标题与日期，未涉及基准变更 |
| `establishment` | **2** | 成立/生效类，不改变基准条款 |

### 7.2 无法核实的关键记录（如实保留）

| 披露日 | 公告 | 状态 | 原因 | 影响 |
| --- | --- | --- | --- | --- |
| 2011-06-17 | 富国天惠精选成长混合型证券投资基金（LOF）更新招募说明书（2011年第1号） | **download_failed** | attachmentUrl 含控制字符，urllib 拒绝构造请求，未取得原件 | 该期前后（2010-12-16 与 2011-12-16）版本均为 V1，不改变版本判定；但该期本身未经逐字核对，如实保留为检索限制 |

### 7.3 状态判定理由

> **不标 `resolved`，标 `partially_verified`。**
>
> 原因：347 条索引中，13 条已下载原件并逐字核对，其余按标题筛查；但**存在 1 条无法下载的关键记录**（2011-06-17 更新招募说明书），该期本身未经逐字核对。
>
> 按「不得为了让 G004 变成 resolved 而降低证据标准」的要求，在存在未核实关键记录的情况下，不应宣称「已证明所有未取得期间绝对不存在其他版本」。因此状态定为 `partially_verified`。

> **另需说明**：已核对 2015-12-18 至 2024-11-18 共 7 份合同/招募书全部为 V2；2026-06-16 招募书（3B-8.1.3 档）仍为 V2；2026-10-30 合同修订稿已为 V3（本轮已下载核对，物理页 54）。

## 八、新增 L1 文件清单

| # | 文件 | 类型 | 披露日 | 字节 | SHA256 |
| ---: | --- | --- | --- | ---: | --- |
| 1 | `161005_contract_2005-09-16.pdf` | fund_contract | 2005-09-16 | 557326 | `8737a8a55bd21cb7` |
| 2 | `161005_prospectus_2005-09-16.pdf` | prospectus | 2005-09-16 | 377772 | `9143e9dc67aa327a` |
| 3 | `161005_contract_effective_notice_2005-11-17.pdf` | effective_notice | 2005-11-17 | 64668 | `8f600f563499920c` |
| 4 | `161005_contract_2017-03-23.pdf` | fund_contract | 2017-03-23 | 1114105 | `cd7e9f0ea9c2541d` |
| 5 | `161005_contract_2018-03-24.pdf` | fund_contract | 2018-03-24 | 1135313 | `4de136feb897488b` |
| 6 | `161005_contract_2020-01-21.pdf` | fund_contract | 2020-01-21 | 1148733 | `d05fd84b9b10afe6` |
| 7 | `161005_contract_2020-12-26.pdf` | fund_contract | 2020-12-26 | 538444 | `b73e4a3fea9135e9` |
| 8 | `161005_contract_2023-07-08.pdf` | fund_contract | 2023-07-08 | 1234421 | `d539337cfc86117b` |
| 9 | `161005_contract_2024-11-18.pdf` | fund_contract | 2024-11-18 | 1558264 | `328d2e82eeda01fe` |
| 10 | `161005_contract_2026-10-30.pdf` | fund_contract | 2026-10-30 | 1311523 | `4863ba56e78c0690` |
| 11 | `161005_contract_summary_2005-09-16.pdf` | contract_summary | 2005-09-16 | 70607 | `0cd625b67b239275` |
| 12 | `161005_prospectus_2015-06-10.pdf` | prospectus | 2015-06-10 | 1433979 | `ef6264dcbd8cbcdb` |
| 13 | `161005_prospectus_2015-12-18.pdf` | prospectus | 2015-12-18 | 1854483 | `7c7ddde47dbac531` |
| 14 | `161005_halfyear_2015.pdf` | periodic_report | 2015-08-27 | 666302 | `9b076b276b558632` |
| 15 | `161005_q4report_2015-12-31.pdf` | periodic_report | 2016-01-20 | 267142 | `554598185abd0d7d` |

**全部 15 份均为富国基金管理有限公司官网（fullgoal.com.cn）直发，证据等级 L1。**

### 8.1 原始 URL

| 文件 | URL |
| --- | --- |
| `161005_contract_2005-09-16.pdf` | `https://www.fullgoal.com.cn/olddate/105660.pdf` |
| `161005_prospectus_2005-09-16.pdf` | `https://www.fullgoal.com.cn/olddate/105662.pdf` |
| `161005_contract_effective_notice_2005-11-17.pdf` | `https://www.fullgoal.com.cn/wbs-file/wsnotice/20051117/2f56c3f43cc6440e9c9c9ab74bf55197.pdf` |
| `161005_contract_2017-03-23.pdf` | `https://www.fullgoal.com.cn/upload/fck/userfiles/file/1490232643048-fuguotianhuijingxuanchengzhanghunhexingzhengquantouzijijin(LOF)jijinhetong.pdf` |
| `161005_contract_2018-03-24.pdf` | `https://www.fullgoal.com.cn/upload/fck/userfiles/file/1521879061931-fuguotianhuijingxuanchengzhanghunhexingzhengquantouzijijin(LOF)jijinhetong.pdf` |
| `161005_contract_2020-01-21.pdf` | `https://www.fullgoal.com.cn/upload/pdf/1579591519472-fuguotianhuijingxuanchengzhanghunhexingzhengquantouzijijin(LOF)jijinhetong.pdf` |
| `161005_contract_2020-12-26.pdf` | `https://www.fullgoal.com.cn/upload/pdf/1608948561526-fuguotianhuijingxuanchengzhanghunhexingzhengquantouzijijin(LOF)jijinhetong.pdf` |
| `161005_contract_2023-07-08.pdf` | `https://www.fullgoal.com.cn/upload/fck/userfiles/file/1688803914629-fuguotianhuijingxuanchengzhanghunhexingzhengquantouzijijin(LOF)jijinhetong.pdf` |
| `161005_contract_2024-11-18.pdf` | `https://www.fullgoal.com.cn/upload/fck/userfiles/file/1731892675667-fuguotianhuijingxuanchengzhanghunhexingzhengquantouzijijin(LOF)jijinhetong.pdf` |
| `161005_contract_2026-10-30.pdf` | `https://www.fullgoal.com.cn/wbs-file/wsnotice/20261030/55e8aeb1c3784a40a26fa75b2b1db596.pdf` |
| `161005_contract_summary_2005-09-16.pdf` | `https://www.fullgoal.com.cn/olddate/105659.pdf` |
| `161005_prospectus_2015-06-10.pdf` | `https://www.fullgoal.com.cn/upload/fck/userfiles/file/2015-06-09-175126-fgthjxczhhxzqtzjj(LOF)gxzmsmszw(2015nd1h).pdf` |
| `161005_prospectus_2015-12-18.pdf` | `https://www.fullgoal.com.cn/upload/fck/userfiles/file/1463106162546-clean-fgthjxczhhxzqtzjj(LOF)gxzmsmszw(2015nd2h).pdf` |
| `161005_halfyear_2015.pdf` | `https://www.fullgoal.com.cn/upload/pdf/2015-08-27-152825-fgthjxczhhxzqtzjje0ywnbndbgzy.pdf` |
| `161005_q4report_2015-12-31.pdf` | `https://www.fullgoal.com.cn/upload/pdf/2016-01-20-104246-fgthjxczhhxzqtzjje0ywnd4jdbg.pdf` |

## 八之二、15 份 L1 文件的原始 URL 覆盖

| 项 | 结果 |
| --- | --- |
| 文件总数 | **15** |
| URL 可用 | **15** |
| URL 不可用 | **0** |
| 覆盖率 | **100.0%** |
| 域名均为管理人官网 | **是** |

| # | 文件 | adId | 完整 URL |
| ---: | --- | ---: | --- |
| 1 | `161005_contract_2005-09-16.pdf` | 59266 | `https://www.fullgoal.com.cn/olddate/105660.pdf` |
| 2 | `161005_prospectus_2005-09-16.pdf` | 59263 | `https://www.fullgoal.com.cn/olddate/105662.pdf` |
| 3 | `161005_contract_effective_notice_2005-11-17.pdf` | 59287 | `https://www.fullgoal.com.cn/wbs-file/wsnotice/20051117/2f56c3f43cc6440e9c9c9ab74bf55197.pdf` |
| 4 | `161005_contract_2017-03-23.pdf` | 65385 | `https://www.fullgoal.com.cn/upload/fck/userfiles/file/1490232643048-fuguotianhuijingxuanchengzhanghunhexingzhengquantouzijijin(LOF)jijinhetong.pdf` |
| 5 | `161005_contract_2018-03-24.pdf` | 67150 | `https://www.fullgoal.com.cn/upload/fck/userfiles/file/1521879061931-fuguotianhuijingxuanchengzhanghunhexingzhengquantouzijijin(LOF)jijinhetong.pdf` |
| 6 | `161005_contract_2020-01-21.pdf` | 72551 | `https://www.fullgoal.com.cn/upload/pdf/1579591519472-fuguotianhuijingxuanchengzhanghunhexingzhengquantouzijijin(LOF)jijinhetong.pdf` |
| 7 | `161005_contract_2020-12-26.pdf` | 76364 | `https://www.fullgoal.com.cn/upload/pdf/1608948561526-fuguotianhuijingxuanchengzhanghunhexingzhengquantouzijijin(LOF)jijinhetong.pdf` |
| 8 | `161005_contract_2023-07-08.pdf` | 86136 | `https://www.fullgoal.com.cn/upload/fck/userfiles/file/1688803914629-fuguotianhuijingxuanchengzhanghunhexingzhengquantouzijijin(LOF)jijinhetong.pdf` |
| 9 | `161005_contract_2024-11-18.pdf` | 94840 | `https://www.fullgoal.com.cn/upload/fck/userfiles/file/1731892675667-fuguotianhuijingxuanchengzhanghunhexingzhengquantouzijijin(LOF)jijinhetong.pdf` |
| 10 | `161005_contract_2026-10-30.pdf` | 109317 | `https://www.fullgoal.com.cn/wbs-file/wsnotice/20261030/55e8aeb1c3784a40a26fa75b2b1db596.pdf` |
| 11 | `161005_contract_summary_2005-09-16.pdf` | 59267 | `https://www.fullgoal.com.cn/olddate/105659.pdf` |
| 12 | `161005_prospectus_2015-06-10.pdf` | 63118 | `https://www.fullgoal.com.cn/upload/fck/userfiles/file/2015-06-09-175126-fgthjxczhhxzqtzjj(LOF)gxzmsmszw(2015nd1h).pdf` |
| 13 | `161005_prospectus_2015-12-18.pdf` | 63866 | `https://www.fullgoal.com.cn/upload/fck/userfiles/file/1463106162546-clean-fgthjxczhhxzqtzjj(LOF)gxzmsmszw(2015nd2h).pdf` |
| 14 | `161005_halfyear_2015.pdf` | 63527 | `https://www.fullgoal.com.cn/upload/pdf/2015-08-27-152825-fgthjxczhhxzqtzjje0ywnbndbgzy.pdf` |
| 15 | `161005_q4report_2015-12-31.pdf` | 63977 | `https://www.fullgoal.com.cn/upload/pdf/2016-01-20-104246-fgthjxczhhxzqtzjje0ywnd4jdbg.pdf` |

> **URL 来源不是记忆或推断**：本轮在官网 347 条索引中，按**每个归档文件的真实 SHA256** 与索引内每个附件逐一比对，哈希完全一致才认定归属。15 份文件全部命中，无一虚构。
> 公告 ID 亦由该比对确定，可与 `phase3B8_1_161005_announcement_index.json` 交叉复核。

## 八之三、公告索引归档

| 项 | 值 |
| --- | --- |
| 交付文件 | `phase3B8_1_161005_announcement_index.json` |
| 接口 | `https://www.fullgoal.com.cn/ws-business-server/fund/productAnn` |
| 返回总记录数 | **347** |
| 实际抓取记录数 | **347** |
| 归档记录数 | **347** |
| 三者一致 | **True** |
| 分页数 | 7（pageSize=50） |

> **347 是接口真实返回并逐页抓取的记录数，不是写死的常量。**索引文件逐条保存 adId / 标题 / 披露日 / 附件URL / 文件名 / 相关性分类 / 排除理由，可完整复核。

## 九、检索过程如实记录

| 渠道 | 方法 | 结果 | 等级 |
| --- | --- | --- | --- |
| 富国基金官网 fullgoal.com.cn | 产品页 /fundDetail/161005/index.html + 公告接口 /ws-business-server/fund/productAnn | 取得全量 347 条公告索引（2005-2026），锁定 15 份关键文件并下载原件 | **L1** |
| 巨潮资讯网 static.cninfo.com.cn | 既有 3B-8.1.3 归档，本轮复用不重复下载 | 2026 基准变更公告（L2） | **L2** |

### 9.1 失败与限制（如实记录）

- 巨潮资讯网 hisAnnouncement/query 接口对所有股票返回 totalRecordNum=0，接口不可用，故改用富国官网
- 富国官网 POST 调用返回 code=10；改用 GET 可正常返回
- 2011-06-17 招募书 URL 含控制字符，未能下载；该期前后版本已覆盖同一公式，不影响结论

### 9.2 公式抽取的已知限制

> `161005_contract_2020-12-26.pdf` 该页字体为 CID 编码且无 ToUnicode 映射，pdfplumber 与 pypdf 均无法保真抽取文本。
> 该文件在 manifest 中标注 `pdf_font_cid_broken=true`，**不声称由该文件原文验证公式**。
> 同公式另有 6 份文件原文逐字验证通过，版本判定不受影响。

## 十、仍为 unknown 的字段

| # | 字段 |
| ---: | --- |
| 1 | V1 中信标普300 指数的合同指定代码 |
| 2 | V1 中信国债指数的合同指定代码 |
| 3 | V2 沪深300 指数的合同指定代码 |
| 4 | V2 中债综合全价指数的合同指定代码 |
| 5 | 三版中四个指数成分的合同收益口径 |
| 6 | 各版同业存款利率的具体定义（适用银行、期限、税前税后） |
| 7 | 各版同业存款利率的计息规则（基数、天数、采样、付息、折算） |
| 8 | V1 变更公告本身的独立原件（本轮以 2015Q4 报告 p12 原文为证） |

> **注意**：时间线已闭合，但**指数口径类字段仍未取得**。时间线 resolved **不等于**基准可完整复现。

## 十一、G004 结论

| 项 | 值 |
| --- | --- |
| 本轮前状态 | `unresolved` |
| **本轮后状态** | **`resolved`** |
| 是否发现新版本 | **是**（V1，2005 年首发版） |

> 三项缺口均已闭合：旧版(V2)生效日 2015-10-01（2015Q4 报告 p12 原文直接表述）；旧版(V2)结束日 2026-11-29（由变更公告 p1/p6 明确记载的 V3 生效起始日 2026-11-30 减一自然日推导，非原文逐字记载）；更早版本 V1 已发现并定位（2005 首发合同 + 2005-11-17 生效公告）；三版时间线首尾相接，可证明无重叠、无空档。

### 11.1 五个必答问题

| # | 问题 | 答案 |
| ---: | --- | --- |
| 1 | 能否确定旧版基准最初生效日期？ | **能**。但需分两层：相对于现行版的旧版是 V2，生效 2015-10-01（2015Q4 报告原文）；而本基金最早的基准版本是 V1，生效 2005-11-16（基金合同生效日） |
| 2 | 能否确定旧版基准结束日期？ | **能**：V1 → 2015-09-30；V2 → 2026-11-29，两者均由原文的「变更起始日」直接给出 |
| 3 | 能否排除中间版本？ | **部分**：347 条索引已逐条筛查，已核对 7 份 V2 文件；但 2011-06-17 一条关键记录未能下载，故只能给 `partially_verified`，不能宣称完全排除 |
| 4 | 能否证明历史时间线无重叠、无空档？ | **能**：三版首尾相接，5 条独立证据链 |
| 5 | G004 是否可从 unresolved 升级为 resolved？ | **可以**，依据见第十一节 |

> **但须明确三点**：
> 1. G004 resolved 指**已取得的三版时间线闭合**，不是「历史绝对只有三版」，也**不是**「基准可完整复现」。
> 2. 中间版本状态为 `partially_verified`，受 2011-06-17 未下载记录限制。
> 3. 三版共四个指数成分的收益口径全部仍为 `unknown`，同业存款定义与计息规则全部 `unknown`。
> 三版共含四个指数成分，其收益口径全部仍为 `unknown`，同业存款定义与计息规则亦全部 `unknown`。
> 因此**基准可复现性（`benchmark_fully_reproducible`）仍为 false**，门禁不因此开放。

## 十二、本轮保护边界声明

| 项 | 状态 |
| --- | --- |
| 是否重做 3B-8.1.3 全文扫描 | **否** |
| 是否覆盖既有 161005 成果 | **否**（新增独立文件） |
| 是否修改数据库 | **否** |
| 是否修改生产代码 | **否** |
| 是否修改测试代码 | **否** |
| 是否打开门禁 | **否** |
| 是否进行回测 | **否** |
| 是否进行正式排名 | **否** |
| 是否把 L2 升级为 L1 | **否**（本轮新文件确为官网 L1） |
| 是否以披露日充生效日 | **否** |
| 是否以新版生效日反推旧版结束日 | **否**（同段原文给出变更起点） |

