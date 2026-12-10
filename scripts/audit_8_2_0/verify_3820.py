# -*- coding: utf-8 -*-
'''Phase 3B-8.2.0 verify: 12 content checks plus 6 negative tests.
Database is read-only. Never touches app, tests, data.
'''
import copy
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
AUDIT_DIR = ROOT / 'scripts' / 'audit_8_2_0'
DEFAULT_MANIFEST = ROOT / 'reports' / 'evidence' / 'phase3B8_2_0' / 'phase3B8_2_0_evidence_manifest.json'
DEFAULT_REPORT = ROOT / 'reports' / 'evidence' / 'phase3B8_2_0' / 'phase3B8_2_0_tr_mapping_evidence.md'
GEN_SCRIPT = AUDIT_DIR / 'gen_3820.py'
VERIFY_SELF = AUDIT_DIR / 'verify_3820.py'
RAW_SUB = Path('reports/evidence/phase3B8_2_0/raw_official')
DB_REL = 'data/fund_agent.db'
DB_SHA_EXPECTED = 'e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b'
EXPECTED_TR = ['399997CNY02', 'H00012', 'H00016', 'H00300', 'H00905', 'H00906', 'H00922', 'H00942', 'H20184', 'H20539', 'H20930', 'N00012']
SERVICE_REL = 'app/fund/benchmark_engine/service.py'


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        while True:
            b = f.read(1048576)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def resolve_p(p, root):
    q = Path(p)
    if q.is_absolute():
        return q
    return root / q


def parse_report_counts(text):
    m = re.search(r'Conclusion:\s*A=(\d+),\s*B=(\d+),\s*C=(\d+),\s*D=(\d+),\s*E=(\d+)', text or '')
    if not m:
        return None
    return {'A': int(m.group(1)), 'B': int(m.group(2)), 'C': int(m.group(3)), 'D': int(m.group(4)), 'E': int(m.group(5))}


def parse_script_counts(text):
    c = Counter(re.findall(r'\(\'([ABCDE])\',', text or ''))
    return {'A': c['A'], 'B': c['B'], 'C': c['C'], 'D': c['D'], 'E': c['E']}


def run_content_checks(m, rep_text, gen_text, root):
    passed = []
    failed = []

    def ok(cid):
        passed.append(cid)

    def bad(cid, short, detail=''):
        failed.append((cid, short, detail))

    recs = m.get('records', [])
    counts = m.get('counts', {})
    files = m.get('files', [])
    by_tr = {}
    for r in recs:
        by_tr[r.get('tr_code')] = r

    trs = [r.get('tr_code') for r in recs]
    if len(recs) == 12 and len(set(trs)) == 12 and set(trs) == set(EXPECTED_TR):
        ok('C01')
    else:
        bad('C01', 'candidate-set', 'n=' + str(len(recs)) + ' uniq=' + str(len(set(trs))))

    c02_bad = []
    for f in files:
        p = resolve_p(f.get('path', ''), root)
        if not p.exists():
            c02_bad.append('missing:' + f.get('file', '?'))
            continue
        if sha256_file(p) == f.get('sha256') and p.stat().st_size == f.get('bytes'):
            continue
        c02_bad.append('sha-or-bytes:' + f.get('file', '?'))
    if not c02_bad:
        ok('C02')
    else:
        bad('C02', 'official-sha', ';'.join(c02_bad[:3]))

    bdir = root / m.get('basic_json_reference_dir', '')
    bj = m.get('basic_json_files', [])
    c03_bad = []
    if not bdir.exists():
        c03_bad.append('basic-dir-missing')
    if not (len(bj) == 22):
        c03_bad.append('basic-count=' + str(len(bj)))
    if not m.get('basic_json_sha_match'):
        c03_bad.append('basic-sha-match-flag-false')
    for e in bj:
        p = bdir / e.get('file', '')
        if not p.exists():
            c03_bad.append('missing:' + e.get('file', '?'))
            continue
        if sha256_file(p) == e.get('sha256') and p.stat().st_size == e.get('bytes'):
            continue
        c03_bad.append('sha-or-bytes:' + e.get('file', '?'))
    if not c03_bad:
        ok('C03')
    else:
        bad('C03', 'basic-json', ';'.join(c03_bad[:3]))

    c04_bad = []
    for f in files:
        h = urlparse(f.get('url', '')).hostname or ''
        if h == 'csindex.com.cn' or h.endswith('.csindex.com.cn'):
            continue
        c04_bad.append('third-party:' + f.get('file', '?') + '=' + h)
    if not c04_bad:
        ok('C04')
    else:
        bad('C04', 'url-domain', ';'.join(c04_bad[:3]))
    a_recs = [r for r in recs if r.get('assessment', {}).get('status') == 'A']
    a_ok = (counts.get('A') == 0) and (len(a_recs) == 0)
    for r in a_recs:
        q = r.get('direct_mapping_quote', '')
        if isinstance(q, str) and len(q.strip()) > 0:
            continue
        a_ok = False
    if a_ok:
        ok('C05')
    else:
        bad('C05', 'a-needs-verbatim-quote', 'a_n=' + str(len(a_recs)))

    c06_bad = []
    for r in recs:
        if not (r.get('assessment', {}).get('status') == 'B'):
            continue
        w = r.get('assessment', {}).get('why_not_higher', '') or ''
        if ('not a' in w.lower()) or ('不升A' in w):
            continue
        c06_bad.append(r.get('tr_code', '?'))
    if not c06_bad:
        ok('C06')
    else:
        bad('C06', 'b-claims-verbatim', ';'.join(c06_bad[:4]))

    c07_bad = []
    for f in files:
        p = f.get('publisher', '') or ''
        if ('ZHONGZHENG' in p) or ('中证' in p):
            continue
        c07_bad.append(f.get('file', '?'))
    if not c07_bad:
        ok('C07')
    else:
        bad('C07', 'publisher-spoof', ';'.join(c07_bad[:3]))

    c08_bad = []
    dbp = root / DB_REL
    if dbp.exists():
        if sha256_file(dbp) == DB_SHA_EXPECTED:
            pass
        else:
            c08_bad.append('db-sha-mismatch')
    else:
        c08_bad.append('db-missing')
    prot = m.get('protection', {})
    if prot.get('gates_all_false') and prot.get('no_db_write') and prot.get('db_sha_match') and prot.get('db_access') == 'read_only_verify':
        pass
    else:
        c08_bad.append('protection-flags')
    svc = root / SERVICE_REL
    if svc.exists():
        t = svc.read_text(encoding='utf-8')
        g = {}
        for k in ['ready_for_backtest', 'ready_for_formal_ranking', 'benchmark_fully_reproducible']:
            mm = re.search(re.escape(k) + r'[^A-Za-z_]{0,4}:\s*(True|False)', t)
            g[k] = mm.group(1) if mm else '?'
        if g.get('ready_for_backtest') == 'False' and g.get('ready_for_formal_ranking') == 'False' and g.get('benchmark_fully_reproducible') == 'False':
            pass
        else:
            c08_bad.append('gates-not-false')
    if not c08_bad:
        ok('C08')
    else:
        bad('C08', 'db-or-gates', ';'.join(c08_bad[:3]))

    tally = Counter([r.get('assessment', {}).get('status') for r in recs])
    tally_d = {'A': tally['A'], 'B': tally['B'], 'C': tally['C'], 'D': tally['D'], 'E': tally['E']}
    rep_c = parse_report_counts(rep_text)
    gen_c = parse_script_counts(gen_text)
    if rep_c is None:
        bad('C09', 'report-counts-unparsed')
    elif counts == tally_d and counts == rep_c and counts == gen_c:
        ok('C09')
    else:
        bad('C09', 'counts-mismatch', 'manifest=' + json.dumps(counts, sort_keys=True) + ' tally=' + json.dumps(tally_d, sort_keys=True) + ' report=' + json.dumps(rep_c, sort_keys=True) + ' script=' + json.dumps(gen_c, sort_keys=True))

    c10_bad = []
    for r in recs:
        ev = r.get('official_evidence', {})
        for doc in list(ev.get('tr_factsheets', [])) + list(ev.get('price_docs', [])):
            if (root / RAW_SUB / doc).exists():
                continue
            c10_bad.append(r.get('tr_code', '?') + ':' + doc)
    if not c10_bad:
        ok('C10')
    else:
        bad('C10', 'evidence-missing', ';'.join(c10_bad[:3]))

    cny = by_tr.get('399997CNY02')
    c11_ok = False
    c11_why = 'record-missing'
    if cny is not None:
        combo = (str(cny.get('can_support', '')) + ' ' + str(cny.get('cannot_support', ''))).lower()
        has_note = ('no tr-side' in combo) or ('no standalone' in combo) or ('无独立' in combo)
        ev = cny.get('official_evidence', {})
        if cny.get('assessment', {}).get('status') == 'C' and len(ev.get('tr_factsheets', [])) == 0 and '399997factsheet.pdf' in list(ev.get('price_docs', [])) and has_note:
            c11_ok = True
        else:
            c11_why = 'status=' + str(cny.get('assessment', {}).get('status'))
    if c11_ok:
        ok('C11')
    else:
        bad('C11', 'cny02-must-be-c', c11_why)

    h = by_tr.get('H00012')
    n = by_tr.get('N00012')
    c12_ok = False
    c12_why = 'record-missing'
    if h is not None and n is not None:
        if h.get('tr_code') == n.get('tr_code'):
            c12_why = 'codes-merged'
        elif h.get('return_basis') == n.get('return_basis'):
            c12_why = 'same-basis'
        elif h.get('official_tr_name') == n.get('official_tr_name'):
            c12_why = 'same-name'
        else:
            c12_ok = True
            c12_why = 'h=' + str(h.get('assessment', {}).get('status')) + ' n=' + str(n.get('assessment', {}).get('status'))
    if c12_ok:
        ok('C12')
    else:
        bad('C12', 'h-n-split', c12_why)
    return passed, failed


def print_results(passed, failed):
    for cid in passed:
        print('OK   ' + cid)
    for cid, short, detail in failed:
        print('FAIL ' + cid + ' ' + short + (' ' + detail if detail else ''))
    print('PASS-N=' + str(len(passed)) + ' FAIL-N=' + str(len(failed)))
    for cid, short, detail in failed:
        print('  FAIL - ' + cid + ' ' + short)


def pick_arg(name, default):
    if name in sys.argv:
        i = sys.argv.index(name)
        if i + 1 < len(sys.argv):
            return Path(sys.argv[i + 1])
    return default


def run_checks_only(manifest_p, report_p):
    cmd = [sys.executable, str(VERIFY_SELF), '--checks-only', '--manifest', str(manifest_p), '--report', str(report_p)]
    r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, encoding='utf-8')
    fails = []
    for ln in (r.stdout or '').splitlines():
        mm = re.match(r'FAIL\s+(C\d\d)\b', ln)
        if mm:
            fails.append(mm.group(1))
    return r.returncode, fails


def neg_tests(m_orig, rep_orig_text):
    results = []
    base_tmp = Path(tempfile.mkdtemp(prefix='neg3820_'))

    def write_tmp_manifest(d, tag):
        p = base_tmp / ('manifest_' + tag + '.json')
        p.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
        return p

    def write_tmp_report(text, tag):
        p = base_tmp / ('report_' + tag + '.md')
        p.write_text(text, encoding='utf-8', newline='\n')
        return p

    rep_tmp_plain = write_tmp_report(rep_orig_text, 'base')

    def one(tag, inject_desc, expected, mutate):
        d = copy.deepcopy(m_orig)
        extra_info = mutate(d)
        mp = write_tmp_manifest(d, tag)
        rc, fails = run_checks_only(mp, rep_tmp_plain)
        exp_set = set(expected)
        got_set = set(fails)
        missing = sorted(exp_set - got_set)
        extra = sorted(got_set - exp_set)
        verdict = (not (rc == 0)) and (len(missing) == 0) and (len(extra) == 0)
        print('[T' + tag + '] inject=' + inject_desc)
        print('[T' + tag + '] expected=' + ','.join(expected) + ' actual=' + ','.join(fails) + ' rc=' + str(rc) + ' extra_n=' + str(len(extra)) + ' verdict=' + ('OK' if verdict else 'FAIL'))
        if extra_info:
            print('[T' + tag + '] ' + extra_info)
        if extra:
            print('[T' + tag + '] extra-fails=' + ','.join(extra))
        results.append({'tag': tag, 'rc': rc, 'fails': fails, 'expected': expected, 'extra': extra, 'missing': missing, 'verdict': verdict})
        return verdict

    def mut_t1(d):
        for r in d['records']:
            if r['tr_code'] == 'H00016':
                r['assessment']['status'] = 'A'
                r['assessment']['why_not_higher'] = 'promoted without verbatim proof'
        return 'changed=H00016 B->A, why stripped, no direct_mapping_quote added'

    def mut_t3(d):
        d['records'] = [r for r in d['records'] if not (r['tr_code'] == 'H00922')]
        return 'deleted=H00922, remaining_n=' + str(len(d['records']))

    def mut_t4(d):
        for f in d['files']:
            if f['file'] == '000012factsheet.pdf':
                f['url'] = 'https://www.cs.com.cn/static/000012factsheet.pdf'
        return 'url=000012factsheet.pdf -> https://www.cs.com.cn/static/000012factsheet.pdf'

    def mut_t5(d):
        for r in d['records']:
            if r['tr_code'] == '399997CNY02':
                r['assessment']['status'] = 'A'
                r['assessment']['why_not_higher'] = 'promoted without verbatim proof'
        return 'changed=399997CNY02 C->A, no direct_mapping_quote added'

    def mut_t6(d):
        for f in d['files']:
            if f['file'] == '000012factsheet.pdf':
                f['sha256'] = '0' * 64
        return 'sha=000012factsheet.pdf manifest-sha -> 64 zeros, real file untouched'

    one('1', 'B->A H00016, why stripped', ['C05', 'C09'], mut_t1)
    one('3', 'delete H00922 record', ['C01', 'C09'], mut_t3)
    one('4', 'evidence url to third-party domain', ['C04'], mut_t4)
    one('5', 'CNY02 C->A', ['C05', 'C09', 'C11'], mut_t5)
    one('6', 'manifest sha zeroed for 000012factsheet', ['C02'], mut_t6)

    src = ROOT / RAW_SUB / 'H00016factsheet.pdf'
    raw = src.read_bytes()
    sha_before = sha256_file(src)
    arr = bytearray(raw)
    pos = len(arr) // 2
    arr[pos] = (arr[pos] + 1) % 256
    tampered = base_tmp / 'H00016factsheet_tampered.pdf'
    tampered.write_bytes(bytes(arr))
    sha_after = sha256_file(tampered)
    d2 = copy.deepcopy(m_orig)
    for f in d2['files']:
        if f['file'] == 'H00016factsheet.pdf':
            f['path'] = tampered.as_posix()
    mp2 = write_tmp_manifest(d2, '2')
    rc2, fails2 = run_checks_only(mp2, rep_tmp_plain)
    exp2 = ['C02']
    missing2 = sorted(set(exp2) - set(fails2))
    extra2 = sorted(set(fails2) - set(exp2))
    intact = (sha256_file(src) == sha_before)
    verdict2 = (not (rc2 == 0)) and (len(missing2) == 0) and (len(extra2) == 0) and intact
    print('[T2] inject=H00016factsheet.pdf copy plus one flipped byte')
    print('[T2] expected=C02 actual=' + ','.join(fails2) + ' rc=' + str(rc2) + ' extra_n=' + str(len(extra2)) + ' verdict=' + ('OK' if verdict2 else 'FAIL'))
    print('[T2] bytes=' + str(len(raw)) + ' sha_before=' + sha_before[:16] + ' sha_after=' + sha_after[:16] + ' orig_intact=' + str(intact))
    results.append({'tag': '2', 'rc': rc2, 'fails': fails2, 'expected': exp2, 'extra': extra2, 'missing': missing2, 'verdict': verdict2})

    shutil.rmtree(base_tmp, ignore_errors=True)
    cleaned = not base_tmp.exists()
    rc_base, fails_base = run_checks_only(DEFAULT_MANIFEST, DEFAULT_REPORT)
    print('[recover] tmp_cleaned=' + str(cleaned) + ' baseline_after_rc=' + str(rc_base) + ' baseline_after_fails=' + str(len(fails_base)))
    return results, cleaned, rc_base


def main():
    mp = pick_arg('--manifest', DEFAULT_MANIFEST)
    rp = pick_arg('--report', DEFAULT_REPORT)
    m = json.loads(Path(mp).read_text(encoding='utf-8'))
    rep_text = Path(rp).read_text(encoding='utf-8')
    gen_text = GEN_SCRIPT.read_text(encoding='utf-8')
    print('=== 3820 content checks ===')
    passed, failed = run_content_checks(m, rep_text, gen_text, ROOT)
    print_results(passed, failed)
    if '--checks-only' in sys.argv:
        sys.exit(1 if failed else 0)
    print('')
    print('=== 3820 negative tests ===')
    rc0 = 0 if not failed else 1
    print('[baseline] exit=' + str(rc0) + ' fails=' + str(len(failed)))
    if failed:
        print('FAIL baseline did not pass, negative tests still run for diagnosis')
    results, cleaned, rc_base = neg_tests(m, rep_text)
    nok = [r for r in results if r['verdict']]
    print('negative passed ' + str(len(nok)) + ' of ' + str(len(results)))
    total_ok = (not failed) and (len(nok) == 6) and cleaned and (rc_base == 0)
    print('TOTAL: ' + ('PASS' if total_ok else 'FAIL'))
    sys.exit(0 if total_ok else 1)


if __name__ == '__main__':
    main()
