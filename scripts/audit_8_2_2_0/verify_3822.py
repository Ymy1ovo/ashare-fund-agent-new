# -*- coding: utf-8 -*-
# Phase 3B-8.2.2.0 verify: 14 content checks plus 8 negative tests.
# Read-only DB. Never modifies sealed dirs, app, tests, data.
import copy
import csv
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
AUDIT = ROOT / "scripts" / "audit_8_2_2_0"
DEF_M = ROOT / "reports" / "evidence" / "phase3B8_2_2_0" / "phase3B8_2_2_0_evidence_manifest.json"
DEF_R = ROOT / "reports" / "evidence" / "phase3B8_2_2_0" / "phase3B8_2_2_0_master_audit.md"
DEF_C = ROOT / "reports" / "evidence" / "phase3B8_2_2_0" / "phase3B8_2_2_0_quality_matrix.csv"
HIST_DIR = ROOT / "reports" / "evidence" / "phase3B6_2_3_1_0"
S20 = ROOT / "reports" / "evidence" / "phase3B8_2_0" / "phase3B8_2_0_evidence_manifest.json"
S21 = ROOT / "reports" / "evidence" / "phase3B8_2_1" / "phase3B8_2_1_evidence_manifest.json"
DB_REL = "data/fund_agent.db"
DB_SHA_EXPECTED = "e2046938664385181b4ad9e9cb818c12bdb8fe8d62bb604b4722a6865cdeb01b"
SVC_REL = "app/fund/benchmark_engine/service.py"
EXP_TR = ["399997CNY02", "H00012", "H00016", "H00300", "H00905", "H00906", "H00922", "H00942", "H20184", "H20539", "H20930", "N00012"]
EXP_BASIS = {"399997CNY02": "net_total_return", "H00012": "bond_clean_price", "H00016": "gross_total_return", "H00300": "gross_total_return", "H00905": "gross_total_return", "H00906": "gross_total_return", "H00922": "gross_total_return", "H00942": "gross_total_return", "H20184": "gross_total_return", "H20539": "gross_total_return", "H20930": "gross_total_return", "N00012": "bond_interest_reinvestment"}
EXP_GRADE = {"399997CNY02": "Q3", "H00012": "Q4", "H00016": "Q2", "H00300": "Q2", "H00905": "Q2", "H00906": "Q2", "H00922": "Q2", "H00942": "Q2", "H20184": "Q3", "H20539": "Q2", "H20930": "Q3", "N00012": "Q4"}
Q2SET = ["H00016", "H00300", "H00905", "H00906", "H00922", "H00942", "H20539"]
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
def recompute_hist(tr):
    hp = HIST_DIR / ("hist_" + tr + "_20040101_20261127.json")
    raw = json.loads(hp.read_text(encoding="utf-8"))
    rows = raw["data"]
    n = len(rows)
    dates = [r.get("tradeDate") for r in rows]
    seen = set()
    dups = sorted(set([d for d in dates if d in seen or seen.add(d)]))
    nullc = sum(1 for r in rows if r.get("close") is None)
    rn = 0
    mm = 0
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
    return {"rows": n, "dmin": min(dates), "dmax": max(dates), "dups": dups, "nullc": nullc, "rn": rn, "mm": mm}
def run_checks(m, rep_text, csv_rows):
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
        if bytr.get("399997CNY02", {}).get("price_code") == bytr.get("H20539", {}).get("price_code") and bytr.get("399997CNY02", {}).get("return_basis") == bytr.get("H20539", {}).get("return_basis"):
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
        p = HIST_DIR / f.get("name", "")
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
        if "csindex.com.cn" in blob or "www.cs.com.cn" in blob:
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
        blob = json.dumps(p, ensure_ascii=False)
        if "2026-11-27" in blob and "retrieval" not in blob.lower():
            c06.append(r.get("tr_code") + ":retrieval-fill")
    if not c06:
        ok("C06")
    else:
        bad("C06", "pub-date", ";".join(c06[:3]))
    c07 = []
    for tr, g in EXP_GRADE.items():
        r = bytr.get(tr, {})
        if r.get("quality", {}).get("grade") != g:
            c07.append(tr + "=" + str(r.get("quality", {}).get("grade")))
    q2got = sorted([t for t in EXP_TR if bytr.get(t, {}).get("quality", {}).get("grade") == "Q2"])
    if q2got != sorted(Q2SET):
        c07.append("Q2set=" + ",".join(q2got))
    hq = bytr.get("H20184", {}).get("quality", {})
    if "零点位" not in "".join(hq.get("reasons", [])):
        c07.append("H20184-reason")
    if not c07:
        ok("C07")
    else:
        bad("C07", "grade", ";".join(c07[:4]))
    c08 = []
    for r in recs:
        tr = r.get("tr_code")
        try:
            real = recompute_hist(tr)
        except Exception as ex:
            c08.append(tr + ":recompute-fail:" + type(ex).__name__)
            continue
        d = r.get("data", {})
        rc = r.get("recompute", {})
        if d.get("rows") != real["rows"] or d.get("dmin") != real["dmin"] or d.get("dmax") != real["dmax"]:
            c08.append(tr + ":rows-range")
        if list(d.get("dup_dates", [])) != real["dups"] or d.get("null_close") != real["nullc"]:
            c08.append(tr + ":dup-null")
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
    return passed, failed
def checks_only_run(mp, rp, cp):
    m = json.loads(Path(mp).read_text(encoding="utf-8"))
    rep_text = Path(rp).read_text(encoding="utf-8") if Path(rp).exists() else ""
    rows = None
    if Path(cp).exists():
        with open(cp, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
    passed, failed = run_checks(m, rep_text, rows)
    for cid in passed:
        print("OK   " + cid)
    for cid, short, detail in failed:
        print("FAIL " + cid + " " + short + (" " + detail if detail else ""))
    print("PASS-N=" + str(len(passed)) + " FAIL-N=" + str(len(failed)))
    return passed, failed
def neg_tests(m_orig, rep_text, csv_text):
    results = []
    base_tmp = Path(tempfile.mkdtemp(prefix="neg3822_"))
    rep_base = base_tmp / "report_base.md"
    rep_base.write_text(rep_text, encoding="utf-8", newline="\n")
    csv_base = base_tmp / "matrix_base.csv"
    csv_base.write_text(csv_text, encoding="utf-8", newline="\n")
    def run_one(tag, inject, expected, mutate):
        d = copy.deepcopy(m_orig)
        extra = mutate(d)
        mp = base_tmp / ("manifest_" + tag + ".json")
        mp.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        cmd = [sys.executable, str(AUDIT / "verify_3822.py"), "--checks-only", "--manifest", str(mp), "--report", str(rep_base), "--csv", str(csv_base)]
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
        print("[T" + tag + "] inject=" + inject)
        print("[T" + tag + "] expected=" + ",".join(expected) + " actual=" + ",".join(fails) + " rc=" + str(r.returncode) + " extra_n=" + str(len(extra_f)) + " verdict=" + ("OK" if verdict else "FAIL"))
        if extra:
            print("[T" + tag + "] " + extra)
        if extra_f:
            print("[T" + tag + "] extra-fails=" + ",".join(extra_f))
        results.append({"tag": tag, "inject": inject, "expected": expected, "actual": fails, "rc": r.returncode, "extra_n": len(extra_f), "verdict": bool(verdict), "recovered": True})
        return verdict
    def mu_t1(d):
        for r in d["records"]:
            if r["tr_code"] == "H00016":
                r["source"]["source_level"] = "L1"
        return "changed=H00016 L3->L1"
    def mu_t2(d):
        d["records"] = [r for r in d["records"] if r["tr_code"] != "H00922"]
        return "deleted=H00922 remaining=" + str(len(d["records"]))
    def mu_t3(d):
        for r in d["records"]:
            if r["tr_code"] == "H00300":
                r["data"]["dup_dates"] = ["20041231"]
        return "injected=dup date into H00300 manifest only"
    def mu_t4(d):
        for r in d["records"]:
            if r["tr_code"] == "H00016":
                r["return_basis"] = "net_total_return"
        return "changed=H00016 basis"
    def mu_t5(d):
        for r in d["records"]:
            if r["tr_code"] == "H00300":
                r["publication"]["publication_status"] = "2026-11-27"
        return "forged=H00300 publication date"
    def mu_t6(d):
        for r in d["records"]:
            if r["tr_code"] == "H00905":
                r["data"]["rows"] = int(r["data"]["rows"]) + 1
        return "changed=H00905 rows+1"
    def mu_t7(d):
        for r in d["records"]:
            if r["tr_code"] == "H00906":
                r["file"]["sha256"] = "0" * 64
        return "zeroed=H00906 sha, file untouched"
    def mu_t8(d):
        for r in d["records"]:
            if r["tr_code"] == "N00012":
                r["quality"]["grade"] = "Q2"
        d["counts"]["Q2"] = int(d["counts"]["Q2"]) + 1
        d["counts"]["Q4"] = int(d["counts"]["Q4"]) - 1
        return "changed=N00012 Q4->Q2 with counts adjusted"
    oks = []
    oks.append(run_one("1", "source L3->L1", ["C03"], mu_t1))
    oks.append(run_one("2", "delete candidate", ["C01", "C07", "C09"], mu_t2))
    oks.append(run_one("3", "inject dup date", ["C08"], mu_t3))
    oks.append(run_one("4", "basis tamper", ["C05"], mu_t4))
    oks.append(run_one("5", "forge publication date", ["C06"], mu_t5))
    oks.append(run_one("6", "rows tamper", ["C08"], mu_t6))
    oks.append(run_one("7", "zero sha", ["C02"], mu_t7))
    oks.append(run_one("8", "Q4->Q2", ["C07", "C09"], mu_t8))
    return results, all(oks)
def main():
    mp = pick_arg("--manifest", DEF_M)
    rp = pick_arg("--report", DEF_R)
    cp = pick_arg("--csv", DEF_C)
    only = "--checks-only" in sys.argv
    m = json.loads(Path(mp).read_text(encoding="utf-8"))
    rep_text = Path(rp).read_text(encoding="utf-8") if Path(rp).exists() else ""
    csv_text = Path(cp).read_text(encoding="utf-8-sig") if Path(cp).exists() else ""
    rows = None
    if Path(cp).exists():
        with open(cp, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
    passed, failed = run_checks(m, rep_text, rows)
    for cid in passed:
        print("OK   " + cid)
    for cid, short, detail in failed:
        print("FAIL " + cid + " " + short + (" " + detail if detail else ""))
    print("PASS-N=" + str(len(passed)) + " FAIL-N=" + str(len(failed)))
    if only:
        sys.exit(0 if not failed else 1)
    results, neg_ok = neg_tests(m, rep_text, csv_text)
    print("NEG-PASS=" + str(sum(1 for x in results if x["verdict"])) + " NEG-FAIL=" + str(sum(1 for x in results if not x["verdict"])))
    p2, f2 = run_checks(m, rep_text, rows)
    print("BASELINE-RERUN PASS-N=" + str(len(p2)) + " FAIL-N=" + str(len(f2)))
    total_ok = (not failed) and neg_ok and (not f2)
    print("FINAL: " + ("PASS" if total_ok else "FAIL"))
    sys.exit(0 if total_ok else 1)
if __name__ == "__main__":
    main()
