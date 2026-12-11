# -*- coding: utf-8 -*-
# verify_3823 part1
import csv, hashlib, json, re, shutil, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
EV = ROOT / "reports" / "evidence" / "phase3B8_2_3_0"
ALLOWED = ["official_daily_data_available","official_partial_data_available","official_data_requires_authorization","official_data_unavailable","unknown"]
EXP = ["399997CNY02","H00012","H00016","H00300","H00905","H00906","H00922","H00942","H20184","H20539","H20930","N00012"]
SEALED = ["reports/evidence/phase3B8_2_0","reports/evidence/phase3B8_2_1","reports/evidence/phase3B8_2_2_0","reports/evidence/phase3B8_2_2_1","reports/evidence/phase3B6_2_3_1_0"]
def sha_file(p):
    h = hashlib.sha256()
    f = open(p,"rb")
    while True:
        b = f.read(1048576)
        if not b:
            break
        h.update(b)
    f.close()
    return h.hexdigest()
def load_csv(p):
    f = open(p, newline="", encoding="utf-8")
    r = list(csv.DictReader(f)); f.close()
    return r
def load_json(p):
    f = open(p, encoding="utf-8")
    d = json.load(f); f.close()
    return d
# part2
def validate_paths(manifest_p, matrix_p, attempts_p, comp_p, master_p, ev_dir):
    res = {}
    try:
        M = load_json(manifest_p)
    except Exception as e:
        return {"C1":(False,"manifest load fail")}
    mat = load_csv(matrix_p)
    att = load_csv(attempts_p)
    comp = load_csv(comp_p)
    master = open(master_p, encoding="utf-8").read()
    recs = M.get("records",[])
    rmap = {r.get("tr_code"):r for r in recs}
    mmap = {r.get("tr_code"):r for r in mat}
    # C1 completeness
    c1 = len(recs)==12 and set(rmap.keys())==set(EXP) and len(mat)==12 and set(mmap.keys())==set(EXP)
    attcodes = set([a.get("tr_code") for a in att])
    compcodes = set([c.get("tr_code") for c in comp])
    c1 = c1 and attcodes==set(EXP) and compcodes==set(EXP)
    nomerge = all("/" not in str(k) for k in list(rmap.keys())+list(mmap.keys())+list(attcodes))
    c1 = c1 and nomerge
    res["C1"] = (c1, "12 independent" if c1 else "incomplete/merged")
    # C2 vocab
    c2 = all(r.get("conclusion") in ALLOWED for r in recs) and all(r.get("conclusion") in ALLOWED for r in mat)
    res["C2"] = (c2, "vocab ok" if c2 else "bad vocab")
    # C3 counts
    from collections import Counter
    cnt = Counter([r.get("conclusion") for r in recs])
    mc = M.get("counts",{})
    c3 = all(mc.get(k,0)==cnt.get(k,0) for k in ALLOWED) and sum(mc.values())==12
    res["C3"] = (c3, "counts match" if c3 else "counts mismatch "+str(dict(cnt))+" vs "+str(mc))
    # C4 url tier
    c4 = True
    for code in EXP:
        a = rmap.get(code,{}); b = mmap.get(code,{})
        if not str(a.get("url","")).startswith("https://www.csindex.com.cn/"):
            c4 = False
        if a.get("source_tier")!="L1" or b.get("source_tier")!="L1":
            c4 = False
        if a.get("url")!=b.get("url"):
            c4 = False
    res["C4"] = (c4, "tier url ok" if c4 else "tier url bad")
# part3
    # C5 probe sha
    c5 = True; m5 = ""
    for r in recs:
        pf = ev_dir / ("probe_raw/basic_" + str(r.get("tr_code")) + ".json")
        if not pf.exists():
            c5 = False; m5 = "missing "+r.get("tr_code"); break
        if sha_file(pf)!=r.get("basic_sha256"):
            c5 = False; m5 = "sha mismatch "+r.get("tr_code"); break
        if pf.stat().st_size!=r.get("basic_bytes"):
            c5 = False; m5 = "bytes mismatch "+r.get("tr_code"); break
    res["C5"] = (c5, "probe ok" if c5 else m5)
    # C6 unavailable need failures
    c6 = True; m6 = ""
    for r in recs:
        if r.get("conclusion")=="official_data_unavailable":
            ff = ev_dir / ("failures/failure_" + r.get("tr_code") + ".json")
            if not ff.exists():
                c6 = False; m6 = "no failure "+r.get("tr_code"); break
            rows = [a for a in att if a.get("tr_code")==r.get("tr_code")]
            if not any(a.get("has_close")=="false" for a in rows):
                c6 = False; m6 = "has_close not false "+r.get("tr_code"); break
            if r.get("has_daily_close")!=False:
                c6 = False; m6 = "flag not false "+r.get("tr_code"); break
    res["C6"] = (c6, "unavail ok" if c6 else m6)
    # C7 available need verifiable points
    c7 = True; m7 = "avail vacuous/ok"
    for r in recs:
        c = r.get("conclusion")
        if c in ("official_daily_data_available","official_partial_data_available"):
            rows = [a for a in att if a.get("tr_code")==r.get("tr_code")]
            if not any(a.get("has_close")=="true" for a in rows):
                c7 = False; m7 = "avail no close "+r.get("tr_code"); break
            if r.get("has_daily_close")!=True:
                c7 = False; m7 = "avail flag false "+r.get("tr_code"); break
            rp = ev_dir / ("raw_official/" + r.get("tr_code") + ".csv")
            if not rp.exists() or rp.stat().st_size==0:
                c7 = False; m7 = "avail no raw "+r.get("tr_code"); break
        if c=="official_data_requires_authorization" and r.get("need_auth")!=True:
            c7 = False; m7 = "auth need_auth false "+r.get("tr_code"); break
    res["C7"] = (c7, m7)
# part4
    # C8 caliber
    has_prohibit = ("禁止直接比较" in master) or ("不混用" in master) or ("禁止" in master and "TR" in master)
    c8 = has_prohibit and all(c.get("compare_status")=="unavailable" for c in comp) and M.get("official_daily_obtained",0)==0
    res["C8"] = (c8, "caliber ok" if c8 else "caliber mixed/compared")
    # C9 independence
    c9 = ("H00012" in rmap) and ("N00012" in rmap) and ("399997CNY02" in rmap) and ("H20539" in rmap)
    c9 = c9 and not any("/" in str(k) for k in rmap.keys())
    c9 = c9 and ("H00012/N00012" not in master or "独立" in master)
    # check files for merged code file
    merged_file = any("H00012/N00012" in str(k) for k in rmap.keys())
    if merged_file:
        c9 = False
    res["C9"] = (c9, "independent ok" if c9 else "merged H/N or CNY02/H20539")
    # C10 cross consistency
    c10 = True; m10 = "cross ok"
    for code in EXP:
        if code not in rmap or code not in mmap:
            c10 = False; m10 = "missing "+code; break
        if rmap[code].get("conclusion")!=mmap[code].get("conclusion"):
            c10 = False; m10 = "conclusion drift "+code; break
    if M.get("input_head","") not in master:
        c10 = False; m10 = "head not in master"
    res["C10"] = (c10, m10)
    # C11 db sha
    try:
        real = sha_file(ROOT / "data" / "fund_agent.db")
        c11 = (M.get("db_sha256")==real and M.get("protection",{}).get("db_readonly_sha")==real)
        m11 = "db ok" if c11 else "db sha mismatch"
    except Exception as e:
        c11 = False; m11 = "db read fail"
    res["C11"] = (c11, m11)
# part5
    # C12 gates
    g = M.get("protection",{}).get("gates",{})
    c12 = (g.get("auto_publish")==False and g.get("auto_comment")==False and g.get("auto_like")==False and M.get("protection",{}).get("no_db_write")==True and M.get("protection",{}).get("db_write")==False)
    res["C12"] = (c12, "gates false" if c12 else "gates not false")
    # C13 sealed
    try:
        o = subprocess.run(["git","status","--porcelain"],capture_output=True,text=True,timeout=15,cwd=str(ROOT))
        lines = o.stdout.splitlines()
        bad = [l for l in lines if any(s in l for s in SEALED) and not l.strip().startswith("??")]
        bad2 = [l for l in lines if any(s in l for s in SEALED)]
        # allow zero; any sealed mention is fail (tracked mods or new files inside sealed)
        c13 = len(bad2)==0
        m13 = "sealed clean" if c13 else "sealed dirty: "+";".join(bad2[:3])
    except Exception as e:
        c13 = False; m13 = "git fail"
    res["C13"] = (c13, m13)
    # C14 sensitive
    pats = [r"password",r"passwd",r"token",r"secret",r"\bkey\b",r"api_key",r"apikey"]
    c14 = True; m14 = "no secret"
    for p in [master_p, manifest_p, matrix_p, attempts_p, comp_p]:
        t = open(p, encoding="utf-8", errors="ignore").read()
        for pat in pats:
            if re.search(pat, t, re.IGNORECASE):
                # allow sha256/bytes words? key word boundary avoids many
                c14 = False; m14 = "secret in "+Path(p).name+" "+pat; break
        if not c14:
            break
    res["C14"] = (c14, m14)
    return res
def run_one(mp, mxp, atp, cpp, msp, evd):
    return validate_paths(mp, mxp, atp, cpp, msp, evd)
def judge(exp_ids, results):
    failed = set([k for k,v in results.items() if not v[0]])
    exp = set(exp_ids)
    hit = exp.issubset(failed)
    over = failed - exp
    return hit and len(over)==0, "failed="+str(sorted(failed))+" exp="+str(sorted(exp))
# part6
def copy_base(tmp):
    mp = tmp / "manifest.json"; mxp = tmp / "matrix.csv"; atp = tmp / "attempts.csv"; cpp = tmp / "comp.csv"; msp = tmp / "master.md"
    shutil.copy(str(EV / "official_data_manifest.json"), str(mp))
    shutil.copy(str(EV / "official_source_matrix.csv"), str(mxp))
    shutil.copy(str(EV / "acquisition_attempts.csv"), str(atp))
    shutil.copy(str(EV / "source_comparison.csv"), str(cpp))
    shutil.copy(str(EV / "master_audit.md"), str(msp))
    return mp, mxp, atp, cpp, msp
def neg_tests():
    outs = []
    # N1 forge available
    with tempfile.TemporaryDirectory(prefix="base_tmp") as td:
        tmp = Path(td)
        mp, mxp, atp, cpp, msp = copy_base(tmp)
        M = load_json(mp)
        M["records"][0]["conclusion"] = "official_daily_data_available"
        M["records"][0]["has_daily_close"] = True
        f = open(mp,"w",encoding="utf-8"); json.dump(M,f,ensure_ascii=False,indent=2); f.close()
        r = run_one(mp, mxp, atp, cpp, msp, EV)
        ok, msg = judge(["C3","C7","C10"], r)
        base = run_one(EV/"official_data_manifest.json",EV/"official_source_matrix.csv",EV/"acquisition_attempts.csv",EV/"source_comparison.csv",EV/"master_audit.md",EV)
        base_ok = all(v[0] for v in base.values())
        outs.append(("N1_forge_available", ok and base_ok, msg))
    # N2 forge url
    with tempfile.TemporaryDirectory(prefix="base_tmp") as td:
        tmp = Path(td)
        mp, mxp, atp, cpp, msp = copy_base(tmp)
        rows = load_csv(mxp)
        rows[3]["url"] = "https://thirdparty.example.com/akshare/H00300"
        f = open(mxp,"w",newline="",encoding="utf-8")
        w = __import__("csv").DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader()
        for x in rows:
            w.writerow(x)
        f.close()
        r = run_one(mp, mxp, atp, cpp, msp, EV)
        ok, msg = judge(["C4"], r)
        base = run_one(EV/"official_data_manifest.json",EV/"official_source_matrix.csv",EV/"acquisition_attempts.csv",EV/"source_comparison.csv",EV/"master_audit.md",EV)
        outs.append(("N2_forge_url", ok and all(v[0] for v in base.values()), msg))
# part7
    # N3 forge point file
    with tempfile.TemporaryDirectory(prefix="base_tmp") as td:
        tmp = Path(td)
        mp, mxp, atp, cpp, msp = copy_base(tmp)
        M = load_json(mp)
        M["records"][5]["conclusion"] = "official_daily_data_available"
        M["records"][5]["has_daily_close"] = True
        M["records"][5]["has_return_field"] = True
        f = open(mp,"w",encoding="utf-8"); json.dump(M,f,ensure_ascii=False,indent=2); f.close()
        rows = load_csv(mxp)
        for x in rows:
            if x["tr_code"]=="H00906":
                x["conclusion"] = "official_daily_data_available"
        f = open(mxp,"w",newline="",encoding="utf-8")
        w = __import__("csv").DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader()
        for x in rows:
            w.writerow(x)
        f.close()
        r = run_one(mp, mxp, atp, cpp, msp, EV)
        ok, msg = judge(["C7"], r)
        # C3? counts still 12 unavail vs mutated 1 avail -> C3 also fails. include it
        # recompute: our mutation changed both manifest and matrix, counts still old -> C3 fails too, C10 passes (both changed same)
        # so expected must be C3,C7
        ok2, msg2 = judge(["C3","C7"], r)
        base = run_one(EV/"official_data_manifest.json",EV/"official_source_matrix.csv",EV/"acquisition_attempts.csv",EV/"source_comparison.csv",EV/"master_audit.md",EV)
        outs.append(("N3_forge_points", ok2 and all(v[0] for v in base.values()), msg2))
    # N4 tier drift L1 vs L3
    with tempfile.TemporaryDirectory(prefix="base_tmp") as td:
        tmp = Path(td)
        mp, mxp, atp, cpp, msp = copy_base(tmp)
        rows = load_csv(mxp)
        rows[0]["source_tier"] = "L3"
        f = open(mxp,"w",newline="",encoding="utf-8")
        w = __import__("csv").DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader()
        for x in rows:
            w.writerow(x)
        f.close()
        r = run_one(mp, mxp, atp, cpp, msp, EV)
        ok, msg = judge(["C4"], r)
        base = run_one(EV/"official_data_manifest.json",EV/"official_source_matrix.csv",EV/"acquisition_attempts.csv",EV/"source_comparison.csv",EV/"master_audit.md",EV)
        outs.append(("N4_tier_drift", ok and all(v[0] for v in base.values()), msg))
# part8
    # N5 forge auth
    with tempfile.TemporaryDirectory(prefix="base_tmp") as td:
        tmp = Path(td)
        mp, mxp, atp, cpp, msp = copy_base(tmp)
        M = load_json(mp)
        M["records"][1]["conclusion"] = "official_data_requires_authorization"
        M["records"][1]["need_auth"] = False
        f = open(mp,"w",encoding="utf-8"); json.dump(M,f,ensure_ascii=False,indent=2); f.close()
        r = run_one(mp, mxp, atp, cpp, msp, EV)
        # requires_auth with need_auth false -> C7 fails; counts drift -> C3 fails; matrix mismatch -> C10 fails
        ok, msg = judge(["C3","C7","C10"], r)
        base = run_one(EV/"official_data_manifest.json",EV/"official_source_matrix.csv",EV/"acquisition_attempts.csv",EV/"source_comparison.csv",EV/"master_audit.md",EV)
        outs.append(("N5_forge_auth", ok and all(v[0] for v in base.values()), msg))
    # N6 delete candidate
    with tempfile.TemporaryDirectory(prefix="base_tmp") as td:
        tmp = Path(td)
        mp, mxp, atp, cpp, msp = copy_base(tmp)
        M = load_json(mp)
        M["records"] = [x for x in M["records"] if x["tr_code"]!="H00922"]
        f = open(mp,"w",encoding="utf-8"); json.dump(M,f,ensure_ascii=False,indent=2); f.close()
        rows = [x for x in load_csv(mxp) if x["tr_code"]!="H00922"]
        f = open(mxp,"w",newline="",encoding="utf-8")
        w = __import__("csv").DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader()
        for x in rows:
            w.writerow(x)
        f.close()
        r = run_one(mp, mxp, atp, cpp, msp, EV)
        ok, msg = judge(["C1","C3","C4","C10"], r)
        base = run_one(EV/"official_data_manifest.json",EV/"official_source_matrix.csv",EV/"acquisition_attempts.csv",EV/"source_comparison.csv",EV/"master_audit.md",EV)
        outs.append(("N6_delete_candidate", ok and all(v[0] for v in base.values()), msg))
# part9
    # N7 merge H/N
    with tempfile.TemporaryDirectory(prefix="base_tmp") as td:
        tmp = Path(td)
        mp, mxp, atp, cpp, msp = copy_base(tmp)
        M = load_json(mp)
        nrec = None
        for x in M["records"]:
            if x["tr_code"]=="N00012":
                nrec = x
        M["records"] = [x for x in M["records"] if x["tr_code"] not in ("H00012","N00012")]
        merged = dict(nrec)
        merged["tr_code"] = "H00012/N00012"
        M["records"].append(merged)
        f = open(mp,"w",encoding="utf-8"); json.dump(M,f,ensure_ascii=False,indent=2); f.close()
        r = run_one(mp, mxp, atp, cpp, msp, EV)
        # merged manifest 11 rows with merged key triggers C1/C3/C4/C5/C6/C9/C10
        ok, msg = judge(["C1","C3","C4","C5","C6","C9","C10"], r)
        base = run_one(EV/"official_data_manifest.json",EV/"official_source_matrix.csv",EV/"acquisition_attempts.csv",EV/"source_comparison.csv",EV/"master_audit.md",EV)
        outs.append(("N7_merge_HN", ok and all(v[0] for v in base.values()), msg))
    # N8 tamper db protection
    with tempfile.TemporaryDirectory(prefix="base_tmp") as td:
        tmp = Path(td)
        mp, mxp, atp, cpp, msp = copy_base(tmp)
        M = load_json(mp)
        M["protection"]["gates"]["auto_publish"] = True
        f = open(mp,"w",encoding="utf-8"); json.dump(M,f,ensure_ascii=False,indent=2); f.close()
        r = run_one(mp, mxp, atp, cpp, msp, EV)
        ok, msg = judge(["C12"], r)
        base = run_one(EV/"official_data_manifest.json",EV/"official_source_matrix.csv",EV/"acquisition_attempts.csv",EV/"source_comparison.csv",EV/"master_audit.md",EV)
        outs.append(("N8_tamper_gate", ok and all(v[0] for v in base.values()), msg))
    return outs
def main():
    mode = "full"
    if "--checks-only" in sys.argv:
        mode = "checks-only"
    base = run_one(EV/"official_data_manifest.json",EV/"official_source_matrix.csv",EV/"acquisition_attempts.csv",EV/"source_comparison.csv",EV/"master_audit.md",EV)
    print("CHECKS:")
    okc = 0
    for k in sorted(base.keys()):
        v, m = base[k]
        print(k + " " + ("PASS" if v else "FAIL") + " " + m)
        if v:
            okc = okc + 1
    print("checks " + str(okc) + "/" + str(len(base)))
    if mode=="checks-only":
        sys.exit(0 if okc==len(base) else 1)
    negs = neg_tests()
    print("NEGATIVES:")
    okn = 0
    for name, ok, msg in negs:
        print(name + " " + ("PASS" if ok else "FAIL") + " " + msg)
        if ok:
            okn = okn + 1
    print("negatives " + str(okn) + "/" + str(len(negs)))
    sys.exit(0 if (okc==len(base) and okn==len(negs)) else 1)
if __name__=="__main__":
    main()
