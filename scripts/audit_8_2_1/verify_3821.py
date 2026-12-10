# -*- coding: utf-8 -*-
'''Phase 3B-8.2.1 verify: 24 content checks plus 12 negative tests.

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

import pdfplumber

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
SUPPLEMENT_REPORT = ROOT / 'reports' / 'evidence' / 'phase3B8_2_1' / 'phase3B8_2_1_tr_mapping_supplement.md'
FULLTEXT_METHOD_EXPECTED = '逐页extract_text全册扫描，非单页结果'

def scan_pdf_all(p):
    res = {
        'page_count': 0,
        'extracted_pages': 0,
        'failed_pages': 0,
        'failed_page_numbers': [],
        'per_page_text': {},
        'readable': False,
        'error': None,
    }
    q = Path(p)
    if not q.exists():
        res['error'] = 'file_not_found'
        return res
    try:
        pdf = pdfplumber.open(str(q))
    except Exception as e:
        res['error'] = 'open_failed:' + type(e).__name__
        return res
    try:
        res['readable'] = True
        n = len(pdf.pages)
        res['page_count'] = n
        for i in range(n):
            try:
                t = pdf.pages[i].extract_text() or ''
                res['per_page_text'][i + 1] = t
                if t.strip():
                    res['extracted_pages'] += 1
                else:
                    res['failed_pages'] += 1
                    res['failed_page_numbers'].append(i + 1)
            except Exception:
                res['failed_pages'] += 1
                res['failed_page_numbers'].append(i + 1)
                res['per_page_text'][i + 1] = ''
    finally:
        try:
            pdf.close()
        except Exception:
            pass
    return res

def fts_path_for(entry, files_new_by_name, root):
    p = entry.get('path', '') or ''
    if p:
        return resolve_p(p, root)
    fn = entry.get('file', '')
    e2 = files_new_by_name.get(fn)
    if e2 is not None:
        return resolve_p(e2.get('path', ''), root)
    return root / RAW_NEW_SUB / fn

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

    fts = m.get('full_text_scan', {})
    fts_files = fts.get('files', []) if isinstance(fts.get('files', []), list) else []
    files_new_by_name = {}
    for _f in files_new:
        files_new_by_name[_f.get('file', '')] = _f
    fts_by_name = {}
    for _f in fts_files:
        fts_by_name[_f.get('file', '')] = _f

    c15_bad = []
    if not isinstance(fts, dict) or fts.get('method', '') != FULLTEXT_METHOD_EXPECTED:
        c15_bad.append('method-mismatch')
    if len(fts_files) != 6 or set(fts_by_name.keys()) != set(EXPECTED_NEW_FILES):
        c15_bad.append('fts-fileset')
    for _fn in EXPECTED_NEW_FILES:
        _e = fts_by_name.get(_fn)
        if _e is None:
            c15_bad.append('missing-fts:' + _fn)
            continue
        _p = fts_path_for(_e, files_new_by_name, root)
        _s = scan_pdf_all(str(_p))
        if not _s.get('readable') or _s.get('page_count', 0) <= 0:
            c15_bad.append('unreadable:' + _fn + ':' + str(_s.get('error')))
    if not c15_bad:
        ok('C15')
    else:
        bad('C15', 'fts-openable', ';'.join(c15_bad[:3]))

    c16_bad = []
    for _fn in EXPECTED_NEW_FILES:
        _e = fts_by_name.get(_fn)
        if _e is None:
            c16_bad.append('missing-entry:' + _fn)
            continue
        _p = fts_path_for(_e, files_new_by_name, root)
        if not Path(_p).exists():
            c16_bad.append('missing-file:' + _fn)
            continue
        try:
            _ah = sha256_file(Path(_p))
            _ab = Path(_p).stat().st_size
        except Exception:
            c16_bad.append('unreadable:' + _fn)
            continue
        if _ah != _e.get('sha256', '') or _ab != _e.get('bytes', -1):
            c16_bad.append('fts-sha-bytes:' + _fn)
            continue
    if not c16_bad:
        ok('C16')
    else:
        bad('C16', 'fts-sha-bytes', ';'.join(c16_bad[:3]))

    c17_bad = []
    for _fn in EXPECTED_NEW_FILES:
        _e = fts_by_name.get(_fn)
        if _e is None:
            c17_bad.append('missing-fts:' + _fn)
            continue
        _p = fts_path_for(_e, files_new_by_name, root)
        _s = scan_pdf_all(str(_p))
        if not _s.get('readable'):
            c17_bad.append('unreadable:' + _fn)
            continue
        if _s.get('page_count', -1) != _e.get('page_count', -2):
            c17_bad.append('page-count:' + _fn)
            continue
        if _s.get('extracted_pages', -1) != _e.get('extracted_pages', -2):
            c17_bad.append('extracted:' + _fn)
            continue
        if _s.get('failed_pages', -1) != _e.get('failed_pages', -2):
            c17_bad.append('failed:' + _fn)
            continue
        if sorted(_s.get('failed_page_numbers', [])) != sorted(_e.get('failed_page_numbers', []) or []):
            c17_bad.append('failed-pages-list:' + _fn)
            continue
        _complete_actual = (_s.get('failed_pages', 1) == 0 and _s.get('extracted_pages', -1) == _s.get('page_count', -2) and _s.get('page_count', 0) > 0)
        if bool(_e.get('extraction_complete', False)) != _complete_actual:
            c17_bad.append('complete-flag:' + _fn)
            continue
        if not _complete_actual:
            if _e.get('evidence_status', '') != 'scan_incomplete':
                c17_bad.append('incomplete-not-marked:' + _fn)
    if not c17_bad:
        ok('C17')
    else:
        bad('C17', 'full-scan-complete', ';'.join(c17_bad[:3]))

    c18_bad = []
    for _fn in EXPECTED_NEW_FILES:
        _e = fts_by_name.get(_fn)
        if _e is None:
            c18_bad.append('missing-fts:' + _fn)
            continue
        _p = fts_path_for(_e, files_new_by_name, root)
        _s = scan_pdf_all(str(_p))
        if not _s.get('readable'):
            c18_bad.append('unreadable:' + _fn)
            continue
        _per = _s.get('per_page_text') or {}
        _lit = _e.get('searches', {}).get('price_code', {}).get('literal', '')
        if not _lit:
            c18_bad.append('no-price-literal:' + _fn)
            continue
        _tot = 0
        for _pno in sorted(_per):
            _tot = _tot + (_per[_pno] or '').count(_lit)
        _man_tot = _e.get('searches', {}).get('price_code', {}).get('total_hits', None)
        if _tot != _man_tot:
            c18_bad.append('price-hits:' + _fn + ':' + str(_man_tot) + '->' + str(_tot))
    if not c18_bad:
        ok('C18')
    else:
        bad('C18', 'price-hits-match', ';'.join(c18_bad[:3]))

    c19_bad = []
    for _fn in EXPECTED_NEW_FILES:
        _e = fts_by_name.get(_fn)
        if _e is None:
            c19_bad.append('missing-fts:' + _fn)
            continue
        _p = fts_path_for(_e, files_new_by_name, root)
        _s = scan_pdf_all(str(_p))
        if not _s.get('readable'):
            c19_bad.append('unreadable:' + _fn)
            continue
        _per = _s.get('per_page_text') or {}
        for _t in _e.get('searches', {}).get('tr_codes', []) or []:
            _lit = _t.get('literal', '')
            _tot = 0
            for _pno in sorted(_per):
                _tot = _tot + (_per[_pno] or '').count(_lit)
            if _tot != _t.get('total_hits', None):
                c19_bad.append('tr-hits:' + _fn + ':' + _lit + ':' + str(_t.get('total_hits')) + '->' + str(_tot))
                break
    if not c19_bad:
        ok('C19')
    else:
        bad('C19', 'tr-hits-match', ';'.join(c19_bad[:3]))

    c20_bad = []
    for _fn in EXPECTED_NEW_FILES:
        _e = fts_by_name.get(_fn)
        if _e is None:
            c20_bad.append('missing-fts:' + _fn)
            continue
        _p = fts_path_for(_e, files_new_by_name, root)
        _s = scan_pdf_all(str(_p))
        if not _s.get('readable'):
            c20_bad.append('unreadable:' + _fn)
            continue
        _per = _s.get('per_page_text') or {}
        _sch = _e.get('searches', {}) or {}
        _lits = []
        _lits.append((_sch.get('price_code', {}) or {}).get('literal', ''))
        for _t in _sch.get('tr_codes', []) or []:
            _lits.append(_t.get('literal', ''))
        for _kw, _kv in (_sch.get('keywords', {}) or {}).items():
            _lits.append(_kw)
        for _lit in _lits:
            if not _lit:
                continue
            _pages = []
            for _pno in sorted(_per):
                if _lit in (_per[_pno] or ''):
                    _pages.append(_pno)
            _man_pages = None
            if _lit == (_sch.get('price_code', {}) or {}).get('literal', ''):
                _man_pages = (_sch.get('price_code', {}) or {}).get('hit_pages', None)
            else:
                for _t in _sch.get('tr_codes', []) or []:
                    if _t.get('literal', '') == _lit:
                        _man_pages = _t.get('hit_pages', None)
                        break
                if _man_pages is None:
                    _man_pages = (_sch.get('keywords', {}) or {}).get(_lit, {}).get('hit_pages', None)
            if sorted(_pages) != sorted(_man_pages or []):
                c20_bad.append('hit-pages:' + _fn + ':' + _lit)
                break
    if not c20_bad:
        ok('C20')
    else:
        bad('C20', 'hit-pages-match', ';'.join(c20_bad[:3]))

    c21_bad = []
    for _fn in EXPECTED_NEW_FILES:
        _e = fts_by_name.get(_fn)
        if _e is None:
            c21_bad.append('missing-fts:' + _fn)
            continue
        _p = fts_path_for(_e, files_new_by_name, root)
        _s = scan_pdf_all(str(_p))
        if not _s.get('readable'):
            c21_bad.append('unreadable:' + _fn)
            continue
        _per = _s.get('per_page_text') or {}
        _pc = _s.get('page_count', 0)
        _fln = _s.get('failed_page_numbers', []) or []
        _ctxs = _e.get('hit_contexts', []) or []
        _sch = _e.get('searches', {}) or {}
        _has_hit = False
        _pt = (_sch.get('price_code', {}) or {}).get('total_hits', 0)
        if isinstance(_pt, int) and _pt > 0:
            _has_hit = True
        for _t in _sch.get('tr_codes', []) or []:
            if isinstance(_t.get('total_hits', 0), int) and _t.get('total_hits', 0) > 0:
                _has_hit = True
        if _has_hit and len(_ctxs) == 0:
            c21_bad.append('ctx-empty-but-hits:' + _fn)
            continue
        if len(_ctxs) == 0:
            continue
        for _ci, _c0 in enumerate(_ctxs):
            if not isinstance(_c0, dict):
                c21_bad.append('ctx-not-dict:' + _fn + ':i' + str(_ci))
                continue
            _pg = _c0.get('page', 0)
            _cx = _c0.get('context', '')
            if (not isinstance(_pg, int)) or isinstance(_pg, bool):
                c21_bad.append('ctx-page-type:' + _fn + ':i' + str(_ci))
                continue
            if _pg < 1 or _pg > _pc:
                c21_bad.append('ctx-page-range:' + _fn + ':i' + str(_ci))
                continue
            if _pg not in _per:
                c21_bad.append('ctx-page-missing:' + _fn + ':i' + str(_ci))
                continue
            if _pg in (_fln or []):
                c21_bad.append('ctx-page-failed:' + _fn + ':p' + str(_pg) + ':i' + str(_ci))
                continue
            _tx = _per.get(_pg, '')
            if (not isinstance(_tx, str)) or len(_tx.strip()) == 0:
                c21_bad.append('ctx-page-empty:' + _fn + ':p' + str(_pg) + ':i' + str(_ci))
                continue
            if (not isinstance(_cx, str)) or len(_cx) == 0:
                c21_bad.append('ctx-empty:' + _fn + ':i' + str(_ci))
                continue
            if _cx not in _tx:
                c21_bad.append('ctx-not-in-page:' + _fn + ':p' + str(_pg) + ':i' + str(_ci))
                continue
    if not c21_bad:
        ok('C21')
    else:
        bad('C21', 'hit-context-match', ';'.join(c21_bad[:3]))

    c22_bad = []
    for _fn in EXPECTED_NEW_FILES:
        _e = fts_by_name.get(_fn)
        if _e is None:
            c22_bad.append('missing-fts:' + _fn)
            continue
        _pc = _e.get('page_count', -1)
        _ex = _e.get('extracted_pages', -2)
        _fl = _e.get('failed_pages', -3)
        _fln = _e.get('failed_page_numbers', []) or []
        _cp = bool(_e.get('extraction_complete', False))
        _should = (_fl == 0 and _ex == _pc and len(_fln) == 0 and _pc > 0)
        if _cp != _should:
            c22_bad.append('complete-iff-failed0:' + _fn)
    if not c22_bad:
        ok('C22')
    else:
        bad('C22', 'no-partial-as-full', ';'.join(c22_bad[:3]))

    c23_bad = []
    for _r in recs:
        if _r.get('assessment', {}).get('status') != 'B':
            continue
        _w = _r.get('assessment', {}).get('why_not_higher', '') or ''
        if '不升A' not in _w:
            c23_bad.append(str(_r.get('tr_code', '?')) + ':why-missing')
            continue
        _q = _r.get('direct_mapping_quote', '')
        if isinstance(_q, str) and len(_q.strip()) > 0:
            c23_bad.append(str(_r.get('tr_code', '?')) + ':direct-quote-used')
    if not c23_bad:
        ok('C23')
    else:
        bad('C23', 'same-page-not-mapping', ';'.join(c23_bad[:4]))

    c24_bad = []
    if counts != {'A': 0, 'B': 11, 'C': 1, 'D': 0, 'E': 0}:
        c24_bad.append('counts-unexpected')
    try:
        _rep = SUPPLEMENT_REPORT.read_text(encoding='utf-8')
    except Exception:
        _rep = ''
        c24_bad.append('report-unreadable')
    for _fn in EXPECTED_NEW_FILES:
        if _fn not in _rep:
            c24_bad.append('report-missing-file:' + _fn)
            break
    if '逐页extract_text全册扫描' not in _rep and '独立全文抽取' not in _rep:
        c24_bad.append('report-missing-method')
    for _fn in EXPECTED_NEW_FILES:
        _e = fts_by_name.get(_fn)
        if _e is None:
            c24_bad.append('missing-fts:' + _fn)
            break
        _sch = _e.get('searches', {}) or {}
        if (_sch.get('price_code', {}) or {}).get('total_hits', -1) != 1:
            c24_bad.append('hits-pattern-price:' + _fn)
            break
        for _t in _sch.get('tr_codes', []) or []:
            if _t.get('total_hits', -1) != 0:
                c24_bad.append('hits-pattern-tr:' + _fn + ':' + str(_t.get('literal', '')))
                break
        else:
            for _kv in (_sch.get('keywords', {}) or {}).values():
                if _kv.get('total_hits', -1) != 0:
                    c24_bad.append('hits-pattern-kw:' + _fn)
                    break
            continue
        break
    for _r in recs:
        _nrr = _r.get('new_retrieval', {}) or {}
        _ff = _nrr.get('files_found', []) or []
        if len(_ff) == 0:
            continue
        _qq = _nrr.get('quote_or_extraction_result', '') or ''
        if '1次' not in _qq or '0次' not in _qq:
            c24_bad.append('quote-pattern:' + str(_r.get('tr_code', '?')))
            break
    if not c24_bad:
        ok('C24')
    else:
        bad('C24', 'report-manifest-scan', ';'.join(c24_bad[:3]))

    c25_bad = []
    _c25_pin = '593cf2b1d97c2db1c67a0b25435b94688a697ecd'
    if m.get('input_head', '') != _c25_pin:
        c25_bad.append('input-head-mismatch')
    try:
        _c25_man_text = json.dumps(m, ensure_ascii=False)
    except Exception:
        _c25_man_text = ''
        c25_bad.append('manifest-dump-failed')
    if _c25_pin not in _c25_man_text:
        c25_bad.append('manifest-missing-pin')
    try:
        _c25_rep_text = SUPPLEMENT_REPORT.read_text(encoding='utf-8')
    except Exception:
        _c25_rep_text = ''
        c25_bad.append('report-unreadable')
    if _c25_pin not in _c25_rep_text:
        c25_bad.append('report-missing-pin')
    if 'af4b8a7' in _c25_man_text:
        c25_bad.append('manifest-has-old-head')
    if 'af4b8a7' in _c25_rep_text:
        c25_bad.append('report-has-old-head')
    if _c25_pin not in (gen_text or ''):
        c25_bad.append('gen-missing-pin')
    if not c25_bad:
        ok('C25')
    else:
        bad('C25', 'input-head-pinned', ';'.join(c25_bad[:3]))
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

def _checks_only_cmd(manifest_p):
    cmd = [sys.executable, str(VERIFY_SELF), '--checks-only', '--manifest', str(manifest_p)]
    if '--skip-db' in sys.argv:
        cmd.append('--skip-db')
    return cmd

def run_checks_only(manifest_p):
    cmd = _checks_only_cmd(manifest_p)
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

    def mut_t7(d):
        old = None
        for f in d.get('full_text_scan', {}).get('files', []):
            if f.get('file') == '000016_Index_Methodology_cn.pdf':
                old = f['searches']['price_code']['total_hits']
                f['searches']['price_code']['total_hits'] = old + 1
        return 'obj=full_text_scan.files[000016].searches.price_code.total_hits old=' + str(old) + ' new=' + str(old + 1 if isinstance(old, int) else old) + ' tmp=manifest-only cleaned=rmtree-base recover=baseline-rerun'

    def mut_t8(d):
        old = None
        lit = ''
        for f in d.get('full_text_scan', {}).get('files', []):
            if f.get('file') == '000016_Index_Methodology_cn.pdf':
                for t in f['searches']['tr_codes']:
                    if t.get('literal') == 'H00016':
                        old = t.get('total_hits')
                        lit = 'H00016'
                        t['total_hits'] = (old + 1) if isinstance(old, int) else 1
        return 'obj=full_text_scan.files[000016].searches.tr_codes[H00016].total_hits old=' + str(old) + ' new=1 lit=' + lit + ' tmp=manifest-only cleaned=rmtree-base recover=baseline-rerun'

    def mut_t9(d):
        old = None
        for f in d.get('full_text_scan', {}).get('files', []):
            if f.get('file') == '000016_Index_Methodology_cn.pdf':
                old = f.get('extracted_pages')
                f['extracted_pages'] = (old - 1) if isinstance(old, int) else old
        return 'obj=full_text_scan.files[000016].extracted_pages old=' + str(old) + ' new=' + str((old - 1) if isinstance(old, int) else old) + ' tmp=manifest-only cleaned=rmtree-base recover=baseline-rerun'

    def mut_t10(d):
        old = None
        for f in d.get('full_text_scan', {}).get('files', []):
            if f.get('file') == '000016_Index_Methodology_cn.pdf':
                old = list(f['searches']['price_code'].get('hit_pages', []))
                f['searches']['price_code']['hit_pages'] = [2]
        return 'obj=full_text_scan.files[000016].searches.price_code.hit_pages old=' + str(old) + ' new=[2] tmp=manifest-only cleaned=rmtree-base recover=baseline-rerun'

    def mut_t11(d):
        from pypdf import PdfReader, PdfWriter
        target = '000016_Index_Methodology_cn.pdf'
        src = ROOT / RAW_NEW_SUB / target
        sub = base_tmp / 't11'
        sub.mkdir(parents=True, exist_ok=True)
        dst = sub / target
        r = PdfReader(str(src))
        w = PdfWriter()
        for i in range(len(r.pages) - 1):
            w.add_page(r.pages[i])
        with open(dst, 'wb') as fo:
            w.write(fo)
        nh = sha256_file(dst)
        nb = dst.stat().st_size
        npages = len(r.pages) - 1
        old_sha = ''
        old_bytes = 0
        old_pages = 0
        for f in d['files_new']:
            if f['file'] == target:
                old_sha = f.get('sha256', '')
                old_bytes = f.get('bytes', 0)
                f['sha256'] = nh
                f['bytes'] = nb
                f['path'] = str(dst)
        for f in d.get('full_text_scan', {}).get('files', []):
            if f.get('file') == target:
                old_pages = f.get('page_count', 0)
                f['sha256'] = nh
                f['bytes'] = nb
                f['path'] = str(dst)
                f['page_count'] = npages
        return 'obj=tmp-copy-delete-last-page file=' + target + ' old_sha=' + str(old_sha)[:16] + ' new_sha=' + str(nh)[:16] + ' old_bytes=' + str(old_bytes) + ' new_bytes=' + str(nb) + ' old_pages=' + str(old_pages) + ' new_pages=' + str(npages) + ' hits-retained extracted-retained tmp=' + str(sub) + ' cleaned=rmtree-base recover=baseline-rerun sha-excluded'

    def mut_t12(d):
        target = '000905_Index_Methodology_cn.pdf'
        sub = base_tmp / 't12'
        sub.mkdir(parents=True, exist_ok=True)
        miss = sub / target
        if miss.exists():
            miss.unlink()
        for f in d['files_new']:
            if f['file'] == target:
                f['path'] = str(miss)
        for f in d.get('full_text_scan', {}).get('files', []):
            if f.get('file') == target:
                f['path'] = str(miss)
        return 'obj=missing-file file=' + target + ' miss=' + str(miss) + ' tmp=' + str(sub) + ' cleaned=rmtree-base recover=baseline-rerun'

    def mut_t13(d):
        from pypdf import PdfReader, PdfWriter
        from pypdf.generic import DecodedStreamObject, NameObject
        target = '000016_Index_Methodology_cn.pdf'
        src = ROOT / RAW_NEW_SUB / target
        raw = src.read_bytes()
        orig_sha = sha256_file(src)
        old = b'000016'
        new = b'000017'
        old_s = old.decode()
        new_s = new.decode()
        print('[T13] file=' + target)
        print('[T13] orig_sha=' + str(orig_sha))
        print('[T13] raw_count_old=' + str(raw.count(old)) + ' raw_count_new=' + str(raw.count(new)))
        man_hits = None
        for f in d.get('full_text_scan', {}).get('files', []):
            if f.get('file') == target:
                man_hits = f.get('searches', {}).get('price_code', {}).get('total_hits', None)
        s0 = scan_pdf_all(str(src))
        t0 = (s0.get('per_page_text', {}) or {}).get(1, '')
        before_hits = t0.count(old_s)
        j0 = t0.find(old_s)
        before_frag = t0[max(0, j0 - 40):j0 + 40] if j0 >= 0 else ''
        sub = base_tmp / 't13'
        sub.mkdir(parents=True, exist_ok=True)
        dst = sub / target
        dst.write_bytes(raw.replace(old, new))
        s1 = scan_pdf_all(str(dst))
        t1 = (s1.get('per_page_text', {}) or {}).get(1, '')
        pre1 = bool(s1.get('readable')) and (s1.get('page_count', -1) == s0.get('page_count', -2)) and (new_s in t1) and (t1.count(old_s) != man_hits)
        print('[T13] attempt1=raw-equal-length-replace openable=' + str(bool(s1.get('readable'))) + ' pages=' + str(s1.get('page_count')) + ' orig_pages=' + str(s0.get('page_count')) + ' has_new=' + str(new_s in t1) + ' old_hits=' + str(t1.count(old_s)) + ' manifest_hits=' + str(man_hits) + ' precheck=' + ('PASS' if pre1 else 'FAIL'))
        mod_page = 1
        if not pre1:
            print('[T13] retry=decoded-content-stream-equal-length-replace reason=raw-hits-all-in-xref-no-text-change')
            r = PdfReader(str(src))
            w = PdfWriter()
            for pg in r.pages:
                w.add_page(pg)
            for i in range(len(w.pages)):
                dd = w.pages[i].get_contents().get_data()
                if old in dd:
                    nd = dd.replace(old, new)
                    so = DecodedStreamObject()
                    so.set_data(nd)
                    ref = w._add_object(so)
                    w.pages[i][NameObject('/Contents')] = ref
                    mod_page = i + 1
            with open(dst, 'wb') as fo:
                w.write(fo)
            s1 = scan_pdf_all(str(dst))
            t1 = (s1.get('per_page_text', {}) or {}).get(mod_page, '')
            pre1 = bool(s1.get('readable')) and (s1.get('page_count', -1) == s0.get('page_count', -2)) and (new_s in t1) and (t1.count(old_s) != man_hits)
            print('[T13] attempt2 openable=' + str(bool(s1.get('readable'))) + ' pages=' + str(s1.get('page_count')) + ' has_new=' + str(new_s in t1) + ' old_hits=' + str(t1.count(old_s)) + ' manifest_hits=' + str(man_hits) + ' precheck=' + ('PASS' if pre1 else 'FAIL'))
        new_sha = sha256_file(dst)
        new_bytes = dst.stat().st_size
        after_hits_old = t1.count(old_s)
        after_hits_new = t1.count(new_s)
        j1 = t1.find(new_s)
        after_frag = t1[max(0, j1 - 40):j1 + 40] if j1 >= 0 else ''
        orig_sha_re = sha256_file(src)
        print('[T13] codecs old=' + old_s + ' new=' + new_s + ' mod_page=' + str(mod_page))
        print('[T13] before_frag=' + before_frag.replace(chr(10), '|'))
        print('[T13] after_frag=' + after_frag.replace(chr(10), '|'))
        print('[T13] before_hits_old=' + str(before_hits) + ' after_hits_old=' + str(after_hits_old) + ' after_hits_new=' + str(after_hits_new) + ' manifest_hits=' + str(man_hits))
        print('[T13] tmp_sha=' + str(new_sha) + ' tmp_bytes=' + str(new_bytes))
        print('[T13] orig_sha_recheck=' + str(orig_sha_re) + ' unchanged=' + str(orig_sha_re == orig_sha))
        for f in d['files_new']:
            if f['file'] == target:
                f['sha256'] = new_sha
                f['bytes'] = new_bytes
                f['path'] = str(dst)
        for f in d.get('full_text_scan', {}).get('files', []):
            if f.get('file') == target:
                f['sha256'] = new_sha
                f['bytes'] = new_bytes
                f['path'] = str(dst)
        return 'obj=tmp-content-tamper file=' + target + ' old_sha=' + str(orig_sha)[:16] + ' new_sha=' + str(new_sha)[:16] + ' mod_page=' + str(mod_page) + ' manifest_hits=' + str(man_hits) + ' tmp_hits_old=' + str(after_hits_old) + ' tmp=' + str(sub) + ' cleaned=rmtree-base recover=baseline-rerun sha-synced'

    def mut_t14(d):
        pairs = []
        for f in d.get('full_text_scan', {}).get('files', []):
            pairs.append((f.get('file', ''), len(f.get('hit_contexts', []) or [])))
        pairs.sort(key=lambda kv: kv[1], reverse=True)
        print('[T14] ctx_counts=' + ';'.join([k + ':' + str(v) for k, v in pairs]))
        pick = pairs[0][0] if pairs else '000016_Index_Methodology_cn.pdf'
        topn = pairs[0][1] if pairs else 0
        if topn <= 1:
            pick = '000016_Index_Methodology_cn.pdf'
        mode = ''
        for f in d.get('full_text_scan', {}).get('files', []):
            if f.get('file') != pick:
                continue
            ctxs = f.get('hit_contexts', []) or []
            n_before = len(ctxs)
            plit = (f.get('searches', {}).get('price_code', {}) or {}).get('literal', '000016')
            php = (f.get('searches', {}).get('price_code', {}) or {}).get('hit_pages', [1]) or [1]
            if len(ctxs) <= 1:
                f['hit_contexts'].append({'page': php[0], 'literal': plit, 'context': 'VERIFIER_PROBE_NONEXISTENT_000016'})
                mode = 'append-fake-second page=' + str(php[0]) + ' literal=' + str(plit)
            else:
                ctxs[1]['context'] = 'VERIFIER_PROBE_NONEXISTENT_000016'
                mode = 'corrupt-second-ctx i=1'
            print('[T14] target=' + pick + ' nctx_before=' + str(n_before) + ' ' + mode)
        return 'obj=nonfirst-context-tamper file=' + pick + ' ' + mode + ' tmp=manifest-only cleaned=rmtree-base recover=baseline-rerun'

    def _t15_core(d):
        target = '000016_Index_Methodology_cn.pdf'
        n_before = 0
        n_after = 0
        plit = '000016'
        php = 1
        for f in d.get('full_text_scan', {}).get('files', []):
            if f.get('file') != target:
                continue
            n_before = len(f.get('hit_contexts', []) or [])
            plit = (f.get('searches', {}).get('price_code', {}) or {}).get('literal', '000016')
            hp = (f.get('searches', {}).get('price_code', {}) or {}).get('hit_pages', [1]) or [1]
            php = hp[0] if hp else 1
            f['hit_contexts'].append({'page': php, 'literal': plit, 'context': 'VERIFIER_PROBE_NONEXISTENT_A'})
            f['hit_contexts'].append({'page': php, 'literal': plit, 'context': 'VERIFIER_PROBE_NONEXISTENT_B'})
            n_after = len(f.get('hit_contexts', []) or [])
        return target, n_before, n_after, plit, php

    def mut_t15(d):
        target, n_before, n_after, plit, php = _t15_core(d)
        print('[T15] target=' + target + ' nctx_before=' + str(n_before) + ' nctx_after=' + str(n_after))
        print('[T15] bogus1=VERIFIER_PROBE_NONEXISTENT_A bogus2=VERIFIER_PROBE_NONEXISTENT_B')
        print('[T15] page=' + str(php) + ' literal=' + str(plit))
        return 'obj=two-bogus-contexts file=' + target + ' nctx_before=' + str(n_before) + ' nctx_after=' + str(n_after) + ' tmp=manifest-only cleaned=rmtree-base recover=baseline-rerun'

    one('1', 'B-to-A H00016, why stripped', ['C04', 'C09'], mut_t1)
    one('2', 'C-to-A 399997CNY02', ['C04', 'C06', 'C09'], mut_t2)
    one('3', 'delete H00922 record', ['C01', 'C09', 'C10'], mut_t3)
    one('4', 'evidence url to third-party domain', ['C08'], mut_t4)
    one('5', 'H-N merge basis', ['C07'], mut_t5)
    one('6', 'manifest sha zeroed for 000016 methodology', ['C02'], mut_t6)
    one('7', 'tamper price hits 000016 1-to-2', ['C18', 'C24'], mut_t7)
    one('8', 'tamper TR hits H00016 0-to-1', ['C19', 'C24'], mut_t8)
    one('9', 'extracted_pages shrink 000016', ['C17', 'C22'], mut_t9)
    one('10', 'hit pages tamper price 000016 [1]-to-[2]', ['C20'], mut_t10)
    one('11', 'tmp copy delete last page keep hits', ['C17', 'C22'], mut_t11)
    one('12', 'missing PDF via tmpdir redirect 000905', ['C02', 'C15', 'C16', 'C17', 'C18', 'C19', 'C20', 'C21'], mut_t12)
    one('13', 'real-pdf content tamper 000016 000016-to-000017', ['C18', 'C20', 'C21'], mut_t13)
    one('14', 'non-first-context tamper fake second ctx', ['C21'], mut_t14)
    one('15', 'two-bogus-contexts idx1 idx2', ['C21'], mut_t15)
    d15ev = copy.deepcopy(m_orig)
    _t15_core(d15ev)
    mp15ev = write_tmp_manifest(d15ev, '15ev')
    cmd15ev = _checks_only_cmd(mp15ev)
    r15ev = subprocess.run(cmd15ev, cwd=str(ROOT), capture_output=True, text=True, encoding='utf-8')
    _t15_detail_lines = []
    for _ln in (r15ev.stdout or '').splitlines():
        if _ln.startswith('FAIL'):
            print('[T15-evidence] ' + _ln)
            _t15_detail_lines.append(_ln)
    _t15_detail_text = '\n'.join(_t15_detail_lines)
    _t15_has_filename = '000016_Index_Methodology_cn.pdf' in _t15_detail_text
    _t15_has_i1 = ':i1' in _t15_detail_text
    _t15_has_i2 = ':i2' in _t15_detail_text
    _t15_fail_cids = []
    for _ln in _t15_detail_lines:
        _mm = re.match(r'FAIL\s+(C\d\d)\b', _ln)
        if _mm:
            _t15_fail_cids.append(_mm.group(1))
    _t15_only_c21 = set(_t15_fail_cids) == {'C21'}
    _t15_detail_ok = bool(_t15_has_filename and _t15_has_i1 and _t15_has_i2 and _t15_only_c21)
    print('[T15] detail-has-filename=' + str(_t15_has_filename) + ' has-i1=' + str(_t15_has_i1) + ' has-i2=' + str(_t15_has_i2) + ' only-C21=' + str(_t15_only_c21))
    for _r in results:
        if _r.get('tag') == '15':
            _r['verdict'] = bool(_r.get('verdict') and _t15_detail_ok)
            _r['detail_ok'] = _t15_detail_ok
    print('[T15] detail-verdict=' + ('OK' if _t15_detail_ok else 'FAIL'))
    shutil.rmtree(base_tmp, ignore_errors=True)
    cleaned = not base_tmp.exists()
    print('[T13] tmp_cleanup_removed_with_base=' + str(cleaned))
    print('[T14] tmp_cleanup_manifest_only_removed_with_base=' + str(cleaned))
    print('[T15] tmp_cleanup_manifest_only_removed_with_base=' + str(cleaned))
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
    total_ok = (not failed) and (len(nok) == 15) and cleaned and (rc_base == 0)
    print('TOTAL: ' + ('PASS' if total_ok else 'FAIL'))
    sys.exit(0 if total_ok else 1)

if __name__ == '__main__':
    main()
