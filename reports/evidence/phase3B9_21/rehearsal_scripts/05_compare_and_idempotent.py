import hashlib, json, sqlite3, sys
from pathlib import Path
root = Path(r"D:\ymy\jj-agent"); work = root / "logs" / "b921_rehearsal"; ev = root / "reports" / "evidence" / "phase3B9_21"
backup = sorted((work / "backups").glob("rehearsal_copy.db.portfolio_backup_*"))[-1]
copy = work / "rehearsal_copy.db"
formal = json.loads((ev / "formal_before.json").read_text(encoding="utf-8"))
def table_hash(conn, t):
    rows = conn.execute(f'SELECT * FROM "{t}" ORDER BY rowid').fetchall()
    h = hashlib.sha256()
    for r in rows:
        h.update(repr(tuple(r)).encode("utf-8")); h.update(b"\n")
    return h.hexdigest(), len(rows)
def open_ro(p):
    c = sqlite3.connect("file:" + Path(p).resolve().as_posix() + "?mode=ro", uri=True); c.execute("PRAGMA temp_store=MEMORY"); return c
a = open_ro(backup); b = open_ro(copy)
diffs = []; same = 0
for t in formal["tables"]:
    ha, na = table_hash(a, t); hb, nb = table_hash(b, t)
    if ha != hb or na != nb: diffs.append(t)
    else: same += 1
print("backup", backup.name)
print("original tables identical after migration:", same, "/", len(formal["tables"]), "diffs:", diffs)
# 约束定义检查
for t in ("portfolio_holding","portfolio_snapshot_holding"):
    sql = b.execute("select sql from sqlite_master where type='table' and name=?", (t,)).fetchone()[0]
    print(t, "CHECK count", sql.count("CHECK ("), "FK ON DELETE CASCADE", "ON DELETE CASCADE" in sql)
a.close(); b.close()
# 幂等：第二次迁移
before_sha = hashlib.sha256(copy.read_bytes()).hexdigest()
import subprocess
r = subprocess.run([sys.executable, "-m", "app.portfolio.migration_cli", "--apply", "--db", str(copy), "--backup-dir", str(work / "backups")], cwd=str(root), capture_output=True, text=True, encoding="utf-8")
(ev / "migration_apply_2.json").write_text(r.stdout, encoding="utf-8")
print("second apply exit", r.returncode)
doc = json.loads(r.stdout)
print("second changed", doc["changed"], "already_initialized", doc.get("already_initialized"), "tables", doc["tables"])
after_sha = hashlib.sha256(copy.read_bytes()).hexdigest()
print("copy bytes unchanged after second apply", before_sha == after_sha)
c = open_ro(copy)
print("portfolio rows after second apply", {t: c.execute(f"select count(*) from {t}").fetchone()[0] for t in ("portfolio","portfolio_holding","portfolio_snapshot","portfolio_snapshot_holding")})
print("tables after second apply", c.execute("select count(*) from sqlite_master where type='table'").fetchone()[0], "integrity", c.execute("pragma integrity_check").fetchone()[0])
c.close()
