"""3B-8.1.1：001938 证据包验证（含负向测试）。"""
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / 'reports/evidence/phase3B6_2_3_4_4_0/raw'
OUT = ROOT / 'reports/evidence/phase3B8_1'
M = json.loads((OUT / 'phase3B8_1_001938_evidence_manifest.json')
               .read_text(encoding='utf-8'))
REP = (OUT / 'phase3B8_1_001938_contract_clause.md').read_text(
    encoding='utf-8')
# 纯文本视图：去掉 Markdown 强调与行内代码标记，避免标记切断子串匹配
REP_PLAIN = REP.replace('**', '').replace('`', '')
DB = ROOT / 'data/fund_agent.db'

bad, passed = [], []


def chk(label, cond, detail=''):
    (passed if cond else bad).append(label)
    print(('OK   ' if cond else 'FAIL ') + label
          + ('  ' + str(detail) if detail else ''))


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


print('=== 1. 文件与 SHA256 ===')
for d in M['documents']:
    p = ROOT / d['raw_path']
    chk('%s 存在' % d['file'], p.exists())
    if p.exists():
        chk('%s SHA256 一致' % d['file'][:32],
            sha(p) == d['sha256_declared'], sha(p)[:12])
chk('五份文档全部 SHA 一致', M['all_sha_match'])
chk('文档数为 5', M['doc_count'] == 5, str(M['doc_count']))
chk('全部为 L1', M['evidence_level_all_L1'])
chk('全部为直接官方证据',
    all(d['is_direct_official'] for d in M['documents']))

print('=== 2. 现行公式与权重 ===')
cur = M['versions'][1]
chk('现行公式含中证800',
    '中证800' in cur['formula'] and '90%' in cur['formula'])
chk('现行公式含中证综合债',
    '中证综合债' in cur['formula'] and '10%' in cur['formula'])
chk('现行权重合计为 1.0', abs(cur['weight_sum'] - 1.0) < 1e-9)
chk('现行权重已验证', cur['weights_verified'] is True)
chk('现行股票代码 000906',
    cur['components'][0]['index_code'] == '000906')
chk('现行债券代码 H11009',
    cur['components'][1]['index_code'] == 'H11009')
chk('现行生效日 2026-11-30',
    cur['effective_from'] == '2026-11-30')
chk('现行结束日为 null', cur['effective_to'] is None)

print('=== 3. 旧版公式与权重 ===')
old = M['versions'][0]
chk('旧版公式含中证500',
    '中证500' in old['formula'] and '90%' in old['formula'])
chk('旧版公式含中证综合债券',
    '中证综合债券' in old['formula'] and '10%' in old['formula'])
chk('旧版权重合计为 1.0', abs(old['weight_sum'] - 1.0) < 1e-9)
chk('旧版股票代码 000905',
    old['components'][0]['index_code'] == '000905')
chk('旧版债券代码仍 unknown',
    old['components'][1]['index_code'] is None)
chk('旧版生效日 unknown', old['effective_from'] is None)
chk('旧版结束日 null', old['effective_to'] is None)

print('=== 4. 页码定位 ===')
PG = {'001938_contract_20261130.pdf': 51,
      '001938_prospectus_20261130.pdf': 54,
      '001938_annual_report_2025.pdf': 8,
      '001938_interim_report_2026.pdf': 7,
      '001938_contract_20261030.pdf': 51}
for d in M['documents']:
    chk('%s PDF页为 %d' % (d['file'][:32], PG[d['file']]),
        d['pdf_page'] == PG[d['file']], str(d['pdf_page']))
    chk('%s 记录了正文页码' % d['file'][:32],
        isinstance(d['doc_page'], int))

print('=== 5. 版本日期逻辑 ===')
chk('现行生效日晚于旧版最后披露日',
    cur['effective_from'] > '2026-08-29')
chk('2026-10-30 合同存在且含新公式',
    any(d['doc_kind'] == 'contract_revision'
        and '已含新公式' in ' '.join(d['supports'])
        for d in M['documents']))
chk('未把 2026-11-29 作为事实写入报告',
    '2026-11-29' not in REP_PLAIN
    or all('不得' in ln for ln in REP_PLAIN.splitlines()
           if '2026-11-29' in ln))
chk('未把 2026-10-30 当作生效日',
    '不得把 2026-10-30 当作新基准生效日' in REP_PLAIN)

print('=== 6. unknown 保护 ===')
UNK = ['收益口径', '生效日期', '结束日期', '法律适用状态']
for u in UNK:
    chk('unknown 章节包含「%s」' % u, u in '\n'.join(M['unknown_fields']))
chk('unknown 字段共 7 项', len(M['unknown_fields']) == 7,
    str(len(M['unknown_fields'])))
chk('报告含 7 项 unknown 表', '仍未解决的 unknown' in REP_PLAIN)
chk('指数口径全部 unknown',
    all(x['return_type_confirmed'] == 'unknown' for x in M['indices']))
chk('合同未指定代码（全部）',
    all(x['contract_specifies_code'] is False for x in M['indices']))
chk('无官方映射文件',
    all(x['official_mapping_doc'] is False for x in M['indices']))

print('=== 7. manifest 与报告一致 ===')
for d in M['documents']:
    chk('报告含文件名 %s' % d['file'][:30], d['file'] in REP_PLAIN)
chk('报告含现行公式', '中证800' in REP_PLAIN and '90%' in REP_PLAIN)
chk('报告含旧版公式', '中证500' in REP_PLAIN)
chk('报告声明未重新下载', '是否重新下载文件' in REP_PLAIN)
chk('报告含页码体系差异说明', '页码体系差异' in REP_PLAIN)
chk('manifest 声明未下载', M['no_download_performed'] is True)
chk('manifest 声明未写库', M['no_db_write'] is True)

print('=== 8. 数据库未变 ===')
EXPECT = ('e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b'
          '4722a6865cdeb01b')
_dbh = sha(DB)
chk('数据库 SHA256 未变', _dbh == EXPECT, _dbh[:16])
c = __import__('sqlite3').connect(
    'file:%s?mode=ro' % DB.as_posix(), uri=True)
chk('integrity_check=ok',
    c.execute('pragma integrity_check').fetchone()[0] == 'ok')
chk('foreign_key_check 为空',
    len(c.execute('pragma foreign_key_check').fetchall()) == 0)
c.close()
sys.path.insert(0, str(ROOT))
from app.fund.benchmark_engine.service import overall_gate
g = overall_gate()
chk('三门禁仍全部 false',
    g['ready_for_backtest'] is False
    and g['ready_for_formal_ranking'] is False
    and g['benchmark_fully_reproducible'] is False)


# ---------------------------------------------------------------- 负向测试
def run_verify():
    r = subprocess.run([str(ROOT / '.venv/Scripts/python.exe'),
                        'scripts/audit_8_1/verify.py', '--checks-only'],
                       cwd=str(ROOT), capture_output=True, text=True,
                       encoding='utf-8')
    fails = [ln for ln in r.stdout.splitlines() if ln.startswith('FAIL')]
    return r.returncode, fails


INJECT = [
    ('现行权重 90 -> 80',
     'M["versions"][1]["components"][0]["weight_ratio"] = 0.80\n'
     'M["versions"][1]["weight_sum"] = 0.90',
     'weight_sum'),
    ('现行债券代码 H11009 -> unknown',
     'M["versions"][1]["components"][1]["index_code"] = None',
     'H11009'),
    ('旧版生效日 unknown -> 2026-11-29',
     'M["versions"][0]["effective_from"] = "2026-11-29"',
     'effective_from'),
]

print('\n=== 9. 负向测试 ===')
if '--checks-only' in sys.argv:
    print('通过 %d 项，失败 %d 项' % (len(passed), len(bad)))
    sys.exit(1 if bad else 0)

MP = OUT / 'phase3B8_1_001938_evidence_manifest.json'
orig = MP.read_text(encoding='utf-8')
base = json.loads(orig)
results = []
try:
    rc0, _ = run_verify()
    print('[基线] exit=%d' % rc0)
    for name, mut, key in INJECT:
        d = json.loads(orig)
        exec(mut, {'M': d})
        MP.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n',
                      encoding='utf-8', newline='\n')
        rc, fails = run_verify()
        MP.write_text(orig, encoding='utf-8', newline='\n')
        print('[注入] %-34s exit=%d 失败%d项' % (name, rc, len(fails)))
        for f in fails[:2]:
            print('        ' + f.strip()[:80])
        results.append((name, rc, len(fails)))
finally:
    MP.write_text(orig, encoding='utf-8', newline='\n')

rc_f, _ = run_verify()
open_ok = MP.read_text(encoding='utf-8') == orig
print('[恢复后] exit=%d | 文件内容一致=%s' % (rc_f, open_ok))

print('\n' + '=' * 60)
ok = True
if rc0 != 0:
    print('FAIL 基线未通过'); ok = False
for name, rc, n in results:
    if rc == 0:
        print('FAIL 注入「%s」未被识别' % name); ok = False
    else:
        print('OK   注入「%s」被识别（%d 项失败）' % (name, n))
if rc_f != 0 or not open_ok:
    print('FAIL 恢复后未通过'); ok = False
else:
    print('OK   恢复后基线重新通过')
print('=' * 60)
print('通过 %d 项，失败 %d 项' % (len(passed), len(bad)))
for b in bad:
    print('  FAIL -', b)
print('负向测试结论:', 'PASS' if ok else 'FAIL')
sys.exit(0 if (ok and not bad) else 1)
