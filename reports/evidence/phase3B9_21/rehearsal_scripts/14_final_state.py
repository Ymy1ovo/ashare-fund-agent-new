import hashlib, json, sqlite3
from pathlib import Path
root=Path(r"D:\ymy\jj-agent"); ev=root/"reports"/"evidence"/"phase3B9_21"
copy=root/"logs"/"b921_rehearsal"/"rehearsal_copy.db"
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
c=sqlite3.connect("file:"+copy.as_posix()+"?mode=ro",uri=True); c.execute("PRAGMA temp_store=MEMORY")
state={"sha256":sha(copy),"size":copy.stat().st_size,"integrity":c.execute("pragma integrity_check").fetchone()[0],
 "tables":c.execute("select count(*) from sqlite_master where type='table'").fetchone()[0],
 "portfolio_tables":[r[0] for r in c.execute("select name from sqlite_master where type='table' and name like 'portfolio%' order by name")],
 "portfolio_rows":c.execute("select count(*) from portfolio").fetchone()[0],"holding_rows":c.execute("select count(*) from portfolio_holding").fetchone()[0],
 "snapshot_rows":c.execute("select count(*) from portfolio_snapshot").fetchone()[0],"snapshot_holding_rows":c.execute("select count(*) from portfolio_snapshot_holding").fetchone()[0],
 "holdings":[tuple(r) for r in c.execute("select holding_id,fund_code,fund_name,market_value,match_status from portfolio_holding order by holding_id")],
 "snapshots":[tuple(r) for r in c.execute("select snapshot_id,snapshot_date,note from portfolio_snapshot order by snapshot_id")]}
c.close(); (ev/"rehearsal_final_state.json").write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps(state,ensure_ascii=False))
formal=root/"data"/"fund_agent.db"
print("FORMAL_AFTER_SHA", sha(formal), "size", formal.stat().st_size, "mtime_ns", formal.stat().st_mtime_ns)
