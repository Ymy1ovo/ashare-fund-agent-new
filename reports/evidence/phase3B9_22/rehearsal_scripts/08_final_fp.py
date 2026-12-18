import hashlib, json, sqlite3
from pathlib import Path
p=Path(r"D:\ymy\jj-agent\data\fund_agent.db")
def sha(x): return hashlib.sha256(Path(x).read_bytes()).hexdigest()
c=sqlite3.connect("file:"+p.as_posix()+"?mode=ro",uri=True); c.execute("PRAGMA temp_store=MEMORY")
print("sha", sha(p)); print("size", p.stat().st_size, "mtime_ns", p.stat().st_mtime_ns)
print("integrity", c.execute("pragma integrity_check").fetchone()[0], "fk", c.execute("pragma foreign_key_check").fetchall())
print("tables", c.execute("select count(*) from sqlite_master where type='table'").fetchone()[0])
print("portfolio counts", {t:c.execute(f"select count(*) from {t}").fetchone()[0] for t in ("portfolio","portfolio_holding","portfolio_snapshot","portfolio_snapshot_holding")})
print("nav rows/max", c.execute("select count(*),max(nav_date) from fund_nav_daily").fetchone())
print("sidecars", {s:Path(str(p)+s).exists() for s in ("-wal","-shm","-journal")})
c.close()
