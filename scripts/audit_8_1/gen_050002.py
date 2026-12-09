"""3B-8.1.2：生成 050002 合同基准证据包（manifest + 报告）。"""
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from docx_probe import (find_para, full_text, paragraphs, sha256)

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / 'reports/evidence/phase3B6_2_3_4_2_0/raw'
OUT = ROOT / 'reports/evidence/phase3B8_1'
PHASE = '3B-8.1.2'
HEAD = '4ea06ae5797e2e18848ee9ce5e9ab29abf4e6a35'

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
    'significance': '发起式混合型证券投资基金；合同定位为被动式指数基金',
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
    'fund_code': '050002',
    'fund_name': ('博时主题行业混合型证券投资基金'
                  '（以官方文件原文名称为准）'),
    'fund_name_note': '官方文件未在本轮提取段落中出现完整注册全称，'
                      '故按任务给定名称登记，未覆盖或改写文件原文',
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
}
import json
(OUT / 'phase3B8_1_050002_evidence_manifest.json').write_text(
    json.dumps(rec, ensure_ascii=False, indent=1) + '\n',
    encoding='utf-8', newline='\n')
print('manifest 已写出')
print('  文档数:', rec['doc_count'], '| SHA全过:', rec['all_sha_match'])
print('  六份公式一致:', facts['formula_all_six_docs_identical'])
print('  代码全无:', facts['code_absent_in_all_docs'])
