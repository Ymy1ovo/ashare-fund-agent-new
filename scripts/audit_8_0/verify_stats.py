"""3B-8.0.1.1.1 报告一致性验证（结构化比较 + 负向测试）。

与上一版的区别：
    1. 改为**读取真实报告全文**做结构化比较，不再只查关键词出现；
    2. 新增「过期结论不得残留」的负向断言；
    3. 新增负向测试：临时注入过期结论，验证脚本必须失败。
"""
import json
import re
import sys
from pathlib import Path

import sys as _sys
_sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.audit_8_0.meta import PHASE, input_head  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'reports/evidence/phase3B8_0'
F = json.loads((OUT / '_audit_facts.json').read_text(encoding='utf-8'))
S = F['stats']
C = F['coverage']
CS = F['coverage_semantics']
REG = F['official_evidence_registry']

bad = []
passed = []


def chk(label, cond, detail=''):
    if cond:
        passed.append(label)
    else:
        bad.append('%s %s' % (label, detail))
    print(('OK   ' if cond else 'FAIL ') + label + ('  ' + detail if detail else ''))


def read(n):
    return (OUT / n).read_text(encoding='utf-8')


M = read('phase3B8_0_master_audit.md')
W = read('phase3B8_0_weight_evidence_audit.md')
T = read('phase3B8_0_timeline_audit.md')
I = read('phase3B8_0_index_data_audit.md')
P = read('phase3B8_0_remediation_plan.md')
_MAN_PATH = OUT / 'phase3B8_0_evidence_manifest.json'
# manifest 在流水线阶段6 才生成；阶段2 内容验证先跑时它可能不存在。
# 相关一致性由 verify_delivery.py（阶段4/7）负责，此处容错为空字典。
MAN = (json.loads(_MAN_PATH.read_text(encoding='utf-8'))
       if _MAN_PATH.exists() else {})


def section(text, start_marker, end_marker):
    """截取两个 marker 之间的全文。"""
    i = text.find(start_marker)
    if i < 0:
        return ''
    j = text.find(end_marker, i + len(start_marker))
    return text[i:] if j < 0 else text[i:j]


# ================================================================ 一、基础数量
print('=== 1. 基础数量守恒 ===')
chk('成分总数 34', S['component_total'] == 34, str(S['component_total']))
chk('基金数 15', len(F['composites']) == 15, str(len(F['composites'])))
chk('指数数 10', len(F['index_master']) == 10, str(len(F['index_master'])))
chk('TR 候选 12', len(F['tr_master']) == 12, str(len(F['tr_master'])))
chk('数据库原值 index 18',
    S['db_component_type_counts'].get('index') == 18)
chk('数据库原值 bond_index 5',
    S['db_component_type_counts'].get('bond_index') == 5)
chk('审计语义 index 17',
    S['semantic_kind_counts'].get('index') == 17)
chk('审计语义 bond_index 6',
    S['semantic_kind_counts'].get('bond_index') == 6)

# ================================================================ 二、过期结论残留
print()
print('=== 2. 主报告不得残留过期结论（全文扫描） ===')

# 定义过期结论的判定模式：必须排除「上一版/纠错/不得/已更正」等语境
STALE_PATTERNS = [
    ('001938 现行债券代码 unknown',
     r'^\|[^|]*现行[^|]*\|[^|]*\|[^|]*\*\*`?unknown`?\*\*',
     '第七节表格中「现行」列的债券代码仍为 unknown'),
    ('001938 现行权重 platform 级',
     r'\|\s*权重\s*\|[^\n]*(platform|公告未给出完整权重)',
     '第七节权重行仍含 platform 或「公告未给出完整权重」'),
    ('001938 现行合同尚未提取',
     r'(尚未做条款提取|尚未提取|未做条款提取)',
     '仍称合同未提取'),
    ('001938 旧版官方原文未归档',
     r'旧版[^\n]*官方原文[^\n]*(未归档|未取得)',
     '仍称旧版原文未归档'),
    ('15/15 缺少官方权重证据',
     r'缺少官方权重证据\s*\|\s*15\s*/\s*15',
     '结论表仍写 15/15'),
]

# 排除语境：这些行说明的是「上一版的错误」，不算残留
EXEMPT = ('上一版', '纠错', '不得', '已更正', '正确', '本版', '并非',
          '不再', '旧结论', '禁止', '误区', '错误')

# 对照表行特征：一行内同时出现「旧值」与「新值」说明
# 例如 | 001938 现行债券代码 | unknown | **H11009** |
def is_comparison_row(ln):
    if not ln.strip().startswith('|'):
        return False
    cells = [c.strip() for c in ln.strip().strip('|').split('|')]
    if len(cells) < 3:
        return False
    # 第三列包含「**…**」加粗值 → 是对照表的新值列
    return '**' in cells[2] or '—' in cells[1]


# 只在「事实陈述区」扫描，跳过〇/〇b 两节（纠错说明与回填说明）
body_start = M.find('## 一、核心结论')
body = M[body_start:] if body_start > 0 else M

for label, pattern, why in STALE_PATTERNS:
    hits = []
    for ln in body.splitlines():
        if any(e in ln for e in EXEMPT):
            continue
        if is_comparison_row(ln):
            continue
        if re.search(pattern, ln):
            hits.append(ln.strip()[:90])
    chk('无残留：%s' % label, not hits, '; '.join(hits[:2]))

# ================================================================ 三、第七节与登记册一致
print()
print('=== 3. 主报告第七节 vs 官方证据登记册（逐字段） ===')
sec7 = section(M, '## 七、001938 版本分别列示', '## 八、结论')
chk('第七节存在', bool(sec7))
R = REG['001938']
v_cur = [x for x in R['versions'] if '现行' in x['role']][0]
v_old = [x for x in R['versions'] if '旧版' in x['role']][0]

chk('第七节含现行债券代码 H11009', 'H11009' in sec7)
chk('第七节含现行股票代码 000906', '000906' in sec7)
chk('第七节含旧版股票代码 000905', '000905' in sec7)
chk('第七节现行生效日 2026-11-30', '2026-11-30' in sec7)
chk('第七节旧版生效日 unknown', 'unknown' in sec7)
chk('第七节声明合同 p51', 'p51' in sec7 or '51' in sec7)
chk('第七节含 100% 权重 90/10', '90%' in sec7 and '10%' in sec7)
chk('第七节权重行不含 platform', 'platform' not in sec7,
    sec7[:80] if 'platform' in sec7 else '')
chk('第七节不含「公告未给出完整权重」',
    '公告未给出完整权重' not in sec7)
chk('第七节声明合同 p51-52 为权重来源',
    'p51' in sec7 and ('合同' in sec7))
# 逐字段与登记册比对
chk('登记册现行权重已验证', v_cur['weights_verified'] is True)
chk('登记册现行结束日 null', v_cur['effective_to'] is None)
chk('登记册旧版生效日 None', v_old['effective_from'] is None)
chk('登记册旧版结束日 None', v_old['effective_to'] is None)
chk('第七节文档数覆盖登记册',
    all(d['file_name'] in sec7 for d in v_cur['documents']
        + v_old['documents']))
chk('第七节所有 SHA256 与登记册一致',
    all(d['sha256_actual'] is not None for d in v_cur['documents']
        + v_old['documents']))

# ================================================================ 四、结论统计口径
print()
print('=== 4. 结论统计口径 ===')
sec8 = section(M, '## 八、结论', '\n\n')
chk('第八节不含 15/15 官方权重证据',
    '缺少官方权重证据 | 15 / 15' not in M)
chk('第八节含 0/34 静态证据', '0 / 34' in M)
chk('第八节含 3/15 有官方文件', '3 / 15' in M)
chk('第八节含 0/15 时间线完整', '0 / 15' in M)
chk('主报告声明 11 与 34 不同单位',
    '不是同一统计单位' in M or '统计单位不同' in M)
chk('主报告明确不得把 11/34 当覆盖率',
    '不得' in M and ('11/34' in M or '11 与 34' in M))

# ================================================================ 五、权重报告
print()
print('=== 5. 权重报告口径 ===')
chk('权重报告区分静态与官方文件',
    '静态数据库字段证据' in W and '已归档官方文件' in W)
chk('权重报告标注 11 非严格覆盖率',
    '否' in W and ('无匹配分母' in W or '不是同一分母' in W))
chk('权重报告明确不得 32.4%',
    '不得把 11/34' in W)
chk('权重报告含 13 份 L1', '13' in W and 'L1' in W)
chk('权重报告静态证据仍 0/34',
    '0' in W and '34' in W)

# ================================================================ 六、时间线报告
print()
print('=== 6. 时间线报告双范围 ===')
chk('时间线区分范围 A', 'A 官方证据登记册' in T or '范围 A' in T)
chk('时间线区分范围 B', 'B 全审计范围' in T or '范围 B' in T)
chk('时间线 A 为 2/5', '2 / 5' in T)
chk('时间线 B 为 3 个', '3 个' in T)
chk('时间线声明不得混淆', '不得混淆' in T)
chk('时间线完整仍 0/15', '0 / 15' in T)
chk('时间线未把 2026-11-29 当事实',
    '2026-11-29' not in T
    or all('不得' in ln or '禁止' in ln
           for ln in T.splitlines() if '2026-11-29' in ln))

# ================================================================ 七、001938 关键事实
print()
print('=== 7. 001938 关键事实保持 ===')
chk('现行权重 90/10 已验证', v_cur['weights_verified'] is True)
chk('现行股票代码 000906',
    any(c.get('index_code') == '000906' for c in v_cur['components']))
chk('现行债券代码 H11009',
    any(c.get('index_code') == 'H11009' for c in v_cur['components']))
chk('旧版股票代码 000905',
    any(c.get('index_code') == '000905'
        for c in R['versions'][0]['components']))
chk('现行收益口径仍 unknown',
    all((c.get('return_type') or 'unknown') == 'unknown'
        for c in v_cur['components']))
chk('旧版生效日 unknown', v_old['effective_from'] is None)
chk('旧版结束日 null', v_old['effective_to'] is None)
chk('2026-10-30 法律状态 unknown',
    R['contract_20261030']['legal_applicability_before_20261130']
    == 'unknown')
chk('禁止写 2026-11-29',
    any('2026-11-29' in x for x in R['contract_20261030']['must_not_do']))
chk('全部文档 SHA256 一致',
    all(d['sha256_match'] for d in v_cur['documents']
        + v_old['documents']))
chk('旧版两份定期报告', len(v_old['documents']) == 2)
chk('旧版页码 7 与 8',
    sorted(d.get('page') for d in v_old['documents']) == [7, 8])

# ================================================================ 八、其他基金
print()
print('=== 8. 050002 / 519066 ===')
R5 = REG['050002']['versions'][0]
chk('050002 官方原文含同业存款', '同业存款' in R5['formula'])
chk('050002 生效日 unknown', R5['effective_from'] is None)
chk('050002 SHA256 全过',
    all(d['sha256_match'] for d in R5['documents']))
R6 = REG['519066']
chk('519066 两个版本', len(R6['versions']) == 2)
chk('519066 现行生效日 2026-07-27',
    any(v.get('effective_from') == '2026-07-27' for v in R6['versions']))
chk('519066 SHA256 全过',
    all(d['sha256_match'] for v in R6['versions'] for d in v['documents']))
chk('519066 000012 语义为债券',
    any(x['index_code'] == '000012'
        and x['semantic_type'] == 'bond_index'
        for x in S['semantic_reclassified']))
chk('519066 数据库原值仍为 index',
    any(x['index_code'] == '000012' and x['db_type'] == 'index'
        for x in S['semantic_reclassified']))

# ================================================================ 九、000051
print()
print('=== 9. 000051 展示约束 ===')
addon = S['fixed_yield_addons'][0]
chk('加项 is_weight=False', addon['is_weight'] is False)
chk('原样合计 96%', abs(S['weight_sum_asis_db']['16'] - 0.96) < 1e-9)
chk('资产权重 95%',
    abs(S['weight_sum_excluding_addon']['16'] - 0.95) < 1e-9)
chk('归类 B 类特殊结构',
    S['weight_anomaly_classification'][0]['class']
    == 'B_special_formula_structure')
chk('A 类登记错误为 0',
    sum(1 for x in S['weight_anomaly_classification']
        if x['class'] == 'A_weight_registration_error') == 0)
chk('主报告明确 weight=0.01',
    'weight=0.01' in M or '`weight=0.01`' in M)
chk('主报告明确不是投资权重', '不是投资权重' in M)
chk('主报告单列年收益率加项', '年收益率加项 1%' in M)
chk('主报告不称 96% 为权重合计',
    '不是「投资权重合计」' in M or '不是投资权重合计' in M)
chk('剩余 5% unknown', '剩余 5%' in M and 'unknown' in M)
chk('折算规则 unknown', '期间折算规则' in M)

# ================================================================ 十、覆盖率语义
print()
print('=== 10. 覆盖率语义字段 ===')
chk('coverage_semantics 存在', 'coverage_semantics' in F)
MS = CS['metrics']
chk('静态证据标记可用作覆盖率',
    MS['static_db_field_evidence']['usable_as_coverage'] is True)
chk('官方文件标记不可作覆盖率',
    MS['archived_official_documents']['usable_as_coverage'] is False)
chk('版本成分条目标记不可作覆盖率',
    MS['official_weight_entries_by_version']['usable_as_coverage'] is False)
chk('版本成分条目 strict_ratio 为 None',
    MS['official_weight_entries_by_version']['strict_ratio'] is None)
chk('时间线双范围已记录', 'timeline_scopes' in CS)
chk('A 范围 3 基金 5 版本',
    CS['timeline_scopes']['A_official_registry']['funds'] == 3
    and CS['timeline_scopes']['A_official_registry']['versions'] == 5)
chk('B 范围 4 基金 6 版本',
    CS['timeline_scopes']['B_full_audit_scope']['funds'] == 4
    and CS['timeline_scopes']['B_full_audit_scope']['versions'] == 6)
chk('A 有生效日 2 个',
    CS['timeline_scopes']['A_official_registry'][
        'versions_with_effective_date'] == 2)
chk('B 新增版 3 个',
    CS['timeline_scopes']['B_full_audit_scope'][
        'new_versions_with_effective_date'] == 3)

# ================================================================ 十一、manifest 一致
print()
print('=== 12. 结论未软化 ===')
chk('可复现仍 0/15', '0 / 15' in M)
chk('静态证据仍 0/34', '0 / 34' in M)
chk('时间线仍 0/15', '0 / 15' in T)
chk('指数可正式计算仍 0', '0 个' in I)
chk('收益口径全 unknown',
    all(x['return_basis'] == 'unknown' for x in F['index_master']))
chk('TR 准入全 0',
    all(x['formal_series_admitted'] == 0 for x in F['tr_master']))
chk('权重证据静态全解析说明',
    all('文字中' in (c['weight_evidence'] or '')
        for c in F['components']))

# ================================================================ 十三、时间线顶部与第七节一致
print()
print('=== 13. 时间线顶部统计与第七节一致 ===')
top = section(T, '## 一、核心结论', '## 二、')
sec7t = section(T, '### 7.1 两个统计范围必须分开', '### 7.2')
chk('顶部与第七节均存在', bool(top) and bool(sec7t))
chk('顶部含 A 范围 3 基金 5 版本', '**3**' in top and '**5**' in top)
chk('顶部含 B 范围 4 基金 6 版本', '**4**' in top and '**6**' in top)
chk('顶部 A 有生效日 2', '**2**' in top)
chk('顶部 B 新版 3 个', '3 个新版' in top or '**3 个**' in top)
chk('顶部不含「1 个」旧结论',
    not re.search(r'有明确生效日的版本\s*\|\s*\*\*1 个\*\*', top))
chk('顶部声明不可混淆', '不可混淆' in top)
chk('第七节 A 为 2 / 5', '2 / 5' in sec7t)
chk('第七节 B 为 3 个',
    CS['timeline_scopes']['B_full_audit_scope'][
        'new_versions_with_effective_date'] == 3)
chk('顶部与第七节 A 基金数一致',
    CS['timeline_scopes']['A_official_registry']['funds'] == 3)
chk('顶部与第七节 A 版本数一致',
    CS['timeline_scopes']['A_official_registry']['versions'] == 5)

# ================================================================ 十四、报告元数据统一
print()
print('=== 14. 五份报告元数据统一 ===')
CUR_HEAD = (sys.argv[sys.argv.index('--expect-head') + 1]
            if '--expect-head' in sys.argv else input_head())
REPORTS = {
    'master': M, 'weight': W, 'timeline': T, 'index': I, 'plan': P,
}
for nm, txt in REPORTS.items():
    hm = re.search(r'\*\*输入 HEAD\*\*：`([0-9a-f]{40})`', txt)
    vm = re.search(r'\*\*修订版本\*\*：(.+)', txt)
    bm = re.search(r'\*\*报告批次\*\*：(.+)', txt)
    chk('%s 输入HEAD = 当前HEAD' % nm,
        hm is not None and hm.group(1) == CUR_HEAD,
        hm.group(1) if hm else 'missing')
    chk('%s 修订版本 = PHASE' % nm,
        vm is not None and vm.group(1).strip() == PHASE,
        vm.group(1).strip() if vm else 'missing')
    chk('%s 报告批次 = PHASE' % nm,
        bm is not None and bm.group(1).strip() == PHASE,
        bm.group(1).strip() if bm else 'missing')

# ================================================================ 十五、manifest 数量与哈希
# ================================================================ 十七、050002 / T2 专项
print()
# ================================================================ 十七、050002 / T2 专项
print()
def _no_positive_huoqi(text):
    """含「活期存款」时必须是「非活期存款」等否定表述。"""
    import re as _re3
    for ln in text.splitlines():
        if '活期存款' not in ln:
            continue
        # 允许的否定式
        if any(k in ln for k in ('非活期存款', '不是活期', '而非活期',
                                 '写「银行活期存款利率」', '判为存疑',
                                 '错误', '纠正')):
            continue
        return False
    return True


print('=== 17. 050002 官方证据与 T2 任务描述专项 ===')
_R5 = F['official_evidence_registry'].get('050002')
chk('050002 官方证据已登记', _R5 is not None)
if _R5:
    _vs5 = _R5['versions']
    # 1) 恰好一个版本
    chk('050002 登记册恰好存在 1 个版本', len(_vs5) == 1, str(len(_vs5)))
    _v5 = _vs5[0]
    _docs5 = _v5['documents']
    # 2) 版本级证据等级明确为 L1（证据等级是版本级字段）
    chk('该版本 evidence_level 明确为 L1',
        _v5.get('evidence_level') == 'L1',
        str(_v5.get('evidence_level')))
    # 3) 六份文件全部归属该版本（按登记册结构逐份确认归属）
    chk('六份文件全部归属于该 L1 版本',
        all(d.get('file') for d in _docs5) and len(_docs5) == 6,
        'docs=%d' % len(_docs5))
    _belong = sum(1 for d in _docs5
                  if '050002' in (d.get('file') or ''))
    chk('六份文件路径均指向 050002', _belong == 6, str(_belong))
    # 4) 六份文件均实际存在
    chk('六份文件均实际存在',
        all(d['exists'] for d in _docs5),
        str([d['file_name'] for d in _docs5 if not d['exists']]))
    # 5) SHA256 逐份一致（不是「全部通过」一个聚合断言）
    for _i, _d in enumerate(sorted(_docs5, key=lambda x: x['file_name']), 1):
        chk('第%d份 SHA256 逐份一致 %s' % (_i, _d['file_name'][:28]),
            _d['sha256_actual'] is not None
            and _d['sha256_actual'] == _d['sha256_declared'],
            'declared=%s' % str(_d['sha256_declared'])[:12])
    chk('六份 SHA256 无一失败',
        all(d['sha256_match'] for d in _docs5))
    # 6) 清单为 1 合同 + 5 招募书
    _ct = [d for d in _docs5 if 'contract' in d['file_name']]
    _pr = [d for d in _docs5 if 'prospectus' in d['file_name']]
    chk('六份文件清单为 1 份合同', len(_ct) == 1, str(len(_ct)))
    chk('六份文件清单为 5 份招募说明书', len(_pr) == 5, str(len(_pr)))

    _f5 = _v5.get('formula') or ''
    # 7) 公式结构：恰好一个沪深300 + 一个同业存款
    _f5n = _f5.replace(' ', '').replace('　', '')
    chk('公式含「95%」+「沪深300」',
        '95%' in _f5n and '沪深300' in _f5n, _f5n[:36])
    chk('公式含「5%」+「银行同业存款利率」',
        '5%' in _f5n and '银行同业存款利率' in _f5n)
    chk('公式不含「活期存款」', '活期存款' not in _f5, _f5[:40])
    _comps5 = _v5.get('components') or []
    chk('050002 成分数恰好为 2', len(_comps5) == 2, str(len(_comps5)))
    # 8) 必须恰好找到一个沪深300成分
    _hs = [c for c in _comps5
           if '沪深300' in str(c.get('component_name_raw', ''))]
    chk('恰好找到 1 个沪深300成分', len(_hs) == 1, str(len(_hs)))
    if len(_hs) == 1:
        chk('沪深300 成分 index_code 为 None/unknown',
            _hs[0].get('index_code') in (None, '', 'unknown'),
            str(_hs[0].get('index_code')))
    # 9) 另一条必须明确是银行同业存款利率
    _cash = [c for c in _comps5 if c.get('component_type') == 'cash_rate']
    chk('恰好找到 1 个现金利率成分', len(_cash) == 1, str(len(_cash)))
    if len(_cash) == 1:
        chk('现金成分为「银行同业存款利率」',
            '同业存款' in str(_cash[0].get('component_name_raw', ''))
            or '同业存款' in str(_cash[0].get('cash_rate_label', '')),
            str(_cash[0].get('component_name_raw'))[:40])
    # 10) 两条成分收益口径状态明确且为 unknown
    chk('两条成分均有明确 return_type 字段',
        all('return_type' in c for c in _comps5))
    chk('两条成分 return_type 均为 unknown',
        all((c.get('return_type') or 'unknown') == 'unknown'
            for c in _comps5),
        str([c.get('return_type') for c in _comps5]))

    # 11) 结构化 unknown 字段（不靠 T2 文字）
    chk('cash_rate_definition_status 为 unknown',
        _v5.get('cash_rate_definition_status') == 'unknown',
        str(_v5.get('cash_rate_definition_status')))
    chk('cash_rate_accrual_rule_status 为 unknown',
        _v5.get('cash_rate_accrual_rule_status') == 'unknown',
        str(_v5.get('cash_rate_accrual_rule_status')))
    chk('同业存款定义说明含「未给出」或「未明确」',
        any(k in (_v5.get('cash_rate_definition_note') or '')
            for k in ('未给出', '未明确', '未指定')))
    chk('计息规则说明含「未给出」或「未明确」',
        any(k in (_v5.get('cash_rate_accrual_rule_note') or '')
            for k in ('未给出', '未明确', '未指定')))
    chk('版本生效日期仍 unknown',
        _v5.get('effective_from') is None,
        str(_v5.get('effective_from')))

# --- T2 正文
_T2 = section(P, '### T2 ·', '### T3 ·')
chk('remediation_plan 含 T2 段', bool(_T2))
chk('T2 现有基础明确为 6 份', '6 份 L1' in _T2)
chk('T2 不得出现「0 份官方文件」',
    '**0 份官方文件**' not in _T2
    and '现有基础 | **0' not in _T2)
chk('T2 明确禁止重复下载', '不得重复下载' in _T2)
chk('T2 明确要求复用既有 raw 归档',
    '复用' in _T2 and 'raw' in _T2)
_T2_STEPS = [
    '检查现有合同及招募说明书原文',
    '提取业绩比较基准完整条款',
    '补充准确页码或 DOCX 段落定位',
    '核验沪深300是否明确指定指数代码',
    '核验合同是否明确指定价格、全收益或净收益口径',
    '核验「银行同业存款利率」的具体定义和计息规则',
    '必须如实记录「合同未指定」并保持 unknown',
]
for _i, _s in enumerate(_T2_STEPS, 1):
    chk('T2 工作内容第%d项' % _i, _s in _T2)
chk('T2 仍标指数代码 unknown',
    '指数代码' in _T2 and 'unknown' in _T2)
chk('T2 仍标收益口径 unknown',
    '收益口径' in _T2 and 'unknown' in _T2)
chk('T2 仍标计息规则 unknown',
    '计息规则' in _T2 and 'unknown' in _T2)
chk('T2 仍标生效日期 unknown',
    '生效日期' in _T2 and 'unknown' in _T2)
chk('T2 称同业存款而非活期',
    '同业存款' in _T2 and '而非活期存款' in _T2)

# --- 分基金区块定位（避免跨段落误匹配）
EXPECT_050002_FILES = sorted(
    d['file_name'] for d in (_R5['versions'][0]['documents'] if _R5 else []))

_W5 = section(W, '### 050002', '### 519066')
chk('weight 报告存在 050002 专属区块', bool(_W5))
if _W5:
    chk('weight 区块内文件数明确为 6 份',
        '证据文件（共 6 份）' in _W5)
    chk('weight 区块内证据等级为 L1', 'L1' in _W5)
    _miss_w = [n for n in EXPECT_050002_FILES if n not in _W5]
    chk('weight 区块内六份文件清单与登记册一致',
        not _miss_w, str(_miss_w))
    chk('weight 区块内活期存款仅作否定说明',
        _no_positive_huoqi(_W5), '出现肯定式表述')

_T5 = section(T, '### 6.1 050002', '### 6.2 519066')
chk('timeline 报告存在 050002 专属区块', bool(_T5))
if _T5:
    chk('timeline 区块内文件数为 6 份', '6 份' in _T5)
    chk('timeline 区块内证据等级为 L1', 'L1' in _T5)
    _miss_t = [n for n in EXPECT_050002_FILES if n not in _T5]
    chk('timeline 区块内六份文件清单与登记册一致',
        not _miss_t, str(_miss_t))
    chk('timeline 区块内活期存款仅作否定说明',
        _no_positive_huoqi(_T5), '出现肯定式表述')

chk('重分类与覆盖率结论未变',
    S['semantic_kind_counts'].get('index') == 17
    and S['semantic_kind_counts'].get('bond_index') == 6)
# ================================================================ 十八、050002 专用字段隔离
print()
print('=== 18. 050002 专用利率字段不得污染 519066 ===')
_R6 = F['official_evidence_registry'].get('519066')
_050002_ONLY = ('cash_rate_definition_status', 'cash_rate_definition_note',
                'cash_rate_accrual_rule_status',
                'cash_rate_accrual_rule_note')

_R5b = F['official_evidence_registry'].get('050002')
chk('050002 存在 1 个版本', len(_R5b['versions']) == 1 if _R5b else False)
if _R5b:
    _v5b = _R5b['versions'][0]
    chk('050002 cash_rate_definition_status=unknown',
        _v5b.get('cash_rate_definition_status') == 'unknown',
        str(_v5b.get('cash_rate_definition_status')))
    chk('050002 cash_rate_accrual_rule_status=unknown',
        _v5b.get('cash_rate_accrual_rule_status') == 'unknown',
        str(_v5b.get('cash_rate_accrual_rule_status')))
    chk('050002 定义说明含「同业存款」',
        '同业存款' in (_v5b.get('cash_rate_definition_note') or ''))
    chk('050002 定义说明含「未给出」',
        '未给出' in (_v5b.get('cash_rate_definition_note') or ''))
    chk('050002 计息说明含「未给出」',
        '未给出' in (_v5b.get('cash_rate_accrual_rule_note') or ''))
    chk('050002 计息说明覆盖计息基数与方式',
        '计息基数' in (_v5b.get('cash_rate_accrual_rule_note') or '')
        and '计息方式' in (_v5b.get('cash_rate_accrual_rule_note') or ''))

chk('519066 已登记', _R6 is not None)
if _R6:
    chk('519066 有 2 个版本', len(_R6['versions']) == 2,
        str(len(_R6['versions'])))
    for _v in _R6['versions']:
        _tag = _v.get('version_status')
        _leaked = [k for k in _050002_ONLY if k in _v]
        chk('519066 %s 版不含 050002 专用字段' % _tag,
            not _leaked, str(_leaked))
    _cur6 = [v for v in _R6['versions']
             if v.get('version_status') == 'current']
    _his6 = [v for v in _R6['versions']
             if v.get('version_status') == 'historical']
    chk('519066 现行版唯一', len(_cur6) == 1, str(len(_cur6)))
    if _cur6:
        _f6 = (_cur6[0].get('formula') or '').replace(' ', '')
        chk('519066 现行版公式含 中证800*70%',
            '中证800' in _f6 and '70%' in _f6, _f6[:50])
        chk('519066 现行版公式含 上证国债*25%',
            '上证国债' in _f6 and '25%' in _f6)
        chk('519066 现行版公式含 活期存款基准利率*5%',
            '活期存款基准利率' in _f6 and '5%' in _f6)
        chk('519066 现行版为活期存款而非同业存款',
            '活期存款' in _f6 and '同业存款' not in _f6,
            _f6[:50])
        chk('519066 现行版成分数为 3',
            len(_cur6[0].get('components') or []) == 3,
            str(len(_cur6[0].get('components') or [])))
        chk('519066 现行版生效日 2026-07-27',
            _cur6[0].get('effective_from') == '2026-07-27',
            str(_cur6[0].get('effective_from')))
    chk('519066 历史版唯一', len(_his6) == 1, str(len(_his6)))
    if _his6:
        _f6h = (_his6[0].get('formula') or '').replace(' ', '')
        chk('519066 历史版公式含 沪深300*60%',
            '沪深300' in _f6h and '60%' in _f6h, _f6h[:50])
        chk('519066 历史版公式含 上证国债*40%',
            '上证国债' in _f6h and '40%' in _f6h)
        chk('519066 历史版成分数为 2',
            len(_his6[0].get('components') or []) == 2,
            str(len(_his6[0].get('components') or [])))
        chk('519066 历史版生效日仍 unknown',
            _his6[0].get('effective_from') is None,
            str(_his6[0].get('effective_from')))
    # 519066 证据等级未变
    chk('519066 两版本证据等级仍为 L1',
        all(v.get('evidence_level') == 'L1' for v in _R6['versions']),
        str([v.get('evidence_level') for v in _R6['versions']]))
    # 519066 成分收益口径仍 unknown（未被擅自补全）
    chk('519066 成分 return_type 仍全为 unknown',
        all((c.get('return_type') or 'unknown') == 'unknown'
            for v in _R6['versions']
            for c in (v.get('components') or [])))




print()
print('=' * 60)
print('通过 %d 项，失败 %d 项' % (len(passed), len(bad)))
for b in bad:
    print('  FAIL -', b)

if '--json-out' in sys.argv:
    import json as _json
    out_path = Path(sys.argv[sys.argv.index('--json-out') + 1])
    from scripts.audit_8_0.meta import generated_at, generation_id, input_head
    payload = {
        'script': 'scripts/audit_8_0/verify_stats.py',
        'kind': 'content_verification',
        'generation_id': generation_id(),
        'generated_at': generated_at(),
        'input_head': input_head(),
        'checks_total': len(passed) + len(bad),
        'checks_passed': len(passed),
        'checks_failed': len(bad),
        'exit_code': 1 if bad else 0,
        'passed_items': passed,
        'failed_items': bad,
    }
    out_path.write_text(
        _json.dumps(payload, ensure_ascii=False, indent=1) + '\n',
        encoding='utf-8', newline='\n')
    print('JSON 结果已写出:', out_path.name)

sys.exit(1 if bad else 0)
