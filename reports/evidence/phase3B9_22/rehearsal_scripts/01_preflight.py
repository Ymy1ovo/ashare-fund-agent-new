import hashlib, json, sqlite3, sys, os
from pathlib import Path
sys.path.insert(0, r"D:\ymy\jj-agent")
from app.config import settings
p = Path(settings.database_path)
print("configured_database_path", p)
print("resolved", p.resolve())
print("exists", p.exists(), "is_file", p.is_file())
for suffix in ("", "-wal", "-shm", "-journal"):
    q = Path(str(p) + suffix)
    print("sidecar", suffix or "(main)", q.exists(), q.stat().st_size if q.exists() else None)
if p.exists():
    h=hashlib.sha256()
    with open(p,"rb") as f:
        for c in iter(lambda:f.read(8*1024*1024),b""): h.update(c)
    st=p.stat(); print("sha256",h.hexdigest(),"size",st.st_size,"mtime_ns",st.st_mtime_ns)
    c=sqlite3.connect("file:"+p.resolve().as_posix()+"?mode=ro",uri=True); c.execute("PRAGMA temp_store=MEMORY")
    print("integrity", c.execute("pragma integrity_check").fetchone()[0])
    print("journal_mode", c.execute("pragma journal_mode").fetchone()[0])
    print("tables", c.execute("select count(*) from sqlite_master where type='table'").fetchone()[0])
    print("portfolio_tables", [r[0] for r in c.execute("select name from sqlite_master where type='table' and name like 'portfolio%'")])
    try:
        print("quick_check", c.execute("pragma quick_check").fetchone()[0])
    except Exception as e: print("quick_check_error", e)
    c.close()
