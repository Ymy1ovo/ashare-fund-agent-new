# -*- coding: utf-8 -*-
# neg4_3823: N17/N18/N19 for verify_3823 (imports shared helpers from verify_3823).
import re
import shutil
import tempfile
from pathlib import Path
import verify_3823 as V
def neg_tests4():
    outs = []
    with tempfile.TemporaryDirectory(prefix='base_tmp') as td:
        tmp = Path(td)
        mp, mxp, atp, cpp, msp, ivp = V.copy_base(tmp)
        rows = V.load_csv(ivp)
        drop = None
        for i, x in enumerate(rows):
            if re.match(r'^[A-Za-z0-9_]+$', x.get('config_field', '')):
                drop = i
                break
        if drop is not None:
            rows = rows[:drop] + rows[drop + 1:]
        V.wcsv(ivp, rows)
        r = V.run_one(mp, mxp, atp, cpp, msp, V.EV, invp=ivp)
        ok, msg = V.judge(['C21', 'C22'], r)
        outs.append(('N17_del_ds_mapping', ok and V.base_ok(), msg))
    with tempfile.TemporaryDirectory(prefix='base_tmp') as td:
        tmp = Path(td)
        mp, mxp, atp, cpp, msp, ivp = V.copy_base(tmp)
        M = V.load_json(mp)
        for x in M['records']:
            if x['tr_code'] == 'H00300':
                x['has_daily_close'] = True
        V.wman(mp, M)
        mrows = V.load_csv(mxp)
        for x in mrows:
            if x['tr_code'] == 'H00300':
                x['has_daily_close'] = 'True'
        V.wcsv(mxp, mrows)
        irows = V.load_csv(ivp)
        for x in irows:
            if x.get('config_field') == 'h["K"]':
                x['probed'] = 'true'
                x['probe_result_or_reason'] = 'forged: claims daily close support (no record)'
        V.wcsv(ivp, irows)
        r = V.run_one(mp, mxp, atp, cpp, msp, V.EV, invp=ivp)
        ok, msg = V.judge(['C23', 'C25'], r)
        outs.append(('N18_forge_history_evidence', ok and V.base_ok(), msg))
    outs.extend(n19())
    return outs
def n19():
    outs = []
    try:
        from ds_extract import check_inventory_sha as _ck
        invrows = V.load_csv(V.EV / 'js_data_service_inventory.csv')
        fuzzy = [r for r in invrows if 'fuzzy-industry-search' in (
            r.get('call_site', '') + r.get('config_field', ''))]
        if fuzzy:
            pick = fuzzy[0]['module_file']
        else:
            pick = [r for r in invrows if r.get('module_file', '').endswith('.js')][0]['module_file']
        src = V.EV / 'probe_raw' / 'static' / pick
        orig = src.read_bytes()
        tmpd = Path(tempfile.mkdtemp(prefix='n19_'))
        tmpf = tmpd / pick
        bad = orig.replace(b'fuzzy-industry-search', b'fuzzy-industry-searcX')
        if bad == orig:
            bad = orig[:-20] + b'X' + orig[-19:] if len(orig) > 20 else orig + b'X'
        tmpf.write_bytes(bad)
        assert tmpf.read_bytes() != orig
        okc, msgc = _ck(invrows, lambda mf: tmpf if mf == pick else (V.EV / 'probe_raw' / 'static' / mf))
        detected = (not okc)
        intact = (src.read_bytes() == orig)
        shutil.rmtree(str(tmpd), ignore_errors=True)
        base = V.base_ok()
        ok = detected and intact and base
        outs.append(('N19_tamper_copy_sha_mismatch', ok,
                     'detected=%s intact=%s base=%s %s' % (detected, intact, base, msgc)))
    except Exception as e:
        outs.append(('N19_tamper_copy_sha_mismatch', False, 'setup fail ' + repr(e)[:120]))
    outs.append(('N19_restore_baseline', V.base_ok(), 'baseline after restore'))
    return outs
