# Phase 3B-8.2.2.1 12候选重拉取与修订审计主报告

Conclusion: A=0, B=11, C=1, D=0, E=0; Quality: Q1=0, Q2=7, Q3=3, Q4=2, Q5=0; formal admission 0 of 12.
input_head=9a2a67347843c41350fe1f9c353dd076f92db4a7 generated_at=2026-12-11T09:15:24
counts=A0/B11/C1; Q分布见下节；维持与3B-8.2.1一致，本轮不升级不降级映射。

一、来源说明
akshare第三方库转发，L3，非中证官方直连；仅存解析后JSON，无原始HTTP归档；首次获取2026-11-27；本轮重拉取至2026-12-09，每候选+9行，重叠区差异0行。
Q1不可达：缺L1/L2直连与独立交叉验证，共12条均被封顶至Q2或更差。

二、完整性统计
- 399997CNY02: rows=4349 range=20040101~20261126 flat=0 longest=2 cp_null=0
- H00012: rows=3376 range=20040101~20261126 flat=5 longest=6 cp_null=2
- H00016: rows=5563 range=20040101~20261126 flat=0 longest=2 cp_null=2106
- H00300: rows=5321 range=20040101~20261126 flat=0 longest=2 cp_null=1862
- H00905: rows=5321 range=20040101~20261126 flat=0 longest=2 cp_null=1862
- H00906: rows=5321 range=20040101~20261126 flat=0 longest=2 cp_null=1862
- H00922: rows=5321 range=20040101~20261126 flat=0 longest=2 cp_null=1864
- H00942: rows=5321 range=20040101~20261126 flat=0 longest=2 cp_null=1864
- H20184: rows=5320 range=20040101~20261126 flat=0 longest=2 cp_null=2057
- H20539: rows=4350 range=20040101~20261126 flat=0 longest=2 cp_null=0
- H20930: rows=3003 range=20040101~20261126 flat=0 longest=4 cp_null=0
- N00012: rows=3376 range=20040101~20261126 flat=0 longest=2 cp_null=2

三、口径复算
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
H20184唯一mismatch=1，系2013-06-28 close=0.0导致。

四、时点可用性
observation=tradeDate区间；publication共12条为unknown；retrieval=2026-11-27；refetch=2026-12-09；revision=unknown。
- 399997CNY02: obs=20040101 pub=unknown
- H00012: obs=20040101 pub=unknown
- H00016: obs=20040101 pub=unknown
- H00300: obs=20040101 pub=unknown
- H00905: obs=20040101 pub=unknown
- H00906: obs=20040101 pub=unknown
- H00922: obs=20040101 pub=unknown
- H00942: obs=20040101 pub=unknown
- H20184: obs=20040101 pub=unknown
- H20539: obs=20040101 pub=unknown
- H20930: obs=20040101 pub=unknown
- N00012: obs=20040101 pub=unknown

五、交叉核验
basic与hist身份一致逐项实测均True；TR与价格序列不直接比较；factsheet无可比对收盘，记unavailable；第二来源unavailable。

六、评级结论
Q2=7['H00016', 'H00300', 'H00905', 'H00906', 'H00922', 'H00942', 'H20539']；Q3=3['399997CNY02', 'H20184', 'H20930']；Q4=2['H00012', 'N00012']；Q1=0,Q5=0。评级由grading.py同一函数计算。
- 399997CNY02 Q3: 来源L3非官方直连;无独立交叉验证;净口径C映射;2004-2008占位行;复算零超差
- H00012 Q4: 来源L3非官方直连;无独立交叉验证;coverage unknown;mapping_verified=0;债券口径需官方发布证据
- H00016 Q2: 来源L3非官方直连;无独立交叉验证;数据干净复算零超差;历史时点可用性缺失
- H00300 Q2: 来源L3非官方直连;无独立交叉验证;数据干净复算零超差;历史时点可用性缺失
- H00905 Q2: 来源L3非官方直连;无独立交叉验证;数据干净复算零超差;历史时点可用性缺失
- H00906 Q2: 来源L3非官方直连;无独立交叉验证;数据干净复算零超差;历史时点可用性缺失
- H00922 Q2: 来源L3非官方直连;无独立交叉验证;数据干净复算零超差;历史时点可用性缺失
- H00942 Q2: 来源L3非官方直连;无独立交叉验证;数据干净复算零超差;历史时点可用性缺失
- H20184 Q3: 来源L3非官方直连;无独立交叉验证;2013-06-28零点位1处；复算mismatch 1处;2013-06-28零点位异常1处;复算1处超差如实记录
- H20539 Q2: 来源L3非官方直连;无独立交叉验证;数据干净复算零超差;历史时点可用性缺失
- H20930 Q3: 来源L3非官方直连;无独立交叉验证;coverage unknown;历史起点晚;复算零超差
- N00012 Q4: 来源L3非官方直连;无独立交叉验证;coverage unknown;mapping_verified=0;债券口径需官方发布证据

逐项卡片
### 399997CNY02 | 399997 | net_total_return | C | Q3
- rows=4349 maxAbs=9.79 flat=0 longest=2
- recompute n=4348 mm=0 pub=unknown
- 结论: 来源L3非官方直连;无独立交叉验证;净口径C映射;2004-2008占位行;复算零超差
### H00012 | 000012 | bond_clean_price | B | Q4
- rows=3376 maxAbs=0.51 flat=5 longest=6
- recompute n=3374 mm=0 pub=unknown
- 结论: 来源L3非官方直连;无独立交叉验证;coverage unknown;mapping_verified=0;债券口径需官方发布证据
### H00016 | 000016 | gross_total_return | B | Q2
- rows=5563 maxAbs=-9.38 flat=0 longest=2
- recompute n=3457 mm=0 pub=unknown
- 结论: 来源L3非官方直连;无独立交叉验证;数据干净复算零超差;历史时点可用性缺失
### H00300 | 000300 | gross_total_return | B | Q2
- rows=5321 maxAbs=-8.75 flat=0 longest=2
- recompute n=3458 mm=0 pub=unknown
- 结论: 来源L3非官方直连;无独立交叉验证;数据干净复算零超差;历史时点可用性缺失
### H00905 | 000905 | gross_total_return | B | Q2
- rows=5321 maxAbs=10.41 flat=0 longest=2
- recompute n=3458 mm=0 pub=unknown
- 结论: 来源L3非官方直连;无独立交叉验证;数据干净复算零超差;历史时点可用性缺失
### H00906 | 000906 | gross_total_return | B | Q2
- rows=5321 maxAbs=8.96 flat=0 longest=2
- recompute n=3458 mm=0 pub=unknown
- 结论: 来源L3非官方直连;无独立交叉验证;数据干净复算零超差;历史时点可用性缺失
### H00922 | 000922 | gross_total_return | B | Q2
- rows=5321 maxAbs=-8.91 flat=0 longest=2
- recompute n=3457 mm=0 pub=unknown
- 结论: 来源L3非官方直连;无独立交叉验证;数据干净复算零超差;历史时点可用性缺失
### H00942 | 000942 | gross_total_return | B | Q2
- rows=5321 maxAbs=-8.58 flat=0 longest=2
- recompute n=3457 mm=0 pub=unknown
- 结论: 来源L3非官方直连;无独立交叉验证;数据干净复算零超差;历史时点可用性缺失
### H20184 | H30184 | gross_total_return | B | Q3
- rows=5320 maxAbs=16.61 flat=0 longest=2
- recompute n=3262 mm=1 pub=unknown
- 结论: 来源L3非官方直连;无独立交叉验证;2013-06-28零点位1处；复算mismatch 1处;2013-06-28零点位异常1处;复算1处超差如实记录
### H20539 | 399997 | gross_total_return | B | Q2
- rows=4350 maxAbs=9.79 flat=0 longest=2
- recompute n=4349 mm=0 pub=unknown
- 结论: 来源L3非官方直连;无独立交叉验证;数据干净复算零超差;历史时点可用性缺失
### H20930 | 930930 | gross_total_return | B | Q3
- rows=3003 maxAbs=-13.72 flat=0 longest=4
- recompute n=3002 mm=0 pub=unknown
- 结论: 来源L3非官方直连;无独立交叉验证;coverage unknown;历史起点晚;复算零超差
### N00012 | 000012 | bond_interest_reinvestment | B | Q4
- rows=3376 maxAbs=0.1 flat=0 longest=2
- recompute n=3374 mm=0 pub=unknown
- 结论: 来源L3非官方直连;无独立交叉验证;coverage unknown;mapping_verified=0;债券口径需官方发布证据

检索过程与缺口
单批拉取2026-11-27；44/44 SHA一致；本轮重拉取+9行；缺口只报自然日间隔，calendar=unknown；首行占位疑似20040101整数基点行。

3B-8.2.2.0基线对照
基线counts与本轮完全一致；行数/dmin/dmax/复算n/mismatch/maxdiff与预期无差异；唯一增量为重拉取+9行，重叠区无修订。

评级规则与验证链
三层结构：原始数据层-评级层-报告一致性层。
层一原始数据层：以正式hist与basic JSON为唯一输入，逐行重算rows等指标；重拉取逐文件完整复算存refetch_files；未知项一律记unknown。
层二评级层：grade为唯一判定函数，越差越大单调；extra只展示不参与等级。
评级输入全部来自重算或封板证据，无按代码预设等级表。
层三报告一致性层：verify以C01–C20共20项校验三方一致；C07重调grade并与独立重算期望逐键比对，重算reasons须被manifest记录reasons包含。
验证结果：内容检查C01–C20共20项全过；负向测试F1–F16共16项全过。
C19扩展说明：refetch逐项全量比对rows/dmin/dmax/dup_count/dup_dates/ooo/date_fmt_bad/null_close/zero_rows/changepct_null/changepct_valid_rate/close_valid_rate/max_abs_1d/recompute_n/recompute_mm/max_abs_diff/flat_runs/longest_flat_run/gaps/first_row_suspect/first_row_basis，缺失字段判失败。
C20扩展说明：hist新增ooo一致、date_fmt_bad一致、gaps列表一致、suspect一致且basis含日期；refetch保留longest比对，其余由C19覆盖。
负向F13：temp refetch全量倒序，预期C19。
负向F14：temp refetch changePct全置空，预期C19。
负向F15：temp refetch异常涨幅10倍，预期C19。
负向F16：temp refetch首行占位篡改+0.5，预期C19。
未知项清单（保持不变）：publication_status共12条unknown；revision_status unknown；calendar unknown；second_source unavailable。

保护声明
三门禁全false，只读校验DB SHA，不写库，不回测，不做正式排名；未动封板文件。
