# Phase 3B-8.2.1 TR映射定向补证补充说明

## 0. 输入与性质

- 输入HEAD：593cf2b1d97c2db1c67a0b25435b94688a697ecd
- 生成时间：2026-12-10T16:09:46
- 本轮性质：定向补证，不重做身份核验
- 依据文件：phase3B8_2_1_evidence_manifest.json，phase3B8_2_1_verification_log.txt
- 上一轮封板：phase3B8_2_0_tr_mapping_evidence.md，结论A=0，B=11，C=1，D=0，E=0
- 上游方案：phase3B8_0_remediation_plan.md之T5节，中证TR指数官方映射目标仍为12个候选取得官方映射文件
- 验证结果：内容C01–C25共25项通过；负向测试T1–T15共15项通过；恢复后基线exit=0

本轮只做检索补证与计数复核，不修改3B-8.2.0封板文件，不修改身份核验结论。

## 1. 结论对照表

| 轮次 | A | B | C | D | E | 合计 | 正式准入 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 3B-8.2.0 | 0 | 11 | 1 | 0 | 0 | 12 | 0/12 |
| 3B-8.2.1本轮 | 0 | 11 | 1 | 0 | 0 | 12 | 0/12 |

数量不变原因说明：

本轮新增的6份家族编制方案经PDF逐字抽取均仅含价格代码1次、H代码0次、全收益/净收益/辅指数0次；TR独立编制方案与930930/000012编制方案在标准名及已试变体下404；通用规则与后缀规则官方明文未取得；000300编制方案p6辅指数句经抽取确认无H00300/N00300代码。因此无一满足同一官方文档同时写出双方代码并陈述派生关系的A标准；B的双边事实单依据仍然成立，C的单边依据仍然成立，故计数维持A=0，B=11，C=1，D=0，E=0。

A标准重申：同一官方文档同时写出价格代码与TR代码，并逐字陈述派生关系。本轮6份方案均无此句，404文件无从验证，故A保持为0。

## 2. 12个候选逐项检索记录卡

顺序按manifest之records顺序排列。检索日期统一为2026-12-10。

### 卡1：399997CNY02 → 399997，状态C

- 候选代码到价格代码：399997CNY02 → 399997
- 口径：net_total_return，官方TR名Baijiu_Net_Return，官方价格名Baijiu_Price
- 本轮检索关键词：399997CNY02，399997，Index Methodology
- 检索网站与栏目：www.csindex.com.cn官网index-detail页，oss-ch.csindex.com.cn静态域，通用规则合同/通知目录
- 检索日期：2026-12-10
- 找到的文件及SHA256：20231208175434-399997_Index_Methodology_cn.pdf，SHA256为62450948684c293063b2fac3307afe40e581d33f38c0d0708b9d1da1099a90ab
- 原文定位与引用：TR事实单无独立PDF；价格单399997factsheet.pdf之p2净收益代码栏列示399997CNY02；价格家族编制方案逐字抽取仅含399997代码1次，H20539与CNY02代码0次，全收益净收益辅指数及TR字样0次；基本信息JSON确认CNY02身份
- 直接支持的事实：价格端净收益栏存在CNY02代码，基本信息JSON确认身份，价格家族方案佐证价格口径
- 仍然不能支持的事实：无TR端独立factsheet PDF，价格方案无TR字样，到不了B，更到不了A
- 最终状态及判定理由：维持C。无独立factsheet PDF，仅基本信息JSON加价格单净收益栏，故维持C，不升B，不升A

### 卡2：H00012 → 000012，状态B

- 候选代码到价格代码：H00012 → 000012
- 口径：bond_clean_price，官方TR名Treasury_Net_Price_TR，官方价格名Treasury_Price
- 本轮检索关键词：H00012，000012，Index Methodology
- 检索网站与栏目：www.csindex.com.cn官网index-detail页，oss-ch.csindex.com.cn静态域，通用规则合同/通知目录
- 检索日期：2026-12-10
- 找到的文件及SHA256：本轮无新增文件，000012编制方案未取得，登记为official_source_not_found
- 原文定位与引用：TR事实单H00012factsheet.pdf之p1/p2衍生指数栏给出名称代码类型；价格单000012factsheet.pdf之p2衍生清单列示H00012
- 直接支持的事实：TR端给出名称代码类型，价格端衍生清单列示H00012，双边事实单互印
- 仍然不能支持的事实：无同一文档同时写出双方代码并陈述派生关系的逐字句，000012方案未取得，不升A
- 最终状态及判定理由：维持B。双边事实单依据仍然成立，但无逐字映射句，故不升A

### 卡3：H00016 → 000016，状态B

- 候选代码到价格代码：H00016 → 000016
- 口径：gross_total_return，官方TR名SSE50_TR，官方价格名SSE50_Price
- 本轮检索关键词：H00016，000016，Index Methodology
- 检索网站与栏目：www.csindex.com.cn官网index-detail页，oss-ch.csindex.com.cn静态域，通用规则合同/通知目录
- 检索日期：2026-12-10
- 找到的文件及SHA256：000016_Index_Methodology_cn.pdf，SHA256为e8f1ce6045b7f91305fb28a1c898f61fceae8e2159ce665742d12fa4f8ceb5df
- 原文定位与引用：TR事实单H00016factsheet.pdf之p1/p2全收益指数栏；价格单000016factsheet.pdf之p2衍生清单列示H00016；家族编制方案逐字抽取仅含000016价格代码1次，H00016代码0次，全收益净收益辅指数0次
- 直接支持的事实：TR端给出名称代码类型，价格端衍生清单列示H00016，基日基点相符；家族方案佐证价格口径
- 仍然不能支持的事实：无同一文档逐字句，家族方案抽取H代码0次，不升A
- 最终状态及判定理由：维持B。双边互印成立，新增方案无映射句，故不升A

### 卡4：H00300 → 000300，状态B

- 候选代码到价格代码：H00300 → 000300
- 口径：gross_total_return，官方TR名HS300_TR，官方价格名HS300_Price
- 本轮检索关键词：H00300，000300，Index Methodology
- 检索网站与栏目：www.csindex.com.cn官网index-detail页，oss-ch.csindex.com.cn静态域，通用规则合同/通知目录
- 检索日期：2026-12-10
- 找到的文件及SHA256：本轮无新增文件；沿用000300_Index_Methodology_cn.pdf；H00300独立方案未取得，登记为official_source_not_found
- 原文定位与引用：TR事实单H00300factsheet.pdf之p1/p2全收益指数栏；价格单000300factsheet.pdf之p2衍生清单列示H00300；000300编制方案p6辅指数句经抽取确认仅指数名层级，无H00300与N00300代码
- 直接支持的事实：TR端确认名称代码，价格端衍生清单列示H00300；000300方案辅指数句名称层面佐证
- 仍然不能支持的事实：辅指数句无H代码，H00300独立方案未取得，不升A
- 最终状态及判定理由：维持B。bilateral_factsheet_plus_methodology成立，但辅指数句仅名称层面，故不升A

### 卡5：H00905 → 000905，状态B

- 候选代码到价格代码：H00905 → 000905
- 口径：gross_total_return，官方TR名Smallcap500_TR，官方价格名Smallcap500_Price
- 本轮检索关键词：H00905，000905，Index Methodology
- 检索网站与栏目：www.csindex.com.cn官网index-detail页，oss-ch.csindex.com.cn静态域，通用规则合同/通知目录
- 检索日期：2026-12-10
- 找到的文件及SHA256：000905_Index_Methodology_cn.pdf，SHA256为6109ad8390fdad70ed807c799309f7d5cabc1cd949d45754704c7a8acf4d1933
- 原文定位与引用：TR事实单H00905factsheet.pdf之p1/p2全收益指数栏确认中证500全收益H00905；价格单000905factsheet.pdf之p2衍生清单列示同代码；家族编制方案逐字抽取仅含000905价格代码1次，H00905代码0次，全收益净收益辅指数0次
- 直接支持的事实：TR端确认名称代码类型，价格端衍生清单列示同代码；官方H00905事实单证伪D质疑，第三方债券命名污染已排除
- 仍然不能支持的事实：无同一文档逐字句，家族方案抽取H代码0次，不升A
- 最终状态及判定理由：维持B。双边互印成立，第三方污染已排除但仍无逐字句，故不升A

### 卡6：H00906 → 000906，状态B

- 候选代码到价格代码：H00906 → 000906
- 口径：gross_total_return，官方TR名CSI800_TR，官方价格名CSI800_Price
- 本轮检索关键词：H00906，000906，Index Methodology
- 检索网站与栏目：www.csindex.com.cn官网index-detail页，oss-ch.csindex.com.cn静态域，通用规则合同/通知目录
- 检索日期：2026-12-10
- 找到的文件及SHA256：本轮无新增文件；000906家族编制方案本轮未检索
- 原文定位与引用：TR事实单H00906factsheet.pdf之p1/p2全收益指数栏；价格单000906factsheet.pdf之p2衍生清单列示H00906
- 直接支持的事实：TR端给出名称代码类型，价格端衍生清单列示H00906；第三方H00976冲突已被官方H00906事实单与基本信息JSON证伪，不影响映射
- 仍然不能支持的事实：无同一文档逐字句，不升A
- 最终状态及判定理由：维持B。双边互印成立，第三方H00976说法已证伪，仅作备注，映射不变，不升A

### 卡7：H00922 → 000922，状态B

- 候选代码到价格代码：H00922 → 000922
- 口径：gross_total_return，官方TR名Dividend_TR，官方价格名Dividend_Price
- 本轮检索关键词：H00922，000922，Index Methodology
- 检索网站与栏目：www.csindex.com.cn官网index-detail页，oss-ch.csindex.com.cn静态域，通用规则合同/通知目录
- 检索日期：2026-12-10
- 找到的文件及SHA256：000922_Index_Methodology_cn.pdf，SHA256为6b8053f02ca87a0e32f79075fbe1ca107b5b952c4ca5bd4afb5b8ff4666f4991
- 原文定位与引用：TR事实单H00922factsheet.pdf之p1/p2全收益指数栏；价格单000922factsheet.pdf之p2衍生清单列示H00922；家族编制方案逐字抽取仅含000922价格代码1次，H00922代码0次，全收益净收益辅指数0次
- 直接支持的事实：TR端给出名称代码类型，价格端衍生清单列示H00922，基日基点相符；家族方案佐证价格口径
- 仍然不能支持的事实：无同一文档逐字句，家族方案抽取H代码0次，不升A
- 最终状态及判定理由：维持B。双边互印成立，新增方案无映射句，故不升A

### 卡8：H00942 → 000942，状态B

- 候选代码到价格代码：H00942 → 000942
- 口径：gross_total_return，官方TR名Inland_Consumption_TR，官方价格名Inland_Consumption_Price
- 本轮检索关键词：H00942，000942，Index Methodology
- 检索网站与栏目：www.csindex.com.cn官网index-detail页，oss-ch.csindex.com.cn静态域，通用规则合同/通知目录
- 检索日期：2026-12-10
- 找到的文件及SHA256：000942_Index_Methodology_cn.pdf，SHA256为e2893e60254074f9988a2f9e851f46ab3d0710b116eb078b337e138c317bf0ba
- 原文定位与引用：TR事实单H00942factsheet.pdf之p1/p2全收益指数栏；价格单000942factsheet.pdf之p2衍生清单列示H00942；家族编制方案逐字抽取仅含000942价格代码1次，H00942代码0次，全收益净收益辅指数0次
- 直接支持的事实：TR端给出名称代码类型，价格端衍生清单列示H00942，基日基点相符；家族方案佐证价格口径
- 仍然不能支持的事实：无同一文档逐字句，家族方案抽取H代码0次，不升A
- 最终状态及判定理由：维持B。双边互印成立，新增方案无映射句，故不升A

### 卡9：H20184 → H30184，状态B

- 候选代码到价格代码：H20184 → H30184
- 口径：gross_total_return，官方TR名Semiconductor_TR，官方价格名Semiconductor_Price
- 本轮检索关键词：H20184，H30184，Index Methodology
- 检索网站与栏目：www.csindex.com.cn官网index-detail页，oss-ch.csindex.com.cn静态域，通用规则合同/通知目录
- 检索日期：2026-12-10
- 找到的文件及SHA256：H30184_Index_Methodology_cn.pdf，SHA256为8b7de8a81c93e5f7d7b2f052484d90a465fdb67c9b322bee5a8f14e3bc0179e7；H20184独立方案未取得，登记为official_source_not_found
- 原文定位与引用：TR事实单H20184factsheet.pdf之p1/p2全收益指数栏；价格单H30184factsheet.pdf之p2衍生清单列示H20184；H30184家族编制方案逐字抽取仅含H30184价格代码1次，H20184代码0次，全收益净收益辅指数0次
- 直接支持的事实：TR端给出名称代码，价格H30184衍生清单列示H20184，87样本交叉核对；H30184家族方案佐证价格口径
- 仍然不能支持的事实：H20184无独立编制方案，家族方案抽取H代码0次，不升A
- 最终状态及判定理由：维持B。TR无独立编制方案，故不升A

### 卡10：H20539 → 399997，状态B

- 候选代码到价格代码：H20539 → 399997
- 口径：gross_total_return，官方TR名Baijiu_TR，官方价格名Baijiu_Price
- 本轮检索关键词：H20539，399997，Index Methodology
- 检索网站与栏目：www.csindex.com.cn官网index-detail页，oss-ch.csindex.com.cn静态域，通用规则合同/通知目录
- 检索日期：2026-12-10
- 找到的文件及SHA256：20231208175434-399997_Index_Methodology_cn.pdf，SHA256为62450948684c293063b2fac3307afe40e581d33f38c0d0708b9d1da1099a90ab；H20539独立方案未取得，登记为official_source_not_found
- 原文定位与引用：TR事实单H20539factsheet.pdf之p1/p2全收益指数栏；价格单399997factsheet.pdf之p2衍生清单列示H20539；价格家族编制方案逐字抽取仅含399997代码1次，H20539代码0次，TR字样0次
- 直接支持的事实：TR端给出名称代码，价格399997衍生清单列示H20539；价格家族方案佐证价格口径
- 仍然不能支持的事实：H20539无独立方案且价格方案无TR字样，不升A；未解决备注见下
- 最终状态及判定理由：维持B。双边互印成立，但TR无独立方案且价格方案无TR字样，故不升A
- 未解决备注：第三方转载称价格为H30539与登记399997不一致一事，仅作未解决备注，映射不改，第三方不计证据

### 卡11：H20930 → 930930，状态B

- 候选代码到价格代码：H20930 → 930930
- 口径：gross_total_return，官方TR名HK_Connect_Composite_TR，官方价格名HK_Connect_Composite_Price
- 本轮检索关键词：H20930，930930，Index Methodology
- 检索网站与栏目：www.csindex.com.cn官网index-detail页，oss-ch.csindex.com.cn静态域，通用规则合同/通知目录
- 检索日期：2026-12-10
- 找到的文件及SHA256：本轮无新增文件；930930编制方案未取得，标准名与592_930930及日期前缀变体均登记为official_source_not_found
- 原文定位与引用：TR事实单H20930factsheet.pdf之p1/p2全收益指数栏；价格单930930factsheet.pdf之p2衍生清单列示H20930
- 直接支持的事实：TR端给出名称代码，价格930930衍生清单列示H20930，663样本交叉核对
- 仍然不能支持的事实：H20930无独立方案且价格方案未取得，不升A
- 最终状态及判定理由：维持B。双边互印维持B，方案缺失故不升A

### 卡12：N00012 → 000012，状态B

- 候选代码到价格代码：N00012 → 000012
- 口径：bond_interest_reinvestment，官方TR名Treasury_Interest_Reinvest_TR，官方价格名Treasury_Price
- 本轮检索关键词：N00012，000012，Index Methodology
- 检索网站与栏目：www.csindex.com.cn官网index-detail页，oss-ch静态域，通用规则合同目录
- 检索日期：2026-12-10
- 找到的文件及SHA256：本轮无新增文件；000012编制方案未取得，登记为official_source_not_found
- 原文定位与引用：TR事实单N00012factsheet.pdf之p1/p2衍生指数栏确认利息再投资名称代码；价格单000012factsheet.pdf之p2衍生清单列示N00012
- 直接支持的事实：TR端确认利息再投资名称代码，价格端衍生清单列示N00012；口径与H00012分离，不得合并
- 仍然不能支持的事实：无同一文档逐字句，不升A；不得与H00012合并
- 最终状态及判定理由：维持B。双边互印存在但无逐字句，故不升A

## 3. 新增文件清单

本轮新增6份编制方案PDF，均来自oss-ch静态域，发布方为中证指数有限公司。字节数与SHA256从manifest抄录。

| 文件 | 字节数 | SHA256 | 对应候选 |
| --- | --- | --- | --- |
| 000016_Index_Methodology_cn.pdf | 138004 | e8f1ce6045b7f91305fb28a1c898f61fceae8e2159ce665742d12fa4f8ceb5df | H00016 |
| 000905_Index_Methodology_cn.pdf | 185201 | 6109ad8390fdad70ed807c799309f7d5cabc1cd949d45754704c7a8acf4d1933 | H00905 |
| 000922_Index_Methodology_cn.pdf | 1137267 | 6b8053f02ca87a0e32f79075fbe1ca107b5b952c4ca5bd4afb5b8ff4666f4991 | H00922 |
| 000942_Index_Methodology_cn.pdf | 145567 | e2893e60254074f9988a2f9e851f46ab3d0710b116eb078b337e138c317bf0ba | H00942 |
| 20231208175434-399997_Index_Methodology_cn.pdf | 334506 | 62450948684c293063b2fac3307afe40e581d33f38c0d0708b9d1da1099a90ab | H20539与399997CNY02共用 |
| H30184_Index_Methodology_cn.pdf | 457088 | 8b7de8a81c93e5f7d7b2f052484d90a465fdb67c9b322bee5a8f14e3bc0179e7 | H20184 |

存放目录：reports/evidence/phase3B8_2_1/raw_official_new

抽取结论统一为：仅含价格代码1次，H代码0次，全收益与净收益与辅指数0次，无逐字映射句。

编制方案页数以PDF实际页数为准，本轮仅做逐字抽取计数，不据此升级状态。

## 4. 404清单

以下文件在标准名及已试变体下均返回404，登记为official_source_not_found，检索日期2026-12-10。

| 文件 | 已试变体 | 状态 |
| --- | --- | --- |
| H20184_Index_Methodology_cn.pdf | oss-ch静态域标准名1个 | 404 |
| H20539_Index_Methodology_cn.pdf | oss-ch静态域标准名1个 | 404 |
| H20930_Index_Methodology_cn.pdf | oss-ch静态域标准名1个 | 404 |
| H00300_Index_Methodology_cn.pdf | oss-ch静态域标准名1个 | 404 |
| 930930_Index_Methodology_cn.pdf | 标准名，592_930930变体，日期前缀变体，共3个 | 404 |
| 000012_Index_Methodology_cn.pdf | oss-ch静态域标准名1个 | 404 |

另有通用规则与后缀规则官方明文未取得，不计入映射证据。

## 5. 保护边界声明

- 未改app/tests/data/数据库：本轮仅新增证据PDF与报告文档，未修改应用代码、测试代码、数据文件与正式数据库
- 数据库data/fund_agent.db仅做只读校验，预期与实际SHA一致，db_sha_match为真，不存在写入
- 347条索引指161005轮无关事项，本轮不涉及
- 三门禁false：gates_all_false为真，无回测，无正式排名，无数据库写入
- 未回测未排名：no_backtest为真，no_formal_ranking为真
- 3B-8.2.0封板文件未改动：manifest与报告SHA与字节数已登记，保持原值，不重写封板

## 6. G004式结论

本轮未发现可升级A的官方映射证据，正式准入仍0/12。

B维持11个，双边事实单依据成立但均缺同一文档逐字句；C维持1个，CNY02无独立factsheet PDF。

三门禁保持关闭，后续仍需官方逐字映射句方可升级A。

## 7. 新增6份编制方案PDF独立全文抽取验证

本节为独立全文扫描证据，与正文检索卡相互印证，不改变A=0、B=11、C=1、D=0、E=0结论。

扫描方法：pdfplumber逐页extract_text全册扫描，非单页结果；空页或异常页记为失败页。manifest顶层full_text_scan记录每份文件的页数、成功数、失败数、是否完整、价格代码与TR代码及关键词命中数与页码、命中上下文与结论。

| 文件 | 总页数 | 提取成功页数 | 失败页数 | 是否完整 | 价格代码命中 | 页码 | TR命中 | 关键词命中 | 结论 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 000016_Index_Methodology_cn.pdf | 2 | 2 | 0 | 是 | 000016命中1次 | [1] | H00016命中0次 | 全收益0次、净收益0次、辅指数0次 | verified_no_mapping_sentence |
| 000905_Index_Methodology_cn.pdf | 3 | 3 | 0 | 是 | 000905命中1次 | [1] | H00905命中0次 | 全收益0次、净收益0次、辅指数0次 | verified_no_mapping_sentence |
| 000922_Index_Methodology_cn.pdf | 3 | 3 | 0 | 是 | 000922命中1次 | [1] | H00922命中0次 | 全收益0次、净收益0次、辅指数0次 | verified_no_mapping_sentence |
| 000942_Index_Methodology_cn.pdf | 3 | 3 | 0 | 是 | 000942命中1次 | [1] | H00942命中0次 | 全收益0次、净收益0次、辅指数0次 | verified_no_mapping_sentence |
| 20231208175434-399997_Index_Methodology_cn.pdf | 2 | 2 | 0 | 是 | 399997命中1次 | [1] | H20539命中0次、399997CNY02命中0次 | 全收益0次、净收益0次、辅指数0次 | verified_no_mapping_sentence |
| H30184_Index_Methodology_cn.pdf | 2 | 2 | 0 | 是 | H30184命中1次 | [1] | H20184命中0次 | 全收益0次、净收益0次、辅指数0次 | verified_no_mapping_sentence |

四段式区分声明：完整性验证指逐页抽取是否全部成功；抽取验证指文本是否可读可计数；命中统计指字面量出现次数与页码；映射判断指是否达到同一文档逐字陈述派生关系的A标准。四者不可混同，完整性验证不等于抽取验证，抽取验证不等于命中统计，命中统计不等于映射判断。

三禁令声明：同页出现不等于直接映射；价格代码出现不等于升级A；关键词未命中不等于规则不存在。本轮6份方案均仅价格代码出现一次且无TR字样，故维持B/C不变，不升级A。

## 8. T13/T14补强说明

### 8.1 T13 真实PDF内容篡改（tag 13）
- 对象：raw_official_new/000016_Index_Methodology_cn.pdf，原件SHA见验证日志T13行，字节数138004。
- 做法：先二进制等长替换 b000016 -> b000017，raw出现12次；前置抽取判定页数相同但文本不变（含新字面量为假），attempt1判FAIL；随即重试为解码后内容流等长替换（同一字面量对），临时副本字节数139445，SHA见日志T13 tmp_sha行。
- 修改页码：第1页；修改前片段含指数代码000016、旧字面量命中1次，修改后同位置为000017、旧字面量命中0次、新字面量命中1次，manifest记录保持1次不变。
- 临时manifest同步了files_new与full_text_scan两处path/sha256/bytes，命中数、命中页、上下文保持原记录。
- 预期失败断言C18/C20/C21，实际失败断言C18/C20/C21，rc=1，无SHA类断言；原件SHA复核不变；临时目录随基线统一清理。

### 8.2 T14 非首个上下文篡改（tag 14）
- 做法：统计各文件hit_contexts数量，6份均为1；选000016文件，在临时manifest为其追加第二上下文，page取真实存在的第1页、literal取其价格代码000016、context取经抽取确认不在该页文本中的VERIFIER_PROBE_NONEXISTENT_000016。
- 验证器因上下文逐项检查失败，预期C21，实际C21，rc=1，无其他越界。

### 8.3 结论
- 内容验证总数：C01-C25共25项通过；负向测试15/15通过；恢复后基线rc=0。
- C级以下结论与门禁均未变：A=0、B=11、C=1、D=0、E=0，三门禁保持关闭。
- T15 双虚假上下文（tag 15）：在000016文件hit_contexts末尾追加VERIFIER_PROBE_NONEXISTENT_A/B两条虚假上下文，两个虚假上下文均被C21逐项识别，明细同时含i1/i2，预期C21/实际C21/rc=1/越界0。
