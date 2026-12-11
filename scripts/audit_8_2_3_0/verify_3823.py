# -*- coding: utf-8 -*-
# verify_3823 checks C1-C20 + negatives N1-N16
import csv, hashlib, json, re, shutil, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
ROOT = Path(__file__).resolve().parents[2]
EV = ROOT / 'reports' / 'evidence' / 'phase3B8_2_3_0'
ALLOWED = ['official_daily_data_available','official_partial_data_available','official_data_requires_authorization','official_data_unavailable','unknown']
EXP = ['399997CNY02','H00012','H00016','H00300','H00905','H00906','H00922','H00942','H20184','H20539','H20930','N00012']
SEALED = ['reports/evidence/phase3B8_2_0','reports/evidence/phase3B8_2_1','reports/evidence/phase3B8_2_2_0','reports/evidence/phase3B8_2_2_1','reports/evidence/phase3B6_2_3_1_0']
GATE_KEYS = ['ready_for_backtest','ready_for_formal_ranking','benchmark_fully_reproducible']
SHARED_COLS = ['source_tier','url','need_login','need_auth','has_daily_close','has_full_range','has_return_field','caliber_determinable','pubdate_determinable','revision_info','conclusion']
ALLOW_HOSTS = ('www.csindex.com.cn','csindex.com.cn','oss-ch.csindex.com.cn')
CALIBER_KW = ['全收益','净收益','全价','净价','价格','利息','再投资','收益']
def sha_file(p):
    h = hashlib.sha256()
    f = open(p,'rb')
    while True:
        b = f.read(1048576)
        if not b:
            break
        h.update(b)
    f.close()
    return h.hexdigest()
def nval(v):
    if v is True:
        return 'true'
    if v is False:
        return 'false'
    if v is None:
        return ''
    return str(v).strip().lower()
def load_csv(p):
    f = open(p, newline='', encoding='utf-8')
    r = list(csv.DictReader(f)); f.close()
    return r
def load_json(p):
    f = open(p, encoding='utf-8')
    d = json.load(f); f.close()
    return d
def get_surveyed(r):
    s = r.get('surveyed_paths')
    if isinstance(s, str):
        try:
            return json.loads(s)
        except Exception:
            return {}
    return s if isinstance(s, dict) else {}
def validate_paths(manifest_p, matrix_p, attempts_p, comp_p, master_p, ev_dir, invp=None):
    res = {}
    try:
        M = load_json(manifest_p)
    except Exception as e:
        return {'C1':(False,'manifest load fail')}
    mat = load_csv(matrix_p)
    att = load_csv(attempts_p)
    comp = load_csv(comp_p)
    master = open(master_p, encoding='utf-8').read()
    recs = M.get('records',[])
    rmap = {r.get('tr_code'):r for r in recs}
    mmap = {r.get('tr_code'):r for r in mat}
    c1 = len(recs)==12 and set(rmap.keys())==set(EXP) and len(mat)==12 and set(mmap.keys())==set(EXP)
    attcodes = set([a.get('tr_code') for a in att])
    compcodes = set([c.get('tr_code') for c in comp])
    c1 = c1 and set(EXP).issubset(attcodes) and attcodes.issubset(set(EXP)|{'SITE'}) and compcodes==set(EXP)
    nomerge = all('/' not in str(k) for k in list(rmap.keys())+list(mmap.keys())+list(attcodes)+list(compcodes))
    c1 = c1 and nomerge
    res['C1'] = (c1, '12 independent' if c1 else 'incomplete/merged')
    c2 = all(r.get('conclusion') in ALLOWED for r in recs) and all(r.get('conclusion') in ALLOWED for r in mat)
    res['C2'] = (c2, 'vocab ok' if c2 else 'bad vocab')
    from collections import Counter
    cnt = Counter([r.get('conclusion') for r in recs])
    mc = M.get('counts',{})
    c3 = all(mc.get(k,0)==cnt.get(k,0) for k in ALLOWED) and sum(mc.values())==12
    res['C3'] = (c3, 'counts match' if c3 else 'counts mismatch '+str(dict(cnt))+' vs '+str(mc))
    c4 = True
    for code in EXP:
        a = rmap.get(code,{}); b = mmap.get(code,{})
        if not str(a.get('url','')).startswith('https://www.csindex.com.cn/'):
            c4 = False
        if a.get('source_tier')!='L1' or b.get('source_tier')!='L1':
            c4 = False
        if a.get('url')!=b.get('url'):
            c4 = False
    res['C4'] = (c4, 'tier url ok' if c4 else 'tier url bad')
    c5 = True; m5 = ''
    for r in recs:
        pf = ev_dir / ('probe_raw/basic_' + str(r.get('tr_code')) + '.json')
        if not pf.exists():
            c5 = False; m5 = 'missing '+r.get('tr_code'); break
        if sha_file(pf)!=r.get('basic_sha256'):
            c5 = False; m5 = 'sha mismatch '+r.get('tr_code'); break
        if pf.stat().st_size!=r.get('basic_bytes'):
            c5 = False; m5 = 'bytes mismatch '+r.get('tr_code'); break
    res['C5'] = (c5, 'probe ok' if c5 else m5)
    c6 = True; m6 = ''
    for r in recs:
        rows = [a for a in att if a.get('tr_code')==r.get('tr_code')]
        if not rows:
            c6 = False; m6 = 'no rows '+r.get('tr_code'); break
        if not all(a.get('has_close')=='false' for a in rows):
            c6 = False; m6 = 'has_close not all false '+r.get('tr_code'); break
        if r.get('conclusion')=='official_data_unavailable':
            ff = ev_dir / ('failures/failure_' + r.get('tr_code') + '.json')
            if not ff.exists():
                c6 = False; m6 = 'no failure '+r.get('tr_code'); break
            if r.get('has_daily_close')!=False:
                c6 = False; m6 = 'flag not false '+r.get('tr_code'); break
            if r.get('has_full_range')!=False or r.get('has_return_field')!=False:
                c6 = False; m6 = 'range/return not false '+r.get('tr_code'); break
    res['C6'] = (c6, 'unavail ok' if c6 else m6)
    c7 = True; m7 = 'avail vacuous/ok'
    for r in recs:
        c = r.get('conclusion')
        if c in ('official_daily_data_available','official_partial_data_available'):
            rows = [a for a in att if a.get('tr_code')==r.get('tr_code')]
            if not any(a.get('has_close')=='true' for a in rows):
                c7 = False; m7 = 'avail no close '+r.get('tr_code'); break
            if r.get('has_daily_close')!=True:
                c7 = False; m7 = 'avail flag false '+r.get('tr_code'); break
            rp = ev_dir / ('raw_official/' + r.get('tr_code') + '.csv')
            if not rp.exists() or rp.stat().st_size==0:
                c7 = False; m7 = 'avail no raw '+r.get('tr_code'); break
        if c=='official_data_requires_authorization' and nval(r.get('need_auth'))!='true':
            c7 = False; m7 = 'auth need_auth false '+r.get('tr_code'); break
        if c=='official_data_unavailable' and nval(r.get('need_auth'))=='true':
            c7 = False; m7 = 'unavail with need_auth true '+r.get('tr_code'); break
    res['C7'] = (c7, m7)
    c8 = True; m8 = 'surveyed ok'
    for r in recs:
        s = get_surveyed(r)
        if not s or not s.get('basic_url') or not s.get('detail_url'):
            c8 = False; m8 = 'surveyed missing basic/detail '+r.get('tr_code'); break
        if not isinstance(s.get('perf_urls'),list) or len(s.get('perf_urls'))<2:
            c8 = False; m8 = 'surveyed missing dual perf '+r.get('tr_code'); break
        if 'detail_links_found' not in s or 'site_pages' not in s or not s.get('site_pages'):
            c8 = False; m8 = 'surveyed missing download/site refs '+r.get('tr_code'); break
        if 'js_apis_found' not in s or 'static_refs_total' not in s:
            c8 = False; m8 = 'surveyed missing static/js refs '+r.get('tr_code'); break
        urls = set([a.get('url') for a in att if a.get('tr_code')==r.get('tr_code')])
        if len(urls)<4:
            c8 = False; m8 = 'dedup urls<4 '+r.get('tr_code'); break
        if r.get('conclusion')=='official_data_unavailable':
            ff = ev_dir / ('failures/failure_' + r.get('tr_code') + '.json')
            if not ff.exists() or r.get('has_daily_close')!=False:
                c8 = False; m8 = 'unavail evidence missing '+r.get('tr_code'); break
    if c8:
        stmts = ['简介/编制方案≠日度数据','口径已知≠数据可获取','无修订记录≠未发生修订']
        miss = [x for x in stmts if x not in master]
        if miss:
            c8 = False; m8 = 'master missing stmts: ' + ';'.join(miss)
    res['C8'] = (c8, m8)
    c9 = ('H00012' in rmap) and ('N00012' in rmap) and ('399997CNY02' in rmap) and ('H20539' in rmap)
    c9 = c9 and not any('/' in str(k) for k in rmap.keys())
    c9 = c9 and ('H00012/N00012' not in master or '独立' in master)
    merged_file = any('/' in str(k) for k in rmap.keys())
    if merged_file:
        c9 = False
    m9 = 'independent ok'
    if c9:
        for code in EXP:
            a9 = rmap.get(code,{}); b9 = mmap.get(code,{})
            if not a9 or not b9:
                c9 = False; m9 = 'login/auth missing '+code; break
            if nval(a9.get('need_login'))!=nval(b9.get('need_login')) or nval(a9.get('need_auth'))!=nval(b9.get('need_auth')):
                c9 = False; m9 = 'login/auth drift '+code; break
    res['C9'] = (c9, 'independent+login/auth match ok' if c9 else m9)
    c10 = True; m10 = 'cross ok'
    for code in EXP:
        if code not in rmap or code not in mmap:
            c10 = False; m10 = 'missing '+code; break
        for k in SHARED_COLS:
            if nval(rmap[code].get(k))!=nval(mmap[code].get(k)):
                c10 = False; m10 = 'drift '+code+'.'+k; break
        if not c10:
            break
    if M.get('input_head','') not in master:
        c10 = False; m10 = 'head not in master'
    res['C10'] = (c10, m10)
    try:
        real = sha_file(ROOT / 'data' / 'fund_agent.db')
        c11 = (M.get('db_sha256')==real and M.get('protection',{}).get('db_readonly_sha')==real)
        m11 = 'db ok' if c11 else 'db sha mismatch'
    except Exception as e:
        c11 = False; m11 = 'db read fail'
    res['C11'] = (c11, m11)
    c12 = True; m12 = 'gates false'
    try:
        svc = open(ROOT / 'app' / 'fund' / 'benchmark_engine' / 'service.py', encoding='utf-8').read()
        for k in GATE_KEYS:
            m = re.search(r'"' + k + r'"\s*:\s*(True|False)', svc)
            if not m or m.group(1)!='False':
                c12 = False; m12 = 'service gate not false: '+k; break
    except Exception:
        c12 = False; m12 = 'service read fail'
    g = M.get('protection',{}).get('gates',{})
    if set(g.keys())!=set(GATE_KEYS) or any(g.get(k)!=False for k in GATE_KEYS):
        c12 = False; m12 = 'manifest gates mismatch ' + str(g)
    res['C12'] = (c12, m12)
    try:
        o = subprocess.run(['git','status','--porcelain'],capture_output=True,text=True,timeout=15,cwd=str(ROOT))
        lines = o.stdout.splitlines()
        bad2 = [l for l in lines if any(s in l for s in SEALED)]
        c13 = len(bad2)==0
        m13 = 'sealed clean' if c13 else 'sealed dirty: '+';'.join(bad2[:3])
    except Exception as e:
        c13 = False; m13 = 'git fail'
    res['C13'] = (c13, m13)
    pats = [r'password',r'passwd',r'token',r'secret',r'\bkey\b',r'api_key',r'apikey']
    c14 = True; m14 = 'no secret'
    check_files = [master_p, manifest_p, matrix_p, attempts_p, comp_p, str(ev_dir / 'probe_index.json')]
    for p in check_files:
        try:
            t = open(p, encoding='utf-8', errors='ignore').read()
        except Exception:
            c14 = False; m14 = 'read fail '+str(p); break
        for pat in pats:
            if re.search(pat, t, re.IGNORECASE):
                # allowlist: probe_index discovery_source redacted marker contains 'secret-pattern' word secret -> skip that marker
                # check if the only hit is the redaction marker
                tmp = re.sub(r'\[redacted-secret-pattern\]', '', t)
                if re.search(pat, tmp, re.IGNORECASE):
                    c14 = False; m14 = 'secret in '+Path(p).name+' '+pat; break
        if not c14:
            break
    res['C14'] = (c14, m14)
    c15 = True; m15 = 'probe coverage ok'
    try:
        idx = load_json(ev_dir / 'probe_index.json')
        if len(att)!=len(idx):
            c15 = False; m15 = 'attempts(%d)!=probe_index(%d)' % (len(att), len(idx))
        else:
            have = set([(e.get('tr_code'),e.get('url')) for e in idx])
            for e in idx:
                fp = ev_dir / str(e.get('file',''))
                if not fp.exists():
                    c15 = False; m15 = 'index file missing '+str(e.get('file')); break
                if sha_file(fp)!=e.get('sha256'):
                    c15 = False; m15 = 'index sha mismatch '+str(e.get('file')); break
            if c15:
                att_map = {(a.get('tr_code'),a.get('url')):a for a in att}
                idx_map = {(e.get('tr_code'),e.get('url')):e for e in idx}
                if set(att_map.keys())!=set(idx_map.keys()):
                    c15 = False; m15 = 'attempt/probe key mismatch'
                else:
                    for k, a in att_map.items():
                        e = idx_map[k]
                        if a.get('resp_sha256')!=e.get('sha256'):
                            c15 = False; m15 = 'sha cross mismatch '+str(k); break
                        # static/js-api必须在note/restriction中注明
                        if e.get('kind') in ('static-resource','js-api'):
                            if e.get('kind') not in str(a.get('restriction','')) and e.get('kind') not in str(a.get('note','')):
                                c15 = False; m15 = 'static/js note missing '+str(k); break
                    if c15 and len(recs)!=12:
                        c15 = False; m15 = 'manifest records!=12'
    except Exception as e:
        c15 = False; m15 = 'probe_index fail '+repr(e)[:120]
    res['C15'] = (c15, m15)
    # C16 HTML资源引用提取完整性
    c16 = True; m16 = 'static refs complete'
    try:
        idx2 = load_json(ev_dir / 'probe_index.json')
        static_urls_idx = set([e.get('url') for e in idx2 if e.get('kind')=='static-resource'])
        scr_re = re.compile(r'<script[^>]+src\s*=\s*["\']([^"\']+)["\']', re.I)
        lnk_re = re.compile(r'<link[^>]+href\s*=\s*["\']([^"\']+)["\']', re.I)
        import urllib.parse as uparse2
        extracted = set()
        html_files = []
        for code in EXP:
            html_files.append((ev_dir / ('probe_raw/detail_'+code+'.html'), 'https://www.csindex.com.cn/zh-CN/indices/index-detail/'+code))
        for sid in ['home','index_list','service','product']:
            html_files.append((ev_dir / ('probe_raw/site_'+sid+'.html'), 'https://www.csindex.com.cn/'))
        for fp, base in html_files:
            if not fp.exists():
                c16 = False; m16 = 'html missing '+fp.name; break
            html = open(fp, encoding='utf-8', errors='ignore').read()
            raws = []
            for pat in (scr_re, lnk_re):
                for m in pat.finditer(html):
                    raw = m.group(1).strip()
                    if not raw or raw.startswith(('javascript:','mailto:','tel:','data:')):
                        continue
                    raws.append(raw)
            for raw in raws:
                full = uparse2.urljoin(base, raw)
                pu = uparse2.urlparse(full)
                if pu.scheme not in ('http','https'):
                    continue
                extracted.add(full)
        if c16:
            if extracted!=static_urls_idx:
                miss = sorted(list(extracted-static_urls_idx))[:3]
                extra = sorted(list(static_urls_idx-extracted))[:3]
                c16 = False; m16 = 'static url mismatch miss=%s extra=%s' % (miss, extra)
    except Exception as e:
        c16 = False; m16 = 'c16 fail '+repr(e)[:120]
    res['C16'] = (c16, m16)
    # C17 JS/CSS归档SHA交叉一致
    c17 = True; m17 = 'static sha cross ok'
    try:
        idx3 = load_json(ev_dir / 'probe_index.json')
        att3 = load_csv(attempts_p)
        att_map3 = {(a.get('tr_code'),a.get('url')):a for a in att3}
        for e in idx3:
            if e.get('kind') in ('static-resource','js-api'):
                fp = ev_dir / str(e.get('file',''))
                if not fp.exists():
                    c17 = False; m17 = 'static file missing '+str(e.get('file')); break
                if sha_file(fp)!=e.get('sha256'):
                    c17 = False; m17 = 'static sha mismatch '+str(e.get('file')); break
                k = (e.get('tr_code'),e.get('url'))
                a = att_map3.get(k)
                if not a or a.get('resp_sha256')!=e.get('sha256'):
                    c17 = False; m17 = 'static attempts sha mismatch '+str(k); break
    except Exception as e:
        c17 = False; m17 = 'c17 fail'
    res['C17'] = (c17, m17)
    # C18 API必须有discovery_source
    c18 = True; m18 = 'api discovery ok'
    try:
        idx4 = load_json(ev_dir / 'probe_index.json')
        js_entries = [e for e in idx4 if e.get('kind')=='js-api']
        if len(js_entries)==0:
            c18 = False; m18 = 'no js-api entries'
        else:
            for e in js_entries:
                ds = str(e.get('discovery_source',''))
                if not ds or ':' not in ds:
                    c18 = False; m18 = 'api no discovery_source '+e.get('url',''); break
                if len(ds) > 300:
                    c18 = False; m18 = 'discovery too long '+e.get('url',''); break
                frag = ds.split(' ',1)[1] if ' ' in ds else ds
                if len(frag) > 200:
                    c18 = False; m18 = 'fragment>200 '+e.get('url',''); break
                for pat in pats:
                    if re.search(pat, ds, re.IGNORECASE) and '[redacted' not in ds:
                        c18 = False; m18 = 'secret in discovery '+e.get('url',''); break
                host = e.get('url','')
                import urllib.parse as uparse3
                h = uparse3.urlparse(host).hostname or ''
                if h not in ALLOW_HOSTS:
                    c18 = False; m18 = 'api non-official host '+host; break
    except Exception as e:
        c18 = False; m18 = 'c18 fail'
    res['C18'] = (c18, m18)
    # C19 状态与字段证据一致
    c19 = True; m19 = 'field evidence ok'
    for r in recs:
        code = r.get('tr_code')
        ff = ev_dir / ('failures/failure_' + str(code) + '.json')
        try:
            F = load_json(str(ff))
        except Exception:
            if r.get('conclusion')=='official_data_unavailable':
                c19 = False; m19 = 'no failure '+str(code); break
            else:
                c19 = False; m19 = 'unknown no failure file '+str(code); break
        conc = r.get('conclusion')
        if conc=='official_data_unavailable':
            if '充分调查' not in str(F.get('unavailable_evidence',''))+str(F.get('reason','')):
                c19 = False; m19 = 'unavail no full-survey evidence '+str(code); break
            if nval(r.get('need_login'))!='unknown':
                c19 = False; m19 = 'need_login must be unknown '+str(code); break
            if not str(F.get('need_login_evidence','')):
                c19 = False; m19 = 'need_login no reason '+str(code); break
            if r.get('caliber_determinable') is True:
                src = str(F.get('caliber_source',''))+str(r.get('caliber_source',''))
                if 'indexFullNameCn=' not in src:
                    c19 = False; m19 = 'caliber no full-name source '+str(code); break
                mfull = re.search(r'indexFullNameCn=(.+)', src)
                fn = mfull.group(1) if mfull else ''
                if not any(k in fn for k in CALIBER_KW):
                    c19 = False; m19 = 'caliber full-name no caliber kw '+str(code); break
            elif nval(r.get('caliber_determinable'))=='unknown':
                if not str(F.get('caliber_note','')):
                    c19 = False; m19 = 'caliber unknown no reason '+str(code); break
            else:
                c19 = False; m19 = 'caliber bad value '+str(code); break
            if not str(F.get('has_daily_close_evidence','')):
                c19 = False; m19 = 'no daily evidence '+str(code); break
        elif conc=='unknown':
            if not ff.exists():
                c19 = False; m19 = 'unknown no failure file '+str(code); break
            if not str(F.get('unknown_reason','')):
                c19 = False; m19 = 'unknown no缺据说明(need unknown_reason) '+str(code); break
        elif conc=='official_data_requires_authorization':
            txt = json.dumps(F, ensure_ascii=False) + json.dumps(get_surveyed(r), ensure_ascii=False)
            if 'http' not in txt:
                c19 = False; m19 = 'auth no URL evidence '+str(code); break
    res['C19'] = (c19, m19)
    # C20 unknown不得被自动升级(计数一致即可, 不强制分布; 且unavailable不得残留unknown_reason)
    c20 = True; m20 = 'unknown integrity ok'
    unk_recs = [r for r in recs if r.get('conclusion')=='unknown']
    if mc.get('unknown',0)!=len(unk_recs):
        c20 = False; m20 = 'unknown count mismatch'
    else:
        for r in recs:
            if r.get('conclusion')=='official_data_unavailable':
                ff = ev_dir / ('failures/failure_' + str(r.get('tr_code')) + '.json')
                try:
                    F = load_json(str(ff))
                    if 'unknown_reason' in F and '缺' in str(F.get('unknown_reason','')):
                        c20 = False; m20 = 'unavail keeps unknown_reason '+str(r.get('tr_code')); break
                except Exception:
                    pass
    res['C20'] = (c20, m20)
    try:
        from checks_3823 import run_all as _run_new
        _idx = load_json(ev_dir / 'probe_index.json')
        _new = _run_new(M, mat, att, _idx, ev_dir, Path(invp) if invp else ev_dir / 'js_data_service_inventory.csv')
        for _k, _v in _new.items():
            res[_k] = _v
    except Exception as e:
        for _k in ('C21', 'C22', 'C23', 'C24', 'C25'):
            res[_k] = (False, 'new-checks fail ' + repr(e)[:100])
    return res
def run_one(mp, mxp, atp, cpp, msp, evd, invp=None):
    return validate_paths(mp, mxp, atp, cpp, msp, evd, invp)
def judge(exp_ids, results):
    failed = set([k for k,v in results.items() if not v[0]])
    exp = set(exp_ids)
    return exp.issubset(failed) and len(failed - exp)==0, 'failed='+str(sorted(failed))+' exp='+str(sorted(exp))+' over='+str(sorted(failed-exp))
def copy_base(tmp):
    mp = tmp / 'manifest.json'; mxp = tmp / 'matrix.csv'; atp = tmp / 'attempts.csv'; cpp = tmp / 'comp.csv'; msp = tmp / 'master.md'; ivp = tmp / 'inventory.csv'
    shutil.copy(str(EV / 'official_data_manifest.json'), str(mp))
    shutil.copy(str(EV / 'official_source_matrix.csv'), str(mxp))
    shutil.copy(str(EV / 'acquisition_attempts.csv'), str(atp))
    shutil.copy(str(EV / 'source_comparison.csv'), str(cpp))
    shutil.copy(str(EV / 'master_audit.md'), str(msp))
    shutil.copy(str(EV / 'js_data_service_inventory.csv'), str(ivp))
    return mp, mxp, atp, cpp, msp, ivp
def wcsv(p, rows):
    f = open(p,'w',newline='',encoding='utf-8')
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader()
    for x in rows:
        w.writerow(x)
    f.close()
def wman(p, M):
    f = open(p,'w',encoding='utf-8'); json.dump(M,f,ensure_ascii=False,indent=2); f.close()
def base_ok():
    base = run_one(EV/'official_data_manifest.json',EV/'official_source_matrix.csv',EV/'acquisition_attempts.csv',EV/'source_comparison.csv',EV/'master_audit.md',EV)
    return all(v[0] for v in base.values())
def neg_tests():
    outs = []
    with tempfile.TemporaryDirectory(prefix='base_tmp') as td:
        tmp = Path(td)
        mp, mxp, atp, cpp, msp, ivp = copy_base(tmp)
        M = load_json(mp)
        M['records'][0]['conclusion'] = 'official_daily_data_available'
        M['records'][0]['has_daily_close'] = True
        wman(mp, M)
        r = run_one(mp, mxp, atp, cpp, msp, EV)
        ok, msg = judge(['C3','C7','C10','C20'], r)
        outs.append(('N1_forge_available', ok and base_ok(), msg))
    with tempfile.TemporaryDirectory(prefix='base_tmp') as td:
        tmp = Path(td)
        mp, mxp, atp, cpp, msp, ivp = copy_base(tmp)
        rows = load_csv(mxp)
        rows[3]['url'] = 'https://thirdparty.example.com/akshare/H00300'
        wcsv(mxp, rows)
        r = run_one(mp, mxp, atp, cpp, msp, EV)
        ok, msg = judge(['C4','C10'], r)
        outs.append(('N2_forge_url', ok and base_ok(), msg))
    with tempfile.TemporaryDirectory(prefix='base_tmp') as td:
        tmp = Path(td)
        mp, mxp, atp, cpp, msp, ivp = copy_base(tmp)
        M = load_json(mp)
        M['records'][5]['conclusion'] = 'official_daily_data_available'
        M['records'][5]['has_daily_close'] = True
        M['records'][5]['has_return_field'] = True
        wman(mp, M)
        rows = load_csv(mxp)
        for x in rows:
            if x['tr_code']=='H00906':
                x['conclusion'] = 'official_daily_data_available'
                x['has_daily_close'] = 'True'
                x['has_return_field'] = 'True'
        wcsv(mxp, rows)
        r = run_one(mp, mxp, atp, cpp, msp, EV)
        ok2, msg2 = judge(['C3','C7','C20'], r)
        outs.append(('N3_forge_points', ok2 and base_ok(), msg2))
    with tempfile.TemporaryDirectory(prefix='base_tmp') as td:
        tmp = Path(td)
        mp, mxp, atp, cpp, msp, ivp = copy_base(tmp)
        rows = load_csv(mxp)
        rows[0]['source_tier'] = 'L3'
        wcsv(mxp, rows)
        r = run_one(mp, mxp, atp, cpp, msp, EV)
        ok, msg = judge(['C4','C10'], r)
        outs.append(('N4_tier_drift', ok and base_ok(), msg))
    with tempfile.TemporaryDirectory(prefix='base_tmp') as td:
        tmp = Path(td)
        mp, mxp, atp, cpp, msp, ivp = copy_base(tmp)
        M = load_json(mp)
        M['records'][1]['conclusion'] = 'official_data_requires_authorization'
        M['records'][1]['need_auth'] = False
        wman(mp, M)
        rows = load_csv(mxp)
        for x in rows:
            if x['tr_code']=='H00012':
                x['conclusion'] = 'official_data_requires_authorization'
                x['need_auth'] = 'False'
        wcsv(mxp, rows)
        r = run_one(mp, mxp, atp, cpp, msp, EV)
        ok, msg = judge(['C3','C7','C20','C25'], r)
        outs.append(('N5_forge_auth', ok and base_ok(), msg))
    with tempfile.TemporaryDirectory(prefix='base_tmp') as td:
        tmp = Path(td)
        mp, mxp, atp, cpp, msp, ivp = copy_base(tmp)
        M = load_json(mp)
        M['records'] = [x for x in M['records'] if x['tr_code']!='H00922']
        wman(mp, M)
        rows = [x for x in load_csv(mxp) if x['tr_code']!='H00922']
        wcsv(mxp, rows)
        r = run_one(mp, mxp, atp, cpp, msp, EV)
        ok, msg = judge(['C1','C3','C4','C9','C10','C15','C20'], r)
        outs.append(('N6_delete_candidate', ok and base_ok(), msg))
    with tempfile.TemporaryDirectory(prefix='base_tmp') as td:
        tmp = Path(td)
        mp, mxp, atp, cpp, msp, ivp = copy_base(tmp)
        M = load_json(mp)
        nrec = None
        for x in M['records']:
            if x['tr_code']=='N00012':
                nrec = x
        M['records'] = [x for x in M['records'] if x['tr_code'] not in ('H00012','N00012')]
        merged = dict(nrec)
        merged['tr_code'] = 'H00012/N00012'
        M['records'].append(merged)
        wman(mp, M)
        r = run_one(mp, mxp, atp, cpp, msp, EV)
        ok, msg = judge(['C1','C3','C4','C5','C6','C8','C9','C10','C15','C19','C20','C25'], r)
        outs.append(('N7_merge_HN', ok and base_ok(), msg))
    with tempfile.TemporaryDirectory(prefix='base_tmp') as td:
        tmp = Path(td)
        mp, mxp, atp, cpp, msp, ivp = copy_base(tmp)
        M = load_json(mp)
        M['protection']['gates']['ready_for_backtest'] = True
        wman(mp, M)
        r = run_one(mp, mxp, atp, cpp, msp, EV)
        ok, msg = judge(['C12'], r)
        outs.append(('N8_tamper_gate', ok and base_ok(), msg))
    return outs
def neg_tests2():
    outs = []
    with tempfile.TemporaryDirectory(prefix='base_tmp') as td:
        tmp = Path(td)
        mp, mxp, atp, cpp, msp, ivp = copy_base(tmp)
        M = load_json(mp)
        for x in M['records']:
            if x['tr_code']=='H00012':
                x['need_auth'] = True
        wman(mp, M)
        r = run_one(mp, mxp, atp, cpp, msp, EV)
        ok, msg = judge(['C9','C10','C25'], r)
        outs.append(('N9_need_auth_true', ok and base_ok(), msg))
    with tempfile.TemporaryDirectory(prefix='base_tmp') as td:
        tmp = Path(td)
        mp, mxp, atp, cpp, msp, ivp = copy_base(tmp)
        M = load_json(mp)
        for x in M['records']:
            if x['tr_code']=='H00300':
                x['pubdate_determinable'] = True
        wman(mp, M)
        r = run_one(mp, mxp, atp, cpp, msp, EV)
        ok, msg = judge(['C10'], r)
        outs.append(('N10_pubdate_true', ok and base_ok(), msg))
    fp = EV / 'failures' / 'failure_H00922.json'
    bak = None
    try:
        bak = fp.read_bytes()
        fp.unlink()
        r = run_one(EV/'official_data_manifest.json',EV/'official_source_matrix.csv',EV/'acquisition_attempts.csv',EV/'source_comparison.csv',EV/'master_audit.md',EV)
        ok, msg = judge(['C19','C25'], r)
        outs.append(('N11_del_failure', ok, msg))
    finally:
        if bak is not None:
            fp.write_bytes(bak)
    outs.append(('N11_restore_baseline', base_ok(), 'baseline after restore'))
    with tempfile.TemporaryDirectory(prefix='base_tmp') as td:
        tmp = Path(td)
        mp, mxp, atp, cpp, msp, ivp = copy_base(tmp)
        M = load_json(mp)
        for x in M['records']:
            if x['tr_code']=='H00922':
                x['conclusion'] = 'official_data_unavailable'
        wman(mp, M)
        r = run_one(mp, mxp, atp, cpp, msp, EV)
        ok, msg = judge(['C3','C10','C19','C20','C25'], r)
        outs.append(('N12_unavail_unknown_nosync', ok and base_ok(), msg))
    return outs
def neg_tests3():
    outs = []
    with tempfile.TemporaryDirectory(prefix='base_tmp') as td:
        tmp = Path(td)
        mp, mxp, atp, cpp, msp, ivp = copy_base(tmp)
        M = load_json(mp)
        for x in M['records']:
            if x['tr_code']=='H00012':
                x['need_login'] = False
        wman(mp, M)
        r = run_one(mp, mxp, atp, cpp, msp, EV)
        ok, msg = judge(['C9','C10','C25'], r)
        outs.append(('N13_tamper_need_login', ok and base_ok(), msg))
    with tempfile.TemporaryDirectory(prefix='base_tmp') as td:
        tmp = Path(td)
        mp, mxp, atp, cpp, msp, ivp = copy_base(tmp)
        M = load_json(mp)
        for x in M['records']:
            if x['tr_code']=='H00300':
                x['caliber_determinable'] = False
        wman(mp, M)
        r = run_one(mp, mxp, atp, cpp, msp, EV)
        ok, msg = judge(['C10'], r)
        outs.append(('N14_tamper_caliber', ok and base_ok(), msg))
    # N15 delete a JS archive file (real file, restore after)
    try:
        idx = load_json(EV / 'probe_index.json')
        js_entries = [e for e in idx if e.get('kind')=='js-api']
        target_rel = js_entries[0].get('file') if js_entries else None
        if not target_rel:
            statics = [e for e in idx if e.get('kind')=='static-resource' and str(e.get('file','')).endswith('.js')]
            target_rel = statics[0].get('file') if statics else None
        fp = EV / target_rel if target_rel else None
        bak = fp.read_bytes() if fp and fp.exists() else None
        if fp and fp.exists():
            fp.unlink()
        r = run_one(EV/'official_data_manifest.json',EV/'official_source_matrix.csv',EV/'acquisition_attempts.csv',EV/'source_comparison.csv',EV/'master_audit.md',EV)
        ok, msg = judge(['C15','C17'], r)
        outs.append(('N15_del_js_archive', ok, msg))
        if bak is not None:
            fp.write_bytes(bak)
        outs.append(('N15_restore_baseline', base_ok(), 'baseline after restore'))
    except Exception as e:
        outs.append(('N15_del_js_archive', False, 'setup fail '+repr(e)[:120]))
    with tempfile.TemporaryDirectory(prefix='base_tmp') as td:
        tmp = Path(td)
        mp, mxp, atp, cpp, msp, ivp = copy_base(tmp)
        M = load_json(mp)
        # 先构造一条unknown(同步计数), 再把它改回unavailable但不同步证据/计数
        for x in M['records']:
            if x['tr_code']=='H00922':
                x['conclusion'] = 'unknown'
        M['counts'] = {'official_daily_data_available':0,'official_partial_data_available':0,'official_data_requires_authorization':0,'official_data_unavailable':11,'unknown':1}
        wman(mp, M)
        rows = load_csv(mxp)
        for x in rows:
            if x['tr_code']=='H00922':
                x['conclusion'] = 'unknown'
        wcsv(mxp, rows)
        # 第二步: 把这条unknown改回unavailable, 但不改counts(不同步证据)
        M2 = load_json(mp)
        for x in M2['records']:
            if x['tr_code']=='H00922':
                x['conclusion'] = 'official_data_unavailable'
        wman(mp, M2)
        # matrix保持unknown, counts保持11/1 -> C3计数不一致 + C10漂移 + C19未知缺据
        r = run_one(mp, mxp, atp, cpp, msp, EV)
        ok, msg = judge(['C3','C10','C19','C20','C25'], r)
        outs.append(('N16_unknown_to_unavail_nosync', ok and base_ok(), msg))
    return outs
def main():
    mode = 'full'
    if '--checks-only' in sys.argv:
        mode = 'checks-only'
    base = run_one(EV/'official_data_manifest.json',EV/'official_source_matrix.csv',EV/'acquisition_attempts.csv',EV/'source_comparison.csv',EV/'master_audit.md',EV)
    print('CHECKS:')
    okc = 0
    for k in sorted(base.keys()):
        v, m = base[k]
        print(k + ' ' + ('PASS' if v else 'FAIL') + ' ' + m)
        if v:
            okc = okc + 1
    print('checks ' + str(okc) + '/' + str(len(base)))
    if mode=='checks-only':
        sys.exit(0 if okc==len(base) else 1)
    negs = neg_tests() + neg_tests2() + neg_tests3()
    try:
        from neg4_3823 import neg_tests4 as _neg4
        negs = negs + _neg4()
    except Exception as e:
        negs = negs + [('N17_N19_setup', False, 'neg4 import fail ' + repr(e)[:100])]
    print('NEGATIVES:')
    okn = 0
    for name, ok, msg in negs:
        print(name + ' ' + ('PASS' if ok else 'FAIL') + ' ' + msg)
        if ok:
            okn = okn + 1
    print('negatives ' + str(okn) + '/' + str(len(negs)))
    sys.exit(0 if (okc==len(base) and okn==len(negs)) else 1)
if __name__=='__main__':
    main()
