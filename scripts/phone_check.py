"""The whole flow as a phone (412x915, touch). The fake Groq client is only a guard: nothing should be sent. Starts and stops its own server.

    python scripts/phone_check.py        # exit code 1 if anything is wrong; ~30 seconds

Builds a team in all three tabs, copies every export and compares the clipboard with the engine's own export,
checks that the explanation is there without a press, reloads the page, and looks for page errors, broken images and sideways
overflow. Screenshots go to reports/screenshots/phone_*.png."""
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from engine.data_loader import load_data  # noqa: E402
from engine.legality import Settings, allowed_species  # noqa: E402
from engine.matchup import analyze, opponent_sets, opponent_threats  # noqa: E402
from engine.search import build_team  # noqa: E402
from engine.sets import build_candidates  # noqa: E402
from engine.showdown import export_team  # noqa: E402

OUT = ROOT / "reports" / "screenshots"
PORT = 8597
URL = f"http://localhost:{PORT}"
KEY = "gsk_PHONECHECK_fake_key"
DEMO = "garchomp corviknight rotomwash toxapex volcarona dragapult blissey scizor gengar azumarill".split()
OPP = "garchomp dragapult toxapex kingambit volcarona zapdos".split()
problems: list[str] = []


def check(ok: bool, what: str) -> None:
    print("OK  " if ok else "FAIL", what)
    if not ok:
        problems.append(what)


def expected_exports() -> list[str]:
    data, st = load_data(), Settings()
    full = build_candidates(data, sorted(allowed_species(data, st)), st)
    opps = opponent_sets(data, OPP, st)
    teams = [build_team(data, build_candidates(data, sorted(DEMO), st)).members, build_team(data, full).members,
             analyze(data, opps, full, st.level, threats=opponent_threats(data, opps, st)).team.members]
    return [export_team(data, t, st.level) for t in teams]


def run(page, expected: list[str]) -> None:
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "React" in m.text else None)
    page.goto(URL)
    panel = page.get_by_role("tabpanel")            # only the open tab is accessible

    def no_overflow(where: str) -> None:
        px = page.evaluate("""() => Math.max(...[document.documentElement, document.querySelector('[data-testid="stMain"]')]
            .map(e => e.scrollWidth - e.clientWidth))""")
        check(px <= 0, f"{where}: no sideways overflow ({px}px)")

    def shot(name: str, target) -> None:
        # put the target under the header, like a user who scrolled there
        target.evaluate("e => e.scrollIntoView({block: 'start'})")
        page.locator('[data-testid="stMain"]').evaluate("e => e.scrollBy(0, -70)")
        page.wait_for_timeout(700)
        page.screenshot(path=str(OUT / f"phone_{name}.png"))

    steps = [("tab1", "הקבוצה שלי", "טען דוגמה", "בנה קבוצה"), ("tab2", "קבוצה מאפס", None, "בנה קבוצה"),
             ("tab3", "נגד יריב", "טען יריב לדוגמה", "נתח יריב")]
    for i, (tab, label, demo, build) in enumerate(steps):
        page.get_by_role("tab", name=label).tap()
        if demo:
            panel.get_by_role("button", name=demo).tap()
            panel.locator(".sprite-cell").first.wait_for()
        if tab == "tab1":
            page.wait_for_url("**p=garchomp**")
            shot("tab1_selection", panel.locator('[data-testid="stMultiSelect"]'))
        panel.get_by_role("button", name=build).tap()
        panel.locator('[data-testid="stCode"]').wait_for(timeout=30000)
        check(panel.locator(".poke-card").count() == 6, f"{tab}: 6 cards")

        check(panel.locator(".explain").count() == 1 and "כדאי לפתוח עם" in panel.locator(".explain").inner_text(),
              f"{tab}: explanation shown without a press")
        check(panel.get_by_role("button", name="הסבר אסטרטגיה").count() == 0, f"{tab}: no AI button")
        text = panel.inner_text()
        check("בהצלחה בקרב" not in text and "נכתב על ידי AI" not in text, f"{tab}: no AI text")
        shot(f"{tab}_explanation", panel.locator(".explain"))

        copy = panel.locator('[data-testid="stCode"] [data-testid="stElementToolbarButton"] button')
        shot(f"{tab}_export", panel.locator('[data-testid="stCode"]'))
        box = copy.bounding_box()
        visible = copy.evaluate("""e => { let o = 1; for (let n = e; n; n = n.parentElement) {
            const s = getComputedStyle(n); if (s.visibility === 'hidden') return 0; o *= +s.opacity; } return o; }""")
        check(visible > 0.9 and min(box["width"], box["height"]) >= 40,
              f"{tab}: copy button visible, {box['width']:.0f}x{box['height']:.0f}px")
        page.evaluate("navigator.clipboard.writeText('')")
        copy.tap()
        page.wait_for_timeout(300)
        check(page.evaluate("navigator.clipboard.readText()").strip() == expected[i], f"{tab}: clipboard = export")
        no_overflow(tab)

    broken = page.evaluate("""() => [...document.images].filter(i => i.complete && !i.naturalWidth).map(i => i.src)""")
    check(not broken, f"no broken images {broken[:3]}")
    html = page.content()
    check(KEY not in html, "the key is not in the page")

    page.reload()
    panel.locator(".sprite-cell").first.wait_for()
    check(panel.locator(".sprite-cell").count() == len(DEMO), "reload: the selection is back")
    page.wait_for_timeout(1500)
    check(page.locator(".poke-card").count() == 0, "reload: no team is built by itself")
    check(page.locator('[data-testid="stStatusWidget"]').count() == 0, "reload: the app is idle (no rerun loop)")
    shot("reload", panel.locator('[data-testid="stMultiSelect"]'))
    no_overflow("reload")
    check(not errors, f"no page errors {errors[:3]}")


def main() -> int:
    expected = expected_exports()
    with tempfile.TemporaryDirectory() as tmp:
        secrets, log = Path(tmp) / "secrets.toml", Path(tmp) / "log.txt"
        secrets.write_text(f'GROQ_API_KEY = "{KEY}"\n')
        with log.open("w") as f:
            server = subprocess.Popen([sys.executable, "-m", "streamlit", "run", "scripts/fake_groq_app.py",
                                       "--server.port", str(PORT), "--secrets.files", str(secrets)],
                                      cwd=ROOT, stdout=f, stderr=subprocess.STDOUT)
        try:
            for _ in range(100):
                try:
                    urllib.request.urlopen(f"{URL}/_stcore/health", timeout=2)
                    break
                except OSError:
                    time.sleep(0.2)
            with sync_playwright() as p:
                browser = p.chromium.launch()
                ctx = browser.new_context(viewport={"width": 412, "height": 915}, is_mobile=True, has_touch=True,
                                          device_scale_factor=2, permissions=["clipboard-read", "clipboard-write"])
                run(ctx.new_page(), expected)
                browser.close()
        finally:
            server.terminate()
            server.wait(10)
        text = log.read_text()
        check("Traceback" not in text and "Error" not in text, "clean server log")
        check(KEY not in text, "the key is not in the log")
        if "Traceback" in text:
            print(text[-3000:])
    print("problems:", problems or "none")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
