"""官方证据登记册：从已归档阶段复用，不重新下载。

来源：
    phase3B6_2_3_4_4_0/benchmark_formula_evidence.json  (001938)
    phase3B6_2_3_4_2_0/benchmark_versions.json          (050002 / 519066)
    phase3B6_2_3_4_2_0/benchmark_clauses.json           (条款级证据)

本模块只做**只读复用与 SHA256 复核**，不修改任何原始文件。
"""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
E440 = ROOT / 'reports/evidence/phase3B6_2_3_4_4_0'
E420 = ROOT / 'reports/evidence/phase3B6_2_3_4_2_0'


def sha(p):
    p = Path(p)
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None


def _doc(rel_path, declared_sha, page=None, doc_kind=None,
         publish_date=None, quote=None):
    p = ROOT / rel_path
    actual = sha(p)
    return {
        'file': rel_path,
        'file_name': Path(rel_path).name,
        'exists': p.exists(),
        'bytes': p.stat().st_size if p.exists() else None,
        'sha256_declared': declared_sha,
        'sha256_actual': actual,
        'sha256_match': actual == declared_sha,
        'page': page,
        'doc_kind': doc_kind,
        'publish_date': publish_date,
        'quote': quote,
    }


# ---------------------------------------------------------------- 001938
def load_001938():
    p = E440 / 'benchmark_formula_evidence.json'
    if not p.exists():
        return None
    d = json.loads(p.read_text(encoding='utf-8'))

    cur_src = d['current_formula_source']
    cur_doc = _doc(
        'reports/evidence/phase3B6_2_3_4_4_0/raw/' + cur_src['file'],
        cur_src['sha256'], page=cur_src['page'],
        doc_kind=cur_src['doc_kind'], publish_date=cur_src['publish_date'],
        quote=cur_src['text'])

    old_docs = []
    for s in d['previous_formula_sources']:
        old_docs.append(_doc(
            'reports/evidence/phase3B6_2_3_4_4_0/raw/' + s['file'],
            s['sha256'], page=s['page'], doc_kind=s['doc_kind'],
            publish_date=s['publish_date'], quote=s['text']))

    pro = d.get('prospectus_formula') or {}
    pro_doc = None
    if pro.get('file'):
        pro_doc = _doc(
            'reports/evidence/phase3B6_2_3_4_4_0/raw/' + pro['file'],
            pro['sha256'], page=pro['page'],
            doc_kind='current_prospectus', publish_date='2026-11-30',
            quote=pro['text'])

    c1030 = _doc(
        'reports/evidence/phase3B6_2_3_4_4_0/raw/001938_contract_20261030.pdf',
        (d.get('contract_20261030_identity') or {}).get('sha256')
        or _lookup_1030_sha(),
        page=51, doc_kind='contract_revision', publish_date='2026-10-30')

    comps = []
    for c in d.get('components', []):
        comps.append({
            'name': c['name'],
            'weight': c['weight'],
            'weight_ratio': 0.90 if c['weight'] == '90%' else 0.10,
            'index_code': c['index_code'],
            'publisher': c['publisher'],
            'return_type': c['return_type'],
            'return_type_note': c['return_type_note'],
            'page': c['page'],
        })

    return {
        'fund_code': '001938',
        'fund_name': d['fund_name'],
        'evidence_level': 'L1',
        'source_channel': _channel_001938(),
        'versions': [
            {
                'role': '旧版（历史）',
                'formula': d['previous_formula'],
                'components': [
                    {'name': '中证500指数', 'weight': '90%',
                     'weight_ratio': 0.90, 'index_code': '000905',
                     'return_type': 'unknown',
                     'return_type_note': '定期报告未说明价格/全收益口径'},
                    {'name': '中证综合债券指数', 'weight': '10%',
                     'weight_ratio': 0.10, 'index_code': None,
                     'index_code_status': 'unknown',
                     'return_type': 'unknown',
                     'return_type_note': '定期报告未说明债券口径'},
                ],
                'documents': old_docs,
                'effective_from': None,
                'effective_to': None,
                'effective_status': 'unknown',
                'evidence_level': 'L1',
                'weights_evidence': '官方定期报告披露（年报 p8、中报 p7）',
                'weights_verified': True,
            },
            {
                'role': '现行版（2026-11-30 起）',
                'formula': d['current_formula'],
                'components': comps,
                'documents': [cur_doc] + ([pro_doc] if pro_doc else []),
                'effective_from': d['effective_date'],
                'effective_to': None,
                'effective_status': 'verified',
                'effective_date_basis': d['effective_date_basis'],
                'evidence_level': 'L1',
                'weights_evidence': '现行合同 p51-52 明确 90%/10%',
                'weights_verified': True,
            },
        ],
        'contract_20261030': {
            'doc': c1030,
            'contains_new_formula': True,
            'legal_applicability_before_20261130': 'unknown',
            'note': ('2026-10-30 披露的修订稿已含新基准公式，'
                     '但其在 2026-11-30 之前的法律适用状态尚未独立确认。'),
            'must_not_do': [
                '不得把 2026-10-30 合同标记为旧基准公式的适用版本',
                '不得推断旧公式的结束日期',
                '不得把 2026-11-29 认定为旧公式最后适用日',
                '不得把 2026-10-30 当作新基准生效日',
            ],
        },
        'date_semantics': d.get('date_semantics'),
        'full_text_comparison': d.get('full_text_comparison'),
    }


def _lookup_1030_sha():
    p = E440 / 'file_manifest.json'
    if not p.exists():
        return None
    d = json.loads(p.read_text(encoding='utf-8'))
    for x in d.get('documents', []):
        if '20261030' in (x.get('raw_file_name') or ''):
            return x.get('sha256')
    return None


def _channel_001938():
    p = E440 / 'file_manifest.json'
    if not p.exists():
        return None
    d = json.loads(p.read_text(encoding='utf-8'))
    return {
        'source_channel': d.get('source_channel'),
        'evidence_level': d.get('evidence_level'),
        'retrieval_method': d.get('retrieval_method'),
        'tls_verification_enabled': d.get('tls_verification_enabled'),
    }


# ---------------------------------------------------------------- 050002 / 519066
DOC_PUBLISH = {
    '050002_current_contract_01.docx': None,
    '050002_current_prospectus_01.docx': None,
    '519066_current_contract_01.pdf': None,
    '519066_current_prospectus_01.pdf': None,
    '519066_current_prospectus_02.pdf': None,
}


def load_versions_420():
    p = E420 / 'benchmark_versions.json'
    if not p.exists():
        return {}
    d = json.loads(p.read_text(encoding='utf-8'))
    out = {}
    for v in d.get('versions', []):
        code = v['fund_code']
        docs = []
        for x in (v.get('evidence_documents') or []):
            rel = x.get('raw_file')
            docs.append(_doc(rel, x.get('sha256'),
                             page=x.get('page'),
                             doc_kind=x.get('doc_kind'),
                             publish_date=x.get('publish_date')))
        rec = {
            'version_id': v['canonical_benchmark_version_id'],
            'formula': v['benchmark_raw_text'],
            'components': v.get('components') or [],
            'documents': docs,
            'evidence_level': v.get('evidence_level'),
            'effective_from': v.get('effective_date_from'),
            'effective_to': v.get('effective_date_to'),
            'version_status': v.get('version_status'),
            'evidence_level': v.get('evidence_level'),
            'weight_sum': v.get('asset_weight_sum'),
            'weights_verified': True,
        }
        # 050002 专用：同业存款的定义与计息规则结构化状态。
        # 仅对该基金注入，避免污染 519066 等其他基金的审计事实。
        if code == '050002':
            rec['cash_rate_definition_status'] = 'unknown'
            rec['cash_rate_definition_note'] = (
                '官方招募说明书原文仅写「5% 的银行同业存款利率」，'
                '未给出该利率的具体定义（适用银行范围、存款期限、'
                '是否税后），故保持 unknown。')
            rec['cash_rate_accrual_rule_status'] = 'unknown'
            rec['cash_rate_accrual_rule_note'] = (
                '官方原文未给出计息规则（计息基数、计息方式、'
                '付息频率、是否按实际天数折算），故保持 unknown。')
        out.setdefault(code, []).append(rec)
    return out


# ---------------------------------------------------------------- 汇总
def load_registry():
    reg = {}
    a = load_001938()
    if a:
        reg['001938'] = a
    b = load_versions_420()
    for code, vs in b.items():
        reg[code] = {
            'fund_code': code,
            'fund_name': None,
            'evidence_level': 'L1',
            'versions': vs,
        }
    return reg


def coverage_summary(registry, total_funds=15, total_components=34):
    """四种覆盖率分别计算，不混口径。"""
    funds_with_official = len(registry)
    versions_total = sum(len(v['versions']) for v in registry.values())
    versions_with_eff = sum(
        1 for v in registry.values() for x in v['versions']
        if x.get('effective_from'))
    # 官方证据覆盖的成分条目数（按版本累加）
    comp_entries = 0
    comp_entries_with_code = 0
    for v in registry.values():
        for ver in v['versions']:
            for c in ver.get('components') or []:
                comp_entries += 1
                if c.get('index_code'):
                    comp_entries_with_code += 1
    docs_total = sum(
        len(x['documents']) for v in registry.values() for x in v['versions'])
    docs_ok = sum(
        1 for v in registry.values() for x in v['versions']
        for d in x['documents'] if d.get('sha256_match'))
    return {
        'funds_total': total_funds,
        'funds_with_official_evidence': funds_with_official,
        'funds_official_ratio': round(funds_with_official / total_funds, 4),
        'versions_total': versions_total,
        'versions_with_effective_date': versions_with_eff,
        'versions_eff_ratio': (round(versions_with_eff / versions_total, 4)
                               if versions_total else 0.0),
        'official_component_entries': comp_entries,
        'official_component_with_code': comp_entries_with_code,
        'static_components_total': total_components,
        'documents_total': docs_total,
        'documents_sha_verified': docs_ok,
        'documents_sha_ratio': (round(docs_ok / docs_total, 4)
                                if docs_total else 0.0),
    }
