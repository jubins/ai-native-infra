"""Screenshots of the measured run, sized for a printed page (Manning: at most
5.2-5.6 in wide at 300 dpi, text no smaller than 7 pt).

The browser window is 700 CSS pixels wide and rendered at 2.23x, giving
1560-pixel images (5.2 in at 300 dpi) with 13-pixel UI text near 7 pt.
Writes results/screens/*.png, the row positions of every Jaeger span
(results/screens/rows.json) for placing annotations, and the raw trace JSON,
which Jaeger's UI can load again later without rerunning the stack.

Runs on the host after measured_run.sh:  python3 scripts/screenshots.py
Needs: pip install playwright && playwright install --with-deps chromium
"""
import json
import subprocess
import time
import urllib.parse
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BUILD = Path(__file__).resolve().parent.parent
OUT = BUILD / "results" / "screens"
WIDTH, SCALE = 700, 1560 / 700


def sql(q):
    return subprocess.run(["docker", "compose", "exec", "-T", "postgres", "psql", "-U", "platform",
                           "-d", "platform", "-tAc", q], capture_output=True, text=True,
                          cwd=BUILD).stdout.strip()


def widen_name_column(page, share=0.5):
    """Drag Jaeger's column divider so span names are readable in a narrow window."""
    try:
        handle = page.locator(".TimelineColumnResizer--dragger").first
        box = handle.bounding_box()
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + 5)
        page.mouse.down()
        page.mouse.move(WIDTH * share, box["y"] + 5, steps=8)
        page.mouse.up()
        time.sleep(1)
    except Exception as exc:
        print(f"column resize skipped: {exc}")


def span_rows(page):
    rows = []
    for el in page.locator(".span-row").all():
        b = el.bounding_box()
        if b:
            rows.append({"y": round(b["y"] + b["height"] / 2, 1), "h": round(b["height"], 1),
                         "text": " ".join(el.inner_text().split())[:120]})
    return rows


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    order_trace = sql("SELECT trace_id FROM orders WHERE order_id = '5521'")
    agent_trace = sql("SELECT trace_id FROM model_usage WHERE component = 'investigation-agent'"
                      " AND trace_id IS NOT NULL ORDER BY id LIMIT 1")
    for name, tid in (("trace_order_5521", order_trace), ("trace_investigation", agent_trace)):
        try:
            data = urllib.request.urlopen(f"http://localhost:16686/api/traces/{tid}").read()
            (OUT / f"{name}.json").write_bytes(data)
        except Exception as exc:
            print(f"trace json {name}: {exc}")
    prom = ("http://localhost:9090/query?g0.expr=" + urllib.parse.quote("burn_rate:orders_requests:5m")
            + "&g0.tab=graph&g0.range_input=30m&g1.expr=" + urllib.parse.quote("max(orders_pool_in_use)")
            + "&g1.tab=graph&g1.range_input=30m")
    shots = [("jaeger_order_5521", f"http://localhost:16686/trace/{order_trace}", True),
             ("jaeger_investigation", f"http://localhost:16686/trace/{agent_trace}", True),
             ("prometheus_burn_rate", prom, False),
             ("alertmanager_alerts", "http://localhost:9093/#/alerts", False)]
    positions = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": WIDTH, "height": 900}, device_scale_factor=SCALE,
                                color_scheme="light")
        for name, url, jaeger in shots:
            try:
                page.goto(url, wait_until="load", timeout=30000)
                time.sleep(5)
                if jaeger:
                    widen_name_column(page)
                    positions[name] = span_rows(page)
                page.screenshot(path=str(OUT / f"{name}.png"), full_page=True)
                print(f"saved {name}.png")
            except Exception as exc:
                print(f"failed {name}: {exc}")
        browser.close()
    (OUT / "rows.json").write_text(json.dumps({"scale": SCALE, "rows": positions}, indent=1))


if __name__ == "__main__":
    main()
