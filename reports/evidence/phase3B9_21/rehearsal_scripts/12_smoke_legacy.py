from pathlib import Path
from playwright.sync_api import sync_playwright
ev = Path(r"D:\ymy\jj-agent\reports\evidence\phase3B9_21")
url = "http://127.0.0.1:8772"
with sync_playwright() as p:
    b = p.chromium.launch(headless=True)
    pg = b.new_page(viewport={"width": 1440, "height": 1000})
    pg.goto(url, wait_until="networkidle", timeout=60000)
    pg.wait_for_timeout(7000)
    text = pg.inner_text("body")
    print("home exceptions", pg.locator('[data-testid="stException"]').count())
    print("home has_title", "A股基金量化分析" in text)
    links = pg.locator('a[href]').all()
    nav_links = []
    for a in links:
        href = a.get_attribute("href") or ""
        label = a.inner_text().strip()
        if "组合" in label or "组合分析" in href or "5_" in href:
            nav_links.append((label, href))
    print("nav_links", nav_links[:10])
    (ev / "streamlit_legacy_home_text.txt").write_text(text, encoding="utf-8")
    pg.screenshot(path=str(ev / "streamlit_legacy_entry_home.png"))
    if nav_links:
        label, href = nav_links[0]
        pg.goto(url.rstrip("/") + href if href.startswith("/") else href, wait_until="networkidle", timeout=60000)
        pg.wait_for_selector("text=场外基金组合分析工作台", timeout=60000)
        pg.wait_for_timeout(6000)
        t2 = pg.inner_text("body")
        (ev / "streamlit_legacy_portfolio_text.txt").write_text(t2, encoding="utf-8")
        pg.screenshot(path=str(ev / "streamlit_legacy_entry_portfolio.png"))
        print("portfolio exceptions", pg.locator('[data-testid="stException"]').count())
        print("portfolio title", "场外基金组合分析工作台" in t2)
        print("portfolio has_test_portfolio", "3B-9.21 演练组合" in t2)
        print("portfolio has_static_warning", "静态权重回溯，不代表真实账户历史收益。" in t2)
    b.close()
