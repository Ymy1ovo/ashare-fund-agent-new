"""负向测试：临时注入过期结论，验证 verify_stats.py 必须失败。

测试后**无论成败都恢复原文件**，不污染最终交付物。
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'reports/evidence/phase3B8_0'
PY = str(ROOT / '.venv/Scripts/python.exe')
M = OUT / 'phase3B8_0_master_audit.md'
TL = OUT / 'phase3B8_0_timeline_audit.md'

INJECTIONS = [
    ('现行债券代码改回 unknown',
     '| 债券成分 | 中证综合债券指数（代码 **`unknown`**） '
     '| 中证综合债指数（代码 **`H11009`**） |',
     '| 债券成分 | 中证综合债券指数（代码 **`unknown`**） '
     '| 中证综合债指数（代码 **`unknown`**） |'),
    ('现行权重改回 platform',
     '| 权重 | **90% / 10%**（官方定期报告） | '
     '**90% / 10%**（现行合同 p51-52） |',
     '| 权重 | **90% / 10%**（platform） | '
     '**90% / 10%**（公告未给出完整权重） |'),
    ('时间线顶部改回 1 个生效日',
     '| **A 官方证据登记册** | **3** | **5** | **2** |',
     '| **A 官方证据登记册** | **3** | **5** | **1** |'),
    ('结论表改回 15/15',
     '| 静态数据库权重证据 | **0 / 34**（无一条直接引用官方文件） |',
     '| 缺少官方权重证据 | 15 / 15 |'),
]


def run_verify():
    p = subprocess.run([PY, 'scripts/audit_8_0/verify_stats.py'],
                       cwd=str(ROOT), capture_output=True, text=True,
                       encoding='utf-8')
    tail = p.stdout.strip().splitlines()[-1] if p.stdout else ''
    fails = [ln for ln in p.stdout.splitlines() if ln.startswith('FAIL')]
    return p.returncode, tail, fails


def main():
    original = M.read_text(encoding='utf-8')
    tl_original = TL.read_text(encoding='utf-8')
    results = []
    try:
        rc0, tail0, _ = run_verify()
        print('[基线] exit=%d | %s' % (rc0, tail0))
        results.append(('基线（未注入）', rc0, 0))

        for name, old, new in INJECTIONS:
            target = TL if '时间线' in name else M
            tgt_orig = target.read_text(encoding='utf-8')
            if old not in tgt_orig:
                print('[跳过] %s：未找到锚点' % name)
                results.append((name, None, None))
                continue
            target.write_text(tgt_orig.replace(old, new, 1),
                              encoding='utf-8', newline='\n')
            rc, tail, fails = run_verify()
            print('[注入] %-28s exit=%d | %s' % (name, rc, tail))
            for f in fails[:2]:
                print('         %s' % f.strip()[:88])
            results.append((name, rc, len(fails)))
            target.write_text(tgt_orig, encoding='utf-8', newline='\n')
        for name, old, new in []:
            if old not in original:
                print('[跳过] %s：未找到锚点' % name)
                results.append((name, None, None))
                continue
            M.write_text(original.replace(old, new, 1),
                         encoding='utf-8', newline='\n')
            rc, tail, fails = run_verify()
            print('[注入] %-24s exit=%d | %s' % (name, rc, tail))
            for f in fails[:2]:
                print('         %s' % f.strip()[:88])
            results.append((name, rc, len(fails)))
            M.write_text(original, encoding='utf-8', newline='\n')
    finally:
        # 无论成败都恢复
        M.write_text(original, encoding='utf-8', newline='\n')
        TL.write_text(tl_original, encoding='utf-8', newline='\n')

    # 恢复后必须重新通过
    rc_final, tail_final, _ = run_verify()
    print()
    print('[恢复后] exit=%d | %s' % (rc_final, tail_final))

    print()
    print('=' * 60)
    ok = True
    if results[0][1] != 0:
        print('FAIL 基线未通过')
        ok = False
    for name, rc, nfail in results[1:]:
        if rc is None:
            continue
        if rc == 0:
            print('FAIL 注入「%s」后仍通过，验证脚本未能识别' % name)
            ok = False
        else:
            print('OK   注入「%s」被正确识别（%d 项失败）' % (name, nfail))
    if rc_final != 0:
        print('FAIL 恢复后未通过，文件可能被污染')
        ok = False
    else:
        print('OK   恢复后基线重新通过')
    print('=' * 60)
    print('负向测试结论:', 'PASS' if ok else 'FAIL')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
