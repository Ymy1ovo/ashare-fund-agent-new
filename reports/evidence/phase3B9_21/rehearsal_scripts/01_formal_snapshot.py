import hashlib, json, sqlite3, sys
from pathlib import Path
root = Path(r"D:\ymy\jj-agent")
db = root / "data" / "fund_agent.db"
out = root / "reports" / "evidence" / "phase3B9_21"
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(8*1024*1024), b""): h.update(c)
    return h.hexdigest()
st = db.stat()
c = sqlite3.connect("file:" + db.as_posix() + "?mode=ro", uri=True); c.execute("PRAGMA temp_store = MEMORY")
tables = [r[0] for r in c.execute("select name from sqlite_master where type='table' order by name")]
schema = {}
for t in tables:
    cols = [(r[1], r[2], r[3], r[4], r[5]) for r in c.execute(f"PRAGMA table_info({t})")]
    sql = c.execute("select sql from sqlite_master where type='table' and name=?", (t,)).fetchone()[0]
    schema[t] = {"columns": cols, "sql": sql}
indexes = [r[0] for r in c.execute("select name from sqlite_master where type='index' order by name")]
triggers = [r[0] for r in c.execute("select name from sqlite_master where type='trigger' order by name")]
views = [r[0] for r in c.execute("select name from sqlite_master where type='view' order by name")]
counts = {t: c.execute(f"select count(*) from \"{t}\"").fetchone()[0] for t in tables}
nav_max = c.execute("select max(nav_date) from fund_nav_daily").fetchone()[0]
nav_kind = c.execute("select nav_kind, count(*), min(nav_date), max(nav_date) from fund_nav_daily group by nav_kind").fetchall()
master_max = c.execute("select max(fund_code_primary) from fund_master").fetchone()[0]
c.close()
froot = root / "data" / "forward_observation"
reg_sha = sha(froot / "registry.json")
agg = hashlib.sha256(); n = 0
for f in sorted((froot / "responses").rglob("*")):
    if f.is_file():
        agg.update(f.relative_to(froot).as_posix().encode()); agg.update(hashlib.sha256(f.read_bytes()).digest()); n += 1
snap = {
 "db": {"path": str(db), "sha256": sha(db), "size": st.st_size, "mtime_ns": st.st_mtime_ns,
        "integrity_check": sqlite3.connect("file:"+db.as_posix()+"?mode=ro",uri=True).execute("pragma integrity_check").fetchone()[0]},
 "tables": tables, "table_count": len(tables), "schema": schema, "indexes": indexes, "triggers": triggers, "views": views,
 "row_counts": counts,
 "fund_nav_max_date": nav_max, "fund_nav_by_kind": nav_kind, "fund_master_max_code": master_max,
 "portfolio_tables_present": [t for t in tables if t.lower().startswith("portfolio")],
 "forward": {"registry_sha256": reg_sha, "response_files": n, "response_set_sha256": agg.hexdigest()},
}
(out / "formal_before.json").write_text(json.dumps(snap, ensure_ascii=False, indent=2), encoding="utf-8")
print("DB", snap["db"])
print("tables", len(tables), "indexes", len(indexes), "triggers", len(triggers), "views", len(views))
print("portfolio tables", snap["portfolio_tables_present"])
print("nav max", nav_max, "by kind", nav_kind)
print("forward", snap["forward"])
print("key counts", {k: counts[k] for k in ("fund_master","fund_share_classes","fund_nav_daily","fund_aum_history","fund_fee_rules","fund_subscription_status") if k in counts})
