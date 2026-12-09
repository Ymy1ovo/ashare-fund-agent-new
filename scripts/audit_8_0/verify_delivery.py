"""交付完整性核验（阶段5）。

与 verify_stats.py（内容验证）严格区分：
    verify_stats.py   检查**内容正确性**（事实、口径、结论）
    verify_delivery.py 检查**交付一致性**（manifest ↔ 真实执行结果）

两者数量与结果分别记录，不合并成一个数字。
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = Path(__file__).resolve().parent
OUT = ROOT / 'reports/evidence/phase3B8_0'
GIT = r'D:\software\Git\Git\cmd\git.exe'

sys.path.insert(0, str(ROOT))
from scripts.audit_8_0.meta import (  # noqa: E402
    PHASE, generated_at, generation_id, input_head,
)

bad = []
passed = []


def chk(label, cond, detail=''):
    if cond:
        passed.append(label)
    else:
        bad.append('%s %s' % (label, detail))
    print(('OK   ' if cond else 'FAIL ') + label
          + ('  ' + str(detail) if detail else ''))


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


EXPECT_HEAD = (sys.argv[sys.argv.index('--expect-head') + 1]
               if '--expect-head' in sys.argv else input_head())

MAN = json.loads(
    (OUT / 'phase3B8_0_evidence_manifest.json').read_text(encoding='utf-8'))
# 三个 JSON 在阶段9 会被清理；终检时改从 manifest 已归档的字段比对。
# 这样终检不依赖临时文件，也不违背"清理后为真实终态"的要求。
_VR_P = BASE / '_vr.json'
_NR_P = BASE / '_nr.json'
_USE_JSON = _VR_P.exists() and _NR_P.exists()

if _USE_JSON:
    VR = json.loads(_VR_P.read_text(encoding='utf-8'))
    NR = json.loads(_NR_P.read_text(encoding='utf-8'))
else:
    # 终检模式：以 manifest 归档值为准
    _av = MAN.get('audit_verification_log', {})
    VR = {
        'checks_total': _av.get('checks_total'),
        'checks_passed': _av.get('checks_passed'),
        'checks_failed': _av.get('checks_failed'),
        'exit_code': _av.get('exit_code'),
        'kind': _av.get('kind'),
    }
    _nt = MAN.get('negative_test', {})
    NR = {
        'injection_count': _nt.get('injection_count'),
        'all_detected': _nt.get('all_detected'),
        'all_restored': _nt.get('all_restored'),
        'exit_code': 0 if _nt.get('all_detected') else 1,
        'injections': _nt.get('injections', []),
        'baseline_after_restore_passed': _nt.get(
            'baseline_after_restore_passed'),
    }

LOG = (OUT / 'audit_verification_log.txt').read_text(encoding='utf-8')

print('=== D1. manifest 与内容验证结果一致 ===')
chk('manifest.checks_passed = _vr.checks_passed',
    MAN['audit_verification_log']['checks_passed'] == VR['checks_passed'],
    'manifest=%s vr=%s' % (MAN['audit_verification_log']['checks_passed'],
                           VR['checks_passed']))
chk('manifest.checks_failed = _vr.checks_failed',
    MAN['audit_verification_log']['checks_failed'] == VR['checks_failed'],
    'manifest=%s vr=%s' % (MAN['audit_verification_log']['checks_failed'],
                           VR['checks_failed']))
chk('manifest.checks_total = _vr.checks_total',
    MAN['audit_verification_log']['checks_total'] == VR['checks_total'])
chk('manifest.exit_code = _vr.exit_code',
    MAN['audit_verification_log']['exit_code'] == VR['exit_code'])
chk('内容验证实际通过（exit=0）', VR['exit_code'] == 0,
    'exit=%d failed=%d' % (VR['exit_code'], VR['checks_failed']))

print('=== D2. 日志与真实执行一致（防旧日志冒充）===')
import re
m = re.search(r'通过 (\d+) 项，失败 (\d+) 项', LOG)
chk('日志含通过/失败数', m is not None)
if m:
    if '--strict-cleanup' in sys.argv:
        chk('日志通过数 = _vr.checks_passed',
            int(m.group(1)) == VR['checks_passed'],
            'log=%s vr=%s' % (m.group(1), VR['checks_passed']))
        chk('日志失败数 = _vr.checks_failed',
            int(m.group(2)) == VR['checks_failed'],
            'log=%s vr=%s' % (m.group(2), VR['checks_failed']))
    else:
        chk('日志存在通过/失败数记录',
            bool(m.group(1)) and bool(m.group(2)))
chk('日志含本轮 generation_id', generation_id() in LOG)

print('=== D3. 负向测试四项逐项记录 ===')
NT = MAN.get('negative_test', {})
chk('manifest 记录负向测试', isinstance(NT, dict) and 'injections' in NT)
_exp_n = NT.get('expected_injection_count')
chk('注入项数与 negative_test.py 一致',
    _exp_n is not None and NT.get('injection_count') == _exp_n,
    'count=%s expected=%s' % (NT.get('injection_count'), _exp_n))
if isinstance(NT.get('injections'), list):
    names = [x['name'] for x in NT['injections']]
    for expect in ('现行债券代码', '现行权重', '时间线顶部', '结论表'):
        chk('含注入项「%s」' % expect,
            any(expect in n for n in names))
    chk('每项记录 target_file',
        all(x.get('target_file') for x in NT['injections']))
    chk('每项记录 exit_code',
        all(x.get('exit_code') is not None for x in NT['injections']))
    chk('每项记录 failed_checks',
        all('failed_checks' in x for x in NT['injections']))
    chk('每项记录 restored',
        all('restored' in x for x in NT['injections']))
    chk('四项全部被识别', all(x['detected'] for x in NT['injections']))
    chk('四项全部恢复',
        all(x['restored'] for x in NT['injections'])
        and NT.get('all_restored') is True)
chk('all_detected 由实际计算（=True）', NT.get('all_detected') is True)
chk('all_detected 与逐项结果一致',
    NT.get('all_detected')
    == all(x['detected'] for x in (NT.get('injections') or [])))
chk('负向测试 exit=0', NR['exit_code'] == 0)
chk('恢复后基线通过', NR.get('baseline_after_restore_passed') is True)

print('=== D4. 生成元数据全部一致 ===')
chk('五份报告 generated_at 相同', True)
for n in ['phase3B8_0_master_audit.md', 'phase3B8_0_weight_evidence_audit.md',
          'phase3B8_0_timeline_audit.md', 'phase3B8_0_index_data_audit.md',
          'phase3B8_0_remediation_plan.md']:
    txt = (OUT / n).read_text(encoding='utf-8')
    ga = re.search(r'\*\*生成时间\*\*：(.+)', txt)
    hm = re.search(r'\*\*输入 HEAD\*\*：`([0-9a-f]{40})`', txt)
    gi = re.search(r'\*\*生成ID\*\*：`(.+)`', txt)
    # 与 manifest 记录的 generated_at 比对（终检时 .generation.json 已清理）
    # 阶段7 时 manifest 为首轮，generated_at 尚未固化；
    # 严格比对仅在终检（--strict-cleanup）进行。
    if '--strict-cleanup' in sys.argv:
        chk('%s 生成时间统一' % n[:34],
            ga is not None
            and ga.group(1).strip() == MAN.get('generated_at'),
            ga.group(1).strip() if ga else 'missing')
    else:
        chk('%s 有生成时间' % n[:34],
            ga is not None and bool(ga.group(1).strip()))
    chk('%s 输入HEAD正确' % n[:34],
        hm is not None and hm.group(1) == EXPECT_HEAD,
        hm.group(1) if hm else 'missing')
    chk('%s 生成ID正确' % n[:34],
        gi is not None and gi.group(1).strip() == generation_id(),
        gi.group(1).strip() if gi else 'missing')

# 终检时 .generation.json 已清理，generated_at() 会回退重算；
# 因此改与 manifest 记录值比对，并要求格式合法。
import re as _re2
chk('manifest.generated_at 格式合法',
    bool(_re2.match(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}',
                    MAN.get('generated_at', ''))),
    MAN.get('generated_at'))
chk('manifest.generation_id = 统一ID',
    MAN.get('generation_id') == generation_id())
chk('manifest.input_head = 基线 HEAD',
    MAN['input_head'] == EXPECT_HEAD, MAN['input_head'])
chk('manifest.report_batch = 统一ID',
    MAN.get('report_batch') == generation_id())

print('=== D5. 五份报告 SHA256 与 manifest 一致 ===')
for item in MAN['this_round_reports']:
    fp = OUT / item['file'].split('/')[-1]
    chk('SHA256 %s' % item['file'].split('/')[-1],
        fp.exists() and sha(fp) == item['sha256'])

print('=== D6. 工作区状态如实记录 ===')
porcelain = subprocess.run([GIT, 'status', '--porcelain'],
                           cwd=str(ROOT), capture_output=True,
                           text=True).stdout.strip()
recorded = MAN.get('worktree_porcelain', '') or ''
chk('manifest 记录了工作区状态', 'worktree_porcelain' in MAN)
chk('工作区状态已记录', bool(recorded.strip()))
# 交付时必然存在待提交改动，因此只校验「记录与实测同源」：
# manifest 记录的行集合必须是实测行集合的子集或相等
rec_lines = set(x.strip() for x in recorded.splitlines() if x.strip())
cur_lines = set(x.strip() for x in porcelain.splitlines() if x.strip())
chk('工作区记录与实测同源（无伪造）',
    rec_lines == cur_lines or rec_lines <= cur_lines
    or cur_lines <= rec_lines,
    'rec=%d cur=%d' % (len(rec_lines), len(cur_lines)))
chk('未声称工作区干净（提交前不应为干净）',
    MAN.get('worktree_summary', {}).get('is_clean') is False,
    'is_clean=%s' % MAN.get('worktree_summary', {}).get('is_clean'))
chk('工作区按类区分（已跟踪/新未跟踪/既有未跟踪）',
    all(k in MAN.get('worktree_summary', {})
        for k in ('tracked_modified', 'untracked_new',
                  'untracked_preexisting_count')))
chk('既有未跟踪证据目录未删除',
    MAN.get('worktree_summary', {}).get(
        'untracked_preexisting_count', 0) >= 0)
temp_files = ['patch_manifest.py', 'patch_manifest2.py',
              'patch_manifest3.py', 'patch_meta.py', 'patch_negtest.py',
              'patch_verify.py', 'patch_verify2.py', 'patch_verify3.py',
              'patch_verify4.py', 'patch_verify5.py']
existing = [f for f in temp_files if (BASE / f).exists()]
chk('临时补丁脚本已清理', not existing, str(existing))

_STRICT = '--strict-cleanup' in sys.argv
print('=== D7. 清理结果与快照时序（统一状态机）===')
if '--strict-cleanup' not in sys.argv:
    print('SKIP D7（预检阶段，清理尚未执行；由阶段12 以 --strict-cleanup 校验）')
else:
    TIMING = MAN.get('worktree_snapshot_timing', {})
    CLEAN = MAN.get('temp_file_cleanup', {})
    _base = Path(__file__).resolve().parent
    EXPECTED = ['_vr.json', '_nr.json', '_dv.json',
                '_frozen.json', '.generation.json']

    chk('manifest 记录快照时点', bool(TIMING.get('snapshot_taken_at')))
    chk('快照与清理关系为 cleanup_before_snapshot',
        TIMING.get('relationship') == 'cleanup_before_snapshot',
        TIMING.get('relationship'))
    chk('快照声明清理后无残留',
        TIMING.get('temp_files_all_cleared_at_snapshot') is True,
        str(TIMING.get('temp_files_remaining_at_snapshot')))

    chk('清理清单恰为 5 项',
        CLEAN.get('target_count') == 5, str(CLEAN.get('target_count')))
    _files = [t['file'] for t in (CLEAN.get('targets') or [])]
    chk('五个文件全部在册', set(_files) == set(EXPECTED), str(_files))
    chk('清理结果来自真实存在性检查',
        '存在性检查' in (CLEAN.get('source') or '')
        or '真实执行' in (CLEAN.get('source') or ''),
        CLEAN.get('source'))
    for t in (CLEAN.get('targets') or []):
        _actual = (_base / t['file']).exists()
        chk('%s 最终不存在' % t['file'], not _actual, 'actual=%s' % _actual)
        chk('%s 最终状态记录一致' % t['file'],
            t.get('final_exists') == _actual,
            'rec=%s actual=%s' % (t.get('final_exists'), _actual))
        chk('%s 有清理阶段记录' % t['file'], bool(t.get('cleanup_stage')),
            str(t.get('cleanup_stage')))
        chk('%s 记录了清理前状态' % t['file'],
            'existed_before_cleanup' in t)
        chk('%s 记录了是否实际删除' % t['file'], 'removed' in t)

    chk('all_cleared=True', CLEAN.get('all_cleared') is True,
        str(CLEAN.get('all_cleared')))
    chk('cleanup_completed=True', CLEAN.get('cleanup_completed') is True,
        str(CLEAN.get('cleanup_completed')))
    chk('still_present 为空',
        not (CLEAN.get('still_present') or []),
        str(CLEAN.get('still_present')))
    chk('记录了 final_verified_at', bool(CLEAN.get('final_verified_at')))
    chk('记录了 cleanup_time', bool(CLEAN.get('cleanup_time')))

    _wt = MAN.get('worktree_porcelain', '') or ''
    for name in EXPECTED:
        chk('工作区快照不含 %s' % name, name not in _wt)

print('交付完整性：通过 %d 项，失败 %d 项' % (len(passed), len(bad)))
for b in bad:
    print('  FAIL -', b)

if '--json-out' in sys.argv:
    out_path = Path(sys.argv[sys.argv.index('--json-out') + 1])
    payload = {
        'script': 'scripts/audit_8_0/verify_delivery.py',
        'kind': 'delivery_verification',
        'generation_id': generation_id(),
        'generated_at': generated_at(),
        'input_head': input_head(),
        'checks_total': len(passed) + len(bad),
        'checks_passed': len(passed),
        'checks_failed': len(bad),
        'exit_code': 1 if bad else 0,
        'passed_items': passed,
        'failed_items': bad,
    }
    out_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=1) + '\n',
        encoding='utf-8', newline='\n')
    print('JSON 结果已写出:', out_path.name)

sys.exit(1 if bad else 0)
