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
    阶段4  预生成 manifest 骨架
    阶段5  交付完整性核验第一遍（预检，不采用其结论）
    阶段6  定稿 manifest 首轮
    阶段7  交付完整性核验第二遍（正式）
    阶段8  写日志占位（含前置明细）
    阶段9  清理临时执行文件（先清理）
    阶段10 写正式日志（含清理结果）
    阶段11 定稿 manifest（快照为清理后真实状态）
    阶段12 终检
    若终检失败 → 修复后从阶段0 重来，绝不沿用旧结果
"""
import json
import os
from datetime import datetime
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = Path(__file__).resolve().parent
OUT = ROOT / 'reports/evidence/phase3B8_0'
PY = str(ROOT / '.venv/Scripts/python.exe')
GIT = r'D:\software\Git\Git\cmd\git.exe'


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
    # 写占位 manifest：确保 verify_stats 的 manifest 相关检查恒被执行，
    # 使内容验证项数与报告状态无关（阶段6 会定稿覆盖）。
    (OUT / 'phase3B8_0_evidence_manifest.json').write_text(
        json.dumps({
            'phase': g['generation_id'],
            'generation_id': g['generation_id'],
            'generated_at': g['generated_at'],
            'input_head': g['input_head'],
            'report_batch': g['generation_id'],
            'audit_verification_log': {},
            'negative_test': {},
            'delivery_verification': {},
            'coverage_metrics': {},
            'coverage_semantics': {},
            'official_fund_evidence': {'funds': []},
            'report_metadata': [],
            'this_round_reports': [],
            'worktree_porcelain': '',
        }, ensure_ascii=False, indent=1) + '\n',
        encoding='utf-8', newline='\n')
    print('    已写占位 manifest（保证检查项数恒定）')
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
    # ============ 阶段8b：固化验证结果（全量 JSON，供 manifest 消费）
    # 五个临时文件的唯一职责：本阶段写出 _frozen.json，
    # 其余四项由前置阶段产出。全部清理记录在此统一管理。
    print('\n--- 阶段8b 固化验证结果 ---')
    frozen = {
        'generation_id': g['generation_id'],
        'generated_at': g['generated_at'],
        'input_head': g['input_head'],
        'content_verification': {
            'kind': vr['kind'],
            'checks_total': vr['checks_total'],
            'checks_passed': vr['checks_passed'],
            'checks_failed': vr['checks_failed'],
            'exit_code': vr['exit_code'],
        },
        'negative_test': {
            'injection_count': nr['injection_count'],
            'all_detected': nr['all_detected'],
            'all_restored': nr['all_restored'],
            'exit_code': nr['exit_code'],
            'injections': nr['injections'],
            'baseline_after_restore_passed':
                nr.get('baseline_after_restore_passed'),
            'restored_files': nr.get('restored_files'),
            'restored_file_count': nr.get('restored_file_count'),
        },
        'delivery_verification': ({
            'kind': dv['kind'],
            'checks_total': dv['checks_total'],
            'checks_passed': dv['checks_passed'],
            'checks_failed': dv['checks_failed'],
            'exit_code': dv['exit_code'],
        } if dv else None),
    }
    (BASE / '_frozen.json').write_text(
        json.dumps(frozen, ensure_ascii=False, indent=1) + '\n',
        encoding='utf-8', newline='\n')
    print('    已固化: _frozen.json')

    # ============ 统一清理状态机
    # 五个临时文件各自只属于一个阶段，先全部清理，再写最终日志与 manifest。
    # 这样日志与 manifest 都能记录「五项全部清理完成」的真实终态，
    # 不存在"日志说后面才清"与"targets 已包含"的矛盾。
    CLEANUP_PLAN = {
        '_vr.json':          {'stage': '阶段9', 'reason': '内容验证结果已固化'},
        '_nr.json':          {'stage': '阶段9', 'reason': '负向测试结果已固化'},
        '_dv.json':          {'stage': '阶段9', 'reason': '交付核验结果已固化'},
        '_frozen.json':      {'stage': '阶段9', 'reason': '已读入进程内存'},
        '.generation.json':  {'stage': '阶段9', 'reason': '生成批次已读入内存'},
    }
    pre_ok = (vr['exit_code'] == 0 and nr['exit_code'] == 0
              and rd2.returncode == 0)
    ok = pre_ok

    print('\n--- 阶段9 统一清理五个临时文件 ---')
    cleanup_time = datetime.now().isoformat()
    cleanup_records = []
    if ok:
        for name, meta_info in CLEANUP_PLAN.items():
            f = BASE / name
            existed_before = f.exists()
            if existed_before:
                f.unlink()
            exists_after = f.exists()
            rec = {
                'file': name,
                'existed_before_cleanup': existed_before,
                'cleanup_stage': meta_info['stage'],
                'removed': existed_before and not exists_after,
                'exists_after_cleanup': exists_after,
                'target_final_state': 'not_exists',
                'reason': meta_info['reason'],
            }
            cleanup_records.append(rec)
            print('    %-20s 清理前=%-5s 已删除=%-5s 清理后=%s'
                  % (name, existed_before, rec['removed'], exists_after))
    else:
        for name, meta_info in CLEANUP_PLAN.items():
            f = BASE / name
            cleanup_records.append({
                'file': name,
                'existed_before_cleanup': f.exists(),
                'cleanup_stage': '跳过（验证未全绿）',
                'removed': False,
                'exists_after_cleanup': f.exists(),
                'target_final_state': 'not_exists',
                'reason': meta_info['reason'],
            })
        print('    跳过清理：验证未全绿，保留临时文件供排查')

    # 最终存在性检查（真实文件系统）
    final_check_at = datetime.now().isoformat()
    final_presence = {r['file']: (BASE / r['file']).exists()
                      for r in cleanup_records}
    still_present = [k for k, v in final_presence.items() if v]
    all_cleared = not still_present
    cleanup_completed = ok and all_cleared
    for r in cleanup_records:
        r['final_exists'] = final_presence[r['file']]
    print('    清理后仍存在: %s' % (still_present if still_present else '（无）'))
    print('    all_cleared=%s cleanup_completed=%s'
          % (all_cleared, cleanup_completed))

    # 清理完成后采集工作区快照（真实反映清理后状态）
    wt_after = subprocess.run([GIT, 'status', '--porcelain'], cwd=str(ROOT),
                              capture_output=True, text=True).stdout.strip()

    # ============ 阶段10：写正式日志（含五项完整清理记录）
    print('\n--- 阶段10 写入正式验证日志 ---')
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
        '第四部分：临时执行文件清理结果（阶段9 统一执行，五项）',
        '=' * 60,
        '清理时点: %s' % cleanup_time,
        '最终检查时点: %s' % final_check_at,
        '',
        '| 文件 | 清理前存在 | 清理阶段 | 实际删除 | 清理后存在 | 最终检查 |',
        '| --- | --- | --- | --- | --- | --- |',
    ]
    for r in cleanup_records:
        log_parts.append(
            '| `%s` | %s | %s | %s | %s | %s |'
            % (r['file'],
               '是' if r['existed_before_cleanup'] else '否',
               r['cleanup_stage'],
               '是' if r['removed'] else '否',
               '是' if r['exists_after_cleanup'] else '否',
               '**不存在**' if not r['final_exists'] else '**仍存在**'))
    log_parts += [
        '',
        '最终仍存在的临时文件: %s'
        % ('、'.join(still_present) if still_present else '无'),
        'cleanup_completed: %s' % cleanup_completed,
        'all_cleared: %s' % all_cleared,
        '',
        '=' * 60,
        '本次真实执行结果（四部分分开，不得相加）',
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
        '临时文件清理: cleanup_completed=%s, all_cleared=%s'
        % (cleanup_completed, all_cleared),
        '',
        '说明：前三部分检查对象不同，数量不得相加或合并。',
    ]
    (OUT / 'audit_verification_log.txt').write_text(
        '\n'.join(log_parts) + '\n', encoding='utf-8', newline='\n')
    print('    已写出日志（含五项清理记录）')

    # ============ 阶段11：定稿 manifest（清理已完成 + 日志已定稿）
    print('\n--- 阶段11 定稿 manifest ---')
    env_m = dict(env)
    env_m['AUDIT_FROZEN_JSON'] = json.dumps(frozen, ensure_ascii=False)
    env_m['AUDIT_CLEANUP_JSON'] = json.dumps({
        'targets': cleanup_records,
        'cleanup_time': cleanup_time,
        'final_verified_at': final_check_at,
        'cleanup_completed': cleanup_completed,
    }, ensure_ascii=False)
    rr = subprocess.run(
        [PY, 'scripts/audit_8_0/gen_manifest.py'],
        cwd=str(ROOT), capture_output=True, text=True,
        encoding='utf-8', env=env_m)
    print('[manifest-final] exit=%d' % rr.returncode)
    for ln in (rr.stdout or '').strip().splitlines()[-2:]:
        print('    ' + ln[:110])
    if rr.returncode != 0:
        print((rr.stderr or '')[-600:])
    if rr.returncode != 0:
        return 1

    # ============ 阶段12：终检
    print('\n--- 阶段12 终检 ---')
    rt = subprocess.run(
        [PY, 'scripts/audit_8_0/verify_delivery.py',
         '--expect-head', g['input_head'], '--strict-cleanup'],
        cwd=str(ROOT), capture_output=True, text=True,
        encoding='utf-8', env=env)
    print('[final] exit=%d' % rt.returncode)
    for ln in (rt.stdout or '').strip().splitlines()[-3:]:
        print('    ' + ln[:110])

    ok = (vr['exit_code'] == 0 and nr['exit_code'] == 0
          and rd2.returncode == 0 and rt.returncode == 0
          and cleanup_completed)
    print()
    print('=' * 66)
    print('内容验证   : %d 通过 / %d 失败 (exit=%d)'
          % (vr['checks_passed'], vr['checks_failed'], vr['exit_code']))
    print('负向测试   : %d 项, all_detected=%s, all_restored=%s'
          % (nr['injection_count'], nr['all_detected'], nr['all_restored']))
    print('交付完整性 : %d 通过 / %d 失败 (exit=%d)'
          % ((dv['checks_passed'], dv['checks_failed'], dv['exit_code'])
             if dv else (0, 0, -1)))
    print('临时清理   : cleanup_completed=%s all_cleared=%s'
          % (cleanup_completed, all_cleared))
    print('终检       : exit=%d' % rt.returncode)
    print('总判定     :', 'PASS' if ok else 'FAIL')
    print('=' * 66)

    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
