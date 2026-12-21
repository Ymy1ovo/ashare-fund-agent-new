import sqlite3
p=r"D:\ymy\jj-agent\data\fund_agent.db"
c=sqlite3.connect("file:"+p.replace("\\","/")+"?mode=ro",uri=True)
for t in ("fund_master","fund_share_classes","fund_nav_daily","fund_fee_rules","trade_calendar"):
    cols=[r[1] for r in c.execute(f"PRAGMA table_info({t})")]
    print(t, cols)
print("fee sample", c.execute("SELECT fee_type,tier_order,lower_bound,upper_bound,rate,holding_days_min,holding_days_max,evidence_level FROM fund_fee_rules LIMIT 4").fetchall())
print("nav sample", c.execute("SELECT share_class_id,nav_date,nav_kind,unit_nav,nav_status FROM fund_nav_daily LIMIT 3").fetchall() if c.execute("SELECT COUNT(*) FROM fund_nav_daily").fetchone()[0] else "empty")
c.close()
