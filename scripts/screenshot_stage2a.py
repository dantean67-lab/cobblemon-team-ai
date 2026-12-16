"""Stage 2A screenshots (needs a running app: streamlit run app.py):
tab 2 once per style, and the tab 1 heatmap scrolled sideways, at 390px and 1280px."""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8501"
OUT = Path(__file__).resolve().parent.parent / "reports" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)
STYLES = (("offense", "התקפה"), ("balance", "מאוזן"), ("stall", "סטול"))
SIZES = ((390, 844, "390"), (1280, 900, "1280"))


def full_height(page, width):
    """Streamlit scrolls inside its own container, so grow the viewport to the content height."""
    h = page.evaluate("""() => { const m = document.querySelector('[data-testid="stMain"]') ||
        document.querySelector('section.main'); return m ? m.scrollHeight : document.body.scrollHeight; }""")
    page.set_viewport_size({"width": width, "height": int(h) + 40})
    page.wait_for_timeout(1500)


def check_overflow(page, name):
    over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    wide = page.evaluate("""() => [...document.querySelectorAll('.poke-card, .summary, .stTabs')]
        .filter(e => e.getBoundingClientRect().right > document.documentElement.clientWidth + 1
                  || e.getBoundingClientRect().left < -1).length""")
    print(name, "page overflow px:", over, "elements outside viewport:", wide,
          "cards:", page.locator(".poke-card").count())


with sync_playwright() as p:
    browser = p.chromium.launch()
    for width, height, size in SIZES:
        # tab 2, one screenshot per style
        for style, label in STYLES:
            page = browser.new_page(viewport={"width": width, "height": height},
                                    device_scale_factor=2 if width < 500 else 1)
            page.goto(URL)
            page.get_by_role("tab", name="קבוצה מאפס").click()
            page.wait_for_timeout(800)
            panel = page.locator('[role="tabpanel"]:visible')
            panel.get_by_text(label, exact=True).click()
            page.wait_for_timeout(800)
            panel.get_by_role("button", name="בנה קבוצה").click()
            page.wait_for_selector('[role="tabpanel"]:visible .poke-card', timeout=60000)
            page.wait_for_timeout(3000)  # let sprites load
            check_overflow(page, f"tab2_{style}_{size}")
            full_height(page, width)
            page.screenshot(path=str(OUT / f"tab2_{style}_{size}.png"), full_page=True)
            page.close()
        # tab 1 heatmap, scrolled sideways (RTL: scrollLeft goes negative)
        page = browser.new_page(viewport={"width": width, "height": height},
                                device_scale_factor=2 if width < 500 else 1)
        page.goto(URL)
        page.get_by_role("button", name="טען דוגמה").click()
        page.wait_for_timeout(1500)
        page.get_by_role("button", name="בנה קבוצה").first.click()
        page.wait_for_selector(".hm", timeout=30000)
        page.wait_for_timeout(3000)
        wrap = page.locator(".hm-wrap").first
        wrap.scroll_into_view_if_needed()
        dims = page.evaluate("""() => { const w = document.querySelector('.hm-wrap');
            w.scrollLeft = -(w.scrollWidth); return [w.scrollWidth, w.clientWidth, w.scrollLeft]; }""")
        page.wait_for_timeout(600)
        # sticky check: type column hugs the right edge, totals hug the left edge
        edges = page.evaluate("""() => { const w = document.querySelector('.hm-wrap').getBoundingClientRect();
            const a = document.querySelector('.hm td.atk').getBoundingClientRect();
            const r = document.querySelector('.hm td.tot-r').getBoundingClientRect();
            return {rightGap: +(w.right - a.right).toFixed(1), leftGap: +(r.left - w.left).toFixed(1)}; }""")
        print(f"heatmap_{size}", "scrollWidth/clientWidth/scrollLeft:", dims, "sticky gaps:", edges)
        wrap.screenshot(path=str(OUT / f"tab1_heatmap_scrolled_{size}.png"))
        page.close()
    browser.close()
