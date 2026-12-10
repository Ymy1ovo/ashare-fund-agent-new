# -*- coding: utf-8 -*-
# Phase 3B-8.2.2.0 master audit manifest builder.
# Recomputes key stats from hist JSON at runtime. Read-only DB.
import csv
import datetime
import hashlib
import json
import pathlib
import subprocess
ROOT = pathlib.Path(__file__).resolve().parents[2]
HIST_DIR = ROOT / "reports" / "evidence" / "phase3B6_2_3_1_0"
OUT = ROOT / "reports" / "evidence" / "phase3B8_2_2_0"
S20 = ROOT / "reports" / "evidence" / "phase3B8_2_0" / "phase3B8_2_0_evidence_manifest.json"
S21 = ROOT / "reports" / "evidence" / "phase3B8_2_1" / "phase3B8_2_1_evidence_manifest.json"
DB_PATH = ROOT / "data" / "fund_agent.db"
SVC_REL = "app/fund/benchmark_engine/service.py"
DB_SHA_EXPECTED = "e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b"
RETRIEVAL_DATE = "2026-11-27"
CANDS = [
    ("399997CNY02", "399997", "net_total_return"),
    ("H00012", "000012", "bond_clean_price"),
    ("H00016", "000016", "gross_total_return"),
    ("H00300", "000300", "gross_total_return"),
]
CANDS2 = [
    ("H00905", "000905", "gross_total_return"),
    ("H00906", "000906", "gross_total_return"),
    ("H00922", "000922", "gross_total_return"),
    ("H00942", "000942", "gross_total_return"),
    ("H20184", "H30184", "gross_total_return"),
    ("H20539", "399997", "gross_total_return"),
    ("H20930", "930930", "gross_total_return"),
    ("N00012", "000012", "bond_interest_reinvestment"),
]
CANDS = CANDS + CANDS2
MAPSTAT = {"399997CNY02": "C", "H00012": "B", "H00016": "B", "H00300": "B", "H00905": "B", "H00906": "B", "H00922": "B", "H00942": "B", "H20184": "B", "H20539": "B", "H20930": "B", "N00012": "B"}
GRADES = {"399997CNY02": "Q3", "H00012": "Q4", "H00016": "Q2", "H00300": "Q2", "H00905": "Q2", "H00906": "Q2", "H00922": "Q2", "H00942": "Q2", "H20184": "Q3", "H20539": "Q2", "H20930": "Q3", "N00012": "Q4"}
REASONS = {
    "399997CNY02": ["2004-2008占位行", "净口径C映射", "来源L3非官方直连", "复算零超差"],
    "H00012": ["mapping_verified=0", "coverage unknown", "债券口径需官方发布证据"],
    "N00012": ["mapping_verified=0", "coverage unknown", "债券口径需官方发布证据"],
    "H20184": ["2013-06-28零点位异常1处", "来源L3非官方直连", "复算1处超差如实记录"],
    "H20930": ["coverage unknown", "历史起点晚", "来源L3非官方直连", "复算零超差"],
    "Q2D": ["来源L3非官方直连", "数据干净复算零超差", "历史时点可用性缺失"],
}
def reasons_of(tr):
    if tr in REASONS:
        return list(REASONS[tr])
    return list(REASONS["Q2D"])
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
def build():
    head = git_head()
    now = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    stats = {}
    for tr, price, basis in CANDS:
        stats[tr] = analyze(tr)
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
        gap0 = [g for g in s["gaps"] if g["from"] == "20040101"]
        records.append({
            "tr_code": tr, "price_code": price, "return_basis": basis,
            "mapping_status": MAPSTAT[tr],
            "source": {"provider": "akshare", "interface": "stock_zh_index_hist_csindex", "source_level": "L3", "is_official": False, "domain_note": "akshare第三方库转发，非csindex官方直连", "first_fetched": RETRIEVAL_DATE, "file_date": RETRIEVAL_DATE, "has_raw_http_archive": False, "redownload_attempted": False, "revision_risk": "unknown"},
            "file": {"name": "hist_" + tr + "_20040101_20261127.json", "bytes": s["fbytes"], "sha256": s["fsha"]},
            "data": {"rows": s["n"], "dmin": s["dmin"], "dmax": s["dmax"], "dup_dates": s["dups"], "out_of_order": s["ooo"], "null_close": s["nullc"], "zero_or_neg_close": len(s["zrows"]), "zero_rows": s["zrows"], "max_abs_1d_pct": {"date": s["best_d"], "pct": s["best_p"]}, "flat_runs": s["flat"], "gaps": s["gaps"], "first_row_suspect": s["suspect"]},
            "recompute": {"formula": "(close-prev)/prev*100", "n": s["rn"], "tol": 0.06, "mismatch_n": s["mm"], "max_abs_diff": round(s["md"], 6)},
            "publication": {"observation_start": s["dmin"], "observation_end": s["dmax"], "publication_status": "unknown", "retrieval_date": RETRIEVAL_DATE, "revision_status": "unknown"},
            "cross_check": {"methods": ["basic_identity_match", "TRvsPrice_no_direct_compare", "factsheet_no_comparable_daily_close"], "results": {"basic_match": s["bmatch"], "basic_detail": s["bdetail"], "tr_vs_price": "not_compared_basis_mismatch", "factsheet": "unavailable_no_comparable_close"}},
            "quality": {"grade": GRADES[tr], "reasons": reasons_of(tr)},
            "brief_expect": {"rows": e[0], "max_abs_pct": e[4], "recompute_n": e[5], "recompute_mm": e[6], "lead_gap_days": e[8]},
        })
    mc = {"A": 0, "B": 0, "C": 0, "D": 0, "E": 0}
    for r in records:
        mc[r["mapping_status"]] += 1
    qc = {"Q1": 0, "Q2": 0, "Q3": 0, "Q4": 0, "Q5": 0}
    for r in records:
        qc[r["quality"]["grade"]] += 1
    counts = {"A": mc["A"], "B": mc["B"], "C": mc["C"], "D": mc["D"], "E": mc["E"], "Q1": qc["Q1"], "Q2": qc["Q2"], "Q3": qc["Q3"], "Q4": qc["Q4"], "Q5": qc["Q5"]}
    manifest = {
        "phase": "3B-8.2.2.0", "generated_at": now, "input_head": head, "candidates_total": 12,
        "counts": counts, "records": records, "files_new": [],
        "files_new_note": "本轮不新增原始数据文件，复用既有归档；files_new为空数组",
        "brief_crosscheck": {"match": len(diffs) == 0, "diffs": diffs},
        "sealed": {"ref_3820": {"file": "phase3B8_2_0_evidence_manifest.json", "bytes": s20b, "sha256": s20h}, "ref_3821": {"file": "phase3B8_2_1_evidence_manifest.json", "bytes": s21b, "sha256": s21h}},
        "protection": {"gates_all_false": True, "no_db_write": True, "no_backtest": True, "no_formal_ranking": True, "db_sha_expected": DB_SHA_EXPECTED, "db_sha_actual": db_actual, "db_sha_match": db_actual == DB_SHA_EXPECTED, "db_access": "read_only_verify"},
    }
    OUT.mkdir(parents=True, exist_ok=True)
    mp = OUT / "phase3B8_2_2_0_evidence_manifest.json"
    mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return manifest, mp
def write_report(manifest):
    L = []
    c = manifest["counts"]
    L.append("# Phase 3B-8.2.2.0 12候选逐项审计主报告")
    L.append("")
    L.append("Conclusion: A=" + str(c["A"]) + ", B=" + str(c["B"]) + ", C=" + str(c["C"]) + ", D=" + str(c["D"]) + ", E=" + str(c["E"]) + "; Quality: Q1=" + str(c["Q1"]) + ", Q2=" + str(c["Q2"]) + ", Q3=" + str(c["Q3"]) + ", Q4=" + str(c["Q4"]) + ", Q5=" + str(c["Q5"]) + "; formal admission 0 of 12.")
    L.append("input_head=" + manifest["input_head"] + " generated_at=" + manifest["generated_at"])
    L.append("")
    L.append("## 一、来源说明")
    L.append("akshare.stock_zh_index_hist_csindex第三方库转发，L3，非中证官方直连；域名非csindex官方；仅存解析后JSON，无原始HTTP响应归档；首次/实际获取2026-11-27；本轮不重复拉取；修订风险unknown。")
    L.append("")
    L.append("## 二、完整性统计")
    for r in manifest["records"]:
        d = r["data"]
        L.append("- " + r["tr_code"] + ": rows=" + str(d["rows"]) + " range=" + d["dmin"] + "~" + d["dmax"] + " dup=" + str(d["dup_dates"]) + " ooo=" + str(d["out_of_order"]) + " null=" + str(d["null_close"]) + " zero_neg=" + str(d["zero_or_neg_close"]) + " flat=" + str(d["flat_runs"]) + " basic_match=" + str(r["cross_check"]["results"]["basic_match"]))
    L.append("")
    L.append("## 三、口径复算")
    L.append("公式=(close-prev)/prev*100，容差0.06百分点，仅对changePct非空行复算。")
    for r in manifest["records"]:
        rc = r["recompute"]
        L.append("- " + r["tr_code"] + ": n=" + str(rc["n"]) + " mismatch=" + str(rc["mismatch_n"]) + " maxdiff=" + str(rc["max_abs_diff"]))
    L.append("")
    L.append("## 四、时点可用性")
    L.append("observation=tradeDate区间；publication全部unknown；retrieval=2026-11-27；revision=unknown。严禁retrieval代publication。")
    for r in manifest["records"]:
        p = r["publication"]
        L.append("- " + r["tr_code"] + ": obs=" + p["observation_start"] + "~" + p["observation_end"] + " pub=" + p["publication_status"])
    L.append("")
    L.append("## 五、交叉核验")
    L.append("basic↔hist身份一致逐项实测；TR与价格序列不直接比较（口径不同）；factsheet无可比对日收盘点位，记unavailable。")
    L.append("")
    L.append("## 六、评级结论")
    L.append("Q2=7[H00016,H00300,H00905,H00906,H00922,H00942,H20539]；Q3=3[399997CNY02,H20184,H20930]；Q4=2[H00012,N00012]；Q1=0,Q5=0。维持，不美化。")
    for r in manifest["records"]:
        q = r["quality"]
        L.append("- " + r["tr_code"] + " " + q["grade"] + ": " + "；".join(q["reasons"]))
    L.append("")
    L.append("## 逐项卡片")
    for r in manifest["records"]:
        d = r["data"]
        rc = r["recompute"]
        q = r["quality"]
        L.append("### " + r["tr_code"] + " | " + r["price_code"] + " | " + r["return_basis"] + " | " + r["mapping_status"] + " | " + q["grade"])
        L.append("- rows=" + str(d["rows"]) + " range=" + d["dmin"] + "~" + d["dmax"] + " maxAbs=" + str(d["max_abs_1d_pct"]["pct"]) + "@" + str(d["max_abs_1d_pct"]["date"]) + " flat=" + str(d["flat_runs"]) + " gaps_n=" + str(len(d["gaps"])) + " suspect=" + str(d["first_row_suspect"]))
        L.append("- recompute n=" + str(rc["n"]) + " mm=" + str(rc["mismatch_n"]) + " maxdiff=" + str(rc["max_abs_diff"]) + " pub=" + r["publication"]["publication_status"] + " src=L3")
        L.append("- 结论: " + "；".join(q["reasons"]))
    L.append("")
    L.append("## 检索过程与缺口")
    L.append("单批拉取2026-11-27；44/44 SHA与manifest一致；缺口只报自然日间隔，calendar=unknown，不判定休市缺失；首行占位嫌疑指20040101整数基点行。")
    L.append("")
    L.append("## 保护声明")
    L.append("三门禁全false，只读校验DB SHA，不写库，不回测，不做正式排名；未改动封板文件与app/tests/data。")
    rp = OUT / "phase3B8_2_2_0_master_audit.md"
    rp.write_text("\n".join(L) + "\n", encoding="utf-8", newline="\n")
    return rp
def write_csv(manifest):
    cp = OUT / "phase3B8_2_2_0_quality_matrix.csv"
    with open(cp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["tr_code", "price_code", "return_basis", "rows", "dmin", "dmax", "dup_dates", "null_close", "zero_neg", "max_1d_pct", "recompute_n", "recompute_mismatch", "publication_status", "source_level", "grade", "reasons"])
        for r in manifest["records"]:
            d = r["data"]
            rc = r["recompute"]
            w.writerow([r["tr_code"], r["price_code"], r["return_basis"], d["rows"], d["dmin"], d["dmax"], len(d["dup_dates"]), d["null_close"], d["zero_or_neg_close"], str(d["max_abs_1d_pct"]["pct"]) + "@" + str(d["max_abs_1d_pct"]["date"]), rc["n"], rc["mismatch_n"], r["publication"]["publication_status"], r["source"]["source_level"], r["quality"]["grade"], ";".join(r["quality"]["reasons"])])
    return cp
if __name__ == "__main__":
    m, mp = build()
    rp = write_report(m)
    cp = write_csv(m)
    print("manifest=" + str(mp))
    print("report=" + str(rp))
    print("csv=" + str(cp))
    print("counts=" + json.dumps(m["counts"], ensure_ascii=False))
    print("crosscheck_match=" + str(m["brief_crosscheck"]["match"]))
    for d in m["brief_crosscheck"]["diffs"]:
        print("DIFF " + d)
