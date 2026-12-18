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
def one(sql):
    r=c.execute(sql).fetchone(); return r[0] if r else None
labels={"formal_true":0,"formal_false":0,"missing":0,"basis_formal":0}
for (raw,) in c.execute("select summary_json from backtest_runs"):
    try: s=json.loads(raw) if raw else {}
    except Exception: s={}
    if not isinstance(s,dict): s={}
    v=s.get("formal_valuation")
    if v is True: labels["formal_true"]+=1
    elif v is False: labels["formal_false"]+=1
    else: labels["missing"]+=1
    if s.get("accounting_basis")=="formal_receivable": labels["basis_formal"]+=1
snap={"db":{"path":str(db),"sha256":sha(db),"size":st.st_size,"mtime_ns":st.st_mtime_ns,
            "integrity_check":c.execute("pragma integrity_check").fetchone()[0],
            "journal_mode":c.execute("pragma journal_mode").fetchone()[0]},
      "table_count":one("select count(*) from sqlite_master where type='table'"),
      "portfolio_counts":{t:one(f'select count(*) from "{t}"') for t in ("portfolio","portfolio_holding","portfolio_snapshot","portfolio_snapshot_holding")},
      "key_counts":{t:one(f'select count(*) from "{t}"') for t in ("fund_master","fund_share_classes","fund_nav_daily","backtest_runs","validation_runs")},
      "backtest_summary_labels":labels,
      "validation_status_counts":[[r[0],r[1],r[2]] for r in c.execute("select status, coalesce(conclusion,'<null>'), count(*) from validation_runs group by 1,2 order by 1,2")],
      "nav_max_date":one("select max(nav_date) from fund_nav_daily"),
      "sidecars":{s:Path(str(db)+s).exists() for s in ("-wal","-shm","-journal")}}
c.close()
froot=root/"data"/"forward_observation"; agg=hashlib.sha256(); n=0
for f in sorted((froot/"responses").rglob("*")):
    if f.is_file(): agg.update(f.relative_to(froot).as_posix().encode()); agg.update(hashlib.sha256(f.read_bytes()).digest()); n+=1
snap["forward"]={"registry_sha256":sha(froot/"registry.json"),"response_files":n,"response_set_sha256":agg.hexdigest()}
from app.gates import get_gate_state
from app.fund.benchmark_engine.service import overall_gate
snap["gates_after"]={"get_gate_state":get_gate_state(),"overall_gate":overall_gate()}
before=json.loads((ev/"formal_before.json").read_text(encoding="utf-8"))
snap["unchanged"]={
 "db_sha256":snap["db"]["sha256"]==before["db"]["sha256"],
 "db_size":snap["db"]["size"]==before["db"]["size"],
 "db_mtime_ns":snap["db"]["mtime_ns"]==before["db"]["mtime_ns"],
 "forward":snap["forward"]==before["forward"],
 "backtest_labels":snap["backtest_summary_labels"]==before["backtest_summary_labels"],
 "validation_status_counts":snap["validation_status_counts"]==before["validation_status_counts"],
 "portfolio_counts":snap["portfolio_counts"]==before["portfolio_counts"],
}
(ev/"formal_after.json").write_text(json.dumps(snap,ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps({"db":snap["db"],"tables":snap["table_count"],"portfolio":snap["portfolio_counts"],"labels":labels,"unchanged":snap["unchanged"],"gates":snap["gates_after"]},ensure_ascii=False,indent=2))
