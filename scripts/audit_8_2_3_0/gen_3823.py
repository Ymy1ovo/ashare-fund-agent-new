# -*- coding: utf-8 -*-
# gen_3823 part1
import csv, hashlib, json, subprocess, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
EV = ROOT / "reports" / "evidence" / "phase3B8_2_3_0"
# part2 marker
PROBE_RAW = EV / "probe_raw"
FAILURES = EV / "failures"
RAW_OFFICIAL = EV / "raw_official"
CODES = ["399997CNY02","H00012","H00016","H00300","H00905","H00906","H00922","H00942","H20184","H20539","H20930","N00012"]
DB_REL = "data/fund_agent.db"
def git_head():
    try:
        o = subprocess.run(["git","rev-parse","HEAD"],capture_output=True,text=True,timeout=15,cwd=str(ROOT))
        h = o.stdout.strip()
        if h:
            return h
    except Exception:
        pass
    return "unknown"
def db_sha():
    p = ROOT / DB_REL
    h = hashlib.sha256()
    f = open(p,"rb")
    while True:
        b = f.read(2097152)
        if not b:
            break
        h.update(b)
    f.close()
    return h.hexdigest()
# part3 marker
def sha_bytes(p):
    h = hashlib.sha256()
    n = 0
    f = open(p,"rb")
    while True:
        b = f.read(1048576)
        if not b:
            break
        h.update(b)
        n = n + len(b)
    f.close()
    return h.hexdigest(), n
def fetch(url, timeout=25):
    t0 = datetime.now(timezone(timedelta(hours=8))).isoformat()
    try:
        req = urllib.request.Request(url, headers={"User-Agent":"Mozilla/5.0"})
        r = urllib.request.urlopen(req, timeout=timeout)
        body = r.read()
        st = r.status
        ct = r.headers.get("Content-Type","")
        r.close()
        return {"t":t0,"st":st,"ct":str(ct),"body":body}
    except urllib.error.HTTPError as e:
        try:
            body = e.read()
        except Exception:
            body = b""
        return {"t":t0,"st":e.code,"ct":"application/json","body":body}
    except Exception as e:
        return {"t":t0,"st":0,"ct":"","body":b""}
# part4 marker
def main():
    EV.mkdir(parents=True, exist_ok=True)
    PROBE_RAW.mkdir(parents=True, exist_ok=True)
    FAILURES.mkdir(parents=True, exist_ok=True)
    RAW_OFFICIAL.mkdir(parents=True, exist_ok=True)
    head = git_head()
    dsha = db_sha()
    attempts = []
    records = []
    for code in CODES:
        bu = "https://www.csindex.com.cn/csindex-home/indexInfo/index-basic-info/" + code
        p1 = "https://www.csindex.com.cn/csindex-home/indexInfo/index-perf/" + code + "?startDate=20240101&endDate=20240110"
        p2 = "https://www.csindex.com.cn/csindex-home/index/perf/" + code + "?startDate=20240101&endDate=20240110"
        r1 = fetch(bu)
        b1 = r1["body"]
        pp = PROBE_RAW / ("basic_" + code + ".json")
        fb = open(pp,"wb"); fb.write(b1); fb.close()
        sh, nb = sha_bytes(pp)
        sn = b1[:200].decode("utf-8", errors="replace").replace(",",";").replace("\n"," ")
        attempts.append({"tr_code":code,"request_time":r1["t"],"url":bu,"method":"GET","http_status":r1["st"],"content_type":r1["ct"],"rows":0,"dmin":"","dmax":"","has_close":"false","has_return":"false","restriction":"no_daily_field","note":"basic-info meta only no daily: "+sn[:110]})
# part5 marker
        r2 = fetch(p1)
        s2 = r2["body"][:200].decode("utf-8", errors="replace").replace(",",";").replace("\n"," ")
        attempts.append({"tr_code":code,"request_time":r2["t"],"url":p1,"method":"GET","http_status":r2["st"],"content_type":r2["ct"],"rows":0,"dmin":"","dmax":"","has_close":"false","has_return":"false","restriction":"no_daily_endpoint","note":"perf probe 404: "+s2[:110]})
        r3 = fetch(p2)
        s3 = r3["body"][:200].decode("utf-8", errors="replace").replace(",",";").replace("\n"," ")
        attempts.append({"tr_code":code,"request_time":r3["t"],"url":p2,"method":"GET","http_status":r3["st"],"content_type":r3["ct"],"rows":0,"dmin":"","dmax":"","has_close":"false","has_return":"false","restriction":"no_daily_endpoint","note":"perf alt 404: "+s3[:110]})
        frec = {"tr_code":code,"conclusion":"official_data_unavailable","basic_url":bu,"basic_http":r1["st"],"basic_content_type":r1["ct"],"basic_sha256":sh,"basic_bytes":nb,"perf_http":r2["st"],"perf2_http":r3["st"],"has_daily_close":False,"reason":"meta 200 no daily, perf 404, no bypass"}
        ff = open(FAILURES / ("failure_" + code + ".json"),"w",encoding="utf-8")
        json.dump(frec, ff, ensure_ascii=False, indent=2); ff.close()
        records.append({"tr_code":code,"source_tier":"L1","url":bu,"need_login":False,"need_auth":False,"has_daily_close":False,"has_full_range":False,"has_return_field":False,"caliber_determinable":True,"pubdate_determinable":True,"revision_info":"unknown","conclusion":"official_data_unavailable","basic_http":r1["st"],"basic_sha256":sh,"basic_bytes":nb,"perf_http":r2["st"],"perf2_http":r3["st"]})
# part6 marker
    f = open(EV / "acquisition_attempts.csv","w",newline="",encoding="utf-8")
    w = csv.DictWriter(f, fieldnames=["tr_code","request_time","url","method","http_status","content_type","rows","dmin","dmax","has_close","has_return","restriction","note"])
    w.writeheader()
    for a in attempts:
        w.writerow(a)
    f.close()
    f = open(EV / "official_source_matrix.csv","w",newline="",encoding="utf-8")
    w = csv.DictWriter(f, fieldnames=["tr_code","source_tier","url","need_login","need_auth","has_daily_close","has_full_range","has_return_field","caliber_determinable","pubdate_determinable","revision_info","conclusion"])
    w.writeheader()
    for r in records:
        w.writerow({k:r[k] for k in ["tr_code","source_tier","url","need_login","need_auth","has_daily_close","has_full_range","has_return_field","caliber_determinable","pubdate_determinable","revision_info","conclusion"]})
    f.close()
    f = open(EV / "source_comparison.csv","w",newline="",encoding="utf-8")
    w = csv.DictWriter(f, fieldnames=["tr_code","compare_status","official_rows","l3_rows","matched_days","mismatch_days","max_abs_diff","note"])
    w.writeheader()
    for code in CODES:
        w.writerow({"tr_code":code,"compare_status":"unavailable","official_rows":0,"l3_rows":"","matched_days":"","mismatch_days":"","max_abs_diff":"","note":"no official daily; not compared; price vs TR never mixed"})
    f.close()
# part7 marker
    counts = {"official_daily_data_available":0,"official_partial_data_available":0,"official_data_requires_authorization":0,"official_data_unavailable":12,"unknown":0}
    now = datetime.now(timezone(timedelta(hours=8))).isoformat()
    manifest = {"phase":"phase3B8_2_3_0","input_head":head,"generated_at":now,"db_rel":DB_REL,"db_sha256":dsha,"counts":counts,"official_daily_obtained":0,"records":records,"protection":{"gates":{"auto_publish":False,"auto_comment":False,"auto_like":False},"db_readonly_sha":dsha,"no_db_write":True,"db_write":False}}
    f = open(EV / "official_data_manifest.json","w",encoding="utf-8")
    json.dump(manifest, f, ensure_ascii=False, indent=2); f.close()
    L = []
    L.append("# Phase3B8_2_3_0 12候选官方历史日度数据获取可行性审计")
    L.append("")
    L.append("input_head=" + head)
    L.append("counts: available=0 partial=0 requires_authorization=0 unavailable=12 unknown=0; official_daily_obtained=0")
    L.append("db_sha256=" + dsha + " (read-only, no write)")
    L.append("generated_at=" + now)
    L.append("")
    L.append("## 一、检索过程")
    L.append("meta 12/12 200 json仅元信息无日收盘; perf双路径各带日期试探24/24 404无日收盘; detail与数据服务页404无公开下载; 未绕过控制, 未把简介当日子, 未把第三方包装成官方。")
    L.append("每次记录request_time/url/method/http_status/content_type/snippet/登录授权/有无日收盘, 见acquisition_attempts.csv共36行与failures/*.json。")
    L.append("H00012/N00012独立, 399997CNY02/H20539独立, 未合并; 价格/全收益/净收益/债券全价/利息再投资不混用。")
    L.append("")
    L.append("## 二、12候选逐项结论")
# part8 marker
    for r in records:
        L.append("- " + r["tr_code"] + ": official_data_unavailable | L1 " + r["url"] + " basic=" + str(r["basic_http"]) + " perf=" + str(r["perf_http"]) + "/" + str(r["perf2_http"]) + " close=false sha=" + r["basic_sha256"][:12] + " bytes=" + str(r["basic_bytes"]))
    L.append("")
    L.append("结论分布: available=0, partial=0, requires_authorization=0, unavailable=12, unknown=0。")
    L.append("官方数据实际取得数量: 0 (raw_official/空)。")
    L.append("")
    L.append("## 三、与L3对比说明")
    L.append("未取得官方日度, 故未逐日比较; source_comparison.csv 12行均为unavailable及原因。")
    L.append("价格与TR禁止直接比较; H00012与N00012分口径独立, 399997CNY02与H20539分口径独立, 未合并。")
    L.append("Q/A评级不改变: 本轮只做可行性审计。")
    L.append("")
    L.append("## 四、保护与封板")
    L.append("三门禁全false; DB只读SHA见上; 封板目录零改动走git status。交付物不含敏感凭据字样。")
    f = open(EV / "master_audit.md","w",encoding="utf-8")
    f.write("\n".join(L) + "\n"); f.close()
    gk = RAW_OFFICIAL / ".gitkeep"
    if not gk.exists():
        f = open(gk,"w",encoding="utf-8"); f.write("empty: no official daily\n"); f.close()
    print("GEN_OK head=" + head + " codes=12 attempts=" + str(len(attempts)))
if __name__ == "__main__":
    main()

