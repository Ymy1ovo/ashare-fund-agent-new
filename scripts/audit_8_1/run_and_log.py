"""运行 001938 验证并把完整日志归档到 reports/evidence/phase3B8_1/。"""
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'reports/evidence/phase3B8_1'
PY = str(ROOT / '.venv/Scripts/python.exe')

steps = [
    ('重建 manifest', 'scripts/audit_8_1/gen_pkg.py'),
    ('重建报告', 'scripts/audit_8_1/gen_report.py'),
    ('验证与负向测试', 'scripts/audit_8_1/verify.py'),
]
parts = ['=== 阶段3B-8.1.1 · 001938 证据包验证日志 ===',
         '生成本地时间: %s' % datetime.now().isoformat(), '']
rc_all = 0
for label, script in steps:
    r = subprocess.run([PY, script], cwd=str(ROOT), capture_output=True,
                       text=True, encoding='utf-8')
    parts += ['=' * 64, '>> %s  (%s)' % (label, script),
              '退出码: %d' % r.returncode, '=' * 64,
              (r.stdout or '').rstrip(), '']
    if r.stderr.strip():
        parts += ['[stderr]', r.stderr.rstrip(), '']
    print('[%s] exit=%d' % (label, r.returncode))
    if r.returncode != 0:
        rc_all = r.returncode
    if script.endswith('verify.py'):
        parts += [(r.stdout or '').rstrip(), '']

parts += ['=' * 64,
          '总判定: %s' % ('PASS' if rc_all == 0 else 'FAIL'),
          '=' * 64]
p = OUT / 'phase3B8_1_001938_verification_log.txt'
p.write_text('\n'.join(parts) + '\n', encoding='utf-8', newline='\n')
print('日志已归档:', p.name, '| 总判定:', 'PASS' if rc_all == 0 else 'FAIL')
sys.exit(rc_all)
