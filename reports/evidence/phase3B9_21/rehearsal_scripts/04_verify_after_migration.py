import hashlib, json, sqlite3
from pathlib import Path
root = Path(r"D:\ymy\jj-agent"); work = root / "logs" / "b921_rehearsal"; ev = root / "reports" / "evidence" / "phase3B9_21"
copy = work / "rehearsal_copy.db"
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(8*1024*1024), b""): h.update(c)
    return h.hexdigest()
def ro(p):
    c = sqlite3.connect("file:" + Path(p).resolve().as_posix() + "?mode=ro", uri=True)
    c.execute("PRAGMA temp_store=MEMORY")
    return c
c = ro(copy)
tables = [r[0] for r in c.execute("select name from sqlite_master where type='table' order by name")]
new_tables = sorted(t for t in tables if t.startswith("portfolio"))
idx = [r[0] for r in c.execute("select name from sqlite_master where type='index' and name like '%portfolio%' order by name")]
fk = {}
for t in new_tables:
    fk[t] = [(r[2], r[3], r[4]) for r in c.execute(f"PRAGMA foreign_key_list({t})")]
print("total tables", len(tables), "new", new_tables)
print("indexes", idx)
print("fk", fk)
print("foreign_key_check", c.execute("pragma foreign_key_check").fetchall())
print("integrity", c.execute("pragma integrity_check").fetchone()[0])
# 关键基金表行数
formal = json.loads((ev / "formal_before.json").read_text(encoding="utf-8"))
counts_after = {t: c.execute(f'select count(*) from "{t}"').fetchone()[0] for t in formal["tables"]}
diff_counts = {t: (formal["row_counts"][t], counts_after.get(t)) for t in formal["tables"] if formal["row_counts"][t] != counts_after.get(t)}
print("row count diffs on original tables", diff_counts)
# 表结构逐表一致
schema_diffs = []
for t in formal["tables"]:
    sql = c.execute("select sql from sqlite_master where type='table' and name=?", (t,)).fetchone()[0]
    cols = [(r[1], r[2], r[3], r[4], r[5]) for r in c.execute(f"PRAGMA table_info({t})")]
    if sql != formal["schema"][t]["sql"] or cols != [tuple(x) for x in formal["schema"][t]["columns"]]:
        schema_diffs.append(t)
print("original table schema diffs", schema_diffs)
# 关键表内容哈希（迁移前后副本备份 vs 迁移后）
c.close()
print("copy sha", sha(copy))
print("integrity_after", ro(copy).execute("pragma integrity_check").fetchone()[0])
