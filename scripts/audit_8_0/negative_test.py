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
PLAN = OUT / 'phase3B8_0_remediation_plan.md'
FACTS = OUT / '_audit_facts.json'

INJECTIONS = [
    ('现行债券代码改回 unknown',
     '| 债券成分 | 中证综合债券指数（代码 **`unknown`**） '
     '| 中证综合债指数（代码 **`H11009`**） |',
     '| 债券成分 | 中证综合债券指数（代码 **`unknown`**） '
     '| 中证综合债指数（代码 **`unknown`**） |',
     M),
    ('现行权重改回 platform',
     '| 权重 | **90% / 10%**（官方定期报告） | '
     '**90% / 10%**（现行合同 p51-52） |',
     '| 权重 | **90% / 10%**（platform） | '
     '**90% / 10%**（公告未给出完整权重） |',
     M),
    ('时间线顶部改回 1 个生效日',
     '| **A 官方证据登记册** | **3** | **5** | **2** |',
     '| **A 官方证据登记册** | **3** | **5** | **1** |',
     TL),
    ('结论表改回 15/15',
     '| 静态数据库权重证据 | **0 / 34**（无一条直接引用官方文件） |',
     '| 缺少官方权重证据 | 15 / 15 |',
     M),
    ('T2 现有基础改回 0 份',
     '| 现有基础 | **已有 6 份 L1 官方文件，SHA256 已验证**',
     '| 现有基础 | **0 份官方文件**',
     PLAN),
    ('050002 证据等级 L1 改为 L2',
     '     "evidence_level": "L1",\n'
     '     "effective_from": null,\n'
     '     "effective_to": null,\n'
     '     "version_status": "current",\n'
     '     "weight_sum": 1.0,\n'
     '     "weights_verified": true,\n'
     '     "cash_rate_definition_status": "unknown",',
     '     "evidence_level": "L2",\n'
     '     "effective_from": null,\n'
     '     "effective_to": null,\n'
     '     "version_status": "current",\n'
     '     "weight_sum": 1.0,\n'
     '     "weights_verified": true,\n'
     '     "cash_rate_definition_status": "unknown",',
     FACTS),
    ('同业存款计息规则 unknown 改为已知',
     '"cash_rate_accrual_rule_status": "unknown"',
     '"cash_rate_accrual_rule_status": "known"',
     FACTS),
    ('050002 专用字段注入 519066',
     '     "version_id": "519066_cv01",',
     '     "version_id": "519066_cv01",\n'
     '     "cash_rate_definition_status": "unknown",',
     FACTS),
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
    plan_original = PLAN.read_text(encoding='utf-8')
    facts_original = FACTS.read_text(encoding='utf-8')
    records = []
    try:
        rc0, tail0, _ = run_verify()
        print('[基线] exit=%d | %s' % (rc0, tail0))

        for name, old, new, target_path in INJECTIONS:
            target = target_path
            tgt_orig = target.read_text(encoding='utf-8')
            if old not in tgt_orig:
                print('[跳过] %s：未找到锚点' % name)
                records.append({
                    'name': name,
                    'target_file': target.name,
                    'detected': False,
                    'exit_code': None,
                    'failed_checks': 0,
                    'restored': target.read_text(encoding='utf-8')
                                == tgt_orig,
                    'note': '未找到注入锚点',
                })
                continue
            target.write_text(tgt_orig.replace(old, new, 1),
                              encoding='utf-8', newline='\n')
            rc, tail, fails = run_verify()
            target.write_text(tgt_orig, encoding='utf-8', newline='\n')
            restored = target.read_text(encoding='utf-8') == tgt_orig
            print('[注入] %-28s exit=%d | %s' % (name, rc, tail))
            for f in fails[:2]:
                print('         %s' % f.strip()[:88])
            records.append({
                'name': name,
                'target_file': target.name,
                'detected': rc != 0,
                'exit_code': rc,
                'failed_checks': len(fails),
                'restored': restored,
            })
    finally:
        M.write_text(original, encoding='utf-8', newline='\n')
        TL.write_text(tl_original, encoding='utf-8', newline='\n')
        PLAN.write_text(plan_original, encoding='utf-8', newline='\n')
        FACTS.write_text(facts_original, encoding='utf-8', newline='\n')

    rc_final, tail_final, _ = run_verify()
    print()
    print('[恢复后] exit=%d | %s' % (rc_final, tail_final))
    both_restored = (M.read_text(encoding='utf-8') == original
                     and TL.read_text(encoding='utf-8') == tl_original
                     and PLAN.read_text(encoding='utf-8') == plan_original
                     and FACTS.read_text(encoding='utf-8') == facts_original)

    print()
    print('=' * 60)
    ok = True
    if rc0 != 0:
        print('FAIL 基线未通过')
        ok = False
    for r in records:
        if r['exit_code'] is None:
            print('SKIP %s（%s）' % (r['name'], r.get('note', '')))
            ok = False
            continue
        if r['detected']:
            print('OK   注入「%s」被识别（%d 项失败）'
                  % (r['name'], r['failed_checks']))
        else:
            print('FAIL 注入「%s」后仍通过' % r['name'])
            ok = False
        if not r['restored']:
            print('FAIL 注入「%s」后文件未恢复' % r['name'])
            ok = False
    _managed = [
        ('phase3B8_0_master_audit.md', M, original),
        ('phase3B8_0_timeline_audit.md', TL, tl_original),
        ('phase3B8_0_remediation_plan.md', PLAN, plan_original),
        ('_audit_facts.json', FACTS, facts_original),
    ]
    _restored_list = []
    _failed_list = []
    for _name, _path, _orig in _managed:
        if _path.read_text(encoding='utf-8') == _orig:
            _restored_list.append(_name)
        else:
            _failed_list.append(_name)
    if not both_restored or _failed_list:
        print('FAIL 最终文件与原始不一致：%s' % '、'.join(_failed_list))
        ok = False
    else:
        print('OK   已全部恢复原始内容（共 %d 个文件）：%s'
              % (len(_restored_list), '、'.join(_restored_list)))
    if rc_final != 0:
        print('FAIL 恢复后基线未通过')
        ok = False
    else:
        print('OK   恢复后基线重新通过')
    print('=' * 60)
    print('负向测试结论:', 'PASS' if ok else 'FAIL')

    if '--json-out' in sys.argv:
        import json as _json
        outp = Path(sys.argv[sys.argv.index('--json-out') + 1])
        payload = {
            'script': 'scripts/audit_8_0/negative_test.py',
            'kind': 'negative_test',
            'injections': records,
            'injection_count': len(records),
            'all_detected': (len(records) == 8
                             and all(x['detected'] for x in records)),
            'all_restored': (both_restored and not _failed_list
                             and all(x['restored'] for x in records)),
            'restored_files': _restored_list,
            'restored_file_count': len(_restored_list),
            'baseline_before_passed': rc0 == 0,
            'baseline_after_restore_passed': rc_final == 0,
            'exit_code': 0 if ok else 1,
        }
        outp.write_text(
            _json.dumps(payload, ensure_ascii=False, indent=1) + '\n',
            encoding='utf-8', newline='\n')
        print('JSON 结果已写出:', outp.name)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
