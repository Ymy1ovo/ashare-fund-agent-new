"""采集 3B-8.0.1 审计事实数据（只读）。

在 3B-8.0 基础上增加三项语义解释字段：
    semantic_component_kind  —— 审计层语义分类（不改数据库原值）
    fixed_yield_addon        —— 固定年收益率加项（非权重）
    benchmark_versions       —— 旧版/现行公式分别列示
"""
import hashlib
import json
import sqlite3
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.audit_8_0.official_evidence import (  # noqa: E402
    coverage_summary, load_registry,
)

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / 'data/fund_agent.db'
conn = sqlite3.connect('file:%s?mode=ro' % DB.as_posix(), uri=True)


def q(sql, args=()):
    return [dict(zip([d[0] for d in cur.description], r))
            for cur in [conn.execute(sql, args)] for r in cur]


def sha(p):
    p = Path(p)
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None


# ---------------------------------------------------------------- 基础数据
composites = q('''select composite_id, benchmark_name, benchmark_raw_text,
  evidence_source, is_complete, is_reproducible, missing_reason,
  created_at, updated_at from benchmark_composite order by composite_id''')

components = q('''select component_id, composite_id, component_type, index_code,
  component_label, weight, weight_evidence, weight_effective_from,
  weight_effective_to, data_available, unavailable_reason
  from benchmark_composite_component order by composite_id, component_id''')

# ---------------------------------------------------------------- 债券指数判定
# 依据：指数名称含「国债」「债券」「中债」，或者归档合同证据标注为 bond_index
BOND_NAME_TOKENS = ('国债', '债券', '中债', '全价', '净价', '财富')
BOND_INDEX_CODES = {'000012'}   # 上证国债指数


def semantic_kind(comp, index_master_map, contract_bond_names):
    """审计层语义分类。**不修改数据库 component_type。**"""
    raw = comp['component_type']
    code = comp['index_code']
    label = comp['component_label'] or ''

    if raw in ('cash', 'fixed_rate'):
        return raw
    # 债券判定优先于原始 index 标记
    if code in BOND_INDEX_CODES:
        return 'bond_index'
    if any(t in label for t in BOND_NAME_TOKENS):
        return 'bond_index'
    if label in contract_bond_names:
        return 'bond_index'
    if raw == 'bond_index':
        return 'bond_index'
    return 'index'


# 从归档合同证据中提取「被标注为 bond_index 的成分名」
def load_contract_bond_names():
    p = ROOT / 'reports/evidence/phase3B6_2_3_4_2_0/benchmark_clauses.json'
    if not p.exists():
        return set()
    d = json.loads(p.read_text(encoding='utf-8'))
    out = set()
    for c in d.get('clauses', []):
        for x in c.get('components', []) or []:
            if x.get('component_type') == 'bond_index':
                raw = (x.get('component_name_raw') or '')
                for sep in ('*', '×', '＊'):
                    raw = raw.split(sep)[0]
                out.add(raw.strip())
    return out


index_master = q('''select index_code, index_name, index_short_name, publisher,
  return_basis, return_basis_evidence, data_source, inception_date,
  inception_date_evidence, data_status, layer_status, data_version
  from index_master order by index_code''')
imap = {m['index_code']: m for m in index_master}

cbnames = load_contract_bond_names()

# ---------------------------------------------------------------- 固定收益率加项
# 000051 原文：沪深300指数收益率×95%＋1%（指年收益率，评价时应按期间折算）
# 1% 是**年收益率加项**，不是 1% 的投资权重。
FIXED_YIELD_ADDONS = {
    16: {
        'composite_id': 16,
        'fund_code': '000051',
        'fund_name': '华夏沪深300ETF联接',
        'raw_text': '沪深300指数收益率×95%＋1%（指年收益率，评价时应按期间折算）',
        'addon_rate': 0.01,
        'addon_semantics': 'fixed_annual_yield_addon',
        'addon_semantics_cn': '固定年收益率加项',
        'is_weight': False,
        'period_conversion': 'unknown',
        'period_conversion_note': (
            '原文写明「指年收益率，评价时应按期间折算」，'
            '但**未给出具体折算规则**（是否按 ACT/365、是否复利、'
            '是否按实际天数折算），因此期间折算规则仍需核验，保持 unknown'),
        'evidence': '库内 benchmark_raw_text（platform 级，无官方文件）',
        'must_not': [
            '不得把它当作 1% 的投资权重',
            '不得擅自补成 5% 或其他比例',
            '不得因为合计 96% 就判定该基金权重错误',
        ],
        'db_component_id': None,   # 下面按实际数据回填
        'db_weight_recorded': None,
    },
}

# ---------------------------------------------------------------- 001938 版本
# 复用已归档官方证据：phase3B6_2_3_4_2_0/benchmark_clauses.json
CLAUSE_JSON = ROOT / 'reports/evidence/phase3B6_2_3_4_2_0/benchmark_clauses.json'


def load_001938_evidence():
    if not CLAUSE_JSON.exists():
        return None
    d = json.loads(CLAUSE_JSON.read_text(encoding='utf-8'))
    for c in d.get('clauses', []):
        if c.get('fund_code') == '001938':
            out = dict(c)
            out['source_file_sha256_actual'] = sha(ROOT / c['source_file'])
            out['source_file_exists'] = (ROOT / c['source_file']).exists()
            out['source_file_bytes'] = ((ROOT / c['source_file']).stat().st_size
                                        if (ROOT / c['source_file']).exists()
                                        else None)
            out['sha256_match'] = (
                out['source_file_sha256_actual'] == c.get('source_sha256'))
            return out
    return None


ev938 = load_001938_evidence()

# 现行合同（001938_current_contract_01.pdf）是否存在但未提取条款
CONTRACT_938 = ROOT / 'reports/evidence/phase3B6_2_3_4_2_0/raw/001938_current_contract_01.pdf'

versions_938 = {
    'fund_code': '001938',
    'fund_name': '中欧时代先锋',
    'versions': [
        {
            'role': '旧版（历史）',
            'formula': '中证500指数收益率×90%＋中证综合债券指数收益率×10%',
            'equity_component': '中证500指数',
            'equity_index_code': '000905',
            'bond_component': '中证综合债券指数',
            'bond_index_code': None,
            'bond_code_status': 'unknown',
            'bond_code_note': (
                '「中证综合债券指数」确切代码与收益口径'
                '（净价/全价/财富）**未取得官方原文**，'
                '不得推断，保持 unknown'),
            'weights': {'equity': 0.90, 'bond': 0.10},
            'effective_from': None,
            'effective_to': None,
            'effective_status': 'unknown',
            'evidence_level': 'none_archived',
            'evidence_files': [],
            'evidence_note': '未归档该旧版公式的合同或招募说明书原文',
            'source': '库内 benchmark_raw_text（platform 级）',
        },
        {
            'role': '现行版（2026-11-30 起）',
            'formula': '中证800指数收益率×90%＋中证综合债券指数收益率×10%',
            'equity_component': '中证800指数',
            'equity_index_code': '000906',
            'bond_component': '中证综合债券指数',
            'bond_index_code': None,
            'bond_code_status': 'unknown',
            'bond_code_note': (
                '公告只说明 A 股股票部分由中证500更换为中证800，'
                '未给出变更后完整公式与全部权重；'
                '债券成分代码与口径同样未取得，保持 unknown'),
            'weights': {'equity': 0.90, 'bond': 0.10},
            'weights_status': 'unknown',
            'weights_note': (
                '90%/10% 来自库内 platform 级文本，'
                '官方公告**未给出完整权重**，因此权重仍属待证'),
            'effective_from': '2026-11-30',
            'effective_to': None,
            'effective_status': 'verified',
            'announcement_date': '2026-10-30',
            'evidence_level': 'L1',
            'evidence_files': [
                {
                    'file': ev938['source_file'] if ev938 else None,
                    'sha256_declared': ev938.get('source_sha256') if ev938 else None,
                    'sha256_actual': ev938.get('source_file_sha256_actual') if ev938 else None,
                    'sha256_match': ev938.get('sha256_match') if ev938 else None,
                    'bytes': ev938.get('source_file_bytes') if ev938 else None,
                    'page': ev938.get('source_page') if ev938 else None,
                    'page_locator_status': (ev938.get('page_locator_status')
                                            if ev938 else None),
                    'quote': ev938.get('effective_date_quote') if ev938 else None,
                },
            ],
            'source': '巨潮资讯基准变更公告 p12',
        },
    ],
    'conflict_note': (
        '库内 benchmark_raw_text 记录的是**旧版**（中证500），'
        '而公告证明 A 股基准要素已自 2026-11-30 起变更为中证800。'
        '两者**不冲突**：库内登记的是变更前状态，未随公告更新。'
        '这属于「数据库滞后于官方公告」，不是「官方证据与任务描述矛盾」。'),
    'unresolved': [
        '旧版公式的官方原文（合同/招募书）未归档',
        '旧版生效日期未取得',
        '旧版结束日期：公告只说自 2026-11-30 起调整，'
        '未明示旧版终止日，保持 null',
        '现行版完整权重未由公告给出，90%/10% 仍为 platform 级',
        '中证综合债券指数的代码与收益口径未取得',
        '001938 现行合同 PDF 已归档但尚未做条款提取',
    ],
    'contract_pdf_available': {
        'file': 'reports/evidence/phase3B6_2_3_4_2_0/raw/001938_current_contract_01.pdf',
        'exists': CONTRACT_938.exists(),
        'bytes': CONTRACT_938.stat().st_size if CONTRACT_938.exists() else None,
        'sha256': sha(CONTRACT_938),
        'clause_extracted': False,
        'note': '文件在库，但本轮未做条款提取（审计纠错不扩范围），'
                '列为下一轮 T3 任务',
    },
}

# ---------------------------------------------------------------- 装配成分
wsum_raw = defaultdict(float)
wsum_semantic = defaultdict(float)
addon_by_cid = {}

semantic_rows = []
for c in components:
    kind = semantic_kind(c, imap, cbnames)
    rec = dict(c)
    rec['semantic_component_kind'] = kind
    rec['db_component_type'] = c['component_type']
    rec['semantic_differs_from_db'] = (kind != c['component_type'])
    rec['semantic_reason'] = (
        '指数代码 000012 为上证国债指数（债券指数）'
        if c['index_code'] == '000012'
        else ('名称含债券类关键词' if kind == 'bond_index'
              and c['component_type'] != 'bond_index' else '与数据库一致'))
    semantic_rows.append(rec)

    # 000051 的 fixed_rate 成分实为固定年收益率加项
    if c['composite_id'] == 16 and c['component_type'] == 'fixed_rate':
        FIXED_YIELD_ADDONS[16]['db_component_id'] = c['component_id']
        FIXED_YIELD_ADDONS[16]['db_weight_recorded'] = c['weight']
        addon_by_cid.setdefault(16, []).append(c['component_id'])
        # 不计入权重合计
        continue

    # 语义修正后的权重合计：固定收益率加项**不计入**
    wsum_semantic[c['composite_id']] += (c['weight'] or 0.0)

# 原始口径（含 1% 当权重）用于对照
wsum_db_asis = defaultdict(float)
for c in components:
    wsum_db_asis[c['composite_id']] += (c['weight'] or 0.0)

# ---------------------------------------------------------------- 分类统计
def count_kind(rows, key):
    out = defaultdict(int)
    for r in rows:
        out[r[key]] += 1
    return dict(out)


# 为所有复合基准补齐语义合计键，避免缺失导致误判
for comp in composites:
    cid = comp['composite_id']
    wsum_semantic.setdefault(cid, 0.0)
    wsum_db_asis.setdefault(cid, 0.0)

stats = {
    'component_total': len(components),
    'db_component_type_counts': count_kind(components, 'component_type'),
    'semantic_kind_counts': count_kind(semantic_rows, 'semantic_component_kind'),
    'semantic_reclassified': [
        {'component_id': r['component_id'],
         'composite_id': r['composite_id'],
         'index_code': r['index_code'],
         'label': r['component_label'],
         'db_type': r['db_component_type'],
         'semantic_type': r['semantic_component_kind'],
         'reason': r['semantic_reason']}
        for r in semantic_rows if r['semantic_differs_from_db']],
    'fixed_yield_addons': list(FIXED_YIELD_ADDONS.values()),
    'weight_sum_asis_db': {k: round(v, 6) for k, v in wsum_db_asis.items()},
    'weight_sum_excluding_addon': {k: round(v, 6) for k, v in wsum_semantic.items()},
    # 异常分三类，不得混为一谈：
    #   A 类「权重登记错误」—— 语义修正后应恢复 100%
    #   B 类「公式结构特殊」—— 含固定年收益率加项，剔除后仍非 100%，
    #                          说明原文未交代剩余部分，属证据缺口
    'weight_abnormal_asis': sorted(
        k for k, v in wsum_db_asis.items() if abs(v - 1.0) > 1e-4),
    'weight_abnormal_after_addon_removal': sorted(
        k for k, v in wsum_semantic.items() if abs(v - 1.0) > 1e-4),
    'weight_anomaly_classification': [],
}

# 逐只分类权重异常
for cid in sorted(set(list(wsum_db_asis) + list(wsum_semantic))):
    asis = wsum_db_asis.get(cid, 0.0)
    corr = wsum_semantic.get(cid, 0.0)
    has_addon = cid in addon_by_cid
    if abs(asis - 1.0) <= 1e-4:
        continue
    if abs(corr - 1.0) <= 1e-4:
        cls = 'A_weight_registration_error'
        desc = ('剔除固定收益率加项后权重恢复 100%，'
                '说明原先把加项当权重登记是登记错误')
    elif has_addon:
        cls = 'B_special_formula_structure'
        desc = ('含固定年收益率加项；剔除后权重合计 %.2f%%，'
                '原文未交代剩余 %.2f%% 的去向，属证据缺口，'
                '**不是**权重登记错误' % (corr * 100, (1 - corr) * 100))
    else:
        cls = 'C_weight_sum_error'
        desc = '无加项但合计不为 100%，属真实权重错误'
    stats['weight_anomaly_classification'].append({
        'composite_id': cid,
        'weight_sum_asis': round(asis, 6),
        'weight_sum_after_addon_removal': round(corr, 6),
        'has_fixed_yield_addon': has_addon,
        'class': cls,
        'description': desc,
    })

# ---------------------------------------------------------------- 指数 / TR
index_daily = {r['index_code']: r for r in q('''
  select index_code, count(*) n, min(trade_date) dmin, max(trade_date) dmax,
  sum(case when quality_status='valid' then 1 else 0 end) valid,
  sum(case when quality_status='suspect' then 1 else 0 end) suspect,
  sum(case when quality_status='rejected' then 1 else 0 end) rejected
  from index_daily group by index_code''')}

real_start = {r['index_code']: r['d'] for r in q('''
  select index_code, min(trade_date) d from index_daily
  where quality_status='valid' group by index_code''')}

first_row_suspect = q('''select index_code, trade_date, close, quality_status,
  quality_note from index_daily d where trade_date=(
    select min(trade_date) from index_daily where index_code=d.index_code)
  order by index_code''')

tr_master = q('''select tr_code, price_index_code, official_full_name,
  official_short_name, publisher, return_basis, mapping_verified,
  mapping_evidence_level, base_date_match, continuity_level,
  real_history_start, formal_series_admitted, validated_series_candidate,
  proxy_qualified_series_candidate
  from tr_candidate_master order by tr_code''')

tr_mapping = q('''select tr_code, price_index_code, mapping_verified,
  official_mapping_document_found, base_date_match, evidence_level,
  ratio_sample_count, note from tr_price_index_mapping order by tr_code''')

tr_quality = q('''select tr_code, row_count, coverage_status, continuity_status,
  missing_trading_days, real_history_start, dates_outside_calendar
  from tr_candidate_quality order by tr_code''')

evidence_files = q('''select evidence_id, relative_path, evidence_kind,
  subject_code, bytes, sha256, request_url, obtained_at,
  original_manifest_sha256, manifest_verified
  from tr_evidence_files order by evidence_id''')

# ---------------------------------------------------------------- 官方证据
registry = load_registry()
cov = coverage_summary(registry, len(composites), len(components))

# 每只基金的官方证据覆盖情况
fund_evidence = []
for comp in composites:
    code = (comp['benchmark_name'] or '').split()[0]
    reg = registry.get(code)
    fund_evidence.append({
        'fund_code': code,
        'fund_name': (comp['benchmark_name'] or '')[7:],
        'has_official_evidence': reg is not None,
        'version_count': len(reg['versions']) if reg else 0,
        'versions_with_effective_date': (
            sum(1 for v in reg['versions'] if v.get('effective_from'))
            if reg else 0),
        'evidence_level': reg['evidence_level'] if reg else None,
        'document_count': (sum(len(v['documents']) for v in reg['versions'])
                           if reg else 0),
        'docs_sha_all_match': (
            all(d['sha256_match'] for v in reg['versions']
                for d in v['documents']) if reg else None),
    })

# 权重证据：按版本口径统计
version_weight_evidence = []
for code, reg in registry.items():
    for v in reg['versions']:
        for c in v.get('components') or []:
            version_weight_evidence.append({
                'fund_code': code,
                'version_role': v.get('role') or v.get('version_status'),
                'component_name': c.get('name') or c.get('component_name_raw'),
                'weight': c.get('weight'),
                'weight_ratio': c.get('weight_ratio', c.get('weight')),
                'index_code': c.get('index_code'),
                'return_type': c.get('return_type'),
                'weights_verified': v.get('weights_verified'),
                'effective_from': v.get('effective_from'),
            })

out = {
    'phase': '3B-8.0.1.1',
    'official_evidence_registry': registry,
    'coverage': cov,
    'coverage_semantics': {
        'note': ('四种口径分母不同，禁止混为一个百分比。'
                 '11 个版本成分条目与 34 条静态记录统计单位不同，'
                 '只能作数量对照，不得计算 11/34 作为覆盖率。'),
        'metrics': {
            'static_db_field_evidence': {
                'numerator': 0, 'denominator': 34,
                'unit': '静态数据库成分记录',
                'strict_ratio': 0.0,
                'usable_as_coverage': True,
            },
            'archived_official_documents': {
                'numerator': 13, 'denominator': None,
                'unit': 'L1 官方文档',
                'strict_ratio': None,
                'sha256_all_verified': True,
                'usable_as_coverage': False,
                'reason': '文档数无天然分母',
            },
            'official_weight_entries_by_version': {
                'numerator': 11, 'denominator': None,
                'unit': '版本×成分 条目',
                'strict_ratio': None,
                'usable_as_coverage': False,
                'reason': ('与 34 条静态记录统计单位不同：'
                           '同一静态成分在多版本中重复计数，'
                           '因此不得计算 11/34'),
            },
            'versions_with_effective_date': {
                'numerator': 2, 'denominator': 5,
                'unit': '官方登记册版本',
                'strict_ratio': 0.4,
                'usable_as_coverage': True,
            },
            'timeline_complete': {
                'numerator': 0, 'denominator': 15,
                'unit': '基金',
                'strict_ratio': 0.0,
                'usable_as_coverage': True,
            },
            'formal_computable_benchmark': {
                'numerator': 0, 'denominator': 15,
                'unit': '基金',
                'strict_ratio': 0.0,
                'usable_as_coverage': True,
            },
        },
        'timeline_scopes': {
            'A_official_registry': {
                'funds': 3, 'versions': 5,
                'versions_with_effective_date': 2,
                'note': '001938 现行 2026-11-30；519066 现行 2026-07-27',
            },
            'B_full_audit_scope': {
                'funds': 4, 'versions': 6,
                'new_versions_with_effective_date': 3,
                'note': ('A 之外增加 161005 新版 2026-11-30，'
                         '来源为基准变更公告 p1/p6，不在登记册内'),
            },
            'must_not_confuse': ('A 的 2/5 是版本级口径；'
                                 'B 的 3 个是基金级新版计数；'
                                 '两者不可互换'),
        },
    },
    'fund_evidence': fund_evidence,
    'version_weight_evidence': version_weight_evidence,
    'generated_at': datetime.now().isoformat(),
    'source_db': 'data/fund_agent.db',
    'db_readonly': True,
    'db_sha256': sha(DB),
    'composites': composites,
    'components': components,
    'components_semantic': semantic_rows,
    'stats': stats,
    'benchmark_versions_001938': versions_938,
    'index_master': index_master,
    'index_daily': index_daily,
    'index_real_start': real_start,
    'first_row_suspect': first_row_suspect,
    'tr_master': tr_master,
    'tr_mapping': tr_mapping,
    'tr_quality': tr_quality,
    'evidence_files': evidence_files,
    'contract_bond_component_names': sorted(cbnames),
    'fund_master_count': q('select count(*) n from fund_master')[0]['n'],
    'trade_calendar_rows': q('select count(*) n from trade_calendar')[0]['n'],
}

p = ROOT / 'reports/evidence/phase3B8_0/_audit_facts.json'
p.write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n',
             encoding='utf-8', newline='\n')
conn.close()

print('事实数据已更新（3B-8.0.1）')
print('  成分总数:', stats['component_total'])
print('  数据库类型分布:', stats['db_component_type_counts'])
print('  语义类型分布  :', stats['semantic_kind_counts'])
print('  重分类数量    :', len(stats['semantic_reclassified']))
print('  权重异常(原样):', stats['weight_abnormal_asis'])
print('  权重异常(剔除加项后):',
      stats['weight_abnormal_after_addon_removal'])
for _x in stats['weight_anomaly_classification']:
    print('  异常分类:', _x['class'], '|', _x['description'][:48])
print('  001938 证据SHA一致:', ev938['sha256_match'] if ev938 else 'N/A')
print()
print('=== 官方证据覆盖率（四种口径分开）===')
print('  有官方证据的基金:', cov['funds_with_official_evidence'],
      '/', cov['funds_total'])
print('  官方版本数:', cov['versions_total'],
      '| 有生效日:', cov['versions_with_effective_date'])
print('  官方文档数:', cov['documents_total'],
      '| SHA256 通过:', cov['documents_sha_verified'])
print('  按版本权重条目:', cov['official_component_entries'],
      '| 其中有指数代码:', cov['official_component_with_code'])
print('  静态成分记录:', cov['static_components_total'])
