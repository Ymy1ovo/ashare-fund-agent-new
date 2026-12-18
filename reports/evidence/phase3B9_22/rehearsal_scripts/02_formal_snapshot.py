import hashlib, json, sqlite3, sys
from pathlib import Path
sys.path.insert(0, r"D:\ymy\jj-agent")
root = Path(r"D:\ymy\jj-agent")
from app.config import settings
db = Path(settings.database_path).resolve()
ev = root / "reports" / "evidence" / "phase3B9_22"
def sha(p):
    h=hashlib.sha256()
    with open(p,"rb") as f:
        for c in iter(lambda:f.read(8*1024*1024),b""): h.update(c)
    return h.hexdigest()
st=db.stat()
c=sqlite3.connect("file:"+db.as_posix()+"?mode=ro",uri=True); c.execute("PRAGMA temp_store=MEMORY")
tables=[r[0] for r in c.execute("select name from sqlite_master where type='table' order by name")]
schema={}
for t in tables:
    schema[t]={"columns":[(r[1],r[2],r[3],r[4],r[5]) for r in c.execute(f"PRAGMA table_info({t})")],
               "sql":c.execute("select sql from sqlite_master where type='table' and name=?",(t,)).fetchone()[0]}
indexes=[[r[0],r[1],r[2]] for r in c.execute("select name,tbl_name,sql from sqlite_master where type='index' order by name")]
counts={t:c.execute(f'select count(*) from "{t}"').fetchone()[0] for t in tables}
# 所有原表逐行内容指纹（迁移后与之比较）
content_hashes={}
for t in tables:
    h=hashlib.sha256()
    for row in c.execute(f'SELECT * FROM "{t}" ORDER BY rowid'):
        h.update(repr(tuple(row)).encode("utf-8")); h.update(b"\n")
    content_hashes[t]=h.hexdigest()
snap={"db":{"path":str(db),"resolved":str(db.resolve()),"sha256":sha(db),"size":st.st_size,"mtime_ns":st.st_mtime_ns,
            "integrity_check":c.execute("pragma integrity_check").fetchone()[0],"journal_mode":c.execute("pragma journal_mode").fetchone()[0]},
      "tables":tables,"table_count":len(tables),"schema":schema,"indexes":indexes,
      "row_counts":counts,"content_hashes":content_hashes,
      "fund_nav_max_date":c.execute("select max(nav_date) from fund_nav_daily").fetchone()[0],
      "portfolio_tables_present":[t for t in tables if t.lower().startswith("portfolio")]}
c.close()
froot=root/"data"/"forward_observation"
agg=hashlib.sha256(); n=0
for f in sorted((froot/"responses").rglob("*")):
    if f.is_file(): agg.update(f.relative_to(froot).as_posix().encode()); agg.update(hashlib.sha256(f.read_bytes()).digest()); n+=1
snap["forward"]={"registry_sha256":sha(froot/"registry.json"),"response_files":n,"response_set_sha256":agg.hexdigest()}
snap["sidecars"]={s: (Path(str(db)+s).exists(), Path(str(db)+s).stat().st_size if Path(str(db)+s).exists() else None) for s in ("-wal","-shm","-journal")}
(ev/"formal_before.json").write_text(json.dumps(snap,ensure_ascii=False,indent=2),encoding="utf-8")
print("DB", snap["db"]); print("tables", len(tables), "indexes", len(indexes), "portfolio", snap["portfolio_tables_present"])
print("sidecars", snap["sidecars"]); print("nav max", snap["fund_nav_max_date"]); print("forward", snap["forward"])
print("key counts", {k:counts[k] for k in ("fund_master","fund_share_classes","fund_nav_daily","fund_aum_history","fund_fee_rules","fund_subscription_status")})
