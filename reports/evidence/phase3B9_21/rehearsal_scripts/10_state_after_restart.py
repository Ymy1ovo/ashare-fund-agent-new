import hashlib, json, sqlite3
from pathlib import Path
p = Path(r"D:\ymy\jj-agent\logs\b921_rehearsal\rehearsal_copy.db")
b = json.loads(Path(r"D:\ymy\jj-agent\reports\evidence\phase3B9_21\before_restart_state.json").read_text(encoding="utf-8"))
c = sqlite3.connect("file:" + p.as_posix() + "?mode=ro", uri=True); c.execute("PRAGMA temp_store=MEMORY")
def rows(q): return [tuple(r) for r in c.execute(q).fetchall()]
a = {"sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "size": p.stat().st_size,
     "portfolios": rows("select portfolio_id, portfolio_name, currency from portfolio"),
     "holdings": rows("select holding_id, fund_code, fund_name, shares, market_value from portfolio_holding order by holding_id"),
     "snapshots": rows("select snapshot_id, portfolio_id, snapshot_date, note from portfolio_snapshot order by snapshot_id"),
     "integrity": c.execute("pragma integrity_check").fetchone()[0],
     "tables": c.execute("select count(*) from sqlite_master where type='table'").fetchone()[0]}
c.close()
Path(r"D:\ymy\jj-agent\reports\evidence\phase3B9_21\after_restart_state.json").write_text(json.dumps(a, ensure_ascii=False, indent=2), encoding="utf-8")
print("RESTART_STATE_IDENTICAL", a == b, "portfolios", len(a["portfolios"]), "holdings", len(a["holdings"]), "snapshots", len(a["snapshots"]))
