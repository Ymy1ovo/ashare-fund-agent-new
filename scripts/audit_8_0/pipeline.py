"""3B-8.0.1.1.3 交付闭环流水线。

解决的历史问题：
    1. 各报告各自 datetime.now() → 时间戳不一致
    2. manifest 手写 checks_passed → 与实际脱节
    3. manifest 重跑 verify 取数 → 循环依赖
    4. 读上一轮旧日志 → 制造"本轮通过"假象

本流水线顺序（无循环）：
    阶段0  重置生成记录（统一 generation_id / generated_at / input_head）
    阶段1  全量重生成：facts → 五份报告
    阶段2  正式内容验证（verify_stats --json-out），结果落 _vr.json
    阶段3  负向测试（negative_test --json-out），结果落 _nr.json
    阶段4  依据 2/3 的真实结果生成 manifest
    阶段5  交付完整性核验（verify_delivery.py）
    若阶段5失败 → 修复后从阶段0 重来，绝不沿用旧结果
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = Path(__file__).resolve().parent
OUT = ROOT / 'reports/evidence/phase3B8_0'
PY = str(ROOT / '.venv/Scripts/python.exe')


def run(label, args, env_extra=None, show_tail=3):
    env = dict(os.environ, PYTHONUTF8='1')
    if env_extra:
        env.update(env_extra)
    r = subprocess.run([PY] + args, cwd=str(ROOT), capture_output=True,
                       text=True, encoding='utf-8', env=env)
    tail = [ln for ln in (r.stdout or '').strip().splitlines()
            if ln.strip()][-show_tail:]
    print('[%s] exit=%d' % (label, r.returncode))
    for ln in tail:
        print('    ' + ln[:110])
    return r


def main():
    print('=' * 66)
    print('3B-8.0.1.1.3 交付闭环')
    print('=' * 66)

    # ---------------- 阶段0：重置生成记录
    gen = BASE / '.generation.json'
    if gen.exists():
        gen.unlink()
    print('\n--- 阶段0 重置生成记录 ---')
    r = run('gen', ['-c', 'import sys; sys.path.insert(0, "."); '
                    'from scripts.audit_8_0.meta import generation; '
                    'print(generation())'],
            env_extra={'NEW_GENERATION': '1'})
    if r.returncode != 0:
        return 1
    g = json.loads(gen.read_text(encoding='utf-8'))
    print('    generation_id = %s' % g['generation_id'])
    print('    generated_at  = %s' % g['generated_at'])
    print('    input_head    = %s' % g['input_head'])

    # ---------------- 阶段1：全量重生成
    print('\n--- 阶段1 重新生成 facts 与五份报告 ---')
    for label, script in [
        ('facts', 'audit_data.py'),
        ('master', 'gen_master.py'),
        ('weight', 'gen_weight.py'),
        ('timeline', 'gen_timeline.py'),
        ('index', 'gen_index.py'),
        ('plan', 'gen_plan.py'),
    ]:
        rr = run(label, ['scripts/audit_8_0/' + script], show_tail=1)
        if rr.returncode != 0:
            print('阶段1 失败于', label)
            return 1
    run('fix_pct', ['scripts/audit_8_0/fix_pct.py'], show_tail=6)

    # ---------------- 阶段2：正式内容验证
    print('\n--- 阶段2 正式内容验证 ---')
    vr_path = BASE / '_vr.json'
    env = dict(os.environ, PYTHONUTF8='1')
    rv = subprocess.run(
        [PY, 'scripts/audit_8_0/verify_stats.py',
         '--json-out', str(vr_path)],
        cwd=str(ROOT), capture_output=True, text=True,
        encoding='utf-8', env=env)
    print('[verify] exit=%d' % rv.returncode)
    for ln in (rv.stdout or '').strip().splitlines()[-2:]:
        print('    ' + ln[:110])
    verify_stdout = rv.stdout or ''
    vr = json.loads(vr_path.read_text(encoding='utf-8'))
    print('    checks_total=%d passed=%d failed=%d exit=%d'
          % (vr['checks_total'], vr['checks_passed'],
             vr['checks_failed'], vr['exit_code']))
    # 内容验证失败不立即退出：manifest 仍要生成以暴露问题，
    # 但记录真实失败数，阶段5 会拦截。

    # ---------------- 阶段3：负向测试
    print('\n--- 阶段3 负向测试 ---')
    nr_path = BASE / '_nr.json'
    rn = subprocess.run(
        [PY, 'scripts/audit_8_0/negative_test.py',
         '--json-out', str(nr_path)],
        cwd=str(ROOT), capture_output=True, text=True,
        encoding='utf-8', env=env)
    print('[negative] exit=%d' % rn.returncode)
    for ln in (rn.stdout or '').strip().splitlines()[-6:]:
        print('    ' + ln[:110])
    negative_stdout = rn.stdout or ''
    nr = json.loads(nr_path.read_text(encoding='utf-8'))
    print('    injections=%d all_detected=%s all_restored=%s'
          % (nr['injection_count'], nr['all_detected'], nr['all_restored']))

    # 写正式验证日志（含本次真实执行明细，非上一轮残留）
    print('\n--- 写入正式验证日志 ---')
    log_parts = [
        '=== 3B-8.0.1.1.3 审计验证日志 ===',
        '生成时间: %s' % g['generated_at'],
        '生成ID: %s' % g['generation_id'],
        '输入 HEAD: %s' % g['input_head'],
        '',
        '=== 阶段2 内容验证（scripts/audit_8_0/verify_stats.py）===',
        verify_stdout.rstrip(),
        'verify_stats EXIT=%d' % rv.returncode,
        '',
        '=== 阶段3 负向测试（scripts/audit_8_0/negative_test.py）===',
        negative_stdout.rstrip(),
        'negative_test EXIT=%d' % rn.returncode,
        '',
        '=== 本次真实执行结果 ===',
        '内容验证: 共 %d 项，通过 %d 项，失败 %d 项，退出码 %d'
        % (vr['checks_total'], vr['checks_passed'],
           vr['checks_failed'], vr['exit_code']),
        '负向测试: %d 项注入，全部识别=%s，全部恢复=%s，退出码 %d'
        % (nr['injection_count'], nr['all_detected'],
           nr['all_restored'], nr['exit_code']),
    ]
    (OUT / 'audit_verification_log.txt').write_text(
        '\n'.join(log_parts) + '\n', encoding='utf-8', newline='\n')
    print('    已写出，内容验证 %d 项' % vr['checks_passed'])

    # ---------------- 阶段4：生成 manifest
    print('\n--- 阶段4 生成 manifest（消费阶段2/3 结果）---')
    rr = run('manifest', ['scripts/audit_8_0/gen_manifest.py'], show_tail=6)
    if rr.returncode != 0:
        return 1

    # ---------------- 阶段5：交付完整性核验
    print('\n--- 阶段5 交付完整性核验 ---')
    r = run('delivery', ['scripts/audit_8_0/verify_delivery.py'], show_tail=4)

    print()
    print('=' * 66)
    print('阶段2 内容验证 : %d 通过 / %d 失败 (exit=%d)'
          % (vr['checks_passed'], vr['checks_failed'], vr['exit_code']))
    print('阶段3 负向测试 : %d 项注入, all_detected=%s, all_restored=%s'
          % (nr['injection_count'], nr['all_detected'], nr['all_restored']))
    print('阶段5 交付核验 : exit=%d' % r.returncode)
    ok = (vr['exit_code'] == 0 and nr['exit_code'] == 0
          and r.returncode == 0)
    print('总判定         :', 'PASS' if ok else 'FAIL')
    print('=' * 66)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
