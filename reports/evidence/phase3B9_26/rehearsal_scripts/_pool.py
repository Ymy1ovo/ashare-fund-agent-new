import sqlite3, json
p=r"D:\ymy\jj-agent\data\fund_agent.db"
c=sqlite3.connect("file:"+p.replace("\\","/")+"?mode=ro",uri=True); c.execute("PRAGMA temp_store=MEMORY")
cols=[r[1] for r in c.execute("PRAGMA table_info(etf_pool)")]
print("etf_pool cols", cols)
for code in ("159915","588000","588080","510300","159949","159001","511880"):
    rows=c.execute("SELECT * FROM etf_pool WHERE code=?", (code,)).fetchall()
    print(code, rows)
print("categories", c.execute("SELECT category, COUNT(*) FROM etf_pool GROUP BY category ORDER BY 1").fetchall())
print("159 codes", [r[0] for r in c.execute("SELECT code FROM etf_pool WHERE code LIKE '159%' ORDER BY code")])
print("588 codes", [r[0] for r in c.execute("SELECT code FROM etf_pool WHERE code LIKE '588%' ORDER BY code")])
c.close()
