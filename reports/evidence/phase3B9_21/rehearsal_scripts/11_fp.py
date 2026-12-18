import hashlib, sqlite3
from pathlib import Path
p=Path(r"D:\ymy\jj-agent\logs\b921_rehearsal\rehearsal_copy.db")
c=sqlite3.connect("file:"+p.as_posix()+"?mode=ro",uri=True); c.execute("PRAGMA temp_store=MEMORY")
print("copy sha before legacy entry:", hashlib.sha256(p.read_bytes()).hexdigest())
print("tables:", c.execute("select count(*) from sqlite_master where type='table'").fetchone()[0], "portfolio rows:", c.execute("select count(*) from portfolio").fetchone()[0])
c.close()
