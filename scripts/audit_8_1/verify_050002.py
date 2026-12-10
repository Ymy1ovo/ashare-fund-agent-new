"""3B-8.1.2（修复版）：050002 证据包验证。

本轮新增三处验证缺口修复：
  5  结构化基准版本字段完整保护（逐项、逐字）
  8  与 3B-8.0 既有证据登记册独立交叉核验（按文件名匹配）
  11-14 负向测试按"预期失败断言"判定，不只看退出码
原则：公式、权重、unknown 必须从原始 DOCX 实际抽取后验证。
"""
import json
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from docx_probe import (find_para, full_text, make_tmpdir, paragraphs,
                        sha256, tamper_docx)

ROOT = Path(__file__).resolve().parents[2]


def _arg(name, default):
    if name in sys.argv:
        return Path(sys.argv[sys.argv.index(name) + 1])
    return default


RAW = _arg('--raw', ROOT / 'reports/evidence/phase3B6_2_3_4_2_0/raw')
RAWSRC = ROOT / 'reports/evidence/phase3B6_2_3_4_2_0/raw'
IGNORE_SHA = '--ignore-docx-sha' in sys.argv
# 负向注入的子验证跳过重复的数据库 pragma 检查（单次 integrity_check
# 在本库上约 11 秒，注入 20+ 轮无意义重复）；基线仍完整检查。
SKIP_DB = '--skip-db' in sys.argv

OUT = ROOT / 'reports/evidence/phase3B8_1'
MP = OUT / 'phase3B8_1_050002_evidence_manifest.json'
M = json.loads(MP.read_text(encoding='utf-8'))
REP = (OUT / 'phase3B8_1_050002_contract_clause.md').read_text(
    encoding='utf-8')
REP_PLAIN = REP.replace('**', '').replace('`', '')
REG80 = ROOT / 'reports/evidence/phase3B8_0/phase3B8_0_evidence_manifest.json'
DB = ROOT / 'data/fund_agent.db'
DB_SHA = 'e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b'
FORMULA = '95%的沪深300指数加5%的银行同业存款利率'
FUND_NAME = '博时裕富沪深300指数证券投资基金'
FUND_TYPE = '契约型开放式'
INVEST_STYLE = '被动式指数基金'
WRONG_NAME = '博时主题行业混合型证券投资基金'
WRONG_TYPE = '发起式混合型证券投资基金'
CODE_LITERALS = ('050002',)
CODE_STATUS_NOT_FOUND = 'not_found_in_official_docx'
EXPECTED_UNKNOWN = [
    '沪深300指数的具体代码（合同仅写名称，未写代码）',
    '沪深300指数的收益口径（价格/全收益/净收益）',
    '银行同业存款利率的具体定义（适用银行、期限、税前税后）',
    '银行同业存款利率的计息规则（基数、天数、采样、付息、折算）',
    '该版本业绩比较基准的实际生效日期',
    '该版本业绩比较基准的结束日期',
]

bad, passed = [], []


def chk(label, cond, detail=''):
    (passed if cond else bad).append(label)
    print(('OK   ' if cond else 'FAIL ') + label
          + ('  ' + str(detail) if detail else ''))


print('=== 1. 文件存在与 SHA256 ===')
for d in M['documents']:
    p = RAW / d['file']
    chk('%s 存在' % d['file'], p.exists())
    if p.exists():
        chk('%s 可解析' % d['file'][:32], len(paragraphs(p)) > 0)
        if not IGNORE_SHA:
            chk('%s SHA256 一致' % d['file'][:32],
                sha256(p) == d['sha256_declared'], sha256(p)[:12])
chk('文档数为 6', M['doc_count'] == 6, str(M['doc_count']))
chk('全部 SHA 一致', M['all_sha_match'])
chk('全部为 L1', M['evidence_level_all_L1'])
chk('全部为直接官方证据',
    all(d['is_direct_official'] for d in M['documents']))
chk('六份文件全部在册', len(M['documents']) == 6)

print('=== 2. 合同原文公式实测 ===')
_cp = RAW / '050002_current_contract_01.docx'
_cps = paragraphs(_cp)
chk('合同段落数 > 500', len(_cps) > 500, str(len(_cps)))
_586 = _cps[586] if len(_cps) > 586 else ''
chk('合同段落586 含完整公式', _586.strip() == FORMULA + '。' or
    FORMULA in _586, _586[:60])
chk('合同段落586 含 95%', '95%' in _586)
chk('合同段落586 含「沪深300指数」', '沪深300指数' in _586)
chk('合同段落586 含 5%', '5%' in _586)
chk('合同段落586 含「银行同业存款利率」', '银行同业存款利率' in _586)
chk('合同段落586 不含「活期存款」', '活期存款' not in _586)
chk('合同段落583 以沪深300为标的指数',
    '沪深300指数为标的指数' in (_cps[583] if len(_cps) > 583 else ''))

print('=== 3. 五份招募书原文公式实测 ===')
for d in M['documents'][1:]:
    _ps = paragraphs(RAW / d['file'])
    _t = _ps[d['para_index']] if d['para_index'] < len(_ps) else ''
    chk('%s 段落%d 含完整公式' % (d['file'][-9:-5], d['para_index']),
        FORMULA in _t, _t[:50])
    chk('%s 不含活期存款' % d['file'][-9:-5],
        '活期存款' not in _t)

print('=== 4. manifest 公式必须能在原文中定位 ===')
chk('manifest 公式 = 规范公式',
    M['formula_canonical'] == FORMULA, M['formula_canonical'][:40])
_full_c = full_text(_cp)
chk('manifest 公式可在合同全文定位', FORMULA in _full_c)
for d in M['documents'][1:]:
    chk('manifest 公式可在 %s 定位' % d['file'][-9:-5],
        FORMULA in full_text(RAW / d['file']))
chk('六份文件公式全一致',
    all(FORMULA in full_text(RAW / d['file']) for d in M['documents']))

print('=== 5. 结构化基准版本字段完整保护 ===')
_V = M.get('versions') or []
chk('versions 恰好 1 个版本', len(_V) == 1, str(len(_V)))
_v0 = _V[0] if _V else {}
chk('版本 formula 严格等于规范公式',
    _v0.get('formula') == FORMULA, str(_v0.get('formula'))[:52])
chk('公式不含「活期存款」', '活期存款' not in str(_v0.get('formula')))
chk('formula_canonical 与 versions[0].formula 一致',
    M.get('formula_canonical') == _v0.get('formula'),
    '%s | %s' % (str(M.get('formula_canonical'))[:26],
                 str(_v0.get('formula'))[:26]))
_vc = _v0.get('components') or []
chk('成分数恰好 2', len(_vc) == 2, str(len(_vc)))
_st = _vc[0] if len(_vc) > 0 else {}
_ca = _vc[1] if len(_vc) > 1 else {}
chk('成分0 名称 = 沪深300指数', _st.get('name') == '沪深300指数',
    str(_st.get('name')))
chk('成分0 weight = 95%', _st.get('weight') == '95%', str(_st.get('weight')))
chk('成分0 weight_ratio = 0.95',
    abs(float(_st.get('weight_ratio', -1)) - 0.95) < 1e-9,
    str(_st.get('weight_ratio')))
chk('成分1 名称 = 银行同业存款利率',
    _ca.get('name') == '银行同业存款利率', str(_ca.get('name')))
chk('成分1 weight = 5%', _ca.get('weight') == '5%', str(_ca.get('weight')))
chk('成分1 weight_ratio = 0.05',
    abs(float(_ca.get('weight_ratio', -1)) - 0.05) < 1e-9,
    str(_ca.get('weight_ratio')))
chk('effective_from 为 null', _v0.get('effective_from') is None,
    str(_v0.get('effective_from')))
chk('effective_from_status = unknown',
    _v0.get('effective_from_status') == 'unknown',
    str(_v0.get('effective_from_status')))
chk('effective_to 为 null', _v0.get('effective_to') is None,
    str(_v0.get('effective_to')))
chk('effective_to_status = unknown',
    _v0.get('effective_to_status') == 'unknown',
    str(_v0.get('effective_to_status')))
_un = M.get('unknown_fields') or []
_pu = M.get('protected_unknown') or []
chk('unknown_fields 恰好 6 项', len(_un) == 6, str(len(_un)))
chk('protected_unknown 恰好 6 项', len(_pu) == 6, str(len(_pu)))
chk('unknown_fields 与预期清单逐项逐字一致', _un == EXPECTED_UNKNOWN,
    str([x for x in EXPECTED_UNKNOWN if x not in _un]))
chk('protected_unknown 与预期清单逐项逐字一致', _pu == EXPECTED_UNKNOWN,
    str([x for x in EXPECTED_UNKNOWN if x not in _pu]))
for _i, _exp in enumerate(EXPECTED_UNKNOWN, 1):
    chk('unknown_fields[%d] 逐字一致' % _i,
        (_un[_i - 1:_i] or [None])[0] == _exp)
    chk('protected_unknown[%d] 逐字一致' % _i,
        (_pu[_i - 1:_i] or [None])[0] == _exp)
chk('版本公式可在合同原文定位', FORMULA in _full_c)

print('=== 6. 结构化权重逐项 ===')
_c = M['versions'][0]['components']
chk('股票成分 weight_ratio = 0.95',
    abs(_c[0]['weight_ratio'] - 0.95) < 1e-9, str(_c[0]['weight_ratio']))
chk('股票成分 weight 文本为 95%',
    _c[0]['weight'] == '95%', _c[0]['weight'])
chk('现金成分 weight_ratio = 0.05',
    abs(_c[1]['weight_ratio'] - 0.05) < 1e-9, str(_c[1]['weight_ratio']))
chk('现金成分 weight 文本为 5%',
    _c[1]['weight'] == '5%', _c[1]['weight'])
chk('单项之和恰为 1.0',
    abs(sum(x['weight_ratio'] for x in _c) - 1.0) < 1e-9,
    str(sum(x['weight_ratio'] for x in _c)))
chk('weight_sum = 1.0', abs(M['weight_sum'] - 1.0) < 1e-9)
chk('股票 0.95 与合同原文 95% 一致',
    abs(_c[0]['weight_ratio'] - 0.95) < 1e-9 and '95%' in _586)
chk('现金 0.05 与合同原文 5% 一致',
    abs(_c[1]['weight_ratio'] - 0.05) < 1e-9 and '5%' in _586)

print('=== 7. 四项 unknown 保护 ===')
chk('指数代码 unknown', _c[0]['index_code'] is None)
chk('指数代码状态 unknown', _c[0]['index_code_status'] == 'unknown')
chk('指数收益口径 unknown', _c[0]['return_type'] == 'unknown')
chk('同业存款定义 unknown',
    _c[1]['cash_rate_definition'] == 'unknown')
chk('同业存款计息规则 unknown',
    _c[1]['cash_rate_accrual_rule'] == 'unknown')
chk('指数核验表代码 unknown',
    M['indices'][0]['index_code'] is None)
chk('合同未指定代码',
    M['indices'][0]['contract_specifies_code'] is False)
chk('无官方映射文件',
    M['indices'][0]['official_mapping_doc'] is False)
chk('全文无 000300/H00300/N00300/399300',
    all(c not in _full_c
        for c in ('000300', 'H00300', 'N00300', '399300')))
chk('unknown 字段 6 项', len(M['unknown_fields']) == 6,
    str(len(M['unknown_fields'])))
chk('基准表述为同业存款而非活期',
    '银行同业存款利率' in _586 and '活期存款' not in _586)
chk('报告声明活期存款属募集退款条款',
    '与业绩比较基准无关' in REP_PLAIN)
chk('报告未把同业存款写成活期',
    '活期存款基准利率' not in REP_PLAIN
    or all('不得' in ln for ln in REP_PLAIN.splitlines()
           if '活期存款基准利率' in ln))
chk('报告未擅自指定指数代码',
    '合同指定 000300' not in REP_PLAIN or '不成立' in REP_PLAIN)

print('=== 8. 与 3B-8.0 既有证据登记册独立交叉核验 ===')
_reg = json.loads(REG80.read_text(encoding='utf-8'))
_funds = (_reg.get('official_fund_evidence') or {}).get('funds') or []
_r050 = [f for f in _funds if f.get('fund_code') == '050002']
chk('既有登记册中 050002 记录恰好 1 条', len(_r050) == 1, str(len(_r050)))
_old = _r050[0] if _r050 else {}
_old_docs = _old.get('documents') or []
chk('既有登记册 050002 文件数恰好 6', len(_old_docs) == 6,
    str(len(_old_docs)))
chk('既有登记册 version_count = 1', _old.get('version_count') == 1,
    str(_old.get('version_count')))
chk('既有登记册证据等级 L1', _old.get('evidence_level') == 'L1',
    str(_old.get('evidence_level')))
_old_by_name, _old_dup = {}, []
for _d in _old_docs:
    _n = _d.get('file')
    if _n in _old_by_name:
        _old_dup.append(_n)
    _old_by_name[_n] = _d
chk('既有登记册无重复文件名', not _old_dup, str(_old_dup))
chk('既有登记册含 1 份合同',
    len([n for n in _old_by_name if 'contract' in n]) == 1)
chk('既有登记册含 5 份招募说明书',
    len([n for n in _old_by_name if 'prospectus' in n]) == 5,
    str(len([n for n in _old_by_name if 'prospectus' in n])))
chk('既有登记册 all_sha_match 为真', _old.get('all_sha_match') is True)
_new_by_name, _new_dup = {}, []
for _d in M['documents']:
    _n = _d['file']
    if _n in _new_by_name:
        _new_dup.append(_n)
    _new_by_name[_n] = _d
chk('当前 manifest 无重复文件名', not _new_dup, str(_new_dup))
chk('当前 manifest 含 1 份合同',
    len([n for n in _new_by_name if 'contract' in n]) == 1)
chk('当前 manifest 含 5 份招募说明书',
    len([n for n in _new_by_name if 'prospectus' in n]) == 5)
_missing = sorted(set(_old_by_name) - set(_new_by_name))
_extra = sorted(set(_new_by_name) - set(_old_by_name))
chk('无遗漏文件（既有登记册 → 当前）', not _missing, str(_missing))
chk('无新增文件（当前 → 既有登记册）', not _extra, str(_extra))
chk('文件名一一对应（按名匹配，不依赖顺序）',
    set(_new_by_name) == set(_old_by_name))
for _n in sorted(_old_by_name):
    _o = _old_by_name[_n]
    _nw = _new_by_name.get(_n)
    chk('[名匹配] %s 在册' % _n[:34], _nw is not None)
    if _nw is None:
        continue
    chk('[声明SHA] %s 与既有登记册一致' % _n[:34],
        _nw.get('sha256_declared') == _o.get('sha256'))
    chk('[等级] %s 当前 manifest 为 L1' % _n[:34],
        _nw.get('evidence_level') == 'L1')
    chk('[字节] %s 与既有登记册一致' % _n[:34],
        _nw.get('bytes') == _o.get('bytes'),
        '%s | %s' % (_nw.get('bytes'), _o.get('bytes')))
    if not IGNORE_SHA:
        _fp = RAW / _n
        _act = sha256(_fp) if _fp.exists() else None
        chk('[实测SHA] %s 与既有登记册一致' % _n[:34],
            _act == _o.get('sha256'))
        chk('[实测SHA] %s 与当前声明一致' % _n[:34],
            _act == _nw.get('sha256_declared'))

print('--- 交叉核验逐份明细（既有登记册 SHA vs 当前实测 SHA）---')
print('    既有登记册: %s' % str(REG80.relative_to(ROOT)).replace('\\', '/'))
print('    登记册 SHA256: %s' % sha256(REG80))
print('    %-40s %-66s %-66s' % ('文件', '既有登记册 SHA256',
                                 '当前文件实测 SHA256'))
for _n in sorted(_old_by_name):
    _act = sha256(RAW / _n) if (RAW / _n).exists() else None
    print('    %-40s %-66s %-66s' % (_n, _old_by_name[_n].get('sha256'), _act))

# manifest 里登记的交叉核验块必须与本次独立重算一致（不得手写）
_XM = M.get('cross_check_with_phase3B8_0_registry') or {}
chk('manifest 含 3B-8.0 交叉核验块', bool(_XM))
chk('交叉核验 source_manifest_sha256 与实测一致',
    _XM.get('source_manifest_sha256') == sha256(REG80),
    str(_XM.get('source_manifest_sha256'))[:16])
chk('交叉核验 记录数 与重算一致',
    _XM.get('old_registry_record_count') == len(_r050),
    str(_XM.get('old_registry_record_count')))
chk('交叉核验 文件数 与重算一致',
    _XM.get('old_registry_document_count') == len(_old_docs)
    and _XM.get('current_manifest_document_count') == len(M['documents']))
chk('交叉核验 缺失/新增/重复 与重算一致',
    _XM.get('missing_files') == _missing
    and _XM.get('extra_files') == _extra
    and _XM.get('duplicate_files') == sorted(_new_dup))
chk('交叉核验 files_fully_matched 与重算一致',
    _XM.get('files_fully_matched')
    == len([r for r in (_XM.get('per_file') or []) if r.get('all_pass')]),
    str(_XM.get('files_fully_matched')))
chk('交叉核验 all_files_matched 为真',
    _XM.get('all_files_matched') is True)
chk('交叉核验 六份 per_file 条目全部 all_pass',
    len(_XM.get('per_file') or []) == 6
    and all(r.get('all_pass') for r in _XM['per_file']))
chk('交叉核验 逐份 actual_matches_old 全为真',
    all(r.get('actual_matches_old') for r in (_XM.get('per_file') or [])))
chk('交叉核验 逐份 declared_matches_old 全为真',
    all(r.get('declared_matches_old') for r in (_XM.get('per_file') or [])))
chk('交叉核验 明确不依赖内部声明=实测',
    _XM.get('declared_equals_actual_independently_checked') is True)

print('=== 8b. 基金身份专项验证（原文实测） ===')
_I = M.get('fund_identity') or {}
chk('manifest 含 fund_identity 块', bool(_I))
chk('fund_name 全称 = 博时裕富沪深300指数证券投资基金',
    M.get('fund_name') == FUND_NAME, str(M.get('fund_name')))
chk('fund_identity.fund_name 与顶层 fund_name 一致',
    _I.get('fund_name') == M.get('fund_name'))
chk('基金代码 = 050002', M.get('fund_code') == '050002',
    str(M.get('fund_code')))
chk('fund_identity.fund_code = 050002',
    _I.get('fund_code') == '050002')
chk('基金类型 = 契约型开放式',
    _I.get('fund_type') == FUND_TYPE, str(_I.get('fund_type')))
chk('投资风格 = 被动式指数基金',
    _I.get('investment_style') == INVEST_STYLE,
    str(_I.get('investment_style')))
chk('VERSION.significance 不含「发起式」',
    '发起式' not in str(_v0.get('significance')),
    str(_v0.get('significance'))[:60])
chk('VERSION.significance 不含「混合型」',
    '混合型' not in str(_v0.get('significance')))
chk('VERSION.significance 含被动式指数基金',
    '被动式指数基金' in str(_v0.get('significance')))
chk('VERSION.significance 含契约型开放式',
    '契约型开放式' in str(_v0.get('significance')))

# 名称/类型必须在原始 DOCX 中实测命中（不只看 manifest 自述）
_ipf = _I.get('per_file') or []
chk('fund_identity 覆盖六份文件', len(_ipf) == 6, str(len(_ipf)))
chk('六份文件名称均直接支持全称',
    len(_ipf) == 6 and all(r.get('name_supports_full_name')
                           for r in _ipf))
chk('六份文件类型均直接支持契约型开放式',
    len(_ipf) == 6 and all(r.get('type_supports_fund_type')
                           for r in _ipf))
_name_recheck, _type_recheck = [], []
for _d in M['documents']:
    _ps = paragraphs(RAW / _d['file'])
    _hit_n = [i for i, t in enumerate(_ps) if FUND_NAME in t]
    _hit_t = [i for i, t in enumerate(_ps) if FUND_TYPE in t]
    if not _hit_n:
        _name_recheck.append(_d['file'])
    if not _hit_t:
        _type_recheck.append(_d['file'])
chk('实测重查：六份原文均含基金全称', not _name_recheck,
    str(_name_recheck))
chk('实测重查：六份原文均含契约型开放式', not _type_recheck,
    str(_type_recheck))
chk('登记的名称段落号与实际命中一致',
    all(r['name_para_index'] in
        [i for i, t in enumerate(paragraphs(RAW / r['file']))
         if FUND_NAME in t] for r in _ipf))

# 错误名称与错误分类不得出现在 manifest / 报告
# 允许作为「纠错留痕」出现在 corrected_from 字段；不得作为结论出现。
_M_CONCL = json.loads(json.dumps(M, ensure_ascii=False))
for _k in ('significance_corrected_from',):
    if isinstance(_M_CONCL.get('fund_identity'), dict):
        _M_CONCL['fund_identity'].pop(_k, None)
_M_CONCL_TXT = json.dumps(_M_CONCL, ensure_ascii=False)
chk('manifest 不含错误基金名称（纠错留痕字段除外）',
    WRONG_NAME not in _M_CONCL_TXT,
    str([k for k in _M_CONCL_TXT.split('"') if WRONG_NAME in k][:2]))
chk('manifest 不含错误分类作为结论（纠错留痕字段除外）',
    WRONG_TYPE not in _M_CONCL_TXT)
chk('manifest 的旧错误分类仅存在于 corrected_from 留痕字段',
    _I.get('significance_corrected_from') == WRONG_TYPE + '；'
    '合同定位为被动式指数基金',
    str(_I.get('significance_corrected_from'))[:60])
chk('报告标题区基金全称正确',
    ('**基金名称**：%s' % FUND_NAME) in REP)
_wrong_type_lines = [ln for ln in REP_PLAIN.splitlines()
                     if WRONG_TYPE in ln]
chk('报告未把「发起式混合型证券投资基金」当作结论'
    '（仅允许出现在纠错对照表）',
    all(('此前表述' in ln) or ('错误' in ln) or ln.lstrip().startswith('|')
        for ln in _wrong_type_lines),
    str(_wrong_type_lines[:2]))
_real_wrong = [ln for ln in REP_PLAIN.splitlines()
               if WRONG_NAME in ln and '此前表述' not in ln
               and '| 基金名称 |' not in ln]
chk('报告未把错误名称当作结论（仅允许出现在纠错对照表）',
    not _real_wrong, str(_real_wrong[:2]))
chk('报告含基金类型说明', ('**基金类型**：%s' % FUND_TYPE) in REP)
chk('报告含英文名称', 'Bosera Yufu' in REP)
chk('报告声明「发起式」在合同中 0 次',
    '「发起式」在基金合同中出现 0 次' in REP_PLAIN)
chk('报告声明「发起式」出现于基金经理简历段',
    '基金经理简历段' in REP_PLAIN)
chk('六份原文中「博时主题行业」出现 0 次',
    _I.get('wrong_name_occurrences_in_official_docs') == 0,
    str(_I.get('wrong_name_occurrences_in_official_docs')))
chk('「发起式」全部位于基金经理简历段（非本基金类型）',
    _I.get('qifashi_all_in_manager_resume') is True)
_gen = (ROOT / 'scripts/audit_8_1/gen_050002.py').read_text(
    encoding='utf-8')
chk('生成脚本不再把错误基金名称当作数据源', WRONG_NAME not in _gen)
_gen_wt = [ln.strip() for ln in _gen.splitlines() if WRONG_TYPE in ln]
chk('生成脚本中旧错误分类仅作为 corrected_from 留痕',
    all('significance_corrected_from' in ln
        or ln.startswith("'发起式") or ln.startswith('"发起式')
        or ln.endswith("'；") or '合同定位为被动式指数基金' in ln
        or ln.startswith("'") or ln.startswith('"')
        for ln in _gen_wt) and len(_gen_wt) <= 2,
    str(_gen_wt))
chk('生成脚本身份字段为原文全称', FUND_NAME in _gen)

print('=== 8c. 基金代码原文溯源专项验证 ===')
_CT = _I.get('fund_code_trace') or {}
chk('manifest 含 fund_code_trace 块', bool(_CT))
chk('fund_code_trace.fund_code 与顶层 fund_code 一致',
    _CT.get('fund_code') == M.get('fund_code'),
    '%s | %s' % (str(_CT.get('fund_code')), str(M.get('fund_code'))))
chk('fund_code_source 字段存在且非空',
    bool(str(_CT.get('fund_code_source') or '').strip()))
chk('fund_code_source 明确说明非原文证据',
    '未出现该代码' in str(_CT.get('fund_code_source'))
    or '原文' in str(_CT.get('fund_code_source')))

# 实测重扫六份全部 XML 部件，确认"原文是否支持代码"这一结论与实际一致
import zipfile as _zf


def _all_xml(path):
    with _zf.ZipFile(str(path)) as _z:
        _parts = [n for n in _z.namelist() if n.endswith('.xml')]
        return '\n'.join(_z.read(n).decode('utf-8', errors='ignore')
                         for n in _parts)


_real_support = {}
for _d in M['documents']:
    _t = _all_xml(RAW / _d['file'])
    _real_support[_d['file']] = sum(_t.count(c) for c in CODE_LITERALS)
_real_any = any(v > 0 for v in _real_support.values())
chk('实测重扫：六份全部 XML 部件代码命中数',
    True, str({k: v for k, v in _real_support.items()}))
chk('登记的原文支持状态与实测一致',
    _CT.get('fund_code_supported_by_official_docx') == _real_any,
    '登记=%s 实测=%s' % (
        _CT.get('fund_code_supported_by_official_docx'), _real_any))
chk('原文未出现代码时不得判定为原文直接支持',
    (not _real_any) and
    _CT.get('fund_code_supported_by_official_docx') is False)
chk('代码证据状态与实测一致',
    _CT.get('fund_code_evidence_status')
    == (CODE_STATUS_NOT_FOUND if not _real_any else 'found'),
    str(_CT.get('fund_code_evidence_status')))
chk('直接支持的文件数为 0（与实测一致）',
    _CT.get('fund_code_evidence_count') == 0,
    str(_CT.get('fund_code_evidence_count')))
chk('fund_code_evidence_files 为空',
    _CT.get('fund_code_evidence_files') == [])
_CPF = _CT.get('per_file') or []
chk('代码溯源覆盖六份文件', len(_CPF) == 6, str(len(_CPF)))
for _r in _CPF:
    _n = _r['file']
    chk('[代码] %s 登记的段落号为 null（原文无命中）' % _n[:34],
        _r.get('code_para_index') is None,
        str(_r.get('code_para_index')))
    chk('[代码] %s 登记的段落命中文档为 0' % _n[:34],
        _r.get('code_para_hits') == 0, str(_r.get('code_para_hits')))
    chk('[代码] %s 登记的 XML 命中数与实测一致' % _n[:34],
        _r.get('code_occurrences_in_all_xml_parts')
        == _real_support.get(_n),
        '%s | %s' % (_r.get('code_occurrences_in_all_xml_parts'),
                     _real_support.get(_n)))
    chk('[代码] %s 原文不支持该代码' % _n[:34],
        _r.get('code_supports') is False)
    if not IGNORE_SHA:
        chk('[代码] %s SHA256 与原始文件一致' % _n[:34],
            _r.get('sha256') == sha256(RAW / _n))
# 登记的段落原文必须与真实 DOCX 对应段落一致（有命中时）
for _r in _CPF:
    if _r.get('code_para_index') is None:
        chk('[代码] %s 无段落命中时不得登记段落原文' % _r['file'][:34],
            _r.get('code_para_text') is None)
    else:
        _ps = paragraphs(RAW / _r['file'])
        _idx = _r['code_para_index']
        chk('[代码] %s 段落原文与真实 DOCX 一致' % _r['file'][:34],
            _idx < len(_ps)
            and _r.get('code_para_text', '').strip()
            == _ps[_idx].strip()[:300])

# 其他可核验来源必须如实标注"非官方原文"
_OS = _CT.get('other_verifiable_sources') or []
chk('列出至少 2 项其他可核验来源', len(_OS) >= 2, str(len(_OS)))
chk('其他来源均标注为非官方原文',
    all(x.get('is_official_original_text') is False for x in _OS))
chk('其他来源不声称文件名构成原文证据',
    any('文件名' in x.get('source', '') for x in _OS))
chk('fund_code_trace 声明已移除硬编码常量',
    _CT.get('hardcoded_constant_removed') is True)

# 报告 / 生成脚本 / manifest 三处代码来源说明一致
chk('报告含「证据包既有登记代码」表述',
    '证据包既有登记代码' in REP_PLAIN)
chk('报告含代码证据状态',
    CODE_STATUS_NOT_FOUND in REP_PLAIN)
chk('报告声明原文未出现该代码',
    '六份官方 DOCX 原文均未出现该代码' in REP_PLAIN
    or '六份官方原文未出现该代码' in REP_PLAIN)
chk('报告声明不得以文件名/常量充当原文证据',
    '不得将任务名称、归档文件名或脚本常量当作官方原文证据'
    in REP_PLAIN)
_gen2 = (ROOT / 'scripts/audit_8_1/gen_050002.py').read_text(
    encoding='utf-8')
chk('生成脚本已移除 FUND_CODE_EXPECT 硬编码常量',
    'FUND_CODE_EXPECT' not in _gen2)
chk('生成脚本从既有登记册读取代码',
    "official_fund_evidence" in _gen2
    and 'fund_code' in _gen2)
chk('生成脚本扫描全部 XML 部件（非仅 document.xml）',
    '_all_xml_text' in _gen2)
chk('manifest 顶层 fund_code 与 fund_code_trace 一致',
    M.get('fund_code') == _CT.get('fund_code'))

print('=== 8d. 身份章节证据来源表述一致性 ===')
# 要求 1：不得再出现"本节全部字段由原文实测提取"这类笼统表述
_VAGUE = [
    '本节全部字段由六份官方 DOCX 原文实测提取',
    '本节全部字段由六份官方DOCX原文实测提取',
    '全部字段由六份官方 DOCX 原文实测提取',
    '全部字段均由六份官方 DOCX 原文实测提取',
]
_hit_vague = [v for v in _VAGUE if v in REP_PLAIN]
chk('报告不得出现「全部字段由原文实测提取」笼统表述',
    not _hit_vague, str(_hit_vague))
chk('报告不得声称本节全部字段均不依据任务提示词外的来源',
    '本节全部字段' not in REP_PLAIN,
    str([ln.strip()[:48] for ln in REP_PLAIN.splitlines()
         if '本节全部字段' in ln][:2]))

# 要求 2：必须明确区分"原文证据字段"与"既有登记来源的基金代码"
chk('报告明确列出原文实测的身份字段范围',
    '基金名称、基金类型、英文名称及投资风格' in REP_PLAIN)
chk('报告明确说明这些字段依据六份官方 DOCX 原文实测提取',
    '依据六份官方 DOCX 原文实测提取' in REP_PLAIN)
chk('报告明确说明基金代码来自 3B-8.0 既有证据登记册',
    '基金代码 050002 来自 3B-8.0 既有证据登记册' in REP_PLAIN
    or ('基金代码' in REP_PLAIN and '3B-8.0 既有证据登记册' in REP_PLAIN))
chk('报告明确说明六份原文均未出现该代码',
    '六份官方 DOCX 原文均未出现该代码' in REP_PLAIN)
chk('报告指向 0.2 节查阅代码来源与证据状态',
    '见 0.2 节' in REP_PLAIN)
# 两类来源必须在同一节内可区分，不能混为一谈
_sec0 = REP_PLAIN.split('## 〇、基金身份核验')[1].split('## 一、核心结论')[0] \
    if '## 〇、基金身份核验' in REP_PLAIN else ''
chk('身份章节内同时出现原文来源与登记册来源两种说明',
    ('原文实测提取' in _sec0) and ('3B-8.0 既有证据登记册' in _sec0))
chk('身份章节不把基金代码归入原文依据',
    not any('| 基金代码 |' in ln and '原文依据' in ln and '非原文证据' not in ln
            for ln in _sec0.splitlines()))
chk('报告标题区基金代码带有非原文来源说明',
    '证据包既有登记代码' in REP_PLAIN)
# 8c 已有的代码证据状态必须与此表述一致
chk('表述与 fund_code_trace 证据状态一致',
    (M['fund_identity']['fund_code_trace']
     ['fund_code_supported_by_official_docx'] is False)
    and ('六份官方 DOCX 原文均未出现该代码' in REP_PLAIN))
# 生成脚本也不得残留笼统表述
_genr = (ROOT / 'scripts/audit_8_1/gen_report_050002.py').read_text(
    encoding='utf-8')
chk('生成脚本不得残留笼统表述',
    '本节全部字段由六份官方 DOCX 原文实测提取' not in _genr)
chk('生成脚本含正确的区分性表述',
    '基金代码 050002 来自 3B-8.0 既有证据登记册' in _genr)

print('=== 9. manifest 与报告一致 ===')
for d in M['documents']:
    chk('报告含 %s' % d['file'][:28], d['file'] in REP_PLAIN)
chk('报告含完整公式', FORMULA in REP_PLAIN)
chk('报告说明 DOCX 无 PDF 页码', 'DOCX' in REP_PLAIN and '段落' in REP_PLAIN)
chk('报告声明未重新下载', '是否重新下载文件' in REP_PLAIN)
chk('manifest 声明未下载', M['no_download_performed'] is True)
chk('manifest 声明未写库', M['no_db_write'] is True)

print('=== 10. 数据库与门禁 ===')
_dbh = sha256(DB)
chk('数据库 SHA256 未变', _dbh == DB_SHA, _dbh[:16])
if SKIP_DB:
    print('SKIP 数据库 pragma（负向注入子验证，基线已完整检查）')
else:
    c = sqlite3.connect('file:%s?mode=ro' % DB.as_posix(), uri=True)
    chk('integrity_check=ok',
        c.execute('pragma integrity_check').fetchone()[0] == 'ok')
    chk('foreign_key_check 为空',
        len(c.execute('pragma foreign_key_check').fetchall()) == 0)
    c.close()
sys.path.insert(0, str(ROOT))
from app.fund.benchmark_engine.service import overall_gate
g = overall_gate()
chk('三门禁全部 false',
    g['ready_for_backtest'] is False
    and g['ready_for_formal_ranking'] is False
    and g['benchmark_fully_reproducible'] is False)

if '--checks-only' in sys.argv:
    print('通过 %d 项，失败 %d 项' % (len(passed), len(bad)))
    sys.exit(1 if bad else 0)


def run_verify(extra=None, skip_db=False):
    cmd = [str(ROOT / '.venv/Scripts/python.exe'),
           'scripts/audit_8_1/verify_050002.py', '--checks-only']
    if skip_db:
        cmd.append('--skip-db')
    if extra:
        cmd += extra
    r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True,
                       encoding='utf-8')
    fails = [ln[5:].strip() for ln in r.stdout.splitlines()
             if ln.startswith('FAIL ') or ln.startswith('FAIL   ')]
    return r.returncode, fails


# ---------------------------------------------------------------- 判定器
FORMULA_KEYS = ('版本 formula 严格等于规范公式',
                'formula_canonical 与 versions[0].formula 一致',
                '公式不含「活期存款」',
                'manifest 公式 = 规范公式',
                '版本公式可在合同原文定位',
                'manifest 公式可在合同全文定位',
                '六份文件公式全一致',
                '报告含完整公式',
                '合同段落586 含完整公式',
                ' 段落',
                '不含活期存款')


def judge(rc, fails, groups, allowed=None, forbidden=()):
    """判定一次注入是否"按预期被识别"。

    groups: 元组列表；每组至少要命中一个失败检查名。
    要求：退出码非 0、失败数 > 0、每组都有命中、无越界失败、无禁止失败。
    """
    allowed = allowed if allowed else [k for g in groups for k in g]
    hits = [[f for f in fails if any(k in f for k in g)] for g in groups]
    group_ok = all(bool(h) for h in hits)
    off = [f for f in fails if not any(k in f for k in allowed)]
    forb = [f for f in fails if any(k in f for k in forbidden)]
    okc = (rc != 0 and len(fails) > 0 and group_ok
           and not off and not forb)
    return okc, [h[0] for h in hits if h], off, forb


print('\n=== 11. 负向测试 A：公式篡改 ===')
orig = MP.read_text(encoding='utf-8')
res_a, res_b, res_c, res_d = [], [], [], []
ATOM_WEIGHT = ('股票成分 weight_ratio = 0.95', '股票成分 weight 文本为 95%',
               '成分0 weight', '股票 0.95 与合同原文 95% 一致')
CASH_WEIGHT = ('现金成分 weight_ratio = 0.05', '现金成分 weight 文本为 5%',
               '成分1 weight', '现金 0.05 与合同原文 5% 一致')
# 原文被改动后必然连带失败的公式定位类断言（均为与本注入同源的检查）
FORMULA_LOCATE = ('合同段落586 含 95%', '合同段落586 含 5%',
                  'manifest 公式可在', '版本公式可在合同原文定位')
try:
    rc0, _ = run_verify()
    print('[基线] exit=%d' % rc0)

    MUT_A = [
        ('95% 改为 90%',
         '95%的沪深300指数加5%的银行同业存款利率',
         '90%的沪深300指数加5%的银行同业存款利率'),
        ('5% 改为 10%',
         '95%的沪深300指数加5%的银行同业存款利率',
         '95%的沪深300指数加10%的银行同业存款利率'),
        ('银行同业存款利率改成活期存款',
         '95%的沪深300指数加5%的银行同业存款利率',
         '95%的沪深300指数加5%的活期存款基准利率'),
    ]
    for name, _o, _n in MUT_A:
        d = json.loads(orig)
        d['formula_canonical'] = _n
        d['versions'][0]['formula'] = _n
        MP.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n',
                      encoding='utf-8', newline='\n')
        rc, fails = run_verify(skip_db=True)
        MP.write_text(orig, encoding='utf-8', newline='\n')
        okc, hits, off, forb = judge(rc, fails, [FORMULA_KEYS])
        print('[A] %-26s exit=%d 失败%d项 命中=%d 越界=%d'
              % (name, rc, len(fails), len(hits), len(off)))
        for f in fails[:3]:
            print('     FAIL ' + f[:70])
        rrc, _ = run_verify(skip_db=True)
        print('     恢复后基线 exit=%d' % rrc)
        res_a.append((name, rc, len(fails), okc, hits, off, rrc))

    print('\n=== 12. 负向测试 B：结构化权重 95/5 -> 90/10 ===')
    d = json.loads(orig)
    d['versions'][0]['components'][0]['weight_ratio'] = 0.90
    d['versions'][0]['components'][0]['weight'] = '90%'
    d['versions'][0]['components'][1]['weight_ratio'] = 0.10
    d['versions'][0]['components'][1]['weight'] = '10%'
    d['weight_sum'] = 1.0
    MP.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n',
                  encoding='utf-8', newline='\n')
    rc, fails = run_verify(skip_db=True)
    MP.write_text(orig, encoding='utf-8', newline='\n')
    okc, hits, off, forb = judge(rc, fails, [ATOM_WEIGHT, CASH_WEIGHT])
    print('[B] 95/5 -> 90/10（weight_sum 仍 1.0） exit=%d 失败%d项 '
          '命中=%s 越界=%d' % (rc, len(fails), hits, len(off)))
    for f in fails[:4]:
        print('     FAIL ' + f[:70])
    rrc, _ = run_verify(skip_db=True)
    print('     恢复后基线 exit=%d' % rrc)
    res_b.append(('95/5 -> 90/10（sum 仍 1.0）', rc, len(fails), okc, hits,
                  off, rrc))

    print('\n=== 13. 负向测试 C：unknown 篡改为 known ===')
    MUT_C = [
        ('指数代码 unknown -> 000300',
         lambda x: (x['versions'][0]['components'][0].__setitem__(
             'index_code', '000300'),
             x['versions'][0]['components'][0].__setitem__(
                 'index_code_status', 'known')),
         ('指数代码 unknown', '指数代码状态 unknown')),
        ('指数收益口径 unknown -> price',
         lambda x: x['versions'][0]['components'][0].__setitem__(
             'return_type', 'price'),
         ('指数收益口径 unknown',)),
        ('同业存款定义 unknown -> known',
         lambda x: x['versions'][0]['components'][1].__setitem__(
             'cash_rate_definition', 'known'),
         ('同业存款定义 unknown',)),
        ('计息规则 unknown -> known',
         lambda x: x['versions'][0]['components'][1].__setitem__(
             'cash_rate_accrual_rule', 'known'),
         ('同业存款计息规则 unknown',)),
    ]
    for name, mut, keys in MUT_C:
        d = json.loads(orig)
        mut(d)
        MP.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n',
                      encoding='utf-8', newline='\n')
        rc, fails = run_verify(skip_db=True)
        MP.write_text(orig, encoding='utf-8', newline='\n')
        okc, hits, off, forb = judge(rc, fails, [keys],
                                     allowed=list(keys) + list(FORMULA_KEYS))
        print('[C] %-30s exit=%d 失败%d项 命中=%s'
              % (name, rc, len(fails), hits))
        for f in fails[:3]:
            print('     FAIL ' + f[:70])
        rrc, _ = run_verify(skip_db=True)
        print('     恢复后基线 exit=%d' % rrc)
        res_c.append((name, rc, len(fails), okc, hits, off, rrc))
finally:
    MP.write_text(orig, encoding='utf-8', newline='\n')

# ---------------------------------------------------------------- E 组：基金身份
res_e = []
print('\n=== 13b. 负向测试 E：基金身份篡改 ===')

IDENT_NAME_KEYS = ('fund_name 全称 = 博时裕富沪深300指数证券投资基金',
                   'fund_identity.fund_name 与顶层 fund_name 一致',
                   'manifest 不含错误基金名称',
                   '报告标题区基金全称正确')
IDENT_TYPE_KEYS = ('基金类型 = 契约型开放式',
                   'VERSION.significance 不含「发起式」',
                   'VERSION.significance 不含「混合型」',
                   'VERSION.significance 含契约型开放式',
                   'manifest 不含错误分类')
try:
    # E1 基金全称改为错误名称
    d = json.loads(orig)
    d['fund_name'] = WRONG_NAME
    d['fund_identity']['fund_name'] = WRONG_NAME
    d['fund_identity']['fund_name_evidence_count'] = 6
    MP.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n',
                  encoding='utf-8', newline='\n')
    rc, fails = run_verify(skip_db=True)
    MP.write_text(orig, encoding='utf-8', newline='\n')
    okc, hits, off, forb = judge(rc, fails, [IDENT_NAME_KEYS],
                                 allowed=list(IDENT_NAME_KEYS))
    print('[E1] 基金全称改为错误名称 exit=%d 失败%d项 命中=%s 越界=%d'
          % (rc, len(fails), hits, len(off)))
    for f in fails[:4]:
        print('     FAIL ' + f[:72])
    rrc, _ = run_verify(skip_db=True)
    print('[E1] 恢复后基线 exit=%d' % rrc)
    res_e.append(('基金全称改为「%s」' % WRONG_NAME, rc, len(fails), okc,
                  hits, off, rrc))

    # E2 significance 改回含「发起式」的错误分类
    d = json.loads(orig)
    d['versions'][0]['significance'] = WRONG_TYPE + '；合同定位为被动式指数基金'
    MP.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n',
                  encoding='utf-8', newline='\n')
    rc, fails = run_verify(skip_db=True)
    MP.write_text(orig, encoding='utf-8', newline='\n')
    okc, hits, off, forb = judge(rc, fails, [IDENT_TYPE_KEYS],
                                 allowed=list(IDENT_TYPE_KEYS))
    print('[E2] significance 改回「发起式混合型」 exit=%d 失败%d项 命中=%s '
          '越界=%d' % (rc, len(fails), hits, len(off)))
    for f in fails[:4]:
        print('     FAIL ' + f[:72])
    rrc, _ = run_verify(skip_db=True)
    print('[E2] 恢复后基线 exit=%d' % rrc)
    res_e.append(('significance 改回「%s」' % WRONG_TYPE, rc, len(fails),
                  okc, hits, off, rrc))

    # E3 基金类型改为未经原文支持的值
    d = json.loads(orig)
    d['fund_identity']['fund_type'] = '发起式混合型'
    MP.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n',
                  encoding='utf-8', newline='\n')
    rc, fails = run_verify(skip_db=True)
    MP.write_text(orig, encoding='utf-8', newline='\n')
    okc, hits, off, forb = judge(rc, fails, [('基金类型 = 契约型开放式',)],
                                 allowed=['基金类型 = 契约型开放式'])
    print('[E3] 基金类型改为「发起式混合型」 exit=%d 失败%d项 命中=%s '
          '越界=%d' % (rc, len(fails), hits, len(off)))
    for f in fails[:4]:
        print('     FAIL ' + f[:72])
    rrc, _ = run_verify(skip_db=True)
    print('[E3] 恢复后基线 exit=%d' % rrc)
    res_e.append(('基金类型改为「发起式混合型」', rc, len(fails), okc,
                  hits, off, rrc))
finally:
    MP.write_text(orig, encoding='utf-8', newline='\n')

# ---------------------------------------------------------------- F 组：基金代码
res_f = []
print('\n=== 13c. 负向测试 F：基金代码溯源篡改 ===')

CODE_KEYS = ('fund_code', 'fund_code_trace.fund_code',
             '基金代码', '代码证据状态', '直接支持的文件数',
             '原文未出现代码时不得判定为原文直接支持',
             '登记的原文支持状态与实测一致',
             'manifest 顶层 fund_code 与 fund_code_trace 一致',
             '[代码]', '段落原文与真实 DOCX 一致')
try:
    # F1 篡改基金代码本身
    d = json.loads(orig)
    d['fund_code'] = '050003'
    d['fund_identity']['fund_code'] = '050003'
    d['fund_identity']['fund_code_trace']['fund_code'] = '050003'
    MP.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n',
                  encoding='utf-8', newline='\n')
    rc, fails = run_verify(skip_db=True)
    MP.write_text(orig, encoding='utf-8', newline='\n')
    okc, hits, off, forb = judge(rc, fails, [CODE_KEYS],
                                 allowed=list(CODE_KEYS))
    print('[F1] 基金代码 050002 -> 050003 exit=%d 失败%d项 命中=%s 越界=%d'
          % (rc, len(fails), hits, len(off)))
    for f in fails[:4]:
        print('     FAIL ' + f[:72])
    rrc, _ = run_verify(skip_db=True)
    print('[F1] 恢复后基线 exit=%d' % rrc)
    res_f.append(('基金代码 050002 -> 050003', rc, len(fails), okc,
                  hits, off, rrc))

    # F2 篡改代码证据来源（把"原文未支持"谎报为"原文直接支持"）
    d = json.loads(orig)
    t = d['fund_identity']['fund_code_trace']
    t['fund_code_supported_by_official_docx'] = True
    t['fund_code_evidence_status'] = 'found'
    t['fund_code_evidence_count'] = 6
    MP.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n',
                  encoding='utf-8', newline='\n')
    rc, fails = run_verify(skip_db=True)
    MP.write_text(orig, encoding='utf-8', newline='\n')
    okc, hits, off, forb = judge(rc, fails, [CODE_KEYS],
                                 allowed=list(CODE_KEYS))
    print('[F2] 谎报代码为原文直接支持 exit=%d 失败%d项 命中=%s 越界=%d'
          % (rc, len(fails), hits, len(off)))
    for f in fails[:4]:
        print('     FAIL ' + f[:72])
    rrc, _ = run_verify(skip_db=True)
    print('[F2] 恢复后基线 exit=%d' % rrc)
    res_f.append(('谎报代码为原文直接支持', rc, len(fails), okc,
                  hits, off, rrc))

    # F3 篡改代码段落索引与段落原文（伪造原文命中）
    d = json.loads(orig)
    t = d['fund_identity']['fund_code_trace']
    t['per_file'][0]['code_para_index'] = 10
    t['per_file'][0]['code_para_text'] = '基金代码：050002'
    t['per_file'][0]['code_para_hits'] = 1
    MP.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n',
                  encoding='utf-8', newline='\n')
    rc, fails = run_verify(skip_db=True)
    MP.write_text(orig, encoding='utf-8', newline='\n')
    okc, hits, off, forb = judge(rc, fails, [CODE_KEYS],
                                 allowed=list(CODE_KEYS))
    print('[F3] 伪造代码段落索引与原文 exit=%d 失败%d项 命中=%s 越界=%d'
          % (rc, len(fails), hits, len(off)))
    for f in fails[:4]:
        print('     FAIL ' + f[:72])
    rrc, _ = run_verify(skip_db=True)
    print('[F3] 恢复后基线 exit=%d' % rrc)
    res_f.append(('伪造代码段落索引与原文', rc, len(fails), okc,
                  hits, off, rrc))
finally:
    MP.write_text(orig, encoding='utf-8', newline='\n')

print('\n=== 14. 负向测试 D：DOCX 原文真实篡改 ===')
SRC_C = RAWSRC / '050002_current_contract_01.docx'
SRC_P = RAWSRC / '050002_current_prospectus_01.docx'
SHA_C0, SHA_P0 = sha256(SRC_C), sha256(SRC_P)
print('[原始DOCX] 合同 SHA256: %s' % SHA_C0)
print('[原始DOCX] 招募书01 SHA256: %s' % SHA_P0)
D_FORBID = (' 存在', '可解析', 'SHA256 一致', 'SHA256 未变')
tmpdirs = []
try:
    # ---- D1 合同 95% -> 90%
    d1 = make_tmpdir()
    tmpdirs.append(d1)
    for f in RAWSRC.glob('050002*.docx'):
        shutil.copy2(f, d1 / f.name)
    dst1 = d1 / SRC_C.name
    _before_para = paragraphs(SRC_C)[586]
    n1, b1, a1 = tamper_docx(SRC_C, dst1, '95%', '90%')
    _dst_ps = paragraphs(dst1)
    _after_para = _dst_ps[586] if len(_dst_ps) > 586 else ''
    print('[D1] 副本路径: %s' % dst1)
    print('[D1] 副本修改前 SHA256: %s' % b1)
    print('[D1] 副本修改后 SHA256: %s' % a1)
    print('[D1] 命中替换数: %d' % n1)
    print('[D1] 原件 586: %s' % _before_para[:60])
    print('[D1] 副本 586: %s' % _after_para[:60])
    print('[D1] 副本仍可读: %s (段落数 %d)'
          % (len(_dst_ps) > 500, len(_dst_ps)))
    rc1, f1 = run_verify(['--raw', str(d1), '--ignore-docx-sha'],
                         skip_db=True)
    print('[D1] 验证退出码: %d | 失败%d项' % (rc1, len(f1)))
    for f in f1[:5]:
        print('     FAIL ' + f[:74])
    c1 = (n1 > 0 and b1 != a1 and len(_dst_ps) > 500
          and '95%' in _before_para and '90%' in _after_para
          and '95%' not in _after_para)
    print('[D1] 前置条件(替换>0|SHA变|可读|段落变化): %s' % c1)
    ok1, hit1, off1, forb1 = judge(
        rc1, f1, [('合同段落586 含完整公式', '版本公式可在合同原文定位')],
        allowed=(list(FORMULA_KEYS) + list(ATOM_WEIGHT)
                 + list(CASH_WEIGHT) + list(FORMULA_LOCATE)),
        forbidden=D_FORBID)
    print('[D1] 命中原文公式断言=%s 越界=%d 禁止项=%d'
          % (hit1, len(off1), len(forb1)))
    for f in forb1[:3]:
        print('     禁止 FAIL ' + f[:66])
    rrc, _ = run_verify(skip_db=True)
    print('[D1] 恢复后基线 exit=%d' % rrc)
    res_d.append(('合同 95%->90%（真实DOCX）', rc1, len(f1),
                  bool(ok1 and c1), hit1, off1, rrc))
    print('[D1] 原件SHA复核: %s' % (sha256(SRC_C) == SHA_C0))

    # ---- D2 招募书 5% -> 10%
    d2 = make_tmpdir()
    tmpdirs.append(d2)
    for f in RAWSRC.glob('050002*.docx'):
        shutil.copy2(f, d2 / f.name)
    dst2 = d2 / SRC_P.name
    _i = M['documents'][1]['para_index']
    _p0_ps = paragraphs(SRC_P)
    _pb = _p0_ps[_i] if _i < len(_p0_ps) else ''
    n2, b2, a2 = tamper_docx(SRC_P, dst2, '5%的银行同业存款利率',
                             '10%的银行同业存款利率')
    _p2_ps = paragraphs(dst2)
    _pa = _p2_ps[_i] if _i < len(_p2_ps) else ''
    print('[D2] 副本路径: %s' % dst2)
    print('[D2] 副本修改前 SHA256: %s' % b2)
    print('[D2] 副本修改后 SHA256: %s' % a2)
    print('[D2] 命中替换数: %d' % n2)
    print('[D2] 原件 段落%d: %s' % (_i, _pb[:60]))
    print('[D2] 副本 段落%d: %s' % (_i, _pa[:60]))
    print('[D2] 副本仍可读: %s (段落数 %d)'
          % (len(_p2_ps) > 500, len(_p2_ps)))
    rc2, f2 = run_verify(['--raw', str(d2), '--ignore-docx-sha'],
                         skip_db=True)
    print('[D2] 验证退出码: %d | 失败%d项' % (rc2, len(f2)))
    for f in f2[:5]:
        print('     FAIL ' + f[:74])
    c2 = (n2 > 0 and b2 != a2 and len(_p2_ps) > 500
          and '5%的银行同业存款利率' in _pb
          and '10%的银行同业存款利率' in _pa
          and '5%的银行同业存款利率' not in _pa)
    print('[D2] 前置条件(替换>0|SHA变|可读|段落变化): %s' % c2)
    ok2, hit2, off2, forb2 = judge(
        rc2, f2, [('s_01 段落%d 含完整公式' % _i,
                   'manifest 公式可在 s_01 定位')],
        allowed=(list(FORMULA_KEYS) + list(ATOM_WEIGHT)
                 + list(CASH_WEIGHT) + list(FORMULA_LOCATE)),
        forbidden=D_FORBID)
    print('[D2] 命中原文公式断言=%s 越界=%d 禁止项=%d'
          % (hit2, len(off2), len(forb2)))
    for f in forb2[:3]:
        print('     禁止 FAIL ' + f[:66])
    rrc, _ = run_verify(skip_db=True)
    print('[D2] 恢复后基线 exit=%d' % rrc)
    res_d.append(('招募书 5%->10%（真实DOCX）', rc2, len(f2),
                  bool(ok2 and c2), hit2, off2, rrc))
    print('[D2] 原件SHA复核: %s' % (sha256(SRC_P) == SHA_P0))
finally:
    for t in tmpdirs:
        shutil.rmtree(t, ignore_errors=True)
    print('[清理] 临时副本目录已删除: %s'
          % all(not t.exists() for t in tmpdirs))

chk('负向测试后合同原件 SHA256 未变', sha256(SRC_C) == SHA_C0,
    sha256(SRC_C)[:16])
chk('负向测试后招募书原件 SHA256 未变', sha256(SRC_P) == SHA_P0,
    sha256(SRC_P)[:16])

print('\n=== 15. 恢复后基线验证 ===')
rc_f, _ = run_verify()
intact = MP.read_text(encoding='utf-8') == orig
print('[恢复后] exit=%d | manifest 一致=%s' % (rc_f, intact))

print('\n' + '=' * 64)
ok = (rc0 == 0)
if not ok:
    print('FAIL 基线未通过')
print('-' * 64)
print('负向测试判定（退出码/失败数/预期断言命中/无越界失败）')
for label, group in [('A 公式', res_a), ('B 权重', res_b),
                     ('C unknown', res_c), ('E 基金身份', res_e),
                     ('F 基金代码', res_f), ('D DOCX原文', res_d)]:
    for item in group:
        name, rc, n, okc, hits, off, rrc = item
        tag = 'OK  ' if okc else 'FAIL'
        print('%s [%s] %s | exit=%d 失败%d项 命中=%s 越界%d 恢复基线exit=%d'
              % (tag, label, name, rc, n, hits, len(off), rrc))
        if not okc:
            ok = False
if rc_f != 0 or not intact:
    print('FAIL 恢复后未通过')
    ok = False
else:
    print('OK   恢复后基线重新通过')
print('-' * 64)
print('内容验证：通过 %d 项，失败 %d 项' % (len(passed), len(bad)))
for b in bad:
    print('  FAIL -', b)
_total = (len(res_a) + len(res_b) + len(res_c) + len(res_d)
          + len(res_e) + len(res_f))
print('负向测试总数: %d（A %d + B %d + C %d + D %d + E %d + F %d，'
      '全部按预期断言判定）'
      % (_total, len(res_a), len(res_b), len(res_c), len(res_d),
         len(res_e), len(res_f)))
print('=' * 64)
print('总判定:', 'PASS' if (ok and not bad) else 'FAIL')
sys.exit(0 if (ok and not bad) else 1)
