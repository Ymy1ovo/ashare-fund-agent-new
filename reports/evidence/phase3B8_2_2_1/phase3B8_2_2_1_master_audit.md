# Phase 3B-8.2.2.1 12候选重拉取与修订审计主报告

Conclusion: A=0, B=11, C=1, D=0, E=0; Quality: Q1=0, Q2=7, Q3=3, Q4=2, Q5=0; formal admission 0 of 12.
input_head=1d9ef50dd4da840424a4e9a905b6fd5ceb7ca950 generated_at=2026-12-10T16:50:38
counts=A0/B11/C1; Q1=0/Q2=7/Q3=3/Q4=2/Q5=0; 维持与3B-8.2.1一致，本轮不升级不降级映射。

一、来源说明
akshare.stock_zh_index_hist_csindex第三方库转发，L3，非中证官方直连；域名非csindex官方；仅存解析后JSON，无原始HTTP响应归档；首次获取2026-11-27；本轮重拉取至2026-12-09，每候选+9行，重叠日close/change/changePct差异0行，删除0行；第二来源结论unavailable。
Q1不可达原因：缺L1/L2直连与独立交叉验证，全12条均被封顶至Q2或更差。change/changePct仅为数据附带字段，不作为口径保证。

二、完整性统计
- 399997CNY02: rows=4349 range=20040101~20261126 dup=[] ooo=0 null=0 zero_neg=0 flat=1 basic_match=True refetch_rows=4358 refetch_dmax=20261209
- H00012: rows=3376 range=20040101~20261126 dup=[] ooo=0 null=0 zero_neg=0 flat=450 basic_match=True refetch_rows=3385 refetch_dmax=20261209
- H00016: rows=5563 range=20040101~20261126 dup=[] ooo=0 null=0 zero_neg=0 flat=3 basic_match=True refetch_rows=5572 refetch_dmax=20261209
- H00300: rows=5321 range=20040101~20261126 dup=[] ooo=0 null=0 zero_neg=0 flat=1 basic_match=True refetch_rows=5330 refetch_dmax=20261209
- H00905: rows=5321 range=20040101~20261126 dup=[] ooo=0 null=0 zero_neg=0 flat=1 basic_match=True refetch_rows=5330 refetch_dmax=20261209
- H00906: rows=5321 range=20040101~20261126 dup=[] ooo=0 null=0 zero_neg=0 flat=2 basic_match=True refetch_rows=5330 refetch_dmax=20261209
- H00922: rows=5321 range=20040101~20261126 dup=[] ooo=0 null=0 zero_neg=0 flat=2 basic_match=True refetch_rows=5330 refetch_dmax=20261209
- H00942: rows=5321 range=20040101~20261126 dup=[] ooo=0 null=0 zero_neg=0 flat=2 basic_match=True refetch_rows=5330 refetch_dmax=20261209
- H20184: rows=5320 range=20040101~20261126 dup=[] ooo=0 null=0 zero_neg=1 flat=2 basic_match=True refetch_rows=5329 refetch_dmax=20261209
- H20539: rows=4350 range=20040101~20261126 dup=[] ooo=0 null=0 zero_neg=0 flat=3 basic_match=True refetch_rows=4359 refetch_dmax=20261209
- H20930: rows=3003 range=20040101~20261126 dup=[] ooo=0 null=0 zero_neg=0 flat=33 basic_match=True refetch_rows=3012 refetch_dmax=20261209
- N00012: rows=3376 range=20040101~20261126 dup=[] ooo=0 null=0 zero_neg=0 flat=8 basic_match=True refetch_rows=3385 refetch_dmax=20261209

三、口径复算
公式=(close-prev)/prev*100，容差0.06百分点，仅对changePct非空行复算。change/changePct仅为数据附带字段。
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
H20184唯一mismatch=1，系2013-06-28 close=0.0导致，前日2013-06-27 close=1547.19，零点位保留未修复。399997CNY02首行占位行保留未修复。

四、时点可用性
observation=tradeDate区间；publication全12条为unknown；retrieval=2026-11-27，refetch=2026-12-09；revision=unknown。严禁retrieval代publication。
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

五、交叉核验
basic↔hist身份一致逐项实测均True；TR与价格序列不直接比较（口径不同）；factsheet无可比对日收盘点位，记unavailable；第二来源探测结论unavailable（详见source_comparison.csv与原始探测文件）。

六、评级结论
Q2=7[H00016,H00300,H00905,H00906,H00922,H00942,H20539]；Q3=3[399997CNY02,H20184,H20930]；Q4=2[H00012,N00012]；Q1=0,Q5=0。维持，不美化。评级由scripts/audit_8_2_2_1/grading.py同一函数计算。
- 399997CNY02 Q3: 来源L3非官方直连；无独立交叉验证；净口径C映射；2004-2008占位行；复算零超差
- H00012 Q4: 来源L3非官方直连；无独立交叉验证；coverage unknown；mapping_verified=0；债券口径需官方发布证据
- H00016 Q2: 来源L3非官方直连；无独立交叉验证；数据干净复算零超差；历史时点可用性缺失
- H00300 Q2: 来源L3非官方直连；无独立交叉验证；数据干净复算零超差；历史时点可用性缺失
- H00905 Q2: 来源L3非官方直连；无独立交叉验证；数据干净复算零超差；历史时点可用性缺失
- H00906 Q2: 来源L3非官方直连；无独立交叉验证；数据干净复算零超差；历史时点可用性缺失
- H00922 Q2: 来源L3非官方直连；无独立交叉验证；数据干净复算零超差；历史时点可用性缺失
- H00942 Q2: 来源L3非官方直连；无独立交叉验证；数据干净复算零超差；历史时点可用性缺失
- H20184 Q3: 来源L3非官方直连；无独立交叉验证；2013-06-28零点位异常1处；复算1处超差如实记录
- H20539 Q2: 来源L3非官方直连；无独立交叉验证；数据干净复算零超差；历史时点可用性缺失
- H20930 Q3: 来源L3非官方直连；无独立交叉验证；coverage unknown；历史起点晚；复算零超差
- N00012 Q4: 来源L3非官方直连；无独立交叉验证；coverage unknown；mapping_verified=0；债券口径需官方发布证据

逐项卡片
### 399997CNY02 | 399997 | net_total_return | C | Q3
- rows=4349 range=20040101~20261126 maxAbs=9.79@20240926 flat=1 gaps_n=5 suspect=True refetch=4358/20261209
- recompute n=4348 mm=0 maxdiff=0.005414 pub=unknown src=L3 rev_close_diff=0
- 结论: 来源L3非官方直连；无独立交叉验证；净口径C映射；2004-2008占位行；复算零超差
### H00012 | 000012 | bond_clean_price | B | Q4
- rows=3376 range=20040101~20261126 maxAbs=0.51@20130510 flat=450 gaps_n=5 suspect=True refetch=3385/20261209
- recompute n=3374 mm=0 maxdiff=0.013129 pub=unknown src=L3 rev_close_diff=0
- 结论: 来源L3非官方直连；无独立交叉验证；coverage unknown；mapping_verified=0；债券口径需官方发布证据
### H00016 | 000016 | gross_total_return | B | Q2
- rows=5563 range=20040101~20261126 maxAbs=-9.38@20150824 flat=3 gaps_n=7 suspect=False refetch=5572/20261209
- recompute n=3457 mm=0 maxdiff=0.026027 pub=unknown src=L3 rev_close_diff=0
- 结论: 来源L3非官方直连；无独立交叉验证；数据干净复算零超差；历史时点可用性缺失
### H00300 | 000300 | gross_total_return | B | Q2
- rows=5321 range=20040101~20261126 maxAbs=-8.75@20150824 flat=1 gaps_n=7 suspect=True refetch=5330/20261209
- recompute n=3458 mm=0 maxdiff=0.015307 pub=unknown src=L3 rev_close_diff=0
- 结论: 来源L3非官方直连；无独立交叉验证；数据干净复算零超差；历史时点可用性缺失
### H00905 | 000905 | gross_total_return | B | Q2
- rows=5321 range=20040101~20261126 maxAbs=10.41@20240930 flat=1 gaps_n=7 suspect=True refetch=5330/20261209
- recompute n=3458 mm=0 maxdiff=0.010688 pub=unknown src=L3 rev_close_diff=0
- 结论: 来源L3非官方直连；无独立交叉验证；数据干净复算零超差；历史时点可用性缺失
### H00906 | 000906 | gross_total_return | B | Q2
- rows=5321 range=20040101~20261126 maxAbs=8.96@20240930 flat=2 gaps_n=7 suspect=True refetch=5330/20261209
- recompute n=3458 mm=0 maxdiff=0.015432 pub=unknown src=L3 rev_close_diff=0
- 结论: 来源L3非官方直连；无独立交叉验证；数据干净复算零超差；历史时点可用性缺失
### H00922 | 000922 | gross_total_return | B | Q2
- rows=5321 range=20040101~20261126 maxAbs=-8.91@20200203 flat=2 gaps_n=7 suspect=True refetch=5330/20261209
- recompute n=3457 mm=0 maxdiff=0.005246 pub=unknown src=L3 rev_close_diff=0
- 结论: 来源L3非官方直连；无独立交叉验证；数据干净复算零超差；历史时点可用性缺失
### H00942 | 000942 | gross_total_return | B | Q2
- rows=5321 range=20040101~20261126 maxAbs=-8.58@20150727 flat=2 gaps_n=7 suspect=True refetch=5330/20261209
- recompute n=3457 mm=0 maxdiff=0.005126 pub=unknown src=L3 rev_close_diff=0
- 结论: 来源L3非官方直连；无独立交叉验证；数据干净复算零超差；历史时点可用性缺失
### H20184 | H30184 | gross_total_return | B | Q3
- rows=5320 range=20040101~20261126 maxAbs=16.61@20241008 flat=2 gaps_n=7 suspect=False refetch=5329/20261209
- recompute n=3262 mm=1 maxdiff=100.0 pub=unknown src=L3 rev_close_diff=0
- 结论: 来源L3非官方直连；无独立交叉验证；2013-06-28零点位异常1处；复算1处超差如实记录
### H20539 | 399997 | gross_total_return | B | Q2
- rows=4350 range=20040101~20261126 maxAbs=9.79@20240926 flat=3 gaps_n=5 suspect=True refetch=4359/20261209
- recompute n=4349 mm=0 maxdiff=0.005313 pub=unknown src=L3 rev_close_diff=0
- 结论: 来源L3非官方直连；无独立交叉验证；数据干净复算零超差；历史时点可用性缺失
### H20930 | 930930 | gross_total_return | B | Q3
- rows=3003 range=20040101~20261126 maxAbs=-13.72@20250407 flat=33 gaps_n=1 suspect=True refetch=3012/20261209
- recompute n=3002 mm=0 maxdiff=0.026065 pub=unknown src=L3 rev_close_diff=0
- 结论: 来源L3非官方直连；无独立交叉验证；coverage unknown；历史起点晚；复算零超差
### N00012 | 000012 | bond_interest_reinvestment | B | Q4
- rows=3376 range=20040101~20261126 maxAbs=0.1@20130218 flat=8 gaps_n=5 suspect=True refetch=3385/20261209
- recompute n=3374 mm=0 maxdiff=0.010616 pub=unknown src=L3 rev_close_diff=0
- 结论: 来源L3非官方直连；无独立交叉验证；coverage unknown；mapping_verified=0；债券口径需官方发布证据

检索过程与缺口
单批拉取2026-11-27；44/44 SHA与3B6_2_3_1_0 manifest一致；本轮重拉取2026-12-09，每候选12条均+9行（2026-11-27之后8个20261130~20261209）；缺口只报自然日间隔，calendar=unknown，不判定休市缺失；首行占位嫌疑指20040101整数基点行；H20184零点位与CNY02占位行保留未修复。

3B-8.2.2.0基线对照
基线counts A0/B11/C1与Q1=0/Q2=7/Q3=3/Q4=2/Q5=0与本轮完全一致；行数/dmin/dmax/复算n/mismatch/maxdiff/领先缺口/首行占位与预期无差异；唯一增量为重拉取+9行，重叠区无修订。

保护声明
三门禁全false，只读校验DB SHA，不写库，不回测，不做正式排名；未动封板文件与app/tests/data；历史文件只读复核SHA，禁止拷贝覆盖。
