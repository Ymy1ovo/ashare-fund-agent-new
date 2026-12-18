import hashlib, json, sqlite3, sys
from pathlib import Path
sys.path.insert(0, r"D:\ymy\jj-agent")
root=Path(r"D:\ymy\jj-agent"); db=root/"data"/"fund_agent.db"; ev=root/"reports"/"evidence"/"phase3B9_24_1"
def sha(p):
    h=hashlib.sha256()
    with open(p,"rb") as f:
        for c in iter(lambda:f.read(8*1024*1024),b""): h.update(c)
    return h.hexdigest()
st=db.stat(); c=sqlite3.connect("file:"+db.as_posix()+"?mode=ro",uri=True); c.execute("PRAGMA temp_store=MEMORY")
def one(sql):
    r=c.execute(sql).fetchone(); return r[0] if r else None
snap={"db":{"path":str(db),"sha256":sha(db),"size":st.st_size,"mtime_ns":st.st_mtime_ns,"integrity_check":c.execute("pragma integrity_check").fetchone()[0]},
 "table_count":one("select count(*) from sqlite_master where type='table'"),
 "portfolio_counts":{t:one(f'select count(*) from "{t}"') for t in ("portfolio","portfolio_holding","portfolio_snapshot","portfolio_snapshot_holding")},
 "backtest_runs":one("select count(*) from backtest_runs"),"validation_runs":one("select count(*) from validation_runs"),
 "nav_max":one("select max(nav_date) from fund_nav_daily"),
 "sidecars":{s:Path(str(db)+s).exists() for s in ("-wal","-shm","-journal")}}
c.close()
froot=root/"data"/"forward_observation"; agg=hashlib.sha256(); n=0
for f in sorted((froot/"responses").rglob("*")):
    if f.is_file(): agg.update(f.relative_to(froot).as_posix().encode()); agg.update(hashlib.sha256(f.read_bytes()).digest()); n+=1
snap["forward"]={"registry_sha256":sha(froot/"registry.json"),"response_files":n,"response_set_sha256":agg.hexdigest()}
from app.gates import get_gate_state
snap["gates"]=get_gate_state()
before=json.loads((ev/"formal_before.json").read_text(encoding="utf-8"))
snap["unchanged"]={k:(snap["db"][k]==before["db"][k]) for k in ("sha256","size","mtime_ns","integrity_check")}
snap["unchanged"].update({"forward":snap["forward"]==before["forward"],"portfolio":snap["portfolio_counts"]==before["portfolio_counts"],"backtest_runs":snap["backtest_runs"]==before["backtest_runs"],"validation_runs":snap["validation_runs"]==before["validation_runs"],"gates":snap["gates"]==before["gates"]})
(ev/"formal_after.json").write_text(json.dumps(snap,ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps({"db":snap["db"],"unchanged":snap["unchanged"],"gates":snap["gates"]},ensure_ascii=False,indent=2))
