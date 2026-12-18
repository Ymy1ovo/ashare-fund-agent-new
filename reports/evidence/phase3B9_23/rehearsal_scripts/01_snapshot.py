import hashlib, json, sqlite3, sys
from pathlib import Path
sys.path.insert(0, r"D:\ymy\jj-agent")
root=Path(r"D:\ymy\jj-agent"); db=root/"data"/"fund_agent.db"; ev=root/"reports"/"evidence"/"phase3B9_23"
def sha(p):
    h=hashlib.sha256()
    with open(p,"rb") as f:
        for c in iter(lambda:f.read(8*1024*1024),b""): h.update(c)
    return h.hexdigest()
st=db.stat(); c=sqlite3.connect("file:"+db.as_posix()+"?mode=ro",uri=True); c.execute("PRAGMA temp_store=MEMORY")
def q(sql,args=()):
    try: return c.execute(sql,args).fetchall()
    except Exception as e: return [["ERROR",str(e)]]
def one(sql,args=()):
    r=q(sql,args); return r[0][0] if r and r[0] else None
tables=[r[0] for r in c.execute("select name from sqlite_master where type='table' order by name")]
snap={
 "db":{"path":str(db),"sha256":sha(db),"size":st.st_size,"mtime_ns":st.st_mtime_ns,"integrity_check":c.execute("pragma integrity_check").fetchone()[0],"journal_mode":c.execute("pragma journal_mode").fetchone()[0]},
 "tables":tables,"table_count":len(tables),
 "portfolio_counts":{t:one(f'select count(*) from "{t}"') for t in tables if t.startswith("portfolio")},
 "key_counts":{t:one(f'select count(*) from "{t}"') for t in ("fund_master","fund_share_classes","fund_nav_daily","backtest_runs","validation_runs") if t in tables},
 "backtest_formal_counts": q("select coalesce(accounting_version,'<null>'), count(*) from backtest_runs group by 1 order by 1") if "backtest_runs" in tables else [],
 "backtest_total": one("select count(*) from backtest_runs") if "backtest_runs" in tables else None,
 "validation_status_counts": q("select status, coalesce(conclusion,'<null>'), count(*) from validation_runs group by 1,2 order by 1,2") if "validation_runs" in tables else [],
 "validation_accounting_counts": q("select coalesce(accounting_version,'<null>'), count(*) from validation_runs group by 1 order by 1") if "validation_runs" in tables else [],
 "nav_max_date": one("select max(nav_date) from fund_nav_daily"),
 "sidecars":{s:Path(str(db)+s).exists() for s in ("-wal","-shm","-journal")},
}
# summary_json 内 formal 标签（只读统计，不改库）
labels={"formal_true":0,"formal_false":0,"missing":0,"basis_formal":0}
if "backtest_runs" in tables:
    for (raw,) in c.execute("select summary_json from backtest_runs"):
        try: s=json.loads(raw) if raw else {}
        except Exception: s={}
        if not isinstance(s,dict): s={}
        v=s.get("formal_valuation")
        if v is True: labels["formal_true"]+=1
        elif v is False: labels["formal_false"]+=1
        else: labels["missing"]+=1
        if s.get("accounting_basis")=="formal_receivable": labels["basis_formal"]+=1
snap["backtest_summary_labels"]=labels
c.close()
froot=root/"data"/"forward_observation"; agg=hashlib.sha256(); n=0
for f in sorted((froot/"responses").rglob("*")):
    if f.is_file(): agg.update(f.relative_to(froot).as_posix().encode()); agg.update(hashlib.sha256(f.read_bytes()).digest()); n+=1
snap["forward"]={"registry_sha256":sha(froot/"registry.json"),"response_files":n,"response_set_sha256":agg.hexdigest()}
from app.fund.benchmark_engine.service import overall_gate
from app.fund.benchmark_engine.integration import gate_state
snap["gates_before"]={"overall_gate":overall_gate(),"integration_gate_state":gate_state()}
(ev/"formal_before.json").write_text(json.dumps(snap,ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps({"db":snap["db"],"tables":snap["table_count"],"portfolio_counts":snap["portfolio_counts"],"backtest_total":snap["backtest_total"],"labels":labels,"validation_status_counts":snap["validation_status_counts"],"forward":snap["forward"],"gates":snap["gates_before"]},ensure_ascii=False,indent=2))
