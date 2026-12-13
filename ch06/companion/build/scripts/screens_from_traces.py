"""Re-render the Jaeger figures from saved trace JSON, without rerunning the stack.

Starts from a running Jaeger (docker run -p 16686:16686 jaegertracing/jaeger:2.22.0),
loads each file in ../screenshots/traces/ through the UI's JSON upload, widens the
span-name column and saves a print-sized PNG (5.2 in at 300 dpi, UI text near 7 pt)
plus the row positions used for annotations.
"""
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
TRACES = ROOT / "screenshots" / "traces"
OUT = Path(__file__).resolve().parent.parent / "results" / "screens"
WIDTH, SCALE, NAME_SHARE = 700, 1560 / 700, 0.56


def widen(page):
    for sel in ('[class*="ColumnResizer--dragger"]', '[class*="Resizer--dragger"]',
                '[class*="ColumnResizer"]', '[class*="VerticalResizer"]'):
        loc = page.locator(sel)
        if loc.count():
            box = loc.first.bounding_box(timeout=5000)
            if not box:
                continue
            y = box["y"] + min(10, box["height"] / 2)
            page.mouse.move(box["x"] + box["width"] / 2, y)
            page.mouse.down()
            page.mouse.move(WIDTH * NAME_SHARE, y, steps=10)
            page.mouse.up()
            time.sleep(1)
            print(f"widened with {sel}")
            return True
    print("no resizer found; classes:", page.evaluate(
        "[...new Set([...document.querySelectorAll('[class]')].flatMap(e=>[...e.classList])"
        ".filter(c=>/esiz|Timeline|span-name/i.test(c)))].slice(0,40)"))
    return False


def rows(page):
    out = []
    for el in page.locator(".span-row").all():
        b = el.bounding_box()
        if b:
            out.append({"y": round(b["y"] + b["height"] / 2, 1),
                        "text": " ".join(el.inner_text().split())[:140]})
    return out


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    positions = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": WIDTH, "height": 900}, device_scale_factor=SCALE)
        for f in sorted(TRACES.glob("trace_*.json")):
            name = "jaeger_" + f.stem.removeprefix("trace_")
            tid = json.loads(f.read_text())["data"][0]["traceID"]
            page.goto("http://localhost:16686/search", wait_until="load")
            time.sleep(2)
            page.get_by_text("JSON File", exact=True).first.click()
            page.locator('input[type="file"]').first.set_input_files(str(f))
            time.sleep(3)
            page.locator(f'a[href*="{tid}"]').first.click()
            time.sleep(4)
            widen(page)
            positions[name] = rows(page)
            page.screenshot(path=str(OUT / f"{name}.png"), full_page=True)
            print(f"saved {name}.png ({len(positions[name])} rows)")
        browser.close()
    (OUT / "rows.json").write_text(json.dumps({"scale": SCALE, "rows": positions}, indent=1))


if __name__ == "__main__":
    sys.exit(main())
