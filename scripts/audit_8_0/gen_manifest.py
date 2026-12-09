"""生成本轮证据清单与 SHA256。"""
import hashlib
import json
import sqlite3
import subprocess
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'reports/evidence/phase3B8_0'
GIT = r'D:\software\Git\Git\cmd\git.exe'
DB = ROOT / 'data/fund_agent.db'


def git(*a):
    return subprocess.run([GIT] + list(a), cwd=str(ROOT),
                          capture_output=True, text=True).stdout.strip()


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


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
    'phase': '3B-8.0',
    'generated_at': datetime.now().isoformat(),
    'input_head': git('rev-parse', 'HEAD'),
    'worktree_porcelain': git('status', '--porcelain'),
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
    'this_round_reports': [
        {'file': 'reports/evidence/phase3B8_0/' + n,
         'sha256': sha(OUT / n), 'bytes': (OUT / n).stat().st_size}
        for n in reports],
    'fact_data_file': {
        'file': 'reports/evidence/phase3B8_0/_audit_facts.json',
        'sha256': sha(OUT / '_audit_facts.json'),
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
    'no_changes_declared': [
        '未修改生产代码',
        '未修改测试代码',
        '未执行数据库迁移',
        '未修改正式数据库',
        '未打开任何门禁',
        '未删除任何基金',
    ],
}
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
