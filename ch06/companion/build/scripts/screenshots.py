"""Screenshots of the measured run for the chapter (Jaeger, Prometheus, Alertmanager).

Runs on the host after measured_run.sh:  python3 scripts/screenshots.py
Needs: pip install playwright && playwright install --with-deps chromium
"""
import subprocess
import time
import urllib.parse
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parent.parent / "results" / "screens"


def sql(q):
    return subprocess.run(["docker", "compose", "exec", "-T", "postgres", "psql", "-U", "platform",
                           "-d", "platform", "-tAc", q], capture_output=True, text=True,
                          cwd=OUT.parent.parent).stdout.strip()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    order_trace = sql("SELECT trace_id FROM orders WHERE order_id = '5521'")
    agent_trace = sql("SELECT trace_id FROM model_usage WHERE component = 'investigation-agent'"
                      " AND trace_id IS NOT NULL ORDER BY id LIMIT 1")
    expr = "burn_rate:orders_requests:5m"
    shots = [
        ("jaeger_order_5521", f"http://localhost:16686/trace/{order_trace}", 4),
        ("jaeger_investigation", f"http://localhost:16686/trace/{agent_trace}", 4),
        ("prometheus_burn_rate",
         "http://localhost:9090/query?g0.expr=" + urllib.parse.quote(expr) +
         "&g0.tab=graph&g0.range_input=30m&g1.expr=" +
         urllib.parse.quote("max(orders_pool_in_use)") + "&g1.tab=graph&g1.range_input=30m", 5),
        ("alertmanager_alerts", "http://localhost:9093/#/alerts", 3),
    ]
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1600, "height": 1000}, device_scale_factor=2)
        for name, url, wait in shots:
            try:
                page.goto(url, wait_until="networkidle", timeout=30000)
                time.sleep(wait)
                page.screenshot(path=str(OUT / f"{name}.png"), full_page=True)
                print(f"saved {name}.png  ({url})")
            except Exception as exc:
                print(f"failed {name}: {exc}")
        browser.close()


if __name__ == "__main__":
    main()
