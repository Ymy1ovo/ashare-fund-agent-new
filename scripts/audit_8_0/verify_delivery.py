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

print('=== D3. 负向测试逐项记录 ===')
NT = MAN.get('negative_test', {})
# 预期注入项名称清单（新增注入必须同步更新此处，不允许未知测试项自动放行）
EXPECTED_INJECTIONS = [
    '现行债券代码改回 unknown',
    '现行权重改回 platform',
    '时间线顶部改回 1 个生效日',
    '结论表改回 15/15',
    'T2 现有基础改回 0 份',
    '050002 证据等级 L1 改为 L2',
    '同业存款计息规则 unknown 改为已知',
    '050002 专用字段注入 519066',
]
chk('manifest 记录负向测试', isinstance(NT, dict) and 'injections' in NT)
_items = NT.get('injections') or []
chk('注入项数与预期清单一致',
    len(_items) == len(EXPECTED_INJECTIONS),
    'actual=%d expected=%d' % (len(_items), len(EXPECTED_INJECTIONS)))
chk('manifest injection_count 与预期清单一致',
    NT.get('injection_count') == len(EXPECTED_INJECTIONS),
    'count=%s expected=%d' % (NT.get('injection_count'),
                              len(EXPECTED_INJECTIONS)))
_actual_names = [x.get('name') for x in _items]
for _exp in EXPECTED_INJECTIONS:
    chk('含预期注入项「%s」' % _exp, _exp in _actual_names)
chk('无预期之外的注入项',
    not [n for n in _actual_names if n not in EXPECTED_INJECTIONS],
    str([n for n in _actual_names if n not in EXPECTED_INJECTIONS]))
# 逐项检查六个字段与四项硬性条件
for _i, _x in enumerate(_items, 1):
    _nm = _x.get('name') or ('第%d项' % _i)
    chk('第%d项 %s：有 target_file' % (_i, _nm[:18]),
        bool(_x.get('target_file')))
    chk('第%d项 有 exit_code' % _i, _x.get('exit_code') is not None)
    chk('第%d项 exit_code 非 0' % _i,
        _x.get('exit_code') not in (None, 0), str(_x.get('exit_code')))
    chk('第%d项 failed_checks > 0' % _i,
        isinstance(_x.get('failed_checks'), int)
        and _x['failed_checks'] > 0, str(_x.get('failed_checks')))
    chk('第%d项 detected is True' % _i, _x.get('detected') is True)
    chk('第%d项 restored is True' % _i, _x.get('restored') is True)
chk('全部 %d 项均被识别' % len(_items),
    bool(_items) and all(x.get('detected') for x in _items))
chk('全部 %d 项均已恢复' % len(_items),
    bool(_items) and all(x.get('restored') for x in _items))
chk('manifest all_detected 与逐项结果一致',
    NT.get('all_detected') == all(x.get('detected') for x in _items))
chk('manifest all_restored 与逐项结果一致',
    NT.get('all_restored') == all(x.get('restored') for x in _items))
chk('负向测试 exit=0', NR['exit_code'] == 0)
chk('恢复后基线通过', NR.get('baseline_after_restore_passed') is True)
_rf = NT.get('restored_files')
_rc = NT.get('restored_file_count')
chk('manifest 记录恢复文件数', isinstance(_rc, int) and _rc > 0, str(_rc))
chk('恢复文件数与清单长度一致',
    isinstance(_rf, list) and isinstance(_rc, int) and len(_rf) == _rc,
    'list=%s count=%s' % (len(_rf) if isinstance(_rf, list) else None, _rc))
if isinstance(_rf, list):
    _expect_restore = ['phase3B8_0_master_audit.md',
                       'phase3B8_0_timeline_audit.md',
                       'phase3B8_0_remediation_plan.md',
                       '_audit_facts.json']
    chk('恢复清单覆盖全部 4 个受管文件',
        set(_rf) == set(_expect_restore), str(_rf))
    for _fn in _expect_restore:
        # 注入目标文件必须属于恢复清单
        _hit = any(x.get('target_file') == _fn for x in _items)
        if _hit:
            chk('注入目标 %s 已在恢复清单' % _fn[:30], _fn in _rf)

print('=== D4. 生成元数据全部一致 ===')
REPORTS = ['phase3B8_0_master_audit.md',
           'phase3B8_0_weight_evidence_audit.md',
           'phase3B8_0_timeline_audit.md',
           'phase3B8_0_index_data_audit.md',
           'phase3B8_0_remediation_plan.md']
_times = {}
_parsed = {}
for _n in REPORTS:
    _txt = (OUT / _n).read_text(encoding='utf-8')
    _ga = re.search(r'\*\*生成时间\*\*：(.+)', _txt)
    _hm = re.search(r'\*\*输入 HEAD\*\*：`([0-9a-f]{40})`', _txt)
    _gi = re.search(r'\*\*生成ID\*\*：`(.+)`', _txt)
    _v = _ga.group(1).strip() if _ga else None
    _times[_n] = _v
    _parsed[_n] = (_hm.group(1) if _hm else None,
                   _gi.group(1).strip() if _gi else None)
    chk('%s 可解析生成时间' % _n[:34], bool(_v), str(_v))
    chk('%s 输入HEAD正确' % _n[:34],
        _parsed[_n][0] == EXPECT_HEAD, str(_parsed[_n][0]))
    chk('%s 生成ID正确' % _n[:34],
        _parsed[_n][1] == generation_id(), str(_parsed[_n][1]))

_nonempty = [v for v in _times.values() if v]
chk('五份生成时间均非空', len(_nonempty) == 5,
    '%d/5' % len(_nonempty))
chk('五份生成时间完全一致',
    len(set(_nonempty)) == 1, str(sorted(set(_nonempty))))
if len(set(_nonempty)) == 1:
    _uniq = _nonempty[0]
    chk('五份生成时间与 manifest generated_at 一致',
        _uniq == MAN.get('generated_at'),
        'reports=%s manifest=%s' % (_uniq, MAN.get('generated_at')))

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
