"""修正报告中的 %% 双百分号残留。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'reports/evidence/phase3B8_0'
n = 0
for p in OUT.glob('*.md'):
    s = p.read_text(encoding='utf-8')
    if '%%' in s:
        c = s.count('%%')
        s = s.replace('%%', '%')
        p.write_text(s, encoding='utf-8', newline='\n')
        print('  %-46s 修正 %d 处' % (p.name, c))
        n += 1
print('共修正 %d 个文件' % n)
