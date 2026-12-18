import sqlite3, sys
from pathlib import Path
sys.path.insert(0, r"D:\ymy\jj-agent")
import app.portfolio.migration as PM
p = Path(r"D:\ymy\jj-agent\logs\b921_rehearsal\atomicity_probe2.db")
if p.exists(): p.unlink()
c = sqlite3.connect(p); c.execute("create table t(x)"); c.commit(); c.close()
orig = PM.read_migration_sql
PM.read_migration_sql = lambda: "CREATE TABLE a (id INTEGER);\nCREATE TABLE b (id INTEGER);\nTHIS IS NOT SQL;"
try:
    PM.ensure_portfolio_schema(p)
except Exception as e:
    print("raised", type(e).__name__, str(e)[:100])
finally:
    PM.read_migration_sql = orig
c = sqlite3.connect("file:" + p.as_posix() + "?mode=ro", uri=True)
print("tables after failure:", [r[0] for r in c.execute("select name from sqlite_master where type='table'")])
print("journal mode:", c.execute("pragma journal_mode").fetchone()[0])
c.close()
