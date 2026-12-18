import hashlib, json, sqlite3
from pathlib import Path
root=Path(r"D:\ymy\jj-agent"); ev=root/"reports"/"evidence"/"phase3B9_22"
backup=root/"data"/"backups"/"phase3b9_22"/"fund_agent_pre_portfolio_migration_20261218_130845.db"
def sha(p):
    h=hashlib.sha256()
    with open(p,"rb") as f:
        for c in iter(lambda:f.read(8*1024*1024),b""): h.update(c)
    return h.hexdigest()
before=json.loads((ev/"formal_before.json").read_text(encoding="utf-8"))
c=sqlite3.connect("file:"+backup.as_posix()+"?mode=ro",uri=True); c.execute("PRAGMA temp_store=MEMORY")
tables=[r[0] for r in c.execute("select name from sqlite_master where type='table' order by name")]
schema={t:c.execute("select sql from sqlite_master where type='table' and name=?",(t,)).fetchone()[0] for t in tables}
counts={t:c.execute(f'select count(*) from "{t}"').fetchone()[0] for t in tables}
hashdiff=[]
for t in before["tables"]:
    h=hashlib.sha256()
    for row in c.execute(f'SELECT * FROM "{t}" ORDER BY rowid'):
        h.update(repr(tuple(row)).encode("utf-8")); h.update(b"\n")
    if h.hexdigest()!=before["content_hashes"][t] or counts[t]!=before["row_counts"][t] or schema[t]!=before["schema"][t]["sql"]:
        hashdiff.append(t)
result={
 "backup_path":str(backup),"backup_sha256":sha(backup),"backup_size":backup.stat().st_size,
 "integrity_check":c.execute("pragma integrity_check").fetchone()[0],
 "tables":len(tables),"portfolio_tables":[t for t in tables if t.startswith("portfolio")],
 "tables_identical_to_before":len(hashdiff)==0,"diff_tables":hashdiff,
 "key_counts":{k:counts[k] for k in ("fund_master","fund_share_classes","fund_nav_daily","fund_aum_history")},
 "nav_max_date":c.execute("select max(nav_date) from fund_nav_daily").fetchone()[0]}
c.close()
(ev/"backup_verification.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps(result,ensure_ascii=False,indent=2))
