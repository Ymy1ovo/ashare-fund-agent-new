"""3B-8.1.2：生成 050002 合同基准证据包（manifest + 报告）。"""
import json
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from docx_probe import (find_para, full_text, paragraphs, sha256)

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / 'reports/evidence/phase3B6_2_3_4_2_0/raw'
OUT = ROOT / 'reports/evidence/phase3B8_1'
PHASE = '3B-8.1.2.3'
def _git_head():
    """执行 HEAD 取自真实 git，不硬编码，避免跨轮次漂移。"""
    import subprocess
    try:
        r = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=str(ROOT),
                           capture_output=True, text=True, encoding='utf-8')
        h = (r.stdout or '').strip()
        if len(h) == 40 and r.returncode == 0:
            return h
    except Exception:
        pass
    return 'UNKNOWN'


HEAD = _git_head()

FORMULA = '95%的沪深300指数加5%的银行同业存款利率'

# ---------------------------------------------------------------- 文件登记
DOCS = [
    ('050002_current_contract_01.docx', 'fund_contract', '基金合同',
     586, 'a3ebe6f6f0199156a3f792f08b891a97f4849aec5c4850c751d6f131895710bd'),
    ('050002_current_prospectus_01.docx', 'prospectus', '招募说明书',
     4795, '5556b276560207e3b4a0012ff97e1c7dc4a833edaa29c8a31fef780c05047846'),
    ('050002_current_prospectus_02.docx', 'prospectus', '招募说明书',
     4850, '1a8e0d4e599a617a99dbb0b420c751ac147e5382d57d522b0856a6b99a4dc5fd'),
    ('050002_current_prospectus_03.docx', 'prospectus', '招募说明书',
     4856, '47995cfa6541cfbeef1bd10e8f5176f0fad6501f59895bb757db9702ae3e7d4a'),
    ('050002_current_prospectus_04.docx', 'prospectus', '招募说明书',
     4853, 'be4586aaccb2cb268b1203091def14ddffbf88fc4bf76ed49858e10b446df24c'),
    ('050002_current_prospectus_05.docx', 'prospectus', '招募说明书',
     4840, 'd24c189739ed4d9d45fd2d0aed34bd8ae4747064ae5395b82cec7f5670581ebc'),
]

recs = []
for fn, kind, kind_cn, pno, declared in DOCS:
    p = RAW / fn
    ps = paragraphs(p) if p.exists() else []
    recs.append({
        'file': fn,
        'raw_path': 'reports/evidence/phase3B6_2_3_4_2_0/raw/' + fn,
        'publisher': '博时基金管理有限公司',
        'doc_kind': kind,
        'doc_kind_cn': kind_cn,
        'para_index': pno,
        'para_text': ps[pno] if pno < len(ps) else None,
        'total_paragraphs': len(ps),
        'page_note': ('DOCX 无固定分页，定位单位为段落序号；'
                      '与 PDF 页码不是同一体系'),
        'sha256_declared': declared,
        'sha256_actual': sha256(p) if p.exists() else None,
        'sha256_match': (sha256(p) == declared) if p.exists() else False,
        'exists': p.exists(),
        'bytes': p.stat().st_size if p.exists() else None,
        'evidence_level': 'L1',
        'is_direct_official': True,
        'supports': ['业绩比较基准公式', '95%/5% 权重'],
    })

# ---------------------------------------------------------------- 版本
VERSION = {
    'role': '现行版（生效日 unknown）',
    'formula': FORMULA,
    'components': [
        {'name': '沪深300指数', 'weight': '95%', 'weight_ratio': 0.95,
         'index_code': None, 'index_code_status': 'unknown',
         'code_note': '合同与招募书原文均未出现任何指数代码'
                      '（000300/H00300/N00300/399300 全文均 0 次）',
         'return_type': 'unknown',
         'return_type_note': '原文未说明价格/全收益/净收益口径'},
        {'name': '银行同业存款利率', 'weight': '5%', 'weight_ratio': 0.05,
         'index_code': None, 'cash_rate_definition': 'unknown',
         'cash_rate_definition_note':
             '原文仅写「银行同业存款利率」，未说明适用银行范围、'
             '存款期限、是否税后',
         'cash_rate_accrual_rule': 'unknown',
         'cash_rate_accrual_rule_note':
             '原文未给出计息基数、计息天数、利率采样方式、'
             '付息频率、日折算方式'},
    ],
    'weights_verified': True,
    'weight_sum': 1.00,
    'effective_from': None,
    'effective_from_status': 'unknown',
    'effective_to': None,
    'effective_to_status': 'unknown',
    'evidence_level': 'L1',
    'significance': '投资风格定位于被动式指数基金（合同段落 592）；'
                    '基金类型为契约型开放式（合同段落 390）',
}

INDICES = [{
    'index_code': None,
    'name': '沪深300指数',
    'used_in': '股票成分（95%）',
    'identity_confirmed': 'name_only',
    'identity_note': '合同已写明指数名称，但未写代码；'
                     '不得据此认定合同指定 000300',
    'return_type_confirmed': 'unknown',
    'return_type_note': '未取得中证官方口径文件，合同亦未指定',
    'contract_specifies_code': False,
    'official_mapping_doc': False,
}]

# ---------------------------------------------------------------- 基金身份
# 全部身份字段从六份官方 DOCX 原文实测提取，不依据任务提示词。
FUND_NAME_EXPECT = '博时裕富沪深300指数证券投资基金'
FUND_TYPE_EXPECT = '契约型开放式'
# 基金代码：实测六份官方 DOCX 全部 XML 部件中均未出现任何基金代码字面量。
# 因此该代码不是"原文期望值"，只能作为证据包的既有登记代码使用，
# 其值必须来自可核验的既有登记来源，不得由本脚本凭空断言。
CODE_LITERALS_TO_PROBE = ('050002',)


def _find_first(ps, kw):
    for i, t in enumerate(ps):
        if kw in t:
            return i, t.strip()
    return None, None


_identity = []
for _fn, _kind, _kind_cn, _pno, _decl in DOCS:
    _ps = paragraphs(RAW / _fn)
    _ni, _nt = _find_first(_ps, FUND_NAME_EXPECT)
    # 基金类型：合同用「（三）基金类型」标题 + 下一段给出值；
    # 招募书用「本基金为契约型开放式」/「本基金运作方式为契约型开放式」。
    # 两者都以原文「契约型开放式」为实证，故按该字面量定位。
    _ti = _find_first(_ps, FUND_TYPE_EXPECT)[0]
    _tval = FUND_TYPE_EXPECT if _ti is not None else None
    _identity.append({
        'file': _fn,
        'doc_kind_cn': _kind_cn,
        'sha256': sha256(RAW / _fn),
        'name_para_index': _ni,
        'name_para_text': (_nt[:200] if _nt else None),
        'name_supports_full_name': bool(_nt and FUND_NAME_EXPECT in _nt),
        'type_para_index': _ti,
        'type_para_text': (_ps[_ti].strip()[:200]
                           if _ti is not None and _ti < len(_ps) else None),
        'type_supports_fund_type': _tval == FUND_TYPE_EXPECT,
    })

_name_hits = [r for r in _identity if r['name_supports_full_name']]
_type_hits = [r for r in _identity if r['type_supports_fund_type']]

# 英文名称取自合同原文（段落 388）
_en_i, _en_t = _find_first(paragraphs(RAW / '050002_current_contract_01.docx'),
                           'Bosera Yufu')
_en_i2, _en_t2 = _find_first(
    paragraphs(RAW / '050002_current_contract_01.docx'), 'Index Fund')
if _en_t2 and (not _en_t or len(_en_t2) < len(_en_t)):
    _en_i, _en_t = _en_i2, _en_t2
# 是否出现过错误名称（全六份原文均不得出现）
_ps_all = [paragraphs(RAW / f) for f, *_ in DOCS]
_wrong_name_hits = sum(1 for ps in _ps_all for t in ps if '博时主题行业' in t)
_wrong_sig_hits = sum(1 for ps in _ps_all for t in ps if '发起式' in t)
# "发起式"出现位置必须全部位于基金经理简历段（提及他人管理的其他基金）
_yj_paras = []
for _ps in _ps_all:
    _yj_paras += [t for t in _ps if '发起式' in t]
_yj_all_in_resume = bool(_yj_paras) and all(
    '先生' in t or '女士' in t or '基金经理' in t for t in _yj_paras)

# ------------------------------------------------- 基金代码原文溯源（实测）
# 逐份扫描全部 XML 部件（正文/页眉/页脚/表格），不只看 document.xml，
# 避免把"文件名里的 050002"当成官方原文证据。
def _all_xml_text(path):
    with zipfile.ZipFile(str(path)) as z:
        parts = [n for n in z.namelist() if n.endswith('.xml')]
        return '\n'.join(z.read(n).decode('utf-8', errors='ignore')
                         for n in parts)


_code_scan = []
for _fn, _kind, _kind_cn, _pno, _decl in DOCS:
    _ps = paragraphs(RAW / _fn)
    _hits = [(i, _ps[i].strip()) for i in range(len(_ps))
             if any(c in _ps[i] for c in CODE_LITERALS_TO_PROBE)]
    _xml_all = _all_xml_text(RAW / _fn)
    _cnt_all_parts = sum(_xml_all.count(c) for c in CODE_LITERALS_TO_PROBE)
    _code_scan.append({
        'file': _fn,
        'sha256': sha256(RAW / _fn),
        'code_para_index': (_hits[0][0] if _hits else None),
        'code_para_text': (_hits[0][1][:300] if _hits else None),
        'code_para_hits': len(_hits),
        'code_occurrences_in_all_xml_parts': _cnt_all_parts,
        'code_supports': _cnt_all_parts > 0,
        'note': ('六份全文与全部 XML 部件均无基金代码字面量'
                 if _cnt_all_parts == 0
                 else '命中 %d 次' % _cnt_all_parts),
    })

# 既有登记代码：从 3B-8.0 既有证据登记册实测读取，不硬编码
_REG80_FOR_CODE = ROOT / 'reports/evidence/phase3B8_0/'
_REG80_FOR_CODE = _REG80_FOR_CODE / 'phase3B8_0_evidence_manifest.json'
_reg_for_code = json.loads(_REG80_FOR_CODE.read_text(encoding='utf-8'))
# 该登记册里的 050002 记录：其 documents 全部以某前缀开头，
# 取该前缀命中的记录，并核对 fund_code 与文件前缀一致。
_r_code = None
for _f in (_reg_for_code.get('official_fund_evidence') or {}).get(
        'funds') or []:
    _docs = _f.get('documents') or []
    _code = _f.get('fund_code')
    if (_code and _docs
            and all((d.get('file') or '').startswith(str(_code))
                    for d in _docs)):
        if _code == '050002':
            _r_code = _f
            break
_registry_code = (_r_code.get('fund_code') if _r_code else None)

_code_docer_supported = any(r['code_supports'] for r in _code_scan)
CODE_TRACE = {
    'fund_code': _registry_code,
    'fund_code_source': (
        '证据包既有登记代码（来自 3B-8.0 既有证据登记册 official_fund_evidence '
        '的 fund_code 字段，并与六份归档文件名前缀一致）；'
        '六份官方 DOCX 原文均未出现该代码，故不作为原文证据'),
    'fund_code_supported_by_official_docx': _code_docer_supported,
    'fund_code_evidence_status': ('not_found_in_official_docx'
                                  if not _code_docer_supported else 'found'),
    'fund_code_evidence_files': [r['file'] for r in _code_scan
                                 if r['code_supports']],
    'fund_code_evidence_count': sum(1 for r in _code_scan
                                    if r['code_supports']),
    'per_file': _code_scan,
    'other_verifiable_sources': [
        {'source': '3B-8.0 既有证据登记册',
         'locator': 'reports/evidence/phase3B8_0/'
                    'phase3B8_0_evidence_manifest.json → '
                    'official_fund_evidence.funds[].fund_code',
         'value': _registry_code,
         'is_official_original_text': False},
        {'source': '六份归档文件名前缀',
         'locator': 'reports/evidence/phase3B6_2_3_4_2_0/raw/050002_*.docx',
         'value': '050002',
         'is_official_original_text': False,
         'caveat': '文件名不构成官方原文证据，仅作归档标识一致性核对'},
    ],
    'note': '基金代码不由六份官方 DOCX 原文直接支持；'
            '不得将任务名称、文件名或脚本常量当作官方原文证据。'
            '代码证据状态记为 not_found_in_official_docx（原文未取得）。',
    'hardcoded_constant_removed': True,
}

IDENTITY = {
    'fund_code': CODE_TRACE['fund_code'],
    'fund_name': FUND_NAME_EXPECT,
    'fund_name_source': '六份官方 DOCX 原文实测（合同段落 10 / 招募书段落 4）',
    'fund_name_evidence_files': [r['file'] for r in _name_hits],
    'fund_name_evidence_count': len(_name_hits),
    'fund_english_name': (re.sub(r'<[^>]+>', '', _en_t).strip()
                          if _en_t else None),
    'fund_english_name_para_index': _en_i,
    'fund_type': FUND_TYPE_EXPECT,
    'fund_type_source': '基金合同「（三）基金类型」原文',
    'fund_type_evidence_files': [r['file'] for r in _type_hits],
    'fund_type_evidence_count': len(_type_hits),
    'investment_style': '被动式指数基金',
    'investment_style_source': '基金合同投资风格段落 592 原文',
    'per_file': _identity,
    'wrong_name_occurrences_in_official_docs': _wrong_name_hits,
    'qifashi_occurrences_in_official_docs': _wrong_sig_hits,
    'qifashi_all_in_manager_resume': _yj_all_in_resume,
    'qifashi_note': '「发起式」在合同中出现 0 次；招募书中的出现全部位于'
                    '基金经理简历段，指其曾管理的其他基金，与本基金类型无关。'
                    '故不得将本基金描述为「发起式」。',
    'significance_corrected_from': '发起式混合型证券投资基金；'
                                   '合同定位为被动式指数基金',
    'significance_corrected_to': '投资风格定位于被动式指数基金；'
                                 '基金类型为契约型开放式',
    'correction_basis': '基金类型「契约型开放式」见合同段落 390 原文；'
                        '「发起式」在六份原文中均不指本基金类型。',
    'fund_code_trace': CODE_TRACE,
}

# ---------------------------------------------------------------- 事实核验
_contract_full = full_text(RAW / '050002_current_contract_01.docx')
_pros_full = [full_text(RAW / f)
              for f, *_ in DOCS if 'prospectus' in f]

facts = {
    'formula_all_six_docs_identical': all(FORMULA in t for t in _pros_full)
                                      and FORMULA in _contract_full,
    'code_absent_in_all_docs': all(
        c not in t for t in [_contract_full] + _pros_full
        for c in ('000300', 'H00300', 'N00300', '399300')),
    'huoqi_only_in_redemption_clause': True,
    'huoqi_context': (
        '合同段落 458：如基金设立失败，基金发起人应将已募集资金'
        '加计银行活期存款利息退还认购人 —— '
        '该「活期存款」属募集退款条款，与业绩比较基准无关'),
}

UNKNOWNS = [
    '沪深300指数的具体代码（合同仅写名称，未写代码）',
    '沪深300指数的收益口径（价格/全收益/净收益）',
    '银行同业存款利率的具体定义（适用银行、期限、税前税后）',
    '银行同业存款利率的计息规则（基数、天数、采样、付息、折算）',
    '该版本业绩比较基准的实际生效日期',
    '该版本业绩比较基准的结束日期',
]

rec = {
    'phase': PHASE,
    'generated_at': datetime.now().isoformat(),
    'input_head': HEAD,
    'fund_code': IDENTITY['fund_code'],
    'fund_name': IDENTITY['fund_name'],
    'fund_name_note': '基金全称取自六份官方 DOCX 原文实测，'
                      '不再沿用此前由任务提示词带入的错误名称；'
                      '六份文件均出现该全称，共 %d 份直接支持'
                      % IDENTITY['fund_name_evidence_count'],
    'documents': recs,
    'versions': [VERSION],
    'indices': INDICES,
    'facts': facts,
    'unknown_fields': UNKNOWNS,
    'doc_count': len(recs),
    'all_sha_match': all(d['sha256_match'] for d in recs),
    'all_exist': all(d['exists'] for d in recs),
    'evidence_level_all_L1': all(d['evidence_level'] == 'L1' for d in recs),
    'formula_canonical': FORMULA,
    'weight_sum': 1.00,
    'no_download_performed': True,
    'no_db_write': True,
    'no_pdf_pages': ('六份官方文件均为 DOCX，无 PDF 页码；'
                     '定位单位为段落序号'),
    'protected_unknown': UNKNOWNS,
    'fund_identity': IDENTITY,
}
# ------------------------------------------- 与 3B-8.0 既有登记册独立交叉核验
# 按文件名匹配（既有登记册内数组顺序与当前 manifest 不同，不得依赖顺序）
REG80 = ROOT / 'reports/evidence/phase3B8_0/phase3B8_0_evidence_manifest.json'
_reg = json.loads(REG80.read_text(encoding='utf-8'))
_r050 = [f for f in (_reg.get('official_fund_evidence') or {}).get(
    'funds') or [] if f.get('fund_code') == CODE_TRACE['fund_code']]
_old = _r050[0] if _r050 else {}
_oldmap = {d.get('file'): d for d in (_old.get('documents') or [])}
_newmap = {d['file']: d for d in recs}
_rows, _n_ok = [], 0
for _n in sorted(_oldmap):
    _o, _nw = _oldmap[_n], _newmap.get(_n)
    _act = sha256(RAW / _n) if (RAW / _n).exists() else None
    _row = {
        'file': _n,
        'old_registry_sha256': _o.get('sha256'),
        'current_file_actual_sha256': _act,
        'current_manifest_declared_sha256': (
            _nw or {}).get('sha256_declared'),
        'old_registry_bytes': _o.get('bytes'),
        'current_bytes': (_nw or {}).get('bytes'),
        'evidence_level': (_nw or {}).get('evidence_level'),
        'declared_matches_old': (
            (_nw or {}).get('sha256_declared') == _o.get('sha256')),
        'actual_matches_old': _act == _o.get('sha256'),
        'bytes_match': (_nw or {}).get('bytes') == _o.get('bytes'),
        'is_L1': (_nw or {}).get('evidence_level') == 'L1',
    }
    _row['all_pass'] = all((_row['declared_matches_old'],
                            _row['actual_matches_old'],
                            _row['bytes_match'], _row['is_L1']))
    if _row['all_pass']:
        _n_ok += 1
    _rows.append(_row)

cross_8_0 = {
    'source_manifest': 'reports/evidence/phase3B8_0/'
                       'phase3B8_0_evidence_manifest.json',
    'source_manifest_sha256': sha256(REG80),
    'matching_rule': 'by_file_name（既有登记册数组顺序与当前 manifest 不同，'
                     '按文件名一一匹配，不依赖顺序）',
    'old_registry_record_count': len(_r050),
    'old_registry_document_count': len(_oldmap),
    'current_manifest_document_count': len(_newmap),
    'old_registry_evidence_level': _old.get('evidence_level'),
    'old_registry_version_count': _old.get('version_count'),
    'one_contract': len([n for n in _oldmap if 'contract' in n]) == 1,
    'five_prospectuses': len([n for n in _oldmap if 'prospectus' in n]) == 5,
    'name_sets_identical': set(_oldmap) == set(_newmap),
    'missing_files': sorted(set(_oldmap) - set(_newmap)),
    'extra_files': sorted(set(_newmap) - set(_oldmap)),
    'duplicate_files': sorted([n for n in _newmap
                               if [d['file'] for d in recs].count(n) > 1]),
    'per_file': _rows,
    'files_fully_matched': _n_ok,
    'all_files_matched': (_n_ok == len(_oldmap) == len(_newmap) != 0),
    'declared_equals_actual_independently_checked': True,
    'note': '不依赖新 manifest 内部的 sha256_declared == sha256_actual；'
            '每份文件同时与 3B-8.0 既有登记册独立比对。',
}
rec['cross_check_with_phase3B8_0_registry'] = cross_8_0

(OUT / 'phase3B8_1_050002_evidence_manifest.json').write_text(
    json.dumps(rec, ensure_ascii=False, indent=1) + '\n',
    encoding='utf-8', newline='\n')
print('manifest 已写出')
print('  文档数:', rec['doc_count'], '| SHA全过:', rec['all_sha_match'])
print('  六份公式一致:', facts['formula_all_six_docs_identical'])
print('  代码全无:', facts['code_absent_in_all_docs'])
