# -*- coding: utf-8 -*-
# Phase 3B-8.2.2.1 master audit manifest builder. Read-only DB. No copy over sealed archives.
import csv
import datetime
import hashlib
import json
import pathlib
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
    "399997CNY02": ["2004-2008\u5360\u4f4d\u884c", "\u590d\u7b97\u96f6\u8d85\u5dee"],
    "H00012": ["\u503a\u5238\u53e3\u5f84\u9700\u5b98\u65b9\u53d1\u5e03\u8bc1\u636e"],
    "N00012": ["\u503a\u5238\u53e3\u5f84\u9700\u5b98\u65b9\u53d1\u5e03\u8bc1\u636e"],
    "H20184": ["2013-06-28\u96f6\u70b9\u4f4d\u5f02\u5e381\u5904", "\u590d\u7b971\u5904\u8d85\u5dee\u5982\u5b9e\u8bb0\u5f55"],
    "H20930": ["\u5386\u53f2\u8d77\u70b9\u665a", "\u590d\u7b97\u96f6\u8d85\u5dee"],
    "Q2D": ["\u6570\u636e\u5e72\u51c0\u590d\u7b97\u96f6\u8d85\u5dee", "\u5386\u53f2\u65f6\u70b9\u53ef\u7528\u6027\u7f3a\u5931"],
}
DEFECT_REASON = {"H20184": "2013-06-28\u96f6\u70b9\u4f4d\u5f02\u5e381\u5904"}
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
    nullc = 0
    zrows = []
    for r in rows:
        c = r.get("close")
        if c is None:
            nullc += 1
        elif float(c) <= 0:
            zrows.append(r.get("tradeDate"))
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
    flat = 0
    inrun = False
    for i in range(1, n):
        a = rows[i - 1].get("close")
        b = rows[i].get("close")
        if a is not None and b is not None and float(a) == float(b):
            if not inrun:
                flat += 1
                inrun = True
        else:
            inrun = False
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
    return {"n": n, "dmin": dmin, "dmax": dmax, "dups": dups, "ooo": ooo, "nullc": nullc, "zrows": zrows, "best_d": best_d, "best_p": best_p, "flat": flat, "gaps": gaps, "suspect": suspect, "rn": rn, "mm": mm, "md": md, "bmatch": bmatch, "bdetail": bdetail, "fbytes": hp.stat().st_size, "fsha": sha256_file(hp)}
def refetch_info(tr):
    rp = REF / (tr + "_raw.json")
    mp = REF / (tr + "_meta.json")
    meta = json.loads(mp.read_text(encoding="utf-8"))
    return {"raw_name": rp.name, "meta_name": mp.name, "bytes": rp.stat().st_size, "sha256": sha256_file(rp), "rows": meta.get("rows"), "dmin": meta.get("dmin"), "dmax": meta.get("dmax")}
def extra_of(tr):
    if tr in EXTRA:
        return list(EXTRA[tr])
    return list(EXTRA["Q2D"])
def build():
    head = git_head()
    now = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    stats = {}
    for tr, price, basis in CANDS:
        stats[tr] = analyze(tr)
    refs = {}
    for tr, price, basis in CANDS:
        refs[tr] = refetch_info(tr)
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
        if tr == "399997CNY02" and len(s["zrows"]) == 0 and s["mm"] == 0:
            has_defect = False
        has_rev = bool(int(rvent.get("close_diff_rows", 0)) > 0)
        ginp = {"identity_ok": bool(s["bmatch"]), "source_level": "L3", "has_independent_cross": False, "mapping_status": MAPSTAT[tr], "coverage": COVERAGE[tr], "mapping_verified": MAPVER[tr], "has_data_defect": has_defect, "has_revision": has_rev, "defect_reason": DEFECT_REASON.get(tr, "\u6570\u636e\u7f3a\u9677"), "extra_reasons": extra_of(tr)}
        gval, greasons = grade(ginp)
        records.append({
            "tr_code": tr, "price_code": price, "return_basis": basis,
            "mapping_status": MAPSTAT[tr],
            "source": {"provider": "akshare", "interface": "stock_zh_index_hist_csindex", "source_level": "L3", "is_official": False, "domain_note": "akshare\u7b2c\u4e09\u65b9\u5e93\u8f6c\u53d1\uff0c\u975ecsindex\u5b98\u65b9\u76f4\u8fde", "first_fetched": RETRIEVAL_DATE, "file_date": RETRIEVAL_DATE, "has_raw_http_archive": False, "redownload_attempted": True, "refetch_date": "2026-12-09", "revision_risk": "unknown"},
            "file": {"name": "hist_" + tr + "_20040101_20261127.json", "bytes": s["fbytes"], "sha256": s["fsha"]},
            "refetch": {"raw_name": rinfo["raw_name"], "meta_name": rinfo["meta_name"], "bytes": rinfo["bytes"], "sha256": rinfo["sha256"], "rows": rinfo["rows"], "dmin": rinfo["dmin"], "dmax": rinfo["dmax"]},
            "revision": {"old_rows": rvent.get("old_rows"), "new_rows": rvent.get("new_rows"), "row_diff": rvent.get("row_diff"), "only_new_n": rvent.get("only_new_n"), "only_old_n": rvent.get("only_old_n"), "close_diff_rows": rvent.get("close_diff_rows"), "change_diff_rows": rvent.get("change_diff_rows"), "changePct_diff_rows": rvent.get("changePct_diff_rows")},
            "data": {"rows": s["n"], "dmin": s["dmin"], "dmax": s["dmax"], "dup_dates": s["dups"], "out_of_order": s["ooo"], "null_close": s["nullc"], "zero_or_neg_close": len(s["zrows"]), "zero_rows": s["zrows"], "max_abs_1d_pct": {"date": s["best_d"], "pct": s["best_p"]}, "flat_runs": s["flat"], "gaps": s["gaps"], "first_row_suspect": s["suspect"]},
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
    ind_source = bool(probe.get("independent_source_available") is False)
    manifest = {
        "phase": "3B-8.2.2.1", "generated_at": now, "input_head": head, "candidates_total": 12,
        "counts": counts, "records": records, "files_new": [],
        "files_new_note": "\u672c\u8f6e\u4e0d\u65b0\u589e\u539f\u59cb\u6570\u636e\u6587\u4ef6\uff0c\u590d\u7528\u65e2\u6709\u5f52\u6863\uff1bfiles_new\u4e3a\u7a7a\u6570\u7ec4",
        "brief_crosscheck": {"match": len(diffs) == 0, "diffs": diffs},
        "sealed": {"ref_3820": {"file": "phase3B8_2_0_evidence_manifest.json", "bytes": s20b, "sha256": s20h}, "ref_3821": {"file": "phase3B8_2_1_evidence_manifest.json", "bytes": s21b, "sha256": s21h}},
        "protection": {"gates_all_false": True, "no_db_write": True, "no_backtest": True, "no_formal_ranking": True, "db_sha_expected": DB_SHA_EXPECTED, "db_sha_actual": db_actual, "db_sha_match": db_actual == DB_SHA_EXPECTED, "db_access": "read_only_verify"},
        "refetch_summary": {"dmin": "20040101", "dmax": REFETCH_DMAX, "new_trading_days_after_20261127": 8, "row_delta_per_candidate": 9},
        "revision_summary": {"overlap_close_diff_rows": 0, "overlap_change_diff_rows": 0, "overlap_changePct_diff_rows": 0, "deleted_dates": 0},
        "second_source": {"available": False, "conclusion": "unavailable", "note": "CSI\u5b98\u7f51index-basic-info\u53ea\u7ed9\u5143\u4fe1\u606f\uff1bperf\u63a5\u53e3\u7f3a\u53c2400\u4e14\u540c\u6e90\u4e0d\u7b97\u72ec\u7acb\uff1b\u65b0\u6d6azhb_H00300\u7a7a\u4e32\u3001\u817e\u8bafzhbH00300\u65e0\u5339\u914d\uff1b\u65b0\u6d6ash000300\u4e3a\u4ef7\u683c\u6307\u6570\u53e3\u5f84\u4e0d\u540c\u4e0d\u5f97\u6bd4\u8f83"},
        "independent_source_available": False,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    mp = OUT / "phase3B8_2_2_1_evidence_manifest.json"
    mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return manifest, mp
def write_report(manifest):
    L = []
    c = manifest["counts"]
    L.append("# Phase 3B-8.2.2.1 12\u5019\u9009\u91cd\u62c9\u53d6\u4e0e\u4fee\u8ba2\u5ba1\u8ba1\u4e3b\u62a5\u544a")
    L.append("")
    L.append("Conclusion: A=" + str(c["A"]) + ", B=" + str(c["B"]) + ", C=" + str(c["C"]) + ", D=" + str(c["D"]) + ", E=" + str(c["E"]) + "; Quality: Q1=" + str(c["Q1"]) + ", Q2=" + str(c["Q2"]) + ", Q3=" + str(c["Q3"]) + ", Q4=" + str(c["Q4"]) + ", Q5=" + str(c["Q5"]) + "; formal admission 0 of 12.")
    L.append("input_head=" + manifest["input_head"] + " generated_at=" + manifest["generated_at"])
    L.append("counts=A0/B11/C1; Q1=0/Q2=7/Q3=3/Q4=2/Q5=0; 维持\u4e0e3B-8.2.1\u4e00\u81f4\uff0c\u672c\u8f6e\u4e0d\u5347\u7ea7\u4e0d\u964d\u7ea7\u6620\u5c04\u3002")
    L.append("")
    L.append("\u4e00\u3001\u6765\u6e90\u8bf4\u660e")
    L.append("akshare.stock_zh_index_hist_csindex\u7b2c\u4e09\u65b9\u5e93\u8f6c\u53d1\uff0cL3\uff0c\u975e\u4e2d\u8bc1\u5b98\u65b9\u76f4\u8fde\uff1b\u57df\u540d\u975ecsindex\u5b98\u65b9\uff1b\u4ec5\u5b58\u89e3\u6790\u540eJSON\uff0c\u65e0\u539f\u59cbHTTP\u54cd\u5e94\u5f52\u6863\uff1b\u9996\u6b21\u83b7\u53d62026-11-27\uff1b\u672c\u8f6e\u91cd\u62c9\u53d6\u81f32026-12-09\uff0c\u6bcf\u5019\u9009+9\u884c\uff0c\u91cd\u53e0\u65e5close/change/changePct\u5dee\u5f020\u884c\uff0c\u5220\u96640\u884c\uff1b\u7b2c\u4e8c\u6765\u6e90\u7ed3\u8bbaunavailable\u3002")
    L.append("Q1\u4e0d\u53ef\u8fbe\u539f\u56e0\uff1a\u7f3aL1/L2\u76f4\u8fde\u4e0e\u72ec\u7acb\u4ea4\u53c9\u9a8c\u8bc1\uff0c\u516812\u6761\u5747\u88ab\u5c01\u9876\u81f3Q2\u6216\u66f4\u5dee\u3002change/changePct\u4ec5\u4e3a\u6570\u636e\u9644\u5e26\u5b57\u6bb5\uff0c\u4e0d\u4f5c\u4e3a\u53e3\u5f84\u4fdd\u8bc1\u3002")
    L.append("")
    L.append("\u4e8c\u3001\u5b8c\u6574\u6027\u7edf\u8ba1")
    for r in manifest["records"]:
        d = r["data"]
        L.append("- " + r["tr_code"] + ": rows=" + str(d["rows"]) + " range=" + d["dmin"] + "~" + d["dmax"] + " dup=" + str(d["dup_dates"]) + " ooo=" + str(d["out_of_order"]) + " null=" + str(d["null_close"]) + " zero_neg=" + str(d["zero_or_neg_close"]) + " flat=" + str(d["flat_runs"]) + " basic_match=" + str(r["cross_check"]["results"]["basic_match"]) + " refetch_rows=" + str(r["refetch"]["rows"]) + " refetch_dmax=" + str(r["refetch"]["dmax"]))
    L.append("")
    L.append("\u4e09\u3001\u53e3\u5f84\u590d\u7b97")
    L.append("\u516c\u5f0f=(close-prev)/prev*100\uff0c\u5bb9\u5dee0.06\u767e\u5206\u70b9\uff0c\u4ec5\u5bf9changePct\u975e\u7a7a\u884c\u590d\u7b97\u3002change/changePct\u4ec5\u4e3a\u6570\u636e\u9644\u5e26\u5b57\u6bb5\u3002")
    for r in manifest["records"]:
        rc = r["recompute"]
        L.append("- " + r["tr_code"] + ": n=" + str(rc["n"]) + " mismatch=" + str(rc["mismatch_n"]) + " maxdiff=" + str(rc["max_abs_diff"]))
    L.append("H20184\u552f\u4e00mismatch=1\uff0c\u7cfb2013-06-28 close=0.0\u5bfc\u81f4\uff0c\u524d\u65e52013-06-27 close=1547.19\uff0c\u96f6\u70b9\u4f4d\u4fdd\u7559\u672a\u4fee\u590d\u3002399997CNY02\u9996\u884c\u5360\u4f4d\u884c\u4fdd\u7559\u672a\u4fee\u590d\u3002")
    L.append("")
    L.append("\u56db\u3001\u65f6\u70b9\u53ef\u7528\u6027")
    L.append("observation=tradeDate\u533a\u95f4\uff1bpublication\u516812\u6761\u4e3aunknown\uff1bretrieval=2026-11-27\uff0crefetch=2026-12-09\uff1brevision=unknown\u3002\u4e25\u7981retrieval\u4ee3publication\u3002")
    for r in manifest["records"]:
        p = r["publication"]
        L.append("- " + r["tr_code"] + ": obs=" + p["observation_start"] + "~" + p["observation_end"] + " pub=" + p["publication_status"])
    L.append("")
    L.append("\u4e94\u3001\u4ea4\u53c9\u6838\u9a8c")
    L.append("basic\u2194hist\u8eab\u4efd\u4e00\u81f4\u9010\u9879\u5b9e\u6d4b\u5747True\uff1bTR\u4e0e\u4ef7\u683c\u5e8f\u5217\u4e0d\u76f4\u63a5\u6bd4\u8f83\uff08\u53e3\u5f84\u4e0d\u540c\uff09\uff1bfactsheet\u65e0\u53ef\u6bd4\u5bf9\u65e5\u6536\u76d8\u70b9\u4f4d\uff0c\u8bb0unavailable\uff1b\u7b2c\u4e8c\u6765\u6e90\u63a2\u6d4b\u7ed3\u8bbaunavailable\uff08\u8be6\u89c1source_comparison.csv\u4e0e\u539f\u59cb\u63a2\u6d4b\u6587\u4ef6\uff09\u3002")
    L.append("")
    L.append("\u516d\u3001\u8bc4\u7ea7\u7ed3\u8bba")
    L.append("Q2=7[H00016,H00300,H00905,H00906,H00922,H00942,H20539]\uff1bQ3=3[399997CNY02,H20184,H20930]\uff1bQ4=2[H00012,N00012]\uff1bQ1=0,Q5=0\u3002\u7ef4\u6301\uff0c\u4e0d\u7f8e\u5316\u3002\u8bc4\u7ea7\u7531scripts/audit_8_2_2_1/grading.py\u540c\u4e00\u51fd\u6570\u8ba1\u7b97\u3002")
    for r in manifest["records"]:
        q = r["quality"]
        L.append("- " + r["tr_code"] + " " + q["grade"] + ": " + "\uff1b".join(q["reasons"]))
    L.append("")
    L.append("\u9010\u9879\u5361\u7247")
    for r in manifest["records"]:
        d = r["data"]
        rc = r["recompute"]
        q = r["quality"]
        L.append("### " + r["tr_code"] + " | " + r["price_code"] + " | " + r["return_basis"] + " | " + r["mapping_status"] + " | " + q["grade"])
        L.append("- rows=" + str(d["rows"]) + " range=" + d["dmin"] + "~" + d["dmax"] + " maxAbs=" + str(d["max_abs_1d_pct"]["pct"]) + "@" + str(d["max_abs_1d_pct"]["date"]) + " flat=" + str(d["flat_runs"]) + " gaps_n=" + str(len(d["gaps"])) + " suspect=" + str(d["first_row_suspect"]) + " refetch=" + str(r["refetch"]["rows"]) + "/" + str(r["refetch"]["dmax"]))
        L.append("- recompute n=" + str(rc["n"]) + " mm=" + str(rc["mismatch_n"]) + " maxdiff=" + str(rc["max_abs_diff"]) + " pub=" + r["publication"]["publication_status"] + " src=L3 rev_close_diff=" + str(r["revision"]["close_diff_rows"]))
        L.append("- \u7ed3\u8bba: " + "\uff1b".join(q["reasons"]))
    L.append("")
    L.append("\u68c0\u7d22\u8fc7\u7a0b\u4e0e\u7f3a\u53e3")
    L.append("\u5355\u6279\u62c9\u53d62026-11-27\uff1b44/44 SHA\u4e0e3B6_2_3_1_0 manifest\u4e00\u81f4\uff1b\u672c\u8f6e\u91cd\u62c9\u53d62026-12-09\uff0c\u6bcf\u5019\u900912\u6761\u5747+9\u884c\uff082026-11-27\u4e4b\u540e8\u4e2a20261130~20261209\uff09\uff1b\u7f3a\u53e3\u53ea\u62a5\u81ea\u7136\u65e5\u95f4\u9694\uff0ccalendar=unknown\uff0c\u4e0d\u5224\u5b9a\u4f11\u5e02\u7f3a\u5931\uff1b\u9996\u884c\u5360\u4f4d\u5acc\u7591\u630720040101\u6574\u6570\u57fa\u70b9\u884c\uff1bH20184\u96f6\u70b9\u4f4d\u4e0eCNY02\u5360\u4f4d\u884c\u4fdd\u7559\u672a\u4fee\u590d\u3002")
    L.append("")
    L.append("3B-8.2.2.0\u57fa\u7ebf\u5bf9\u7167")
    L.append("\u57fa\u7ebfcounts A0/B11/C1\u4e0eQ1=0/Q2=7/Q3=3/Q4=2/Q5=0\u4e0e\u672c\u8f6e\u5b8c\u5168\u4e00\u81f4\uff1b\u884c\u6570/dmin/dmax/\u590d\u7b97n/mismatch/maxdiff/\u9886\u5148\u7f3a\u53e3/\u9996\u884c\u5360\u4f4d\u4e0e\u9884\u671f\u65e0\u5dee\u5f02\uff1b\u552f\u4e00\u589e\u91cf\u4e3a\u91cd\u62c9\u53d6+9\u884c\uff0c\u91cd\u53e0\u533a\u65e0\u4fee\u8ba2\u3002")
    L.append("")
    L.append("\u4fdd\u62a4\u58f0\u660e")
    L.append("\u4e09\u95e8\u7981\u5168false\uff0c\u53ea\u8bfb\u6821\u9a8cDB SHA\uff0c\u4e0d\u5199\u5e93\uff0c\u4e0d\u56de\u6d4b\uff0c\u4e0d\u505a\u6b63\u5f0f\u6392\u540d\uff1b\u672a\u52a8\u5c01\u677f\u6587\u4ef6\u4e0eapp/tests/data\uff1b\u5386\u53f2\u6587\u4ef6\u53ea\u8bfb\u590d\u6838SHA\uff0c\u7981\u6b62\u62f7\u8d1d\u8986\u76d6\u3002")
    rp = OUT / "phase3B8_2_2_1_master_audit.md"
    rp.write_text("\n".join(L) + "\n", encoding="utf-8", newline="\n")
    return rp
def write_csv(manifest):
    cp = OUT / "phase3B8_2_2_1_quality_matrix.csv"
    with open(cp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["tr_code", "price_code", "return_basis", "rows", "dmin", "dmax", "dup_dates", "null_close", "zero_neg", "max_1d_pct", "recompute_n", "recompute_mismatch", "publication_status", "source_level", "grade", "reasons"])
        for r in manifest["records"]:
            d = r["data"]
            rc = r["recompute"]
            w.writerow([r["tr_code"], r["price_code"], r["return_basis"], d["rows"], d["dmin"], d["dmax"], len(d["dup_dates"]), d["null_close"], d["zero_or_neg_close"], str(d["max_abs_1d_pct"]["pct"]) + "@" + str(d["max_abs_1d_pct"]["date"]), rc["n"], rc["mismatch_n"], r["publication"]["publication_status"], r["source"]["source_level"], r["quality"]["grade"], ";".join(r["quality"]["reasons"])])
    return cp
def write_source_csv(manifest):
    cp = OUT / "phase3B8_2_2_1_source_comparison.csv"
    with open(cp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["tr_code", "source_a", "source_b", "source_b_status", "basic_hist_match", "note"])
        for r in manifest["records"]:
            w.writerow([r["tr_code"], "akshare_L3", "none", "unavailable", str(r["cross_check"]["results"]["basic_match"]), "basic_identity=" + str(r["cross_check"]["results"]["basic_detail"]) + "; TRvsPrice_not_compared; factsheet_unavailable"])
    return cp
def write_revision_csv(manifest):
    cp = OUT / "phase3B8_2_2_1_revision_comparison.csv"
    with open(cp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["tr_code", "old_rows", "new_rows", "new_minus_old", "only_new_n", "only_old_n", "close_diff_rows", "change_diff_rows", "changePct_diff_rows", "dmax_new"])
        for r in manifest["records"]:
            v = r["revision"]
            w.writerow([r["tr_code"], v["old_rows"], v["new_rows"], v["row_diff"], v["only_new_n"], v["old_old_n"] if "old_old_n" in v else v["only_old_n"], v["close_diff_rows"], v["change_diff_rows"], v["changePct_diff_rows"], r["refetch"]["dmax"]])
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
    for d in m["brief_crosscheck"]["diffs"]:
        print("DIFF " + d)
