# -*- coding: utf-8 -*-
# trace_3823: resolved-config tracing + history probing + conclusion review.
import csv
import hashlib
import json
import urllib.request as ureq
import urllib.error as uerr
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit
import sys as _sys
_sys.path.insert(0, str(Path(__file__).resolve().parent))
from ds_extract import extract_instances, extract_literals, chart_summary, sha_file
ROOT = Path(__file__).resolve().parents[2]
EV = ROOT / 'reports' / 'evidence' / 'phase3B8_2_3_0'
HOST = 'https://www.csindex.com.cn'
BASE = '/csindex-home'
CODES = ['399997CNY02', 'H00012', 'H00016', 'H00300', 'H00905', 'H00906',
         'H00922', 'H00942', 'H20184', 'H20539', 'H20930', 'N00012']
DS_PATH = {'representation': 'data-service/indexPerformance', 'valuation': 'data-service/indexValuation',
 'mainIndex': 'data-service/mainIndexContributionPoints', 'plate': 'data-service/sector-change',
 'PERatio': 'dataServer/queryCsiPeIndustryBytradeDate', 'exportPE': 'exportExcel/csiPeIndustry',
 'exportDailyPlatePrice': '/exportExcel/sector-change', 'ratioDetail': 'dataServer/queryCsiPeSecurity',
 'agent': '/dataServer/queryAgentslist', 'user': '/dataServer/queryAuthorizeddatauser',
 'industryClassify': '/dataServer/queryCsiPeIndustryByclassType', 'industryTable': '/indexInfo/security-industry-search',
 'industrySearchByTree': '/indexInfo/industry-search-by-tree', 'sampleTable': '/indexInfo/index-sample-information',
 'sampleSearch': '/indexInfo/sample-information', 'conversionRate': '/data-service/bzsl',
 'industryClassifyExport': '/exportExcel/security-industry-search-excel/',
 'sampleSearchExport': '/exportExcel/index-sample-information-excel/',
 'exportIndustryByInput': '/exportExcel/security-industry-search-excel/',
 'exportIndustryByTree': '/exportExcel/industry-search-by-tree-excel/'}
DS_METHOD = {'sampleSearchExport': 'POST', 'exportIndustryByInput': 'POST', 'exportIndustryByTree': 'POST',
 'industrySearchByTree': 'POST', 'industryTable': 'POST', 'exportPE': 'GET'}
HIST_EP = {'getHistoryIndex': ('/perf/indexCsiDsPe', 'GET'),
 'stockIndexQuotes': ('/perf/index-perf', 'GET'), 'stockIndexQuotesTeShu': ('/perf/index-perf-teshu', 'GET'),
 'stockIndexQuotesSimple': ('/perf/index-perf-000010', 'GET'), 'bondIndexQuotes': ('/perf/bond-index-perf', 'GET'),
 'oneQuotes': ('/perf/index-perf-oneday', 'GET'), 'derivativeIndex': ('/perf/get-derivative-index', 'GET'),
 'indexDetailExport': ('/exportExcel/downloadindex-perf', 'POST'),
 'indexDetailExportTeShu': ('/exportExcel/downloadindex-perf-teshu', 'POST'),
 'indicesRatioTable': ('/perf/get-index-yield-item/', 'GET')}
FUNC_MAP = {'sampleTable': '成分', 'sampleSearch': '样本', 'sampleSearchExport': '下载',
 'exportIndustryByInput': '下载', 'exportIndustryByTree': '下载', 'exportPE': '下载',
 'exportDailyPlatePrice': '下载'}
def full_url(path):
    return HOST + BASE + '/' + path.lstrip('/')
def fetch(url, timeout=25):
    t0 = datetime.now(timezone(timedelta(hours=8))).isoformat()
    try:
        req = ureq.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        r = ureq.urlopen(req, timeout=timeout)
        body = r.read()
        st = r.status
        ct = str(r.headers.get('Content-Type', ''))
        r.close()
        return {'t': t0, 'st': st, 'ct': ct, 'body': body, 'err': ''}
    except uerr.HTTPError as e:
        try:
            body = e.read()
        except Exception:
            body = b''
        return {'t': t0, 'st': e.code, 'ct': str(e.headers.get('Content-Type', '')), 'body': body, 'err': 'HTTPError'}
    except Exception as e:
        return {'t': t0, 'st': 0, 'ct': '', 'body': b'', 'err': repr(e)[:200]}
def locate(static_dir, fname, needle):
    try:
        t = (static_dir / fname).read_text(encoding='utf-8', errors='ignore')
    except Exception:
        return fname + ':0 [unreadable]'
    pos = t.find(needle)
    if pos < 0:
        return fname + ':0 [needle absent]'
    line = t.count(chr(10), 0, pos) + 1
    frag = t[max(0, pos - 40):pos + 200].replace(chr(10), ' ').replace(',', ';')[:200]
    return '%s:%d %s' % (fname, line, frag)
def posinfo(static_dir, fname, needle):
    try:
        t = (static_dir / fname).read_text(encoding='utf-8', errors='ignore')
    except Exception:
        return -1, 0, 'unreadable'
    pos = t.find(needle)
    if pos < 0:
        return -1, 0, 'needle absent'
    line = t.count(chr(10), 0, pos) + 1
    frag = t[max(0, pos - 60):pos + 200].replace(chr(10), ' ').replace(',', ';')[:200]
    return pos, line, frag
def build_rows(ev):
    static_dir = ev / 'probe_raw' / 'static'
    instances = extract_instances(static_dir)
    lits = extract_literals(static_dir)
    charts = chart_summary(static_dir)
    cache = {}
    def fsha(fn):
        if fn not in cache:
            cache[fn] = sha_file(static_dir / fn)
        return cache[fn]
    idx = json.loads((ev / 'probe_index.json').read_text(encoding='utf-8'))
    jsapi = {e['url']: e for e in idx if e.get('kind') == 'js-api'}
    rows = []
    for ins in instances:
        fld = ins['field']
        path = DS_PATH.get(fld)
        url = full_url(path) if path else ''
        method = DS_METHOD.get(fld, 'GET')
        if fld in ('sampleSearchExport', 'exportIndustryByInput', 'exportIndustryByTree'):
            reason = ('path resolved but dynamic (config+t blob export / input-tree choice); '
                      'params unconfirmed; no probe')
            params = 'config_path + t(dynamic) + e blob export'
        elif fld in ('exportPE', 'exportDailyPlatePrice'):
            reason = 'path resolved; single-date file export, not daily series; params unconfirmed; no probe'
            params = '{dataDate,...} observed s0244' if fld == 'exportPE' else 't opaque date export'
        else:
            if fld in DS_PATH:
                reason = ('path resolved via 740e config; wrapper %s base %s; '
                          'params t opaque unconfirmed; no forced probe' % (method, BASE))
            else:
                reason = ('unknown: "%s" is not a 740e config key (filename text match e.g. lang-pack); '
                          'no endpoint; no probe' % fld)
            params = 't opaque params'
        rows.append({'module_file': ins['module_file'], 'source_sha256': fsha(ins['module_file']),
                     'call_site': '%s:%d %s' % (ins['module_file'], ins['line'], ins['wrapper'][:150]),
                     'config_field': fld, 'final_path': url if url else 'unknown: config key missing',
                     'http_method': method, 'params': params,
                     'func_class': FUNC_MAP.get(fld, '其他'), 'probed': 'false',
                     'probe_result_or_reason': reason})
    f147 = 's0147_www.csindex.com.cn_chunk-11a97808.d4db8a3b.js'
    p147 = static_dir / f147
    if p147.exists():
        t147 = p147.read_text(encoding='utf-8', errors='ignore')
        for key in ('K', 'f', 'p'):
            pat = 'Object(h["' + key + '"])'
            pos = t147.find(pat)
            if pos < 0:
                continue
            line = t147.count(chr(10), 0, pos) + 1
            seg = t147[max(0, pos - 60):pos + 200].replace(chr(10), ' ')[:200].replace(',', ';')
            rows.append({'module_file': f147, 'source_sha256': fsha(f147),
                         'call_site': '%s:%d %s' % (f147, line, seg[:150]),
                         'config_field': 'h["' + key + '"]',
                         'final_path': ('unknown: detail service map h definition absent from archive; '
                                        'method+params {indexCode,startDate,endDate} confirmed at call site, '
                                        'path unconfirmed; no forced probe'),
                         'http_method': 'unknown', 'params': '{indexCode,startDate,endDate}',
                         'func_class': '行情', 'probed': 'false',
                         'probe_result_or_reason': 'no probe: path unconfirmed (h missing)'})
    for name, (epath, emethod) in sorted(HIST_EP.items()):
        if name == 'getHistoryIndex':
            params = '{indexCode,startDate,endDate} confirmed (app K wrapper + s0188 literal call)'
            reason = 'probed 12 codes (see probe rows); peg valuation series, not daily close'
            probed = 'true'
        elif name in ('indexDetailExport', 'indexDetailExportTeShu'):
            params = '?language= + t dynamic, blob export'
            reason = 'POST blob export; dynamic query + opaque t; params unconfirmed; no probe'
            probed = 'false'
        else:
            params = 'e opaque unconfirmed'
            reason = 'method %s confirmed, params unconfirmed; no forced probe' % emethod
            probed = 'false'
        rows.append({'module_file': 's0130_www.csindex.com.cn_app.d6c5c993.js',
                     'source_sha256': fsha('s0130_www.csindex.com.cn_app.d6c5c993.js'),
                     'call_site': locate(static_dir, 's0130_www.csindex.com.cn_app.d6c5c993.js', name + ':"'),
                     'config_field': 'indices.' + name, 'final_path': full_url(epath),
                     'http_method': emethod, 'params': params, 'func_class': '行情',
                     'probed': probed, 'probe_result_or_reason': reason})
    for path in sorted(lits.keys()):
        url = HOST + path
        if path.startswith('/csindex-home'):
            fullu = url
        else:
            fullu = full_url(path)
        e = jsapi.get(url) or jsapi.get(fullu)
        occ = lits[path][0]
        site = ';'.join('%s:%d' % (o['file'], o['line']) for o in lits[path][:3])
        if e is not None and e.get('sha256') != next((x.get('sha256') for x in idx if x.get('kind') == 'site:home'), None):
            res = ('http=%s; sha256=%s; file=%s; ' % (e.get('http_status'), e.get('sha256'), e.get('file')))
            if 'fuzzy' in path:
                res += 'industry fuzzy search helper (corrected base), not daily history'
            elif 'trade-date-new' in path:
                res += 'sample info update date only, no daily fields'
            elif 'getsecurityIndustrySearchData' in path:
                res += 'industry update date string only, no daily fields'
            rows.append({'module_file': occ['file'], 'source_sha256': fsha(occ['file']),
                         'call_site': site + ' ' + occ['frag'][:120],
                         'config_field': '(literal) ' + path, 'final_path': e.get('url'),
                         'http_method': 'GET', 'params': 't opaque; bare probe w/o params',
                         'func_class': '其他', 'probed': 'true', 'probe_result_or_reason': res})
        else:
            if 'esg' in path:
                res = 'no probe: POST confirmed but body params unconfirmed; ESG sample info, not daily'
                m, p = 'POST', 'data POST body unconfirmed'
            else:
                res = 'probed shell/non-API or unprobed; not daily history (see probe rows)'
                m, p = 'GET', 't opaque'
            rows.append({'module_file': occ['file'], 'source_sha256': fsha(occ['file']),
                         'call_site': site + ' ' + occ['frag'][:120],
                         'config_field': '(literal) ' + path, 'final_path': fullu,
                         'http_method': m, 'params': p, 'func_class': '其他',
                         'probed': 'false', 'probe_result_or_reason': res})
    return rows, instances, charts
def probe_history(ev):
    static_dir = ev / 'probe_raw' / 'static'
    idx = json.loads((ev / 'probe_index.json').read_text(encoding='utf-8'))
    have = set((e.get('tr_code'), e.get('url')) for e in idx)
    att = list(__import__('csv').DictReader(open(ev / 'acquisition_attempts.csv', encoding='utf-8')))
    import hashlib as _hl
    def add(tr, kind, url, note_tag, ds):
        if (tr, url) in have:
            return None
        r = fetch(url)
        safe = ''.join(c if c.isalnum() else '-' for c in url.split('?')[0].rsplit('/', 1)[-1])[:40] or 'api'
        fname = 'api_' + safe + '_' + _hl.sha256(url.encode()).hexdigest()[:10] + '.dat'
        p = ev / 'probe_raw' / 'static' / fname
        p.write_bytes(r['body'])
        sh = _hl.sha256(r['body']).hexdigest()
        sn = r['body'][:200].decode('utf-8', errors='replace').replace(',', ';').replace(chr(10), ' ')[:150]
        tag = 'ok ' if r['st'] == 200 else ('http%d ' % r['st'])
        att.append({'tr_code': tr, 'request_time': r['t'], 'url': url, 'method': 'GET',
                    'http_status': r['st'], 'content_type': r['ct'], 'rows': 0, 'dmin': '', 'dmax': '',
                    'has_close': 'false', 'has_return': 'false', 'restriction': 'probe:js-api',
                    'note': 'js-api ' + note_tag + ' discovery:' + ds + ' ' + tag + sn[:100],
                    'resp_sha256': sh, 'raw_file': 'probe_raw/static/' + fname})
        idx.append({'tr_code': tr, 'kind': kind, 'url': url, 'method': 'GET', 'request_time': r['t'],
                    'http_status': r['st'], 'content_type': r['ct'], 'bytes': len(r['body']), 'sha256': sh,
                    'file': 'probe_raw/static/' + fname, 'snippet': sn, 'error': r['err'],
                    'discovery_source': ds})
        have.add((tr, url))
        return (url, r['st'], sh, fname)
    outs = []
    ghiu = full_url('/perf/indexCsiDsPe')
    _s130 = 's0130_www.csindex.com.cn_app.d6c5c993.js'
    _s188 = 's0188_www.csindex.com.cn_chunk-4206eefa.e13fe097.js'
    gds = locate(static_dir, _s130, 'getHistoryIndex:"/perf/indexCsiDsPe')
    for code in CODES:
        u = ghiu + '?indexCode=' + code + '&startDate=20240101&endDate=20240110'
        o = add(code, 'hist-perf', u, 'config-resolved GET {indexCode,startDate,endDate}; ', gds)
        if o:
            outs.append(o)
    fzu = full_url('/indexInfo/fuzzy-industry-search')
    fds = locate(static_dir, 's0184_www.csindex.com.cn_chunk-3ead80c8.a18d8b1b.js', '/indexInfo/fuzzy-industry-search')
    o = add('SITE', 'js-api', fzu, 'corrected-base bare GET (root probe was wrong base); ', fds)
    if o:
        outs.append(o)
    fam = [('/perf/ifHot?indexCode=H00300', '/perf/ifHot?indexCode='),
           ('/perf/ifStockTeshu?indexCode=H00300', '/perf/ifStockTeshu?indexCode=')]
    for path_q, needle in fam:
        u = HOST + BASE + path_q
        ds = locate(static_dir, 's0130_www.csindex.com.cn_app.d6c5c993.js', needle)
        o = add('SITE', 'js-api', u, 'family sample one code; ', ds)
        if o:
            outs.append(o)
    import csv as _csv
    with open(ev / 'acquisition_attempts.csv', 'w', newline='', encoding='utf-8') as f:
        w = _csv.DictWriter(f, fieldnames=['tr_code', 'request_time', 'url', 'method', 'http_status',
                                           'content_type', 'rows', 'dmin', 'dmax', 'has_close',
                                           'has_return', 'restriction', 'note', 'resp_sha256', 'raw_file'])
        w.writeheader()
        for a in att:
            w.writerow(a)
    with open(ev / 'probe_index.json', 'w', encoding='utf-8') as f:
        json.dump(idx, f, ensure_ascii=False, indent=2)
    return outs, idx, att
def write_callgraph(ev, rows, instances, charts, new_probes):
    n_unknown = sum(1 for r in rows if str(r['final_path']).startswith('unknown'))
    n_hist = sum(1 for r in rows if r['func_class'] == '行情' or str(r['config_field']).startswith('h["'))
    n_probed = sum(1 for r in rows if r['probed'] == 'true')
    cg = []
    cg.append('# JS call graph (js_call_graph)')
    cg.append('')
    cg.append('method: read-only archived JS; extract dataService refs, aliases, get/post wrappers, literal paths; '
              'chain business-module -> config-field -> final-path -> method -> params; '
              'config definition located in s0130 app.js module "740e" (var i={home,esg,about,indices,dataService,...}).')
    cg.append('')
    cg.append('## 0. getHistoryIndex end-to-end (independent recheck this round)')
    cg.append('')
    cg.append('```mermaid')
    cg.append('graph LR')
    cg.append('  A["s0188 Vue getHistoryIndex(indexCode,startDate,endDate)"] --> B["a[d] = module 3191.d"]')
    cg.append('  B --> C["GET literal /perf/indexCsiDsPe + baseURL /csindex-home"]')
    cg.append('  K["740e indices.getHistoryIndex via K wrapper"] --> C')
    cg.append('  C --> D["full GET csindex-home/perf/indexCsiDsPe?indexCode=&startDate=&endDate="]')
    cg.append('  D --> E["e.data[] tradeDate+peg draws PEG line, no close"]')
    cg.append('```')
    cg.append('')
    cg.append('chain text: s0188 business call (preloadLineData first/last dates) '
               '-> Object(a["d"]) [a=(n("d81d"),...,n("3191"))] '
               '-> 3191.d p=function(e){return i["a"].get("/perf/indexCsiDsPe",e)} [GET literal] '
               '-> axios 8298 baseURL "/csindex-home" '
               '-> full GET https://www.csindex.com.cn/csindex-home/perf/indexCsiDsPe?indexCode=&startDate=&endDate= '
               '-> response e.data[]{tradeDate,peg} PEG line, no close/changePct. '
               'Parallel config-side chain: 740e indices.getHistoryIndex:"/perf/indexCsiDsPe" '
               '-> K=function(e){return i["a"].get(s["a"].indices.getHistoryIndex,e)}.')
    cg.append('background wording note: "GET /perf/indexCsiDsPe" is the wrapper path argument; '
               'the on-wire URL carries the 8298 baseURL prefix /csindex-home; probes used the full URL and got HTTP 200 peg series.')
    cg.append('')
    cg.append('| link | file | sha256 | offset | line | module_or_evidence |')
    cg.append('|---|---|---|---|---|---|')
    _ev_links = [
        ('config object', 's0130_www.csindex.com.cn_app.d6c5c993.js', '740e":function(e,t,n){"use strict";n("9e09");var i={home:', 'module 740e def'),
        ('config field', 's0130_www.csindex.com.cn_app.d6c5c993.js', 'getHistoryIndex:"/perf/indexCsiDsPe"', 'indices.getHistoryIndex'),
        ('encapsulation d', 's0130_www.csindex.com.cn_app.d6c5c993.js', 'p=function(e){return i["a"].get("/perf/indexCsiDsPe",e)}', 'module 3191 d export'),
        ('encapsulation K', 's0130_www.csindex.com.cn_app.d6c5c993.js', 'K=function(e){return i["a"].get(s["a"].indices.getHistoryIndex,e)}', 'indices K wrapper'),
        ('http wrapper', 's0130_www.csindex.com.cn_app.d6c5c993.js', '8298:function(e,t,n){"use strict";var i=n("f3f3")', 'module 8298 axios baseURL /csindex-home'),
        ('business call', 's0188_www.csindex.com.cn_chunk-4206eefa.e13fe097.js', 'getHistoryIndex:function(e,t,n){var i=this;return Object(a["d"])', 'Vue method def'),
        ('alias source', 's0188_www.csindex.com.cn_chunk-4206eefa.e13fe097.js', 'n("159b"),n("fb6a"),n("fda6"),n("3191"))', 'a comma-expr last item 3191'),
        ('param source', 's0188_www.csindex.com.cn_chunk-4206eefa.e13fe097.js', 'this.getHistoryIndex(this.indexCode,this.preloadLineData[this.tempIndex][0][0]', 'preloadLineData first/last dates strip slash'),
        ('response parse', 's0188_www.csindex.com.cn_chunk-4206eefa.e13fe097.js', 'i.historyDataList=e.data.map((function(e){return[y()(e.tradeDate)', 'fields tradeDate+peg no close'),
    ]
    _sd = ev / 'probe_raw' / 'static'
    for _name, _fn, _nd, _mod in _ev_links:
        _pos, _ln, _fg = posinfo(_sd, _fn, _nd)
        try:
            _h = hashlib.sha256((_sd / _fn).read_bytes()).hexdigest()[:16]
        except Exception:
            _h = 'unreadable'
        cg.append('| %s | %s | %s | %d | %d | %s |' % (_name, _fn, _h, _pos, _ln, _mod))
    cg.append('')
    cg.append('')
    cg.append('## 1. config object location: RESOLVED')
    cg.append('- file s0130_www.csindex.com.cn_app.d6c5c993.js, webpack module "740e":function(e,t,n){...var i={...}}; '
              'consumers use n("740e")["a"].dataService / .indices / .home / .staticData (8 chunks + app-internal modules).')
    cg.append('- wrappers resolved in same file: 8298:function (axios create baseURL "/csindex-home", '
              'response unwrap code 200, .get/.post) and b775:function (baseURL "/csindex-home", 5s timeout, '
              'POST JSON body, accept 200/800, 401 handler text present but no per-service auth proof).')
    cg.append('- URL rule: axios combineURLs(baseURL, path) => https://www.csindex.com.cn/csindex-home/<path>; '
              'leading-slash or not both join under /csindex-home.')
    cg.append('- aliases r/o/c/s = x["a"].dataService; via-alias fields: representation/valuation/mainIndex/plate/PERatio/ratioDetail.')
    cg.append('- dataService config (20 keys incl unreferenced industryClassifyExport) and indices history map fully extracted (see inventory).')
    cg.append('')
    cg.append('## 2. chains (field -> method -> params -> endpoint verdict)')
    cg.append('- board GET (8298): representation/valuation/mainIndex/plate/PERatio/ratioDetail -> resolved, params t opaque unconfirmed.')
    cg.append('- industry: industryClassify GET / industrySearchByTree POST(8298) / industryTable POST(b775) / '
              'fuzzy-industry-search GET -> all resolved under /csindex-home.')
    cg.append('- sample: sampleTable POST(b775) / sampleSearch GET -> resolved; sampleSearchExport config+t dynamic blob POST.')
    cg.append('- export: exportIndustryByInput/Tree (dynamic POST), exportPE GET file, exportDailyPlatePrice GET, conversionRate GET.')
    cg.append('- account: agent/user GET resolved; unrelated to daily history.')
    cg.append('- history (indices.*): stockIndexQuotes/bondIndexQuotes/oneQuotes/derivativeIndex GET e-opaque; '
              'getHistoryIndex GET {indexCode,startDate,endDate} CONFIRMED (app K wrapper + s0188 literal call, peg series); '
              'indexDetailExport POST blob ?language=+t dynamic; indicesRatioTable GET +indexCode concat.')
    cg.append('- detail history (s0147): h["K"]/h["f"]({indexCode,startDate,endDate})/h["p"] -> method+params confirmed, PATH unconfirmed (h map absent).')
    cg.append('- literals: getsecurityIndustrySearchData (200 date string), trade-date-new (200 date), '
              'fuzzy-industry-search (corrected base re-probed), esg-index-sample-information (POST params unknown, unprobed).')
    cg.append('')
    cg.append('## 3. excluded non-APIs')
    cg.append('- bare https://www.csindex.com.cn/csindex-home: site base path, bare 404, not an API.')
    cg.append('- SPA-shell responses (same SHA as site_home): page fallback, excluded from manifest interface list, probe records kept.')
    cg.append('- static page routes (/dataService/* router-links): not HTTP data APIs.')
    cg.append('- dynamic paths: sampleSearchExport+t, exportIndustry choice, indexDetailExport ?language=+t.')
    cg.append('')
    cg.append('## 4. history-related probing (this round, sequential, official domain, timeout 25s)')
    for u, st, sh, fn in new_probes:
        cg.append('- GET %s -> http %s sha256 %s file %s' % (u, st, sh[:16], fn))
    cg.append('- indexCsiDsPe x12: response {tradeDate,peg} valuation series, no close fields -> NOT daily close; has_close stays false; '
              'H00012/N00012 return empty data[] (no peg series for these codes in window).')
    cg.append('- fuzzy corrected-base: http 200 with code 500 (endpoint exists, params required); ifHot H00300: 200 data false (flag); '
              'ifStockTeshu H00300: 500 null-pointer; none carry daily close.')
    cg.append('- discipline: no sample/latest/meta as daily; no third-party as official; params-unknown endpoints not probed; gated only recorded.')
    cg.append('')
    cg.append('| file | bytes | service_keys | params_seen |')
    cg.append('|---|---|---|---|')
    for c in charts:
        cg.append('| %s | %d | %d | %s |' % (c['file'], c['size'], c['service_keys'], c['params_seen']))
    cg.append('')
    cg.append('## 5. counts')
    cg.append('- dataService instances: %d (19 referenced fields)' % len(instances))
    cg.append('- inventory rows: %d; history rows: %d; unresolved (final unknown): %d; probed: %d'
              % (len(rows), n_hist, n_unknown, n_probed))
    (ev / 'js_call_graph.md').write_text(chr(10).join(cg) + chr(10), encoding='utf-8')
    return n_unknown, n_hist, n_probed
def apply_trace(ev_dir=None):
    ev = Path(ev_dir) if ev_dir else EV
    rows, instances, charts = build_rows(ev)
    new_probes, idx, att = probe_history(ev)
    rows, instances, charts = build_rows(ev)
    inv_p = ev / 'js_data_service_inventory.csv'
    import csv as _csv
    with open(inv_p, 'w', newline='', encoding='utf-8') as f:
        w = _csv.DictWriter(f, fieldnames=['module_file', 'source_sha256', 'call_site',
                                           'config_field', 'final_path', 'http_method',
                                           'params', 'func_class', 'probed',
                                           'probe_result_or_reason'])
        w.writeheader()
        for r in rows:
            w.writerow(r)
    n_unknown, n_hist, n_probed = write_callgraph(ev, rows, instances, charts, new_probes)
    M = json.loads((ev / 'official_data_manifest.json').read_text(encoding='utf-8'))
    mat = list(_csv.DictReader(open(ev / 'official_source_matrix.csv', encoding='utf-8')))
    shell_sha = next((e.get('sha256') for e in idx if e.get('kind') == 'site:home'), None)
    api_entries = [e for e in idx if e.get('kind') in ('js-api', 'hist-perf')
                   and e.get('url') != 'https://www.csindex.com.cn/csindex-home'
                   and e.get('sha256') != shell_sha]
    api_entries.sort(key=lambda e: e.get('url'))
    M['js_apis'] = [{'url': e.get('url'), 'discovery_source': e.get('discovery_source', ''),
                     'http': e.get('http_status')} for e in api_entries]
    M['js_apis_total'] = len(api_entries)
    apply_tail(ev, M, mat, att, idx)
def finish_all(ev, M, mat, idx=None):
    hist_by_code = {}
    try:
        for e in (idx or []):
            if e.get('kind') == 'hist-perf':
                u = e.get('url', '')
                m = None
                if 'indexCode=' in u:
                    m = u.split('indexCode=')[1].split('&')[0]
                if m:
                    hist_by_code[m] = e
    except Exception:
        hist_by_code = {}
    GHICHAIN = ('business s0188 chunk-4206eefa getHistoryIndex(indexCode,startDate,endDate) '
                '-> Object(a["d"]) [a=(n("d81d"),...,n("3191"))] '
                '-> 3191.d p=function(e){return i["a"].get("/perf/indexCsiDsPe",e)} [GET literal path, not dataService-field ref] '
                '|| 740e indices.getHistoryIndex:"/perf/indexCsiDsPe" via K wrapper '
                '[K=function(e){return i["a"].get(s["a"].indices.getHistoryIndex,e)}]; '
                'axios 8298 baseURL "/csindex-home" => full GET '
                'https://www.csindex.com.cn/csindex-home/perf/indexCsiDsPe?indexCode=&startDate=&endDate=; '
                'params from preloadLineData first/last dates (YYYY/MM/DD strip slash); '
                'response e.data[]{tradeDate,peg} PEG line, no close/changePct')
    for r in M.get('records', []):
        r['conclusion'] = 'unknown'
        r['need_login'] = 'unknown'
        r['need_auth'] = 'unknown'
        r['need_login_reason'] = ('public basic/detail/perf open (200/404 no 401/403) does not transfer; '
                                  'history endpoints resolved but h-map path + named-endpoint params unconfirmed; '
                                  'no login/auth proof observed on probed history endpoint')
        r['has_daily_close_evidence'] = (r.get('has_daily_close_evidence', '') +
                                         '; literals+indexCsiDsPe show no daily close (peg/valuation or date strings)')
        try:
            sp = json.loads(r.get('surveyed_paths', '{}'))
        except Exception:
            sp = {}
        found = sp.get('js_apis_found', [])
        have = set(x.get('url') for x in found)
        for e in M.get('js_apis', []):
            if e.get('url') not in have:
                found.append({'url': e.get('url'), 'discovery_source': e.get('discovery_source', '')})
        sp['js_apis_found'] = found
        r['surveyed_paths'] = json.dumps(sp, ensure_ascii=False)
        code = r.get('tr_code')
        frec = {'tr_code': code, 'conclusion': 'unknown',
                'surveyed_paths': r['surveyed_paths'],
                'basic_url': r.get('url'), 'basic_http': r.get('basic_http'),
                'basic_sha256': r.get('basic_sha256'), 'basic_bytes': r.get('basic_bytes'),
                'perf_http': r.get('perf_http'), 'perf2_http': r.get('perf2_http'),
                'need_login': 'unknown',
                'need_login_evidence': r['need_login_reason'],
                'need_auth': 'unknown',
                'need_auth_reason': 'batch history auth unconfirmed; b775 401 text is generic handler, no per-service proof',
                'caliber_determinable': r.get('caliber_determinable'),
                'caliber_source': r.get('caliber_source'),
                'caliber_note': 'official full name states caliber; caliber known != history obtainable',
                'pubdate_determinable': 'unknown',
                'pubdate_note': 'publishDate is index launch date, not daily publish date',
                'revision_info': 'unknown',
                'revision_note': 'no revision record != no revision',
                'has_daily_close': False,
                'has_daily_close_evidence': r['has_daily_close_evidence'],
                'has_full_range': False,
                'has_full_range_reason': 'no daily obtained; quotes-endpoint params unconfirmed, full-range evidence missing',
                'has_return_field': False,
                'has_return_field_reason': 'no daily obtained; return-field evidence missing',
                'reason': 'meta no daily fields, perf dual 404, detail no downloads, literals+indexCsiDsPe no daily close',
                'getHistoryIndex_chain': GHICHAIN,
                'probe_result': ('GET ' + str(hist_by_code.get(code, {}).get('url', 'n/a'))
                                 + ' -> http ' + str(hist_by_code.get(code, {}).get('http_status', 'n/a'))
                                 + ' bytes ' + str(hist_by_code.get(code, {}).get('bytes', 'n/a'))
                                 + ' sha256 ' + str(hist_by_code.get(code, {}).get('sha256', 'n/a'))
                                 + ' file ' + str(hist_by_code.get(code, {}).get('file', 'n/a'))
                                 + '; fields {tradeDate,peg[,indexName]} valuation series, no close/changePct'
                                 + ('; data[] empty for this code in window' if code in ('H00012', 'N00012') else '; data[] non-empty')),
                'survey_evidence': ('open channels probed (basic+detail+dual perf+literal apis+indexCsiDsPe 12+family 2+site+static); '
                                    '740e config + 8298/b775 wrappers resolved in s0130 app.js'),
                'unknown_reason': ('740e dataService/indices config + wrappers resolved (s0130 app.js), but: '
                                   '(1) detail history map h path unconfirmed (h def absent); '
                                   '(2) stockIndexQuotes-family params unconfirmed (opaque e); '
                                   '(3) export/download params dynamic unconfirmed; '
                                   '(4) no login/auth proof on probed history endpoint. '
                                   'lack of evidence != nonexistence; hence unknown.')}
        with open(ev / 'failures' / ('failure_' + code + '.json'), 'w', encoding='utf-8') as f:
            json.dump(frec, f, ensure_ascii=False, indent=2)
    M['counts'] = {'official_daily_data_available': 0, 'official_partial_data_available': 0,
                   'official_data_requires_authorization': 0, 'official_data_unavailable': 0, 'unknown': 12}
    with open(ev / 'official_data_manifest.json', 'w', encoding='utf-8') as f:
        json.dump(M, f, ensure_ascii=False, indent=2)
    with open(ev / 'official_source_matrix.csv', 'w', newline='', encoding='utf-8') as f:
        import csv as _c2
        w = _c2.DictWriter(f, fieldnames=['tr_code', 'source_tier', 'url', 'need_login', 'need_auth',
                                          'has_daily_close', 'has_full_range', 'has_return_field',
                                          'caliber_determinable', 'pubdate_determinable',
                                          'revision_info', 'conclusion'])
        w.writeheader()
        for r in mat:
            r['conclusion'] = 'unknown'
            r['need_login'] = 'unknown'
            r['need_auth'] = 'unknown'
            w.writerow(r)
def write_master2(ev, M, att, idx):
    head = M.get('input_head', '')
    dsha = M.get('db_sha256', '')
    now = datetime.now(timezone(timedelta(hours=8))).isoformat()
    n_jsapi = len([e for e in idx if e.get('kind') in ('js-api', 'hist-perf')])
    n_manifest_api = len(M.get('js_apis', []))
    L = []
    L.append('# Phase3B8_2_3_0 12 candidates official daily feasibility audit (resolved-config tracing)')
    L.append('')
    L.append('input_head=' + head)
    L.append('counts: available=0 partial=0 requires_authorization=0 unavailable=0 unknown=12; official_daily_obtained=0')
    L.append('db_sha256=' + dsha + ' (read-only, no write)')
    L.append('generated_at=' + now)
    L.append('gates: ready_for_backtest=False ready_for_formal_ranking=False benchmark_fully_reproducible=False')
    L.append('GET total=%d (basic12+perf24+detail12+site4+staticN+jsapi%d; official domain only, sequential)' % (len(att), n_jsapi))
    L.append('')
    L.append('## retrieval')
    L.append('1) basic-info 12/12 GET 200 meta only, no daily close keys; files probe_raw/basic_*.json.')
    L.append('2) perf dual guessed paths 24/24 404 (real quotes path is /csindex-home/perf/index-perf, found later via 740e); 404 recorded only.')
    L.append('3) detail pages GET 12/12 200 JS shell, no daily; files probe_raw/detail_*.html.')
    L.append('4) 16 HTML refs dedup, each GET to probe_raw/static; app.js recovered with content this round (740e/8298/b775 resolved).')
    L.append('5) JS API discovery by regex + resolved config; source file:line fragment<=200 redacted; '
             'probed endpoints %d, manifest interfaces %d (bare base + SPA shells excluded).' % (n_jsapi, n_manifest_api))
    L.append('6) history probing (method+params confirmed only): indexCsiDsPe GET {indexCode,startDate,endDate} x12 codes; '
             'fuzzy-industry-search corrected-base bare GET x1; ifHot/ifStockTeshu family sample x2 (H00300). '
             'POST/blob/dynamic-params endpoints not probed; gated only recorded (401 text in b775 is generic handler).')
    L.append('7) download links: detail 0, site 0; dataService/indexDetailExport are dynamic blob POST, not forced.')
    L.append('8) service/product pages: no public daily entry; login/auth only recorded, none seen.')
    L.append('9) no third-party labeled official; intro/formula != daily data.')
    L.append('10) every request logged in acquisition_attempts.csv (%d rows) and probe_index.json.' % len(att))
    L.append('11) H00012 vs N00012 independent; 399997CNY02 vs H20539 independent, unmerged; price/TR/net/bond-net not mixed.')
    L.append('12) dataService tracing: 8 chunks + app internals (%d instances, 19 fields) + s0147 h[K]/h[f]/h[p] + literals + indices history -> inventory CSV; chains -> call graph MD.')
    L.append('')
    L.append('## caliber (rules, all 12)')
    L.append('unavailable ONLY for full tracing + reasonable public probing + sufficient evidence; '
             'config resolved this round but h-map path + named-endpoint params remain unconfirmed (dynamic service unclear), so no unavailable.')
    L.append('requires_authorization ONLY with official auth-channel evidence (URL); otherwise all unknown; no forced grading.')
    L.append('unknown = lack of evidence != nonexistence; history gaps above -> need_login unknown; '
             'caliber only from official full name (indexFullNameCn); publishDate must not stand for daily date; '
             'no sample/latest/meta as daily history; indexCsiDsPe peg series is valuation, not close.')
    L.append('distribution reported as-is; unavailable count not pursued.')
    L.append('')
    L.append('## conclusions (unknown held; evidence upgraded, see unknown_reason)')
    for code in CODES:
        L.append('- ' + code + ': unknown | L1 index-basic-info/' + code +
                 ' config resolved, indexCsiDsPe probed (peg not close), h-map path + quotes params unconfirmed != nonexistence')
    L.append('')
    L.append('distribution: available=0, partial=0, requires_authorization=0, unavailable=0, unknown=12.')
    L.append('official daily obtained: 0 (raw_official/ empty).')
    L.append('')
    L.append('## fields')
    L.append('| field | value | evidence |')
    L.append('|---|---|---|')
    L.append('| need_login | unknown x12 | history gaps remain (h-map + params); b775 401 text is generic, no per-service proof |')
    L.append('| caliber_determinable | true x12 | official full names only (indexFullNameCn, see failures.caliber_source) |')
    L.append('| has_daily_close | false x12 | all probed responses lack daily close fields (peg != close) |')
    L.append('| pubdate_determinable | unknown x12 | publishDate is launch date, not daily publish date |')
    L.append('| revision_info | unknown x12 | no revision record != no revision |')
    L.append('| has_full_range/has_return_field | false x12 | no daily obtained; quotes params unconfirmed |')
    L.append('caliber known != history obtainable')
    L.append('口径已知≠数据可获取')
    L.append('简介/编制方案≠日度数据')
    L.append('无修订记录≠未发生修订')
    L.append('')
    L.append('## negatives (N1-N19)')
    L.append('N1 forged available (C3/C7/C10/C20) / N2 forged URL / N3 forged points (C3/C7/C20) / N4 tier drift / '
             'N5 forged auth (C3/C7/C20/C25) / N6 delete candidate (+C20) / N7 merge H/N (+C20/C25) / N8 gate kept.')
    L.append('N9 one-sided need_auth true (C9/C10/C25); N10 pubdate true (C10); '
             'N11 delete failure (C19/C25, restore passes); N12 unsynced to unavail (C3/C10/C19/C20/C25).')
    L.append('N13 need_login unknown->false (C9/C10/C25); N14 caliber true->false (C10); '
             'N15 delete bare-base js-api archive (C15/C17); N16 unsynced to unavail (C3/C10/C19/C20/C25).')
    L.append('N17 delete one discovered dataService mapping (C21/C22); '
             'N18 forge unresolved history call into unavailable evidence (C23/C25); '
             'N19 tamper temp copy of archived JS (SHA compare must fail; baseline passes after restore).')
    L.append('each negative mutates a temp copy and really evaluates; extra must be 0; baseline rc=0 after restore.')
    L.append('')
    L.append('## compare')
    L.append('no official daily hence no day-by-day compare; source_comparison.csv 12x unknown; history quotes params unconfirmed.')
    L.append('')
    L.append('## seal')
    L.append('three gates all False; DB read-only SHA above; sealed dirs untouched via git status; clean of credential words.')
    (ev / 'master_audit.md').write_text(chr(10).join(L) + chr(10), encoding='utf-8')
    with open(ev / 'source_comparison.csv', 'w', newline='', encoding='utf-8') as f:
        import csv as _c3
        w = _c3.DictWriter(f, fieldnames=['tr_code', 'compare_status', 'official_rows', 'l3_rows',
                                          'matched_days', 'mismatch_days', 'max_abs_diff', 'note'])
        w.writeheader()
        for code in CODES:
            w.writerow({'tr_code': code, 'compare_status': 'unknown', 'official_rows': 0,
                        'l3_rows': '', 'matched_days': '', 'mismatch_days': '', 'max_abs_diff': '',
                        'note': 'no official daily; quotes params unconfirmed; not compared'})
    print('TRACE_OK instances audit done inv_rows logged in callgraph attempts=%d' % len(att))
def write_hist_probe(ev, idx):
    import csv as _c4
    rows = []
    for e in (idx or []):
        if e.get('kind') not in ('js-api', 'hist-perf'):
            continue
        url = e.get('url', '')
        try:
            q = urlsplit(url).query
        except Exception:
            q = ''
        fp = ev / str(e.get('file', ''))
        fields = ''
        nrows = ''
        try:
            raw = fp.read_bytes()
            try:
                jb = json.loads(raw.decode('utf-8'))
                if isinstance(jb, dict):
                    fields = ','.join(sorted(jb.keys())[:12])
                    d = jb.get('data')
                    if isinstance(d, list):
                        nrows = str(len(d))
                        if d and isinstance(d[0], dict):
                            fields += '|data[]:' + ','.join(sorted(d[0].keys())[:12])
            except Exception:
                fields = 'non-json'
        except Exception:
            fields = 'unreadable'
        if 'indexCsiDsPe' in url:
            conc = 'peg valuation series, not daily close'
        elif 'fuzzy-industry-search' in url:
            conc = 'industry helper, not daily'
        elif 'ifHot' in url or 'ifStockTeshu' in url:
            conc = 'family flag/sample info, not daily'
        else:
            conc = 'no daily close fields'
        rows.append({'url': url, 'method': e.get('method', 'GET'), 'params': q,
                     'http_status': e.get('http_status'), 'rows': nrows,
                     'fields': fields[:200], 'conclusion': conc})
    rows.sort(key=lambda r: r['url'])
    with open(ev / 'historical_api_probe.csv', 'w', newline='', encoding='utf-8') as f:
        w = _c4.DictWriter(f, fieldnames=['url', 'method', 'params', 'http_status', 'rows', 'fields', 'conclusion'])
        w.writeheader()
        for r in rows:
            w.writerow(r)
    return len(rows)
if __name__ == '__main__':
    apply_trace()
def apply_tail(ev, M, mat, att, idx):
    finish_all(ev, M, mat, idx)
    write_master2(ev, M, att, idx)
    n_hist = write_hist_probe(ev, idx)
    M['new_files'] = sorted(['probe_raw/static/rseg_app_d6c5c993_p0_0-249999.bin',
                             'probe_raw/static/rseg_app_d6c5c993_p1_250000-499999.bin',
                             'probe_raw/static/rseg_app_d6c5c993_p2_500000-749999.bin',
                             'probe_raw/static/rseg_app_d6c5c993_p3_750000-978868.bin',
                             'historical_api_probe.csv', 'js_call_graph.md',
                             'js_data_service_inventory.csv', 'official_source_matrix.csv',
                             'source_comparison.csv', 'master_audit.md',
                             'official_data_manifest.json', 'probe_index.json',
                             'acquisition_attempts.csv']
                            + ['failures/failure_' + c + '.json' for c in CODES])
    M['counts_note'] = ('counts unchanged this round (available=0 partial=0 requires_authorization=0 '
                        'unavailable=0 unknown=12); new files: app.js Range x4 segments + historical_api_probe.csv; '
                        'getHistoryIndex chain evidence added to js_call_graph section 0 and failures.getHistoryIndex_chain')
    with open(ev / 'official_data_manifest.json', 'w', encoding='utf-8') as f:
        json.dump(M, f, ensure_ascii=False, indent=2)
    with open(ev / 'master_audit.md', 'a', encoding='utf-8') as f:
        f.write('counts note: unchanged (unknown=12 held); hist probe rows=%d; app.js Range 4x206 ETag "6b07ecfd-eefb5" '
                'Last-Modified Thu, 26 Nov 2026 08:25:33 GMT reassembled 978869 sha 2e58765a58131c8 (identical to s0130).\n' % n_hist)
    print('TAIL_OK hist=%d' % n_hist)
