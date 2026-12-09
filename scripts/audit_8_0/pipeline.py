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

    # ---------------- 阶段1：清掉旧派生物后全量重生成
    # 必须清掉上一轮 manifest / 日志，否则阶段2 内容验证会读到旧数据，
    # 造成「新报告 vs 旧 manifest」的假失败。
    print('\n--- 阶段1 清除旧派生物并重新生成 ---')
    for stale in ('phase3B8_0_evidence_manifest.json',
                  'audit_verification_log.txt'):
        f = OUT / stale
        if f.exists():
            f.unlink()
            print('    已清除旧文件: %s' % stale)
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
         '--json-out', str(vr_path),
         '--expect-head', g['input_head']],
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
    # ---------------- 阶段4：先预生成 manifest（骨架）
    # 顺序约束说明：交付核验需要 manifest，manifest 需要日志，
    # 日志需要交付核验结果。解法是跑两遍交付核验：
    #   第一遍（阶段4后）产出结果供日志记录；
    #   第二遍（阶段7）在 manifest 定稿后做完整核对，以它为准。
    print('\n--- 阶段4 预生成 manifest 骨架 ---')
    dv_path = BASE / '_dv.json'
    rr0 = run('manifest-pre', ['scripts/audit_8_0/gen_manifest.py'],
              show_tail=2)
    if rr0.returncode != 0:
        print('    预生成失败')
        return 1

    # ---------------- 阶段5：交付完整性核验（第一遍，预检）
    print('\n--- 阶段5 交付完整性核验（第一遍，预检）---')
    dv_path = BASE / '_dv.json'
    rd = subprocess.run(
        [PY, 'scripts/audit_8_0/verify_delivery.py',
         '--json-out', str(dv_path),
         '--expect-head', g['input_head']],
        cwd=str(ROOT), capture_output=True, text=True,
        encoding='utf-8', env=env)
    print('[delivery-1] exit=%d（预检，日志不采用此结果）' % rd.returncode)
    for ln in (rd.stdout or '').strip().splitlines()[-2:]:
        print('    ' + ln[:110])

    # ---------------- 阶段6：定稿 manifest（先写入日志占位，供后续核验）
    print('\n--- 阶段6 定稿 manifest（首轮）---')
    # 先写含内容验证与负向测试完整明细的日志；
    # 第三部分（交付核验）在阶段8 覆写为正式结果。
    placeholder = '\n'.join([
        '=== %s 审计验证日志 ===' % g['generation_id'],
        '生成时间: %s' % g['generated_at'],
        '生成ID: %s' % g['generation_id'],
        '输入 HEAD: %s' % g['input_head'],
        '',
        '=' * 60,
        '第一部分：内容验证（scripts/audit_8_0/verify_stats.py）',
        '=' * 60,
        verify_stdout.rstrip(),
        'verify_stats EXIT=%d' % rv.returncode,
        '',
        '=' * 60,
        '第二部分：负向测试（scripts/audit_8_0/negative_test.py）',
        '=' * 60,
        negative_stdout.rstrip(),
        'negative_test EXIT=%d' % rn.returncode,
        '',
        '内容验证: 共 %d 项，通过 %d 项，失败 %d 项，退出码 %d'
        % (vr['checks_total'], vr['checks_passed'],
           vr['checks_failed'], vr['exit_code']),
        '负向测试: %d 项注入，全部识别=%s，全部恢复=%s，退出码 %d'
        % (nr['injection_count'], nr['all_detected'],
           nr['all_restored'], nr['exit_code']),
        '',
        '（第三部分交付核验结果将在核验完成后补入）',
    ]) + '\n'
    (OUT / 'audit_verification_log.txt').write_text(
        placeholder, encoding='utf-8', newline='\n')
    rr = run('manifest', ['scripts/audit_8_0/gen_manifest.py'], show_tail=2)
    if rr.returncode != 0:
        return 1

    # ---------------- 阶段7：交付完整性核验（第二遍，正式）
    print('\n--- 阶段7 交付完整性核验（第二遍，正式）---')
    rd2 = subprocess.run(
        [PY, 'scripts/audit_8_0/verify_delivery.py',
         '--json-out', str(dv_path),
         '--expect-head', g['input_head']],
        cwd=str(ROOT), capture_output=True, text=True,
        encoding='utf-8', env=env)
    print('[delivery-2] exit=%d' % rd2.returncode)
    for ln in (rd2.stdout or '').strip().splitlines()[-2:]:
        print('    ' + ln[:110])
    delivery_stdout = rd2.stdout or ''
    dv = (json.loads(dv_path.read_text(encoding='utf-8'))
          if dv_path.exists() else None)
    if dv:
        print('    checks_total=%d passed=%d failed=%d exit=%d'
              % (dv['checks_total'], dv['checks_passed'],
                 dv['checks_failed'], dv['exit_code']))

    # ---------------- 阶段8：写正式验证日志（记录第二遍正式结果）
    print('\n--- 阶段8 写入正式验证日志 ---')
    log_parts = [
        '=== %s 审计验证日志 ===' % g['generation_id'],
        '生成时间: %s' % g['generated_at'],
        '生成ID: %s' % g['generation_id'],
        '输入 HEAD: %s' % g['input_head'],
        '',
        '=' * 60,
        '第一部分：内容验证（scripts/audit_8_0/verify_stats.py）',
        '=' * 60,
        verify_stdout.rstrip(),
        'verify_stats EXIT=%d' % rv.returncode,
        '',
        '=' * 60,
        '第二部分：负向测试（scripts/audit_8_0/negative_test.py）',
        '=' * 60,
        negative_stdout.rstrip(),
        'negative_test EXIT=%d' % rn.returncode,
        '',
        '=' * 60,
        '第三部分：交付完整性核验（scripts/audit_8_0/verify_delivery.py）',
        '=' * 60,
        delivery_stdout.rstrip(),
        'verify_delivery EXIT=%d' % rd2.returncode,
        '',
        '=' * 60,
        '本次真实执行结果（三部分分开，不得相加）',
        '=' * 60,
        '内容验证    : 共 %d 项，通过 %d 项，失败 %d 项，退出码 %d'
        % (vr['checks_total'], vr['checks_passed'],
           vr['checks_failed'], vr['exit_code']),
        '负向测试    : %d 项注入，全部识别=%s，全部恢复=%s，退出码 %d'
        % (nr['injection_count'], nr['all_detected'],
           nr['all_restored'], nr['exit_code']),
        '交付完整性  : 共 %d 项，通过 %d 项，失败 %d 项，退出码 %d'
        % ((dv['checks_total'], dv['checks_passed'],
            dv['checks_failed'], dv['exit_code']) if dv
           else (0, 0, 0, -1)),
        '',
        '说明：三部分检查对象不同，数量不得相加或合并。',
    ]
    (OUT / 'audit_verification_log.txt').write_text(
        '\n'.join(log_parts) + '\n', encoding='utf-8', newline='\n')
    print('    已写出日志')

    # ---------------- 阶段9：定稿 manifest（消费最终日志与 _dv.json）
    print('\n--- 阶段9 定稿 manifest（最终）---')
    rr = run('manifest-final', ['scripts/audit_8_0/gen_manifest.py'],
             show_tail=2)
    if rr.returncode != 0:
        return 1

    ok = (vr['exit_code'] == 0 and nr['exit_code'] == 0
          and rd2.returncode == 0)
    print()
    print('=' * 66)
    print('内容验证   : %d 通过 / %d 失败 (exit=%d)'
          % (vr['checks_passed'], vr['checks_failed'], vr['exit_code']))
    print('负向测试   : %d 项, all_detected=%s, all_restored=%s'
          % (nr['injection_count'], nr['all_detected'], nr['all_restored']))
    print('交付完整性 : %d 通过 / %d 失败 (exit=%d)'
          % ((dv['checks_passed'], dv['checks_failed'], dv['exit_code'])
             if dv else (0, 0, -1)))
    print('总判定     :', 'PASS' if ok else 'FAIL')
    print('=' * 66)

    # ---------------- 阶段10：清理临时执行文件
    if ok:
        print('\n--- 阶段10 清理临时执行文件 ---')
        targets = ['_vr.json', '_nr.json', '_dv.json', '.generation.json']
        cleaned = []
        for name in targets:
            f = BASE / name
            if f.exists():
                f.unlink()
                cleaned.append(name)
        print('    清理列表: %s' % (', '.join(cleaned) if cleaned else '（无）'))
        print('    逐项存在性检查:')
        all_gone = True
        for name in targets:
            exists = (BASE / name).exists()
            print('      %-20s %s' % (name, '仍存在 ✗' if exists else '不存在 ✓'))
            if exists:
                all_gone = False
        if not all_gone:
            ok = False
    else:
        print('\n--- 阶段10 跳过清理：验证未全绿，保留临时文件供排查 ---')

    return 0 if ok else 1




if __name__ == '__main__':
    sys.exit(main())
