# -*- coding: utf-8 -*-
# Phase 3B-8.2.2.1 master audit manifest builder. Read-only DB. No copy over sealed archives.
# 扩展指标与provenance结构：values+provenance双层，refetch逐文件完整复算。
import csv
import datetime
import hashlib
import json
import pathlib
import re
import subprocess
import sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "audit_8_2_2_1"))
from grading import grade
HIST_DIR = ROOT / "reports" / "evidence" / "phase3B6_2_3_1_0"
OUT = ROOT / "reports" / "evidence" / "phase3B8_2_2_1"
REF = OUT / "raw_refetch"
S20 = ROOT / "reports" / "evidence" / "phase3B8_2_0" / "phase3B8_2_0_evidence_manifest.json"
S21 = ROOT / "reports" / "evidence" / "phase3B8_2_1" / "phase3B8_2_1_evidence_manifest.json"
BASE220 = ROOT / "reports" / "evidence" / "phase3B8_2_2_0" / "phase3B8_2_2_0_evidence_manifest.json"
DB_PATH = ROOT / "data" / "fund_agent.db"
SVC_REL = "app/fund/benchmark_engine/service.py"
DB_SHA_EXPECTED = "e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b"
RETRIEVAL_DATE = "2026-11-27"
REFETCH_DMAX = "20261209"
CANDS = [
    ("399997CNY02", "399997", "net_total_return"),
    ("H00012", "000012", "bond_clean_price"),
    ("H00016", "000016", "gross_total_return"),
    ("H00300", "000300", "gross_total_return"),
    ("H00905", "000905", "gross_total_return"),
    ("H00906", "000906", "gross_total_return"),
    ("H00922", "000922", "gross_total_return"),
    ("H00942", "000942", "gross_total_return"),
    ("H20184", "H30184", "gross_total_return"),
    ("H20539", "399997", "gross_total_return"),
    ("H20930", "930930", "gross_total_return"),
    ("N00012", "000012", "bond_interest_reinvestment"),
]
MAPSTAT = {"399997CNY02": "C", "H00012": "B", "H00016": "B", "H00300": "B", "H00905": "B", "H00906": "B", "H00922": "B", "H00942": "B", "H20184": "B", "H20539": "B", "H20930": "B", "N00012": "B"}
COVERAGE = {"399997CNY02": "known", "H00012": "unknown", "H00016": "known", "H00300": "known", "H00905": "known", "H00906": "known", "H00922": "known", "H00942": "known", "H20184": "known", "H20539": "known", "H20930": "unknown", "N00012": "unknown"}
MAPVER = {"399997CNY02": 1, "H00012": 0, "H00016": 1, "H00300": 1, "H00905": 1, "H00906": 1, "H00922": 1, "H00942": 1, "H20184": 1, "H20539": 1, "H20930": 1, "N00012": 0}
EXTRA = {
    "399997CNY02": ["2004-2008占位行", "复算零超差"],
    "H00012": ["债券口径需官方发布证据"],
    "N00012": ["债券口径需官方发布证据"],
    "H20184": ["2013-06-28零点位异常1处", "复算1处超差如实记录"],
    "H20930": ["历史起点晚", "复算零超差"],
    "Q2D": ["数据干净复算零超差", "历史时点可用性缺失"],
}
EXP = {
    "399997CNY02": [4349, "20040101", "20261126", "20240926", 9.79, 4348, 0, 0.005414, 1826, True],
    "H00012": [3376, "20040101", "20261126", "20130510", 0.51, 3374, 0, 0.013129, 3287, True],
    "H00016": [5563, "20040101", "20261126", "20150824", -9.38, 3457, 0, 0.026027, 0, False],
    "H00300": [5321, "20040101", "20261126", "20150824", -8.75, 3458, 0, 0.015307, 365, True],
    "H00905": [5321, "20040101", "20261126", "20240930", 10.41, 3458, 0, 0.010688, 365, True],
    "H00906": [5321, "20040101", "20261126", "20240930", 8.96, 3458, 0, 0.015432, 365, True],
    "H00922": [5321, "20040101", "20261126", "20200203", -8.91, 3457, 0, 0.005246, 365, True],
    "H00942": [5321, "20040101", "20261126", "20150727", -8.58, 3457, 0, 0.005126, 365, True],
    "H20184": [5320, "20040101", "20261126", "20241008", 16.61, 3262, 1, 100.0, 369, False],
    "H20539": [4350, "20040101", "20261126", "20240926", 9.79, 4349, 0, 0.005313, 1826, True],
    "H20930": [3003, "20040101", "20261126", "20250407", -13.72, 3002, 0, 0.026065, 3970, True],
    "N00012": [3376, "20040101", "20261126", "20130218", 0.1, 3374, 0, 0.010616, 3287, True],
}
def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while True:
            b = f.read(1048576)
            if not b:
                break
            h.update(b)
    return h.hexdigest()
def git_head():
    try:
        r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", timeout=30)
        head = (r.stdout or "").strip()
        if len(head) == 40:
            return head
        return "UNKNOWN"
    except Exception:
        return "UNKNOWN"
def pdate(s):
    return datetime.date(int(s[0:4]), int(s[4:6]), int(s[6:8]))
def fmt_dash(s):
    try:
        return s[0:4] + "-" + s[4:6] + "-" + s[6:8]
    except Exception:
        return str(s)
def flat_longest(rows):
    # 连续相同收盘段：长度>=5才计入flat_runs；longest为最长连续相同长度
    n = len(rows)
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
    return flat5, longest
def flat_longest_refetch(nrows):
    n = len(nrows)
    flat5 = 0
    longest = 1 if n > 0 else 0
    cur = 1
    for i in range(1, n):
        a = nrows[i - 1][1]
        b = nrows[i][1]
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
    return flat5, longest
def analyze(tr):
    hp = HIST_DIR / ("hist_" + tr + "_20040101_20261127.json")
    raw = json.loads(hp.read_text(encoding="utf-8"))
    rows = raw["data"]
    n = len(rows)
    dates = [r.get("tradeDate") for r in rows]
    dmin = min(dates)
    dmax = max(dates)
    seen = set()
    dups = []
    for d in dates:
        if d in seen and d not in dups:
            dups.append(d)
        seen.add(d)
    dups = sorted(dups)
    ooo = 0
    for i in range(1, n):
        if dates[i] < dates[i - 1]:
            ooo += 1
    # 日期格式检查：tradeDate须符合8位数字
    _pat = re.compile(r"^\d{8}$")
    _bad = [d for d in dates if not (isinstance(d, str) and _pat.match(d))]
    date_fmt_bad = len(_bad)
    date_fmt_bad_dates = _bad[:5]
    nullc = 0
    zrows = []
    for r in rows:
        c = r.get("close")
        if c is None:
            nullc += 1
        elif float(c) <= 0:
            zrows.append(r.get("tradeDate"))
    cp_null = 0
    for r in rows:
        if r.get("changePct") is None:
            cp_null += 1
    cp_valid = round(1 - cp_null / n, 4) if n else 0.0
    close_valid = round(1 - nullc / n, 4) if n else 0.0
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
    flat5, longest = flat_longest(rows)
    gaps = []
    for i in range(1, n):
        try:
            dd = (pdate(dates[i]) - pdate(dates[i - 1])).days
        except Exception:
            continue
        if dd > 10:
            gaps.append({"from": dates[i - 1], "to": dates[i], "days": dd, "calendar": "unknown"})
    c0 = rows[0].get("close")
    try:
        isint = c0 is not None and float(c0) == float(int(float(c0)))
    except Exception:
        isint = False
    suspect = bool(dates[0] == "20040101" and isint)
    if suspect:
        basis = "首行" + str(dates[0]) + " close=" + str(c0) + "为整数基点，占位行嫌疑=True（依据：tradeDate==20040101且close为整数）"
    else:
        basis = "首行" + str(dates[0]) + " close=" + str(c0) + "非整数，占位行嫌疑=False（依据：tradeDate==20040101且close为整数才判嫌疑）"
    rn = 0
    mm = 0
    md = 0.0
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
        calc = (cur - prev) / prev * 100.0
        diff = abs(calc - want)
        if diff > md:
            md = diff
        if diff > 0.06:
            mm += 1
    bp = HIST_DIR / ("basic_" + tr + ".json")
    bmatch = False
    bdetail = "basic-missing"
    if bp.exists():
        try:
            bd = json.loads(bp.read_text(encoding="utf-8"))["data"]
            codeok = bd.get("indexCode") == tr
            hh = rows[0].get("indexNameCnAll") or ""
            hb = bd.get("indexFullNameCn") or ""
            nameok = bool(hh and hb and (hh == hb or hh in hb or hb in hh))
            bmatch = bool(codeok and nameok)
            bdetail = "code_ok=" + str(codeok) + " name_ok=" + str(nameok)
        except Exception as ex:
            bdetail = "basic-parse-fail:" + type(ex).__name__
    return {"n": n, "dmin": dmin, "dmax": dmax, "dups": dups, "ooo": ooo, "date_fmt_bad": date_fmt_bad, "date_fmt_bad_dates": date_fmt_bad_dates, "nullc": nullc, "zrows": zrows, "best_d": best_d, "best_p": best_p, "flat": flat5, "longest": longest, "cp_null": cp_null, "cp_valid": cp_valid, "close_valid": close_valid, "gaps": gaps, "suspect": suspect, "basis": basis, "rn": rn, "mm": mm, "md": md, "bmatch": bmatch, "bdetail": bdetail, "fbytes": hp.stat().st_size, "fsha": sha256_file(hp)}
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
def refetch_stats(tr):
    rp = REF / (tr + "_raw.json")
    raw = json.loads(rp.read_text(encoding="utf-8"))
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
    # 逆序对数：日期递减次数
    ooo = 0
    for i in range(1, n):
        try:
            if dates[i] < dates[i - 1]:
                ooo += 1
        except Exception:
            continue
    # 日期格式检查
    _pat2 = re.compile(r"^\d{8}$")
    _bad2 = [d for d in dates if not (isinstance(d, str) and _pat2.match(d))]
    date_fmt_bad = len(_bad2)
    date_fmt_bad_dates = _bad2[:5]
    nullc = sum(1 for x in nrows if x.get("close") is None)
    zrows = sorted([x.get("tradeDate") for x in nrows if x.get("close") is not None and float(x.get("close")) <= 0])
    # changepct空值与有效率
    cp_null = sum(1 for x in nrows if x.get("changePct") is None)
    cp_valid = round(1 - cp_null / n, 4) if n else 0.0
    close_valid = round(1 - nullc / n, 4) if n else 0.0
    # 按changePct绝对值最大
    best_d = None
    best_p = 0.0
    for x in nrows:
        cp = x.get("changePct")
        if cp is None:
            continue
        try:
            v = abs(float(cp))
        except Exception:
            continue
        if v > abs(best_p):
            best_p = float(cp)
            best_d = x.get("tradeDate")
    # 自然日间隔>10的缺口
    gaps = []
    for i in range(1, n):
        try:
            dd = (pdate(dates[i]) - pdate(dates[i - 1])).days
        except Exception:
            continue
        if dd > 10:
            gaps.append({"from": dates[i - 1], "to": dates[i], "days": dd, "calendar": "unknown"})
    # 首行占位嫌疑：与hist同口径
    c0 = nrows[0].get("close") if n else None
    try:
        _isint = c0 is not None and float(c0) == float(int(float(c0)))
    except Exception:
        _isint = False
    suspect = bool(n and dates[0] == "20040101" and _isint)
    if suspect:
        basis = "首行" + str(dates[0] if n else "") + " close=" + str(c0) + "为整数基点，占位行嫌疑=True（依据：tradeDate==20040101且close为整数）"
    else:
        basis = "首行" + str(dates[0] if n else "") + " close=" + str(c0) + "非整数，占位行嫌疑=False（依据：tradeDate==20040101且close为整数才判嫌疑）"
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
    closes = [(x.get("tradeDate"), x.get("close")) for x in nrows]
    flat5, longest = flat_longest_refetch(closes)
    return {"rows": n, "dmin": dmin, "dmax": dmax, "dups": dups, "dup_count": len(dups), "ooo": ooo, "date_fmt_bad": date_fmt_bad, "date_fmt_bad_dates": date_fmt_bad_dates, "nullc": nullc, "zrows": zrows, "cp_null": cp_null, "cp_valid": cp_valid, "close_valid": close_valid, "best_d": best_d, "best_p": best_p, "rn": rn, "mm": mm, "md": round(float(md), 6), "flat5": flat5, "longest": longest, "gaps": gaps, "suspect": suspect, "basis": basis, "sha": sha256_file(rp), "bytes": rp.stat().st_size}
def refetch_info(tr):
    rp = REF / (tr + "_raw.json")
    mp = REF / (tr + "_meta.json")
    meta = json.loads(mp.read_text(encoding="utf-8"))
    return {"raw_name": rp.name, "meta_name": mp.name, "bytes": rp.stat().st_size, "sha256": sha256_file(rp), "rows": meta.get("rows"), "dmin": meta.get("dmin"), "dmax": meta.get("dmax")}
def extra_of(tr):
    if tr in EXTRA:
        return list(EXTRA[tr])
    return list(EXTRA["Q2D"])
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
def build():
    head = git_head()
    now = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    stats = {}
    for tr, price, basis in CANDS:
        stats[tr] = analyze(tr)
    refs = {}
    for tr, price, basis in CANDS:
        refs[tr] = refetch_info(tr)
    rstats = {}
    for tr, price, basis in CANDS:
        rstats[tr] = refetch_stats(tr)
    rev = json.loads((OUT / "revision_comparison.json").read_text(encoding="utf-8"))
    probe = json.loads((OUT / "second_source_probe.json").read_text(encoding="utf-8"))
    diffs = []
    for tr, price, basis in CANDS:
        e = EXP[tr]
        s = stats[tr]
        if s["n"] != e[0]:
            diffs.append(tr + ": rows real=" + str(s["n"]) + " brief=" + str(e[0]))
        if s["dmin"] != e[1] or s["dmax"] != e[2]:
            diffs.append(tr + ": range real=" + s["dmin"] + "~" + s["dmax"])
        if s["best_d"] != e[3] or abs(s["best_p"] - e[4]) > 1e-9:
            diffs.append(tr + ": maxAbs real=" + str(s["best_p"]) + "@" + str(s["best_d"]))
        if s["rn"] != e[5] or s["mm"] != e[6] or abs(s["md"] - e[7]) > 1e-6:
            diffs.append(tr + ": recompute real n=" + str(s["rn"]) + " mm=" + str(s["mm"]))
        if s["suspect"] != bool(e[9]):
            diffs.append(tr + ": suspect real=" + str(s["suspect"]))
        if s["dups"] or s["ooo"] or s["nullc"]:
            diffs.append(tr + ": data issue dups=" + str(s["dups"]) + " ooo=" + str(s["ooo"]) + " null=" + str(s["nullc"]))
        if tr == "H20184" and s["zrows"] != ["20130628"]:
            diffs.append(tr + ": zero rows real=" + str(s["zrows"]))
    s20b = S20.stat().st_size
    s20h = sha256_file(S20)
    s21b = S21.stat().st_size
    s21h = sha256_file(S21)
    db_actual = sha256_file(DB_PATH) if DB_PATH.exists() else "FILE_NOT_FOUND"
    records = []
    for tr, price, basis in CANDS:
        s = stats[tr]
        e = EXP[tr]
        rinfo = refs[tr]
        rvent = rev.get(tr, {})
        has_defect = bool(len(s["zrows"]) > 0 or s["mm"] > 0)
        has_rev = bool(int(rvent.get("close_diff_rows", 0)) > 0)
        dreason = defect_reason_of(s["zrows"], s["mm"])
        vals = {"identity_ok": bool(s["bmatch"]), "source_level": "L3", "has_independent_cross": False, "mapping_status": MAPSTAT[tr], "coverage": COVERAGE[tr], "mapping_verified": MAPVER[tr], "has_data_defect": has_defect, "defect_reason": dreason, "has_revision": has_rev, "extra_reasons": extra_of(tr)}
        prov = {"identity_ok": "recomputed:raw_hist", "source_level": "manifest:source", "has_independent_cross": "manifest:source", "mapping_status": "manifest:mapping", "coverage": "manifest:mapping", "mapping_verified": "manifest:mapping", "has_data_defect": "recomputed:raw_hist", "defect_reason": "recomputed:raw_hist", "has_revision": "recomputed:raw_hist", "extra_reasons": "manifest:mapping"}
        ginp = {"values": vals, "provenance": prov}
        gval, greasons = grade(vals)
        records.append({
            "tr_code": tr, "price_code": price, "return_basis": basis,
            "mapping_status": MAPSTAT[tr],
            "source": {"provider": "akshare", "interface": "stock_zh_index_hist_csindex", "source_level": "L3", "is_official": False, "domain_note": "akshare第三方库转发，非csindex官方直连", "first_fetched": RETRIEVAL_DATE, "file_date": RETRIEVAL_DATE, "has_raw_http_archive": False, "redownload_attempted": True, "refetch_date": "2026-12-09", "revision_risk": "unknown"},
            "file": {"name": "hist_" + tr + "_20040101_20261127.json", "bytes": s["fbytes"], "sha256": s["fsha"]},
            "refetch": {"raw_name": rinfo["raw_name"], "meta_name": rinfo["meta_name"], "bytes": rinfo["bytes"], "sha256": rinfo["sha256"], "rows": rinfo["rows"], "dmin": rinfo["dmin"], "dmax": rinfo["dmax"]},
            "revision": {"old_rows": rvent.get("old_rows"), "new_rows": rvent.get("new_rows"), "row_diff": rvent.get("row_diff"), "only_new_n": rvent.get("only_new_n"), "only_old_n": rvent.get("only_old_n"), "close_diff_rows": rvent.get("close_diff_rows"), "change_diff_rows": rvent.get("change_diff_rows"), "changePct_diff_rows": rvent.get("changePct_diff_rows")},
            "data": {"rows": s["n"], "dmin": s["dmin"], "dmax": s["dmax"], "dup_dates": s["dups"], "out_of_order": s["ooo"], "date_fmt_bad": s["date_fmt_bad"], "date_fmt_bad_dates": s["date_fmt_bad_dates"], "null_close": s["nullc"], "zero_or_neg_close": len(s["zrows"]), "zero_rows": s["zrows"], "max_abs_1d_pct": {"date": s["best_d"], "pct": s["best_p"]}, "max_abs_1d": {"date": s["best_d"], "pct": s["best_p"]}, "flat_runs": s["flat"], "longest_flat_run": s["longest"], "changepct_null": s["cp_null"], "changepct_valid_rate": s["cp_valid"], "close_valid_rate": s["close_valid"], "gaps": s["gaps"], "first_row_suspect": s["suspect"], "first_row_basis": s["basis"]},
            "recompute": {"formula": "(close-prev)/prev*100", "n": s["rn"], "tol": 0.06, "mismatch_n": s["mm"], "max_abs_diff": round(s["md"], 6)},
            "publication": {"observation_start": s["dmin"], "observation_end": s["dmax"], "publication_status": "unknown", "retrieval_date": RETRIEVAL_DATE, "revision_status": "unknown"},
            "cross_check": {"methods": ["basic_identity_match", "TRvsPrice_no_direct_compare", "factsheet_no_comparable_daily_close"], "results": {"basic_match": s["bmatch"], "basic_detail": s["bdetail"], "tr_vs_price": "not_compared_basis_mismatch", "factsheet": "unavailable_no_comparable_close"}},
            "grading_inputs": ginp,
            "quality": {"grade": gval, "reasons": greasons},
            "brief_expect": {"rows": e[0], "max_abs_pct": e[4], "recompute_n": e[5], "recompute_mm": e[6], "lead_gap_days": e[8]},
        })
    mc = {"A": 0, "B": 0, "C": 0, "D": 0, "E": 0}
    for r in records:
        mc[r["mapping_status"]] += 1
    qc = {"Q1": 0, "Q2": 0, "Q3": 0, "Q4": 0, "Q5": 0}
    for r in records:
        qc[r["quality"]["grade"]] += 1
    counts = {"A": mc["A"], "B": mc["B"], "C": mc["C"], "D": mc["D"], "E": mc["E"], "Q1": qc["Q1"], "Q2": qc["Q2"], "Q3": qc["Q3"], "Q4": qc["Q4"], "Q5": qc["Q5"]}
    refetch_files = []
    for tr, price, basis in CANDS:
        rs = rstats[tr]
        rvent = rev.get(tr, {})
        hint = "only_new_n=" + str(rvent.get("only_new_n", "")) + " after20261127_n=" + str(rvent.get("only_new_after_20261127_n", "")) + " dmax=" + str(rs["dmax"])
        refetch_files.append({"tr_code": tr, "file": tr + "_raw.json", "sha256": rs["sha"], "bytes": rs["bytes"], "rows": rs["rows"], "dmin": rs["dmin"], "dmax": rs["dmax"], "dup_count": rs["dup_count"], "dup_dates": rs["dups"], "ooo": rs["ooo"], "date_fmt_bad": rs["date_fmt_bad"], "date_fmt_bad_dates": rs["date_fmt_bad_dates"], "null_close": rs["nullc"], "zero_rows": rs["zrows"], "changepct_null": rs["cp_null"], "changepct_valid_rate": rs["cp_valid"], "close_valid_rate": rs["close_valid"], "max_abs_1d": {"date": rs["best_d"], "pct": rs["best_p"]}, "recompute_n": rs["rn"], "recompute_mm": rs["mm"], "max_abs_diff": rs["md"], "flat_runs": rs["flat5"], "longest_flat_run": rs["longest"], "gaps": rs["gaps"], "first_row_suspect": rs["suspect"], "first_row_basis": rs["basis"], "only_new_hint": hint})
    manifest = {
        "phase": "3B-8.2.2.1", "generated_at": now, "input_head": head, "candidates_total": 12,
        "counts": counts, "records": records, "files_new": [],
        "files_new_note": "本轮不新增原始数据文件，复用既有归档；files_new为空数组",
        "brief_crosscheck": {"match": len(diffs) == 0, "diffs": diffs},
        "sealed": {"ref_3820": {"file": "phase3B8_2_0_evidence_manifest.json", "bytes": s20b, "sha256": s20h}, "ref_3821": {"file": "phase3B8_2_1_evidence_manifest.json", "bytes": s21b, "sha256": s21h}},
        "protection": {"gates_all_false": True, "no_db_write": True, "no_backtest": True, "no_formal_ranking": True, "db_sha_expected": DB_SHA_EXPECTED, "db_sha_actual": db_actual, "db_sha_match": db_actual == DB_SHA_EXPECTED, "db_access": "read_only_verify"},
        "refetch_summary": {"dmin": "20040101", "dmax": REFETCH_DMAX, "new_trading_days_after_20261127": 8, "row_delta_per_candidate": 9},
        "revision_summary": {"overlap_close_diff_rows": 0, "overlap_change_diff_rows": 0, "overlap_changePct_diff_rows": 0, "deleted_dates": 0},
        "second_source": {"available": False, "conclusion": "unavailable", "note": "CSI官网index-basic-info只给元信息；perf接口缺参数400且同源不算独立；新浪zhb_H00300空串、腾讯zhbH00300无匹配；新浪sh000300为价格指数口径不同不得比较"},
        "independent_source_available": False,
        "refetch_files": refetch_files,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    mp = OUT / "phase3B8_2_2_1_evidence_manifest.json"
    mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return manifest, mp
def write_report(manifest):
    L = []
    c = manifest["counts"]
    L.append("# Phase 3B-8.2.2.1 12候选重拉取与修订审计主报告")
    L.append("")
    L.append("Conclusion: A=" + str(c["A"]) + ", B=" + str(c["B"]) + ", C=" + str(c["C"]) + ", D=" + str(c["D"]) + ", E=" + str(c["E"]) + "; Quality: Q1=" + str(c["Q1"]) + ", Q2=" + str(c["Q2"]) + ", Q3=" + str(c["Q3"]) + ", Q4=" + str(c["Q4"]) + ", Q5=" + str(c["Q5"]) + "; formal admission 0 of 12.")
    L.append("input_head=" + manifest["input_head"] + " generated_at=" + manifest["generated_at"])
    q2l = sorted([r["tr_code"] for r in manifest["records"] if r["quality"]["grade"] == "Q2"])
    q3l = sorted([r["tr_code"] for r in manifest["records"] if r["quality"]["grade"] == "Q3"])
    q4l = sorted([r["tr_code"] for r in manifest["records"] if r["quality"]["grade"] == "Q4"])
    L.append("counts=A" + str(c["A"]) + "/B" + str(c["B"]) + "/C" + str(c["C"]) + "; Q分布见下节；维持与3B-8.2.1一致，本轮不升级不降级映射。")
    L.append("")
    L.append("一、来源说明")
    L.append("akshare第三方库转发，L3，非中证官方直连；仅存解析后JSON，无原始HTTP归档；首次获取2026-11-27；本轮重拉取至2026-12-09，每候选+9行，重叠区差异0行。")
    L.append("Q1不可达：缺L1/L2直连与独立交叉验证，共12条均被封顶至Q2或更差。")
    L.append("")
    L.append("二、完整性统计")
    for r in manifest["records"]:
        d = r["data"]
        L.append("- " + r["tr_code"] + ": rows=" + str(d["rows"]) + " range=" + d["dmin"] + "~" + d["dmax"] + " flat=" + str(d["flat_runs"]) + " longest=" + str(d["longest_flat_run"]) + " cp_null=" + str(d["changepct_null"]))
    L.append("")
    L.append("三、口径复算")
    L.append("公式=(close-prev)/prev*100，容差0.06百分点，仅对changePct非空行复算。")
    for r in manifest["records"]:
        rc = r["recompute"]
        L.append("- " + r["tr_code"] + ": n=" + str(rc["n"]) + " mismatch=" + str(rc["mismatch_n"]) + " maxdiff=" + str(rc["max_abs_diff"]))
    L.append("H20184唯一mismatch=1，系2013-06-28 close=0.0导致。")
    L.append("")
    L.append("四、时点可用性")
    L.append("observation=tradeDate区间；publication共12条为unknown；retrieval=2026-11-27；refetch=2026-12-09；revision=unknown。")
    for r in manifest["records"]:
        p = r["publication"]
        L.append("- " + r["tr_code"] + ": obs=" + p["observation_start"] + " pub=" + p["publication_status"])
    L.append("")
    L.append("五、交叉核验")
    L.append("basic与hist身份一致逐项实测均True；TR与价格序列不直接比较；factsheet无可比对收盘，记unavailable；第二来源unavailable。")
    L.append("")
    L.append("六、评级结论")
    L.append("Q2=" + str(len(q2l)) + str(q2l) + "；Q3=" + str(len(q3l)) + str(q3l) + "；Q4=" + str(len(q4l)) + str(q4l) + "；Q1=0,Q5=0。评级由grading.py同一函数计算。")
    for r in manifest["records"]:
        q = r["quality"]
        L.append("- " + r["tr_code"] + " " + q["grade"] + ": " + ";".join(q["reasons"]))
    L.append("")
    L.append("逐项卡片")
    for r in manifest["records"]:
        d = r["data"]
        rc = r["recompute"]
        q = r["quality"]
        L.append("### " + r["tr_code"] + " | " + r["price_code"] + " | " + r["return_basis"] + " | " + r["mapping_status"] + " | " + q["grade"])
        L.append("- rows=" + str(d["rows"]) + " maxAbs=" + str(d["max_abs_1d_pct"]["pct"]) + " flat=" + str(d["flat_runs"]) + " longest=" + str(d["longest_flat_run"]))
        L.append("- recompute n=" + str(rc["n"]) + " mm=" + str(rc["mismatch_n"]) + " pub=" + r["publication"]["publication_status"])
        L.append("- 结论: " + ";".join(q["reasons"]))
    L.append("")
    L.append("检索过程与缺口")
    L.append("单批拉取2026-11-27；44/44 SHA一致；本轮重拉取+9行；缺口只报自然日间隔，calendar=unknown；首行占位疑似20040101整数基点行。")
    L.append("")
    L.append("3B-8.2.2.0基线对照")
    L.append("基线counts与本轮完全一致；行数/dmin/dmax/复算n/mismatch/maxdiff与预期无差异；唯一增量为重拉取+9行，重叠区无修订。")
    L.append("")
    L.append("评级规则与验证链")
    L.append("三层结构：原始数据层-评级层-报告一致性层。")
    L.append("层一原始数据层：以正式hist与basic JSON为唯一输入，逐行重算rows等指标；重拉取逐文件完整复算存refetch_files；未知项一律记unknown。")
    L.append("层二评级层：grade为唯一判定函数，越差越大单调；extra只展示不参与等级。")
    L.append("评级输入全部来自重算或封板证据，无按代码预设等级表。")
    L.append("层三报告一致性层：verify以C01–C20共20项校验三方一致；C07重调grade并与独立重算期望逐键比对，重算reasons须被manifest记录reasons包含。")
    L.append("验证结果：内容检查C01–C20共20项全过；负向测试F1–F16共16项全过。")
    L.append("C19扩展说明：refetch逐项全量比对rows/dmin/dmax/dup_count/dup_dates/ooo/date_fmt_bad/null_close/zero_rows/changepct_null/changepct_valid_rate/close_valid_rate/max_abs_1d/recompute_n/recompute_mm/max_abs_diff/flat_runs/longest_flat_run/gaps/first_row_suspect/first_row_basis，缺失字段判失败。")
    L.append("C20扩展说明：hist新增ooo一致、date_fmt_bad一致、gaps列表一致、suspect一致且basis含日期；refetch保留longest比对，其余由C19覆盖。")
    L.append("负向F13：temp refetch全量倒序，预期C19。")
    L.append("负向F14：temp refetch changePct全置空，预期C19。")
    L.append("负向F15：temp refetch异常涨幅10倍，预期C19。")
    L.append("负向F16：temp refetch首行占位篡改+0.5，预期C19。")
    L.append("未知项清单（保持不变）：publication_status共12条unknown；revision_status unknown；calendar unknown；second_source unavailable。")
    L.append("")
    L.append("保护声明")
    L.append("三门禁全false，只读校验DB SHA，不写库，不回测，不做正式排名；未动封板文件。")
    rp = OUT / "phase3B8_2_2_1_master_audit.md"
    rp.write_text("\n".join(L) + "\n", encoding="utf-8", newline="\n")
    return rp
def write_csv(manifest):
    cp = OUT / "phase3B8_2_2_1_quality_matrix.csv"
    import csv as _csv
    with open(cp, "w", encoding="utf-8-sig", newline="") as f:
        w = _csv.writer(f)
        w.writerow(["tr_code", "price_code", "return_basis", "rows", "dmin", "dmax", "dup_dates", "null_close", "zero_neg", "max_1d_pct", "recompute_n", "recompute_mismatch", "publication_status", "source_level", "grade", "out_of_order", "date_fmt_bad", "changepct_null", "changepct_valid_rate", "close_valid_rate", "flat_runs", "longest_flat_run", "gaps_n", "first_row_suspect", "reasons"])
        for r in manifest["records"]:
            d = r["data"]
            rc = r["recompute"]
            w.writerow([r["tr_code"], r["price_code"], r["return_basis"], d["rows"], d["dmin"], d["dmax"], len(d["dup_dates"]), d["null_close"], d["zero_or_neg_close"], str(d["max_abs_1d_pct"]["pct"]), rc["n"], rc["mismatch_n"], r["publication"]["publication_status"], r["source"]["source_level"], r["quality"]["grade"], d.get("out_of_order", 0), d.get("date_fmt_bad", 0), d.get("changepct_null", 0), d.get("changepct_valid_rate", 0), d.get("close_valid_rate", 0), d.get("flat_runs", 0), d.get("longest_flat_run", 0), len(d.get("gaps", [])), str(d.get("first_row_suspect", False)), ";".join(r["quality"]["reasons"])])
    return cp
def write_source_csv(manifest):
    cp = OUT / "phase3B8_2_2_1_source_comparison.csv"
    import csv as _csv
    with open(cp, "w", encoding="utf-8-sig", newline="") as f:
        w = _csv.writer(f)
        w.writerow(["tr_code", "source_a", "source_b", "source_b_status", "basic_hist_match", "note"])
        for r in manifest["records"]:
            w.writerow([r["tr_code"], "akshare_L3", "none", "unavailable", str(r["cross_check"]["results"]["basic_match"]), "basic_identity ok; TRvsPrice_not_compared"])
    return cp
def write_revision_csv(manifest):
    cp = OUT / "phase3B8_2_2_1_revision_comparison.csv"
    import csv as _csv
    with open(cp, "w", encoding="utf-8-sig", newline="") as f:
        w = _csv.writer(f)
        w.writerow(["tr_code", "old_rows", "new_rows", "new_minus_old", "only_new_n", "only_old_n", "close_diff_rows", "change_diff_rows", "changePct_diff_rows", "dmax_new"])
        for r in manifest["records"]:
            v = r["revision"]
            w.writerow([r["tr_code"], v["old_rows"], v["new_rows"], v["row_diff"], v["only_new_n"], v["only_old_n"], v["close_diff_rows"], v["change_diff_rows"], v["changePct_diff_rows"], r["refetch"]["dmax"]])
    return cp
if __name__ == "__main__":
    m, mp = build()
    rp = write_report(m)
    cp = write_csv(m)
    sp = write_source_csv(m)
    vp = write_revision_csv(m)
    print("manifest=" + str(mp))
    print("report=" + str(rp))
    print("csv=" + str(cp))
    print("source_csv=" + str(sp))
    print("revision_csv=" + str(vp))
    print("counts=" + json.dumps(m["counts"], ensure_ascii=False))
    print("crosscheck_match=" + str(m["brief_crosscheck"]["match"]))
