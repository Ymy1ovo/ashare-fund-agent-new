"""运行 161005 时间线补证验证并归档完整日志。"""
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'reports/evidence/phase3B8_1'
PY = str(ROOT / '.venv/Scripts/python.exe')

steps = [
    ('重建公告索引', 'scripts/audit_8_1/gen_161005_ann_index.py'),
    ('重建时间线 manifest', 'scripts/audit_8_1/gen_161005_timeline.py'),
    ('重建补证报告', 'scripts/audit_8_1/gen_report_161005_timeline.py'),
    ('验证与负向测试', 'scripts/audit_8_1/verify_161005_timeline.py'),
]
parts = ['=== 阶段3B-8.1.4 · 161005 G004 时间线补证验证日志 ===',
         '生成本地时间: %s' % datetime.now().isoformat(), '']
rc_all = 0
for label, script in steps:
    r = subprocess.run([PY, script], cwd=str(ROOT), capture_output=True,
                       text=True, encoding='utf-8')
    parts += ['=' * 68, '>> %s  (%s)' % (label, script),
              '退出码: %d' % r.returncode, '=' * 68,
              (r.stdout or '').rstrip(), '']
    if r.stderr.strip():
        parts += ['[stderr]', r.stderr.rstrip()[:3000], '']
    print('[%s] exit=%d' % (label, r.returncode))
    if r.returncode != 0:
        rc_all = r.returncode
parts += ['=' * 68, '总判定: %s' % ('PASS' if rc_all == 0 else 'FAIL'),
          '=' * 68]
p = OUT / 'phase3B8_1_161005_timeline_verification_log.txt'
p.write_text('\n'.join(parts) + '\n', encoding='utf-8', newline='\n')
print('日志已归档:', p.name, '| 总判定:', 'PASS' if rc_all == 0 else 'FAIL')
sys.exit(rc_all)
