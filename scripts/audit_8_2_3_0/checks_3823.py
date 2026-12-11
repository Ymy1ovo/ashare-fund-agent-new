# -*- coding: utf-8 -*-
# checks_3823: C21-C25 for verify_3823 (shares ds_extract with trace_3823).
import csv
import json
import re
import sys as _sys
from pathlib import Path
from urllib.parse import urlparse, urlsplit
_sys.path.insert(0, str(Path(__file__).resolve().parent))
from ds_extract import extract_instances, check_inventory_sha
HIST_CLASSES = ('行情', '历史净值', '历史日度')
BASE_PATHS = ('', '/', '/csindex-home')
def load_inv(p):
    with open(p, encoding='utf-8') as f:
        return list(csv.DictReader(f))
def is_ds_row(r):
    return re.match(r'^[A-Za-z0-9_]+$', (r.get('config_field') or '')) is not None
def run_all(M, mat_rows, att_rows, probe_idx, ev_dir, inv_path):
    res = {}
    try:
        inv = load_inv(inv_path)
    except Exception as e:
        for k in ('C21', 'C22', 'C23', 'C24', 'C25'):
            res[k] = (False, 'inventory load fail')
        return res
    static_dir = Path(ev_dir) / 'probe_raw' / 'static'
    try:
        insts = extract_instances(static_dir)
    except Exception as e:
        for k in ('C21', 'C22', 'C23', 'C24', 'C25'):
            res[k] = (False, 'extract fail')
        return res
    need = set((d['module_file'], d['field']) for d in insts)
    have = set((r.get('module_file'), r.get('config_field')) for r in inv if is_ds_row(r))
    miss = sorted(need - have)
    if miss:
        res['C21'] = (False, 'missing mapping ' + str(miss[0]))
    else:
        ok, msg = check_inventory_sha(inv, lambda mf: static_dir / mf)
        res['C21'] = (ok, ('coverage %d + ' % len(need)) + msg)
    dsrows = [r for r in inv if is_ds_row(r)]
    if len(dsrows) != len(insts):
        res['C22'] = (False, 'row count %d != instances %d' % (len(dsrows), len(insts)))
    else:
        probe_urls = set(e.get('url') for e in probe_idx)
        bad = ''
        for r in inv:
            fp = (r.get('final_path') or '').strip()
            if not fp:
                bad = 'empty final_path ' + str(r.get('config_field')); break
            if fp.startswith('unknown'):
                if len(fp) < 20:
                    bad = 'unknown w/o reason ' + str(r.get('config_field')); break
                if (r.get('http_method') or '') not in ('GET', 'POST', 'unknown'):
                    bad = 'bad method ' + str(r.get('config_field')); break
                continue
            if not fp.startswith('https://'):
                bad = 'non-https final ' + fp[:60]; break
            if urlparse(fp).path.rstrip('/') in BASE_PATHS or fp.rstrip('/') in (
                    'https://www.csindex.com.cn/csindex-home', 'https://www.csindex.com.cn'):
                bad = 'base path as API ' + fp[:80]; break
            if (r.get('probed') or '') == 'true' and fp not in probe_urls:
                bad = 'claimed probe w/o record ' + fp[:80]; break
            if not (r.get('params') or '').strip():
                bad = 'empty params ' + str(r.get('config_field')); break
            if '.js:' not in (r.get('call_site') or ''):
                bad = 'no call site ' + str(r.get('config_field')); break
        res['C22'] = ((not bad), ('trace ok rows=%d' % len(inv)) if not bad else bad)
def _hist_rows(inv):
    out = []
    for r in inv:
        if r.get('func_class') in HIST_CLASSES:
            out.append(r)
            continue
        if str(r.get('config_field', '')).startswith('h["'):
            out.append(r)
            continue
        if 'startDate' in str(r.get('params', '')) and 'endDate' in str(r.get('params', '')):
            out.append(r)
    return out
def check_c23(inv, probe_idx, att_rows):
    hist = _hist_rows(inv)
    if not hist:
        return (True, 'no history rows (vacuous)')
    idx_by_url = {}
    for e in probe_idx:
        idx_by_url[e.get('url')] = e.get('sha256')
    att_by_url = {}
    for a in att_rows:
        att_by_url[a.get('url')] = a.get('resp_sha256')
    idx_by_path = {}
    for e in probe_idx:
        try:
            p = urlsplit(e.get('url') or '').path
        except Exception:
            p = e.get('url')
        idx_by_path.setdefault(p, []).append(e)
    att_by_path = {}
    for a in att_rows:
        try:
            p = urlsplit(a.get('url') or '').path
        except Exception:
            p = a.get('url')
        att_by_path.setdefault(p, []).append(a)
    for r in hist:
        pv = (r.get('probed') or '').strip()
        if pv not in ('true', 'false'):
            return (False, 'probed not true/false ' + str(r.get('config_field')))
        if pv == 'false':
            if len((r.get('probe_result_or_reason') or '')) < 10:
                return (False, 'no unprobed reason ' + str(r.get('config_field')))
            continue
        fp = (r.get('final_path') or '').strip()
        try:
            fpath = urlsplit(fp).path
        except Exception:
            fpath = fp
        if fp.startswith('unknown') or fpath not in idx_by_path:
            return (False, 'forged probe w/o record ' + str(r.get('config_field')))
        oksha = False
        for e in idx_by_path[fpath]:
            for a in att_by_path.get(fpath, []):
                if a.get('resp_sha256') == e.get('sha256'):
                    oksha = True
        if not oksha:
            return (False, 'probe sha cross mismatch ' + fpath[:60])
    return (True, 'history rows ok=%d' % len(hist))
def check_c24(M, probe_idx, ev_dir):
    urls = []
    for j in (M.get('js_apis') or []):
        urls.append((j.get('url'), j.get('discovery_source', ''), 'manifest'))
    for e in probe_idx:
        if e.get('kind') == 'js-api':
            urls.append((e.get('url'), e.get('discovery_source', ''), 'probe_index'))
    for rec in (M.get('records') or []):
        try:
            sp = rec.get('surveyed_paths', '{}')
            sp = __import__('json').loads(sp) if isinstance(sp, str) else sp
        except Exception:
            sp = {}
        for j in sp.get('js_apis_found', []):
            urls.append((j.get('url'), j.get('discovery_source', ''), 'surveyed'))
    for u, ds, where in urls:
        if not ds or ':' not in ds or '.js' not in ds:
            return (False, 'api w/o discovery_source ' + str(u) + ' @' + where)
        frag = ds.split(' ', 1)[1] if ' ' in ds else ds
        if len(frag) > 200 or len(ds) > 300:
            return (False, 'discovery too long ' + str(u))
        up = urlparse(u or '')
        if (up.path or '').rstrip('/') in BASE_PATHS and (u or '').rstrip('/') in (
                'https://www.csindex.com.cn/csindex-home', 'https://www.csindex.com.cn'):
            if where == 'manifest':
                return (False, 'manifest base path as API')
    return (True, 'api sources ok=%d' % len(urls))
def _nval(v):
    if v is True:
        return 'true'
    if v is False:
        return 'false'
    if v is None:
        return ''
    return str(v).strip().lower()
def check_c25(M, ev_dir):
    import json as _json
    ev = Path(ev_dir)
    for r in (M.get('records') or []):
        code = r.get('tr_code')
        conc = r.get('conclusion')
        ff = ev / 'failures' / ('failure_' + str(code) + '.json')
        try:
            F = _json.loads(ff.read_text(encoding='utf-8'))
        except Exception:
            F = None
        if conc == 'official_data_unavailable':
            if not F or '充分调查' not in (_json.dumps(F, ensure_ascii=False)):
                return (False, 'unavail w/o full-survey ' + str(code))
            if r.get('has_daily_close') is not False:
                return (False, 'unavail flag not false ' + str(code))
            if _nval(r.get('need_login')) != 'unknown':
                return (False, 'unavail need_login must be unknown ' + str(code))
        elif conc == 'unknown':
            if not F or not str(F.get('unknown_reason', '')):
                return (False, 'unknown w/o missing-reason ' + str(code))
            if r.get('has_daily_close') is True or r.get('has_full_range') is True:
                return (False, 'unknown with positive daily flags ' + str(code))
            if r.get('has_return_field') is True:
                return (False, 'unknown with positive return flag ' + str(code))
            if _nval(r.get('need_login')) != 'unknown' or _nval(r.get('need_auth')) != 'unknown':
                return (False, 'unknown login/auth must be unknown ' + str(code))
        elif conc == 'official_data_requires_authorization':
            if _nval(r.get('need_auth')) != 'true':
                return (False, 'auth need_auth not true ' + str(code))
            txt = _json.dumps(F or {}, ensure_ascii=False)
            try:
                sp = r.get('surveyed_paths', '{}')
                sp = _json.loads(sp) if isinstance(sp, str) else sp
            except Exception:
                sp = {}
            txt += _json.dumps(sp, ensure_ascii=False)
            if 'http' not in txt:
                return (False, 'auth w/o URL evidence ' + str(code))
    return (True, 'conclusion-field consistent')
def run_all(M, mat_rows, att_rows, probe_idx, ev_dir, inv_path):
    res = {}
    try:
        inv = load_inv(inv_path)
    except Exception:
        for k in ('C21', 'C22', 'C23', 'C24', 'C25'):
            res[k] = (False, 'inventory load fail')
        return res
    static_dir = Path(ev_dir) / 'probe_raw' / 'static'
    try:
        insts = extract_instances(static_dir)
    except Exception:
        for k in ('C21', 'C22', 'C23', 'C24', 'C25'):
            res[k] = (False, 'extract fail')
        return res
    need = set((d['module_file'], d['field']) for d in insts)
    have = set((rr.get('module_file'), rr.get('config_field')) for rr in inv if is_ds_row(rr))
    miss = sorted(need - have)
    if miss:
        res['C21'] = (False, 'missing mapping ' + str(miss[0]))
    else:
        ok, msg = check_inventory_sha(inv, lambda mf: static_dir / mf)
        res['C21'] = (ok, ('coverage %d + ' % len(need)) + msg)
    dsrows = [rr for rr in inv if is_ds_row(rr)]
    if len(dsrows) != len(insts):
        res['C22'] = (False, 'row count %d != instances %d' % (len(dsrows), len(insts)))
    else:
        probe_urls = set(e.get('url') for e in probe_idx)
        probe_paths = set()
        for _u in probe_urls:
            try:
                probe_paths.add(urlsplit(_u).path)
            except Exception:
                probe_paths.add(_u)
        bad = ''
        for rr in inv:
            fp = (rr.get('final_path') or '').strip()
            if not fp:
                bad = 'empty final_path ' + str(rr.get('config_field')); break
            if fp.startswith('unknown'):
                if len(fp) < 20:
                    bad = 'unknown w/o reason ' + str(rr.get('config_field')); break
                continue
            if not fp.startswith('https://'):
                bad = 'non-https final ' + fp[:60]; break
            uu = fp.rstrip('/')
            if uu in ('https://www.csindex.com.cn/csindex-home', 'https://www.csindex.com.cn'):
                bad = 'base path as API ' + fp[:80]; break
            if (rr.get('probed') or '') == 'true':
                try:
                    _fp = urlsplit(fp).path
                except Exception:
                    _fp = fp
                if _fp not in probe_paths:
                    bad = 'claimed probe w/o record ' + fp[:80]; break
            if not (rr.get('params') or '').strip():
                bad = 'empty params ' + str(rr.get('config_field')); break
            if '.js:' not in (rr.get('call_site') or ''):
                bad = 'no call site ' + str(rr.get('config_field')); break
        res['C22'] = ((not bad), ('trace ok rows=%d' % len(inv)) if not bad else bad)
    res['C23'] = check_c23(inv, probe_idx, att_rows)
    res['C24'] = check_c24(M, probe_idx, ev_dir)
    res['C25'] = check_c25(M, ev_dir)
    return res
