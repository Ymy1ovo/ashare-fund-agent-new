import sqlite3
c=sqlite3.connect("file:D:/ymy/jj-agent/data/fund_agent.db?mode=ro",uri=True)
print(c.execute("SELECT fee_type, COUNT(*) FROM fund_fee_rules GROUP BY fee_type").fetchall())
print("purchase sample", c.execute("SELECT share_class_id,tier_order,lower_bound,upper_bound,rate,holding_days_min,holding_days_max,holding_days_max_inclusive,evidence_level FROM fund_fee_rules WHERE fee_type='purchase' LIMIT 3").fetchall())
print("redeem sample", c.execute("SELECT share_class_id,tier_order,rate,holding_days_min,holding_days_max,holding_days_max_inclusive,evidence_level FROM fund_fee_rules WHERE fee_type='redeem' LIMIT 3").fetchall())
print("nav_status", c.execute("SELECT nav_status, COUNT(*) FROM fund_nav_daily GROUP BY nav_status").fetchall())
print("nav_kind", c.execute("SELECT nav_kind, COUNT(*) FROM fund_nav_daily GROUP BY nav_kind").fetchall())
c.close()
