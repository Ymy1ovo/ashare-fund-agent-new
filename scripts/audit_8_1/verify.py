"""3B-8.1.1：001938 证据包验证。
关键原则：公式、权重、日期必须从原始 PDF 实际抽取后验证，
不得只校验 manifest 中预先写入的字段。
"""
import hashlib
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pdfplumber

ROOT = Path(__file__).resolve().parents[2]
def _arg(name, default):
    if name in sys.argv:
        return Path(sys.argv[sys.argv.index(name) + 1])
    return default


# 允许负向测试把 PDF 输入切换到临时副本目录
RAW4 = _arg('--raw4', ROOT / 'reports/evidence/phase3B6_2_3_4_4_0/raw')
RAW2 = _arg('--raw2', ROOT / 'reports/evidence/phase3B6_2_3_4_2_0/raw')
IGNORE_SHA = '--ignore-pdf-sha' in sys.argv

# 原件目录（负向测试切到副本时，此处仍指向真实原件，用于校验未被修改）
RAW4SRC = ROOT / 'reports/evidence/phase3B6_2_3_4_4_0/raw'
RAW2SRC = ROOT / 'reports/evidence/phase3B6_2_3_4_2_0/raw'
OUT = ROOT / 'reports/evidence/phase3B8_1'
MP = OUT / 'phase3B8_1_001938_evidence_manifest.json'
M = json.loads(MP.read_text(encoding='utf-8'))
REP = (OUT / 'phase3B8_1_001938_contract_clause.md').read_text(
    encoding='utf-8')
REP_PLAIN = REP.replace('**', '').replace('`', '')
DB = ROOT / 'data/fund_agent.db'
DB_SHA = 'e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b'

bad, passed = [], []


def chk(label, cond, detail=''):
    (passed if cond else bad).append(label)
    print(('OK   ' if cond else 'FAIL ') + label
          + ('  ' + str(detail) if detail else ''))


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


sys.path.insert(0, str(Path(__file__).resolve().parent))
from pdf_probe import pdf_text


def page_text(base, fn, pno):
    """实际从 PDF 指定页抽取文本；失败返回空串。"""
    p = base / fn
    if not p.exists():
        return ''
    try:
        with pdfplumber.open(str(p)) as pdf:
            if pno > len(pdf.pages):
                return ''
            return pdf.pages[pno - 1].extract_text() or ''
    except Exception:
        return ''


def norm(t):
    return t.replace(' ', '').replace('\u3000', '').replace('\n', '')


print('=== 1. 文件存在与 SHA256 ===')
for d in M['documents']:
    _base = RAW2 if d.get('raw_dir') == 'RAW2' else RAW4
    p = _base / d['file']
    chk('%s 存在' % d['file'], p.exists())
    if p.exists() and not IGNORE_SHA:
        chk('%s SHA256 一致' % d['file'][:34],
            sha(p) == d['sha256_declared'], sha(p)[:12])
chk('文档数为 6', M['doc_count'] == 6, str(M['doc_count']))
chk('全部 SHA 一致', M['all_sha_match'])
chk('全部为 L1', M['evidence_level_all_L1'])
chk('全部为直接官方证据',
    all(d['is_direct_official'] for d in M['documents']))
_names = [d['file'] for d in M['documents']]
chk('五份原有文件全部保留',
    all(n in _names for n in (
        '001938_contract_20261130.pdf',
        '001938_prospectus_20261130.pdf',
        '001938_annual_report_2025.pdf',
        '001938_interim_report_2026.pdf',
        '001938_contract_20261030.pdf')))
chk('公告作为独立文件登记',
    '001938_benchmark_change_notice_01.pdf' in _names)

print('=== 2. 现行公式：PDF p51 原文实测 ===')
_t51 = page_text(RAW4, '001938_contract_20261130.pdf', 51)
_n51 = norm(_t51)
chk('合同 p51 可抽取文本', len(_t51) > 100, '%d字' % len(_t51))
chk('合同 p51 含「业绩比较基准」', '业绩比较基准' in _t51)
chk('合同 p51 含「中证800指数收益率」', '中证800指数收益率' in _n51)
chk('合同 p51 含「90%」', '90%' in _n51)
chk('合同 p51 含「中证综合债指数收益率」', '中证综合债指数收益率' in _n51)
chk('合同 p51 含「10%」', '10%' in _n51)
chk('合同 p51 完整公式可还原',
    '中证800指数收益率*90%+中证综合债指数收益率*10%' in _n51)

_t54 = page_text(RAW4, '001938_prospectus_20261130.pdf', 54)
_n54 = norm(_t54)
chk('招募书 p54 可抽取文本', len(_t54) > 100, '%d字' % len(_t54))
chk('招募书 p54 含「中证800指数收益率」', '中证800指数收益率' in _n54)
chk('招募书 p54 含「90%」', '90%' in _n54)
chk('招募书 p54 含「中证综合债指数收益率」', '中证综合债指数收益率' in _n54)
chk('招募书 p54 含「10%」', '10%' in _n54)
chk('现行合同与招募书公式相互印证',
    '中证800指数收益率*90%+中证综合债指数收益率*10%' in _n54)

print('=== 3. 旧版公式：PDF 原文实测 ===')
_t8 = page_text(RAW4, '001938_annual_report_2025.pdf', 8)
_n8 = norm(_t8)
chk('年报 p8 可抽取文本', len(_t8) > 100, '%d字' % len(_t8))
chk('年报 p8 含「中证500指数收益率」', '中证500指数收益率' in _n8)
chk('年报 p8 含「90%」', '90%' in _n8)
chk('年报 p8 含「中证综合债券指数收益率」', '中证综合债券指数收益率' in _n8)
chk('年报 p8 含「10%」', '10%' in _n8)
chk('年报 p8 完整旧版公式可还原',
    '中证500指数收益率*90%+中证综合债券指数收益率*10%' in _n8)

_t7 = page_text(RAW4, '001938_interim_report_2026.pdf', 7)
_n7 = norm(_t7)
chk('中报 p7 可抽取文本', len(_t7) > 100, '%d字' % len(_t7))
chk('中报 p7 含「中证500指数收益率」', '中证500指数收益率' in _n7)
chk('中报 p7 含「90%」', '90%' in _n7)
chk('中报 p7 含「中证综合债券指数收益率」', '中证综合债券指数收益率' in _n7)
chk('中报 p7 含「10%」', '10%' in _n7)
chk('旧版年报与中报公式相互印证',
    '中证500指数收益率*90%+中证综合债券指数收益率*10%' in _n7)

print('=== 4. 2026-10-30 合同：PDF p51 实测 ===')
_t1030 = page_text(RAW4, '001938_contract_20261030.pdf', 51)
_n1030 = norm(_t1030)
chk('1030 合同 p51 可抽取文本', len(_t1030) > 100, '%d字' % len(_t1030))
chk('1030 合同 p51 已含新公式',
    '中证800指数收益率*90%+中证综合债指数收益率*10%' in _n1030)
chk('1030 合同 p51 不含旧版公式',
    '中证500指数收益率*90%' not in _n1030)

print('=== 5. 公告：生效日与段落 PDF 实测 ===')
_t5 = page_text(RAW2, '001938_benchmark_change_notice_01.pdf', 5)
_n5 = norm(_t5)
chk('公告 p5 可抽取文本', len(_t5) > 100, '%d字' % len(_t5))
chk('公告 p5 含「自2026年11月30日起生效」',
    '自2026年11月30日起生效' in _n5)
chk('公告 p5 含「基金合同」', '基金合同' in _n5)

_t12 = page_text(RAW2, '001938_benchmark_change_notice_01.pdf', 12)
_n12 = norm(_t12)
chk('公告 p12 可抽取文本', len(_t12) > 100, '%d字' % len(_t12))
chk('公告 p12 含「时代先锋」', '时代先锋' in _n12)
chk('公告 p12 含「由中证500指数更换为中证800指数」',
    '由中证500指数更换为中证800指数' in _n12)
chk('公告 p12 不含生效日期（实证）',
    '生效' not in _n12 and '11月30' not in _n12,
    'p12 无生效表述，符合预期')

_t1 = page_text(RAW2, '001938_benchmark_change_notice_01.pdf', 1)
chk('公告 p1 含全局生效日宣告',
    '自2026年11月30日起调整' in norm(_t1))

print('=== 5.5 manifest 公式必须能在 PDF 原文中定位 ===')
# 关键交叉验证：manifest 记录的公式若与 PDF 实际原文不符，必须失败。
# 这保证「结论可追溯到具体文件与页码」，也防止 manifest 被篡改。
chk('现行公式可在合同 p51 原文中定位',
    norm(M['versions'][1]['formula']) in _n51,
    M['versions'][1]['formula'])
chk('现行公式可在招募书 p54 原文中定位',
    norm(M['versions'][1]['formula']) in _n54,
    M['versions'][1]['formula'])
chk('现行公式须同时出现在两份文件',
    norm(M['versions'][1]['formula']) in _n51
    and norm(M['versions'][1]['formula']) in _n54)
chk('旧版公式可在年报 p8 原文中定位',
    norm(M['versions'][0]['formula']) in _n8,
    M['versions'][0]['formula'])
chk('旧版公式可在中报 p7 原文中定位',
    norm(M['versions'][0]['formula']) in _n7,
    M['versions'][0]['formula'])
chk('旧版公式须同时出现在两份文件',
    norm(M['versions'][0]['formula']) in _n8
    and norm(M['versions'][0]['formula']) in _n7)

print('=== 6. 版本与权重（manifest 与 PDF 交叉）===')
cur, old = M['versions'][1], M['versions'][0]
chk('现行权重合计 1.0', abs(cur['weight_sum'] - 1.0) < 1e-9)
chk('旧版权重合计 1.0', abs(old['weight_sum'] - 1.0) < 1e-9)
chk('现行股票代码 000906',
    cur['components'][0]['index_code'] == '000906')
chk('现行债券代码 H11009',
    cur['components'][1]['index_code'] == 'H11009')
chk('旧版股票代码 000905',
    old['components'][0]['index_code'] == '000905')
chk('旧版债券代码仍 unknown',
    old['components'][1]['index_code'] is None)
chk('现行生效日 2026-11-30', cur['effective_from'] == '2026-11-30')
chk('现行生效日绑定到公告文件',
    cur.get('effective_from_evidence_file')
    == '001938_benchmark_change_notice_01.pdf')
chk('现行生效日绑定到公告 p5',
    cur.get('effective_from_evidence_page') == 5)
chk('现行生效日证据类型为官方原文直接支持',
    cur.get('effective_from_evidence_type') == '官方原文直接支持')
chk('旧版生效日 unknown', old['effective_from'] is None)
chk('旧版结束日 null', old['effective_to'] is None)

print('=== 6.5 结构化权重逐项与原文交叉验证 ===')
# 现行版：股票 0.90、债券 0.10，必须分别对应原文 90% / 10%
_c = M['versions'][1]['components']
chk('现行股票成分 weight_ratio = 0.90',
    abs(_c[0]['weight_ratio'] - 0.90) < 1e-9, str(_c[0]['weight_ratio']))
chk('现行股票成分 weight 文本为 90%',
    _c[0]['weight'].replace(' ', '') == '90%', _c[0]['weight'])
chk('现行债券成分 weight_ratio = 0.10',
    abs(_c[1]['weight_ratio'] - 0.10) < 1e-9, str(_c[1]['weight_ratio']))
chk('现行债券成分 weight 文本为 10%',
    _c[1]['weight'].replace(' ', '') == '10%', _c[1]['weight'])
chk('现行股票 0.90 与合同 p51 原文 90% 一致',
    abs(_c[0]['weight_ratio'] - 0.90) < 1e-9 and '90%' in _n51)
chk('现行债券 0.10 与合同 p51 原文 10% 一致',
    abs(_c[1]['weight_ratio'] - 0.10) < 1e-9 and '10%' in _n51)
chk('现行股票 0.90 与招募书 p54 原文 90% 一致',
    abs(_c[0]['weight_ratio'] - 0.90) < 1e-9 and '90%' in _n54)
chk('现行债券 0.10 与招募书 p54 原文 10% 一致',
    abs(_c[1]['weight_ratio'] - 0.10) < 1e-9 and '10%' in _n54)
chk('现行单项权重之和恰为 1.0',
    abs(sum(x['weight_ratio'] for x in _c) - 1.0) < 1e-9,
    str(sum(x['weight_ratio'] for x in _c)))

# 旧版：同样逐项
_o = M['versions'][0]['components']
chk('旧版股票成分 weight_ratio = 0.90',
    abs(_o[0]['weight_ratio'] - 0.90) < 1e-9, str(_o[0]['weight_ratio']))
chk('旧版股票成分 weight 文本为 90%',
    _o[0]['weight'].replace(' ', '') == '90%', _o[0]['weight'])
chk('旧版债券成分 weight_ratio = 0.10',
    abs(_o[1]['weight_ratio'] - 0.10) < 1e-9, str(_o[1]['weight_ratio']))
chk('旧版债券成分 weight 文本为 10%',
    _o[1]['weight'].replace(' ', '') == '10%', _o[1]['weight'])
chk('旧版股票 0.90 与年报 p8 原文 90% 一致',
    abs(_o[0]['weight_ratio'] - 0.90) < 1e-9 and '90%' in _n8)
chk('旧版债券 0.10 与年报 p8 原文 10% 一致',
    abs(_o[1]['weight_ratio'] - 0.10) < 1e-9 and '10%' in _n8)
chk('旧版股票 0.90 与中报 p7 原文 90% 一致',
    abs(_o[0]['weight_ratio'] - 0.90) < 1e-9 and '90%' in _n7)
chk('旧版债券 0.10 与中报 p7 原文 10% 一致',
    abs(_o[1]['weight_ratio'] - 0.10) < 1e-9 and '10%' in _n7)
chk('旧版单项权重之和恰为 1.0',
    abs(sum(x['weight_ratio'] for x in _o) - 1.0) < 1e-9,
    str(sum(x['weight_ratio'] for x in _o)))

print('=== 7. 页码与 unknown 保护 ===')
PG = {'001938_contract_20261130.pdf': 51,
      '001938_prospectus_20261130.pdf': 54,
      '001938_annual_report_2025.pdf': 8,
      '001938_interim_report_2026.pdf': 7,
      '001938_contract_20261030.pdf': 51,
      '001938_benchmark_change_notice_01.pdf': 5}
for d in M['documents']:
    chk('%s 页码为 %d' % (d['file'][:32], PG[d['file']]),
        d['pdf_page'] == PG[d['file']], str(d['pdf_page']))
chk('unknown 字段 7 项', len(M['unknown_fields']) == 7,
    str(len(M['unknown_fields'])))
chk('指数收益口径全部 unknown',
    all(x['return_type_confirmed'] == 'unknown' for x in M['indices']))
chk('合同未指定代码（全部）',
    all(x['contract_specifies_code'] is False for x in M['indices']))
chk('无官方映射文件',
    all(x['official_mapping_doc'] is False for x in M['indices']))
chk('未把 2026-10-30 当作生效日',
    '不得把 2026-10-30 当作新基准生效日' in REP_PLAIN)
chk('未把 2026-11-29 当事实',
    '2026-11-29' not in REP_PLAIN
    or all('不得' in ln for ln in REP_PLAIN.splitlines()
           if '2026-11-29' in ln))

print('=== 8. manifest 与报告一致 ===')
for d in M['documents']:
    chk('报告含 %s' % d['file'][:30], d['file'] in REP_PLAIN)
chk('报告含 p5 生效日引用', 'p5' in REP_PLAIN)
chk('报告区分 p12 段落与生效日',
    'p12 只说明' in REP_PLAIN or '不含任何生效日期表述' in REP_PLAIN)
chk('报告声明未重新下载', '是否重新下载文件' in REP_PLAIN)
chk('manifest 声明未下载', M['no_download_performed'] is True)
chk('manifest 声明未写库', M['no_db_write'] is True)

print('=== 9. 数据库与门禁 ===')
_dbh = sha(DB)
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


# ---------------------------------------------------------------- 负向测试
import shutil

from pdf_probe import (make_tmpdir, norm as pnorm, sha256 as psha,
                       tamper_page_text)


def run_verify(extra=None):
    cmd = [str(ROOT / '.venv/Scripts/python.exe'),
           'scripts/audit_8_1/verify.py', '--checks-only']
    if extra:
        cmd += extra
    r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True,
                       encoding='utf-8')
    return r.returncode, [ln for ln in r.stdout.splitlines()
                          if ln.startswith('FAIL')]


print('\n=== 10. 负向测试 A：manifest 字段篡改 ===')
orig = MP.read_text(encoding='utf-8')
results_m = []
try:
    rc0, _ = run_verify()
    print('[基线] exit=%d' % rc0)

    MUT = [
        ('现行公式中证800 -> 中证500',
         'M["versions"][1]["formula"] = '
         '"中证500指数收益率*90%+中证综合债指数收益率*10%"', '现行公式'),
        ('旧版生效日 unknown -> 2026-11-29',
         'M["versions"][0]["effective_from"] = "2026-11-29"', '旧版生效日'),
        ('公告生效日页码 5 -> 12',
         'M["versions"][1]["effective_from_evidence_page"] = 12', '公告 p5'),
        ('公告 SHA256 篡改',
         'M["documents"][5]["sha256_declared"] = "0" * 64', '公告 SHA256'),
    ]
    for name, mut, key in MUT:
        d = json.loads(orig)
        exec(mut, {'M': d})
        MP.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n',
                      encoding='utf-8', newline='\n')
        rc, fails = run_verify()
        MP.write_text(orig, encoding='utf-8', newline='\n')
        print('[注入] %-30s exit=%d 失败%d项' % (name, rc, len(fails)))
        for f in fails[:2]:
            print('        ' + f.strip()[:74])
        results_m.append((name, rc, len(fails)))
finally:
    MP.write_text(orig, encoding='utf-8', newline='\n')


print('\n=== 11. 负向测试 B：结构化权重 90/10 -> 80/20 ===')
results_w = []
try:
    d = json.loads(orig)
    d['versions'][1]['components'][0]['weight_ratio'] = 0.80
    d['versions'][1]['components'][0]['weight'] = '80%'
    d['versions'][1]['components'][1]['weight_ratio'] = 0.20
    d['versions'][1]['components'][1]['weight'] = '20%'
    d['versions'][1]['weight_sum'] = 1.0     # 总和仍为 1.0
    MP.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n',
                  encoding='utf-8', newline='\n')
    rc, fails = run_verify()
    MP.write_text(orig, encoding='utf-8', newline='\n')
    print('[注入] 现行权重 80/20（sum 仍 1.0） exit=%d 失败%d项'
          % (rc, len(fails)))
    for f in fails[:3]:
        print('        ' + f.strip()[:74])
    results_w.append(('现行权重 80/20（sum 仍 1.0）', rc, len(fails)))

    d = json.loads(orig)
    d['versions'][0]['components'][0]['weight_ratio'] = 0.80
    d['versions'][0]['components'][0]['weight'] = '80%'
    d['versions'][0]['components'][1]['weight_ratio'] = 0.20
    d['versions'][0]['components'][1]['weight'] = '20%'
    d['versions'][0]['weight_sum'] = 1.0
    MP.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n',
                  encoding='utf-8', newline='\n')
    rc, fails = run_verify()
    MP.write_text(orig, encoding='utf-8', newline='\n')
    print('[注入] 旧版权重 80/20（sum 仍 1.0） exit=%d 失败%d项'
          % (rc, len(fails)))
    for f in fails[:3]:
        print('        ' + f.strip()[:74])
    results_w.append(('旧版权重 80/20（sum 仍 1.0）', rc, len(fails)))
finally:
    MP.write_text(orig, encoding='utf-8', newline='\n')


print('\n=== 12. 负向测试 C：PDF 原文真实篡改 ===')
SRC_CONTRACT = RAW4SRC / '001938_contract_20261130.pdf'
SRC_ANNUAL = RAW4SRC / '001938_annual_report_2025.pdf'
ORIG_CONTRACT_SHA = psha(SRC_CONTRACT)
ORIG_ANNUAL_SHA = psha(SRC_ANNUAL)
print('[原始PDF] 合同 SHA256: %s' % ORIG_CONTRACT_SHA)
print('[原始PDF] 年报 SHA256: %s' % ORIG_ANNUAL_SHA)

results_pdf = []
tmpdirs = []
try:
    # --- C1 合同 p51：90% -> 80%
    d1 = make_tmpdir()
    tmpdirs.append(d1)
    for f in RAW4SRC.glob('*.pdf'):
        shutil.copy2(f, d1 / f.name)
    for f in RAW2SRC.glob('*.pdf'):
        shutil.copy2(f, d1 / f.name)
    dst1 = d1 / '001938_contract_20261130.pdf'
    n1, b1, a1 = tamper_page_text(SRC_CONTRACT, dst1, 51, '90%', '80%')
    t_before = pnorm(pdf_text(SRC_CONTRACT, 51))
    t_after = pnorm(pdf_text(dst1, 51))
    print('[C1] 副本路径: %s' % dst1)
    print('[C1] 副本修改前 SHA256: %s' % b1)
    print('[C1] 副本修改后 SHA256: %s' % a1)
    print('[C1] 命中替换片段数: %d' % n1)
    print('[C1] 原件 p51 片段: %s'
          % t_before[t_before.find('中证800'):][:44])
    print('[C1] 副本 p51 片段: %s'
          % t_after[t_after.find('中证800'):][:44])
    print('[C1] 副本仍为有效PDF: %s' % (len(t_after) > 100))
    rc1, fails1 = run_verify(['--raw4', str(d1), '--raw2', str(d1),
                          '--ignore-pdf-sha'])
    print('[C1] 验证退出码: %d | 失败%d项' % (rc1, len(fails1)))
    for f in fails1[:4]:
        print('        ' + f.strip()[:78])
    results_pdf.append(('合同p51 90%->80%（真实PDF）', rc1, len(fails1)))

    # --- C2 年报 p8：90% -> 80%
    d2 = make_tmpdir()
    tmpdirs.append(d2)
    for f in RAW4SRC.glob('*.pdf'):
        shutil.copy2(f, d2 / f.name)
    for f in RAW2SRC.glob('*.pdf'):
        shutil.copy2(f, d2 / f.name)
    dst2 = d2 / '001938_annual_report_2025.pdf'
    n2, b2, a2 = tamper_page_text(SRC_ANNUAL, dst2, 8, '90%', '80%')
    t2b = pnorm(pdf_text(SRC_ANNUAL, 8))
    t2a = pnorm(pdf_text(dst2, 8))
    print('[C2] 副本路径: %s' % dst2)
    print('[C2] 副本修改前 SHA256: %s' % b2)
    print('[C2] 副本修改后 SHA256: %s' % a2)
    print('[C2] 命中替换片段数: %d' % n2)
    print('[C2] 原件 p8 片段: %s'
          % t2b[t2b.find('中证500'):][:44])
    print('[C2] 副本 p8 片段: %s'
          % t2a[t2a.find('中证500'):][:44])
    rc2, fails2 = run_verify(['--raw4', str(d2), '--raw2', str(d2),
                          '--ignore-pdf-sha'])
    print('[C2] 验证退出码: %d | 失败%d项' % (rc2, len(fails2)))
    for f in fails2[:4]:
        print('        ' + f.strip()[:78])
    results_pdf.append(('年报p8 90%->80%（真实PDF）', rc2, len(fails2)))
finally:
    for t in tmpdirs:
        shutil.rmtree(t, ignore_errors=True)
    print('[清理] 临时副本目录已删除: %s'
          % all(not t.exists() for t in tmpdirs))

# 原件 SHA 必须未变
chk('负向测试后合同原件 SHA256 未变',
    psha(SRC_CONTRACT) == ORIG_CONTRACT_SHA, psha(SRC_CONTRACT)[:16])
chk('负向测试后年报原件 SHA256 未变',
    psha(SRC_ANNUAL) == ORIG_ANNUAL_SHA, psha(SRC_ANNUAL)[:16])

print('\n=== 13. 恢复后基线验证 ===')
rc_f, _ = run_verify()
intact = MP.read_text(encoding='utf-8') == orig
print('[恢复后] exit=%d | manifest 一致=%s' % (rc_f, intact))

print('\n' + '=' * 64)
ok = (rc0 == 0)
if not ok:
    print('FAIL 基线未通过')
allres = [('A manifest', results_m), ('B 权重', results_w),
          ('C PDF原文', results_pdf)]
for label, group in allres:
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
print('负向测试总数: %d（A %d + B %d + C %d）'
      % (len(results_m) + len(results_w) + len(results_pdf),
         len(results_m), len(results_w), len(results_pdf)))
print('总判定:', 'PASS' if (ok and not bad) else 'FAIL')
sys.exit(0 if (ok and not bad) else 1)
