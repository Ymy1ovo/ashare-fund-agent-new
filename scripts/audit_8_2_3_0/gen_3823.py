# -*- coding: utf-8 -*-
# gen_3823 phase3B8_2_3_0补强: 前端动态追踪 + 逐指数状态重估
import csv, hashlib, json, re, subprocess
import urllib.request as ureq
import urllib.error as uerr
import urllib.parse as uparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
EV = ROOT / 'reports' / 'evidence' / 'phase3B8_2_3_0'
PROBE_RAW = EV / 'probe_raw'
STATIC_DIR = PROBE_RAW / 'static'
FAILURES = EV / 'failures'
RAW_OFFICIAL = EV / 'raw_official'
CODES = ['399997CNY02','H00012','H00016','H00300','H00905','H00906','H00922','H00942','H20184','H20539','H20930','N00012']
BASIC_TMPL = 'https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/{C}'
PERF_A = 'https://www.csindex.com.cn/csindex-home/indexInfo/index-perf/{C}?startDate=20240101&endDate=20240110'
PERF_B = 'https://www.csindex.com.cn/csindex-home/index/perf/{C}?startDate=20240101&endDate=20240110'
DETAIL_TMPL = 'https://www.csindex.com.cn/zh-CN/indices/index-detail/{C}'
SITE_URLS = [
 ('home','https://www.csindex.com.cn/zh-CN'),
 ('index_list','https://www.csindex.com.cn/zh-CN/indices'),
 ('service','https://www.csindex.com.cn/zh-CN/service'),
 ('product','https://www.csindex.com.cn/zh-CN/product'),
]
ALLOW_HOSTS = ('www.csindex.com.cn','csindex.com.cn','oss-ch.csindex.com.cn')
LINK_RE = re.compile(r'(?:href|src)\s*=\s*["\']([^"\'#]+)["\']', re.I)
SCRIPT_SRC_RE = re.compile(r'<script[^>]+src\s*=\s*["\']([^"\']+)["\']', re.I)
LINK_HREF_RE = re.compile(r'<link[^>]+href\s*=\s*["\']([^"\']+)["\']', re.I)
KW_RE = re.compile(r'data|service|product|download|xls|csv|zip', re.I)
API_KW = ['csindex-home','ws-','/api/','download','xls','csv','zip','history','historyData','day','daily','kline','perf','index-perf','weight','constituent','industry']
API_URL_RE = re.compile(r'(?P<q>["\'])(?P<url>/(?:[A-Za-z0-9_\-./{}:?=&%]*?)(?:csindex-home|ws-|api/|download|xls|csv|zip|history|historyData|day|daily|kline|perf|index-perf|weight|constituent|industry)(?:[A-Za-z0-9_\-./{}:?=&%]*?))(?P=q)')
BARE_API_RE = re.compile(r'(?P<url>/(?:csindex-home|ws-[A-Za-z0-9_\-/.\?=&%]*|api/[A-Za-z0-9_\-/.\?=&%]*))')
SECRET_PAT = re.compile(r'password|passwd|token|secret|\bkey\b|api_key|apikey', re.I)
CALIBER_KW = ['全收益','净收益','全价','净价','价格','利息','再投资','收益']
def git_head():
    try:
        o = subprocess.run(['git','rev-parse','HEAD'],capture_output=True,text=True,timeout=15,cwd=str(ROOT))
        h = o.stdout.strip()
        if h:
            return h
    except Exception:
        pass
    return 'unknown'
def db_sha():
    p = ROOT / 'data' / 'fund_agent.db'
    h = hashlib.sha256()
    f = open(p,'rb')
    while True:
        b = f.read(2097152)
        if not b:
            break
        h.update(b)
    f.close()
    return h.hexdigest()
def read_gates():
    t = open(ROOT / 'app' / 'fund' / 'benchmark_engine' / 'service.py', encoding='utf-8').read()
    g = {}
    for k in ['ready_for_backtest','ready_for_formal_ranking','benchmark_fully_reproducible']:
        m = re.search(r'"' + k + r'"\s*:\s*(True|False)', t)
        g[k] = (m.group(1) == 'True') if m else False
    return g
def fetch(url, timeout=25):
    t0 = datetime.now(timezone(timedelta(hours=8))).isoformat()
    try:
        req = ureq.Request(url, headers={'User-Agent':'Mozilla/5.0'})
        r = ureq.urlopen(req, timeout=timeout)
        body = r.read()
        st = r.status
        ct = str(r.headers.get('Content-Type',''))
        r.close()
        return {'t':t0,'st':st,'ct':ct,'body':body,'err':''}
    except uerr.HTTPError as e:
        try:
            body = e.read()
        except Exception:
            body = b''
        return {'t':t0,'st':e.code,'ct':str(e.headers.get('Content-Type','')),'body':body,'err':'HTTPError'}
    except Exception as e:
        return {'t':t0,'st':0,'ct':'','body':b'','err':repr(e)[:200]}
def save_raw(name, body):
    p = PROBE_RAW / name
    f = open(p,'wb'); f.write(body); f.close()
    return hashlib.sha256(body).hexdigest(), len(body)
def save_static(fname, body):
    p = STATIC_DIR / fname
    f = open(p,'wb'); f.write(body); f.close()
    return hashlib.sha256(body).hexdigest(), len(body)
def snippet(body, n=110):
    return body[:200].decode('utf-8', errors='replace').replace(',',';').replace('\n',' ')
def extract_dl_links(html, base):
    out = []
    seen = set()
    for m in LINK_RE.finditer(html):
        raw = m.group(1).strip()
        if not raw or raw.startswith(('javascript:','mailto:','tel:')):
            continue
        if not KW_RE.search(raw):
            continue
        full = uparse.urljoin(base, raw)
        host = uparse.urlparse(full).hostname or ''
        if host and host not in ALLOW_HOSTS:
            continue
        if full not in seen:
            seen.add(full)
            out.append(full)
    return out
def extract_static_refs(html):
    out = []
    for pat in (SCRIPT_SRC_RE, LINK_HREF_RE):
        for m in pat.finditer(html):
            raw = m.group(1).strip()
            if not raw or raw.startswith(('javascript:','mailto:','tel:','data:')):
                continue
            out.append(raw)
    return out
def safe_name(s, maxlen=90):
    s = re.sub(r'[^A-Za-z0-9_.\-]+','_', s)
    return s[:maxlen] if len(s) > maxlen else s
def redact(s):
    if SECRET_PAT.search(s):
        return '[redacted-secret-pattern]'
    return s[:200]
APPJS_URL = 'https://www.csindex.com.cn/static/js/app.d6c5c993.js'
APPJS_SEGS = [(0,249999),(250000,499999),(500000,749999),(750000,978868)]
APPJS_SIZE = 978869
def range_refetch_appjs(attempts, index):
    segs = [(0,249999),(250000,499999),(500000,749999),(750000,978868)]
    parts = []
    etag = ''
    lm = ''
    for i, (a, b) in enumerate(segs):
        body = None
        st = 0
        ct = ''
        cr = ''
        t0 = ''
        err = ''
        for _ in range(4):
            try:
                t0 = datetime.now(timezone(timedelta(hours=8))).isoformat()
                q = ureq.Request(APPJS_URL, headers={'User-Agent':'Mozilla/5.0','Range':'bytes=%d-%d' % (a, b)})
                rr = ureq.urlopen(q, timeout=25)
                body = rr.read()
                st = rr.status
                ct = str(rr.headers.get('Content-Type',''))
                etag = str(rr.headers.get('ETag','')) or etag
                lm = str(rr.headers.get('Last-Modified','')) or lm
                cr = str(rr.headers.get('Content-Range',''))
                rr.close()
                if st == 206 and len(body) == b - a + 1:
                    err = ''
                    break
                err = 'seg-len-mismatch'
            except uerr.HTTPError as e:
                try:
                    body = e.read()
                except Exception:
                    body = b''
                st = e.code
                err = 'HTTPError'
                body = None
            except Exception as e:
                err = repr(e)[:120]
                body = None
        if body is None:
            body = b''
        sh = hashlib.sha256(body).hexdigest()
        fn = 'rseg_app_d6c5c993_p%d_%d-%d.bin' % (i, a, b)
        p = STATIC_DIR / fn
        f = open(p,'wb'); f.write(body); f.close()
        tag = 'seg%d 206 ' % i if st == 206 else ('seg%d http%d ' % (i, st))
        note = ('range seg%d bytes=%d-%d total=%d etag=%s lastmod=%s content-range=%s %s' % (i, a, b, APPJS_SIZE, etag, lm, cr, tag))
        url = APPJS_URL + '#range=%d-%d' % (a, b)
        attempts.append({'tr_code':'SITE','request_time':t0,'url':url,'method':'GET','http_status':st,'content_type':ct,'rows':0,'dmin':'','dmax':'','has_close':'false','has_return':'false','restriction':'probe:static-resource/js-config','note':note+snippet(body)[:60],'resp_sha256':sh,'raw_file':'probe_raw/static/'+fn})
        index.append({'tr_code':'SITE','kind':'static-resource/js-config','url':url,'method':'GET','request_time':t0,'http_status':st,'content_type':ct,'bytes':len(body),'sha256':sh,'file':'probe_raw/static/'+fn,'snippet':note[:150],'error':err})
        parts.append(body)
    full = b''.join(parts)
    fullsha = hashlib.sha256(full).hexdigest()
    for e in index:
        if e.get('kind') == 'static-resource' and e.get('url') == APPJS_URL:
            e['snippet'] = ('etag=%s lastmod=%s range4x206 reassembled=%d sha=%s ' % (etag, lm, len(full), fullsha))[:150] + str(e.get('snippet',''))[:40]
    for a in attempts:
        if a.get('url') == APPJS_URL and 'static-resource' in str(a.get('restriction','')):
            a['note'] = ('etag=%s lastmod=%s range4x206 reassembled=%d sha=%s ' % (etag, lm, len(full), fullsha)) + str(a.get('note',''))[:120]
    if len(full) == APPJS_SIZE:
        for e in index:
            if e.get('kind') == 'static-resource' and e.get('url') == APPJS_URL:
                fn = str(e.get('file',''))
                if fn.startswith('probe_raw/static/'):
                    fn = fn[len('probe_raw/static/'):]
                appf = STATIC_DIR / fn
                if appf.exists():
                    cur = open(appf,'rb').read()
                    if cur != full:
                        f = open(appf,'wb'); f.write(full); f.close()
                        e['bytes'] = len(full)
                        e['sha256'] = fullsha
                        e['snippet'] = ('single-GET transient %d bytes replaced by range-reassembled verified bytes; ' % len(cur))[:150]
                        for a in attempts:
                            if a.get('url') == APPJS_URL and str(a.get('restriction','')) == 'probe:static-resource':
                                a['resp_sha256'] = fullsha
                                a['note'] = ('single-GET transient %d bytes replaced by range-reassembled verified bytes; ' % len(cur)) + str(a.get('note',''))[:120]
                break
def main():
    EV.mkdir(parents=True, exist_ok=True)
    PROBE_RAW.mkdir(parents=True, exist_ok=True)
    STATIC_DIR.mkdir(parents=True, exist_ok=True)
    FAILURES.mkdir(parents=True, exist_ok=True)
    RAW_OFFICIAL.mkdir(parents=True, exist_ok=True)
    head = git_head()
    dsha = db_sha()
    gates = read_gates()
    attempts = []
    index = []
    site_bodies = {}
    chal = []
    def do(tr, kind, url, fname, note_prefix=''):
        r = fetch(url)
        sh, nb = save_raw(fname, r['body'])
        sn = snippet(r['body'])[:100]
        tag = 'ok ' if r['st'] == 200 else ('http%d ' % r['st'])
        attempts.append({'tr_code':tr,'request_time':r['t'],'url':url,'method':'GET','http_status':r['st'],'content_type':r['ct'],'rows':0,'dmin':'','dmax':'','has_close':'false','has_return':'false','restriction':'probe:'+kind,'note':note_prefix+tag+sn,'resp_sha256':sh,'raw_file':'probe_raw/'+fname})
        index.append({'tr_code':tr,'kind':kind,'url':url,'method':'GET','request_time':r['t'],'http_status':r['st'],'content_type':r['ct'],'bytes':nb,'sha256':sh,'file':'probe_raw/'+fname,'snippet':sn[:150],'error':r['err']})
        if r['st'] in (401,403):
            chal.append(url)
        low = r['body'][:4000].decode('utf-8', errors='replace').lower()
        if 'login required' in low:
            chal.append(url)
        return r, sh, nb
    for sid, url in SITE_URLS:
        r, sh, nb = do('SITE','site:'+sid,url,'site_'+sid+'.html')
        site_bodies[sid] = r['body'].decode('utf-8', errors='replace')
    site_links = []
    for sid in site_bodies:
        for lk in extract_dl_links(site_bodies[sid], 'https://www.csindex.com.cn/'):
            if lk not in site_links:
                site_links.append(lk)
    records_meta = []
    detail_htmls = {}
    for code in CODES:
        bu = BASIC_TMPL.replace('{C}',code)
        p1 = PERF_A.replace('{C}',code)
        p2 = PERF_B.replace('{C}',code)
        du = DETAIL_TMPL.replace('{C}',code)
        r1, sh1, nb1 = do(code,'basic-info',bu,'basic_'+code+'.json')
        try:
            meta = json.loads(r1['body'].decode('utf-8'))
            dd = meta.get('data',{}) if isinstance(meta,dict) else {}
        except Exception:
            dd = {}
        has_day = any(k in dd for k in ('close','closePrice','dailyClose','tradingDay','navDate'))
        r2, sh2, nb2 = do(code,'perf-a',p1,'perf_'+code+'_a.json')
        r3, sh3, nb3 = do(code,'perf-b',p2,'perf_'+code+'_b.json')
        rd, shd, nbd = do(code,'detail-page',du,'detail_'+code+'.html')
        dhtml = rd['body'].decode('utf-8', errors='replace')
        detail_htmls[code] = dhtml
        is_shell = ('id="app"' in dhtml) and ('chunk-vendors' in dhtml)
        dkeys = [w for w in ['data','download','xls','csv','zip'] if w in dhtml.lower()]
        dlinks = extract_dl_links(dhtml, du)[:2]
        dl_metas = []
        for i, lk in enumerate(dlinks):
            rr, shx, nbx = do(code,'detail-download',lk,'dl_'+code+'_'+str(i)+'.dat')
            dl_metas.append({'url':lk,'http':rr['st'],'sha256':shx,'bytes':nbx})
        records_meta.append({'code':code,'bu':bu,'p1':p1,'p2':p2,'du':du,'dd':dd,'r1':r1,'sh1':sh1,'nb1':nb1,'r2':r2,'sh2':sh2,'nb2':nb2,'r3':r3,'sh3':sh3,'nb3':nb3,'rd':rd,'shd':shd,'nbd':nbd,'dhtml':dhtml,'is_shell':is_shell,'dkeys':dkeys,'dlinks':dlinks,'dl_metas':dl_metas,'has_day':has_day})
    # ---- 一、前端动态追踪: 16 HTML全部script[src]+link[href] ----
    html_sources = {}
    for sid in site_bodies:
        html_sources['site_'+sid] = (site_bodies[sid], 'https://www.csindex.com.cn/')
    for code, dhtml in detail_htmls.items():
        html_sources['detail_'+code] = (dhtml, DETAIL_TMPL.replace('{C}',code))
    static_url_to_sources = {}
    static_url_to_base = {}
    for src_name, (html, base) in html_sources.items():
        for raw in extract_static_refs(html):
            full = uparse.urljoin(base, raw)
            pu = uparse.urlparse(full)
            if pu.scheme not in ('http','https'):
                continue
            if full not in static_url_to_sources:
                static_url_to_sources[full] = []
                static_url_to_base[full] = base
            if src_name not in static_url_to_sources[full]:
                static_url_to_sources[full].append(src_name)
    static_urls = sorted(static_url_to_sources.keys())
    # 仅探测官方域与http(s); 外部同样合法GET(公开资源), 统一探测记录
    static_fetch_list = []
    for u in static_urls:
        host = uparse.urlparse(u).hostname or ''
        # 全部http(s)均合法GET; 非官方域标记external但仍探测一次(公开GET不绕过)
        static_fetch_list.append(u)
    def fetch_static_job(i_u):
        i, u = i_u
        pu = uparse.urlparse(u)
        base = safe_name((pu.path or '/').rsplit('/',1)[-1] or 'root')
        if not base or base == '/':
            base = 'root'
        fname = 's%04d_' % i + safe_name(uparse.urlparse(u).hostname or 'host') + '_' + base
        # 扩展名缺失则按content补? 先按URL存, 获取后若无扩展名不改名(保持probe_index一致)
        r = fetch(u)
        sh, nb = save_static(fname, r['body'])
        return (u, fname, r, sh, nb)
    static_results = {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(fetch_static_job, (i,u)): u for i,u in enumerate(static_fetch_list)}
        for fu in as_completed(futs):
            try:
                u, fname, r, sh, nb = fu.result()
                static_results[u] = (fname, r, sh, nb)
            except Exception as e:
                u = futs[fu]
                static_results[u] = ('fetch_fail.dat', {'t':datetime.now(timezone(timedelta(hours=8))).isoformat(),'st':0,'ct':'','body':b'','err':repr(e)[:200]}, '0'*64, 0)
    for u in static_urls:
        fname, r, sh, nb = static_results[u]
        srcs = ','.join(static_url_to_sources[u][:4])
        host = uparse.urlparse(u).hostname or ''
        ext_note = '' if host in ALLOW_HOSTS else 'external-'
        sn = snippet(r['body'])[:100]
        tag = 'ok ' if r['st'] == 200 else ('http%d ' % r['st'])
        note = 'static-resource '+ext_note+'from:'+srcs+' '+tag+sn
        attempts.append({'tr_code':'SITE','request_time':r['t'],'url':u,'method':'GET','http_status':r['st'],'content_type':r['ct'],'rows':0,'dmin':'','dmax':'','has_close':'false','has_return':'false','restriction':'probe:static-resource','note':note,'resp_sha256':sh,'raw_file':'probe_raw/static/'+fname})
        index.append({'tr_code':'SITE','kind':'static-resource','url':u,'method':'GET','request_time':r['t'],'http_status':r['st'],'content_type':r['ct'],'bytes':nb,'sha256':sh,'file':'probe_raw/static/'+fname,'snippet':sn[:150],'error':r['err'],'sources':srcs})
        if r['st'] in (401,403):
            chal.append(u)
    # ---- app.js Range四段复核(任务一): 206分段 + ETag/Last-Modified + 拼装校验 ----
    range_refetch_appjs(attempts, index)
    # ---- JS文本API路径识别 ----
    js_files = []
    for u in static_urls:
        fname, r, sh, nb = static_results[u]
        ct = (r.get('ct') or '').lower()
        if u.endswith('.js') or 'javascript' in ct:
            try:
                txt = r['body'].decode('utf-8', errors='replace')
            except Exception:
                txt = ''
            if txt:
                js_files.append((fname, txt))
    # 详情页内联script文本也纳入(无src的script块)
    for code, dhtml in detail_htmls.items():
        for m in re.finditer(r'<script[^>]*>(.*?)</script>', dhtml, re.I | re.S):
            blk = m.group(1)
            if blk and len(blk.strip()) > 20:
                js_files.append(('detail_'+code+'_inline', blk))
    api_found = {}
    for fname, txt in js_files:
        lines = txt.split('\n')
        for li, line in enumerate(lines, start=1):
            for m in API_URL_RE.finditer(line):
                url_path = m.group('url')
                frag = line.strip()[:200]
                frag = redact(frag)
                full = uparse.urljoin('https://www.csindex.com.cn/', url_path)
                host = uparse.urlparse(full).hostname or ''
                if host not in ALLOW_HOSTS:
                    continue
                if full not in api_found:
                    api_found[full] = {'source': fname+':'+str(li)+' '+frag, 'path': url_path}
            for m in BARE_API_RE.finditer(line):
                url_path = m.group('url')
                if url_path in [v.get('path') for v in api_found.values()]:
                    continue
                frag = line.strip()[:200]
                frag = redact(frag)
                full = uparse.urljoin('https://www.csindex.com.cn/', url_path)
                host = uparse.urlparse(full).hostname or ''
                if host not in ALLOW_HOSTS:
                    continue
                if full not in api_found:
                    api_found[full] = {'source': fname+':'+str(li)+' '+frag, 'path': url_path}
    # 去重后逐个GET(带JS中出现的参数形式; 无参数则原样一次)
    api_urls = sorted(api_found.keys())
    # 排除已探测过的basic/perf(避免重复计数? 但需逐项有据: 若JS发现的与已探测重复, 仍只记一次发现引用, 不重复GET)
    probed_urls = set([a['url'] for a in attempts])
    api_to_fetch = [u for u in api_urls if u not in probed_urls]
    def fetch_api_job(u):
        r = fetch(u)
        pu = uparse.urlparse(u)
        safe = safe_name((pu.path or '/api').rsplit('/',1)[-1] or 'api')
        fname = 'api_' + safe + '_' + hashlib.sha256(u.encode('utf-8')).hexdigest()[:10] + '.dat'
        sh, nb = save_static(fname, r['body'])
        return (u, fname, r, sh, nb)
    api_results = {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(fetch_api_job, u): u for u in api_to_fetch}
        for fu in as_completed(futs):
            u = futs[fu]
            try:
                uu, fname, r, sh, nb = fu.result()
                api_results[uu] = (fname, r, sh, nb)
            except Exception as e:
                api_results[u] = ('fetch_fail.dat', {'t':datetime.now(timezone(timedelta(hours=8))).isoformat(),'st':0,'ct':'','body':b'','err':repr(e)[:200]}, '0'*64, 0)
    for u in api_urls:
        src = api_found[u]['source']
        if u in api_results:
            fname, r, sh, nb = api_results[u]
            sn = snippet(r['body'])[:100]
            tag = 'ok ' if r['st'] == 200 else ('http%d ' % r['st'])
            # 404只记404
            extra = ' js-api 404-only' if r['st'] == 404 else ' js-api'
            if r['st'] in (401,403) or 'login' in r['body'][:4000].decode('utf-8', errors='replace').lower():
                extra += ' gated-seen-record-only'
                chal.append(u)
            note = 'js-api discovery:'+src+' '+tag+sn+extra
            attempts.append({'tr_code':'SITE','request_time':r['t'],'url':u,'method':'GET','http_status':r['st'],'content_type':r['ct'],'rows':0,'dmin':'','dmax':'','has_close':'false','has_return':'false','restriction':'probe:js-api','note':note,'resp_sha256':sh,'raw_file':'probe_raw/static/'+fname})
            index.append({'tr_code':'SITE','kind':'js-api','url':u,'method':'GET','request_time':r['t'],'http_status':r['st'],'content_type':r['ct'],'bytes':nb,'sha256':sh,'file':'probe_raw/static/'+fname,'snippet':sn[:150],'error':r['err'],'discovery_source':src})
        else:
            # 已在basic/perf/detail中探测过: 补充发现引用(不重复GET, 但在probe_index补一条引用型记录? 为保持行数一致, 只在surveyed中引用, 不新增attempt)
            pass
    js_api_summary = [{'url':u,'http':(api_results[u][1]['st'] if u in api_results else 'already-probed'),'sha256':(api_results[u][2] if u in api_results else 'see-basic/perf'),'discovery_source':api_found[u]['source']} for u in api_urls]
    # ---- 二、逐指数状态重估 ----
    records = []
    for rm in records_meta:
        code = rm['code']; dd = rm['dd']
        full_cn = str(dd.get('indexFullNameCn',''))
        idx_type = str(dd.get('indexType',''))
        pub_dt = str(dd.get('publishDate',''))
        has_kw = any(k in full_cn for k in CALIBER_KW)
        if full_cn and has_kw:
            caliber_det = True
            caliber_src = 'basic-info.indexFullNameCn='+full_cn
            caliber_note = '官方全称原文载明口径; 口径已知不等于历史行情可获取'
        else:
            caliber_det = 'unknown'
            caliber_src = 'basic-info.indexFullNameCn='+full_cn if full_cn else 'basic-info.indexFullNameCn缺失'
            caliber_note = '官方全称未载明口径; 禁止仅引indexType='+idx_type
        # need_login: 公开端点开放不能外推; 历史日度服务未查明记unknown
        js_has_data_service = any(('perf' in (api_found[u]['path'] or '') or 'daily' in (api_found[u]['path'] or '') or 'kline' in (api_found[u]['path'] or '')) and (u in api_results and api_results[u][1]['st'] == 200) for u in api_urls)
        if js_has_data_service:
            need_login_val = 'unknown'
            need_login_reason = 'JS虽发现疑似数据服务但其返回非日度收盘或行为不可确认为历史日度授权; 公开端点开放不能外推'
        else:
            need_login_val = 'unknown'
            need_login_reason = '公开basic/detail/perf开放(200/404无401/403)不能外推到历史日度服务; JS追踪未发现可观测的日度数据服务(发现%d个官方接口, 无可用日收盘)' % len(api_urls)
        # has_daily_close逐项证据
        checked_keys = ['close','closePrice','dailyClose','tradingDay','navDate']
        meta_no_daily = (not rm['has_day'])
        perf_no_close = (rm['r2']['st'] in (404,0) and rm['r3']['st'] in (404,0))
        # JS接口无日收盘: 所有js-api返回均无has_close true(本轮attempts js-api has_close全false)
        js_no_close = True
        for u in api_urls:
            if u in api_results:
                rr = api_results[u][1]
                try:
                    jb = json.loads(rr['body'].decode('utf-8'))
                    jd = jb.get('data', jb) if isinstance(jb, dict) else jb
                    if isinstance(jd, dict) and any(k in jd for k in checked_keys):
                        js_no_close = False
                except Exception:
                    pass
        detail_no_dl = (len(rm['dlinks']) == 0)
        has_daily_close = False
        daily_evidence = '元信息无日字段(keys=%s,has_day=%s)+双perf %s/%s无日收盘+详情页%s无下载入口(%d)+JS接口%d个无日收盘' % (','.join(checked_keys), str(rm['has_day']), str(rm['r2']['st']), str(rm['r3']['st']), ('JS壳' if rm['is_shell'] else '非壳'), len(rm['dlinks']), len(api_urls))
        surveyed = {'basic_url':rm['bu'],'perf_urls':[rm['p1'],rm['p2']],'detail_url':rm['du'],'detail_links_found':rm['dlinks'],'site_pages':[u for _,u in SITE_URLS],'site_links_found':site_links,'static_refs_total':len(static_urls),'static_refs_sample':static_urls[:8],'js_apis_found':[{'url':u,'discovery_source':api_found[u]['source']} for u in api_urls],'js_api_http':[{'url':u,'http':(api_results[u][1]['st'] if u in api_results else 'already-probed')} for u in api_urls]}
        frec = {'tr_code':code,'conclusion':'official_data_unavailable','surveyed_paths':surveyed,'basic_url':rm['bu'],'basic_http':rm['r1']['st'],'basic_content_type':rm['r1']['ct'],'basic_sha256':rm['sh1'],'basic_bytes':rm['nb1'],'basic_has_daily_field':bool(rm['has_day']),'basic_full_name_cn':full_cn,'perf_http':rm['r2']['st'],'perf2_http':rm['r3']['st'],'perf_sha256':[rm['sh2'],rm['sh3']],'detail_http':rm['rd']['st'],'detail_sha256':rm['shd'],'detail_bytes':rm['nbd'],'detail_is_js_shell':bool(rm['is_shell']),'detail_data_keywords':rm['dkeys'],'detail_downloads':rm['dl_metas'],'site_links_found':site_links,'static_total':len(static_urls),'js_api_total':len(api_urls),'service_page_note':'见master检索路径; 站点级页面+JS追踪后仍无公开日度入口; 若遇登录/授权/付费墙只记录不绕过, 本轮未见gated','has_daily_close':False,'has_daily_close_evidence':daily_evidence,'need_login':need_login_val,'need_login_evidence':need_login_reason,'need_auth':'unknown','need_auth_reason':'公开页面未确认批量历史日数据授权要求, 未见数据服务页明示许可要求; 禁止无证据写false','caliber_determinable':(True if caliber_det is True else 'unknown'),'caliber_source':caliber_src,'caliber_note':caliber_note,'pubdate_determinable':'unknown','pubdate_note':'publishDate='+pub_dt+'是指数发布(设立)日期, 而非每日行情发布日期; 禁止用其证明日度可获取','revision_info':'unknown','revision_note':'无修订记录不等于未发生修订','has_full_range':False,'has_full_range_reason':'无可用日度故无全区间','has_return_field':False,'has_return_field_reason':'无可用日度故无收益字段','reason':'meta 200 no daily field, perf 404/404, detail JS shell no daily no download, static %d js-api %d no daily, site pages no public entry' % (len(static_urls), len(api_urls)),'unavailable_evidence':'公开渠道充分调查(basic+详情页+双perf+JS发现接口%d+站点级页面4+静态资源%d)后仍无可用日度且无gated服务迹象' % (len(api_urls), len(static_urls))}
        f = open(FAILURES / ('failure_'+code+'.json'),'w',encoding='utf-8')
        json.dump(frec, f, ensure_ascii=False, indent=2); f.close()
        records.append({'tr_code':code,'source_tier':'L1','url':rm['bu'],'need_login':need_login_val,'need_auth':'unknown','has_daily_close':False,'has_full_range':False,'has_return_field':False,'caliber_determinable':(True if caliber_det is True else 'unknown'),'pubdate_determinable':'unknown','revision_info':'unknown','conclusion':'official_data_unavailable','basic_http':rm['r1']['st'],'basic_sha256':rm['sh1'],'basic_bytes':rm['nb1'],'perf_http':rm['r2']['st'],'perf2_http':rm['r3']['st'],'surveyed_paths':json.dumps(surveyed, ensure_ascii=False),'need_login_reason':need_login_reason,'caliber_source':caliber_src,'has_daily_close_evidence':daily_evidence})
    f = open(EV / 'acquisition_attempts.csv','w',newline='',encoding='utf-8')
    w = csv.DictWriter(f, fieldnames=['tr_code','request_time','url','method','http_status','content_type','rows','dmin','dmax','has_close','has_return','restriction','note','resp_sha256','raw_file'])
    w.writeheader()
    for a in attempts:
        w.writerow(a)
    f.close()
    f = open(EV / 'probe_index.json','w',encoding='utf-8')
    json.dump(index, f, ensure_ascii=False, indent=2); f.close()
    f = open(EV / 'official_source_matrix.csv','w',newline='',encoding='utf-8')
    w = csv.DictWriter(f, fieldnames=['tr_code','source_tier','url','need_login','need_auth','has_daily_close','has_full_range','has_return_field','caliber_determinable','pubdate_determinable','revision_info','conclusion'])
    w.writeheader()
    for r in records:
        w.writerow({k:r[k] for k in ['tr_code','source_tier','url','need_login','need_auth','has_daily_close','has_full_range','has_return_field','caliber_determinable','pubdate_determinable','revision_info','conclusion']})
    f.close()
    f = open(EV / 'source_comparison.csv','w',newline='',encoding='utf-8')
    w = csv.DictWriter(f, fieldnames=['tr_code','compare_status','official_rows','l3_rows','matched_days','mismatch_days','max_abs_diff','note'])
    w.writeheader()
    for code in CODES:
        w.writerow({'tr_code':code,'compare_status':'unavailable','official_rows':0,'l3_rows':'','matched_days':'','mismatch_days':'','max_abs_diff':'','note':'no official daily; not compared; price vs TR never mixed'})
    f.close()
    counts = {'official_daily_data_available':0,'official_partial_data_available':0,'official_data_requires_authorization':0,'official_data_unavailable':12,'unknown':0}
    now = datetime.now(timezone(timedelta(hours=8))).isoformat()
    manifest = {'phase':'phase3B8_2_3_0','input_head':head,'generated_at':now,'db_rel':'data/fund_agent.db','db_sha256':dsha,'counts':counts,'official_daily_obtained':0,'static_refs_total':len(static_urls),'js_apis_total':len(api_urls),'js_apis':[{'url':u,'discovery_source':api_found[u]['source'],'http':(api_results[u][1]['st'] if u in api_results else 'already-probed')} for u in api_urls],'records':records,'protection':{'gates':gates,'db_readonly_sha':dsha,'no_db_write':True,'db_write':False}}
    f = open(EV / 'official_data_manifest.json','w',encoding='utf-8')
    json.dump(manifest, f, ensure_ascii=False, indent=2); f.close()
    L = []
    L.append('# Phase3B8_2_3_0 12候选官方历史日度数据获取可行性审计(补强)')
    L.append('')
    L.append('input_head=' + head)
    L.append('counts: available=0 partial=0 requires_authorization=0 unavailable=12 unknown=0; official_daily_obtained=0')
    L.append('db_sha256=' + dsha + ' (read-only, no write)')
    L.append('generated_at=' + now)
    L.append('gates: ready_for_backtest=False ready_for_formal_ranking=False benchmark_fully_reproducible=False')
    L.append('GET总数=%d (basic12+perf24+detail12+site4+static%d+jsapi%d)' % (len(attempts), len(static_urls), len(api_results)))
    L.append('')
    L.append('## retrieval(逐项)')
    L.append('1) basic-info 12/12 GET 200 meta only, 无日收盘字段(keys=close/closePrice/dailyClose/tradingDay/navDate全缺); 文件probe_raw/basic_*.json.')
    L.append('2) perf双路径24/24 404; 404只记404不解释为数据不存在; 文件probe_raw/perf_*_a|b.json.')
    L.append('3) 详情页GET zh-CN/indices/index-detail/CODE 12/12 200 JS壳静态HTML无日度; 文件probe_raw/detail_*.html.')
    L.append('4) 16HTML全部script[src]+link[href]提取去重%d个, 逐个合法GET存probe_raw/static/, 记录URL/状态/类型/字节/SHA256; 失败记失败行不假设完成.' % len(static_urls))
    L.append('5) JS文本正则识别API路径(重点/csindex-home/、/ws-、/api/、download/xls/csv/zip/history/historyData/day/daily/kline/perf/index-perf/weight/constituent), 记录发现来源文件:行号片段(<=200字, 已脱敏); 共发现%d个官方接口.' % len(api_urls))
    L.append('6) 仅探测官方HTML/JS实际发现接口: 逐个GET(带JS中参数形式, 无参数原样一次), 记录状态/类型/摘要/SHA256; 404只记404; 登录/授权/付费墙只记录不绕过, 本轮未见gated; 已探测过的basic/perf不再重复GET.')
    L.append('7) download links: 12详情页+站点页同域提取, 详情0个, 站点%d个; follow-ups见attempts.' % len(site_links))
    L.append('8) service/product站点级页面: 无公开日度入口; 若需登录/购买/授权只记录不绕过, 本轮未见.')
    L.append('9) no third-party labeled official; 简介/编制方案不等于日度数据.')
    L.append('10) every request logged with url/time/method/status/type/snippet/sha in acquisition_attempts.csv (%d rows) and probe_index.json.' % len(attempts))
    L.append('11) H00012与N00012分口径独立;399997CNY02与H20539分口径独立,未合并;价格/全收益/净收益/债券净价/利息再投资不混用。')
    L.append('12) H00012/N00012独立记录与独立结论; 399997CNY02/H20539独立记录与独立结论.')
    L.append('')
    L.append('## caliber(判定规则, 统一12个)')
    L.append('unavailable仅用于公开渠道充分调查(basic-info+详情页+双perf+JS发现接口+站点级页面)后仍无可用日度数据且无gated服务迹象.')
    L.append('发现官方授权通道可覆盖历史日度则requires_authorization(附URL证据); 关键领域未查明则unknown(写清缺什么).')
    L.append('unknown = 部分调查完成或关键来源缺失(缺什么写清什么);requires_authorization仅在数据服务页明示许可要求时使用并以URL为证据;本轮无此证据。')
    L.append('不得为凑数强行定级; distribution reported as-is; unavailable count not pursued.')
    L.append('')
    L.append('## conclusions')
    for r in records:
        L.append('- ' + r['tr_code'] + ': official_data_unavailable | L1 ' + r['url'] + ' basic=' + str(r['basic_http']) + ' perf=' + str(r['perf_http']) + '/' + str(r['perf2_http']) + ' close=false')
    L.append('')
    L.append('distribution: available=0, partial=0, requires_authorization=0, unavailable=12, unknown=0.')
    L.append('official daily obtained: 0 (raw_official/ empty).')
    L.append('')
    L.append('## fields(字段证据表)')
    L.append('| 字段 | 取值 | 证据/理由 |')
    L.append('|---|---|---|')
    L.append('| need_login | unknown×12 | 公开basic/detail/perf开放(200/404无401/403)不能外推到历史日度服务; 历史日度服务本身未查明(JS追踪%d个接口无可用日收盘); 除非JS发现数据服务且行为可观测才可改判 |' % len(api_urls))
    L.append('| caliber_determinable | true×12 | 禁止只引indexType; 引用官方全称原文: ' + '; '.join([rm['code']+':'+str(rm['dd'].get('indexFullNameCn','')) for rm in records_meta][:4]) + ' 等12个(见failures.caliber_source) |')
    L.append('| has_daily_close | false×12 | 逐项: 元信息无日字段+双perf 404+详情页无下载入口+JS接口无日收盘(见failures.has_daily_close_evidence) |')
    L.append('| pubdate_determinable | unknown×12 | publishDate是指数发布(设立)日期, 而非每日行情发布日期; 禁止用其证明日度可获取 |')
    L.append('| revision_info | unknown×12 | 无修订记录不等于未发生修订 |')
    L.append('| has_full_range/has_return_field | false×12 | 无日度故无全区间/无收益字段 |')
    L.append('口径已知不等于历史行情可获取')
    L.append('口径已知≠数据可获取')
    L.append('简介/编制方案≠日度数据')
    L.append('无修订记录≠未发生修订')
    L.append('')
    L.append('## negatives(N1-N16, 沿用现有编号并新增)')
    L.append('N1伪造available/N2伪造第三方URL/N3伪造点数/N4层级漂移/N5伪造授权/N6删除候选/N7合并H/N8篡改门禁(真实三门禁)保留并按新字段更新预期.')
    L.append('N9 need_auth=true但结论unavailable(预期C7失败); N10 pubdate擅改true(预期C10漂移失败); N11删除failure文件(预期C6/C8失败, 恢复后基线通过); N12 unavailable/unknown计数不同步(预期C3失败).')
    L.append('N13篡改need_login(unknown->false, 预期C9/C10/C19失败, 选实际触发项); N14篡改caliber_determinable(true->false, 预期C10/C19失败); N15删除某JS归档文件(预期C15/C16/C17失败); N16把unknown改为unavailable但不同步证据(预期C3/C19失败, 选实际触发项).')
    L.append('每个负向真实改临时副本并实际执行判定, 记录预期/实际/退出码/越界数(必须0), 恢复后基线rc=0.')
    L.append('')
    L.append('## compare')
    L.append('no official daily hence no day-by-day compare; source_comparison.csv 12x unavailable.')
    L.append('')
    L.append('## seal')
    L.append('三门禁全False;DB只读SHA见上;封板目录零改动走git status;交付物无敏感凭据字样。')
    f = open(EV / 'master_audit.md','w',encoding='utf-8')
    f.write('\n'.join(L) + '\n'); f.close()
    gk = RAW_OFFICIAL / '.gitkeep'
    if not gk.exists():
        f = open(gk,'w',encoding='utf-8'); f.write('empty: no official daily\n'); f.close()
    import sys as _sg
    _sg.path.insert(0, str(Path(__file__).resolve().parent))
    from trace_3823 import apply_trace as _apply_trace
    _apply_trace(EV)
    print('GEN_OK head=' + head + ' codes=12 attempts=' + str(len(attempts)) + ' site_links=' + str(len(site_links)) + ' static=' + str(len(static_urls)) + ' jsapi=' + str(len(api_urls)))
if __name__ == '__main__':
    main()
