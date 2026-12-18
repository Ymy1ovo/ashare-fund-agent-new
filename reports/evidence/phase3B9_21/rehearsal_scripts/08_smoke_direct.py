from pathlib import Path
from playwright.sync_api import sync_playwright
ev = Path(r"D:\ymy\jj-agent\reports\evidence\phase3B9_21")
url = "http://127.0.0.1:8771"
with sync_playwright() as p:
    b = p.chromium.launch(headless=True)
    pg = b.new_page(viewport={"width": 1440, "height": 1000})
    pg.goto(url, wait_until="networkidle", timeout=60000)
    pg.wait_for_selector("text=场外基金组合分析工作台", timeout=60000)
    pg.wait_for_timeout(6000)
    text = pg.inner_text("body")
    (ev / "streamlit_direct_page_text.txt").write_text(text, encoding="utf-8")
    pg.screenshot(path=str(ev / "streamlit_direct_page_top.png"))
    print("title", "场外基金组合分析工作台" in text)
    print("exceptions", pg.locator('[data-testid="stException"]').count())
    for n in ["3B-9.21 演练组合", "110020", "000051", "历史快照", "静态权重回溯"]:
        print(n, n in text)
    b.close()
