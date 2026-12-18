import hashlib, json, sqlite3
from pathlib import Path
root = Path(r"D:\ymy\jj-agent")
ev = root / "reports" / "evidence" / "phase3B9_21"
work = root / "logs" / "b921_rehearsal"
formal = root / "data" / "fund_agent.db"
copy = work / "rehearsal_copy.db"
if copy.exists(): copy.unlink()
src = sqlite3.connect("file:" + formal.as_posix() + "?mode=ro", uri=True)
src.execute("PRAGMA temp_store = MEMORY")
dst = sqlite3.connect(copy)
src.backup(dst)
dst.close(); src.close()
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(8*1024*1024), b""): h.update(c)
    return h.hexdigest()
c = sqlite3.connect("file:" + copy.as_posix() + "?mode=ro", uri=True); c.execute("PRAGMA temp_store = MEMORY")
print("copy", copy, "size", copy.stat().st_size, "sha", sha(copy))
print("integrity", c.execute("pragma integrity_check").fetchone()[0])
print("tables", c.execute("select count(*) from sqlite_master where type='table'").fetchone()[0])
print("portfolio tables", [r[0] for r in c.execute("select name from sqlite_master where type='table' and name like 'portfolio%'")])
print("nav rows", c.execute("select count(*) from fund_nav_daily").fetchone()[0], "max", c.execute("select max(nav_date) from fund_nav_daily").fetchone()[0])
c.close()
(work / "copy_before_meta.json").write_text(json.dumps({"copy": str(copy), "sha256": sha(copy), "size": copy.stat().st_size}, ensure_ascii=False, indent=2), encoding="utf-8")
