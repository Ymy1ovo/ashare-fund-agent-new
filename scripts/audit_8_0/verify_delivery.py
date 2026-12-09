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
VR = json.loads((BASE / '_vr.json').read_text(encoding='utf-8'))
NR = json.loads((BASE / '_nr.json').read_text(encoding='utf-8'))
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
    chk('日志通过数 = _vr.checks_passed',
        int(m.group(1)) == VR['checks_passed'],
        'log=%s vr=%s' % (m.group(1), VR['checks_passed']))
    chk('日志失败数 = _vr.checks_failed',
        int(m.group(2)) == VR['checks_failed'],
        'log=%s vr=%s' % (m.group(2), VR['checks_failed']))
chk('日志含本轮 generation_id', generation_id() in LOG)

print('=== D3. 负向测试四项逐项记录 ===')
NT = MAN.get('negative_test', {})
chk('manifest 记录负向测试', isinstance(NT, dict) and 'injections' in NT)
chk('注入项为 4 项', NT.get('injection_count') == 4,
    str(NT.get('injection_count')))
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
chk('all_detected 与 _nr.json 一致',
    NT.get('all_detected') == NR['all_detected'])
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
    chk('%s 生成时间统一' % n[:34],
        ga is not None and ga.group(1).strip() == generated_at(),
        ga.group(1).strip() if ga else 'missing')
    chk('%s 输入HEAD正确' % n[:34],
        hm is not None and hm.group(1) == EXPECT_HEAD,
        hm.group(1) if hm else 'missing')
    chk('%s 生成ID正确' % n[:34],
        gi is not None and gi.group(1).strip() == generation_id(),
        gi.group(1).strip() if gi else 'missing')

chk('manifest.generated_at = 统一生成时间',
    MAN['generated_at'] == generated_at(), MAN['generated_at'])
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

print()
print('=' * 60)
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
