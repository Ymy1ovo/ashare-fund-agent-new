from pathlib import Path
from playwright.sync_api import sync_playwright

out = Path(r"D:\ymy\jj-agent\reports\evidence\phase3B9_20")
with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page(viewport={"width": 1440, "height": 1000})
    page.goto("http://127.0.0.1:8765", wait_until="networkidle", timeout=60000)
    page.wait_for_selector("text=场外基金组合分析工作台", timeout=60000)
    page.wait_for_timeout(6000)
    text = page.inner_text("body")
    (out / "streamlit_smoke_page_text.txt").write_text(text, encoding="utf-8")
    page.screenshot(path=str(out / "streamlit_smoke_top.png"), full_page=False)
    page.screenshot(path=str(out / "streamlit_smoke_full.png"), full_page=True)
    exceptions = page.locator('[data-testid="stException"]').count()
    alerts = page.locator('[data-testid="stAlert"]').count()
    print("title_present", "场外基金组合分析工作台" in text)
    print("exceptions", exceptions, "alerts", alerts)
    for needle in ["冒烟组合", "静态权重回溯，不代表真实账户历史收益。", "收益相关性不等于底层股票持仓重叠",
                   "压力测试是静态假设情景，不是收益预测。", "基金两两收益相关系数矩阵",
                   "单只基金下跌 5% / 10% / 20% 的组合影响", "历史快照"]:
        print(needle, "=>", needle in text)
    # 滚动到收益风险区域截图
    try:
        page.get_by_text("4. 组合收益与风险", exact=True).scroll_into_view_if_needed(timeout=10000)
        page.wait_for_timeout(1500)
        page.screenshot(path=str(out / "streamlit_smoke_performance.png"), full_page=False)
    except Exception as exc:
        print("scroll_performance_failed", exc)
    try:
        page.get_by_text("5. 相关性与重复暴露", exact=True).scroll_into_view_if_needed(timeout=10000)
        page.wait_for_timeout(1500)
        page.screenshot(path=str(out / "streamlit_smoke_correlation.png"), full_page=False)
    except Exception as exc:
        print("scroll_correlation_failed", exc)
    try:
        page.get_by_text("6. 压力测试", exact=True).scroll_into_view_if_needed(timeout=10000)
        page.wait_for_timeout(1500)
        page.screenshot(path=str(out / "streamlit_smoke_stress.png"), full_page=False)
    except Exception as exc:
        print("scroll_stress_failed", exc)
    browser.close()
