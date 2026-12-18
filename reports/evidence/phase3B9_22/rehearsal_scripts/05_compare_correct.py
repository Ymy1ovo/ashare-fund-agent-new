import json
from pathlib import Path
ev=Path(r"D:\ymy\jj-agent\reports\evidence\phase3B9_22")
b=json.loads((ev/"formal_before.json").read_text(encoding="utf-8")); a=json.loads((ev/"formal_after.json").read_text(encoding="utf-8"))
def norm(x): return json.loads(json.dumps(x,ensure_ascii=False))
diffs=[]
for t in b["tables"]:
    if norm(a["schema"][t])!=norm(b["schema"][t]) or a["row_counts"][t]!=b["row_counts"][t] or a["content_hashes"][t]!=b["content_hashes"][t]:
        diffs.append(t)
before_idx={tuple(x) for x in b["indexes"]}; after_idx={tuple(x) for x in a["indexes"]}
print("original tables identical:", len(b["tables"])-len(diffs), "/", len(b["tables"]), "diffs:", diffs)
print("original indexes preserved:", before_idx <= after_idx)
print("new tables:", sorted(set(a["tables"])-set(b["tables"])))
print("new indexes:", sorted(x[0] for x in after_idx-before_idx))
print("portfolio row counts:", a["portfolio_row_counts"])
print("after db:", a["db"])
print("before db sha/size/mtime:", b["db"]["sha256"], b["db"]["size"], b["db"]["mtime_ns"])
print("after db sha/size/mtime:", a["db"]["sha256"], a["db"]["size"], a["db"]["mtime_ns"])
print("forward identical:", norm(a["forward"])==norm(b["forward"]))
