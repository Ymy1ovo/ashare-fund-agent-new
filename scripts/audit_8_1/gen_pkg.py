"""3B-8.1.1：生成 001938 合同基准证据包（报告 + manifest）。"""
import hashlib
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / 'reports/evidence/phase3B6_2_3_4_4_0/raw'
RAW2 = ROOT / 'reports/evidence/phase3B6_2_3_4_2_0/raw'
OUT = ROOT / 'reports/evidence/phase3B8_1'
PHASE = '3B-8.1.1'
HEAD = 'ad50ee5d1e79d776a84baab93dac3aac5123733a'


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


# ---------------------------------------------------------------- 证据登记
DOCS = [
    {
        'file': '001938_contract_20261130.pdf',
        'doc_kind': 'current_contract',
        'publisher': '中欧基金管理有限公司',
        'publish_date': '2026-11-30',
        'pdf_page': 51,
        'doc_page': 49,
        'page_offset': 2,
        'page_note': 'PDF 第51页正文页脚标注为「49」，封面与目录占 2 页',
        'sha256_declared': '180e70509c9cdc7df5eac2f3f7656de817265926e92c5d803e66eb9350a76dd7',
        'supports': ['现行完整公式', '现行权重 90/10'],
        'is_direct_official': True,
        'evidence_level': 'L1',
    },
    {
        'file': '001938_prospectus_20261130.pdf',
        'doc_kind': 'current_prospectus',
        'publisher': '中欧基金管理有限公司',
        'publish_date': '2026-11-30',
        'pdf_page': 54,
        'doc_page': 53,
        'page_offset': 1,
        'page_note': 'PDF 第54页页脚标注为「第53页 共141页」，首页为「第0页」',
        'sha256_declared': '7f17667984a992c40d5a342752bcb04fe205012a4f96aa095799fb33afdd9efb',
        'supports': ['现行完整公式（与合同一致）'],
        'is_direct_official': True,
        'evidence_level': 'L1',
    },
    {
        'file': '001938_annual_report_2025.pdf',
        'doc_kind': 'annual_report',
        'publisher': '中欧基金管理有限公司',
        'publish_date': '2026-03-31',
        'pdf_page': 8,
        'doc_page': 8,
        'page_offset': 0,
        'page_note': 'PDF 页与页脚标注一致（第8页 共73页）',
        'sha256_declared': '1400fb1052d737a2ad9245eaeed0be401ad15fcd29197d10f7b0c1f4e67a91f0',
        'supports': ['旧版完整公式'],
        'is_direct_official': True,
        'evidence_level': 'L1',
    },
    {
        'file': '001938_interim_report_2026.pdf',
        'doc_kind': 'interim_report',
        'publisher': '中欧基金管理有限公司',
        'publish_date': '2026-08-29',
        'pdf_page': 7,
        'doc_page': 7,
        'page_offset': 0,
        'page_note': 'PDF 页与页脚标注一致（第7页 共57页）',
        'sha256_declared': 'ecb689d5a1860f37fa31fd944df7b52aeda66b0d7ec7d209796c57e8e53c6ccc',
        'supports': ['旧版完整公式（与年报一致）'],
        'is_direct_official': True,
        'evidence_level': 'L1',
    },
    {
        'file': '001938_contract_20261030.pdf',
        'doc_kind': 'contract_revision',
        'publisher': '中欧基金管理有限公司',
        'publish_date': '2026-10-30',
        'pdf_page': 51,
        'doc_page': 49,
        'page_offset': 2,
        'page_note': 'PDF 第51页正文页脚标注为「49」',
        'sha256_declared': '44a0f82e264a98e140aad5f92b685d8ed6a60534aad57f735338188dbf4a7cf1',
        'supports': ['已含新公式（法律适用状态 unknown，不作为生效日证据）'],
        'is_direct_official': True,
        'evidence_level': 'L1',
    },
]


DOCS.append({
    'file': '001938_benchmark_change_notice_01.pdf',
    'doc_kind': 'benchmark_change_notice',
    'publisher': '中欧基金管理有限公司',
    'publish_date': '2026-10-30',
    'pdf_page': 5,
    'doc_page': 5,
    'page_offset': 0,
    'page_note': 'PDF 页与页脚标注一致',
    'paragraph_page': 12,
    'paragraph_page_note': '001938 专属段落（十二条）位于 PDF 第12页，'
                           '该页仅说明基准要素由中证500更换为中证800，'
                           '不含生效日期表述',
    'sha256_declared': '3b011461cd7e4e8cfc355c2ead61565f9745efd32ef3aca0334d7e34e12e23f8',
    'supports': ['现行基准生效日 2026-11-30（p5 原文）',
                 '001938 基准要素变更说明（p12）'],
    'is_direct_official': True,
    'evidence_level': 'L1',
    'raw_dir': 'RAW2',
})

for d in DOCS:
    _base = RAW2 if d.get('raw_dir') == 'RAW2' else RAW
    d['raw_path'] = (str(_base.relative_to(ROOT)).replace('\\', '/')
                     + '/' + d['file'])
    d['exists'] = (_base / d['file']).exists()

for d in DOCS:
    _base = RAW2 if d.get('raw_dir') == 'RAW2' else RAW
    p = _base / d['file']
    d['sha256_actual'] = sha(p) if p.exists() else None
    d['sha256_match'] = (d['sha256_actual'] == d['sha256_declared'])
    d['bytes'] = (_base / d['file']).stat().st_size if d['exists'] else None

# ---------------------------------------------------------------- 版本
VERSIONS = [
    {
        'role': '旧版（历史）',
        'formula': '中证500指数收益率*90%+中证综合债券指数收益率*10%',
        'components': [
            {'name': '中证500指数', 'weight': '90%', 'weight_ratio': 0.90,
             'index_code': '000905',
             'code_source': '指数通用代码；基金合同/定期报告原文未出现代码',
             'return_type': 'unknown',
             'return_type_note': '定期报告未说明价格/全收益口径'},
            {'name': '中证综合债券指数', 'weight': '10%', 'weight_ratio': 0.10,
             'index_code': None,
             'code_source': 'unknown',
             'return_type': 'unknown',
             'return_type_note': '定期报告未说明债券口径'},
        ],
        'weights_verified': True,
        'weight_sum': 1.0,
        'evidence_docs': ['001938_annual_report_2025.pdf',
                          '001938_interim_report_2026.pdf'],
        'effective_from': None,
        'effective_from_status': 'unknown',
        'effective_to': None,
        'effective_to_status': 'null',
        'evidence_level': 'L1',
    },
    {
        'role': '现行版（2026-11-30 起）',
        'formula': '中证800指数收益率*90%+中证综合债指数收益率*10%',
        'components': [
            {'name': '中证800指数', 'weight': '90%', 'weight_ratio': 0.90,
             'index_code': '000906',
             'code_source': '指数通用代码；合同原文未出现代码',
             'return_type': 'unknown',
             'return_type_note': '合同原文未说明价格/全收益口径'},
            {'name': '中证综合债指数', 'weight': '10%', 'weight_ratio': 0.10,
             'index_code': 'H11009',
             'code_source': '指数通用代码；合同原文未出现代码',
             'return_type': 'unknown',
             'return_type_note': '合同原文未说明债券口径'},
        ],
        'weights_verified': True,
        'weight_sum': 1.0,
        'evidence_docs': ['001938_contract_20261130.pdf',
                          '001938_prospectus_20261130.pdf'],
        'effective_from': '2026-11-30',
        'effective_from_basis': (
            '公告 PDF 第5页原文：「三、上述基金修订后的基金合同、'
            '托管协议（如有）自2026年11月30日起生效。」'),
        'effective_from_evidence_file': (
            '001938_benchmark_change_notice_01.pdf'),
        'effective_from_evidence_page': 5,
        'effective_from_evidence_type': '官方原文直接支持',
        'effective_to': None,
        'effective_to_status': 'null（现行版本）',
        'evidence_level': 'L1',
    },
]

# ---------------------------------------------------------------- 指数核验
INDICES = [
    {
        'index_code': '000906',
        'name': '中证800指数',
        'used_in': '现行版股票成分',
        'identity_confirmed': 'inherited', 
        'identity_note': '名称与代码为市场通用对应；本次未取得中证官方编制方案原件',
        'return_type_confirmed': 'unknown',
        'return_type_note': '未取得中证官方口径文件；合同亦未指定',
        'contract_specifies_code': False,
        'official_mapping_doc': False,
    },
    {
        'index_code': 'H11009',
        'name': '中证综合债指数',
        'used_in': '现行版债券成分',
        'identity_confirmed': 'inherited',
        'identity_note': '名称与代码为市场通用对应；本次未取得中证官方编制方案原件',
        'return_type_confirmed': 'unknown',
        'return_type_note': '未取得中证官方口径文件；合同亦未指定',
        'contract_specifies_code': False,
        'official_mapping_doc': False,
    },
    {
        'index_code': '000905',
        'name': '中证500指数',
        'used_in': '旧版股票成分',
        'identity_confirmed': 'inherited',
        'identity_note': '名称与代码为市场通用对应；定期报告未出现代码',
        'return_type_confirmed': 'unknown',
        'return_type_note': '未取得中证官方口径文件',
        'contract_specifies_code': False,
        'official_mapping_doc': False,
    },
    {
        'index_code': None,
        'name': '中证综合债券指数（旧版）',
        'used_in': '旧版债券成分',
        'identity_confirmed': 'unknown',
        'identity_note': '定期报告未给出代码，无法确认具体指数',
        'return_type_confirmed': 'unknown',
        'return_type_note': '未取得官方口径',
        'contract_specifies_code': False,
        'official_mapping_doc': False,
    },
]

UNKNOWNS = [
    '现行中证800指数（000906）的合同收益口径',
    '现行中证综合债指数（H11009）的合同收益口径',
    '旧版中证500指数（000905）的合同收益口径',
    '旧版中证综合债券指数的代码与收益口径',
    '旧版公式的实际生效日期',
    '旧版公式的明确结束日期',
    '2026-10-30 合同版本在 2026-11-30 之前的法律适用状态',
]

rec = {
    'phase': PHASE,
    'generated_at': datetime.now().isoformat(),
    'input_head': HEAD,
    'fund_code': '001938',
    'fund_name': '中欧时代先锋股票型发起式证券投资基金',
    'documents': DOCS,
    'versions': VERSIONS,
    'indices': INDICES,
    'unknown_fields': UNKNOWNS,
    'doc_count': len(DOCS),
    'all_sha_match': all(d['sha256_match'] for d in DOCS),
    'all_exist': all(d['exists'] for d in DOCS),
    'evidence_level_all_L1': all(d['evidence_level'] == 'L1' for d in DOCS),
    'weights_verified_both': all(v['weights_verified'] for v in VERSIONS),
    'weight_sums': {v['role']: v['weight_sum'] for v in VERSIONS},
    'no_download_performed': True,
    'no_db_write': True,
    'protected_unknown': UNKNOWNS,
}
p = OUT / 'phase3B8_1_001938_evidence_manifest.json'
p.write_text(json.dumps(rec, ensure_ascii=False, indent=1) + '\n',
             encoding='utf-8', newline='\n')
print('manifest 已写出')
print('  文档数:', rec['doc_count'], '| SHA全过:', rec['all_sha_match'])
print('  全部 L1:', rec['evidence_level_all_L1'])
print('  权重合计:', rec['weight_sums'])
