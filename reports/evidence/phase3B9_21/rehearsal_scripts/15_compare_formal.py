import json
from pathlib import Path
ev=Path(r"D:\ymy\jj-agent\reports\evidence\phase3B9_21")
b=json.loads((ev/"formal_before.json").read_text(encoding="utf-8")); a=json.loads((ev/"formal_after.json").read_text(encoding="utf-8"))
print("FORMAL_SNAPSHOT_IDENTICAL", a==b)
for k in ("db","tables","indexes","row_counts","fund_nav_max_date","fund_nav_by_kind","forward","portfolio_tables_present"):
    print(k, "same:", a.get(k)==b.get(k))
print("before sha", b["db"]["sha256"], "after sha", a["db"]["sha256"], "size", b["db"]["size"], a["db"]["size"], "mtime", b["db"]["mtime_ns"], a["db"]["mtime_ns"])
