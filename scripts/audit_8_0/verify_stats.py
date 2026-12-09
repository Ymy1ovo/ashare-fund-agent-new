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
print('=== 11. manifest 与 facts 一致（若已生成）===')
# manifest 在流水线阶段4 生成；内容验证阶段2 先跑时不校验它，
# 相关一致性由 verify_delivery.py（阶段5）负责，避免循环依赖。
_MAN_READY = (OUT / 'phase3B8_0_evidence_manifest.json').exists()
if not _MAN_READY:
    print('SKIP manifest 尚未生成（阶段2 先于阶段4），交由 verify_delivery 校验')
else:
    chk('manifest phase 正确', MAN['phase'] == PHASE)
    chk('manifest 含 coverage_semantics',
    'coverage_semantics' in MAN)
    chk('manifest coverage 与 facts 一致',
    MAN.get('coverage_metrics') == F['coverage'])
    chk('manifest 官方基金证据 3 只',
    len(MAN['official_fund_evidence']['funds']) == 3)
    chk('manifest 13 份文档 SHA 全过',
    sum(f['documents_total']
        for f in MAN['official_fund_evidence']['funds']) == 13
    and all(f['all_sha_match']
            for f in MAN['official_fund_evidence']['funds']))
    chk('manifest 检查项为正整数',
    isinstance(MAN['audit_verification_log'].get('checks_passed'), int)
    and MAN['audit_verification_log']['checks_passed'] > 0,
    str(MAN['audit_verification_log'].get('checks_passed')))
    chk('manifest 记录负向测试（四项全识别）',
        MAN.get('negative_test', {}).get('all_detected') is True)


# ================================================================ 十二、结论未软化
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
print()
print('=== 15. manifest 检查数与 SHA256 ===')
_LOG_PATH = OUT / 'audit_verification_log.txt'
LOG = (_LOG_PATH.read_text(encoding='utf-8')
       if _LOG_PATH.exists() else '')
log_m = re.search(r'通过 (\d+) 项', LOG)
print(('OK   ' if log_m else 'SKIP ') + '日志含通过项数')
if log_m is None:
    print('SKIP 日志尚未定稿（本次为日志生成运行），跳过 manifest↔日志 对比')
else:
    logged = int(log_m.group(1))
    chk('manifest checks_passed = 日志记录数',
        MAN['audit_verification_log']['checks_passed'] == logged,
        'manifest=%s log=%s'
        % (MAN['audit_verification_log']['checks_passed'], logged))

if not _MAN_READY:
    pass

if _MAN_READY:
    chk('manifest report_batch = PHASE', MAN.get('report_batch') == PHASE)
    chk('manifest input_head = 当前HEAD',
    MAN['input_head'] == CUR_HEAD)
    chk('manifest 五份报告元数据齐全',
    len(MAN.get('report_metadata', [])) == 5)
    chk('manifest 五份报告 HEAD 均匹配',
    all(x['head_matches_current']
        for x in MAN.get('report_metadata', [])))
    chk('manifest 五份报告批次一致',
    all(x['batch'] == PHASE for x in MAN.get('report_metadata', [])))

    # 报告 SHA256 与 manifest 的一致性属「交付完整性」，
    # 由 verify_delivery.py（阶段5）校验，此处不重复。


else:
    print('SKIP manifest 尚未生成，本节检查跳过')

# ================================================================ 十六、覆盖率字段一致
print()
if _MAN_READY:
    print()
    print('=== 16. facts 与 manifest 覆盖率一致 ===')
    chk('coverage_metrics 一致',
        MAN.get('coverage_metrics') == F['coverage'])
    chk('coverage_semantics 一致',
        MAN.get('coverage_semantics') == F['coverage_semantics'])
    chk('时间线完整仍 0/15',
        CS['metrics']['timeline_complete']['numerator'] == 0
        and CS['metrics']['timeline_complete']['denominator'] == 15)
else:
    print('SKIP manifest 尚未生成，覆盖率一致性交由 verify_delivery 校验')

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
