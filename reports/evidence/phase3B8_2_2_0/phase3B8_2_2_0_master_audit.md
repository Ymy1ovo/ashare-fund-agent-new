# Phase 3B-8.2.2.0 12候选逐项审计主报告

Conclusion: A=0, B=11, C=1, D=0, E=0; Quality: Q1=0, Q2=7, Q3=3, Q4=2, Q5=0; formal admission 0 of 12.
input_head=4a00910509c431e23f032cc5ff14e30e778d5527 generated_at=2026-12-10T16:32:49

## 一、来源说明
akshare.stock_zh_index_hist_csindex第三方库转发，L3，非中证官方直连；域名非csindex官方；仅存解析后JSON，无原始HTTP响应归档；首次/实际获取2026-11-27；本轮不重复拉取；修订风险unknown。

## 二、完整性统计
- 399997CNY02: rows=4349 range=20040101~20261126 dup=[] ooo=0 null=0 zero_neg=0 flat=1 basic_match=True
- H00012: rows=3376 range=20040101~20261126 dup=[] ooo=0 null=0 zero_neg=0 flat=450 basic_match=True
- H00016: rows=5563 range=20040101~20261126 dup=[] ooo=0 null=0 zero_neg=0 flat=3 basic_match=True
- H00300: rows=5321 range=20040101~20261126 dup=[] ooo=0 null=0 zero_neg=0 flat=1 basic_match=True
- H00905: rows=5321 range=20040101~20261126 dup=[] ooo=0 null=0 zero_neg=0 flat=1 basic_match=True
- H00906: rows=5321 range=20040101~20261126 dup=[] ooo=0 null=0 zero_neg=0 flat=2 basic_match=True
- H00922: rows=5321 range=20040101~20261126 dup=[] ooo=0 null=0 zero_neg=0 flat=2 basic_match=True
- H00942: rows=5321 range=20040101~20261126 dup=[] ooo=0 null=0 zero_neg=0 flat=2 basic_match=True
- H20184: rows=5320 range=20040101~20261126 dup=[] ooo=0 null=0 zero_neg=1 flat=2 basic_match=True
- H20539: rows=4350 range=20040101~20261126 dup=[] ooo=0 null=0 zero_neg=0 flat=3 basic_match=True
- H20930: rows=3003 range=20040101~20261126 dup=[] ooo=0 null=0 zero_neg=0 flat=33 basic_match=True
- N00012: rows=3376 range=20040101~20261126 dup=[] ooo=0 null=0 zero_neg=0 flat=8 basic_match=True

## 三、口径复算
公式=(close-prev)/prev*100，容差0.06百分点，仅对changePct非空行复算。
- 399997CNY02: n=4348 mismatch=0 maxdiff=0.005414
- H00012: n=3374 mismatch=0 maxdiff=0.013129
- H00016: n=3457 mismatch=0 maxdiff=0.026027
- H00300: n=3458 mismatch=0 maxdiff=0.015307
- H00905: n=3458 mismatch=0 maxdiff=0.010688
- H00906: n=3458 mismatch=0 maxdiff=0.015432
- H00922: n=3457 mismatch=0 maxdiff=0.005246
- H00942: n=3457 mismatch=0 maxdiff=0.005126
- H20184: n=3262 mismatch=1 maxdiff=100.0
- H20539: n=4349 mismatch=0 maxdiff=0.005313
- H20930: n=3002 mismatch=0 maxdiff=0.026065
- N00012: n=3374 mismatch=0 maxdiff=0.010616

## 四、时点可用性
observation=tradeDate区间；publication全部unknown；retrieval=2026-11-27；revision=unknown。严禁retrieval代publication。
- 399997CNY02: obs=20040101~20261126 pub=unknown
- H00012: obs=20040101~20261126 pub=unknown
- H00016: obs=20040101~20261126 pub=unknown
- H00300: obs=20040101~20261126 pub=unknown
- H00905: obs=20040101~20261126 pub=unknown
- H00906: obs=20040101~20261126 pub=unknown
- H00922: obs=20040101~20261126 pub=unknown
- H00942: obs=20040101~20261126 pub=unknown
- H20184: obs=20040101~20261126 pub=unknown
- H20539: obs=20040101~20261126 pub=unknown
- H20930: obs=20040101~20261126 pub=unknown
- N00012: obs=20040101~20261126 pub=unknown

## 五、交叉核验
basic↔hist身份一致逐项实测；TR与价格序列不直接比较（口径不同）；factsheet无可比对日收盘点位，记unavailable。

## 六、评级结论
Q2=7[H00016,H00300,H00905,H00906,H00922,H00942,H20539]；Q3=3[399997CNY02,H20184,H20930]；Q4=2[H00012,N00012]；Q1=0,Q5=0。维持，不美化。
- 399997CNY02 Q3: 2004-2008占位行；净口径C映射；来源L3非官方直连；复算零超差
- H00012 Q4: mapping_verified=0；coverage unknown；债券口径需官方发布证据
- H00016 Q2: 来源L3非官方直连；数据干净复算零超差；历史时点可用性缺失
- H00300 Q2: 来源L3非官方直连；数据干净复算零超差；历史时点可用性缺失
- H00905 Q2: 来源L3非官方直连；数据干净复算零超差；历史时点可用性缺失
- H00906 Q2: 来源L3非官方直连；数据干净复算零超差；历史时点可用性缺失
- H00922 Q2: 来源L3非官方直连；数据干净复算零超差；历史时点可用性缺失
- H00942 Q2: 来源L3非官方直连；数据干净复算零超差；历史时点可用性缺失
- H20184 Q3: 2013-06-28零点位异常1处；来源L3非官方直连；复算1处超差如实记录
- H20539 Q2: 来源L3非官方直连；数据干净复算零超差；历史时点可用性缺失
- H20930 Q3: coverage unknown；历史起点晚；来源L3非官方直连；复算零超差
- N00012 Q4: mapping_verified=0；coverage unknown；债券口径需官方发布证据

## 逐项卡片
### 399997CNY02 | 399997 | net_total_return | C | Q3
- rows=4349 range=20040101~20261126 maxAbs=9.79@20240926 flat=1 gaps_n=5 suspect=True
- recompute n=4348 mm=0 maxdiff=0.005414 pub=unknown src=L3
- 结论: 2004-2008占位行；净口径C映射；来源L3非官方直连；复算零超差
### H00012 | 000012 | bond_clean_price | B | Q4
- rows=3376 range=20040101~20261126 maxAbs=0.51@20130510 flat=450 gaps_n=5 suspect=True
- recompute n=3374 mm=0 maxdiff=0.013129 pub=unknown src=L3
- 结论: mapping_verified=0；coverage unknown；债券口径需官方发布证据
### H00016 | 000016 | gross_total_return | B | Q2
- rows=5563 range=20040101~20261126 maxAbs=-9.38@20150824 flat=3 gaps_n=7 suspect=False
- recompute n=3457 mm=0 maxdiff=0.026027 pub=unknown src=L3
- 结论: 来源L3非官方直连；数据干净复算零超差；历史时点可用性缺失
### H00300 | 000300 | gross_total_return | B | Q2
- rows=5321 range=20040101~20261126 maxAbs=-8.75@20150824 flat=1 gaps_n=7 suspect=True
- recompute n=3458 mm=0 maxdiff=0.015307 pub=unknown src=L3
- 结论: 来源L3非官方直连；数据干净复算零超差；历史时点可用性缺失
### H00905 | 000905 | gross_total_return | B | Q2
- rows=5321 range=20040101~20261126 maxAbs=10.41@20240930 flat=1 gaps_n=7 suspect=True
- recompute n=3458 mm=0 maxdiff=0.010688 pub=unknown src=L3
- 结论: 来源L3非官方直连；数据干净复算零超差；历史时点可用性缺失
### H00906 | 000906 | gross_total_return | B | Q2
- rows=5321 range=20040101~20261126 maxAbs=8.96@20240930 flat=2 gaps_n=7 suspect=True
- recompute n=3458 mm=0 maxdiff=0.015432 pub=unknown src=L3
- 结论: 来源L3非官方直连；数据干净复算零超差；历史时点可用性缺失
### H00922 | 000922 | gross_total_return | B | Q2
- rows=5321 range=20040101~20261126 maxAbs=-8.91@20200203 flat=2 gaps_n=7 suspect=True
- recompute n=3457 mm=0 maxdiff=0.005246 pub=unknown src=L3
- 结论: 来源L3非官方直连；数据干净复算零超差；历史时点可用性缺失
### H00942 | 000942 | gross_total_return | B | Q2
- rows=5321 range=20040101~20261126 maxAbs=-8.58@20150727 flat=2 gaps_n=7 suspect=True
- recompute n=3457 mm=0 maxdiff=0.005126 pub=unknown src=L3
- 结论: 来源L3非官方直连；数据干净复算零超差；历史时点可用性缺失
### H20184 | H30184 | gross_total_return | B | Q3
- rows=5320 range=20040101~20261126 maxAbs=16.61@20241008 flat=2 gaps_n=7 suspect=False
- recompute n=3262 mm=1 maxdiff=100.0 pub=unknown src=L3
- 结论: 2013-06-28零点位异常1处；来源L3非官方直连；复算1处超差如实记录
### H20539 | 399997 | gross_total_return | B | Q2
- rows=4350 range=20040101~20261126 maxAbs=9.79@20240926 flat=3 gaps_n=5 suspect=True
- recompute n=4349 mm=0 maxdiff=0.005313 pub=unknown src=L3
- 结论: 来源L3非官方直连；数据干净复算零超差；历史时点可用性缺失
### H20930 | 930930 | gross_total_return | B | Q3
- rows=3003 range=20040101~20261126 maxAbs=-13.72@20250407 flat=33 gaps_n=1 suspect=True
- recompute n=3002 mm=0 maxdiff=0.026065 pub=unknown src=L3
- 结论: coverage unknown；历史起点晚；来源L3非官方直连；复算零超差
### N00012 | 000012 | bond_interest_reinvestment | B | Q4
- rows=3376 range=20040101~20261126 maxAbs=0.1@20130218 flat=8 gaps_n=5 suspect=True
- recompute n=3374 mm=0 maxdiff=0.010616 pub=unknown src=L3
- 结论: mapping_verified=0；coverage unknown；债券口径需官方发布证据

## 检索过程与缺口
单批拉取2026-11-27；44/44 SHA与manifest一致；缺口只报自然日间隔，calendar=unknown，不判定休市缺失；首行占位嫌疑指20040101整数基点行。

## 保护声明
三门禁全false，只读校验DB SHA，不写库，不回测，不做正式排名；未改动封板文件与app/tests/data。
