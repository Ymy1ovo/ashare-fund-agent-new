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
chk('计划 T3 已降级为合同提取', '现行合同条款提取' in p)

print()
print('失败项:', len(bad))
for b in bad:
    print('  -', b)
sys.exit(1 if bad else 0)
