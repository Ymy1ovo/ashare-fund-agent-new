# -*- coding: utf-8 -*-
# ds_extract: shared dataService tracing helpers (read-only, no network).
# Used by trace_3823.py (build) and verify_3823.py (C21/C22/N19).
import hashlib
import re
from pathlib import Path
WRAP_PAT = re.compile(r'function\([^)]*\)\{return [\w$]+\["a"\]\.(get|post)\(([^)]{1,220})\)\}')
DS_DIRECT = re.compile(r'dataService\.([A-Za-z0-9_]+)')
ALIAS_DEF = re.compile(r'([\w$]+)\s*=\s*[\w$]+\["a"\]\.dataService')
LIT_PAT = re.compile(r'["\'](/(?:indexInfo|csindex-home)/[A-Za-z0-9_\-./{}:?=&%]+)["\']')
def sha_file(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1048576), b''):
            h.update(b)
    return h.hexdigest()
def line_no(text, pos):
    return text.count('\n', 0, pos) + 1
def frag_of(text, pos, width=200):
    s = max(0, pos - 40)
    return text[s:pos + width][:width].replace('\n', ' ').replace(',', ';')
def extract_instances(static_dir):
    static_dir = Path(static_dir)
    out = []
    for fp in sorted(static_dir.glob('*.js')):
        try:
            t = fp.read_text(encoding='utf-8', errors='ignore')
        except Exception:
            continue
        if not t or 'dataService' not in t:
            continue
        aliases = set(m.group(1) for m in ALIAS_DEF.finditer(t))
        for m in WRAP_PAT.finditer(t):
            method = m.group(1).upper()
            args = m.group(2)
            wtext = m.group(0)
            fields = set(DS_DIRECT.findall(args))
            for a in aliases:
                for f2 in re.findall(re.escape(a) + r'\.([A-Za-z0-9_]+)', args):
                    if f2 not in ('sortField', 'sortOrder', 'length', 'replace', 'reset', 'label', 'list'):
                        fields.add(f2)
            for fld in sorted(fields):
                out.append({'module_file': fp.name, 'line': line_no(t, m.start()),
                            'field': fld, 'method': method,
                            'wrapper': wtext[:180].replace('\n', ' ')})
    out.sort(key=lambda d: (d['module_file'], d['field']))
    covered = set((d['module_file'], d['field']) for d in out)
    for fp in sorted(static_dir.glob('*.js')):
        try:
            t = fp.read_text(encoding='utf-8', errors='ignore')
        except Exception:
            continue
        if not t or 'dataService' not in t:
            continue
        for m in DS_DIRECT.finditer(t):
            key = (fp.name, m.group(1))
            if key in covered:
                continue
            covered.add(key)
            seg = t[max(0, m.start() - 100):m.end() + 140].replace('\n', ' ')
            if '.post(' in seg[:120]:
                method = 'POST'
            elif '.get(' in seg[:120]:
                method = 'GET'
            else:
                method = '?'
            out.append({'module_file': fp.name, 'line': line_no(t, m.start()),
                        'field': m.group(1), 'method': method,
                        'wrapper': seg[:180]})
            out.sort(key=lambda d: (d['module_file'], d['field']))
    return out
def extract_literals(static_dir):
    static_dir = Path(static_dir)
    found = {}
    for fp in sorted(static_dir.glob('*.js')):
        try:
            t = fp.read_text(encoding='utf-8', errors='ignore')
        except Exception:
            continue
        for m in LIT_PAT.finditer(t):
            path = m.group(1)
            if path in ('/csindex-home', '/csindex-home/'):
                continue
            e = found.setdefault(path, [])
            if len(e) < 5:
                e.append({'file': fp.name, 'line': line_no(t, m.start()),
                          'frag': frag_of(t, m.start())})
    return found
def chart_summary(static_dir):
    static_dir = Path(static_dir)
    rows = []
    for fp in sorted(static_dir.glob('*.js')):
        try:
            t = fp.read_text(encoding='utf-8', errors='ignore')
        except Exception:
            continue
        if 'tradeDate' not in t:
            continue
        has_idx = ('indexCode' in t) or ('startDate' in t) or ('codes' in t)
        if not has_idx:
            continue
        calls = sorted(set(re.findall(r'Object\([\w$]+\["([\w$]+)"\]\)', t)))
        params = sorted(set(re.findall(r'\b(indexCode|startDate|endDate|codes|tradeDate|close|value|peg)\b', t)))
        rows.append({'file': fp.name, 'size': fp.stat().st_size,
                     'service_keys': len(calls), 'params_seen': ','.join(params)})
    return rows
def check_inventory_sha(inventory_rows, path_resolver):
    bad = []
    seen = {}
    for r in inventory_rows:
        mf = r.get('module_file', '')
        if not mf or not mf.endswith('.js'):
            continue
        if mf in seen:
            if seen[mf] != r.get('source_sha256', ''):
                bad.append(mf + ':sha-inconsistent')
            continue
        p = path_resolver(mf)
        try:
            real = sha_file(p)
        except Exception as e:
            bad.append(mf + ':unreadable')
            continue
        seen[mf] = r.get('source_sha256', '')
        if real != r.get('source_sha256', ''):
            bad.append(mf + ':sha-mismatch')
    if bad:
        return False, 'sha fail:' + ';'.join(bad[:5])
    return True, 'sha ok files=%d' % len(seen)
