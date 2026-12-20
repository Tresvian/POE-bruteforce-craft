"""Optional UI regressions. Run with Python, Playwright and Microsoft Edge installed."""
import base64
import json
import threading
from pathlib import Path
from unittest.mock import patch

import app


def check(page):
    def paste(panel, text):
        page.click(panel + " .paste")
        page.fill("#input", text)
        page.click("dialog .cta")
        page.wait_for_selector("dialog", state="hidden")

    page.wait_for_selector(".family-line")
    assert page.locator("#equipment .base").count() == 1
    assert not page.locator(".item .base").count()
    assert page.evaluate("""() => {
        const ids = Array.from(document.querySelectorAll('[id]'), node => node.id)
        return ids.length === new Set(ids).size
    }""")
    page.click('#current [data-add="prefix"]')
    page.locator('.prefix [data-family*="IncreasedLife"]').filter(has_text="13 tiers").first.click()
    for key in ("IncreasedLife2", "IncreasedLife4"):
        page.click(f'[data-tier="{key}"]')
        assert page.locator("#current [data-slot]").count() == 1
    page.click("#current [data-slot]", button="right")
    page.check("#protect")
    page.keyboard.press("Escape")
    assert "Protected" in page.inner_text("#current")
    assert page.is_visible("#modBrowser")
    page.click('[data-tier="IncreasedLife4"]')
    assert not page.locator("#current [data-slot]").count()
    page.click('[data-tag="Resistances"]')
    assert "maximum Life" not in page.inner_text(".mod-columns")
    page.click("#hideMods")
    assert not page.is_visible("#modBrowser")

    page.click("#equipment .base")
    page.click('[data-group="Jewellery"]')
    page.click('[data-category="Rings"]')
    page.locator(".bpResults button").filter(has_text="Ruby Ring").first.click()
    page.click("#useBase")
    page.wait_for_selector("dialog", state="hidden")
    assert "Ruby Ring" in page.inner_text("#equipment")
    assert not page.locator(".item [data-slot]").count()
    page.click("#targetItem .paste")
    page.fill("#input", app.SAMPLE_JSON)
    page.click("dialog .cta")
    page.wait_for_selector("#dialogError:not([hidden])")
    page.click("#dialogClose")
    assert "Ruby Ring" in page.inner_text("#equipment")

    page.click("#example")
    page.wait_for_selector(".step")
    game = "Item Class: Body Armours\nRarity: Normal\nPilgrim Vestments\n--------\nItem Level: 75\n--------"
    share = "https://beta.craftofexile.com/?game=poe2&details=" + base64.urlsafe_b64encode(app.SAMPLE_JSON.encode()).decode()
    paste("#current", game)
    paste("#targetItem", app.SAMPLE_JSON)
    assert page.locator("#targetItem [data-slot]").count() == 6
    paste("#targetItem", share)
    paste("#current", share)
    paste("#targetItem", app.SAMPLE_JSON.replace("FourBodyStrInt1", "FourBodyStrInt2"))
    assert "Pilgrim Vestments" in page.inner_text("#equipment")
    assert "Kept compatible" in page.inner_text("#targetItem")
    paste("#current", app.SAMPLE_JSON)
    page.wait_for_selector("#result .success")
    paste("#targetItem", game)
    assert not page.locator("#targetItem [data-slot]").count()
    assert page.locator("#current [data-slot]").count() == 6
    page.click("#equipment .base")
    page.fill("#baseSearch", "Ruby Ring")
    page.keyboard.press("Escape")
    assert not page.is_visible("dialog")
    for width,height in [(827,1142), (1024,590), (1440,950), (390,820)]:
        page.set_viewport_size(dict(width=width,height=height))
        for button in ("#settingsOpen","#helpOpen","#targetItem .paste","#equipment .base"):
            page.click(button)
            page.evaluate("document.getElementById('dialogBody').scrollTop=10000")
            bounds = page.locator("#dialogClose").bounding_box()
            assert 0 < bounds["y"] < height-bounds["height"]
            page.click("#dialogClose")
            assert not page.is_visible("dialog")
        assert page.evaluate("document.body.scrollWidth <= window.innerWidth")


if __name__ == "__main__":
    from playwright.sync_api import sync_playwright
    catalog = json.loads((Path(__file__).parent / "data/catalog.json").read_bytes())
    offline = dict(prices={}, leagues=[], error="Offline test")
    with patch.object(app, "get_prices", return_value=offline), app.Workshop(catalog) as server, sync_playwright() as p:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            browser = p.chromium.launch(channel="msedge", headless=True)
            page = browser.new_page(viewport={"width":1440,"height":1000})
            page.set_default_timeout(6000)
            errors = []
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.goto(server.url)
            check(page)
            assert not errors, errors
            browser.close()
            print("Shared base, affix editing, import, close and layout checks passed.")
        finally:
            server.shutdown()
