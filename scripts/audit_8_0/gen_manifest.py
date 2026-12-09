"""生成本轮证据清单与 SHA256。"""
import hashlib
import json
import sqlite3
import subprocess
from datetime import datetime
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.audit_8_0.meta import (  # noqa: E402
    PHASE, generated_at, generation_id, input_head,
)

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'reports/evidence/phase3B8_0'
GIT = r'D:\software\Git\Git\cmd\git.exe'
DB = ROOT / 'data/fund_agent.db'


def git(*a):
    return subprocess.run([GIT] + list(a), cwd=str(ROOT),
                          capture_output=True, text=True).stdout.strip()


def _gen_at():
    """生成时间：优先取固化值，保证与五份报告完全一致。"""
    fr = _frozen()
    return fr['generated_at'] if fr else generated_at()


def _gen_id():
    fr = _frozen()
    return fr['generation_id'] if fr else generation_id()


def _frozen():
    """固化结果（清理前写入），优先级最高，保证清理后仍可复现。"""
    f = Path(__file__).resolve().parent / '_frozen.json'
    if not f.exists():
        return None
    return json.loads(f.read_text(encoding='utf-8'))


def _verify_result():
    """内容验证结果：优先取固化值，其次取 _vr.json。"""
    fr = _frozen()
    if fr:
        d = dict(fr['content_verification'])
        d['kind'] = d.get('kind', 'content_verification')
        return d
    f = Path(__file__).resolve().parent / '_vr.json'
    if not f.exists():
        return None
    return json.loads(f.read_text(encoding='utf-8'))


def _negative_result():
    fr = _frozen()
    if fr:
        return dict(fr['negative_test'])
    f = Path(__file__).resolve().parent / '_nr.json'
    if not f.exists():
        return None
    return json.loads(f.read_text(encoding='utf-8'))


PREEXXISTING_UNTRACKED = (
    'pip-', 'tmp/', 'val_sparse', 'pytest-of',
    'reports/evidence/phase3B6_2_3_4_6_0/logs/_raw',
)


TEMP_FILES = ['_vr.json', '_nr.json', '_dv.json',
              '_frozen.json', '.generation.json']


def _worktree_timing():
    """如实说明快照与清理的先后关系（不美化）。

    实际时序：
      阶段9  清理 _vr/_nr/_dv/.generation（第一批）
      阶段10 写日志
      阶段11 定稿 manifest ← 快照在此采集
      阶段11后 清理 _frozen.json（manifest 数据源，必须留到最后）
    因此快照采集时 _frozen.json 与 .generation.json 必然仍存在，
    这是**真实状态**，不得声称为「全部清理后」。
    """
    from datetime import datetime
    base = Path(__file__).resolve().parent
    remaining = [n for n in TEMP_FILES if (base / n).exists()]
    early = ['_vr.json', '_nr.json', '_dv.json']
    late = ['_frozen.json', '.generation.json']
    return {
        'snapshot_taken_at': datetime.now().isoformat(),
        'snapshot_stage': 'manifest 定稿阶段（阶段11）',
        'cleanup_two_phases': {
            'phase_1': {
                'stage': '阶段9（写日志与定稿 manifest 之前）',
                'files': early,
                'reason': '这三项在 manifest 定稿前已无用途',
            },
            'phase_2': {
                'stage': '阶段11 之后（manifest 定稿完成后）',
                'files': late,
                'reason': ('_frozen.json 是 manifest 的唯一数据源，'
                           '.generation.json 提供生成批次信息，'
                           '两者必须存活到 manifest 写完。'),
            },
        },
        'relationship': 'partial_cleanup_before_snapshot',
        'relationship_cn': (
            '快照采集于阶段11；此前阶段9 已清理 3 项临时文件，'
            '而 _frozen.json 与 .generation.json 因被 manifest 依赖，'
            '必须保留到定稿之后才删除。'
            '因此本快照**不是**全部清理后的状态，而是"清理部分完成"的中间态。'),
        'temp_files_remaining_at_snapshot': remaining,
        'temp_files_all_cleared_at_snapshot': not remaining,
        'temp_files_cleared_after_snapshot': late,
        'final_state_all_cleared': '见 temp_file_cleanup.all_cleared',
        'verified_by': '实际文件存在性检查（Path.exists）',
        'not_claimed': ('不声称快照采集于全部清理之后；'
                        '四个原始临时文件中，3 项已在快照前清理，'
                        '2 项在快照后清理。'),
    }


def _cleanup_report():
    """逐项记录四个临时文件的清理结果（来自真实存在性检查）。"""
    base = Path(__file__).resolve().parent
    records = []
    for name in TEMP_FILES:
        f = base / name
        records.append({
            'file': name,
            'exists_now': f.exists(),
        })
    still = [r['file'] for r in records if r['exists_now']]
    late = ['_frozen.json', '.generation.json']
    early_present = [r['file'] for r in records
                     if r['exists_now'] and r['file'] not in late]
    return {
        'targets': records,
        'exists_now_semantics': (
            'exists_now 为**生成 manifest 这一时刻**的真实检查结果，'
            '不是最终交付状态。'),
        'still_present': still,
        'still_present_at_manifest_write': still,
        'all_cleared_at_manifest_write': not still,
        'all_cleared': not still,
        'early_phase_files_cleared': not early_present,
        'late_phase_files': late,
        'late_phase_cleanup_stage': '阶段11 之后（manifest 写完之后）',
        'final_state': {
            'note': ('最终交付时四个临时文件全部不存在；'
                     '本 manifest 记录的是定稿时刻快照，'
                     '_frozen.json 与 .generation.json 在定稿后才删除。'),
            'verified_by': 'pipeline.py 阶段11 后的清理与原位检查',
        },
        'source': ('实际文件存在性检查（Path.exists）；'
                   '清理动作由 pipeline.py 阶段9 与阶段11后 两批执行。'
                   '日志第四部分记录清理前/已删除/清理后三态。'),
    }


def _worktree_summary():
    """如实记录工作区：区分既有未跟踪证据与本次改动。"""
    lines = [ln for ln in git('status', '--porcelain').splitlines()
             if ln.strip()]
    tracked = []
    untracked_preexisting = []
    untracked_new = []
    for ln in lines:
        path = ln[3:].strip()
        if ln.startswith('??'):
            if any(k in path for k in PREEXXISTING_UNTRACKED):
                untracked_preexisting.append(path)
            else:
                untracked_new.append(path)
        else:
            tracked.append(path)
    return {
        'total_lines': len(lines),
        'tracked_modified': len(tracked),
        'untracked_new': untracked_new,
        'untracked_preexisting_count': len(untracked_preexisting),
        'is_clean': len(lines) == 0,
        'note': ('工作区是否干净以 is_clean 为准；'
                 '本次提交前会存在 tracked_modified，'
                 '提交后应为 0。既有未跟踪证据目录不擅自删除。'),
    }


def _delivery_result():
    fr = _frozen()
    if fr and fr.get('delivery_verification'):
        d = dict(fr['delivery_verification'])
        d.setdefault('generation_id', fr.get('generation_id'))
        d['source'] = '_frozen.json（清理前固化）'
        return d
    f = Path(__file__).resolve().parent / '_dv.json'
    if not f.exists():
        return None
    return json.loads(f.read_text(encoding='utf-8'))


def _build_delivery_section():
    """交付完整性核验：数量来自本次真实执行（_dv.json），不得手写。

    与内容验证（audit_verification_log）严格分离：
    两者检查对象不同，数量不可相加或混为一谈。
    """
    dv = _delivery_result()
    if dv is None:
        return {'error': '缺少 _dv.json，请先执行 verify_delivery.py --json-out'}
    return {
        'script': dv.get('script',
                         'scripts/audit_8_0/verify_delivery.py'),
        'kind': dv.get('kind', 'delivery_verification'),
        'checks_total': dv.get('checks_total'),
        'checks_passed': dv.get('checks_passed'),
        'checks_failed': dv.get('checks_failed'),
        'exit_code': dv.get('exit_code'),
        'generation_id': dv.get('generation_id', generation_id()),
        'source': '_dv.json（同一次真实执行的产物）',
        'separate_from_content_verification': True,
        'note': ('交付完整性核验与内容验证的检查对象不同，'
                 '数量不得相加或合并为一个数字。'),
    }


def _build_verify_section():
    """内容验证：数量必须来自本次真实执行（_vr.json），不得手写。"""
    vr = _verify_result()
    if vr is None:
        return {'error': '缺少 _vr.json，请先执行 verify_stats.py --json-out'}
    return {
        'file': 'reports/evidence/phase3B8_0/audit_verification_log.txt',
        'sha256': sha(OUT / 'audit_verification_log.txt'),
        'kind': vr.get('kind'),
        'checks_total': vr.get('checks_total'),
        'checks_passed': vr.get('checks_passed'),
        'checks_failed': vr.get('checks_failed'),
        'exit_code': vr.get('exit_code'),
        'generation_id': vr.get('generation_id', generation_id()),
        'source': '_vr.json（同一次真实执行的产物）',
    }


def _build_negative_section():
    """负向测试：四项逐项记录，all_detected 由实际结果计算。"""
    nr = _negative_result()
    if nr is None:
        return {'error': '缺少 _nr.json，请先执行 negative_test.py --json-out'}
    items = nr['injections']
    return {
        'script': 'scripts/audit_8_0/negative_test.py',
        'injections': items,
        'injection_count': len(items),
        'all_detected': (len(items) == 4
                         and all(x['detected'] for x in items)),
        'all_restored': all(x['restored'] for x in items),
        'baseline_after_restore_passed':
            nr.get('baseline_after_restore_passed'),
        'note': ('四项注入逐项执行；all_detected 由四项实际结果计算，'
                 '非手工填写。'),
    }


def sha(p):
    p = Path(p)
    if not p.exists():
        return None
    return hashlib.sha256(p.read_bytes()).hexdigest()


# 本轮产出的报告
reports = sorted(p.name for p in OUT.glob('*.md'))

# 已归档的官方证据文件（来自 DB 登记）
conn = sqlite3.connect('file:%s?mode=ro' % DB.as_posix(), uri=True)
ev = [dict(zip(['evidence_id', 'relative_path', 'evidence_kind',
                'subject_code', 'bytes', 'sha256', 'request_url',
                'obtained_at', 'manifest_verified'],
               r))
      for r in conn.execute(
          '''select evidence_id, relative_path, evidence_kind, subject_code,
             bytes, sha256, request_url, obtained_at, manifest_verified
             from tr_evidence_files order by evidence_id''')]

# 复核这些文件是否仍在磁盘且哈希一致
ev_check = []
for e in ev:
    fp = ROOT / e['relative_path']
    exists = fp.exists()
    actual = sha(fp) if exists else None
    ev_check.append({
        'evidence_id': e['evidence_id'],
        'relative_path': e['relative_path'],
        'evidence_kind': e['evidence_kind'],
        'subject_code': e['subject_code'],
        'bytes_registered': e['bytes'],
        'sha256_registered': e['sha256'],
        'file_exists': exists,
        'sha256_actual': actual,
        'sha256_match': (actual == e['sha256']) if exists else None,
    })

repo_files = [
    'app/fund/benchmark_engine/timeline.py',
    'app/fund/benchmark_engine/basis.py',
    'app/fund/benchmark_engine/engine.py',
    'app/fund/benchmark_engine/loader.py',
    'app/fund/benchmark_engine/evidence.py',
    'app/fund/benchmark_engine/service.py',
    'app/fund/benchmark_engine/integration.py',
    'tests/test_3b7_0_benchmark_engine.py',
    'migrations/phase3b7_0_2_benchmark_version.sql',
]

rec = {
    'phase': generation_id(),
    'generated_at': _gen_at(),
    'input_head': input_head(),
    'generation_id': _gen_id(),
    'worktree_porcelain': git('status', '--porcelain'),
    'worktree_summary': _worktree_summary(),
    'worktree_snapshot_timing': _worktree_timing(),
    'temp_file_cleanup': _cleanup_report(),
    'database': {
        'path': 'data/fund_agent.db',
        'accessed_readonly': True,
        'sha256': sha(DB),
        'size_bytes': DB.stat().st_size,
        'integrity_check': conn.execute(
            'pragma integrity_check').fetchone()[0],
        'foreign_key_check_count': len(
            conn.execute('pragma foreign_key_check').fetchall()),
    },
    'db_row_counts': {
        'fund_master': conn.execute(
            'select count(*) from fund_master').fetchone()[0],
        'benchmark_composite': conn.execute(
            'select count(*) from benchmark_composite').fetchone()[0],
        'benchmark_composite_component': conn.execute(
            'select count(*) from benchmark_composite_component').fetchone()[0],
        'index_master': conn.execute(
            'select count(*) from index_master').fetchone()[0],
        'index_daily': conn.execute(
            'select count(*) from index_daily').fetchone()[0],
        'tr_candidate_master': conn.execute(
            'select count(*) from tr_candidate_master').fetchone()[0],
        'tr_index_daily_raw': conn.execute(
            'select count(*) from tr_index_daily_raw').fetchone()[0],
        'tr_evidence_files': conn.execute(
            'select count(*) from tr_evidence_files').fetchone()[0],
    },
    'benchmark_version_table_exists': bool(conn.execute(
        "select name from sqlite_master where type='table' "
        "and name='benchmark_version'").fetchone()),
    'report_batch': generation_id(),
    'report_metadata': [],
    'this_round_reports': [
        {'file': 'reports/evidence/phase3B8_0/' + n,
         'sha256': sha(OUT / n), 'bytes': (OUT / n).stat().st_size}
        for n in reports],
    'fact_data_file': {
        'file': 'reports/evidence/phase3B8_0/_audit_facts.json',
        'sha256': sha(OUT / '_audit_facts.json'),
    },
    'audit_verification_log': _build_verify_section(),
    'negative_test': _build_negative_section(),
    'delivery_verification': _build_delivery_section(),
    'official_fund_evidence': {
        'note': ('来自 phase3B6_2_3_4_4_0 与 phase3B6_2_3_4_2_0 已归档材料，'
                 '本轮只做只读复用与 SHA256 复核，未重新下载。'),
        'funds': [],
    },
    'official_evidence_files': ev_check,
    'official_evidence_summary': {
        'count': len(ev_check),
        'all_exist': all(x['file_exists'] for x in ev_check),
        'all_sha256_match': all(x['sha256_match'] for x in ev_check),
        'manifest_verified_count': sum(
            1 for e in ev if e['manifest_verified']),
        'subject_codes': sorted({e['subject_code'] for e in ev}),
        'note': ('这 34 份是**指数证据**（中证指数各类文件），'
                 '不是基金权重证据。数量与 34 条成分巧合相同，'
                 '不可混淆。'),
    },
    'repo_files_sha256': {
        f: (sha(ROOT / f) if (ROOT / f).exists() else None)
        for f in repo_files},
    'gates': {
        'ready_for_backtest': False,
        'ready_for_formal_ranking': False,
        'benchmark_fully_reproducible': False,
    },
    'phase3B8_0_1_corrections': [
        {
            'id': 1,
            'subject': '000051 的 1% 从权重成分改为固定年收益率加项',
            'before': '登记为 fixed_rate 权重成分，0.95+0.01=96%，判为权重错误',
            'after': ('标记为固定年收益率加项（is_weight=False），'
                      '剔除后权重 95%；异常归类改为 B 类特殊公式结构'),
            'evidence': '库内 benchmark_raw_text（platform 级）',
            'unresolved': '「按期间折算」具体规则未知，保持 unknown',
        },
        {
            'id': 2,
            'subject': '000012 上证国债指数从股票指数重分类为债券指数',
            'before': '沿用数据库 component_type=index，归入股票指数',
            'after': ('审计语义分类为 bond_index；'
                      '股票指数 18→17，债券指数 5→6'),
            'evidence': ('指数名「上证国债指数」+ '
                         '归档 519066 合同 p62 标注 bond_index'),
            'db_unchanged': True,
            'note': '数据库 component_type 仍是 index，本版不改库',
        },
        {
            'id': 3,
            'subject': '001938 官方证据回填（3B-8.0.1.1 新增）',
            'before': ('称「无官方文件」「现行权重 unknown」'
                       '「现行债券代码 unknown」「现行合同未提取」'
                       '「旧版官方原文未归档」'),
            'after': ('复用 phase3B6_2_3_4_4_0 已归档材料，'
                      '确认 2 个版本、4 份 L1 文档、13 份证据 SHA256 全通过'),
            'current_formula': '中证800指数收益率*90%+中证综合债指数收益率*10%',
            'current_index_codes': {'equity': '000906', 'bond': 'H11009'},
            'current_weights': '90% / 10%',
            'current_effective_date': '2026-11-30',
            'previous_formula': '中证500指数收益率*90%+中证综合债券指数收益率*10%',
            'previous_evidence': [
                {'file': '001938_annual_report_2025.pdf', 'page': 8,
                 'publish_date': '2026-03-31',
                 'sha256': '1400fb1052d737a2ad9245eaeed0be401ad15fcd29197d10f7b0c1f4e67a91f0'},
                {'file': '001938_interim_report_2026.pdf', 'page': 7,
                 'publish_date': '2026-08-29',
                 'sha256': 'ecb689d5a1860f37fa31fd944df7b52aeda66b0d7ec7d209796c57e8e53c6ccc'},
            ],
            'current_evidence': [
                {'file': '001938_contract_20261130.pdf', 'page': '51-52',
                 'publish_date': '2026-11-30',
                 'sha256': '180e70509c9cdc7df5eac2f3f7656de817265926e92c5d803e66eb9350a76dd7'},
                {'file': '001938_prospectus_20261130.pdf', 'page': 54,
                 'publish_date': '2026-11-30',
                 'sha256': '7f17667984a992c40d5a342752bcb04fe205012a4f96aa095799fb33afdd9efb'},
            ],
            'still_unknown': [
                '收益口径（价格/全收益、净价/全价/财富）',
                '旧版生效日期',
                '旧版结束日期（保持 null）',
                '2026-10-30 合同的法律适用状态',
                '旧版中证综合债券指数代码',
            ],
            'must_not_do': [
                '不得把 2026-10-30 当作新基准生效日',
                '不得把 2026-11-29 当作旧公式最后适用日',
                '不得把取得权重证据等同于具备回测条件',
            ],
        },
        {
            'id': 4,
            'subject': '050002 与 519066 官方证据回填（3B-8.0.1.1 新增）',
            '050002': {
                'documents': 6,
                'evidence_level': 'L1',
                'official_wording': '95% 的沪深300指数 + 5% 的银行同业存款利率',
                'correction': ('上一版依库内文本写「银行活期存款利率」，'
                               '与官方「银行同业存款利率」不符；'
                               '库内登记为旧版或错误表述'),
                'effective_date': None,
                'still_unknown': ['沪深300 指数代码', '收益口径',
                                  '现金利率数值与计息规则', '生效日期'],
            },
            '519066': {
                'documents': 3,
                'evidence_level': 'L1',
                'versions': 2,
                'current_formula': '中证800*70%+上证国债*25%+活期存款基准利率*5%',
                'current_effective_date': '2026-07-27',
                'historical_formula': '沪深300*60%+上证国债*40%',
                'historical_effective_date': None,
                'still_unknown': ['收益口径', '指数代码',
                                  '历史版生效日', '两版衔接证据'],
            },
        },
        {
            'id': 5,
            'subject': '覆盖率四口径分离（3B-8.0.1.1 新增）',
            'note': ('上一版笼统说「权重证据 0%」，本版必须分开陈述：'),
            'coverage_metrics': {
                'static_db_records': {'numerator': 0, 'denominator': 34,
                                      'ratio': 0.0},
                'official_by_version': {'numerator': 11, 'denominator': 34,
                                        'ratio': None,
                                        'note': '分母口径不同，不可直接相比'},
                'versions_with_effective_date': {'numerator': 2,
                                                 'denominator': 5,
                                                 'ratio': 0.4},
                'timeline_complete': {'numerator': 0, 'denominator': 15,
                                      'ratio': 0.0},
            },
        },
        {
            'id': 6,
            'subject': '000051 展示修正（3B-8.0.1.1 新增）',
            'before': '1% 仍放在权重列，96% 仍写作「原样权重合计」',
            'after': ('明确数据库原始存储 weight=0.01；'
                      '明确该 0.01 在审计语义上不是投资权重；'
                      '1% 单独作为固定年收益率加项显示；'
                      '96% 不再称为权重合计；'
                      '95% 表述为「可识别的资产权重部分」；'
                      '剩余 5% 去向 unknown；'
                      '期间折算规则 unknown'),
            'db_unchanged': True,
        },
        {
            'id': 7,
            'subject': '001938 旧版与现行公式分别列示',
            'before': '把库内中证500与任务描述中证800写成「冲突」',
            'after': ('不冲突：库内是旧版未更新；'
                      '公告证明自 2026-11-30 起变更为中证800'),
            'evidence': {
                'file': 'reports/evidence/phase3B6_2_3_4_2_0/raw/'
                        '001938_benchmark_change_notice_01.pdf',
                'sha256': '3b011461cd7e4e8cfc355c2ead61565f9745efd32ef3aca0334d7e34e12e23f8',
                'page': 12,
                'page_locator_status': 'verified',
                'announcement_date': '2026-10-30',
                'effective_date': '2026-11-30',
                'evidence_level': 'L1',
            },
            'unresolved': [
                '旧版官方原文与生效日未取得',
                '现行版完整权重未由公告给出',
                '中证综合债券指数代码与收益口径未取得',
                '旧版结束日保持 null',
            ],
        },
    ],
    'no_changes_declared': [
        '未修改生产代码',
        '未修改测试代码',
        '未执行数据库迁移',
        '未修改正式数据库',
        '未打开任何门禁',
        '未删除任何基金',
    ],
}
# 五份报告元数据（HEAD / 修订版本 / 批次）
import re as _re
for n in reports:
    txt = (OUT / n).read_text(encoding='utf-8')
    head_m = _re.search(r'\*\*输入 HEAD\*\*：`([0-9a-f]{40})`', txt)
    ver_m = _re.search(r'\*\*修订版本\*\*：(.+)', txt)
    bat_m = _re.search(r'\*\*报告批次\*\*：(.+)', txt)
    rec['report_metadata'].append({
        'file': n,
        'input_head': head_m.group(1) if head_m else None,
        'revision': ver_m.group(1).strip() if ver_m else None,
        'batch': bat_m.group(1).strip() if bat_m else None,
        'head_matches_current': (head_m.group(1) == rec['input_head']
                                 if head_m else False),
    })

# 官方基金证据明细（来自事实文件）
facts = json.loads((OUT / '_audit_facts.json').read_text(encoding='utf-8'))
for code, reg in facts.get('official_evidence_registry', {}).items():
    entry = {
        'fund_code': code,
        'fund_name': reg.get('fund_name'),
        'evidence_level': reg.get('evidence_level'),
        'version_count': len(reg['versions']),
        'documents': [],
    }
    for v in reg['versions']:
        for d in v.get('documents') or []:
            entry['documents'].append({
                'file': d['file_name'],
                'page': d.get('page'),
                'publish_date': d.get('publish_date'),
                'sha256': d.get('sha256_actual'),
                'sha256_match': d.get('sha256_match'),
                'bytes': d.get('bytes'),
            })
    entry['documents_total'] = len(entry['documents'])
    entry['all_sha_match'] = all(d['sha256_match'] for d in entry['documents'])
    rec['official_fund_evidence']['funds'].append(entry)

rec['coverage_metrics'] = facts.get('coverage')
rec['coverage_semantics'] = facts.get('coverage_semantics')

conn.close()

p = OUT / 'phase3B8_0_evidence_manifest.json'
p.write_text(json.dumps(rec, ensure_ascii=False, indent=1) + '\n',
             encoding='utf-8', newline='\n')
print('证据清单已生成:', p.name)
print('  本轮报告数:', len(reports))
print('  官方证据文件:', len(ev_check))
print('  全部存在:', rec['official_evidence_summary']['all_exist'])
print('  哈希全部一致:', rec['official_evidence_summary']['all_sha256_match'])
print('  数据库 integrity:', rec['database']['integrity_check'])
print('  benchmark_version 表:', rec['benchmark_version_table_exists'])
