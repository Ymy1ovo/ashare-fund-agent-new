# -*- coding: utf-8 -*-
'''Run gen plus verify and archive the log. Read-only against the database.'''
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'reports' / 'evidence' / 'phase3B8_2_0'
PY = sys.executable

steps = [
    ('gen manifest and report', [PY, 'scripts/audit_8_2_0/gen_3820.py']),
    ('verify checks-only', [PY, 'scripts/audit_8_2_0/verify_3820.py', '--checks-only']),
    ('verify full with negative tests', [PY, 'scripts/audit_8_2_0/verify_3820.py']),
]

parts = ['=== phase3B8_2_0 verification log ===', 'local time: ' + datetime.now().isoformat(), '']
rc_all = 0
for label, cmd in steps:
    r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, encoding='utf-8')
    parts += ['=' * 64, '>> ' + label, 'cmd: ' + ' '.join(cmd), 'exit: ' + str(r.returncode), '=' * 64, (r.stdout or '').rstrip(), '']
    if (r.stderr or '').strip():
        parts += ['[stderr]', (r.stderr or '').rstrip(), '']
    print('[' + label + '] exit=' + str(r.returncode))
    if not (r.returncode == 0):
        rc_all = r.returncode

parts += ['=' * 64, 'TOTAL: ' + ('PASS' if rc_all == 0 else 'FAIL'), '=' * 64]
p = OUT / 'phase3B8_2_0_verification_log.txt'
p.write_text('\n'.join(parts) + '\n', encoding='utf-8', newline='\n')
print('log saved: ' + p.name + ' TOTAL: ' + ('PASS' if rc_all == 0 else 'FAIL'))
sys.exit(rc_all)
