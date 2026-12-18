import sqlite3, sys
from pathlib import Path
sys.path.insert(0, r"D:\ymy\jj-agent")
import app.portfolio.migration as PM
from app.fund.migration import ensure_fund_schema
p = Path(r"D:\ymy\jj-agent\logs\b921_rehearsal\atomicity_probe.db")
if p.exists(): p.unlink()
ensure_fund_schema(p)
orig = PM.read_migration_sql
PM.read_migration_sql = lambda: orig() + "\nCREATE TABLE broken_sql (id INTEGER);\nTHIS IS NOT SQL;"
try:
    PM.ensure_portfolio_schema(p)
except Exception as e:
    print("raised", type(e).__name__, str(e)[:120])
finally:
    PM.read_migration_sql = orig
c = sqlite3.connect("file:" + p.as_posix() + "?mode=ro", uri=True)
print("tables after failed migration:", [r[0] for r in c.execute("select name from sqlite_master where type='table' and name like 'portfolio%' or name='broken_sql'")])
c.close()
