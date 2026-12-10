# -*- coding: utf-8 -*-
'''Phase 3B-8.2.1 verify: 14 content checks plus 6 negative tests.

Style follows verify_3820: C-checks, judge by expected fails, checks-only,
skip-db, self-subprocess run. Database is read-only.
Never touches app, tests, data. Never modifies 3B-8.2.0 files.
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
AUDIT_DIR = ROOT / 'scripts' / 'audit_8_2_1'
DEFAULT_MANIFEST = ROOT / 'reports' / 'evidence' / 'phase3B8_2_1' / 'phase3B8_2_1_evidence_manifest.json'
REF3820_MANIFEST = ROOT / 'reports' / 'evidence' / 'phase3B8_2_0' / 'phase3B8_2_0_evidence_manifest.json'
REF3820_REPORT = ROOT / 'reports' / 'evidence' / 'phase3B8_2_0' / 'phase3B8_2_0_tr_mapping_evidence.md'
GEN_SCRIPT = AUDIT_DIR / 'gen_3821.py'
VERIFY_SELF = AUDIT_DIR / 'verify_3821.py'
RAW_NEW_SUB = Path('reports/evidence/phase3B8_2_1/raw_official_new')
RAW3820_SUB = Path('reports/evidence/phase3B8_2_0/raw_official')
DB_REL = 'data/fund_agent.db'
DB_SHA_EXPECTED = 'e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b'
EXPECTED_TR = ['399997CNY02', 'H00012', 'H00016', 'H00300', 'H00905', 'H00906', 'H00922', 'H00942', 'H20184', 'H20539', 'H20930', 'N00012']
EXPECTED_NEW_FILES = ['000016_Index_Methodology_cn.pdf', '000905_Index_Methodology_cn.pdf', '000922_Index_Methodology_cn.pdf', '000942_Index_Methodology_cn.pdf', '20231208175434-399997_Index_Methodology_cn.pdf', 'H30184_Index_Methodology_cn.pdf']
REQUIRED_NOT_FOUND = ['H20184_Index_Methodology_cn.pdf', 'H20539_Index_Methodology_cn.pdf', 'H20930_Index_Methodology_cn.pdf', 'H00300_Index_Methodology_cn.pdf', '930930_Index_Methodology_cn.pdf', '000012_Index_Methodology_cn.pdf']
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

def parse_script_counts(text):
    c = Counter(re.findall(r'\(\'([ABCDE])\',', text or ''))
    return {'A': c['A'], 'B': c['B'], 'C': c['C'], 'D': c['D'], 'E': c['E']}

def official_host_ok(h):
    return (h == 'csindex.com.cn') or h.endswith('.csindex.com.cn')

def run_content_checks(m, gen_text, root, skip_db):
    passed = []
    failed = []

    def ok(cid):
        passed.append(cid)

    def bad(cid, short, detail=''):
        failed.append((cid, short, detail))

    recs = m.get('records', [])
    counts = m.get('counts', {})
    files_new = m.get('files_new', [])
    by_tr = {}
    for r in recs:
        by_tr[r.get('tr_code')] = r

    c01_bad = []
    trs = [r.get('tr_code') for r in recs]
    if not (len(recs) == 12 and len(set(trs)) == 12 and set(trs) == set(EXPECTED_TR)):
        c01_bad.append('candidate-set')
    try:
        ref = json.loads(REF3820_MANIFEST.read_text(encoding='utf-8'))
        ref_trs = set([r.get('tr_code') for r in ref.get('records', [])])
        if not (ref_trs == set(trs)):
            c01_bad.append('mismatch-3820-list')
    except Exception:
        c01_bad.append('ref3820-unreadable')
    for r in recs:
        if not (r.get('final_status') == r.get('assessment', {}).get('status')):
            c01_bad.append('final-mismatch:' + str(r.get('tr_code')))
            break
    if not c01_bad:
        ok('C01')
    else:
        bad('C01', 'candidate-set', ';'.join(c01_bad[:3]))

    c02_bad = []
    new_names = [f.get('file', '') for f in files_new]
    if not (len(files_new) == 6 and set(new_names) == set(EXPECTED_NEW_FILES)):
        c02_bad.append('new-fileset')
    for f in files_new:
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
        bad('C02', 'new-sha', ';'.join(c02_bad[:3]))

    c03_bad = []
    try:
        ref = json.loads(REF3820_MANIFEST.read_text(encoding='utf-8'))
        for f in ref.get('files', []):
            p = resolve_p(f.get('path', ''), root)
            if not p.exists():
                c03_bad.append('missing:' + f.get('file', '?'))
                continue
            if sha256_file(p) == f.get('sha256') and p.stat().st_size == f.get('bytes'):
                continue
            c03_bad.append('sha-or-bytes:' + f.get('file', '?'))
    except Exception:
        c03_bad.append('ref3820-unreadable')
    if not c03_bad:
        ok('C03')
    else:
        bad('C03', 'old-sha', ';'.join(c03_bad[:3]))

    a_recs = [r for r in recs if r.get('assessment', {}).get('status') == 'A']
    a_ok = (counts.get('A') == 0) and (len(a_recs) == 0)
    for r in a_recs:
        q = r.get('direct_mapping_quote', '')
        if isinstance(q, str) and len(q.strip()) > 0:
            continue
        a_ok = False
    if a_ok:
        ok('C04')
    else:
        bad('C04', 'a-needs-verbatim-quote', 'a_n=' + str(len(a_recs)))

    c05_bad = []
    for r in recs:
        if not (r.get('assessment', {}).get('status') == 'B'):
            continue
        w = r.get('assessment', {}).get('why_not_higher', '') or ''
        if ('not a' in w.lower()) or ('不升A' in w):
            continue
        c05_bad.append(r.get('tr_code', '?'))
    if not c05_bad:
        ok('C05')
    else:
        bad('C05', 'b-must-state-not-a', ';'.join(c05_bad[:4]))

    cny = by_tr.get('399997CNY02')
    c06_ok = False
    c06_why = 'record-missing'
    if cny is not None:
        combo = str(cny.get('new_retrieval', {}).get('cannot_support', ''))
        has_note = ('无TR端' in combo) or ('无独立' in combo)
        ev = cny.get('official_evidence', {})
        if cny.get('assessment', {}).get('status') == 'C' and len(ev.get('tr_factsheets', [])) == 0 and '399997factsheet.pdf' in list(ev.get('price_docs', [])) and has_note and cny.get('final_status') == 'C':
            c06_ok = True
        else:
            c06_why = 'status=' + str(cny.get('assessment', {}).get('status'))
    if c06_ok:
        ok('C06')
    else:
        bad('C06', 'cny02-must-be-c', c06_why)

    h = by_tr.get('H00012')
    n = by_tr.get('N00012')
    c07_ok = False
    c07_why = 'record-missing'
    if h is not None and n is not None:
        if h.get('tr_code') == n.get('tr_code'):
            c07_why = 'codes-merged'
        elif h.get('return_basis') == n.get('return_basis'):
            c07_why = 'same-basis'
        elif h.get('official_tr_name') == n.get('official_tr_name'):
            c07_why = 'same-name'
        elif not (h.get('assessment', {}).get('status') == 'B' and n.get('assessment', {}).get('status') == 'B'):
            c07_why = 'status-not-b'
        else:
            c07_ok = True
            c07_why = 'split-ok'
    if c07_ok:
        ok('C07')
    else:
        bad('C07', 'h-n-split', c07_why)
    c08_bad = []
    for u in re.findall(r'https?://[^\s]+', json.dumps(m, ensure_ascii=False)):
        hh = urlparse(u).hostname or ''
        if official_host_ok(hh):
            continue
        c08_bad.append('third-party:' + hh)
        break
    for f in files_new:
        if official_host_ok(urlparse(f.get('url', '')).hostname or ''):
            continue
        c08_bad.append('file-url:' + f.get('file', '?'))
    bad30539 = []
    for r in recs:
        nr = r.get('new_retrieval', {})
        for k, v in nr.items():
            if r.get('tr_code') == 'H20539' and k == 'cannot_support':
                if ('H30539' in str(v)) and ('第三方不计证据' in str(v)):
                    continue
                bad30539.append('H20539-cannot-note-broken')
                continue
            if 'H30539' in str(v):
                bad30539.append(str(r.get('tr_code')) + ':' + str(k))
    rest30539 = json.dumps({'f': files_new, 'n': m.get('official_source_not_found', [])}, ensure_ascii=False)
    if 'H30539' in rest30539:
        bad30539.append('files-or-notfound-section')
    c08_bad.extend(bad30539)
    for f in files_new:
        pp = f.get('publisher', '') or ''
        if ('ZHONGZHENG' in pp) or ('中证' in pp):
            continue
        c08_bad.append('publisher-spoof:' + f.get('file', '?'))
    if not c08_bad:
        ok('C08')
    else:
        bad('C08', 'no-third-party', ';'.join(c08_bad[:3]))

    tally = Counter([r.get('assessment', {}).get('status') for r in recs])
    tally_d = {'A': tally['A'], 'B': tally['B'], 'C': tally['C'], 'D': tally['D'], 'E': tally['E']}
    gen_c = parse_script_counts(gen_text)
    expected_counts = {'A': 0, 'B': 11, 'C': 1, 'D': 0, 'E': 0}
    if counts == tally_d and counts == gen_c and counts == expected_counts:
        ok('C09')
    else:
        bad('C09', 'counts-mismatch', 'manifest=' + json.dumps(counts, sort_keys=True) + ' tally=' + json.dumps(tally_d, sort_keys=True) + ' script=' + json.dumps(gen_c, sort_keys=True))

    c10_bad = []
    need_keys = ['keywords', 'sites', 'dates', 'files_found', 'sha256', 'quote_or_extraction_result', 'can_support', 'cannot_support']
    if not (len(recs) == 12):
        c10_bad.append('retrieval-n=' + str(len(recs)))
    for r in recs:
        nr = r.get('new_retrieval', {})
        for k in need_keys:
            if k not in nr:
                c10_bad.append(str(r.get('tr_code')) + ':no-' + k)
        if not (isinstance(nr.get('keywords', None), list) and len(nr.get('keywords', [])) > 0):
            c10_bad.append(str(r.get('tr_code')) + ':keywords-empty')
        if not (isinstance(nr.get('sites', None), list) and len(nr.get('sites', [])) > 0):
            c10_bad.append(str(r.get('tr_code')) + ':sites-empty')
        if not (isinstance(nr.get('dates', None), list) and len(nr.get('dates', [])) > 0):
            c10_bad.append(str(r.get('tr_code')) + ':dates-empty')
        for k in ['quote_or_extraction_result', 'can_support', 'cannot_support']:
            v = nr.get(k, '')
            if isinstance(v, str) and len(v.strip()) > 0:
                continue
            c10_bad.append(str(r.get('tr_code')) + ':' + k + '-empty')
        ff = nr.get('files_found', [])
        if isinstance(ff, list) and len(ff) > 0:
            if not (isinstance(nr.get('sha256', ''), str) and len(nr.get('sha256', '').strip()) > 0):
                c10_bad.append(str(r.get('tr_code')) + ':sha-empty')
            for fn in ff:
                if (root / RAW_NEW_SUB / fn).exists():
                    continue
                c10_bad.append(str(r.get('tr_code')) + ':file-missing:' + str(fn))
        if len(c10_bad) > 5:
            break
    if not c10_bad:
        ok('C10')
    else:
        bad('C10', 'retrieval-incomplete', ';'.join(c10_bad[:3]))

    c11_bad = []
    sealed = m.get('sealed_3820', {})
    try:
        if sha256_file(REF3820_MANIFEST) == sealed.get('manifest_sha256') and REF3820_MANIFEST.stat().st_size == sealed.get('manifest_bytes'):
            pass
        else:
            c11_bad.append('manifest-seal-changed')
    except Exception:
        c11_bad.append('manifest-unreadable')
    try:
        if sha256_file(REF3820_REPORT) == sealed.get('report_sha256') and REF3820_REPORT.stat().st_size == sealed.get('report_bytes'):
            pass
        else:
            c11_bad.append('report-seal-changed')
    except Exception:
        c11_bad.append('report-unreadable')
    if not c11_bad:
        ok('C11')
    else:
        bad('C11', 'seal-3820', ';'.join(c11_bad[:3]))

    c12_bad = []
    prot = m.get('protection', {})
    if prot.get('gates_all_false') and prot.get('no_db_write') and prot.get('db_sha_match') and prot.get('db_access') == 'read_only_verify':
        pass
    else:
        c12_bad.append('protection-flags')
    if skip_db:
        pass
    else:
        dbp = root / DB_REL
        if dbp.exists():
            if sha256_file(dbp) == DB_SHA_EXPECTED:
                pass
            else:
                c12_bad.append('db-sha-mismatch')
        else:
            c12_bad.append('db-missing')
    if not c12_bad:
        ok('C12')
    else:
        bad('C12', 'db-or-flags', ';'.join(c12_bad[:3]))

    c13_bad = []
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
            c13_bad.append('gates-not-false')
    else:
        c13_bad.append('service-missing')
    if not c13_bad:
        ok('C13')
    else:
        bad('C13', 'gates-readonly', ';'.join(c13_bad[:3]))

    c14_bad = []
    reg = m.get('official_source_not_found', [])
    reg_text = json.dumps(reg, ensure_ascii=False)
    for fname in REQUIRED_NOT_FOUND:
        if fname in reg_text:
            continue
        c14_bad.append('unregistered:' + fname)
    if '592_930930' not in reg_text:
        c14_bad.append('variant-592-missing')
    for e in reg:
        urls = e.get('attempted_urls', [])
        if isinstance(urls, list) and len(urls) > 0:
            for u in urls:
                if official_host_ok(urlparse(u).hostname or ''):
                    continue
                c14_bad.append('bad-attempt-host:' + str(e.get('file')))
        else:
            c14_bad.append('no-attempts:' + str(e.get('file')))
    for fname in REQUIRED_NOT_FOUND:
        if (root / RAW_NEW_SUB / fname).exists():
            c14_bad.append('claimed-missing-but-present:' + fname)
    if not c14_bad:
        ok('C14')
    else:
        bad('C14', 'notfound-registry', ';'.join(c14_bad[:3]))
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

def run_checks_only(manifest_p):
    cmd = [sys.executable, str(VERIFY_SELF), '--checks-only', '--manifest', str(manifest_p)]
    if '--skip-db' in sys.argv:
        cmd.append('--skip-db')
    r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, encoding='utf-8')
    fails = []
    for ln in (r.stdout or '').splitlines():
        mm = re.match(r'FAIL\s+(C\d\d)\b', ln)
        if mm:
            fails.append(mm.group(1))
    return r.returncode, fails

def neg_tests(m_orig):
    results = []
    base_tmp = Path(tempfile.mkdtemp(prefix='neg3821_'))

    def write_tmp_manifest(d, tag):
        p = base_tmp / ('manifest_' + tag + '.json')
        p.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
        return p

    def one(tag, inject_desc, expected, mutate):
        d = copy.deepcopy(m_orig)
        extra_info = mutate(d)
        mp = write_tmp_manifest(d, tag)
        rc, fails = run_checks_only(mp)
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
        if missing:
            print('[T' + tag + '] missing-fails=' + ','.join(missing))
        results.append({'tag': tag, 'rc': rc, 'fails': fails, 'expected': expected, 'extra': extra, 'missing': missing, 'verdict': verdict})
        return verdict

    def mut_t1(d):
        for r in d['records']:
            if r['tr_code'] == 'H00016':
                r['assessment']['status'] = 'A'
                r['assessment']['why_not_higher'] = 'promoted without verbatim proof'
                r['final_status'] = 'A'
        return 'changed=H00016 B-to-A plus final A, why stripped, no direct_mapping_quote added'

    def mut_t2(d):
        for r in d['records']:
            if r['tr_code'] == '399997CNY02':
                r['assessment']['status'] = 'A'
                r['assessment']['why_not_higher'] = 'promoted without verbatim proof'
                r['final_status'] = 'A'
        return 'changed=399997CNY02 C-to-A plus final A, no direct_mapping_quote added'

    def mut_t3(d):
        d['records'] = [r for r in d['records'] if not (r['tr_code'] == 'H00922')]
        return 'deleted=H00922, remaining_n=' + str(len(d['records']))

    def mut_t4(d):
        for f in d['files_new']:
            if f['file'] == '000016_Index_Methodology_cn.pdf':
                f['url'] = 'https://www.cs.com.cn/static/000016_Index_Methodology_cn.pdf'
        return 'url=000016 methodology to third-party host'

    def mut_t5(d):
        hb = ''
        for r in d['records']:
            if r['tr_code'] == 'H00012':
                hb = r['return_basis']
        for r in d['records']:
            if r['tr_code'] == 'N00012':
                r['return_basis'] = hb
        return 'merged=N00012 basis set to H00012 basis'

    def mut_t6(d):
        for f in d['files_new']:
            if f['file'] == '000016_Index_Methodology_cn.pdf':
                f['sha256'] = '0' * 64
        return 'sha=000016 methodology manifest-sha to 64 zeros, real file untouched'

    one('1', 'B-to-A H00016, why stripped', ['C04', 'C09'], mut_t1)
    one('2', 'C-to-A 399997CNY02', ['C04', 'C06', 'C09'], mut_t2)
    one('3', 'delete H00922 record', ['C01', 'C09', 'C10'], mut_t3)
    one('4', 'evidence url to third-party domain', ['C08'], mut_t4)
    one('5', 'H-N merge basis', ['C07'], mut_t5)
    one('6', 'manifest sha zeroed for 000016 methodology', ['C02'], mut_t6)
    shutil.rmtree(base_tmp, ignore_errors=True)
    cleaned = not base_tmp.exists()
    rc_base, fails_base = run_checks_only(DEFAULT_MANIFEST)
    print('[recover] tmp_cleaned=' + str(cleaned) + ' baseline_after_rc=' + str(rc_base) + ' baseline_after_fails=' + str(len(fails_base)))
    return results, cleaned, rc_base

def main():
    mp = pick_arg('--manifest', DEFAULT_MANIFEST)
    skip_db = ('--skip-db' in sys.argv)
    m = json.loads(Path(mp).read_text(encoding='utf-8'))
    gen_text = GEN_SCRIPT.read_text(encoding='utf-8')
    print('=== 3821 content checks ===')
    passed, failed = run_content_checks(m, gen_text, ROOT, skip_db)
    print_results(passed, failed)
    if '--checks-only' in sys.argv:
        sys.exit(1 if failed else 0)
    print('')
    print('=== 3821 negative tests ===')
    print('[baseline] exit=' + str(0 if not failed else 1) + ' fails=' + str(len(failed)))
    if failed:
        print('FAIL baseline did not pass, negative tests still run for diagnosis')
    results, cleaned, rc_base = neg_tests(m)
    nok = [r for r in results if r['verdict']]
    print('negative passed ' + str(len(nok)) + ' of ' + str(len(results)))
    total_ok = (not failed) and (len(nok) == 6) and cleaned and (rc_base == 0)
    print('TOTAL: ' + ('PASS' if total_ok else 'FAIL'))
    sys.exit(0 if total_ok else 1)

if __name__ == '__main__':
    main()
