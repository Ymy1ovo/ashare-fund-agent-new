"""核对五份报告的统计口径与数据库事实是否一致。"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'reports/evidence/phase3B8_0'
F = json.loads((OUT / '_audit_facts.json').read_text(encoding='utf-8'))

bad = []


def chk(label, cond, detail=''):
    if not cond:
        bad.append('%s %s' % (label, detail))
    print(('OK   ' if cond else 'FAIL ') + label + ('  ' + detail if detail else ''))


def read(name):
    return (OUT / name).read_text(encoding='utf-8')


m = read('phase3B8_0_master_audit.md')
w = read('phase3B8_0_weight_evidence_audit.md')
t = read('phase3B8_0_timeline_audit.md')
i = read('phase3B8_0_index_data_audit.md')
p = read('phase3B8_0_remediation_plan.md')

n_comp = len(F['components'])
n_fund = len(F['composites'])
n_idx = len(F['index_master'])
n_tr = len(F['tr_master'])

print('--- 基础计数 ---')
chk('数据库 15 只基金', n_fund == 15, str(n_fund))
chk('数据库 34 条成分', n_comp == 34, str(n_comp))
chk('数据库 10 个指数', n_idx == 10, str(n_idx))
chk('数据库 12 个 TR 候选', n_tr == 12, str(n_tr))

print('--- 报告间数字一致 ---')
chk('master 含 15 只', '15 只基金' in m)
chk('master 声明可复现 0/15', '0 / 15' in m)
chk('weight 声明 34 条成分', '34 条成分' in w)
chk('weight 声明覆盖率 0%', '0 / 34 = 0%' in w)
chk('weight 声明 0 条有官方原文', '0** | **34' in w or '0 / 34' in w)
chk('timeline 声明时间线 0/15', '0 / 15' in t)
chk('timeline 声明有官方文件 1/15', '1 / 15' in t)
chk('index 声明可正式计算 0 个', '0 个' in i)
chk('index 声明 TR 准入 0/12', '0 / 12' in i)
chk('index 声明映射文档 0/12', '0 / 12' in i)
chk('plan 含 9 项任务', all('### T%d' % k in p for k in range(1, 10)))

print('--- 关键事实核对 ---')
chk('权重证据全为解析说明',
    all('文字中' in (c['weight_evidence'] or '') for c in F['components']))
chk('权重区间全空',
    all(not c['weight_effective_from'] for c in F['components']))
chk('指数口径全 unknown',
    all(x['return_basis'] == 'unknown' for x in F['index_master']))
chk('TR 正式准入全 0',
    all(x['formal_series_admitted'] == 0 for x in F['tr_master']))
chk('TR 映射文档全无',
    all(x['official_mapping_document_found'] == 0 for x in F['tr_mapping']))
chk('evidence_source 全 platform',
    all(x['evidence_source'] == 'platform' for x in F['composites']))
chk('无指数代码成分为 6',
    sum(1 for c in F['components']
        if c['component_type'] in ('index', 'bond_index')
        and not c['index_code']) == 6)
chk('权重合计异常基金数 1',
    sum(1 for v in F['weight_sums'].values()
        if abs(v - 1.0) > 1e-4) == 1)

print('--- 成分类型计数对应 ---')
from collections import Counter
tc = Counter(c['component_type'] for c in F['components'])
chk('index 18', tc['index'] == 18, str(tc['index']))
chk('cash 10', tc['cash'] == 10, str(tc['cash']))
chk('bond_index 5', tc['bond_index'] == 5, str(tc['bond_index']))
chk('fixed_rate 1', tc['fixed_rate'] == 1, str(tc['fixed_rate']))
chk('合计 34', sum(tc.values()) == 34)
chk('index 报告含 18', '18' in i)

print('--- 不得有的表述 ---')
for name, txt in (('master', m), ('timeline', t), ('index', i)):
    chk('%s 不含「可复现：是」' % name, '可复现** | 是' not in txt)
chk('timeline 不含补造的 2026-11-29 作为事实',
    '旧版结束日写成 2026-11-29' not in t or '不得' in t)
chk('index 未把 unknown 说成价格指数',
    'return_basis=price_return' not in i)

print()
print('失败项:', len(bad))
for b in bad:
    print('  -', b)
sys.exit(1 if bad else 0)
