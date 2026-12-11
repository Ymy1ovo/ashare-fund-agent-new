# -*- coding: utf-8 -*-
# Phase 3B-8.2.2.1 verify: 20 content checks plus 12 negative tests. Read-only.
import copy
import csv
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "audit_8_2_2_1"))
from grading import grade
AUDIT = ROOT / "scripts" / "audit_8_2_2_1"
DEF_M = ROOT / "reports" / "evidence" / "phase3B8_2_2_1" / "phase3B8_2_2_1_evidence_manifest.json"
DEF_R = ROOT / "reports" / "evidence" / "phase3B8_2_2_1" / "phase3B8_2_2_1_master_audit.md"
DEF_C = ROOT / "reports" / "evidence" / "phase3B8_2_2_1" / "phase3B8_2_2_1_quality_matrix.csv"
DEF_S = ROOT / "reports" / "evidence" / "phase3B8_2_2_1" / "phase3B8_2_2_1_source_comparison.csv"
DEF_V = ROOT / "reports" / "evidence" / "phase3B8_2_2_1" / "phase3B8_2_2_1_revision_comparison.csv"
HIST_DIR = ROOT / "reports" / "evidence" / "phase3B6_2_3_1_0"
REF_DIR = ROOT / "reports" / "evidence" / "phase3B8_2_2_1" / "raw_refetch"
REV_FILE = ROOT / "reports" / "evidence" / "phase3B8_2_2_1" / "revision_comparison.json"
PROBE_FILE = ROOT / "reports" / "evidence" / "phase3B8_2_2_1" / "second_source_probe.json"
S20 = ROOT / "reports" / "evidence" / "phase3B8_2_0" / "phase3B8_2_0_evidence_manifest.json"
S21 = ROOT / "reports" / "evidence" / "phase3B8_2_1" / "phase3B8_2_1_evidence_manifest.json"
DB_REL = "data/fund_agent.db"
DB_SHA_EXPECTED = "e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b"
SVC_REL = "app/fund/benchmark_engine/service.py"
EXP_TR = ["399997CNY02", "H00012", "H00016", "H00300", "H00905", "H00906", "H00922", "H00942", "H20184", "H20539", "H20930", "N00012"]
EXP_BASIS = {"399997CNY02": "net_total_return", "H00012": "bond_clean_price", "H00016": "gross_total_return", "H00300": "gross_total_return", "H00905": "gross_total_return", "H00906": "gross_total_return", "H00922": "gross_total_return", "H00942": "gross_total_return", "H20184": "gross_total_return", "H20539": "gross_total_return", "H20930": "gross_total_return", "N00012": "bond_interest_reinvestment"}
FACTS_FILE = ROOT / "reports" / "evidence" / "phase3B8_0" / "_audit_facts.json"
REQ_KEYS = ["identity_ok", "source_level", "has_independent_cross", "mapping_status", "coverage", "mapping_verified", "has_data_defect", "defect_reason", "has_revision", "extra_reasons"]
def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while True:
            b = f.read(1048576)
            if not b:
                break
            h.update(b)
    return h.hexdigest()
def pick_arg(name, default):
    if name in sys.argv:
        i = sys.argv.index(name)
        if i + 1 < len(sys.argv):
            return Path(sys.argv[i + 1])
    return default
def fmt_dash(s):
    try:
        return s[0:4] + "-" + s[4:6] + "-" + s[6:8]
    except Exception:
        return str(s)
def defect_reason_of(zrows, mm):
    parts = []
    if len(zrows) > 0:
        first = fmt_dash(zrows[0]) if zrows else ""
        parts.append(first + "零点位" + str(len(zrows)) + "处")
    if mm > 0:
        parts.append("复算mismatch " + str(mm) + "处")
    if not parts:
        return "无缺陷（zero=0 mismatch=0）"
    return "；".join(parts)
def analyze_hist(tr, histdir):
    hp = Path(histdir) / ("hist_" + tr + "_20040101_20261127.json")
    raw = json.loads(Path(hp).read_text(encoding="utf-8"))
    rows = raw["data"]
    n = len(rows)
    dates = [r.get("tradeDate") for r in rows]
    seen = set()
    dups = sorted(set([d for d in dates if d in seen or seen.add(d)]))
    # 逆序对数
    ooo = 0
    for i in range(1, n):
        try:
            if dates[i] < dates[i - 1]:
                ooo += 1
        except Exception:
            continue
    # 日期格式
    _pat = re.compile(r"^\d{8}$")
    _bad = [d for d in dates if not (isinstance(d, str) and _pat.match(d))]
    date_fmt_bad = len(_bad)
    date_fmt_bad_dates = _bad[:5]
    nullc = sum(1 for r in rows if r.get("close") is None)
    zrows = sorted([r.get("tradeDate") for r in rows if r.get("close") is not None and float(r.get("close")) <= 0])
    cp_null = sum(1 for r in rows if r.get("changePct") is None)
    rn = 0
    mm = 0
    md = 0.0
    best_d = None
    best_p = 0.0
    for r in rows:
        cp = r.get("changePct")
        if cp is None:
            continue
        v = abs(float(cp))
        if v > abs(best_p):
            best_p = float(cp)
            best_d = r.get("tradeDate")
    for i in range(1, n):
        cp = rows[i].get("changePct")
        if cp is None:
            continue
        try:
            prev = float(rows[i - 1].get("close"))
            cur = float(rows[i].get("close"))
            want = float(cp)
        except Exception:
            continue
        if prev == 0:
            continue
        rn += 1
        if abs((cur - prev) / prev * 100.0 - want) > 0.06:
            mm += 1
        diff = abs((cur - prev) / prev * 100.0 - want)
        if diff > md:
            md = diff
    flat5 = 0
    longest = 1 if n > 0 else 0
    cur = 1
    for i in range(1, n):
        a = rows[i - 1].get("close")
        b = rows[i].get("close")
        eq = False
        if a is not None and b is not None:
            try:
                eq = float(a) == float(b)
            except Exception:
                eq = False
        if eq:
            cur += 1
        else:
            if cur > longest:
                longest = cur
            if cur >= 5:
                flat5 += 1
            cur = 1
    if cur > longest:
        longest = cur
    if cur >= 5:
        flat5 += 1
    # 缺口：与gen相同>10自然日逻辑
    gaps = []
    for i in range(1, n):
        try:
            import datetime as _dt
            dd = (_dt.date(int(dates[i][0:4]), int(dates[i][4:6]), int(dates[i][6:8])) - _dt.date(int(dates[i - 1][0:4]), int(dates[i - 1][4:6]), int(dates[i - 1][6:8]))).days
        except Exception:
            continue
        if dd > 10:
            gaps.append({"from": dates[i - 1], "to": dates[i], "days": dd, "calendar": "unknown"})
    # 首行嫌疑：与gen同口径
    c0 = rows[0].get("close") if n else None
    try:
        _isint = c0 is not None and float(c0) == float(int(float(c0)))
    except Exception:
        _isint = False
    suspect = bool(n and dates[0] == "20040101" and _isint)
    if suspect:
        basis = "首行" + str(dates[0] if n else "") + " close=" + str(c0) + "为整数基点，占位行嫌疑=True（依据：tradeDate==20040101且close为整数）"
    else:
        basis = "首行" + str(dates[0] if n else "") + " close=" + str(c0) + "非整数，占位行嫌疑=False（依据：tradeDate==20040101且close为整数才判嫌疑）"
    cp_valid_rate = round(1 - cp_null / n, 4) if n else 0.0
    close_valid_rate = round(1 - nullc / n, 4) if n else 0.0
    bp = Path(HIST_DIR) / ("basic_" + tr + ".json")
    bmatch = False
    if bp.exists():
        try:
            bd = json.loads(bp.read_text(encoding="utf-8"))["data"]
            codeok = bd.get("indexCode") == tr
            hh = rows[0].get("indexNameCnAll") or ""
            hb = bd.get("indexFullNameCn") or ""
            nameok = bool(hh and hb and (hh == hb or hh in hb or hb in hh))
            bmatch = bool(codeok and nameok)
        except Exception:
            bmatch = False
    return {"rows": n, "dmin": min(dates), "dmax": max(dates), "dups": dups, "ooo": ooo, "date_fmt_bad": date_fmt_bad, "date_fmt_bad_dates": date_fmt_bad_dates, "nullc": nullc, "zrows": zrows, "rn": rn, "mm": mm, "md": md, "flat5": flat5, "longest": longest, "cp_null": cp_null, "cp_valid_rate": cp_valid_rate, "close_valid_rate": close_valid_rate, "best_d": best_d, "best_p": best_p, "max_abs_date": best_d, "max_abs_pct": best_p, "gaps": gaps, "suspect": suspect, "basis": basis, "bmatch": bmatch}
def recompute_hist(tr, histdir=None):
    hd = Path(histdir) if histdir is not None else Path(HIST_DIR)
    a = analyze_hist(tr, hd)
    return {"rows": a["rows"], "dmin": a["dmin"], "dmax": a["dmax"], "dups": a["dups"], "nullc": a["nullc"], "zrows": a["zrows"], "rn": a["rn"], "mm": a["mm"]}
def norm_refetch_rows(raw_rows):
    out = []
    for r in raw_rows:
        td = r.get("tradeDate")
        if td is None:
            td = r.get("trade_date")
        if td is None and r.get("日期"):
            try:
                td = str(r.get("日期")).replace("-", "")
            except Exception:
                td = None
        c = r.get("close")
        if c is None:
            c = r.get("收盘")
        cp = r.get("changePct")
        if cp is None:
            cp = r.get("涨跌幅")
        out.append({"tradeDate": td, "close": c, "changePct": cp})
    return out
def analyze_refetch(tr, refetchdir):
    rp = Path(refetchdir) / (tr + "_raw.json")
    raw = json.loads(Path(rp).read_text(encoding="utf-8"))
    data = raw.get("data")
    if not isinstance(data, list):
        data = []
    nrows = norm_refetch_rows(data)
    n = len(nrows)
    dates = [x.get("tradeDate") for x in nrows]
    dmin = min(dates) if dates else ""
    dmax = max(dates) if dates else ""
    seen = set()
    dups = []
    for d in dates:
        if d in seen and d not in dups:
            dups.append(d)
        seen.add(d)
    dups = sorted(dups)
    ooo = 0
    for i in range(1, n):
        try:
            if dates[i] < dates[i - 1]:
                ooo += 1
        except Exception:
            continue
    _patr = re.compile(r"^\d{8}$")
    _badr = [d for d in dates if not (isinstance(d, str) and _patr.match(d))]
    date_fmt_bad = len(_badr)
    date_fmt_bad_dates = _badr[:5]
    nullc = sum(1 for x in nrows if x.get("close") is None)
    zrows = sorted([x.get("tradeDate") for x in nrows if x.get("close") is not None and float(x.get("close")) <= 0])
    rn = 0
    mm = 0
    md = 0.0
    for i in range(1, n):
        cp = nrows[i].get("changePct")
        if cp is None:
            continue
        try:
            prev = float(nrows[i - 1].get("close"))
            cur = float(nrows[i].get("close"))
            want = float(cp)
        except Exception:
            continue
        if prev == 0:
            continue
        rn += 1
        calc = (cur - prev) / prev * 100.0
        diff = abs(calc - want)
        if diff > md:
            md = diff
        if diff > 0.06:
            mm += 1
    flat5 = 0
    longest = 1 if n > 0 else 0
    cur = 1
    for i in range(1, n):
        a = nrows[i - 1].get("close")
        b = nrows[i].get("close")
        eq = False
        if a is not None and b is not None:
            try:
                eq = float(a) == float(b)
            except Exception:
                eq = False
        if eq:
            cur += 1
        else:
            if cur > longest:
                longest = cur
            if cur >= 5:
                flat5 += 1
            cur = 1
    if cur > longest:
        longest = cur
    if cur >= 5:
        flat5 += 1
    cp_null = sum(1 for x in nrows if x.get("changePct") is None)
    cp_valid_rate = round(1 - cp_null / n, 4) if n else 0.0
    close_valid_rate = round(1 - nullc / n, 4) if n else 0.0
    best_d = None
    best_p = 0.0
    for x in nrows:
        _cp = x.get("changePct")
        if _cp is None:
            continue
        try:
            _v = abs(float(_cp))
        except Exception:
            continue
        if _v > abs(best_p):
            best_p = float(_cp)
            best_d = x.get("tradeDate")
    gaps = []
    for i in range(1, n):
        try:
            import datetime as _dt2
            _dd = (_dt2.date(int(dates[i][0:4]), int(dates[i][4:6]), int(dates[i][6:8])) - _dt2.date(int(dates[i - 1][0:4]), int(dates[i - 1][4:6]), int(dates[i - 1][6:8]))).days
        except Exception:
            continue
        if _dd > 10:
            gaps.append({"from": dates[i - 1], "to": dates[i], "days": _dd, "calendar": "unknown"})
    _c0 = nrows[0].get("close") if n else None
    try:
        _ii = _c0 is not None and float(_c0) == float(int(float(_c0)))
    except Exception:
        _ii = False
    suspect = bool(n and dates[0] == "20040101" and _ii)
    if suspect:
        basis = "首行" + str(dates[0] if n else "") + " close=" + str(_c0) + "为整数基点，占位行嫌疑=True（依据：tradeDate==20040101且close为整数）"
    else:
        basis = "首行" + str(dates[0] if n else "") + " close=" + str(_c0) + "非整数，占位行嫌疑=False（依据：tradeDate==20040101且close为整数才判嫌疑）"
    return {"rows": n, "dmin": dmin, "dmax": dmax, "dups": dups, "dup_count": len(dups), "ooo": ooo, "date_fmt_bad": date_fmt_bad, "date_fmt_bad_dates": date_fmt_bad_dates, "nullc": nullc, "zrows": zrows, "cp_null": cp_null, "cp_valid_rate": cp_valid_rate, "close_valid_rate": close_valid_rate, "best_d": best_d, "best_p": best_p, "max_abs_date": best_d, "max_abs_pct": best_p, "rn": rn, "mm": mm, "md": round(float(md), 6), "flat5": flat5, "longest": longest, "gaps": gaps, "suspect": suspect, "basis": basis}
def build_expected(tr, recorded_extra=None):
    # 运行时从封板证据读取映射/覆盖/核验，不许按代码预设
    a = analyze_hist(tr, HIST_DIR)
    try:
        revdisk = json.loads(Path(REV_FILE).read_text(encoding="utf-8"))
    except Exception:
        revdisk = {}
    vd = revdisk.get(tr, {})
    # 3821封板：mapping_status与mapping_verified
    try:
        s21disk = json.loads(Path(S21).read_text(encoding="utf-8"))
    except Exception as ex:
        raise ValueError("sealed-3821-missing:" + type(ex).__name__)
    srec = None
    for _r in s21disk.get("records", []):
        if _r.get("tr_code") == tr:
            srec = _r
            break
    if srec is None:
        raise ValueError("sealed-3821-no-record:" + str(tr))
    try:
        _ms = srec.get("assessment", {}).get("status")
    except Exception:
        _ms = None
    try:
        _mv = srec.get("original_registration", {}).get("mapping_verified")
    except Exception:
        _mv = None
    if _ms is None or _mv is None:
        raise ValueError("sealed-3821-field-missing:" + str(tr))
    # 3820前事实：coverage按tr_quality匹配
    try:
        fask = json.loads(Path(FACTS_FILE).read_text(encoding="utf-8"))
    except Exception as ex:
        raise ValueError("facts-missing:" + type(ex).__name__)
    _cov_raw = None
    for _t in fask.get("tr_quality", []):
        if _t.get("tr_code") == tr:
            _cov_raw = _t.get("coverage_status")
            break
    if _cov_raw is None:
        raise ValueError("facts-no-record:" + str(tr))
    if _cov_raw == "verified":
        _cov = "known"
    elif _cov_raw == "unknown":
        _cov = "unknown"
    else:
        raise ValueError("facts-coverage-unknown-value:" + str(_cov_raw))
    has_defect = bool(len(a["zrows"]) > 0 or a["mm"] > 0)
    has_rev = bool(int(vd.get("close_diff_rows", 0)) > 0)
    if isinstance(recorded_extra, list):
        _extra = list(recorded_extra)
    else:
        _extra = list(recorded_extra) if recorded_extra else []
    return {"identity_ok": bool(a["bmatch"]), "source_level": "L3", "has_independent_cross": False, "mapping_status": _ms, "coverage": _cov, "mapping_verified": _mv, "has_data_defect": has_defect, "defect_reason": defect_reason_of(a["zrows"], a["mm"]), "has_revision": has_rev, "extra_reasons": _extra}
def run_checks(m, rep_text, csv_rows, src_rows, rev_rows, histdir=None, refetchdir=None):
    hd = Path(histdir) if histdir is not None else Path(HIST_DIR)
    rd = Path(refetchdir) if refetchdir is not None else Path(REF_DIR)
    passed = []
    failed = []
    def ok(cid):
        passed.append(cid)
    def bad(cid, short, detail=""):
        failed.append((cid, short, detail))
    recs = m.get("records", [])
    counts = m.get("counts", {})
    bytr = {}
    for r in recs:
        bytr[r.get("tr_code")] = r
    trs = [r.get("tr_code") for r in recs]
    if len(recs) == 12 and len(set(trs)) == 12 and set(trs) == set(EXP_TR):
        indep = True
        if bytr.get("H00012", {}).get("tr_code") == bytr.get("N00012", {}).get("tr_code"):
            indep = False
        if bytr.get("399997CNY02", {}).get("return_basis") == bytr.get("H20539", {}).get("return_basis") and bytr.get("399997CNY02", {}).get("price_code") == bytr.get("H20539", {}).get("price_code"):
            indep = False
        if indep:
            ok("C01")
        else:
            bad("C01", "merge-suspect")
    else:
        bad("C01", "candidate-set", "n=" + str(len(recs)))
    c02 = []
    for r in recs:
        f = r.get("file", {})
        p = Path(HIST_DIR) / f.get("name", "")
        if not p.exists():
            c02.append("missing:" + f.get("name", "?"))
        elif sha256_file(p) != f.get("sha256") or p.stat().st_size != f.get("bytes"):
            c02.append("sha-bytes:" + f.get("name", "?"))
    if not c02:
        ok("C02")
    else:
        bad("C02", "file-sha", ";".join(c02[:3]))
    c03 = []
    for r in recs:
        s = r.get("source", {})
        blob = json.dumps(s, ensure_ascii=False)
        if s.get("source_level") != "L3":
            c03.append(r.get("tr_code") + ":level=" + str(s.get("source_level")))
        if s.get("is_official") is not False:
            c03.append(r.get("tr_code") + ":official-not-false")
        if s.get("provider") != "akshare" or s.get("interface") != "stock_zh_index_hist_csindex":
            c03.append(r.get("tr_code") + ":provider-interface")
        if "csindex.com.cn" in blob or "cs.com.cn" in blob:
            c03.append(r.get("tr_code") + ":official-domain-spoof")
    if not c03:
        ok("C03")
    else:
        bad("C03", "source-level", ";".join(c03[:3]))
    h = bytr.get("H00012", {})
    nn = bytr.get("N00012", {})
    cny = bytr.get("399997CNY02", {})
    h25 = bytr.get("H20539", {})
    if h and nn and cny and h25 and h.get("tr_code") != nn.get("tr_code") and h.get("return_basis") != nn.get("return_basis") and cny.get("tr_code") != h25.get("tr_code") and cny.get("return_basis") != h25.get("return_basis"):
        ok("C04")
    else:
        bad("C04", "independence")
    c05 = []
    for r in recs:
        if r.get("return_basis") != EXP_BASIS.get(r.get("tr_code")):
            c05.append(r.get("tr_code") + "=" + str(r.get("return_basis")))
    if not c05:
        ok("C05")
    else:
        bad("C05", "basis-tamper", ";".join(c05[:3]))
    c06 = []
    for r in recs:
        p = r.get("publication", {})
        if p.get("publication_status") != "unknown":
            c06.append(r.get("tr_code") + "=" + str(p.get("publication_status")))
    if not c06:
        ok("C06")
    else:
        bad("C06", "pub-date", ";".join(c06[:3]))
    c07 = []
    for r in recs:
        tr = r.get("tr_code")
        ginp = r.get("grading_inputs", None)
        if not isinstance(ginp, dict) or "values" not in ginp or "provenance" not in ginp:
            c07.append(tr + ":grading_inputs-shape")
            continue
        vals = ginp.get("values")
        prov = ginp.get("provenance")
        if not isinstance(vals, dict) or not isinstance(prov, dict):
            c07.append(tr + ":values-shape")
            continue
        missing = [k for k in REQ_KEYS if k not in vals]
        if missing:
            c07.append(tr + ":missing-" + ",".join(missing))
            continue
        allowed = ["recomputed:raw_hist", "manifest:mapping", "manifest:source", "not_found:unknown"]
        _prov_bad = False
        for k in REQ_KEYS:
            if k not in prov or prov.get(k) not in allowed:
                c07.append(tr + ":provenance-" + k)
                _prov_bad = True
                break
        if _prov_bad:
            continue
        try:
            g2, rs2 = grade(vals)
        except Exception as ex:
            c07.append(tr + ":grade-fail:" + type(ex).__name__)
            continue
        if g2 != r.get("quality", {}).get("grade"):
            c07.append(tr + ":grade-mismatch-" + str(g2))
            continue
        if not r.get("quality", {}).get("reasons"):
            c07.append(tr + ":empty-reasons")
            continue
        try:
            expv = build_expected(tr, vals.get("extra_reasons"))
        except Exception as ex:
            c07.append(tr + ":expected-fail:" + type(ex).__name__)
            continue
        _key_bad = False
        for k in REQ_KEYS:
            if vals.get(k) != expv.get(k):
                c07.append(tr + ":input-" + k)
                _key_bad = True
                break
        if _key_bad:
            continue
        # 通用规则：重算reasons须被manifest记录reasons包含
        try:
            _ge, _rse = grade(expv)
        except Exception as ex:
            c07.append(tr + ":grade-exp-fail:" + type(ex).__name__)
            continue
        _recorded = r.get("quality", {}).get("reasons", [])
        if set(_rse) - set(_recorded):
            c07.append(tr + ":input-reasons")
            continue
    if not c07:
        ok("C07")
    else:
        bad("C07", "grade", ";".join(c07[:4]))
    c08 = []
    for r in recs:
        tr = r.get("tr_code")
        try:
            real = recompute_hist(tr, hd)
        except Exception as ex:
            c08.append(tr + ":recompute-fail:" + type(ex).__name__)
            continue
        d = r.get("data", {})
        rc = r.get("recompute", {})
        if d.get("rows") != real["rows"] or d.get("dmin") != real["dmin"] or d.get("dmax") != real["dmax"]:
            c08.append(tr + ":rows-range")
        if list(d.get("dup_dates", [])) != real["dups"] or d.get("null_close") != real["nullc"]:
            c08.append(tr + ":dup-null")
        if d.get("zero_or_neg_close") != len(real["zrows"]) or sorted(d.get("zero_rows", [])) != real["zrows"]:
            c08.append(tr + ":zero-neg")
        if rc.get("n") != real["rn"] or rc.get("mismatch_n") != real["mm"]:
            c08.append(tr + ":recompute-n-mm")
        if not isinstance(rc.get("mismatch_n"), int) or rc.get("n", 0) > d.get("rows", 0) - 1:
            c08.append(tr + ":recompute-bound")
    if not c08:
        ok("C08")
    else:
        bad("C08", "recompute", ";".join(c08[:3]))
    tally_m = {}
    for k in ["A", "B", "C", "D", "E"]:
        tally_m[k] = sum(1 for r in recs if r.get("mapping_status") == k)
    tally_q = {}
    for k in ["Q1", "Q2", "Q3", "Q4", "Q5"]:
        tally_q[k] = sum(1 for r in recs if r.get("quality", {}).get("grade") == k)
    mrep = re.search(r"A=(\d+),\s*B=(\d+),\s*C=(\d+),\s*D=(\d+),\s*E=(\d+)", rep_text or "")
    qrep = re.search(r"Q1=(\d+),\s*Q2=(\d+),\s*Q3=(\d+),\s*Q4=(\d+),\s*Q5=(\d+)", rep_text or "")
    c09 = []
    if mrep is None or qrep is None:
        c09.append("report-unparsed")
    else:
        rep_m = {"A": int(mrep.group(1)), "B": int(mrep.group(2)), "C": int(mrep.group(3)), "D": int(mrep.group(4)), "E": int(mrep.group(5))}
        rep_q = {"Q1": int(qrep.group(1)), "Q2": int(qrep.group(2)), "Q3": int(qrep.group(3)), "Q4": int(qrep.group(4)), "Q5": int(qrep.group(5))}
        for k in tally_m:
            if counts.get(k) != tally_m[k] or rep_m[k] != tally_m[k]:
                c09.append("map-" + k)
        for k in tally_q:
            if counts.get(k) != tally_q[k] or rep_q[k] != tally_q[k]:
                c09.append("q-" + k)
    if csv_rows is None:
        c09.append("csv-missing")
    else:
        if len(csv_rows) != 12 or set([x.get("tr_code") for x in csv_rows]) != set(EXP_TR):
            c09.append("csv-rows")
        else:
            cg = {}
            for k in tally_q:
                cg[k] = sum(1 for x in csv_rows if x.get("grade") == k)
            for k in tally_q:
                if cg[k] != tally_q[k]:
                    c09.append("csv-" + k)
    if not c09:
        ok("C09")
    else:
        bad("C09", "trio-counts", ";".join(c09[:4]))
    c10 = []
    dbp = ROOT / DB_REL
    if dbp.exists():
        actual = sha256_file(dbp)
        if actual != DB_SHA_EXPECTED:
            c10.append("db-sha-mismatch")
        prot = m.get("protection", {})
        if not (prot.get("db_sha_match") and prot.get("db_access") == "read_only_verify" and prot.get("db_sha_actual") == actual):
            c10.append("protection-db")
    else:
        c10.append("db-missing")
    if not c10:
        ok("C10")
    else:
        bad("C10", "db", ";".join(c10[:2]))
    c11 = []
    for key, sp in [("ref_3820", S20), ("ref_3821", S21)]:
        entry = m.get("sealed", {}).get(key, {})
        if not sp.exists():
            c11.append(key + ":sealed-missing")
        elif sha256_file(sp) != entry.get("sha256") or sp.stat().st_size != entry.get("bytes"):
            c11.append(key + ":sealed-changed")
    if not c11:
        ok("C11")
    else:
        bad("C11", "sealed", ";".join(c11[:2]))
    try:
        r = subprocess.run(["git", "status", "--porcelain", "--", "app", "tests", "data"], cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", timeout=60)
        if r.stdout.strip() == "":
            ok("C12")
        else:
            bad("C12", "worktree-dirty", r.stdout.strip()[:200])
    except Exception as ex:
        bad("C12", "git-fail:" + type(ex).__name__)
    try:
        t = (ROOT / SVC_REL).read_text(encoding="utf-8")
        g = {}
        for k in ["ready_for_backtest", "ready_for_formal_ranking", "benchmark_fully_reproducible"]:
            mm2 = re.search(re.escape(k) + r"[^A-Za-z_]{0,4}:\s*(True|False)", t)
            g[k] = mm2.group(1) if mm2 else "?"
        prot = m.get("protection", {})
        if g.get("ready_for_backtest") == "False" and g.get("ready_for_formal_ranking") == "False" and g.get("benchmark_fully_reproducible") == "False" and prot.get("gates_all_false") and prot.get("no_db_write") and prot.get("no_backtest") and prot.get("no_formal_ranking"):
            ok("C13")
        else:
            bad("C13", "gates", json.dumps(g, ensure_ascii=False))
    except Exception as ex:
        bad("C13", "service-read:" + type(ex).__name__)
    c14 = []
    for r in recs:
        cc = r.get("cross_check", {})
        if cc.get("methods") != ["basic_identity_match", "TRvsPrice_no_direct_compare", "factsheet_no_comparable_daily_close"]:
            c14.append(r.get("tr_code") + ":methods")
        res = cc.get("results", {})
        if res.get("tr_vs_price") != "not_compared_basis_mismatch" or "unavailable" not in str(res.get("factsheet")):
            c14.append(r.get("tr_code") + ":results")
        if r.get("source", {}).get("has_raw_http_archive") is not False:
            c14.append(r.get("tr_code") + ":second-source")
    if not c14:
        ok("C14")
    else:
        bad("C14", "crosscheck", ";".join(c14[:3]))
    c15 = []
    for r in recs:
        tr = r.get("tr_code")
        rf = r.get("refetch", {})
        rp = Path(rd) / rf.get("raw_name", "")
        mp2 = Path(rd) / rf.get("meta_name", "")
        if not rp.exists() or not mp2.exists():
            c15.append(tr + ":refetch-missing")
            continue
        if sha256_file(rp) != rf.get("sha256") or rp.stat().st_size != rf.get("bytes"):
            c15.append(tr + ":refetch-sha")
        if str(rf.get("dmax", "")) < "20261209":
            c15.append(tr + ":dmax=" + str(rf.get("dmax")))
        try:
            meta = json.loads(Path(mp2).read_text(encoding="utf-8"))
            if meta.get("rows") != rf.get("rows") or meta.get("dmax") != rf.get("dmax"):
                c15.append(tr + ":meta-mismatch")
        except Exception:
            c15.append(tr + ":meta-parse")
        # 独立入口：逐文件完整复算
        try:
            _ar = analyze_refetch(tr, rd)
            if not _ar or _ar.get("rows", 0) == 0 or not _ar.get("dmin") or not _ar.get("dmax"):
                c15.append(tr + ":entry-fail")
        except Exception:
            c15.append(tr + ":entry-fail")
    if not c15:
        ok("C15")
    else:
        bad("C15", "refetch", ";".join(c15[:3]))
    c16 = []
    try:
        revdisk = json.loads(Path(REV_FILE).read_text(encoding="utf-8"))
    except Exception:
        revdisk = {}
        c16.append("rev-file-missing")
    for r in recs:
        tr = r.get("tr_code")
        v = r.get("revision", {})
        vd = revdisk.get(tr, {})
        if v.get("row_diff") != 9 or vd.get("row_diff") != 9:
            c16.append(tr + ":delta=" + str(v.get("row_diff")))
        if v.get("close_diff_rows") != 0 or v.get("change_diff_rows") != 0 or v.get("changePct_diff_rows") != 0:
            c16.append(tr + ":diff-nonzero")
        if v.get("only_old_n") != 0:
            c16.append(tr + ":deleted")
    if rev_rows is not None:
        if len(rev_rows) != 12 or set([x.get("tr_code") for x in rev_rows]) != set(EXP_TR):
            c16.append("revcsv-rows")
        else:
            for x in rev_rows:
                if str(x.get("new_minus_old")) != "9" or str(x.get("close_diff_rows")) != "0":
                    c16.append(x.get("tr_code") + ":revcsv-vals")
                    break
    else:
        c16.append("revcsv-missing")
    if not c16:
        ok("C16")
    else:
        bad("C16", "revision", ";".join(c16[:3]))
    c17 = []
    try:
        probedisk = json.loads(Path(PROBE_FILE).read_text(encoding="utf-8"))
    except Exception:
        probedisk = {}
        c17.append("probe-file-missing")
    if probedisk.get("independent_source_available") is not False:
        c17.append("probe-avail")
    concl_txt = json.dumps(probedisk.get("conclusion", ""), ensure_ascii=False).lower()
    if "unavailable" not in concl_txt and "无可用" not in concl_txt:
        c17.append("probe-conclusion")
    ss = m.get("second_source", {})
    if ss.get("available") is not False or "unavailable" not in str(ss.get("conclusion", "")).lower():
        c17.append("manifest-second-source")
    if m.get("independent_source_available") is not False:
        c17.append("manifest-flag")
    if src_rows is not None:
        if len(src_rows) != 12 or set([x.get("tr_code") for x in src_rows]) != set(EXP_TR):
            c17.append("srccsv-rows")
        else:
            for x in src_rows:
                if str(x.get("source_b", "")) != "none" or "unavailable" not in str(x.get("source_b_status", "")).lower():
                    c17.append(x.get("tr_code") + ":srccsv-vals")
                    break
    else:
        c17.append("srccsv-missing")
    if not c17:
        ok("C17")
    else:
        bad("C17", "second-source", ";".join(c17[:3]))
    c18 = []
    if m.get("files_new") != []:
        c18.append("files_new-nonempty")
    if "复用既有归档" not in str(m.get("files_new_note", "")):
        c18.append("files_new-note")
    if counts.get("A") != 0 or counts.get("B") != 11 or counts.get("C") != 1:
        c18.append("map-tally")
    if counts.get("Q1") != 0 or counts.get("Q2") != 7 or counts.get("Q3") != 3 or counts.get("Q4") != 2 or counts.get("Q5") != 0:
        c18.append("q-tally")
    if m.get("phase") != "3B-8.2.2.1" or m.get("candidates_total") != 12:
        c18.append("phase-total")
    if not c18:
        ok("C18")
    else:
        bad("C18", "files-counts", ";".join(c18[:3]))
    c19 = []
    rfiles = m.get("refetch_files", None)
    if not isinstance(rfiles, list) or len(rfiles) != 12:
        c19.append("refetch_files-shape")
    else:
        byf = {}
        for e in rfiles:
            byf[e.get("tr_code")] = e
        if set(byf.keys()) != set(EXP_TR):
            c19.append("refetch_files-trset")
        else:
            for tr in EXP_TR:
                e = byf.get(tr, {})
                try:
                    real = analyze_refetch(tr, rd)
                except Exception as ex:
                    c19.append(tr + ":refetch-recompute-fail")
                    continue
                # 缺失字段一律失败
                _req = ["rows", "dmin", "dmax", "dup_count", "dup_dates", "ooo", "date_fmt_bad", "null_close", "zero_rows", "changepct_null", "changepct_valid_rate", "close_valid_rate", "max_abs_1d", "recompute_n", "recompute_mm", "max_abs_diff", "flat_runs", "longest_flat_run", "gaps", "first_row_suspect", "first_row_basis"]
                _miss = [k for k in _req if k not in e]
                if _miss:
                    c19.append(tr + ":missing-" + ",".join(_miss[:3]))
                    continue
                _bad = False
                if e.get("rows") != real["rows"]:
                    c19.append(tr + ":rows")
                    _bad = True
                if e.get("dmin") != real["dmin"] or e.get("dmax") != real["dmax"]:
                    c19.append(tr + ":range")
                    _bad = True
                if e.get("dup_count") != real["dup_count"]:
                    c19.append(tr + ":dup-count")
                    _bad = True
                try:
                    if sorted(e.get("dup_dates", [])) != sorted(real["dups"]):
                        c19.append(tr + ":dup-dates")
                        _bad = True
                except Exception:
                    c19.append(tr + ":dup-dates-err")
                    _bad = True
                if e.get("ooo") != real.get("ooo"):
                    c19.append(tr + ":ooo")
                    _bad = True
                if e.get("date_fmt_bad") != real.get("date_fmt_bad"):
                    c19.append(tr + ":date-fmt")
                    _bad = True
                else:
                    try:
                        if sorted(e.get("date_fmt_bad_dates", [])) != sorted(real.get("date_fmt_bad_dates", [])):
                            c19.append(tr + ":date-fmt-dates")
                            _bad = True
                    except Exception:
                        c19.append(tr + ":date-fmt-dates-err")
                        _bad = True
                if e.get("null_close") != real["nullc"]:
                    c19.append(tr + ":null")
                    _bad = True
                try:
                    if sorted(e.get("zero_rows", [])) != sorted(real["zrows"]):
                        c19.append(tr + ":zero")
                        _bad = True
                except Exception:
                    c19.append(tr + ":zero-err")
                    _bad = True
                if e.get("changepct_null") != real.get("cp_null"):
                    c19.append(tr + ":cp-null")
                    _bad = True
                if e.get("changepct_valid_rate") != real.get("cp_valid_rate"):
                    c19.append(tr + ":cp-rate")
                    _bad = True
                if e.get("close_valid_rate") != real.get("close_valid_rate"):
                    c19.append(tr + ":close-rate")
                    _bad = True
                try:
                    _mx = e.get("max_abs_1d", {})
                    if _mx.get("date") != real.get("best_d") or abs(float(_mx.get("pct", 999999)) - float(real.get("best_p", -999999))) > 1e-9:
                        c19.append(tr + ":maxabs")
                        _bad = True
                except Exception:
                    c19.append(tr + ":maxabs-err")
                    _bad = True
                if e.get("recompute_n") != real["rn"] or e.get("recompute_mm") != real["mm"]:
                    c19.append(tr + ":recompute-n-mm")
                    _bad = True
                try:
                    if abs(float(e.get("max_abs_diff", -1)) - float(real["md"])) > 1e-6:
                        c19.append(tr + ":maxdiff")
                        _bad = True
                except Exception:
                    c19.append(tr + ":maxdiff-err")
                    _bad = True
                if e.get("flat_runs") != real["flat5"] or e.get("longest_flat_run") != real["longest"]:
                    c19.append(tr + ":flat-longest")
                    _bad = True
                try:
                    _eg = e.get("gaps", [])
                    _rg = real.get("gaps", [])
                    _es = sorted([(g.get("from"), g.get("to"), g.get("days")) for g in _eg])
                    _rs = sorted([(g.get("from"), g.get("to"), g.get("days")) for g in _rg])
                    if _es != _rs:
                        c19.append(tr + ":gaps")
                        _bad = True
                except Exception:
                    c19.append(tr + ":gaps-err")
                    _bad = True
                if e.get("first_row_suspect") != real.get("suspect"):
                    c19.append(tr + ":suspect")
                    _bad = True
                _basis = str(e.get("first_row_basis", ""))
                if _basis != str(real.get("basis", "")):
                    c19.append(tr + ":basis")
                    _bad = True
                if not _basis or str(real.get("dmin", "")) not in _basis and str(e.get("dmin", "")) not in _basis:
                    # basis须含日期
                    if not _basis or "20040101" not in _basis and str(real.get("dmin", "")) not in _basis:
                        c19.append(tr + ":basis-date")
                        _bad = True
                _ = _bad
    if not c19:
        ok("C19")
    else:
        bad("C19", "refetch-recompute", ";".join(c19[:3]))
    c20 = []
    for r in recs:
        tr = r.get("tr_code")
        d = r.get("data", {})
        rows_n = d.get("rows", 0)
        cn = d.get("changepct_null", None)
        cv = d.get("changepct_valid_rate", None)
        clv = d.get("close_valid_rate", None)
        flat = d.get("flat_runs", None)
        longest = d.get("longest_flat_run", None)
        basis = d.get("first_row_basis", "")
        if not isinstance(cn, int) or not isinstance(rows_n, int) or rows_n <= 0:
            c20.append(tr + ":null-type")
            continue
        exp_cv = round(1 - cn / rows_n, 4)
        if cv != exp_cv:
            c20.append(tr + ":cp-rate")
        exp_clv = round(1 - d.get("null_close", 0) / rows_n, 4)
        if clv != exp_clv:
            c20.append(tr + ":close-rate")
        if not isinstance(flat, int) or not isinstance(longest, int):
            c20.append(tr + ":flat-type")
            continue
        if ((longest >= 5) != (flat > 0)) or (longest > rows_n):
            c20.append(tr + ":flat-self")
        try:
            realh = analyze_hist(tr, hd)
        except Exception:
            c20.append(tr + ":hist-recompute-fail")
            continue
        if longest != realh["longest"] or flat != realh["flat5"]:
            c20.append(tr + ":longest-mismatch")
        if d.get("max_abs_1d_pct", {}).get("date") != realh["best_d"] or abs(float(d.get("max_abs_1d_pct", {}).get("pct", 999)) - float(realh["best_p"])) > 1e-9:
            c20.append(tr + ":maxabs")
        if not basis or "20040101" not in str(basis):
            c20.append(tr + ":basis-empty")
        # 新增：ooo一致、date_fmt一致、gaps一致、suspect一致
        if d.get("out_of_order") != realh.get("ooo"):
            c20.append(tr + ":ooo")
        if d.get("date_fmt_bad") != realh.get("date_fmt_bad"):
            c20.append(tr + ":date-fmt")
        else:
            try:
                if sorted(d.get("date_fmt_bad_dates", [])) != sorted(realh.get("date_fmt_bad_dates", [])):
                    c20.append(tr + ":date-fmt-dates")
            except Exception:
                c20.append(tr + ":date-fmt-dates-err")
        try:
            _dg = d.get("gaps", [])
            _hg = realh.get("gaps", [])
            _ds = sorted([(g.get("from"), g.get("to"), g.get("days")) for g in _dg])
            _hs = sorted([(g.get("from"), g.get("to"), g.get("days")) for g in _hg])
            if _ds != _hs:
                c20.append(tr + ":gaps")
        except Exception:
            c20.append(tr + ":gaps-err")
        if d.get("first_row_suspect") != realh.get("suspect"):
            c20.append(tr + ":suspect")
        if str(realh.get("dmin", "")) not in str(basis) and "20040101" not in str(basis):
            c20.append(tr + ":basis-date")
    rfiles2 = m.get("refetch_files", [])
    byf2 = {}
    for e in rfiles2:
        byf2[e.get("tr_code")] = e
    for tr in EXP_TR:
        e = byf2.get(tr, {})
        if not e:
            continue
        try:
            realr = analyze_refetch(tr, rd)
        except Exception:
            c20.append(tr + ":refetch-recompute-fail")
            continue
        if e.get("longest_flat_run") != realr["longest"] or e.get("flat_runs") != realr["flat5"]:
            c20.append(tr + ":refetch-longest")
    if not c20:
        ok("C20")
    else:
        bad("C20", "extended", ";".join(c20[:3]))
    return passed, failed
def load_all(mp, rp, cp, sp, vp):
    m = json.loads(Path(mp).read_text(encoding="utf-8"))
    rep_text = Path(rp).read_text(encoding="utf-8") if Path(rp).exists() else ""
    csv_text = Path(cp).read_text(encoding="utf-8-sig") if Path(cp).exists() else ""
    rows = None
    if Path(cp).exists():
        with open(cp, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
    srows = None
    if Path(sp).exists():
        with open(sp, encoding="utf-8-sig", newline="") as f:
            srows = list(csv.DictReader(f))
    vrows = None
    if Path(vp).exists():
        with open(vp, encoding="utf-8-sig", newline="") as f:
            vrows = list(csv.DictReader(f))
    return m, rep_text, csv_text, rows, srows, vrows
def checks_only_run(mp, rp, cp, sp, vp, histdir=None, refetchdir=None):
    m, rep_text, csv_text, rows, srows, vrows = load_all(mp, rp, cp, sp, vp)
    passed, failed = run_checks(m, rep_text, rows, srows, vrows, histdir, refetchdir)
    for cid in passed:
        print("OK   " + cid)
    for cid, short, detail in failed:
        print("FAIL " + cid + " " + short + (" " + detail if detail else ""))
    print("PASS-N=" + str(len(passed)) + " FAIL-N=" + str(len(failed)))
    return passed, failed
def copy_hist_all(srcdir, dstdir):
    d = Path(dstdir)
    d.mkdir(parents=True, exist_ok=True)
    for tr in EXP_TR:
        s = Path(srcdir) / ("hist_" + tr + "_20040101_20261127.json")
        b = Path(srcdir) / ("basic_" + tr + ".json")
        shutil.copy(str(s), str(d / s.name))
        if b.exists():
            shutil.copy(str(b), str(d / b.name))
def copy_refetch_all(srcdir, dstdir):
    d = Path(dstdir)
    d.mkdir(parents=True, exist_ok=True)
    for tr in EXP_TR:
        for suf in ["_raw.json", "_meta.json"]:
            s = Path(srcdir) / (tr + suf)
            if s.exists():
                shutil.copy(str(s), str(d / s.name))
def neg_tests(m_orig, rep_text, csv_text):
    results = []
    base_tmp = Path(tempfile.mkdtemp(prefix="neg3822_", dir=tempfile.gettempdir()))
    rep_base = base_tmp / "report_base.md"
    rep_base.write_text(rep_text, encoding="utf-8", newline="\n")
    csv_base = base_tmp / "matrix_base.csv"
    csv_base.write_text(csv_text, encoding="utf-8", newline="\n")
    s_txt = (ROOT / "reports" / "evidence" / "phase3B8_2_2_1" / "phase3B8_2_2_1_source_comparison.csv").read_text(encoding="utf-8-sig") if (ROOT / "reports" / "evidence" / "phase3B8_2_2_1" / "phase3B8_2_2_1_source_comparison.csv").exists() else ""
    v_txt = (ROOT / "reports" / "evidence" / "phase3B8_2_2_1" / "phase3B8_2_2_1_revision_comparison.csv").read_text(encoding="utf-8-sig") if (ROOT / "reports" / "evidence" / "phase3B8_2_2_1" / "phase3B8_2_2_1_revision_comparison.csv").exists() else ""
    src_base = base_tmp / "source_base.csv"
    src_base.write_text(s_txt, encoding="utf-8", newline="\n")
    rev_base = base_tmp / "revision_base.csv"
    rev_base.write_text(v_txt, encoding="utf-8", newline="\n")
    def run_one(tag, inject, expected, mutate=None, histdir=None, refetchdir=None, note=""):
        d = copy.deepcopy(m_orig)
        extra = mutate(d) if mutate else ""
        if note:
            extra = (extra + ";" + note) if extra else note
        mp = base_tmp / ("manifest_" + tag + ".json")
        mp.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        cmd = [sys.executable, str(AUDIT / "verify_3822.py"), "--checks-only", "--manifest", str(mp), "--report", str(rep_base), "--csv", str(csv_base), "--srccsv", str(src_base), "--revcsv", str(rev_base)]
        if histdir is not None:
            cmd = cmd + ["--histdir", str(histdir)]
        if refetchdir is not None:
            cmd = cmd + ["--refetchdir", str(refetchdir)]
        r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8")
        fails = []
        for ln in (r.stdout or "").splitlines():
            mm3 = re.match(r"FAIL\s+(C\d\d)\b", ln)
            if mm3:
                fails.append(mm3.group(1))
        exp_set = set(expected)
        got_set = set(fails)
        missing = sorted(exp_set - got_set)
        extra_f = sorted(got_set - exp_set)
        verdict = (r.returncode != 0) and (len(missing) == 0) and (len(extra_f) == 0)
        print("[F" + tag + "] inject=" + inject)
        print("[F" + tag + "] expected=" + ",".join(expected) + " actual=" + ",".join(fails) + " rc=" + str(r.returncode) + " extra_n=" + str(len(extra_f)) + " verdict=" + ("OK" if verdict else "FAIL"))
        if extra:
            print("[F" + tag + "] " + extra)
        if extra_f:
            print("[F" + tag + "] extra-fails=" + ",".join(extra_f))
        results.append({"tag": tag, "inject": inject, "expected": expected, "actual": fails, "rc": r.returncode, "extra_n": len(extra_f), "verdict": bool(verdict), "recovered": True})
        return verdict
    def mu_f1(d):
        for r in d["records"]:
            if r["tr_code"] == "H00016":
                r["source"]["source_level"] = "L1"
        return "changed=H00016 L3->L1 orig=L3"
    def mu_f2(d):
        for r in d["records"]:
            if r["tr_code"] == "H00300":
                r["publication"]["publication_status"] = "2026-11-27"
        return "forged=H00300 publication date orig=unknown"
    def mu_f3(d):
        for r in d["records"]:
            if r["tr_code"] == "H00905":
                r["data"]["rows"] = int(r["data"]["rows"]) + 1
        return "changed=H00905 rows+1 orig-rows-checked"
    def mu_f6(d):
        for r in d["records"]:
            if r["tr_code"] == "H00016":
                r["return_basis"] = "net_total_return"
        return "changed=H00016 basis orig=gross_total_return"
    def mu_f7(d):
        for r in d["records"]:
            if r["tr_code"] == "H00300":
                r["cross_check"]["results"]["tr_vs_price"] = "compared_match"
        d["second_source"]["available"] = True
        d["second_source"]["conclusion"] = "available"
        d["independent_source_available"] = True
        return "forged=second source available orig=False"
    def mu_f12(d):
        for r in d["records"]:
            if r["tr_code"] == "H00300":
                r["grading_inputs"]["values"]["source_level"] = "L1"
        return "changed=H00300 grading source_level L3->L1 orig=L3"
    oks = []
    oks.append(run_one("1", "source L3->L1", ["C03"], mu_f1))
    oks.append(run_one("2", "forge publication date", ["C06"], mu_f2))
    oks.append(run_one("3", "tamper hist close point", ["C08"], mu_f3))
    hdir4 = base_tmp / "h4"
    copy_hist_all(HIST_DIR, hdir4)
    p4 = hdir4 / "hist_H00300_20040101_20261127.json"
    j4 = json.loads(p4.read_text(encoding="utf-8"))
    orig_n4 = len(j4["data"])
    # 选择changePct非空且绝对值<5的行作为复制源
    src_idx4 = None
    for _i, _r in enumerate(j4["data"]):
        _cp = _r.get("changePct")
        if _cp is not None:
            try:
                if abs(float(_cp)) < 5:
                    src_idx4 = _i
                    break
            except Exception:
                continue
    assert src_idx4 is not None, "F4 no suitable src row"
    # 邻居位置：取20号位日期，保持顺序不减插入其后
    dst_idx4 = 20
    if dst_idx4 >= len(j4["data"]) - 1:
        dst_idx4 = len(j4["data"]) - 2
    dup_row = dict(j4["data"][src_idx4])
    dup_row["tradeDate"] = j4["data"][dst_idx4]["tradeDate"]
    j4["data"].insert(dst_idx4 + 1, dup_row)
    p4.write_text(json.dumps(j4, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    chk4 = json.loads(p4.read_text(encoding="utf-8"))
    assert len(chk4["data"]) == orig_n4 + 1, "F4 inject not effective"
    assert chk4["data"][dst_idx4 + 1]["tradeDate"] == chk4["data"][dst_idx4]["tradeDate"], "F4 dup not real"
    # 顺序不减断言
    _dts4 = [r.get("tradeDate") for r in chk4["data"]]
    assert all(_dts4[i] <= _dts4[i + 1] for i in range(len(_dts4) - 1)), "F4 order broken"
    # 重算dup非空断言
    _seen4 = set()
    _dup4 = [d for d in _dts4 if d in _seen4 or _seen4.add(d)]
    assert len(set(_dup4)) > 0, "F4 recompute dup empty"
    oks.append(run_one("4", "inject dup date row file", ["C08"], None, histdir=hdir4, note="src_idx=" + str(src_idx4) + " src_cp=" + str(j4["data"][src_idx4].get("changePct")) + " dst_idx=" + str(dst_idx4) + " orig_n=" + str(orig_n4) + " new_n=" + str(len(chk4["data"])) + " dup=" + str(chk4["data"][dst_idx4]["tradeDate"]) + " reason=cp-nonempty-abs-lt5-order-kept"))
    hdir5 = base_tmp / "h5"
    copy_hist_all(HIST_DIR, hdir5)
    p5 = hdir5 / "hist_H00906_20040101_20261127.json"
    j5 = json.loads(p5.read_text(encoding="utf-8"))
    idx5 = 100
    orig_c5 = j5["data"][idx5]["close"]
    j5["data"][idx5]["close"] = -5.0
    p5.write_text(json.dumps(j5, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    chk5 = json.loads(p5.read_text(encoding="utf-8"))
    assert float(chk5["data"][idx5]["close"]) < 0, "F5 inject not effective"
    oks.append(run_one("5", "inject negative close file", ["C08"], None, histdir=hdir5, note="orig_close=" + str(orig_c5) + " new_close=-5.0 idx=" + str(idx5)))
    oks.append(run_one("6", "tamper change field", ["C05"], mu_f6))
    oks.append(run_one("7", "forge second source record", ["C14", "C17"], mu_f7))
    hdir8 = base_tmp / "h8"
    copy_hist_all(HIST_DIR, hdir8)
    p8 = hdir8 / "hist_H20184_20040101_20261127.json"
    j8 = json.loads(p8.read_text(encoding="utf-8"))
    zidx = None
    for i, rr in enumerate(j8["data"]):
        cc = rr.get("close")
        if cc is not None and float(cc) <= 0:
            # 确认是2013-06-28零点位
            if rr.get("tradeDate") == "20130628":
                zidx = i
                break
    if zidx is None:
        for i, rr in enumerate(j8["data"]):
            cc = rr.get("close")
            if cc is not None and float(cc) <= 0:
                zidx = i
                break
    assert zidx is not None, "F8 zero not found"
    assert j8["data"][zidx].get("tradeDate") == "20130628", "F8 not 2013-06-28"
    orig_zc = j8["data"][zidx]["close"]
    prev_c = j8["data"][zidx - 1]["close"] if zidx > 0 else 1000.0
    j8["data"][zidx]["close"] = float(prev_c)
    p8.write_text(json.dumps(j8, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    chk8 = json.loads(p8.read_text(encoding="utf-8"))
    assert float(chk8["data"][zidx]["close"]) == float(prev_c), "F8 fix not effective"
    assert chk8["data"][zidx].get("tradeDate") == "20130628", "F8 date moved"
    def mu_f8(d):
        for r in d["records"]:
            if r["tr_code"] == "H20184":
                r["grading_inputs"]["values"]["has_data_defect"] = False
        return "cleared=H20184 has_data_defect False orig=True; file zero fixed idx=" + str(zidx) + " orig_close=" + str(orig_zc) + " prev_close=" + str(prev_c) + " manifest grade/reasons/zero kept"
    # 预期以实际运行为准：含C07；若C08因zero_rows不一致触发则一并列入（确由注入引起）
    oks.append(run_one("8", "clear H20184 defect flag", ["C07", "C08"], mu_f8, histdir=hdir8))
    rdir9 = base_tmp / "r9"
    copy_refetch_all(REF_DIR, rdir9)
    p9 = rdir9 / "H00300_raw.json"
    j9 = json.loads(p9.read_text(encoding="utf-8"))
    idx9 = len(j9["data"]) - 100
    while idx9 < len(j9["data"]) and j9["data"][idx9].get("涨跌幅") is None:
        idx9 += 1
    if idx9 >= len(j9["data"]):
        idx9 = len(j9["data"]) - 100
    orig_c9 = j9["data"][idx9]["收盘"]
    j9["data"][idx9]["收盘"] = float(orig_c9) + 100.0
    p9.write_text(json.dumps(j9, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    chk9 = json.loads(p9.read_text(encoding="utf-8"))
    assert float(chk9["data"][idx9]["收盘"]) == float(orig_c9) + 100.0, "F9 inject not effective"
    def mu_f9(d):
        for r in d["records"]:
            if r["tr_code"] == "H00300":
                for e in d.get("refetch_files", []):
                    if e.get("tr_code") == "H00300":
                        e["sha256"] = sha256_file(p9)
                        e["bytes"] = p9.stat().st_size
                r["refetch"]["sha256"] = sha256_file(p9)
                r["refetch"]["bytes"] = p9.stat().st_size
        return "tampered=H00300 refetch close orig=" + str(orig_c9) + " synced-sha"
    oks.append(run_one("9", "tamper refetch close", ["C19"], mu_f9, refetchdir=rdir9))
    rdir10 = base_tmp / "r10"
    copy_refetch_all(REF_DIR, rdir10)
    p10 = rdir10 / "H00905_raw.json"
    j10 = json.loads(p10.read_text(encoding="utf-8"))
    cnt10 = sum(1 for rr in j10["data"] if rr.get("涨跌幅") is not None)
    for rr in j10["data"]:
        rr["涨跌幅"] = None
        rr["changePct"] = None
    p10.write_text(json.dumps(j10, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    chk10 = json.loads(p10.read_text(encoding="utf-8"))
    assert all(rr.get("涨跌幅") is None for rr in chk10["data"]), "F10 inject not effective"
    def mu_f10(d):
        for r in d["records"]:
            if r["tr_code"] == "H00905":
                for e in d.get("refetch_files", []):
                    if e.get("tr_code") == "H00905":
                        e["sha256"] = sha256_file(p10)
                        e["bytes"] = p10.stat().st_size
                r["refetch"]["sha256"] = sha256_file(p10)
                r["refetch"]["bytes"] = p10.stat().st_size
        return "nulled=H00905 changePct orig_n=" + str(cnt10) + " synced-sha"
    oks.append(run_one("10", "null refetch changePct", ["C19"], mu_f10, refetchdir=rdir10))
    rdir11 = base_tmp / "r11"
    copy_refetch_all(REF_DIR, rdir11)
    p11 = rdir11 / "H00922_raw.json"
    j11 = json.loads(p11.read_text(encoding="utf-8"))
    s11 = len(j11["data"]) - 10
    prev_v = float(j11["data"][s11 - 1]["收盘"])
    for k in range(10):
        j11["data"][s11 + k]["收盘"] = prev_v
        j11["data"][s11 + k]["close"] = prev_v
        j11["data"][s11 + k]["涨跌幅"] = 0.0
        j11["data"][s11 + k]["changePct"] = 0.0
    j11["data"][s11]["涨跌幅"] = 0.0
    j11["data"][s11]["changePct"] = 0.0
    p11.write_text(json.dumps(j11, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    chk11 = json.loads(p11.read_text(encoding="utf-8"))
    seg = [float(chk11["data"][s11 + k]["收盘"]) for k in range(10)]
    assert len(set(seg)) == 1, "F11 flat not effective"
    def mu_f11(d):
        for r in d["records"]:
            if r["tr_code"] == "H00922":
                for e in d.get("refetch_files", []):
                    if e.get("tr_code") == "H00922":
                        e["sha256"] = sha256_file(p11)
                        e["bytes"] = p11.stat().st_size
                r["refetch"]["sha256"] = sha256_file(p11)
                r["refetch"]["bytes"] = p11.stat().st_size
        return "flattened=H00922 10-rows same close=" + str(prev_v) + " synced-sha"
    # F11 genuine: flatten改动flat_runs/longest，C19全量比对新增flat-longest项确由注入引起，故expected扩展为C19+C20
    oks.append(run_one("11", "flatten refetch 10 rows", ["C19", "C20"], mu_f11, refetchdir=rdir11))
    oks.append(run_one("12", "grading source L1", ["C07"], mu_f12))
    # F13：temp refetch全量倒序
    rdir13 = base_tmp / "r13"
    copy_refetch_all(REF_DIR, rdir13)
    p13 = rdir13 / "H00300_raw.json"
    sha13_before = sha256_file(p13)
    j13 = json.loads(p13.read_text(encoding="utf-8"))
    _d13 = j13.get("data", [])
    assert len(_d13) > 2, "F13 empty"
    _first13 = _d13[0].get("tradeDate") or _d13[0].get("日期")
    _last13 = _d13[-1].get("tradeDate") or _d13[-1].get("日期")
    j13["data"] = list(reversed(_d13))
    p13.write_text(json.dumps(j13, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    chk13 = json.loads(p13.read_text(encoding="utf-8"))
    _nf13 = chk13["data"][0].get("tradeDate") or chk13["data"][0].get("日期")
    _nl13 = chk13["data"][-1].get("tradeDate") or chk13["data"][-1].get("日期")
    assert _nf13 == _last13 and _nl13 == _first13, "F13 reverse not effective"
    sha13_after = sha256_file(p13)
    def mu_f13(d):
        for r in d["records"]:
            if r["tr_code"] == "H00300":
                for e in d.get("refetch_files", []):
                    if e.get("tr_code") == "H00300":
                        e["sha256"] = sha13_after
                        e["bytes"] = p13.stat().st_size
                r["refetch"]["sha256"] = sha13_after
                r["refetch"]["bytes"] = p13.stat().st_size
        return "reversed=H00300 full data reversed first=" + str(_first13) + " last=" + str(_last13) + " sha_before=" + sha13_before + " sha_after=" + sha13_after + " short=" + sha13_before[:12] + "->" + sha13_after[:12] + " synced-sha"
    oks.append(run_one("13", "temp refetch full reverse", ["C19"], mu_f13, refetchdir=rdir13, note="file=H00300_raw.json sha_before=" + sha13_before + " sha_after=" + sha13_after))
    # F14：temp refetch changePct全置空
    rdir14 = base_tmp / "r14"
    copy_refetch_all(REF_DIR, rdir14)
    p14 = rdir14 / "H00905_raw.json"
    sha14_before = sha256_file(p14)
    j14 = json.loads(p14.read_text(encoding="utf-8"))
    for _rr in j14["data"]:
        _rr["涨跌幅"] = None
        _rr["changePct"] = None
    p14.write_text(json.dumps(j14, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    chk14 = json.loads(p14.read_text(encoding="utf-8"))
    _n14 = len(chk14["data"])
    _null14 = sum(1 for _rr in chk14["data"] if (_rr.get("涨跌幅") is None and _rr.get("changePct") is None))
    assert _null14 == _n14, "F14 null not effective"
    sha14_after = sha256_file(p14)
    def mu_f14(d):
        for r in d["records"]:
            if r["tr_code"] == "H00905":
                for e in d.get("refetch_files", []):
                    if e.get("tr_code") == "H00905":
                        e["sha256"] = sha14_after
                        e["bytes"] = p14.stat().st_size
                r["refetch"]["sha256"] = sha14_after
                r["refetch"]["bytes"] = p14.stat().st_size
        return "nulled=H00905 all changePct None cp_null=" + str(_null14) + " rows=" + str(_n14) + " sha_before=" + sha14_before + " sha_after=" + sha14_after + " short=" + sha14_before[:12] + "->" + sha14_after[:12] + " synced-sha"
    oks.append(run_one("14", "temp refetch changePct all null", ["C19"], mu_f14, refetchdir=rdir14, note="file=H00905_raw.json sha_before=" + sha14_before + " sha_after=" + sha14_after))
    # F15：temp refetch异常涨幅（close改10倍）
    rdir15 = base_tmp / "r15"
    copy_refetch_all(REF_DIR, rdir15)
    p15 = rdir15 / "H00906_raw.json"
    sha15_before = sha256_file(p15)
    j15 = json.loads(p15.read_text(encoding="utf-8"))
    idx15 = None
    for _i, _rr in enumerate(j15["data"]):
        _cp = _rr.get("涨跌幅")
        if _cp is None:
            _cp = _rr.get("changePct")
        if _cp is not None and len(j15["data"]) > _i + 1 and _i > len(j15["data"]) // 3 and _i < len(j15["data"]) - 5:
            idx15 = _i
            break
    assert idx15 is not None, "F15 no suitable row"
    _orig_c15 = float(j15["data"][idx15].get("收盘") if j15["data"][idx15].get("收盘") is not None else j15["data"][idx15].get("close"))
    j15["data"][idx15]["收盘"] = _orig_c15 * 10.0
    # 同步close字段若存在
    if "close" in j15["data"][idx15]:
        j15["data"][idx15]["close"] = _orig_c15 * 10.0
    p15.write_text(json.dumps(j15, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    chk15 = json.loads(p15.read_text(encoding="utf-8"))
    _new_c15 = float(chk15["data"][idx15].get("收盘") if chk15["data"][idx15].get("收盘") is not None else chk15["data"][idx15].get("close"))
    assert abs(_new_c15 - _orig_c15 * 10.0) < 1e-9, "F15 inject not effective"
    # 重算maxdiff变大断言
    _real15_before = analyze_refetch("H00906", REF_DIR)
    _real15_after = analyze_refetch("H00906", rdir15)
    assert float(_real15_after["md"]) > float(_real15_before["md"]), "F15 maxdiff not larger"
    sha15_after = sha256_file(p15)
    def mu_f15(d):
        for r in d["records"]:
            if r["tr_code"] == "H00906":
                for e in d.get("refetch_files", []):
                    if e.get("tr_code") == "H00906":
                        e["sha256"] = sha15_after
                        e["bytes"] = p15.stat().st_size
                r["refetch"]["sha256"] = sha15_after
                r["refetch"]["bytes"] = p15.stat().st_size
        return "blowup=H00906 idx=" + str(idx15) + " orig_close=" + str(_orig_c15) + " new_close=" + str(_new_c15) + " md_before=" + str(_real15_before["md"]) + " md_after=" + str(_real15_after["md"]) + " sha_before=" + sha15_before + " sha_after=" + sha15_after + " short=" + sha15_before[:12] + "->" + sha15_after[:12] + " synced-sha"
    oks.append(run_one("15", "temp refetch close x10", ["C19"], mu_f15, refetchdir=rdir15, note="file=H00906_raw.json sha_before=" + sha15_before + " sha_after=" + sha15_after))
    # F16：temp refetch首行占位篡改
    rdir16 = base_tmp / "r16"
    copy_refetch_all(REF_DIR, rdir16)
    p16 = rdir16 / "H00922_raw.json"
    sha16_before = sha256_file(p16)
    j16 = json.loads(p16.read_text(encoding="utf-8"))
    _n16 = norm_refetch_rows(j16.get("data", []))
    _c016 = _n16[0].get("close") if _n16 else None
    assert _c016 is not None and float(_c016) == float(int(float(_c016))), "F16 first not int"
    # 首行close整数+0.5
    if j16["data"][0].get("收盘") is not None:
        j16["data"][0]["收盘"] = float(j16["data"][0]["收盘"]) + 0.5
    elif j16["data"][0].get("close") is not None:
        j16["data"][0]["close"] = float(j16["data"][0]["close"]) + 0.5
    else:
        raise AssertionError("F16 no close field")
    p16.write_text(json.dumps(j16, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    chk16 = json.loads(p16.read_text(encoding="utf-8"))
    _chk16 = norm_refetch_rows(chk16.get("data", []))
    assert abs(float(_chk16[0].get("close")) - (float(_c016) + 0.5)) < 1e-9, "F16 inject not effective"
    sha16_after = sha256_file(p16)
    def mu_f16(d):
        for r in d["records"]:
            if r["tr_code"] == "H00922":
                for e in d.get("refetch_files", []):
                    if e.get("tr_code") == "H00922":
                        e["sha256"] = sha16_after
                        e["bytes"] = p16.stat().st_size
                r["refetch"]["sha256"] = sha16_after
                r["refetch"]["bytes"] = p16.stat().st_size
        return "suspect_flip=H00922 first_close " + str(_c016) + "->" + str(float(_c016) + 0.5) + " True->False sha_before=" + sha16_before + " sha_after=" + sha16_after + " short=" + sha16_before[:12] + "->" + sha16_after[:12] + " synced-sha"
    oks.append(run_one("16", "temp refetch first-row suspect flip", ["C19"], mu_f16, refetchdir=rdir16, note="file=H00922_raw.json sha_before=" + sha16_before + " sha_after=" + sha16_after))
    shutil.rmtree(base_tmp, ignore_errors=True)
    return results, all(oks)
def main():
    mp = pick_arg("--manifest", DEF_M)
    rp = pick_arg("--report", DEF_R)
    cp = pick_arg("--csv", DEF_C)
    sp = pick_arg("--srccsv", DEF_S)
    vp = pick_arg("--revcsv", DEF_V)
    hd = pick_arg("--histdir", HIST_DIR)
    rd = pick_arg("--refetchdir", REF_DIR)
    only = "--checks-only" in sys.argv
    m, rep_text, csv_text, rows, srows, vrows = load_all(mp, rp, cp, sp, vp)
    passed, failed = run_checks(m, rep_text, rows, srows, vrows, hd, rd)
    for cid in passed:
        print("OK   " + cid)
    for cid, short, detail in failed:
        print("FAIL " + cid + " " + short + (" " + detail if detail else ""))
    print("PASS-N=" + str(len(passed)) + " FAIL-N=" + str(len(failed)))
    if only:
        sys.exit(0 if not failed else 1)
    results, neg_ok = neg_tests(m, rep_text, csv_text)
    print("NEG-PASS=" + str(sum(1 for x in results if x["verdict"])) + " NEG-FAIL=" + str(sum(1 for x in results if not x["verdict"])))
    m2, rep2, csv2, rows2, srows2, vrows2 = load_all(mp, rp, cp, sp, vp)
    p2, f2 = run_checks(m2, rep2, rows2, srows2, vrows2, HIST_DIR, REF_DIR)
    print("BASELINE-RERUN PASS-N=" + str(len(p2)) + " FAIL-N=" + str(len(f2)))
    print("recover=baseline-rerun done tmp-cleaned")
    total_ok = (not failed) and neg_ok and (not f2)
    print("FINAL: " + ("PASS" if total_ok else "FAIL"))
    sys.exit(0 if total_ok else 1)
if __name__ == "__main__":
    main()
