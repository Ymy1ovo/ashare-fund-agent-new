from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(headless=True)
    pg = b.new_page(viewport={"width": 1440, "height": 1000})
    pg.goto("http://127.0.0.1:8772", wait_until="networkidle", timeout=60000)
    pg.wait_for_timeout(7000)
    txt = pg.inner_text("body")
    print("has 组合分析 in body:", "组合分析" in txt)
    print("links:", [(a.inner_text().strip(), a.get_attribute("href")) for a in pg.locator("a").all()][:20])
    print("nav html:", pg.locator('[data-testid="stSidebarNav"]').count())
    print("all testids sample:", [el.get_attribute("data-testid") for el in pg.locator("[data-testid]").all()][:40])
    print(txt[:500].replace("\n", " | "))
    b.close()
