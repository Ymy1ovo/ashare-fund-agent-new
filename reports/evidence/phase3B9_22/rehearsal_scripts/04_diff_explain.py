import json
from pathlib import Path
ev=Path(r"D:\ymy\jj-agent\reports\evidence\phase3B9_22")
b=json.loads((ev/"formal_before.json").read_text(encoding="utf-8")); a=json.loads((ev/"formal_after.json").read_text(encoding="utf-8"))
for t in ("fund_master","fund_nav_daily","sqlite_sequence"):
    print(t)
    print(" schema same", a["schema"][t]["sql"]==b["schema"][t]["sql"], [list(x) for x in a["schema"][t]["columns"]]==[list(x) for x in b["schema"][t]["columns"]])
    print(" count same", a["row_counts"][t]==b["row_counts"][t], b["row_counts"][t], a["row_counts"][t])
    print(" content same", a["content_hashes"][t]==b["content_hashes"][t], b["content_hashes"][t][:12], a["content_hashes"][t][:12])
    print(" columns types before", [type(x).__name__ for x in b["schema"][t]["columns"][0]], "after", [type(x).__name__ for x in a["schema"][t]["columns"][0]])
    print(" columns equal direct", a["schema"][t]["columns"]==b["schema"][t]["columns"])
    print(" columns equal listified", [list(x) for x in a["schema"][t]["columns"]]==[list(x) for x in b["schema"][t]["columns"]])
