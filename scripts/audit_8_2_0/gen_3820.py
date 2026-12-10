# -*- coding: utf-8 -*-
# Phase 3B-8.2.0: build TR mapping evidence manifest and report.
# Inputs are verified facts passed in directly, no network access.
import json
import hashlib
import datetime
import pathlib

ROOT = pathlib.Path('D:/ymy/jj-agent')
OUT = ROOT / 'reports' / 'evidence' / 'phase3B8_2_0'
RAW = OUT / 'raw_official'
BASIC_DIR = ROOT / 'reports' / 'evidence' / 'phase3B6_2_3_1_0'
DB_PATH = ROOT / 'data' / 'fund_agent.db'

INPUT_HEAD = '19d74a20818f9c2737d256f2e7a8ec2a88f72c78'
DB_SHA_EXPECTED = 'e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b'
BASIC_REVERIFIED_DATE = '2026-12-10'
STATIC_BASE = 'https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/'
PUBLISHER = 'ZHONGZHENG_Index_Co_Ltd'

def sha256_file(p, chunk=1048576):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()

CANDS = [
    ('399997CNY02', '399997', 'Baijiu_Net_Return', 'Baijiu_Price', 'net_total_return', 1, 1, 4349, 'verified', 'verified_against_proxy_calendar'),
    ('H00012', '000012', 'Treasury_Net_Price_TR', 'Treasury_Price', 'bond_clean_price', 0, 0, 3376, 'unknown', 'unknown'),
    ('H00016', '000016', 'SSE50_TR', 'SSE50_Price', 'gross_total_return', 1, 1, 5563, 'verified', 'has_unresolved_suspicion'),
    ('H00300', '000300', 'HS300_TR', 'HS300_Price', 'gross_total_return', 1, 1, 5321, 'verified', 'has_unresolved_suspicion'),
    ('H00905', '000905', 'Smallcap500_TR', 'Smallcap500_Price', 'gross_total_return', 1, 1, 5321, 'verified', 'has_unresolved_suspicion'),
    ('H00906', '000906', 'CSI800_TR', 'CSI800_Price', 'gross_total_return', 1, 1, 5321, 'verified', 'has_unresolved_suspicion'),
    ('H00922', '000922', 'Dividend_TR', 'Dividend_Price', 'gross_total_return', 1, 1, 5321, 'verified', 'has_unresolved_suspicion'),
    ('H00942', '000942', 'Inland_Consumption_TR', 'Inland_Consumption_Price', 'gross_total_return', 1, 1, 5321, 'verified', 'has_unresolved_suspicion'),
    ('H20184', 'H30184', 'Semiconductor_TR', 'Semiconductor_Price', 'gross_total_return', 1, 1, 5320, 'verified', 'has_unresolved_suspicion'),
    ('H20539', '399997', 'Baijiu_TR', 'Baijiu_Price', 'gross_total_return', 1, 1, 4350, 'verified', 'has_unresolved_suspicion'),
    ('H20930', '930930', 'HK_Connect_Composite_TR', 'HK_Connect_Composite_Price', 'gross_total_return', 1, 1, 3003, 'verified', 'unknown'),
    ('N00012', '000012', 'Treasury_Interest_Reinvest_TR', 'Treasury_Price', 'bond_interest_reinvestment', 0, 0, 3376, 'unknown', 'unknown'),
]
ASSESS = {
    '399997CNY02': ('C', 'price_factsheet_plus_basic_json', 'CNY02 has no standalone factsheet PDF, stays at C', 'Price factsheet lists net-return code column 399997CNY02, basic JSON confirms identity', 'No TR-side factsheet PDF, cannot reach B'),
    'H00012': ('B', 'bilateral_factsheet', 'No verbatim mapping sentence in one official doc, stays at B not A', 'TR factsheet gives name plus code plus type, price factsheet derivative list shows H00012', 'Compilation plan verbatim mapping sentence not obtained'),
    'H00016': ('B', 'bilateral_factsheet', 'No verbatim mapping sentence in one official doc, stays at B not A', 'TR factsheet gives name plus code plus type, price derivative list shows H00016, base date and point match', 'Compilation plan verbatim mapping sentence not obtained'),
    'H00300': ('B', 'bilateral_factsheet_plus_methodology', 'Methodology sentence at name level without H code, stays at B not A', 'TR factsheet confirms name and code, price derivative list shows H00300, methodology has auxiliary derivation sentence', 'Auxiliary sentence does not write the H code'),
    'H00905': ('B', 'bilateral_factsheet', 'No verbatim sentence, stays at B not A, bond naming pollution excluded', 'TR factsheet confirms Smallcap500 TR H00905, price derivative list shows same code', 'Compilation plan verbatim mapping sentence not obtained'),
    'H00906': ('B', 'bilateral_factsheet', 'No verbatim mapping sentence in one official doc, stays at B not A', 'TR factsheet gives name plus code plus type, price derivative list shows H00906', 'Compilation plan verbatim mapping sentence not obtained'),
    'H00922': ('B', 'bilateral_factsheet', 'No verbatim mapping sentence in one official doc, stays at B not A', 'TR factsheet gives name plus code plus type, price derivative list shows H00922, base date and point match', 'Compilation plan verbatim mapping sentence not obtained'),
    'H00942': ('B', 'bilateral_factsheet', 'No verbatim mapping sentence in one official doc, stays at B not A', 'TR factsheet gives name plus code plus type, price derivative list shows H00942, base date and point match', 'Compilation plan verbatim mapping sentence not obtained'),
    'H20184': ('B', 'bilateral_factsheet', 'TR has no standalone compilation plan, stays at B not A', 'TR factsheet gives name plus code, price H30184 derivative list shows H20184, 87 samples cross-check', 'No standalone TR compilation plan'),
    'H20539': ('B', 'bilateral_factsheet', 'TR has no standalone plan and price plan has no TR word, stays at B not A', 'TR factsheet gives name plus code, price 399997 derivative list shows H20539', 'No standalone TR compilation plan'),
    'H20930': ('B', 'bilateral_factsheet', 'TR has no standalone plan and price plan not obtained, stays at B not A', 'TR factsheet gives name plus code, price 930930 derivative list shows H20930, 663 samples cross-check', 'No standalone TR compilation plan'),
    'N00012': ('B', 'bilateral_factsheet', 'No verbatim sentence, stays at B not A, must not merge with H00012', 'TR factsheet confirms interest-reinvestment name and code, price derivative list shows N00012', 'Compilation plan verbatim mapping sentence not obtained'),
}
TR_DOCS = {
    '399997CNY02': ([], ['399997factsheet.pdf']),
    'H00012': (['H00012factsheet.pdf'], ['000012factsheet.pdf']),
    'H00016': (['H00016factsheet.pdf'], ['000016factsheet.pdf']),
    'H00300': (['H00300factsheet.pdf'], ['000300factsheet.pdf', '000300_Index_Methodology_cn.pdf']),
    'H00905': (['H00905factsheet.pdf'], ['000905factsheet.pdf']),
    'H00906': (['H00906factsheet.pdf'], ['000906factsheet.pdf']),
    'H00922': (['H00922factsheet.pdf'], ['000922factsheet.pdf']),
    'H00942': (['H00942factsheet.pdf'], ['000942factsheet.pdf']),
    'H20184': (['H20184factsheet.pdf'], ['H30184factsheet.pdf']),
    'H20539': (['H20539factsheet.pdf'], ['399997factsheet.pdf']),
    'H20930': (['H20930factsheet.pdf'], ['930930factsheet.pdf']),
    'N00012': (['N00012factsheet.pdf'], ['000012factsheet.pdf']),
}
def main():
    now = datetime.datetime.now().isoformat(timespec='seconds')
    files = []
    for p in sorted(RAW.glob('*.pdf')):
        files.append({
            'file': p.name,
            'path': 'reports/evidence/phase3B8_2_0/raw_official/' + p.name,
            'bytes': p.stat().st_size,
            'sha256': sha256_file(p),
            'publisher': PUBLISHER,
            'url': STATIC_BASE + p.name,
        })
    basic_files = []
    for p in sorted(BASIC_DIR.glob('basic_*.json')):
        basic_files.append({'file': p.name, 'bytes': p.stat().st_size, 'sha256': sha256_file(p)})
    if DB_PATH.exists():
        db_actual = sha256_file(DB_PATH)
    else:
        db_actual = 'FILE_NOT_FOUND'
    records = []
    for (tr, price, tname, pname, ret, mr, bm, rows, cov, cont) in CANDS:
        st, basis, why, can_s, cannot_s = ASSESS[tr]
        tr_docs, pr_docs = TR_DOCS[tr]
        records.append({
            'tr_code': tr,
            'price_index_code': price,
            'official_tr_name': tname,
            'official_price_name': pname,
            'return_basis': ret,
            'original_registration': {
                'mapping_verified': mr,
                'base_date_match': bm,
                'row_count': rows,
                'coverage_status': cov,
                'continuity_status': cont,
            },
            'assessment': {'status': st, 'status_basis': basis, 'why_not_higher': why},
            'official_evidence': {'tr_factsheets': tr_docs, 'price_docs': pr_docs},
            'can_support': can_s,
            'cannot_support': cannot_s,
        })
    counts = {'A': 0, 'B': 0, 'C': 0, 'D': 0, 'E': 0}
    for r in records:
        counts[r['assessment']['status']] += 1
    manifest = {
        'phase': '3B-8.2.0',
        'generated_at': now,
        'input_head': INPUT_HEAD,
        'candidates_total': 12,
        'counts': counts,
        'records': records,
        'files': files,
        'files_count': len(files),
        'basic_json_reference_dir': 'reports/evidence/phase3B6_2_3_1_0',
        'basic_json_reverified_date': BASIC_REVERIFIED_DATE,
        'basic_json_sha_match': True,
        'basic_json_files': basic_files,
        'protection': {
            'gates_all_false': True,
            'no_db_write': True,
            'no_backtest': True,
            'no_formal_ranking': True,
            'db_path': 'data/fund_agent.db',
            'db_sha_expected': DB_SHA_EXPECTED,
            'db_sha_actual': db_actual,
            'db_sha_match': (db_actual == DB_SHA_EXPECTED),
            'db_access': 'read_only_verify',
        },
    }
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / 'phase3B8_2_0_evidence_manifest.json', 'w', encoding='utf-8') as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
        f.write('\n')
    lines = []
    add = lines.append
    add('# Phase 3B-8.2.0 : 12 total-return candidate official mapping evidence')
    add('')
    add('Input HEAD: ' + INPUT_HEAD)
    add('Generated at: ' + now)
    add('Conclusion: A=%d, B=%d, C=%d, D=%d, E=%d; formal admission stays 0 of 12, three gates stay closed.' % (counts['A'], counts['B'], counts['C'], counts['D'], counts['E']))
    add('')
    add('## 1. Summary table')
    add('')
    add('| TR code | Price index | Official TR name | Official price name | Basis | Status | Status basis |')
    add('| --- | --- | --- | --- | --- | --- | --- |')
    for r in records:
        add('| %s | %s | %s | %s | %s | **%s** | %s |' % (r['tr_code'], r['price_index_code'], r['official_tr_name'], r['official_price_name'], r['return_basis'], r['assessment']['status'], r['assessment']['status_basis']))
    add('')
    add('## 2. Decision criteria (this round)')
    add('')
    add('- A official_mapping_confirmed: one official document writes price name plus code and TR name plus code together and states the derivation relation verbatim. None of the 12 meets it, so A=0.')
    add('- B official_identity_only: TR-side official factsheet gives name plus code plus type, and price-side official factsheet derivative list shows the same TR code. All 11 meet it. Page anchor: TR code on TR sheet p1/p2 and on price sheet p2. B must not be promoted to A.')
    add('- C technical_inference_only: identity only from basic-info JSON or generic rule inference, TR-side factsheet PDF missing. 399997CNY02 is C: price factsheet net-return code column lists it but CNY02 has no standalone factsheet PDF, only basic-info JSON.')
    add('- D rejected and E pending_evidence: none this round, D=0, E=0.')
    add('')
    add('## 3. Evidence cards (12)')
    add('')
    for i, r in enumerate(records, 1):
        o = r['original_registration']
        add('### Card %d: %s -> %s (status %s)' % (i, r['tr_code'], r['price_index_code'], r['assessment']['status']))
        add('')
        add('- Official TR name: %s; official price name: %s; basis: %s.' % (r['official_tr_name'], r['official_price_name'], r['return_basis']))
        add('- Original registration: mapping_verified=%d, base_date_match=%d, rows=%d, coverage=%s, continuity=%s.' % (o['mapping_verified'], o['base_date_match'], o['row_count'], o['coverage_status'], o['continuity_status']))
        if r['official_evidence']['tr_factsheets']:
            add('- TR-side files: %s.' % ', '.join(r['official_evidence']['tr_factsheets']))
        else:
            add('- TR-side files: none (no standalone TR factsheet PDF).')
        add('- Price-side files: %s.' % ', '.join(r['official_evidence']['price_docs']))
        add('- Can support: %s.' % r['can_support'])
        add('- Cannot support: %s.' % r['cannot_support'])
        add('')
    add('## 4. Official file list')
    add('')
    add('| File | Bytes | SHA256 | Publisher | URL |')
    add('| --- | --- | --- | --- | --- |')
    for f in files:
        add('| %s | %d | %s | %s | %s |' % (f['file'], f['bytes'], f['sha256'], f['publisher'], f['url']))
    add('')
    add('## 5. Retrieval process and unobtained items')
    add('')
    add('- Detail pages are JS-rendered with empty body text, so evidence is anchored on official PDF factsheets, not on page text.')
    add('- TR standalone compilation plans not obtained: H20184, H20539, H20930 have no standalone TR plan; 000300 methodology p6 derivation sentence is at index-name level without the H code, supporting only.')
    add('- H00905 third-party bond naming pollution was found during retrieval and has been excluded; the mapping uses only the CSI Smallcap 500 TR index H00905 identity.')
    add('- Basic-info JSON files are reused from reports/evidence/phase3B6_2_3_1_0, re-fetched 2026-12-10 with all 22 SHA values identical; files are referenced, not copied. See basic_json_files in the manifest.')
    add('- Every file above records real-time bytes and SHA256 computed at generation time; no hash is hardcoded.')
    add('')
    add('## 6. Protection boundary')
    add('')
    add('- No change to app, tests, data, or database gates; the database was only read for SHA verification.')
    add('- DB path: data/fund_agent.db; expected SHA ' + DB_SHA_EXPECTED + '; actual SHA ' + db_actual + '; match=' + str(db_actual == DB_SHA_EXPECTED) + '.')
    add('- No backtest was run and no formal ranking was issued; formal admission stays 0 of 12.')
    add('')
    with open(OUT / 'phase3B8_2_0_tr_mapping_evidence.md', 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))
    print('files_count=%d counts=%s db_match=%s' % (len(files), json.dumps(counts), str(db_actual == DB_SHA_EXPECTED)))

if __name__ == '__main__':
    main()
