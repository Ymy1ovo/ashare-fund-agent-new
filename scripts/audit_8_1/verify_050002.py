"""3B-8.1.2：050002 证据包验证（含四组负向测试）。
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

OUT = ROOT / 'reports/evidence/phase3B8_1'
MP = OUT / 'phase3B8_1_050002_evidence_manifest.json'
M = json.loads(MP.read_text(encoding='utf-8'))
REP = (OUT / 'phase3B8_1_050002_contract_clause.md').read_text(
    encoding='utf-8')
REP_PLAIN = REP.replace('**', '').replace('`', '')
DB = ROOT / 'data/fund_agent.db'
DB_SHA = 'e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b'
FORMULA = '95%的沪深300指数加5%的银行同业存款利率'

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

print('=== 5. 结构化权重逐项 ===')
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

print('=== 6. 四项 unknown 保护 ===')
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

print('=== 7. manifest 与报告一致 ===')
for d in M['documents']:
    chk('报告含 %s' % d['file'][:28], d['file'] in REP_PLAIN)
chk('报告含完整公式', FORMULA in REP_PLAIN)
chk('报告说明 DOCX 无 PDF 页码', 'DOCX' in REP_PLAIN and '段落' in REP_PLAIN)
chk('报告声明未重新下载', '是否重新下载文件' in REP_PLAIN)
chk('manifest 声明未下载', M['no_download_performed'] is True)
chk('manifest 声明未写库', M['no_db_write'] is True)

print('=== 8. 数据库与门禁 ===')
_dbh = sha256(DB)
chk('数据库 SHA256 未变', _dbh == DB_SHA, _dbh[:16])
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


def run_verify(extra=None):
    cmd = [str(ROOT / '.venv/Scripts/python.exe'),
           'scripts/audit_8_1/verify_050002.py', '--checks-only']
    if extra:
        cmd += extra
    r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True,
                       encoding='utf-8')
    return r.returncode, [ln for ln in r.stdout.splitlines()
                          if ln.startswith('FAIL')]


print('\n=== 9. 负向测试 A：manifest 公式篡改 ===')
orig = MP.read_text(encoding='utf-8')
res_a, res_b, res_c, res_d = [], [], [], []
try:
    rc0, _ = run_verify()
    print('[基线] exit=%d' % rc0)

    MUT_A = [
        ('95% 改为 90%',
         'M["versions"][0]["components"][0]["weight"] = "90%"'),
        ('5% 改为 10%',
         'M["versions"][0]["components"][1]["weight"] = "10%"'),
        ('公式改活期存款',
         'M["formula_canonical"] = '
         '"95%的沪深300指数加5%的活期存款基准利率"'),
    ]
    for name, mut in MUT_A:
        d = json.loads(orig)
        exec(mut, {'M': d})
        MP.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n',
                      encoding='utf-8', newline='\n')
        rc, fails = run_verify()
        MP.write_text(orig, encoding='utf-8', newline='\n')
        print('[A] %-24s exit=%d 失败%d项' % (name, rc, len(fails)))
        for f in fails[:2]:
            print('     ' + f.strip()[:72])
        res_a.append((name, rc, len(fails)))

    print('\n=== 10. 负向测试 B：结构化权重 95/5 -> 90/10 ===')
    d = json.loads(orig)
    d['versions'][0]['components'][0]['weight_ratio'] = 0.90
    d['versions'][0]['components'][0]['weight'] = '90%'
    d['versions'][0]['components'][1]['weight_ratio'] = 0.10
    d['versions'][0]['components'][1]['weight'] = '10%'
    d['weight_sum'] = 1.0
    MP.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n',
                  encoding='utf-8', newline='\n')
    rc, fails = run_verify()
    MP.write_text(orig, encoding='utf-8', newline='\n')
    print('[B] 95/5 -> 90/10（sum 仍 1.0） exit=%d 失败%d项'
          % (rc, len(fails)))
    for f in fails[:3]:
        print('     ' + f.strip()[:72])
    res_b.append(('95/5 -> 90/10（sum 仍 1.0）', rc, len(fails)))

    print('\n=== 11. 负向测试 C：unknown 篡改为 known ===')
    MUT_C = [
        ('指数代码 unknown -> 000300',
         'M["versions"][0]["components"][0]["index_code"] = "000300"\n'
         'M["versions"][0]["components"][0]["index_code_status"] = "known"'),
        ('指数收益口径 unknown -> price',
         'M["versions"][0]["components"][0]["return_type"] = "price"'),
        ('同业存款定义 unknown -> known',
         'M["versions"][0]["components"][1]["cash_rate_definition"] = "known"'),
        ('计息规则 unknown -> known',
         'M["versions"][0]["components"][1]["cash_rate_accrual_rule"] = "known"'),
    ]
    for name, mut in MUT_C:
        d = json.loads(orig)
        exec(mut, {'M': d})
        MP.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n',
                      encoding='utf-8', newline='\n')
        rc, fails = run_verify()
        MP.write_text(orig, encoding='utf-8', newline='\n')
        print('[C] %-28s exit=%d 失败%d项' % (name, rc, len(fails)))
        for f in fails[:2]:
            print('     ' + f.strip()[:72])
        res_c.append((name, rc, len(fails)))
finally:
    MP.write_text(orig, encoding='utf-8', newline='\n')

print('\n=== 12. 负向测试 D：DOCX 原文真实篡改 ===')
SRC_C = RAWSRC / '050002_current_contract_01.docx'
SRC_P = RAWSRC / '050002_current_prospectus_01.docx'
SHA_C0, SHA_P0 = sha256(SRC_C), sha256(SRC_P)
print('[原始DOCX] 合同 SHA256: %s' % SHA_C0)
print('[原始DOCX] 招募书01 SHA256: %s' % SHA_P0)
tmpdirs = []
try:
    # D1 合同 95% -> 90%
    d1 = make_tmpdir()
    tmpdirs.append(d1)
    for f in RAWSRC.glob('050002*.docx'):
        shutil.copy2(f, d1 / f.name)
    dst1 = d1 / SRC_C.name
    n1, b1, a1 = tamper_docx(SRC_C, dst1, '95%', '90%')
    print('[D1] 副本路径: %s' % dst1)
    print('[D1] 副本修改前 SHA256: %s' % b1)
    print('[D1] 副本修改后 SHA256: %s' % a1)
    print('[D1] 命中替换数: %d' % n1)
    print('[D1] 原件 586: %s' % paragraphs(SRC_C)[586][:56])
    print('[D1] 副本 586: %s' % paragraphs(dst1)[586][:56])
    print('[D1] 副本仍可读: %s' % (len(paragraphs(dst1)) > 500))
    rc1, f1 = run_verify(['--raw', str(d1), '--ignore-docx-sha'])
    print('[D1] 验证退出码: %d | 失败%d项' % (rc1, len(f1)))
    for f in f1[:4]:
        print('     ' + f.strip()[:74])
    res_d.append(('合同 95%->90%（真实DOCX）', rc1, len(f1)))

    # D2 招募书 5% -> 10%
    d2 = make_tmpdir()
    tmpdirs.append(d2)
    for f in RAWSRC.glob('050002*.docx'):
        shutil.copy2(f, d2 / f.name)
    dst2 = d2 / SRC_P.name
    n2, b2, a2 = tamper_docx(SRC_P, dst2, '5%的银行同业存款利率',
                             '10%的银行同业存款利率')
    print('[D2] 副本路径: %s' % dst2)
    print('[D2] 副本修改前 SHA256: %s' % b2)
    print('[D2] 副本修改后 SHA256: %s' % a2)
    print('[D2] 命中替换数: %d' % n2)
    _i = M['documents'][1]['para_index']
    print('[D2] 原件 段落%d: %s' % (_i, paragraphs(SRC_P)[_i][:56]))
    print('[D2] 副本 段落%d: %s' % (_i, paragraphs(dst2)[_i][:56]))
    rc2, f2 = run_verify(['--raw', str(d2), '--ignore-docx-sha'])
    print('[D2] 验证退出码: %d | 失败%d项' % (rc2, len(f2)))
    for f in f2[:4]:
        print('     ' + f.strip()[:74])
    res_d.append(('招募书 5%->10%（真实DOCX）', rc2, len(f2)))
finally:
    for t in tmpdirs:
        shutil.rmtree(t, ignore_errors=True)
    print('[清理] 临时副本目录已删除: %s'
          % all(not t.exists() for t in tmpdirs))

chk('负向测试后合同原件 SHA256 未变', sha256(SRC_C) == SHA_C0,
    sha256(SRC_C)[:16])
chk('负向测试后招募书原件 SHA256 未变', sha256(SRC_P) == SHA_P0,
    sha256(SRC_P)[:16])

print('\n=== 13. 恢复后基线验证 ===')
rc_f, _ = run_verify()
intact = MP.read_text(encoding='utf-8') == orig
print('[恢复后] exit=%d | manifest 一致=%s' % (rc_f, intact))

print('\n' + '=' * 64)
ok = (rc0 == 0)
if not ok:
    print('FAIL 基线未通过')
for label, group in [('A 公式', res_a), ('B 权重', res_b),
                     ('C unknown', res_c), ('D DOCX原文', res_d)]:
    for item in group:
        name, rc, n = item[0], item[1], item[2]
        if rc == 0:
            print('FAIL [%s] 注入「%s」未被识别' % (label, name))
            ok = False
        else:
            print('OK   [%s] 注入「%s」被识别（%d 项失败）'
                  % (label, name, n))
if rc_f != 0 or not intact:
    print('FAIL 恢复后未通过')
    ok = False
else:
    print('OK   恢复后基线重新通过')
print('=' * 64)
print('通过 %d 项，失败 %d 项' % (len(passed), len(bad)))
for b in bad:
    print('  FAIL -', b)
_total = len(res_a) + len(res_b) + len(res_c) + len(res_d)
print('负向测试总数: %d（A %d + B %d + C %d + D %d）'
      % (_total, len(res_a), len(res_b), len(res_c), len(res_d)))
print('总判定:', 'PASS' if (ok and not bad) else 'FAIL')
sys.exit(0 if (ok and not bad) else 1)
