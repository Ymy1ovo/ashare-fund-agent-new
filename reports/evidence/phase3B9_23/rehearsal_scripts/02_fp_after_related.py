import hashlib, sqlite3
from pathlib import Path
p=Path(r"D:\ymy\jj-agent\data\fund_agent.db")
print("sha",hashlib.sha256(p.read_bytes()).hexdigest())
print("size",p.stat().st_size,"mtime_ns",p.stat().st_mtime_ns)
c=sqlite3.connect("file:"+p.as_posix()+"?mode=ro",uri=True)
print("integrity",c.execute("pragma integrity_check").fetchone()[0])
print("tables",c.execute("select count(*) from sqlite_master where type='table'").fetchone()[0])
print("portfolio",{t:c.execute(f"select count(*) from {t}").fetchone()[0] for t in ("portfolio","portfolio_holding","portfolio_snapshot","portfolio_snapshot_holding")})
c.close()
