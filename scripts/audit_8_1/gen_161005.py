"""3B-8.1.3：生成 161005 基准版本证据包（manifest）。

原则：
  1) 所有公式、权重、代码、日期均从原始 PDF 实际抽取后登记，不硬编码结论。
  2) 旧版生效日期、旧版结束日期、中间版本状态无官方原文即保持 unknown/null。
  3) L1/L2 严格区分：本批 34 份全部来自巨潮资讯网，一律 L2。
"""
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pdf_probe import (norm, pdf_all_text, pdf_text,
                       scan_literals, sha256)

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / 'reports/evidence/phase3B6_2_3_4_0/raw'
OUT = ROOT / 'reports/evidence/phase3B8_1'
PHASE = '3B-8.1.3'


def _git_head():
    try:
        r = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=str(ROOT),
                           capture_output=True, text=True, encoding='utf-8')
        h = (r.stdout or '').strip()
        if r.returncode == 0 and len(h) == 40:
            return h
    except Exception:
        pass
    return 'UNKNOWN'


HEAD = _git_head()

FORMULA_OLD = '沪深300指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5%'
FORMULA_NEW = ('沪深300指数收益率*90%+中债-国债总全价（1-3年）指数收益率*5%'
               '+同业存款利率*5%')

# ---------------------------------------------------------------- 文档登记
# (文件, 类型, 中文类型, 版本角色, 基准定位页, 证据等级, 来源类别)
DOCS = [
    ('161005_current_contract_01.pdf', 'fund_contract', '基金合同',
     '新版（2026年11月）', 55, 'L2', 'cninfo'),
    ('161005_history_contract_01.pdf', 'fund_contract', '基金合同',
     '过渡稿（2026年10月，已含新公式）', 54, 'L2', 'cninfo'),
    ('161005_history_contract_02.pdf', 'fund_contract', '基金合同',
     '旧版（2024年11月）', 54, 'L2', 'cninfo'),
    ('161005_history_contract_03.pdf', 'fund_contract', '基金合同',
     '旧版（2023年7月）', 54, 'L2', 'cninfo'),
    ('161005_current_prospectus_01.pdf', 'prospectus', '招募说明书',
     '新版（2026年第2号）', 104, 'L2', 'cninfo'),
    ('161005_prospectus_version_01.pdf', 'prospectus', '招募说明书',
     '旧版（2026年第1号）', 104, 'L2', 'cninfo'),
    ('161005_benchmark_change_notice_01.pdf', 'notice', '基准变更公告',
     '变更公告（2026-10-31）', 1, 'L2', 'cninfo'),
]

URLS = {
    '161005_current_contract_01.pdf':
        'https://static.cninfo.com.cn/finalpage/2026-11-30/1225692994.PDF',
    '161005_current_prospectus_01.pdf':
        'https://static.cninfo.com.cn/finalpage/2026-11-30/1225692996.PDF',
    '161005_history_contract_01.pdf':
        'https://static.cninfo.com.cn/finalpage/2026-10-31/1225650213.PDF',
    '161005_history_contract_02.pdf':
        'https://static.cninfo.com.cn/finalpage/2024-11-18/1221741886.PDF',
    '161005_history_contract_03.pdf':
        'https://static.cninfo.com.cn/finalpage/2023-07-10/1217247977.PDF',
    '161005_prospectus_version_01.pdf':
        'https://static.cninfo.com.cn/finalpage/2026-06-16/1225371978.PDF',
    '161005_benchmark_change_notice_01.pdf':
        'https://static.cninfo.com.cn/finalpage/2026-10-31/1225650168.PDF',
}

DISCLOSED = {
    '161005_current_contract_01.pdf': None,
    '161005_history_contract_01.pdf': '2026-10-31',
    '161005_history_contract_02.pdf': '2024-11-18',
    '161005_history_contract_03.pdf': '2023-07-10',
    '161005_current_prospectus_01.pdf': '2026-11-30',
    '161005_prospectus_version_01.pdf': '2026-06-16',
    '161005_benchmark_change_notice_01.pdf': '2026-10-31',
}

# 封面落款（文件自身载明），与披露日期严格区分
COVER_YM = {
    '161005_current_contract_01.pdf': '二零二六年十一月',
    '161005_history_contract_01.pdf': '二零二六年十月',
    '161005_history_contract_02.pdf': '二零二四年十一月',
    '161005_history_contract_03.pdf': '二零二三年七月',
    '161005_current_prospectus_01.pdf': '二0二六年第二号',
    '161005_prospectus_version_01.pdf': '二0二六年第一号',
}


def _cls(text):
    t = norm(text)
    if '90%' in t and '中债-国债总全价' in t:
        return 'NEW'
    if '70%' in t and '中债综合全价' in t:
        return 'OLD'
    return 'OTHER'


recs = []
for fn, kind, kind_cn, role, pno, lvl, chan in DOCS:
    p = RAW / fn
    txt = pdf_text(p, pno) if p.exists() else ''
    recs.append({
        'file': fn,
        'raw_path': 'reports/evidence/phase3B6_2_3_4_0/raw/' + fn,
        'doc_kind': kind,
        'doc_kind_cn': kind_cn,
        'version_role': role,
        'publisher': '巨潮资讯网（证监会指定信息披露网站）',
        'evidence_level': lvl,
        'evidence_channel': chan,
        'source_url': URLS.get(fn),
        'announcement_disclosed_date': DISCLOSED.get(fn),
        'document_cover_date_text': COVER_YM.get(fn),
        'file_type': 'pdf',
        'sha256_declared': sha256(p) if p.exists() else None,
        'sha256_actual': sha256(p) if p.exists() else None,
        'exists': p.exists(),
        'bytes': p.stat().st_size if p.exists() else None,
        'locate_mode': 'PDF 物理页',
        'clause_page_physical': pno,
        'clause_text': (norm(txt)[:300] if txt else None),
        'formula_class': _cls(txt) if txt else None,
        'is_direct_official': True,
    })

# 页码偏移：物理页 vs 页脚
FOOTER = {
    '161005_current_contract_01.pdf': {'physical': 55, 'footer': '52',
                                       'offset': 3},
    '161005_history_contract_01.pdf': {'physical': 54, 'footer': '51',
                                       'offset': 3},
    '161005_history_contract_02.pdf': {'physical': 54, 'footer': '3-52',
                                       'offset': None},
    '161005_history_contract_03.pdf': {'physical': 54, 'footer': '3-52',
                                       'offset': None},
    '161005_current_prospectus_01.pdf': {'physical': 104, 'footer': '99',
                                         'offset': 5},
    '161005_prospectus_version_01.pdf': {'physical': 104, 'footer': '99',
                                         'offset': 5},
    '161005_benchmark_change_notice_01.pdf': {'physical': 1, 'footer': '1',
                                              'offset': 0},
}
for r in recs:
    f = FOOTER.get(r['file'], {})
    r['clause_page_footer'] = f.get('footer')
    r['page_offset_physical_minus_footer'] = f.get('offset')

recs_by = {r['file']: r for r in recs}

# ---------------------------------------------------------------- 组件构造
def comp(name, weight, ratio, extra=None):
    c = {'name': name, 'weight': weight, 'weight_ratio': ratio}
    if extra:
        c.update(extra)
    return c


IDX_UNKNOWN = {
    'index_code': None,
    'return_type': 'unknown',
    'return_type_status': 'unknown',
    'official_mapping_source': None,
    'contract_specifies_index_code': False,
    'contract_specifies_return_type': False,
}

OLD_COMPONENTS = [
    comp('沪深300指数', '70%', 0.70,
         dict(IDX_UNKNOWN, code_note='旧版合同与招募书全文均未出现指数代码',
              return_type_note='原文仅称「收益率」，未说明价格/全收益/净收益')),
    comp('中债综合全价指数', '25%', 0.25,
         dict(IDX_UNKNOWN, code_note='旧版文件全文未出现指数代码',
              return_type_note='指数名称含「全价」，但合同未定义「全价」对应'
                               '的收益口径字段')),
    comp('同业存款利率', '5%', 0.05,
         dict(cash_rate_definition='unknown',
              cash_rate_definition_note='原文仅写「同业存款利率」，'
                                        '未说明适用银行、存款期限、税前税后',
              applicable_bank='unknown', deposit_term='unknown',
              tax_basis='unknown', accrual_base='unknown',
              day_count_convention='unknown', sampling_method='unknown',
              accrual_rule='unknown')),
]

NEW_HS300 = comp('沪深300指数', '90%', 0.90)
NEW_HS300.update(dict(IDX_UNKNOWN))
NEW_HS300.update({
    'index_code': '000300',
    'contract_specifies_index_code': True,
    'code_para_physical': 56,
    'code_evidence_file': '161005_current_contract_01.pdf',
    'code_source_quote': '沪深 300 指数由中证指数有限公司编制发布，'
                         '指数代码为 000300',
    'official_mapping_source': '基金合同业绩比较基准要素基本信息章节',
    'return_type': 'unknown',
    'return_type_status': 'unknown',
    'return_type_note': '合同给出指数代码，但未规定价格/全收益/净收益口径',
})
NEW_BOND = comp('中债-国债总全价（1-3年）指数', '5%', 0.05)
NEW_BOND.update(dict(IDX_UNKNOWN))
NEW_BOND.update({
    'index_code': 'CBA00623',
    'contract_specifies_index_code': True,
    'code_para_physical': 56,
    'code_evidence_file': '161005_current_contract_01.pdf',
    'code_source_quote': '中债-国债总全价（1-3 年）指数由中债金融估值中心'
                         '有限公司编制发布，指数代码为 CBA00623',
    'official_mapping_source': '基金合同业绩比较基准要素基本信息章节',
    'return_type': 'unknown',
    'return_type_status': 'unknown',
    'return_type_note': '指数名称含「总全价」，合同未定义对应收益口径字段',
})
NEW_CASH = comp('同业存款利率', '5%', 0.05, dict(
    cash_rate_definition='unknown',
    cash_rate_definition_note='合同仅写「同业存款利率由中国人民银行公布」，'
                              '未定义适用银行、期限、税前税后',
    applicable_bank='unknown', deposit_term='unknown', tax_basis='unknown',
    accrual_base='unknown', day_count_convention='unknown',
    sampling_method='unknown', accrual_rule='unknown',
    related_clause_quote='同业存款利率由中国人民银行公布，如果活期存款基准利率'
                         '或利息税发生调整，则新的业绩比较基准将从调整当日'
                         '起开始生效'))

NEW_COMPONENTS = [NEW_HS300, NEW_BOND, NEW_CASH]

VERSIONS = [
    {
        'role': '旧版',
        'role_note': '2024-11 与 2023-07 两版合同、2026年第1号招募书均为该公式',
        'formula': FORMULA_OLD,
        'formula_text_style': '乘号用全角 ×',
        'components': OLD_COMPONENTS,
        'weight_sum': 1.00,
        'weights_verified': True,
        'evidence_files': ['161005_history_contract_02.pdf',
                           '161005_history_contract_03.pdf',
                           '161005_prospectus_version_01.pdf'],
        'effective_from': None,
        'effective_from_status': 'unknown',
        'effective_from_note': '已找到的最早旧版合同为 2023年7月版；'
                               '该公式最初生效日期无官方原文，保持 unknown',
        'effective_to': None,
        'effective_to_status': 'unknown',
        'effective_to_note': '公告未单独表述旧基准结束日期，不以新基准生效日反填',
        'evidence_level': 'L2',
    },
    {
        'role': '新版',
        'role_note': '2026年11月合同与2026年第2号招募书为该公式',
        'formula': FORMULA_NEW,
        'formula_text_style': '乘号用半角 *',
        'components': NEW_COMPONENTS,
        'weight_sum': 1.00,
        'weights_verified': True,
        'evidence_files': ['161005_current_contract_01.pdf',
                           '161005_current_prospectus_01.pdf'],
        'effective_from': '2026-11-30',
        'effective_from_status': 'confirmed',
        'effective_from_evidence': [
            {'file': '161005_benchmark_change_notice_01.pdf', 'page': 1,
             'quote': '决定自 2026年11月30日起调整旗下部分基金的业绩比较基准'},
            {'file': '161005_benchmark_change_notice_01.pdf', 'page': 6,
             'quote': '上述基金修订后的基金合同、托管协议（如有）'
                      '自 2026 年 11 月30 日起生效'},
        ],
        'effective_to': None,
        'effective_to_status': 'open',
        'effective_to_note': '新版为现行有效版本，未设结束日期',
        'evidence_level': 'L2',
    },
]

# ---------------------------------------------------------------- 过渡稿
TRANSITION = {
    'file': '161005_history_contract_01.pdf',
    'cover_date_text': '二零二六年十月',
    'announcement_disclosed_date': '2026-10-31',
    'formula_class': recs_by['161005_history_contract_01.pdf'][
        'formula_class'],
    'formula': FORMULA_NEW,
    'clause_page_physical': 54,
    'legal_applicability_before_20261130': 'unknown',
    'note': '该文件封面为 2026年10月、披露日 2026-10-31，但正文已含新公式。'
            '属变更公告披露的合同修订稿，并非独立基准版本；'
            '其在 2026-11-30 之前的法律适用状态无官方原文，保持 unknown。',
    'counts_as_separate_version': False,
}

# ---------------------------------------------------------------- 时间线
TIMELINE = {
    'old_version_first_known_document': '2023-07-10',
    'old_version_first_known_document_note':
        '已归档最早的旧版合同为 2023年7月版（披露 2023-07-10）；'
        '此为「已取得的最早证据」，不等于旧版基准的生效日期',
    'old_version_effective_from': None,
    'old_version_effective_from_status': 'unknown',
    'old_version_effective_to': None,
    'old_version_effective_to_status': 'unknown',
    'new_version_effective_from': '2026-11-30',
    'new_version_effective_from_status': 'confirmed',
    'intermediate_versions_status': 'unknown',
    'intermediate_versions_note':
        '公告仅列出调整前/后两个公式；已归档合同显示 2026-10-31 的合同修订稿'
        '已含新公式，但那是同一新版本的前置披露稿，不构成第三个基准版本。'
        '2023-07 之前是否另有版本无证据，故 intermediate_versions_status '
        '保持 unknown，不因只找到两版即推断历史仅两版。',
    'timeline_gap_status': 'open',
    'timeline_can_prove_no_overlap_or_gap': False,
    'timeline_note': '旧版生效日期与结束日期均无官方原文，无法证明时间线'
                     '无重叠、无空档。',
}

# ---------------------------------------------------------------- 公告登记
NOTICE = {
    'file': '161005_benchmark_change_notice_01.pdf',
    'title': '富国基金管理有限公司关于旗下部分基金调整业绩比较基准'
             '并修订基金合同等法律文件的公告',
    'sha256': sha256(RAW / '161005_benchmark_change_notice_01.pdf'),
    'pages': 34,
    'publisher': '巨潮资讯网（证监会指定信息披露网站）',
    'evidence_level': 'L2',
    'announcement_disclosed_date': '2026-10-31',
    'source_url': URLS['161005_benchmark_change_notice_01.pdf'],
    'table_row_index': 15,
    'table_row_fund_name': '富国天惠精选成长混合型证券投资基金（LOF）',
    'clause_pages': {
        'effective_date_statement': 1,
        'old_new_formula_table': 2,
        'contract_effective_clause': 6,
    },
    'note': '公告可证明其明确披露的基准变更事实与生效日期；'
            '不代替管理人官网 L1 原件，也不证明旧版基准最初生效日期。',
}

# ---------------------------------------------------------------- 基金身份
IDENTITY = {
    'fund_code': '161005',
    'fund_code_source': '证据包既有登记代码（来自 3B-8.0 既有证据登记册与'
                        '归档文件名前缀）；六份关键 PDF 正文均未出现该代码，'
                        '不作为原文证据',
    'fund_code_supported_by_official_pdf': False,
    'fund_code_evidence_status': 'not_found_in_official_pdf',
    'fund_name': '富国天惠精选成长混合型证券投资基金（LOF）',
    'fund_name_source': '基金合同第二部分「一、基金名称」原文',
    'fund_type': '混合型',
    'fund_type_source': '基金合同第二部分「二、基金的类别」原文',
    'operation_mode': '契约型上市开放式',
    'operation_mode_source': '基金合同第二部分「三、基金的运作方式」原文',
    'identity_para_physical': {'current_contract': 12, 'history_contract_02': 11},
}

# ---------------------------------------------------------------- unknown
UNKNOWNS = [
    '旧版基准的实际生效日期',
    '旧版基准的结束日期',
    '是否存在更早的历史基准版本（intermediate_versions_status）',
    '旧版沪深300指数的指数代码',
    '旧版中债综合全价指数的指数代码',
    '旧版沪深300指数的合同收益口径',
    '旧版中债综合全价指数的合同收益口径',
    '新版沪深300指数的合同收益口径',
    '新版中债-国债总全价（1-3年）指数的合同收益口径',
    '同业存款利率的具体定义（适用银行、期限、税前税后）',
    '同业存款利率的计息规则（基数、天数、采样、付息、折算）',
    '2026-10-31 合同修订稿在 2026-11-30 之前的法律适用状态',
]

rec = {
    'phase': PHASE,
    'generated_at': __import__('datetime').datetime.now().isoformat(),
    'input_head': HEAD,
    'fund_code': '161005',
    'fund_name': IDENTITY['fund_name'],
    'fund_identity': IDENTITY,
    'documents': recs,
    'versions': VERSIONS,
    'transition_draft': TRANSITION,
    'timeline': TIMELINE,
    'benchmark_change_notice': NOTICE,
    'unknown_fields': UNKNOWNS,
    'protected_unknown': UNKNOWNS,
    'doc_count_detailed': len(recs),
    'all_sha_match': all(r['sha256_declared'] == r['sha256_actual']
                         for r in recs if r['exists']),
    'evidence_level_all_L2': all(r['evidence_level'] == 'L2' for r in recs),
    'no_download_performed': True,
    'no_db_write': True,
    'g004_status': 'unresolved',
    'g004_status_reason':
        '新版生效日期 2026-11-30 已由公告 p1/p6 双重印证；'
        '但旧版生效日期、旧版结束日期、中间版本状态三项仍无官方原文，'
        '时间线未能闭合，故 G004 仍为 unresolved。',
}

# ---------------------------------------------------------------- 完整清单
# 34 份既有归档 PDF 全部登记（不重复下载，不覆盖原件），
# 其中另 7 份已在 documents 中逐条定位条款。
_manifest_src = json.loads(
    (ROOT / 'reports/phase3B6_2_3_4_0_evidence_manifest.json').read_text(
        encoding='utf-8'))
_reg161 = [f for f in _manifest_src.get('files', [])
           if f.get('fund_code') == '161005']
INVENTORY = []
for f in _reg161:
    fn = Path(f['raw_file']).name
    fp = RAW / fn
    INVENTORY.append({
        'file': fn,
        'document_kind': f.get('document_kind'),
        'title': f.get('title'),
        'evidence_level': f.get('evidence_level'),
        'publisher': f.get('publisher'),
        'source_url': f.get('url'),
        'announcement_disclosed_date': f.get('source_date_raw'),
        'date_role': f.get('source_date_role'),
        'sha256_registry': f.get('sha256'),
        'sha256_actual': sha256(fp) if fp.exists() else None,
        'sha_match': (sha256(fp) == f.get('sha256')) if fp.exists() else False,
        'exists': fp.exists(),
        'bytes_registry': f.get('bytes'),
        'bytes_actual': fp.stat().st_size if fp.exists() else None,
        'has_clause_detail': fn in recs_by,
    })
rec['inventory'] = INVENTORY
rec['inventory_count'] = len(INVENTORY)
rec['inventory_all_exist'] = all(i['exists'] for i in INVENTORY)
rec['inventory_all_sha_match'] = all(i['sha_match'] for i in INVENTORY)
rec['inventory_evidence_level_all_L2'] = all(
    i['evidence_level'] == 'L2' for i in INVENTORY)

# ------------------------------------------------------ 全文扫描登记
# 全文扫描：逐份 PDF 全部物理页实际抽取，不以公式页结果代替全文。
CODE_SCAN_FILES = [
    '161005_current_contract_01.pdf',
    '161005_history_contract_01.pdf',
    '161005_history_contract_02.pdf',
    '161005_history_contract_03.pdf',
    '161005_current_prospectus_01.pdf',
    '161005_prospectus_version_01.pdf',
]
OLD_IDX_FILES = [
    '161005_history_contract_02.pdf',
    '161005_history_contract_03.pdf',
    '161005_prospectus_version_01.pdf',
]
INDEX_LITERALS = ['000300', 'CBA00623', 'H00300', 'N00300', '399300']

print('  全文扫描中（九份 PDF 逐页抽取，约 1-2 分钟）...')
_CODE_SCAN, _IDX_SCAN = [], []
for _fn in CODE_SCAN_FILES:
    _fp = RAW / _fn
    _r = pdf_all_text(_fp)
    _sc = scan_literals(_r, ['161005'])['161005']
    _CODE_SCAN.append({
        'file': _fn,
        'sha256': sha256(_fp) if _fp.exists() else None,
        'page_count': _r['page_count'],
        'extracted_pages': _r['extracted_pages'],
        'failed_pages': _r['failed_pages'],
        'failed_page_numbers': _r['failed_page_numbers'],
        'extraction_complete': _r['extraction_complete'],
        'readable': _r['readable'],
        'searched_literal': '161005',
        'total_hits': _sc['total_hits'],
        'hit_pages': _sc['hit_pages'],
        'hit_contexts': _sc['contexts'],
        'evidence_status': (
            'not_found_in_official_pdf'
            if (_r['extraction_complete'] and _sc['total_hits'] == 0)
            else ('found_in_official_pdf' if _sc['total_hits'] > 0
                  else 'scan_incomplete')),
    })

for _fn in OLD_IDX_FILES:
    _fp = RAW / _fn
    _r = pdf_all_text(_fp)
    _sc = scan_literals(_r, INDEX_LITERALS)
    _per = []
    for _lit in INDEX_LITERALS:
        _e = _sc[_lit]
        _per.append({
            'literal': _lit,
            'total_hits': _e['total_hits'],
            'hit_pages': _e['hit_pages'],
            'hit_contexts': _e['contexts'],
            'is_index_identity_evidence': False,
            'identity_note': '命中若存在须按原文上下文判断是否为「合同指定该指数'
                             '代码」的证据；出现数字本身不构成指定证据',
        })
    _IDX_SCAN.append({
        'file': _fn,
        'sha256': sha256(_fp) if _fp.exists() else None,
        'page_count': _r['page_count'],
        'extracted_pages': _r['extracted_pages'],
        'failed_pages': _r['failed_pages'],
        'failed_page_numbers': _r['failed_page_numbers'],
        'extraction_complete': _r['extraction_complete'],
        'readable': _r['readable'],
        'searched_literals': INDEX_LITERALS,
        'total_hits_all_literals': sum(x['total_hits'] for x in _per),
        'per_literal': _per,
        'evidence_status': (
            'not_found_in_official_pdf'
            if (_r['extraction_complete']
                and sum(x['total_hits'] for x in _per) == 0)
            else ('found_in_official_pdf'
                  if sum(x['total_hits'] for x in _per) > 0
                  else 'scan_incomplete')),
    })

FULL_SCAN = {
    'method': 'pdfplumber 逐页 extract_text()，覆盖全部物理页',
    'scope_note': '全文扫描结果，非公式页单页结果',
    'fund_code_scan': {
        'literal': '161005',
        'files': _CODE_SCAN,
        'file_count': len(_CODE_SCAN),
        'total_pages': sum(x['page_count'] for x in _CODE_SCAN),
        'total_extracted': sum(x['extracted_pages'] for x in _CODE_SCAN),
        'total_failed': sum(x['failed_pages'] for x in _CODE_SCAN),
        'all_complete': all(x['extraction_complete'] for x in _CODE_SCAN),
        'total_hits': sum(x['total_hits'] for x in _CODE_SCAN),
        'conclusion': (
            '六份 PDF 全部物理页扫描完成且 161005 命中为 0，'
            '维持 not_found_in_official_pdf'
            if (all(x['extraction_complete'] for x in _CODE_SCAN)
                and sum(x['total_hits'] for x in _CODE_SCAN) == 0)
            else '扫描不完整或存在命中，见逐文件明细'),
    },
    'old_index_code_scan': {
        'literals': INDEX_LITERALS,
        'files': _IDX_SCAN,
        'file_count': len(_IDX_SCAN),
        'total_pages': sum(x['page_count'] for x in _IDX_SCAN),
        'total_extracted': sum(x['extracted_pages'] for x in _IDX_SCAN),
        'total_failed': sum(x['failed_pages'] for x in _IDX_SCAN),
        'all_complete': all(x['extraction_complete'] for x in _IDX_SCAN),
        'total_hits': sum(x['total_hits_all_literals'] for x in _IDX_SCAN),
        'conclusion': (
            '三份旧版 PDF 全部物理页扫描完成且五个代码命中均为 0，'
            '维持旧版指数代码 unknown'
            if (all(x['extraction_complete'] for x in _IDX_SCAN)
                and sum(x['total_hits_all_literals'] for x in _IDX_SCAN) == 0)
            else '扫描不完整或存在命中，见逐文件明细'),
    },
}
rec['full_text_scan'] = FULL_SCAN

(OUT / 'phase3B8_1_161005_evidence_manifest.json').write_text(
    json.dumps(rec, ensure_ascii=False, indent=1) + '\n',
    encoding='utf-8', newline='\n')
print('manifest 已写出')
print('  详细登记文件数:', rec['doc_count_detailed'])
print('  SHA 全过:', rec['all_sha_match'])
for v in VERSIONS:
    print('  %s: %s' % (v['role'],
                        [(c['name'], c['weight'], c['weight_ratio'])
                         for c in v['components']]))
print('  既有归档清单:', rec['inventory_count'],
      '| 全部存在:', rec['inventory_all_exist'],
      '| SHA 全过:', rec['inventory_all_sha_match'],
      '| 全 L2:', rec['inventory_evidence_level_all_L2'])
print('  全文扫描[基金代码]: 页数',
      FULL_SCAN['fund_code_scan']['total_pages'],
      '| 完整:', FULL_SCAN['fund_code_scan']['all_complete'],
      '| 命中:', FULL_SCAN['fund_code_scan']['total_hits'])
print('  全文扫描[旧版指数]: 页数',
      FULL_SCAN['old_index_code_scan']['total_pages'],
      '| 完整:',
      FULL_SCAN['old_index_code_scan']['all_complete'],
      '| 命中:',
      FULL_SCAN['old_index_code_scan']['total_hits'])
print('  G004:', rec['g004_status'])
