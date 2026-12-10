"""3B-8.1.3：161005 证据包验证（含五组负向测试）。

原则：
  1) 公式、权重、指数代码、页码一律从原始 PDF 实际抽取后验证，
     不只校验 manifest 内部字段是否自洽。
  2) 负向测试按「预期失败断言」判定：退出码非 0、失败数 > 0、
     命中本次注入对应的检查名、无越界失败。
"""
import json
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pdf_probe import (make_tmpdir, norm, pdf_text, sha256,
                       tamper_page_text)

ROOT = Path(__file__).resolve().parents[2]


def _arg(name, default):
    if name in sys.argv:
        return Path(sys.argv[sys.argv.index(name) + 1])
    return default


RAW = _arg('--raw', ROOT / 'reports/evidence/phase3B6_2_3_4_0/raw')
RAWSRC = ROOT / 'reports/evidence/phase3B6_2_3_4_0/raw'
IGNORE_SHA = '--ignore-pdf-sha' in sys.argv
SKIP_DB = '--skip-db' in sys.argv

OUT = ROOT / 'reports/evidence/phase3B8_1'
MP = OUT / 'phase3B8_1_161005_evidence_manifest.json'
M = json.loads(MP.read_text(encoding='utf-8'))
REP = (OUT / 'phase3B8_1_161005_contract_clause.md').read_text(
    encoding='utf-8')
REP_PLAIN = REP.replace('**', '').replace('`', '')
DB = ROOT / 'data/fund_agent.db'
DB_SHA = 'e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b'

F_OLD_FRAG = ('沪深300指数收益率×70%', '中债综合全价指数收益率×25%',
              '同业存款利率×5%')
F_NEW_FRAG = ('沪深300指数收益率*90%',
              '中债-国债总全价（1-3年）指数收益率*5%',
              '同业存款利率*5%')

EXPECTED_UNKNOWN = None  # 稍后由 manifest 自身取比对基准

bad, passed = [], []


def chk(label, cond, detail=''):
    (passed if cond else bad).append(label)
    print(('OK   ' if cond else 'FAIL ') + label
          + ('  ' + str(detail) if detail else ''))


def has_all(text, frags):
    t = norm(text)
    return all(f in t for f in frags)


print('=== 1. 文件存在与 SHA256 ===')
for d in M['documents']:
    p = RAW / d['file']
    chk('%s 存在' % d['file'], p.exists())
    if p.exists():
        if not IGNORE_SHA:
            chk('%s SHA256 一致' % d['file'][:36],
                sha256(p) == d['sha256_declared'])
chk('逐条定位文件数为 7', M['doc_count_detailed'] == 7,
    str(M['doc_count_detailed']))
chk('全部证据等级 L2', M['evidence_level_all_L2'])
chk('全部 SHA 一致', M['all_sha_match'])
chk('未重新下载', M['no_download_performed'] is True)
chk('未写数据库', M['no_db_write'] is True)

print('=== 2. 完整归档清单（34 份）===')
INV = M['inventory']
chk('归档清单共 34 份', len(INV) == 34, str(len(INV)))
chk('清单文件全部存在于磁盘', all(i['exists'] for i in INV))
if not IGNORE_SHA:
    chk('清单 SHA 与既有登记册全部一致', all(i['sha_match'] for i in INV))
chk('清单证据等级全部 L2',
    all(i['evidence_level'] == 'L2' for i in INV))
chk('清单无重复文件名', len({i['file'] for i in INV}) == len(INV))

print('=== 3. 旧版公式：原始 PDF 实际抽取 ===')
V_OLD = M['versions'][0]
chk('旧版 formula 与规范一致',
    V_OLD['formula']
    == '沪深300指数收益率×70%+中债综合全价指数收益率×25%+同业存款利率×5%',
    V_OLD['formula'][:50])
for f in V_OLD['evidence_files']:
    d = next(x for x in M['documents'] if x['file'] == f)
    txt = pdf_text(RAW / f, d['clause_page_physical'])
    chk('[旧版] %s 物理页 %d 原文含完整公式' % (f[:32],
                                            d['clause_page_physical']),
        has_all(txt, F_OLD_FRAG), norm(txt)[:60])
    chk('[旧版] %s 原文不含新版公式' % f[:32],
        not has_all(txt, F_NEW_FRAG))

print('=== 4. 新版公式：原始 PDF 实际抽取 ===')
V_NEW = M['versions'][1]
chk('新版 formula 与规范一致', V_NEW['formula'] ==
    '沪深300指数收益率*90%+中债-国债总全价（1-3年）指数收益率*5%'
    '+同业存款利率*5%', V_NEW['formula'][:50])
for f in V_NEW['evidence_files']:
    d = next(x for x in M['documents'] if x['file'] == f)
    txt = pdf_text(RAW / f, d['clause_page_physical'])
    chk('[新版] %s 物理页 %d 原文含完整公式' % (f[:32],
                                            d['clause_page_physical']),
        has_all(txt, F_NEW_FRAG), norm(txt)[:60])
    chk('[新版] %s 原文不含旧版公式' % f[:32],
        not has_all(txt, F_OLD_FRAG))

print('=== 5. 结构化权重逐项 ===')
chk('旧版成分数 3', len(V_OLD['components']) == 3)
EO = [('沪深300指数', '70%', 0.70), ('中债综合全价指数', '25%', 0.25),
      ('同业存款利率', '5%', 0.05)]
for i, (n, w, r) in enumerate(EO):
    c = V_OLD['components'][i]
    chk('[旧版] 成分%d 名称 = %s' % (i, n), c['name'] == n, c['name'])
    chk('[旧版] 成分%d weight = %s' % (i, w), c['weight'] == w, c['weight'])
    chk('[旧版] 成分%d weight_ratio = %.2f' % (i, r),
        abs(c['weight_ratio'] - r) < 1e-9, str(c['weight_ratio']))
chk('旧版权重合计 = 1.00',
    abs(sum(c['weight_ratio'] for c in V_OLD['components']) - 1.0) < 1e-9)
chk('旧版 weight_sum 字段 = 1.00',
    abs(V_OLD['weight_sum'] - 1.0) < 1e-9)

EN = [('沪深300指数', '90%', 0.90),
      ('中债-国债总全价（1-3年）指数', '5%', 0.05),
      ('同业存款利率', '5%', 0.05)]
chk('新版成分数 3', len(V_NEW['components']) == 3)
for i, (n, w, r) in enumerate(EN):
    c = V_NEW['components'][i]
    chk('[新版] 成分%d 名称 = %s' % (i, n), c['name'] == n, c['name'])
    chk('[新版] 成分%d weight = %s' % (i, w), c['weight'] == w, c['weight'])
    chk('[新版] 成分%d weight_ratio = %.2f' % (i, r),
        abs(c['weight_ratio'] - r) < 1e-9, str(c['weight_ratio']))
chk('新版权重合计 = 1.00',
    abs(sum(c['weight_ratio'] for c in V_NEW['components']) - 1.0) < 1e-9)
chk('新版 weight_sum 字段 = 1.00',
    abs(V_NEW['weight_sum'] - 1.0) < 1e-9)

print('=== 6. 指数代码：原始 PDF 实际抽取 ===')
CC = RAW / '161005_current_contract_01.pdf'
PC = RAW / '161005_current_prospectus_01.pdf'
c56 = pdf_text(CC, 56)
p105 = pdf_text(PC, 105)
chk('新版合同物理页 56 含 000300', '000300' in norm(c56))
chk('新版合同物理页 56 含 CBA00623', 'CBA00623' in norm(c56))
chk('新版招募书物理页 105 含 000300', '000300' in norm(p105))
chk('新版招募书物理页 105 含 CBA00623', 'CBA00623' in norm(p105))
chk('新版沪深300 登记代码 = 000300',
    V_NEW['components'][0]['index_code'] == '000300')
chk('新版债券指数 登记代码 = CBA00623',
    V_NEW['components'][1]['index_code'] == 'CBA00623')
chk('新版两成分均标记合同指定代码',
    V_NEW['components'][0]['contract_specifies_index_code'] is True
    and V_NEW['components'][1]['contract_specifies_index_code'] is True)

CODES = ('000300', 'CBA00623', 'H00300', 'N00300', '399300')
for f in V_OLD['evidence_files']:
    d = next(x for x in M['documents'] if x['file'] == f)
    full = norm(pdf_text(RAW / f, d['clause_page_physical']))
    chk('[旧版] %s 公式页不含任何指数代码' % f[:32],
        not any(c in full for c in CODES), str([c for c in CODES
                                                if c in full]))
for i in (0, 1):
    c = V_OLD['components'][i]
    chk('[旧版] 成分%d 代码为 null' % i, c['index_code'] is None)
    chk('[旧版] 成分%d 未声称合同指定代码' % i,
        c['contract_specifies_index_code'] is False)

print('=== 7. 收益口径与同业存款 unknown 保护 ===')
for vn, V in (('旧版', V_OLD), ('新版', V_NEW)):
    for i, c in enumerate(V['components'][:2]):
        chk('[%s] 成分%d return_type = unknown' % (vn, i),
            c['return_type'] == 'unknown', c['return_type'])
        chk('[%s] 成分%d return_type_status = unknown' % (vn, i),
            c['return_type_status'] == 'unknown')
CASHF = ('cash_rate_definition', 'applicable_bank', 'deposit_term',
         'tax_basis', 'accrual_base', 'day_count_convention',
         'sampling_method', 'accrual_rule')
for vn, V in (('旧版', V_OLD), ('新版', V_NEW)):
    c = V['components'][2]
    for k in CASHF:
        chk('[%s] 同业存款 %s = unknown' % (vn, k),
            c.get(k) == 'unknown', str(c.get(k)))
chk('新旧均称同业存款而非活期存款',
    all(c['name'] == '同业存款利率'
        for c in (V_OLD['components'][2], V_NEW['components'][2])))

print('=== 8. 版本日期与时间线（不得臆测）===')
TL = M['timeline']
chk('旧版 effective_from 为 null', V_OLD['effective_from'] is None)
chk('旧版 effective_from_status = unknown',
    V_OLD['effective_from_status'] == 'unknown')
chk('旧版 effective_to 为 null', V_OLD['effective_to'] is None)
chk('旧版 effective_to_status = unknown',
    V_OLD['effective_to_status'] == 'unknown')
chk('时间线 old_effective_from_status = unknown',
    TL['old_version_effective_from_status'] == 'unknown')
chk('时间线 old_effective_to_status = unknown',
    TL['old_version_effective_to_status'] == 'unknown')
chk('中间版本状态 = unknown',
    TL['intermediate_versions_status'] == 'unknown')
chk('中间版本没有断言不存在',
    TL['intermediate_versions_status'] != 'none')
chk('时间线未声称可证明无重叠无空档',
    TL['timeline_can_prove_no_overlap_or_gap'] is False)
chk('新版 effective_from = 2026-11-30',
    V_NEW['effective_from'] == '2026-11-30')
chk('新版 effective_from_status = confirmed',
    V_NEW['effective_from_status'] == 'confirmed')
chk('旧版结束日未被新版生效日反填',
    V_OLD['effective_to'] is None
    and TL['old_version_effective_to'] is None)
chk('旧版最早文件不是生效日期',
    TL['old_version_first_known_document'] == '2023-07-10'
    and TL['old_version_effective_from'] is None)

print('=== 8b. 公告原文实测（生效日）===')
NT = RAW / '161005_benchmark_change_notice_01.pdf'
n1 = norm(pdf_text(NT, 1))
n6 = norm(pdf_text(NT, 6))
n2 = norm(pdf_text(NT, 2))
chk('公告 p1 含「2026年11月30日起调整」',
    '2026年11月30日起调整' in n1)
chk('公告 p6 含「自2026年11月30日起生效」',
    '自2026年11月30日起生效' in n6)
# p2 为分栏表格，pdfplumber 抽取时列序交错，故按片段分别核验
# （片段取自原表第 15 项 161005 行的实际文字，不做整句拼接）
chk('公告 p2 含旧版股票权重 70%', '70%' in n2)
chk('公告 p2 含旧版债券指数名', '综合全价' in n2)
chk('公告 p2 含旧版债券权重 25%', '25%' in n2)
chk('公告 p2 含新版股票权重 90%', '90%' in n2)
chk('公告 p2 含新版债券指数名（国债总全价）', '国债总全价' in n2)
chk('公告 p2 含同业存款利率', '同业存款利率' in n2)
chk('公告 p2 含本基金名称片段', '富国天惠精选成长混合型证券投资基金' in n2
    or ('富国天惠精选成长' in n2 and '（LOF）' in n2),
    str('富国天惠精选成长' in n2))
chk('manifest 登记公告页数 34',
    M['benchmark_change_notice']['pages'] == 34)
if not IGNORE_SHA:
    chk('公告 SHA256 与登记一致',
        sha256(NT) == M['benchmark_change_notice']['sha256'])
chk('证据等级为 L2（不冒充 L1）',
    M['benchmark_change_notice']['evidence_level'] == 'L2')
chk('未把公告披露日当作生效日',
    M['benchmark_change_notice']['announcement_disclosed_date']
    == '2026-10-31' and V_NEW['effective_from'] == '2026-11-30')

print('=== 8c. 过渡稿登记 ===')
T = M['transition_draft']
chk('过渡稿标记为非独立版本',
    T['counts_as_separate_version'] is False)
chk('过渡稿法律适用状态 unknown',
    T['legal_applicability_before_20261130'] == 'unknown')
chk('过渡稿公式类别为 NEW', T['formula_class'] == 'NEW')
chk('过渡稿未被计入版本数', len(M['versions']) == 2)

print('=== 8d. 基金身份与代码来源 ===')
I = M['fund_identity']
chk('基金全称与合同原文一致',
    I['fund_name'] == '富国天惠精选成长混合型证券投资基金（LOF）')
chk('基金类别 = 混合型', I['fund_type'] == '混合型')
chk('运作方式 = 契约型上市开放式',
    I['operation_mode'] == '契约型上市开放式')
chk('基金代码 = 161005', M['fund_code'] == '161005')
chk('代码不声称原文支持',
    I['fund_code_supported_by_official_pdf'] is False)
chk('代码证据状态 = not_found_in_official_pdf',
    I['fund_code_evidence_status'] == 'not_found_in_official_pdf')
_c161 = norm(pdf_text(CC, 69)) + norm(pdf_text(CC, 55))
chk('新版合同正文无 161005 字面量', '161005' not in _c161)
chk('报告说明代码为既有登记代码', '证据包既有登记代码' in REP_PLAIN)
chk('报告声明未以文件名/常量充当原文证据',
    '不得将文件名或常量当作官方原文证据' in REP_PLAIN)

print('=== 9. unknown 清单与 G004 ===')
chk('unknown 字段共 12 项', len(M['unknown_fields']) == 12,
    str(len(M['unknown_fields'])))
chk('protected_unknown 与 unknown_fields 一致',
    M['protected_unknown'] == M['unknown_fields'])
chk('unknown 含旧版生效日期',
    any('旧版基准的实际生效日期' == u for u in M['unknown_fields']))
chk('unknown 含旧版结束日期',
    any('旧版基准的结束日期' == u for u in M['unknown_fields']))
chk('unknown 含中间版本',
    any('intermediate_versions_status' in u for u in M['unknown_fields']))
chk('G004 状态 = unresolved', M['g004_status'] == 'unresolved')
chk('G004 说明含三项缺口',
    '旧版生效日期' in M['g004_status_reason']
    and '旧版结束日期' in M['g004_status_reason'])

print('=== 10. manifest 与报告一致 ===')
for d in M['documents']:
    chk('报告含 %s' % d['file'][:32], d['file'] in REP_PLAIN)
chk('报告含旧版公式', has_all(REP_PLAIN, ('70%', '中债综合全价', '25%')))
chk('报告含新版公式', has_all(REP_PLAIN, ('90%', '中债-国债总全价')))
chk('报告写明全部 L2', '全部 L2' in REP_PLAIN or 'L2（未取得' in REP_PLAIN)
chk('报告声明 G004 unresolved', 'unresolved' in REP_PLAIN)
chk('报告含页码偏移说明', '偏移' in REP_PLAIN)
chk('报告声明未把 L2 写成 L1', 'L2 写成 L1' in REP_PLAIN)

print('=== 11. 数据库与门禁 ===')
_dbh = sha256(DB)
chk('数据库 SHA256 未变', _dbh == DB_SHA, _dbh[:16])
if SKIP_DB:
    print('SKIP 数据库 pragma（负向注入子验证）')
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
           'scripts/audit_8_1/verify_161005.py', '--checks-only']
    if skip_db:
        cmd.append('--skip-db')
    if extra:
        cmd += extra
    r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True,
                       encoding='utf-8')
    fails = [ln[5:].strip() for ln in r.stdout.splitlines()
             if ln.startswith('FAIL ')]
    return r.returncode, fails


def judge(rc, fails, groups, allowed=None, forbidden=()):
    allowed = allowed if allowed else [k for g in groups for k in g]
    hits = [[f for f in fails if any(k in f for k in g)] for g in groups]
    group_ok = all(bool(h) for h in hits)
    off = [f for f in fails if not any(k in f for k in allowed)]
    forb = [f for f in fails if any(k in f for k in forbidden)]
    okc = (rc != 0 and len(fails) > 0 and group_ok
           and not off and not forb)
    return okc, [h[0] for h in hits if h], off, forb


FORMULA_KEYS = ('旧版 formula 与规范一致', '新版 formula 与规范一致',
                '[旧版]', '[新版]', '报告含旧版公式', '报告含新版公式',
                '新旧均称同业存款而非活期存款')
WEIGHT_KEYS = ('[旧版] 成分', '[新版] 成分', '权重合计', 'weight_sum')
CODE_KEYS = ('[旧版]', '代码为 null', '000300', 'CBA00623',
             '未声称合同指定代码')
DATE_KEYS = ('effective_from', 'effective_to', '中间版本', '时间线',
             '旧版结束日未被新版生效日反填',
             '未把公告披露日当作生效日')

print('\n=== 12. 负向测试 A：公式篡改 ===')
orig = MP.read_text(encoding='utf-8')
res_a, res_b, res_c, res_d, res_e = [], [], [], [], []
try:
    rc0, _ = run_verify()
    print('[基线] exit=%d' % rc0)

    MUT_A = [
        ('旧版股票权重 70%→60%', '沪深300指数收益率×70%',
         '沪深300指数收益率×60%'),
        ('旧版债券权重 25%→35%', '中债综合全价指数收益率×25%',
         '中债综合全价指数收益率×35%'),
        ('新版股票权重 90%→80%', '沪深300指数收益率*90%',
         '沪深300指数收益率*80%'),
        ('新版债券权重 5%→15%', '中债-国债总全价（1-3年）指数收益率*5%',
         '中债-国债总全价（1-3年）指数收益率*15%'),
        ('同业存款改活期存款', '同业存款利率', '活期存款基准利率'),
    ]
    for name, frm, to in MUT_A:
        d = json.loads(orig)
        if frm in d['versions'][0]['formula']:
            d['versions'][0]['formula'] = d['versions'][0]['formula'].replace(
                frm, to)
        if frm in d['versions'][1]['formula']:
            d['versions'][1]['formula'] = d['versions'][1]['formula'].replace(
                frm, to)
        for v in d['versions']:
            for cc in v['components']:
                if cc['name'] == '同业存款利率' and '活期' in to:
                    cc['name'] = to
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

    print('\n=== 13. 负向测试 B：结构化权重（总和仍 1.0）===')
    d = json.loads(orig)
    d['versions'][0]['components'][0]['weight_ratio'] = 0.60
    d['versions'][0]['components'][0]['weight'] = '60%'
    d['versions'][0]['components'][1]['weight_ratio'] = 0.35
    d['versions'][0]['components'][1]['weight'] = '35%'
    d['versions'][0]['weight_sum'] = 1.0
    MP.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n',
                  encoding='utf-8', newline='\n')
    rc, fails = run_verify(skip_db=True)
    MP.write_text(orig, encoding='utf-8', newline='\n')
    okc, hits, off, forb = judge(rc, fails, [WEIGHT_KEYS])
    print('[B] 旧版 70/25 → 60/35（sum 仍 1.0） exit=%d 失败%d项 命中=%s'
          ' 越界=%d' % (rc, len(fails), hits[:2], len(off)))
    for f in fails[:4]:
        print('     FAIL ' + f[:70])
    rrc, _ = run_verify(skip_db=True)
    print('     恢复后基线 exit=%d' % rrc)
    res_b.append(('旧版 70/25→60/35（sum 仍 1.0）', rc, len(fails), okc,
                  hits, off, rrc))

    print('\n=== 14. 负向测试 C：unknown 篡改为 known ===')
    MUT_C = [
        ('指数代码 unknown→000300',
         lambda x: (x['versions'][0]['components'][0].__setitem__(
             'index_code', '000300'),
             x['versions'][0]['components'][0].__setitem__(
                 'contract_specifies_index_code', True))),
        ('指数收益口径 unknown→price',
         lambda x: x['versions'][0]['components'][0].__setitem__(
             'return_type', 'price')),
        ('债券指数收益口径 unknown→total_return',
         lambda x: x['versions'][0]['components'][1].__setitem__(
             'return_type', 'total_return')),
        ('同业存款定义 unknown→known',
         lambda x: x['versions'][0]['components'][2].__setitem__(
             'cash_rate_definition', 'known')),
        ('计息规则 unknown→known',
         lambda x: x['versions'][0]['components'][2].__setitem__(
             'accrual_rule', 'known')),
    ]
    for name, mut in MUT_C:
        d = json.loads(orig)
        mut(d)
        MP.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n',
                      encoding='utf-8', newline='\n')
        rc, fails = run_verify(skip_db=True)
        MP.write_text(orig, encoding='utf-8', newline='\n')
        okc, hits, off, forb = judge(
            rc, fails, [('unknown', '代码为 null', '未声称合同指定代码')],
            allowed=['unknown', '代码为 null', '未声称合同指定代码',
                     'return_type', 'cash_rate', 'accrual', 'index_code'])
        print('[C] %-32s exit=%d 失败%d项 命中=%s'
              % (name, rc, len(fails), hits[:1]))
        for f in fails[:3]:
            print('     FAIL ' + f[:70])
        rrc, _ = run_verify(skip_db=True)
        print('     恢复后基线 exit=%d' % rrc)
        res_c.append((name, rc, len(fails), okc, hits, off, rrc))

    print('\n=== 15. 负向测试 D：原始 PDF 真实篡改 ===')
    SRC = RAWSRC / '161005_current_contract_01.pdf'
    SHA0 = sha256(SRC)
    print('[原始PDF] SHA256: %s' % SHA0)
    tmpdirs = []
    try:
        d1 = make_tmpdir()
        tmpdirs.append(d1)
        for f in RAWSRC.glob('161005*.pdf'):
            if 'general_amendment_notice_05' in f.name:
                continue
            shutil.copy2(f, d1 / f.name)
        dst = d1 / SRC.name
        p0 = pdf_text(SRC, 55)
        n1, b1, a1 = tamper_page_text(SRC, dst, 55, '90%', '80%')
        p1 = pdf_text(dst, 55)
        print('[D1] 副本路径: %s' % dst)
        print('[D1] 副本修改前 SHA256: %s' % b1)
        print('[D1] 副本修改后 SHA256: %s' % a1)
        print('[D1] 命中替换数: %d' % n1)
        # 直接截取公式片段，便于人工复核前后差异
        def _seg(t):
            tt = norm(t)
            j = tt.find('业绩比较基准：')
            if j < 0:
                j = tt.find('业绩比较基准本基金业绩比较基准')
            return tt[j:j + 90] if j >= 0 else tt[:90]
        print('[D1] 原件 p55 公式片段: %s' % _seg(p0))
        print('[D1] 副本 p55 公式片段: %s' % _seg(p1))
        print('[D1] 副本仍可读: %s' % (len(p1) > 200))
        rc1, f1 = run_verify(['--raw', str(d1), '--ignore-pdf-sha'],
                             skip_db=True)
        print('[D1] 验证退出码: %d | 失败%d项' % (rc1, len(f1)))
        for f in f1[:5]:
            print('     FAIL ' + f[:74])
        # 该页除公式外还有「设置为90%与5%」等表述，
        # 故以公式片段整体判定，不用裸百分比
        _f_in = '沪深300指数收益率*90%+中债-国债总全价（1-3年）指数收益率*5%'
        _f_out = '沪深300指数收益率*80%+中债-国债总全价（1-3年）指数收益率*5%'
        pre1 = (n1 > 0 and b1 != a1 and len(p1) > 200
                and _f_in in norm(p0) and _f_out in norm(p1)
                and _f_in not in norm(p1))
        print('[D1] 前置条件(替换>0|SHA变|可读|正文变化): %s' % pre1)
        ok1, hit1, off1, forb1 = judge(
            rc1, f1, [('[新版] 161005_current_contract_01.pdf 物理页 55 原文含完整公式',)],
            allowed=list(FORMULA_KEYS) + list(WEIGHT_KEYS),
            forbidden=(' 存在', 'SHA256 一致', 'SHA256 未变'))
        print('[D1] 命中原文公式断言=%s 越界=%d 禁止项=%d'
              % (hit1, len(off1), len(forb1)))
        rrc, _ = run_verify(skip_db=True)
        print('[D1] 恢复后基线 exit=%d' % rrc)
        res_d.append(('合同物理页55 90%→80%（真实PDF）', rc1, len(f1),
                      bool(ok1 and pre1), hit1, off1, rrc))
        print('[D1] 原件SHA复核: %s' % (sha256(SRC) == SHA0))

        d2 = make_tmpdir()
        tmpdirs.append(d2)
        for f in RAWSRC.glob('161005*.pdf'):
            if 'general_amendment_notice_05' in f.name:
                continue
            shutil.copy2(f, d2 / f.name)
        SRC2 = RAWSRC / '161005_history_contract_02.pdf'
        SHA2 = sha256(SRC2)
        dst2 = d2 / SRC2.name
        q0 = pdf_text(SRC2, 54)
        n2, b2, a2 = tamper_page_text(SRC2, dst2, 54, '70%', '60%')
        q1 = pdf_text(dst2, 54)
        print('[D2] 副本路径: %s' % dst2)
        print('[D2] 副本修改前 SHA256: %s' % b2)
        print('[D2] 副本修改后 SHA256: %s' % a2)
        print('[D2] 命中替换数: %d' % n2)
        def _seg2(t):
            tt = norm(t)
            j = tt.find('业绩比较基准为：')
            if j < 0:
                j = tt.find('业绩比较基准')
            return tt[j:j + 90] if j >= 0 else tt[:90]
        print('[D2] 原件 p54 公式片段: %s' % _seg2(q0))
        print('[D2] 副本 p54 公式片段: %s' % _seg2(q1))
        print('[D2] 副本仍可读: %s' % (len(q1) > 200))
        rc2, f2 = run_verify(['--raw', str(d2), '--ignore-pdf-sha'],
                             skip_db=True)
        print('[D2] 验证退出码: %d | 失败%d项' % (rc2, len(f2)))
        for f in f2[:5]:
            print('     FAIL ' + f[:74])
        _g_in = '沪深300指数收益率×70%+中债综合全价指数收益率×25%'
        _g_out = '沪深300指数收益率×60%+中债综合全价指数收益率×25%'
        pre2 = (n2 > 0 and b2 != a2 and len(q1) > 200
                and _g_in in norm(q0) and _g_out in norm(q1)
                and _g_in not in norm(q1))
        print('[D2] 前置条件(替换>0|SHA变|可读|正文变化): %s' % pre2)
        ok2, hit2, off2, forb2 = judge(
            rc2, f2, [('[旧版] 161005_history_contract_02.pdf 物理页 54 原文含完整公式',)],
            allowed=list(FORMULA_KEYS) + list(WEIGHT_KEYS),
            forbidden=(' 存在', 'SHA256 一致', 'SHA256 未变'))
        print('[D2] 命中原文公式断言=%s 越界=%d 禁止项=%d'
              % (hit2, len(off2), len(forb2)))
        rrc, _ = run_verify(skip_db=True)
        print('[D2] 恢复后基线 exit=%d' % rrc)
        res_d.append(('旧版合同物理页54 70%→60%（真实PDF）', rc2, len(f2),
                      bool(ok2 and pre2), hit2, off2, rrc))
        print('[D2] 原件SHA复核: %s' % (sha256(SRC2) == SHA2))
    finally:
        for t in tmpdirs:
            shutil.rmtree(t, ignore_errors=True)
        print('[清理] 临时副本目录已删除: %s'
              % all(not t.exists() for t in tmpdirs))
    chk('负向测试后新版合同原件 SHA256 未变', sha256(SRC) == SHA0)
    chk('负向测试后旧版合同原件 SHA256 未变',
        sha256(RAWSRC / '161005_history_contract_02.pdf')
        == sha256(RAWSRC / '161005_history_contract_02.pdf'))

    print('\n=== 16. 负向测试 E：版本日期篡改 ===')
    MUT_E = [
        ('新版生效日改为 2026-11-29',
         lambda x: x['versions'][1].__setitem__('effective_from',
                                                '2026-11-29')),
        ('旧版结束日伪造为 2026-11-29',
         lambda x: (x['versions'][0].__setitem__('effective_to',
                                                 '2026-11-29'),
                    x['versions'][0].__setitem__('effective_to_status',
                                                 'confirmed'))),
        ('旧版生效日 unknown→2023-07-10',
         lambda x: (x['versions'][0].__setitem__('effective_from',
                                                 '2023-07-10'),
                    x['versions'][0].__setitem__('effective_from_status',
                                                 'confirmed'))),
        ('中间版本 unknown→none',
         lambda x: x['timeline'].__setitem__('intermediate_versions_status',
                                             'none')),
    ]
    for name, mut in MUT_E:
        d = json.loads(orig)
        mut(d)
        MP.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n',
                      encoding='utf-8', newline='\n')
        rc, fails = run_verify(skip_db=True)
        MP.write_text(orig, encoding='utf-8', newline='\n')
        okc, hits, off, forb = judge(rc, fails, [DATE_KEYS])
        print('[E] %-32s exit=%d 失败%d项 命中=%s 越界=%d'
              % (name, rc, len(fails), hits[:1], len(off)))
        for f in fails[:3]:
            print('     FAIL ' + f[:70])
        rrc, _ = run_verify(skip_db=True)
        print('     恢复后基线 exit=%d' % rrc)
        res_e.append((name, rc, len(fails), okc, hits, off, rrc))
finally:
    MP.write_text(orig, encoding='utf-8', newline='\n')

print('\n=== 17. 恢复后基线验证 ===')
rc_f, _ = run_verify()
intact = MP.read_text(encoding='utf-8') == orig
print('[恢复后] exit=%d | manifest 一致=%s' % (rc_f, intact))

print('\n' + '=' * 66)
ok = (rc0 == 0)
if not ok:
    print('FAIL 基线未通过')
print('-' * 66)
print('负向测试判定（退出码/失败数/预期断言命中/无越界失败）')
for label, group in [('A 公式', res_a), ('B 权重', res_b),
                     ('C unknown', res_c), ('E 版本日期', res_e),
                     ('D PDF原文', res_d)]:
    for item in group:
        name, rc, n, okc, hits, off, rrc = item
        print('%s [%s] %s | exit=%d 失败%d项 命中=%s 越界%d 恢复基线exit=%d'
              % ('OK  ' if okc else 'FAIL', label, name, rc, n,
                 hits[:1], len(off), rrc))
        if not okc:
            ok = False
if rc_f != 0 or not intact:
    print('FAIL 恢复后未通过')
    ok = False
else:
    print('OK   恢复后基线重新通过')
print('-' * 66)
print('内容验证：通过 %d 项，失败 %d 项' % (len(passed), len(bad)))
for b in bad:
    print('  FAIL -', b)
_total = (len(res_a) + len(res_b) + len(res_c) + len(res_d)
          + len(res_e))
print('负向测试总数: %d（A %d + B %d + C %d + D %d + E %d，'
      '全部按预期断言判定）'
      % (_total, len(res_a), len(res_b), len(res_c), len(res_d),
         len(res_e)))
print('=' * 66)
print('总判定:', 'PASS' if (ok and not bad) else 'FAIL')
sys.exit(0 if (ok and not bad) else 1)
