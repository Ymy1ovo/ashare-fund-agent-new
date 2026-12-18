import hashlib, json, shutil, sqlite3, sys
from pathlib import Path
root = Path(r"D:\ymy\jj-agent"); work = root / "logs" / "b921_rehearsal"; ev = root / "reports" / "evidence" / "phase3B9_21"
sys.path.insert(0, str(root))
import app.portfolio.migration as PM
import app.portfolio.migration_cli as M
pre = sorted((work / "backups").glob("rehearsal_copy.db.portfolio_backup_*"))[0]
faildb = work / "failure_probe_copy.db"
shutil.copy2(pre, faildb)
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
before_sha = sha(faildb)
print("failure probe copy sha before:", before_sha)
# 注入 SQL 中途失败（原 ensure_portfolio_schema 会留下半成品表；修复后必须原子回滚）
orig = PM.read_migration_sql
PM.read_migration_sql = lambda: orig() + "\nCREATE TABLE migration_probe_partial (id INTEGER);\nINVALID SQL HERE;"
code = None
try:
    # 模拟 CLI 的失败处理（等价 --apply 但用临时副本路径）
    from app.portfolio.migration_cli import validate_apply_target
    import app.config as cfg
    # 配置的正式库是真实 data/fund_agent.db；faildb 为临时副本，通过校验
    target = validate_apply_target(str(faildb))
    backup, verification = M.create_verified_backup(target, work / "backups_failure_probe")
    try:
        PM.ensure_portfolio_schema(target)
    except (OSError, sqlite3.Error) as exc:
        rollback = M.restore_verified_backup(target, backup)
        print("injected failure:", type(exc).__name__, str(exc)[:90])
        print("rollback:", rollback)
finally:
    PM.read_migration_sql = orig
print("failure probe sha after rollback:", sha(faildb), "identical:", sha(faildb) == before_sha)
c = sqlite3.connect("file:" + faildb.as_posix() + "?mode=ro", uri=True); c.execute("PRAGMA temp_store=MEMORY")
print("portfolio tables after rollback:", [r[0] for r in c.execute("select name from sqlite_master where type='table' and (name like 'portfolio%' or name='migration_probe_partial')")])
print("integrity:", c.execute("pragma integrity_check").fetchone()[0], "tables:", c.execute("select count(*) from sqlite_master where type='table'").fetchone()[0])
c.close()
# 实际恢复迁移前备份到新的恢复副本，验证恢复结果
restored = work / "restored_from_backup.db"
shutil.copy2(pre, restored)
c = sqlite3.connect("file:" + restored.as_posix() + "?mode=ro", uri=True); c.execute("PRAGMA temp_store=MEMORY")
print("restored copy sha:", sha(restored), "backup sha:", sha(pre), "same:", sha(restored) == sha(pre))
print("restored integrity:", c.execute("pragma integrity_check").fetchone()[0], "portfolio tables:", [r[0] for r in c.execute("select name from sqlite_master where type='table' and name like 'portfolio%'")], "tables:", c.execute("select count(*) from sqlite_master where type='table'").fetchone()[0])
print("restored nav rows:", c.execute("select count(*) from fund_nav_daily").fetchone()[0], "max", c.execute("select max(nav_date) from fund_nav_daily").fetchone()[0])
c.close()
