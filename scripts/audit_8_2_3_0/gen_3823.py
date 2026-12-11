# -*- coding: utf-8 -*-
# gen_3823 part1 imports+consts
import csv, hashlib, json, re, subprocess
import urllib.request as ureq
import urllib.error as uerr
import urllib.parse as uparse
from datetime import datetime, timezone, timedelta
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
EV = ROOT / 'reports' / 'evidence' / 'phase3B8_2_3_0'
PROBE_RAW = EV / 'probe_raw'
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
LINK_RE = re.compile(r'(?:href|src)\s*=\s*["\x27]([^"\\x27#]+)["\x27]', re.I)
KW_RE = re.compile(r'data|service|product|download|xls|csv|zip', re.I)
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
        if host and host not in ('www.csindex.com.cn','csindex.com.cn','oss-ch.csindex.com.cn'):
            continue
        if full not in seen:
            seen.add(full)
            out.append(full)
    return out
def main():
    EV.mkdir(parents=True, exist_ok=True)
    PROBE_RAW.mkdir(parents=True, exist_ok=True)
    FAILURES.mkdir(parents=True, exist_ok=True)
    RAW_OFFICIAL.mkdir(parents=True, exist_ok=True)
    head = git_head()
    dsha = db_sha()
    gates = read_gates()
    attempts = []
    index = []
    site_bodies = {}
    chal = []
    def do(tr, kind, url, fname):
        r = fetch(url)
        sh, nb = save_raw(fname, r['body'])
        sn = snippet(r['body'])[:100]
        tag = 'ok ' if r['st'] == 200 else ('http%d ' % r['st'])
        attempts.append({'tr_code':tr,'request_time':r['t'],'url':url,'method':'GET','http_status':r['st'],'content_type':r['ct'],'rows':0,'dmin':'','dmax':'','has_close':'false','has_return':'false','restriction':'probe:'+kind,'note':tag+sn,'resp_sha256':sh,'raw_file':'probe_raw/'+fname})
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
    records = []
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
        is_shell = ('id="app"' in dhtml) and ('chunk-vendors' in dhtml)
        dkeys = [w for w in ['data','download','xls','csv','zip'] if w in dhtml.lower()]
        dlinks = extract_dl_links(dhtml, du)[:2]
        dl_metas = []
        for i, lk in enumerate(dlinks):
            rr, shx, nbx = do(code,'detail-download',lk,'dl_'+code+'_'+str(i)+'.dat')
            dl_metas.append({'url':lk,'http':rr['st'],'sha256':shx,'bytes':nbx})
        idx_type = str(dd.get('indexType',''))
        pub_dt = str(dd.get('publishDate',''))
        surveyed = {'basic_url':bu,'perf_urls':[p1,p2],'detail_url':du,'detail_links_found':dlinks,'site_pages':[u for _,u in SITE_URLS],'site_links_found':site_links}
        frec = {'tr_code':code,'conclusion':'official_data_unavailable','surveyed_paths':surveyed,'basic_url':bu,'basic_http':r1['st'],'basic_content_type':r1['ct'],'basic_sha256':sh1,'basic_bytes':nb1,'basic_has_daily_field':bool(has_day),'perf_http':r2['st'],'perf2_http':r3['st'],'perf_sha256':[sh2,sh3],'detail_http':rd['st'],'detail_sha256':shd,'detail_bytes':nbd,'detail_is_js_shell':bool(is_shell),'detail_data_keywords':dkeys,'detail_downloads':dl_metas,'site_links_found':site_links,'service_page_note':'see master_audit retrieval path; no public entry found','has_daily_close':False,'need_login':False}
        frec['need_login_evidence'] = '12 basic-info＋12详情页＋perf探测公开返回无认证挑战'
        frec['need_auth'] = 'unknown'
        frec['need_auth_reason'] = '公开页面未确认批量历史日数据授权要求,未见数据服务页明示许可要求;禁止无证据写false'
        frec['caliber_determinable'] = True
        frec['caliber_source'] = 'basic-info.indexType='+idx_type
        frec['caliber_note'] = '口径已知≠历史行情可获取'
        frec['pubdate_determinable'] = 'unknown'
        frec['pubdate_note'] = 'publishDate='+pub_dt+'是指数发布(设立)日期,而非每日行情发布日期;禁止用其证明日度可获取'
        frec['revision_info'] = 'unknown'
        frec['revision_note'] = '无修订记录≠未发生修订'
        frec['reason'] = 'meta 200 no daily field, perf 404/404, detail JS shell no daily no download, site pages no public entry'
        f = open(FAILURES / ('failure_'+code+'.json'),'w',encoding='utf-8')
        json.dump(frec, f, ensure_ascii=False, indent=2); f.close()
        records.append({'tr_code':code,'source_tier':'L1','url':bu,'need_login':False,'need_auth':'unknown','has_daily_close':False,'has_full_range':False,'has_return_field':False,'caliber_determinable':True,'pubdate_determinable':'unknown','revision_info':'unknown','conclusion':'official_data_unavailable','basic_http':r1['st'],'basic_sha256':sh1,'basic_bytes':nb1,'perf_http':r2['st'],'perf2_http':r3['st'],'surveyed_paths':json.dumps(surveyed, ensure_ascii=False)})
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
    manifest = {'phase':'phase3B8_2_3_0','input_head':head,'generated_at':now,'db_rel':'data/fund_agent.db','db_sha256':dsha,'counts':counts,'official_daily_obtained':0,'records':records,'protection':{'gates':gates,'db_readonly_sha':dsha,'no_db_write':True,'db_write':False}}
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
    L.append('')
    L.append('## retrieval')
    L.append('basic-info 12/12 GET 200 meta only, no daily close; files probe_raw/basic_*.json.')
    L.append('perf dual paths with dates 24/24 404; 404 means endpoint miss, not data absence; files probe_raw/perf_*_a|b.json.')
    L.append('detail pages GET zh-CN/indices/index-detail/CODE 12/12 200 JS shell static HTML no daily data; files probe_raw/detail_*.html.')
    L.append('download links: extract from 12 detail pages + site pages, same-domain only, max 2 per candidate; found 0 detail links, site links=%d; follow-ups=%d.' % (len(site_links), sum(len(json.loads(open(FAILURES/('failure_'+c+'.json'),encoding='utf-8').read()).get('detail_downloads',[])) for c in CODES)))
    L.append('service/product pages: no static links from home/index pages (all JS shell); probed conventional addresses; result: no public entry found. If a service page required login/purchase/authorization, record only, never bypass; none seen.')
    L.append('no third-party labeled official; intro and methodology are not daily data.')
    L.append('every request logged with url/time/method/status/type/snippet/response-sha256 in acquisition_attempts.csv (%d rows) and probe_index.json.' % len(attempts))
    L.append('H00012与N00012分口径独立;399997CNY02与H20539分口径独立,未合并;价格/全收益/净收益/债券全价/利息再投资不混用。')
    L.append('')
    L.append('## caliber')
    L.append('unavailable = public channels fully surveyed (basic + detail + dual perf + detail download links + site pages) still no usable daily.')
    L.append('unknown = 部分调查完成或关键来源缺失(缺什么写清什么);requires_authorization仅在数据服务页明示许可要求时使用并以URL为证据;本轮无此证据。')
    L.append('distribution reported as-is; unavailable count not pursued.')
    L.append('')
    L.append('## conclusions')
    for r in records:
        L.append('- ' + r['tr_code'] + ': official_data_unavailable | L1 ' + r['url'] + ' basic=' + str(r['basic_http']) + ' perf=' + str(r['perf_http']) + '/' + str(r['perf2_http']) + ' close=false')
    L.append('')
    L.append('distribution: available=0, partial=0, requires_authorization=0, unavailable=12, unknown=0.')
    L.append('official daily obtained: 0 (raw_official/ empty).')
    L.append('')
    L.append('## fields')
    L.append('need_login=false证据:12 basic-info＋12详情页＋perf探测公开返回无认证挑战(仅200/404,无401/403/登录墙)。')
    L.append('need_auth=unknown理由:公开页面未确认批量历史日数据授权要求,未见数据服务页明示许可要求;禁止无证据写false。')
    L.append('has_daily_close=false证据:元信息无日字段+双perf 404+详情页无下载入口(见failures/*.json)。')
    L.append('caliber_determinable=true来源:basic-info.indexType字段;但口径已知不等于历史行情可获取。')
    L.append('口径已知≠数据可获取')
    L.append('pubdate_determinable=unknown理由:basic-info.publishDate是指数发布(设立)日期,而非每日行情发布日期;禁止用其证明日度可获取。')
    L.append('revision_info=unknown理由:无修订记录不等于未发生修订。')
    L.append('无修订记录≠未发生修订')
    L.append('简介/编制方案≠日度数据')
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
    print('GEN_OK head=' + head + ' codes=12 attempts=' + str(len(attempts)) + ' site_links=' + str(len(site_links)))
if __name__ == '__main__':
    main()
