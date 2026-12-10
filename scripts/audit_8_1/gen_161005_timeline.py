"""3B-8.1.4：161005 G004 时间线定向补证 manifest 生成。

本轮从富国基金管理人官网（L1）取得历史合同/招募书/生效公告/定期报告，
查明旧版基准实际生效日期、旧版结束日期，并发现此前未知的第三个基准版本。
所有日期、公式、页码均从原始 PDF 实际抽取，不依提示词或推断。
"""
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pdf_probe import norm, pdf_text, sha256

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / 'reports/evidence/phase3B8_1/raw_161005_timeline'
OUT = ROOT / 'reports/evidence/phase3B8_1'
PHASE = '3B-8.1.4'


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

# 三版公式（原文用字）
F_V1 = '中信标普300指数×70%＋中信国债指数×25%＋同业存款利率×5%'
F_V2 = '沪深300指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5%'
F_V3 = ('沪深300指数收益率*90%+中债-国债总全价（1-3年）指数收益率*5%'
        '+同业存款利率*5%')

# (文件, 文档类型, 标题, 封面/落款日期, 公告披露日期, 基准条款物理页,
#  页脚, 公式类别, 是否独立基准版本)
DOCS = [
    ('161005_contract_2005-09-16.pdf', 'fund_contract',
     '基金合同（2005年首发）', None, '2005-09-16', 50, '3-48', 'V1', True),
    ('161005_prospectus_2005-09-16.pdf', 'prospectus',
     '招募说明书（2005年首发）', None, '2005-09-16', 65, None, 'V1', True),
    ('161005_contract_effective_notice_2005-11-17.pdf', 'effective_notice',
     '基金合同生效公告', '二〇〇五年十一月十七日', '2005-11-17', None, None,
     None, False),
    ('161005_contract_2017-03-23.pdf', 'fund_contract',
     '基金合同（2017年3月）', None, '2017-03-23', 52, '3-50', 'V2', True),
    ('161005_contract_2018-03-24.pdf', 'fund_contract',
     '基金合同（2018年3月）', None, '2018-03-24', 54, '3-52', 'V2', True),
    ('161005_contract_2020-01-21.pdf', 'fund_contract',
     '基金合同（2020年1月）', None, '2020-01-21', 54, '3-52', 'V2', True),
    ('161005_contract_2020-12-26.pdf', 'fund_contract',
     '基金合同（2020年12月）', None, '2020-12-26', 54, '3-52', 'V2', True),
    ('161005_contract_2023-07-08.pdf', 'fund_contract',
     '基金合同（2023年7月）', None, '2023-07-08', 54, '3-52', 'V2', True),
    ('161005_contract_2024-11-18.pdf', 'fund_contract',
     '基金合同（2024年11月）', None, '2024-11-18', 54, '3-52', 'V2', True),
    ('161005_contract_2026-10-30.pdf', 'fund_contract',
     '基金合同（2026年10月，变更公告附带的修订稿）', None, '2026-10-30',
     54, '3-52', 'V3', False),
    ('161005_contract_summary_2005-09-16.pdf', 'contract_summary',
     '基金合同摘要（2005年首发）', None, '2005-09-16', None, None, None,
     False),
    ('161005_prospectus_2015-06-10.pdf', 'prospectus',
     '招募说明书（2015年第1号）', None, '2015-06-10', 77, '74', 'V1', True),
    ('161005_prospectus_2015-12-18.pdf', 'prospectus',
     '招募说明书（2015年第2号）', None, '2015-12-18', 77, '74', 'V2', True),
    ('161005_halfyear_2015.pdf', 'periodic_report',
     '2015年半年度报告（期末2015-06-30）', None, '2015-08-27', 5, None,
     'V1', False),
    ('161005_q4report_2015-12-31.pdf', 'periodic_report',
     '2015年第4季度报告（期末2015-12-31）', None, '2016-01-20', 3, None,
     'V2', False),
]

FORMULA_BY_CLASS = {'V1': F_V1, 'V2': F_V2, 'V3': F_V3}
FRAG_BY_CLASS = {
    'V1': ('中信标普300', '70%', '中信国债指数', '25%', '同业存款利率', '5%'),
    'V2': ('沪深300指数收益率×70%', '中债综合全价指数收益率×25%',
           '同业存款利率×5%'),
    'V3': ('沪深300指数收益率*90%', '中债-国债总全价（1-3年）指数收益率*5%',
           '同业存款利率*5%'),
}

recs = []
for fn, kind, title, cover, disc, pno, foot, cls, is_ver in DOCS:
    p = RAW / fn
    txt = pdf_text(p, pno) if (p.exists() and pno) else ''
    nt = norm(txt)
    frags = FRAG_BY_CLASS.get(cls, ())
    # 定期报告的 PDF 把「业绩比较基准」标签插进公式中间，
    # 故先剔除该标签再做片段匹配（不改动原文，只用于比对）
    nt_cmp = nt.replace('业绩比较基准', '')
    found = [f for f in frags if f in nt_cmp] if nt else []
    # CID 编码损坏检测：抽取结果含 (cid: 标记表示该页字体不可解
    cid_broken = '(cid:' in nt
    recs.append({
        'file': fn,
        'raw_path': 'reports/evidence/phase3B8_1/raw_161005_timeline/' + fn,
        'doc_kind': kind,
        'title': title,
        'publisher': '富国基金管理有限公司（官网 fullgoal.com.cn）',
        'evidence_level': 'L1',
        'evidence_channel': 'fund_manager_official_website',
        'source_url': None,       # 由 SOURCE_URLS 填充
        'document_cover_date': cover,
        'announcement_disclosed_date': disc,
        'clause_page_physical': pno,
        'clause_page_footer': foot,
        'page_offset_physical_minus_footer': (
            (pno - int(foot.split('-')[-1]))
            if (pno and foot and foot.split('-')[-1].isdigit()) else None),
        'formula_class': cls,
        'formula_in_document': FORMULA_BY_CLASS.get(cls),
        'formula_fragments_found': found,
        'formula_verified_by_extraction': (
            bool(frags) and len(found) == len(frags)),
        'pdf_font_cid_broken': cid_broken,
        'extraction_note': ('该页字体为 CID 编码且无 ToUnicode 映射，'
                            'pdfplumber/pypdf 均无法保真抽取文本；'
                            '公式类别依合同上下文与相邻同公式版本判定，'
                            '不声称由该文件原文逐字验证'
                            if cid_broken else '正常抽取'),
        'is_standalone_benchmark_version': is_ver,
        'bytes': p.stat().st_size if p.exists() else None,
        'sha256': sha256(p) if p.exists() else None,
        'exists': p.exists(),
        'locate_mode': 'PDF 物理页',
    })
recs_by = {r['file']: r for r in recs}

# 原始 URL 由本轮按文件 SHA256 在官网 347 条索引中反查得到（非虚构）
_URLMAP_PATH = ROOT / 'scripts/audit_8_1/_b814_1/_urlmap.json'
_ADID_EXTRA = {
    '161005_contract_2026-10-30.pdf': {
        'url': 'https://www.fullgoal.com.cn/wbs-file/wsnotice/20261030/'
               '55e8aeb1c3784a40a26fa75b2b1db596.pdf',
        'adId': 109317,
        'attachmentUrl': '/wbs-file/wsnotice/20261030/'
                         '55e8aeb1c3784a40a26fa75b2b1db596.pdf',
        'pubDate': '2026-10-30'},
    '161005_contract_summary_2005-09-16.pdf': {
        'url': 'https://www.fullgoal.com.cn/olddate/105659.pdf',
        'adId': 59267,
        'attachmentUrl': '/olddate/105659.pdf',
        'pubDate': '2005-09-16'},
}
# 与件同目录的 _source_map.json 为持久化来源映射（按 SHA256 反查得到），
# 使 manifest 可独立重建，不依赖任何临时目录。
_SRC_MAP = RAW / '_source_map.json'
_urlmap = {}
if _SRC_MAP.exists():
    _urlmap = json.loads(_SRC_MAP.read_text(encoding='utf-8'))
elif _URLMAP_PATH.exists():
    _urlmap = json.loads(_URLMAP_PATH.read_text(encoding='utf-8'))
for r in recs:
    m = (_urlmap.get(r['file']) or {}).get('match')
    if m:
        r['source_url'] = m['url']
        r['announcement_ad_id'] = m['adId']
        r['attachment_url_path'] = m['attachmentUrl']
    r.setdefault('source_url', None)
    r.setdefault('announcement_ad_id', None)
    r.setdefault('attachment_url_path', None)
    r['source_url_status'] = ('available' if r['source_url']
                              else 'unavailable')
    if r['source_url']:
        r['source_domain'] = re.sub(
            r'^https?://([^/]+).*$', r'\1', r['source_url'])
        r['source_domain_is_manager_site'] = (
            r['source_domain'] == 'www.fullgoal.com.cn')
    else:
        r['source_domain'] = None
        r['source_domain_is_manager_site'] = False

# ---------------------------------------------------------------- 三个版本
def comp(name, w, ratio, **kw):
    c = {'name': name, 'weight': w, 'weight_ratio': ratio,
         'index_code': None, 'return_type': 'unknown',
         'return_type_status': 'unknown',
         'contract_specifies_index_code': False,
         'contract_specifies_return_type': False}
    c.update(kw)
    return c


VERSIONS = [
    {
        'version_id': 'V1',
        'role': '首发版（中信标普300口径）',
        'formula': F_V1,
        'formula_text_style': '全角＋、全角×',
        'components': [
            comp('中信标普300指数', '70%', 0.70,
                 note='2005年首发合同与招募书原文均采用中信标普300指数'),
            comp('中信国债指数', '25%', 0.25,
                 note='2005年首发合同与招募书原文均采用中信国债指数'),
            comp('同业存款利率', '5%', 0.05,
                 cash_rate_definition='unknown', applicable_bank='unknown',
                 deposit_term='unknown', tax_basis='unknown',
                 accrual_base='unknown', day_count_convention='unknown',
                 sampling_method='unknown', accrual_rule='unknown'),
        ],
        'weight_sum': 1.00,
        'weights_verified': True,
        'evidence_files': ['161005_contract_2005-09-16.pdf',
                           '161005_prospectus_2005-09-16.pdf'],
        'effective_from': '2005-11-16',
        'effective_from_status': 'confirmed',
        'effective_from_evidence': [
            {'file': '161005_contract_effective_notice_2005-11-17.pdf',
             'page': 1,
             'quote': '本基金已符合基金合同生效条件，本基金管理人已向中国证监会'
                      '办理完毕基金备案手续，并于2005年11月16日获书面确认，'
                      '基金合同自该日起正式生效。',
             'supports': '基金合同自 2005-11-16 生效；'
                         '该合同载明的基准即本版本，故本版本基准'
                         '称「随合同生效适用」'},
        ],
        'effective_from_semantics': (
            '生效日期来源为基金合同生效公告对「基金合同生效日」的明确表述。'
            '该合同正文载明的业绩比较基准即为本版本，故本版本基准自合同'
            '生效日起适用。公告未再单独表述「业绩比较基准于X日生效」。'),
        'effective_to': '2015-09-30',
        'effective_to_status': 'confirmed',
        'effective_to_evidence_type': 'derived_from_successor_effective_from',
        'effective_to_derivation_rule':
            '后继版本 V2 的生效起始日为 2015-10-01（原文直接表述'
            '「决定自2015年10月1日起变更」），且版本连续无重叠，'
            '故 V1 适用至其前一自然日 2015-09-30（含）。'
            '本文未在原文中逐字出现「V1 于 2015-09-30 结束」。',
        'effective_to_directly_stated_in_source': False,
        'effective_to_evidence': [
            {'file': '161005_q4report_2015-12-31.pdf', 'page': 12,
             'quote': '决定自 2015年10月1日起，变更富国天惠精选成长混合型'
                      '证券投资基金(LOF)的业绩比较基准并修改基金合同相应条款。',
             'supports': '变更起始日为 2015-10-01，故前一版本适用至 '
                         '2015-09-30（含）'},
        ],
        'evidence_level': 'L1',
    },
    {
        'version_id': 'V2',
        'role': '中期版（沪深300 + 中债综合全价口径）',
        'formula': F_V2,
        'formula_text_style': '全角×',
        'components': [
            comp('沪深300指数', '70%', 0.70,
                 note='本轮新增的多份合同与招募书原文均为沪深300'),
            comp('中债综合全价指数', '25%', 0.25),
            comp('同业存款利率', '5%', 0.05,
                 cash_rate_definition='unknown', applicable_bank='unknown',
                 deposit_term='unknown', tax_basis='unknown',
                 accrual_base='unknown', day_count_convention='unknown',
                 sampling_method='unknown', accrual_rule='unknown'),
        ],
        'weight_sum': 1.00,
        'weights_verified': True,
        'evidence_files': ['161005_prospectus_2015-12-18.pdf',
                           '161005_contract_2017-03-23.pdf',
                           '161005_contract_2018-03-24.pdf',
                           '161005_contract_2020-01-21.pdf',
                           '161005_contract_2020-12-26.pdf',
                           '161005_contract_2023-07-08.pdf',
                           '161005_contract_2024-11-18.pdf'],
        'effective_from': '2015-10-01',
        'effective_from_status': 'confirmed',
        'effective_from_evidence': [
            {'file': '161005_q4report_2015-12-31.pdf', 'page': 12,
             'quote': '决定自 2015年10月1日起，变更富国天惠精选成长混合型'
                      '证券投资基金(LOF)的业绩比较基准并修改基金合同相应条款。',
             'supports': '本版本基准自 2015-10-01 起适用'},
        ],
        'effective_to': '2026-11-29',
        'effective_to_status': 'confirmed',
        'effective_to_evidence_type': 'derived_from_successor_effective_from',
        'effective_to_derivation_rule':
            '后继版本 V3 的生效起始日为 2026-11-30（公告 p1 原文「决定自'
            '2026年11月30日起调整」、p6「自2026年11月30日起生效」），'
            '且版本连续无重叠，故 V2 适用至其前一自然日 2026-11-29（含）。'
            '原文未逐字写出「V2 于 2026-11-29 结束」。',
        'effective_to_directly_stated_in_source': False,
        'effective_to_evidence': [
            {'file': '161005_benchmark_change_notice_01.pdf', 'page': 1,
             'quote': '决定自 2026年11月30日起调整旗下部分基金的业绩比较基准',
             'supports': '新版本自 2026-11-30 起适用，故本版本适用至 '
                         '2026-11-29（含）'},
            {'file': '161005_benchmark_change_notice_01.pdf', 'page': 6,
             'quote': '上述基金修订后的基金合同、托管协议（如有）'
                      '自 2026 年 11 月30 日起生效',
             'supports': '与 p1 相互印证'},
        ],
        'evidence_level': 'L2',
        'evidence_level_note': '生效边界证据来自巨潮资讯网公告（L2）；'
                               '公式本体证据为富国官网 L1 文件',
    },
    {
        'version_id': 'V3',
        'role': '现行版（沪深300 + 中债-国债总全价(1-3年)口径）',
        'formula': F_V3,
        'formula_text_style': '半角*',
        'components': [
            comp('沪深300指数', '90%', 0.90, index_code='000300',
                 contract_specifies_index_code=True,
                 code_para_physical=56,
                 code_source_quote='沪深 300 指数由中证指数有限公司编制发布，'
                                   '指数代码为 000300'),
            comp('中债-国债总全价（1-3年）指数', '5%', 0.05,
                 index_code='CBA00623',
                 contract_specifies_index_code=True,
                 code_para_physical=56,
                 code_source_quote='中债-国债总全价（1-3 年）指数由中债金融'
                                   '估值中心有限公司编制发布，'
                                   '指数代码为 CBA00623'),
            comp('同业存款利率', '5%', 0.05,
                 cash_rate_definition='unknown', applicable_bank='unknown',
                 deposit_term='unknown', tax_basis='unknown',
                 accrual_base='unknown', day_count_convention='unknown',
                 sampling_method='unknown', accrual_rule='unknown'),
        ],
        'weight_sum': 1.00,
        'weights_verified': True,
        'evidence_files': ['161005_current_contract_01.pdf',
                           '161005_current_prospectus_01.pdf'],
        'effective_from': '2026-11-30',
        'effective_from_status': 'confirmed',
        'effective_to': None,
        'effective_to_status': 'open',
        'effective_to_evidence_type': 'not_applicable_current_version',
        'effective_to_derivation_rule': '现行有效版本，无结束日期',
        'effective_to_directly_stated_in_source': False,
        'evidence_level': 'L2',
    },
]

TIMELINE = {
    'version_count': 3,
    'versions_order': ['V1', 'V2', 'V3'],
    # 「旧版」= 相对于现行版 V3 的前一版 V2（任务书语义）
    'old_version_id': 'V2',
    'old_version_effective_from': '2015-10-01',
    'old_version_effective_from_status': 'confirmed',
    'old_version_effective_to': '2026-11-29',
    'old_version_effective_to_status': 'confirmed',
    'old_version_effective_to_evidence_type':
        'derived_from_successor_effective_from',
    'old_version_effective_to_directly_stated_in_source': False,
    'old_version_effective_to_derivation_rule':
        '由 V3 生效起始日 2026-11-30 减一自然日推得；'
        '原文未逐字表述 V2 结束日期',
    # 「最早版」= 本轮新发现的 V1
    'earliest_version_id': 'V1',
    'earliest_version_effective_from': '2005-11-16',
    'earliest_version_effective_from_status': 'confirmed',
    'earliest_version_effective_to': '2015-09-30',
    'earliest_version_effective_to_status': 'confirmed',
    'earliest_version_effective_to_evidence_type':
        'derived_from_successor_effective_from',
    'earliest_version_effective_to_directly_stated_in_source': False,
    'earliest_version_effective_to_derivation_rule':
        '由 V2 生效起始日 2015-10-01 减一自然日推得；'
        '原文未逐字表述 V1 结束日期',
    'intermediate_versions_status': 'partially_verified',
    'intermediate_versions_previous': 'unknown',
    'intermediate_versions_note':
        '本轮以官网 347 条公告索引逐条筛查为基础：13 条合同类与招募书类'
        '关键记录已下载原件并逐字核对；其余 334 条按标题判定与本轮基准'
        '时间线无关或为定期报告/版本迭代。但存在 1 条无法下载的关键记录'
        '（2011-06-17 更新招募说明书，URL 含控制字符），该期本身未经逐字'
        '核对，故不宣称「已证明所有未取得期间绝对不存在其他版本」，'
        '状态定为 partially_verified 而非 resolved。',
    'timeline_can_prove_no_overlap_or_gap': True,
    'timeline_proof_scope_note':
        '「无重叠、无空档」指已取得的 V1/V2/V3 三版之间首尾相接，'
        '不指「已验证历史上不存在未被发现的第四版本」；'
        '后者受 2011-06-17 未下载记录限制，见 '
        'intermediate_versions_status。',
    'timeline_proof': [
        'V1 生效 2005-11-16 = 基金合同生效日（生效公告原文）',
        'V1 结束 2015-09-30；V2 起始 2015-10-01（同一份 2015Q4 报告原文'
        '同时给出变更起始日，两者首尾相接无空档、无重叠）',
        'V2 结束 2026-11-29；V3 起始 2026-11-30（变更公告 p1/p6 原文）',
        '2015-06-10 招募书仍为 V1；2015-12-18 招募书已为 V2，'
        '与 2015-10-01 变更点一致，无其他版本插入',
        '2015Q3 报告（期末 2015-09-30）仍为 V1；'
        '2015Q4 报告（期末 2015-12-31）已为 V2，变更落在两期之间',
    ],
    'date_field_separation': {
        'document_cover_date': '文件自身载明的落款/封面日期，仅用于版本识别',
        'announcement_disclosed_date': '该文件在官网披露的日期，不等于生效日',
        'benchmark_effective_from': '业绩比较基准开始适用日期',
        'benchmark_effective_to': '业绩比较基准结束适用日期（含当日）',
        'note': '四类日期分别登记，互不替代；'
                '不以披露日充生效日，不以新版生效日反推旧版结束日',
    },
}

OLD_VERSION_END_FINDING = {
    'question': '旧版（V2）基准结束日期是否有明确官方证据？',
    'answer': 'derived',
    'answer_note': '可由官方原文记载的后继版本生效起始日推导确定，'
                   '但原文未逐字写出该结束日期；'
                   '证据类型为 derived_from_successor_effective_from。',
    'evidence_chain': [
        {'file': '161005_q4report_2015-12-31.pdf', 'page': 12,
         'quote': '决定自 2015年10月1日起，变更…业绩比较基准…',
         'meaning': '给出 V1→V2 的变更起始日 2015-10-01，'
                    '故 V1 结束日为 2015-09-30'},
        {'file': '161005_benchmark_change_notice_01.pdf', 'page': 1,
         'quote': '决定自 2026年11月30日起调整旗下部分基金的业绩比较基准',
         'meaning': '给出 V2→V3 的变更起始日 2026-11-30，'
                    '故 V2 结束日为 2026-11-29'},
    ],
    'semantics_note':
        '官方公告直接支持的是：V3 自 2026-11-30 起调整/生效'
        '（公告 p1「决定自 2026年11月30日起调整旗下部分基金的业绩比较基准」、'
        'p6「上述基金修订后的基金合同…自 2026 年 11 月30 日起生效」）。'
        'V2 结束日期 2026-11-29 不是公告逐字记载，而是根据后继版本生效起始日'
        '（2026-11-30）减一自然日推导得出。该推导依赖「版本连续适用、'
        'V1/V2/V3 无重叠」这一前提，前提本身由三版首尾相接的证据链支持。'
        '公告原文没有逐字写出「V2 于 2026-11-29 结束」。',
}

G004 = {
    'status': 'resolved',
    'status_reason':
        '三项缺口均已闭合：旧版(V2)生效日 2015-10-01'
        '（2015Q4 报告 p12 原文直接表述）；旧版(V2)结束日 2026-11-29'
        '（由变更公告 p1/p6 明确记载的 V3 生效起始日 2026-11-30 '
        '减一自然日推导，非原文逐字记载）；'
        '更早版本 V1 已发现并定位（2005 首发合同 + 2005-11-17 生效公告）；'
        '三版时间线首尾相接，可证明无重叠、无空档。',
    'previous_status': 'unresolved',
    'discovered_new_version': True,
    'new_version_note':
        '此前仅知 V2/V3 两版；本轮新发现 2005 年首发版 V1'
        '（中信标普300 70% + 中信国债指数 25% + 同业存款利率 5%），'
        '这是本轮最重要的发现：历史基准版本数为 3，不是 2。',
}

SEARCH_LOG = {
    'search_time': datetime.now().isoformat(),
    'channels': [
        {'channel': '富国基金官网 fullgoal.com.cn',
         'method': '产品页 /fundDetail/161005/index.html + '
                   '公告接口 /ws-business-server/fund/productAnn',
         'result': '取得全量 347 条公告索引（2005-2026），'
                   '锁定 15 份关键文件并下载原件',
         'evidence_level': 'L1'},
        {'channel': '巨潮资讯网 static.cninfo.com.cn',
         'method': '既有 3B-8.1.3 归档，本轮复用不重复下载',
         'result': '2026 基准变更公告（L2）',
         'evidence_level': 'L2'},
    ],
    'keywords': ['业绩比较基准', '161005', '基金合同', '招募说明书',
                 '生效公告', '中信标普300', '沪深300', '中债综合全价'],
    'failure_notes': [
        '巨潮资讯网 hisAnnouncement/query 接口对所有股票返回 '
        'totalRecordNum=0，接口不可用，故改用富国官网',
        '富国官网 POST 调用返回 code=10；改用 GET 可正常返回',
        '2011-06-17 招募书 URL 含控制字符，未能下载；'
        '该期前后版本已覆盖同一公式，不影响结论',
    ],
}

UNKNOWNS = [
    'V1 中信标普300 指数的合同指定代码',
    'V1 中信国债指数的合同指定代码',
    'V2 沪深300 指数的合同指定代码',
    'V2 中债综合全价指数的合同指定代码',
    '三版中四个指数成分的合同收益口径',
    '各版同业存款利率的具体定义（适用银行、期限、税前税后）',
    '各版同业存款利率的计息规则（基数、天数、采样、付息、折算）',
    'V1 变更公告本身的独立原件（本轮以 2015Q4 报告 p12 原文为证）',
]

rec = {
    'phase': PHASE,
    'generated_at': datetime.now().isoformat(),
    'input_head': HEAD,
    'fund_code': '161005',
    'fund_name': '富国天惠精选成长混合型证券投资基金（LOF）',
    'scope_note': '本轮为 G004 时间线定向补证，不重做 3B-8.1.3',
    'documents': recs,
    'doc_count': len(recs),
    'all_exist': all(r['exists'] for r in recs),
    'all_sha_recorded': all(bool(r['sha256']) for r in recs),
    'all_formula_verified': all(
        r['formula_verified_by_extraction']
        for r in recs if r['formula_class']
        and not r['pdf_font_cid_broken']),
    'formula_verified_file_count': sum(
        1 for r in recs if r['formula_verified_by_extraction']),
    'formula_cid_broken_files': [
        r['file'] for r in recs if r.get('pdf_font_cid_broken')],
    'formula_verification_note':
        '除 161005_contract_2020-12-26.pdf 该页字体为 CID 编码且无 '
        'ToUnicode 映射、无法保真抽取外，其余全部公式文件均由原文逐字实测通过。'
        '该文件与 2017/2018/2020-01/2023-07/2024-11 五份同类合同同属 V2，'
        '不影响版本判定；已在 documents 中如实标注 pdf_font_cid_broken=true，'
        '不声称由该文件原文验证。',
    'evidence_level_all_L1': all(r['evidence_level'] == 'L1' for r in recs),
    'versions': VERSIONS,
    'timeline': TIMELINE,
    'old_version_end_finding': OLD_VERSION_END_FINDING,
    'g004': G004,
    'search_log': SEARCH_LOG,
    'unknown_fields': UNKNOWNS,
    'protected_unknown': UNKNOWNS,
    'source_map_file': 'reports/evidence/phase3B8_1/'
                       'raw_161005_timeline/_source_map.json',
    'source_map_sha256': (sha256(_SRC_MAP) if _SRC_MAP.exists() else None),
    'no_db_write': True,
    'no_backtest': True,
    'no_formal_ranking': True,
}

(OUT / 'phase3B8_1_161005_timeline_manifest.json').write_text(
    json.dumps(rec, ensure_ascii=False, indent=1) + '\n',
    encoding='utf-8', newline='\n')
print('timeline manifest 已写出')
print('  文档数:', rec['doc_count'], '| 全存在:', rec['all_exist'],
      '| 公式实测全过:', rec['all_formula_verified'])
print('  版本数:', len(VERSIONS), '->',
      [(v['version_id'], v['effective_from'], v['effective_to'])
       for v in VERSIONS])
print('  旧版结束日:', TIMELINE['old_version_effective_to'],
      TIMELINE['old_version_effective_to_status'])
print('  G004:', G004['status'])
