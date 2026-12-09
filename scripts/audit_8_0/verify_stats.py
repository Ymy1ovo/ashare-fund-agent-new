"""3B-8.0.1 审计统计与三项纠错一致性核对。"""
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'reports/evidence/phase3B8_0'
F = json.loads((OUT / '_audit_facts.json').read_text(encoding='utf-8'))
S = F['stats']

bad = []


def chk(label, cond, detail=''):
    if not cond:
        bad.append('%s %s' % (label, detail))
    print(('OK   ' if cond else 'FAIL ') + label + ('  ' + detail if detail else ''))


def read(n):
    return (OUT / n).read_text(encoding='utf-8')


m = read('phase3B8_0_master_audit.md')
w = read('phase3B8_0_weight_evidence_audit.md')
t = read('phase3B8_0_timeline_audit.md')
i = read('phase3B8_0_index_data_audit.md')
p = read('phase3B8_0_remediation_plan.md')

print('=== 基础计数（必须不变） ===')
chk('成分 34', S['component_total'] == 34, str(S['component_total']))
chk('基金 15', len(F['composites']) == 15)
chk('指数 10', len(F['index_master']) == 10)
chk('TR 候选 12', len(F['tr_master']) == 12)

print('=== 纠错1：000051 加项 ===')
addon = S['fixed_yield_addons'][0]
chk('加项 is_weight=False', addon['is_weight'] is False)
chk('加项语义正确', addon['addon_semantics'] == 'fixed_annual_yield_addon')
chk('折算规则 unknown', addon['period_conversion'] == 'unknown')
chk('原样合计 96%', abs(S['weight_sum_asis_db']['16'] - 0.96) < 1e-9,
    str(S['weight_sum_asis_db']['16']))
chk('剔除后 95%', abs(S['weight_sum_excluding_addon']['16'] - 0.95) < 1e-9,
    str(S['weight_sum_excluding_addon']['16']))
chk('异常归类为 B 类',
    S['weight_anomaly_classification'][0]['class']
    == 'B_special_formula_structure')
chk('A 类（登记错误）数量为 0',
    sum(1 for x in S['weight_anomaly_classification']
        if x['class'] == 'A_weight_registration_error') == 0)
chk('主报告称「固定年收益率加项」', '固定年收益率加项' in m)
chk('权重报告称「固定年收益率加项」', '固定年收益率加项' in w)
chk('两报告都提 B 类/特殊结构',
    ('B 类' in m) and ('B_special' in w or 'B 类' in w))
chk('主报告不再把 000051 当权重错误',
    'A 类权重登记错误 | **0**' in m or 'A 类登记错误' in m)

print('=== 纠错2：000012 债券分类 ===')
re_cls = S['semantic_reclassified']
chk('重分类数量 1', len(re_cls) == 1, str(len(re_cls)))
chk('重分类对象是 000012',
    re_cls[0]['index_code'] == '000012' if re_cls else False)
chk('语义类型为 bond_index',
    re_cls[0]['semantic_type'] == 'bond_index' if re_cls else False)
chk('数据库原值仍为 index',
    re_cls[0]['db_type'] == 'index' if re_cls else False)
chk('语义 index 17',
    S['semantic_kind_counts'].get('index') == 17,
    str(S['semantic_kind_counts'].get('index')))
chk('语义 bond_index 6',
    S['semantic_kind_counts'].get('bond_index') == 6,
    str(S['semantic_kind_counts'].get('bond_index')))
chk('数据库原值 index 18',
    S['db_component_type_counts'].get('index') == 18)
chk('数据库原值 bond_index 5',
    S['db_component_type_counts'].get('bond_index') == 5)
chk('两值合计均为 34',
    sum(S['semantic_kind_counts'].values()) == 34
    and sum(S['db_component_type_counts'].values()) == 34)
chk('主报告含 17/6 对照', '**17**' in m and '**6**' in m)
chk('指数报告含 17/6 对照', '**17**' in i and '**6**' in i)
chk('主报告明确数据库原值未改', '数据库原值未改' in m or '未改' in m)
chk('指数报告明确数据库原值未改', '数据库原值未改' in i)

print('=== 纠错3：001938 版本分别列示 ===')
V = F['benchmark_versions_001938']
v0, v1 = V['versions'][0], V['versions'][1]
chk('旧版公式含中证500', '中证500' in v0['formula'])
chk('现行版公式含中证800', '中证800' in v1['formula'])
chk('旧版代码 000905', v0['equity_index_code'] == '000905')
chk('现行版代码 000906', v1['equity_index_code'] == '000906')
chk('现行版生效日 2026-11-30', v1['effective_from'] == '2026-11-30')
chk('现行版结束日 null', v1['effective_to'] is None)
chk('公告披露日 2026-10-30', v1['announcement_date'] == '2026-10-30')
chk('旧版生效日 unknown', v0['effective_from'] is None)
chk('债券代码仍 unknown', v0['bond_index_code'] is None
    and v1['bond_index_code'] is None)
chk('公告 SHA256 一致', v1['evidence_files'][0]['sha256_match'] is True)
chk('页码 12', v1['evidence_files'][0]['page'] == 12)
chk('证据等级 L1', v1['evidence_level'] == 'L1')
chk('主报告含「不冲突」', '不冲突' in m)
chk('时间线报告含「不冲突」', '不冲突' in t)
chk('主报告旧版现行分别列示', '旧版' in m and '现行版' in m)
chk('时间线报告分别列示', '旧版（历史）' in t and '现行版' in t)
chk('未把 2026-11-29 当事实',
    '旧版结束日写成 2026-11-29' not in t or '不得' in t)

print('=== 结论未被软化 ===')
chk('主报告仍 0/15', '0 / 15' in m)
chk('权重覆盖率仍 0%', '0 / 34 = 0%' in w)
chk('时间线完整仍 0/15', '0 / 15' in t)
chk('指数可正式计算仍 0 个', '0 个' in i)
chk('权重证据仍全为解析说明',
    all('文字中' in (c['weight_evidence'] or '') for c in F['components']))
chk('权重区间仍全空',
    all(not c['weight_effective_from'] for c in F['components']))
chk('指数口径仍全 unknown',
    all(x['return_basis'] == 'unknown' for x in F['index_master']))
chk('TR 准入仍全 0',
    all(x['formal_series_admitted'] == 0 for x in F['tr_master']))

print('=== 不得有的误称 ===')
chk('未把指数证据称为权重证据',
    '是否权重证据' in w and '**否**，是指数证据' in w)
chk('未把技术推断升级为官方',
    'technical_inference' in i
    and ('在证据上不成立' in i or '不是官方' in i))
chk('计划含 T10', '### T10' in p)
chk('计划 T3 已标注为已完成大部分',
    '已完成大部分' in p or '现行合同条款提取' in p)

print('=== 3B-8.0.1.1 新增：001938 官方证据回填 ===')
REG = F['official_evidence_registry']
R = REG.get('001938')
chk('001938 已登记官方证据', R is not None)
if R:
    v_cur = [x for x in R['versions'] if '现行' in x['role']][0]
    v_old = [x for x in R['versions'] if '旧版' in x['role']][0]
    chk('现行公式为中证800*90%+中证综合债*10%',
        '中证800' in v_cur['formula'] and '90%' in v_cur['formula'])
    comps = {c['name']: c for c in v_cur['components']}
    chk('现行股票代码 000906',
        any(c.get('index_code') == '000906' for c in v_cur['components']))
    chk('现行债券代码 H11009',
        any(c.get('index_code') == 'H11009' for c in v_cur['components']))
    chk('现行权重 90%/10% 已验证', v_cur['weights_verified'] is True)
    chk('现行生效日 2026-11-30',
        v_cur['effective_from'] == '2026-11-30')
    chk('现行结束日 null', v_cur['effective_to'] is None)
    chk('现行合同页码 51',
        any(d.get('page') == 51 for d in v_cur['documents']))
    chk('合同 SHA256 一致',
        all(d['sha256_match'] for d in v_cur['documents']))
    chk('旧版公式含中证500', '中证500' in v_old['formula'])
    chk('旧版权重 90%/10% 已验证', v_old['weights_verified'] is True)
    chk('旧版有年报与中报两份证据', len(v_old['documents']) == 2)
    chk('旧版证据 SHA256 全部一致',
        all(d['sha256_match'] for d in v_old['documents']))
    chk('旧版页码为 p8 与 p7',
        sorted(d.get('page') for d in v_old['documents']) == [7, 8])
    chk('旧版生效日仍 unknown', v_old['effective_from'] is None)
    chk('旧版结束日仍 null', v_old['effective_to'] is None)
    chk('2026-10-30 合同适用状态 unknown',
        R['contract_20261030']['legal_applicability_before_20261130']
        == 'unknown')
    chk('明确禁止写 2026-11-29',
        any('2026-11-29' in x for x in R['contract_20261030']['must_not_do']))
    chk('收益口径仍为 unknown',
        all((c.get('return_type') or 'unknown') == 'unknown'
            for c in v_cur['components']))

print('=== 3B-8.0.1.1 新增：050002 与 519066 官方证据 ===')
R5 = REG.get('050002')
chk('050002 有官方证据', R5 is not None)
if R5:
    f5 = R5['versions'][0]['formula']
    chk('050002 官方原文为「银行同业存款利率」', '同业存款' in f5)
    chk('050002 文档 SHA256 全部一致',
        all(d['sha256_match'] for d in R5['versions'][0]['documents']))
    chk('050002 生效日仍 unknown',
        R5['versions'][0]['effective_from'] is None)
R6 = REG.get('519066')
chk('519066 有官方证据', R6 is not None)
if R6:
    chk('519066 有两个版本', len(R6['versions']) == 2)
    chk('519066 现行版生效日 2026-07-27',
        any(v.get('effective_from') == '2026-07-27' for v in R6['versions']))
    chk('519066 文档 SHA256 全部一致',
        all(d['sha256_match'] for v in R6['versions'] for d in v['documents']))

print('=== 3B-8.0.1.1 新增：覆盖率四口径分离 ===')
C = F['coverage']
chk('四种覆盖率均已计算',
    all(k in C for k in ('funds_official_ratio', 'versions_eff_ratio',
                         'official_component_entries',
                         'static_components_total')))
chk('有官方证据基金 3 只', C['funds_with_official_evidence'] == 3,
    str(C['funds_with_official_evidence']))
chk('官方版本 5 个', C['versions_total'] == 5, str(C['versions_total']))
chk('有生效日版本 2 个', C['versions_with_effective_date'] == 2,
    str(C['versions_with_effective_date']))
chk('官方文档 13 份 SHA 全通过',
    C['documents_total'] == 13 and C['documents_sha_verified'] == 13,
    '%d/%d' % (C['documents_sha_verified'], C['documents_total']))
chk('主报告含四种覆盖率表', '① 静态数据库记录' in m and '④ 时间线完整' in m)
chk('权重报告含四种覆盖率表',
    '①' in w and '②' in w and '③' in w and '④' in w)
chk('报告声明不可混为一谈',
    '不能相互替代' in w or '不可混用' in w or '禁止混用' in w)

print('=== 3B-8.0.1.1 新增：000051 展示约束 ===')
chk('000051 明确数据库原始存储 0.01',
    'weight=0.01' in m or '`weight=0.01`' in m)
chk('000051 明确 0.01 不是投资权重',
    '不是投资权重' in m and '不是投资权重' in w)
chk('000051 单独显示年收益率加项',
    '年收益率加项 1%' in m)
chk('000051 不再称 96% 为权重合计',
    '不是「投资权重合计」' in m or '不是投资权重合计' in m)
chk('000051 明确 95% 为资产权重', '95' in m and '资产权重' in m)
chk('000051 剩余 5% 去向 unknown',
    '剩余 5% 的去向' in m and 'unknown' in m)
chk('000051 折算规则 unknown',
    '期间折算规则' in m and 'unknown' in m)

print('=== 3B-8.0.1.1 新增：基础数量守恒 ===')
chk('成分仍 34', S['component_total'] == 34)
chk('基金仍 15', len(F['composites']) == 15)
chk('指数仍 10', len(F['index_master']) == 10)
chk('TR 候选仍 12', len(F['tr_master']) == 12)

print('=== 3B-8.0.1.1 新增：结论未被软化 ===')
chk('主报告仍 0/15', '0 / 15' in m)
chk('静态证据仍 0%', '0 / 34 = 0%' in w or '**0.0%**' in w)
chk('时间线完整仍 0/15', '0 / 15' in t)
chk('指数可正式计算仍 0 个', '0 个' in i)
chk('收益口径仍全 unknown',
    all(x['return_basis'] == 'unknown' for x in F['index_master']))
chk('报告声明取得证据≠可回测',
    '≠ 具备' in m or '不等于' in m)

print()
print('失败项:', len(bad))
for b in bad:
    print('  -', b)
sys.exit(1 if bad else 0)
