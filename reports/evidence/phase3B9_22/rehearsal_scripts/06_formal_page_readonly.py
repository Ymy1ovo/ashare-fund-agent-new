import hashlib, json, sqlite3, sys
from pathlib import Path
sys.path.insert(0, r"D:\ymy\jj-agent")
from app.config import settings
from app.portfolio import store as PS
from app.portfolio.migration import inspect_portfolio_schema
p=Path(settings.database_path).resolve()
def sha(x): return hashlib.sha256(Path(x).read_bytes()).hexdigest()
before={"sha256":sha(p),"size":p.stat().st_size,"mtime_ns":p.stat().st_mtime_ns}
print("before page sha", before)
print("inspect", json.dumps(inspect_portfolio_schema(p), ensure_ascii=False))
print("list_portfolios", PS.list_portfolios(p))
from streamlit.testing.v1 import AppTest
at=AppTest.from_file(str(Path(r"D:\ymy\jj-agent\dashboard\pages\5_组合分析.py")), default_timeout=60).run()
print("exceptions", [e.value for e in at.exception])
parts=[]
for kind in ("title","subheader","markdown","caption","info","warning","error","success","metric"):
    for el in at.get(kind):
        v=getattr(el,"value",None)
        if v is None: v=getattr(el,"label","")
        parts.append(str(v))
text="\n".join(parts)
Path(r"D:\ymy\jj-agent\reports\evidence\phase3B9_22\formal_page_text.txt").write_text(text,encoding="utf-8")
for needle in ["场外基金组合分析工作台","还没有组合","投资研究辅助","不接入支付宝"]:
    print(needle, needle in text)
print("metrics", {m.label:m.value for m in at.metric})
after={"sha256":sha(p),"size":p.stat().st_size,"mtime_ns":p.stat().st_mtime_ns}
print("after page sha", after)
print("UNCHANGED_BY_PAGE", after==before)
print("list_after", PS.list_portfolios(p))
