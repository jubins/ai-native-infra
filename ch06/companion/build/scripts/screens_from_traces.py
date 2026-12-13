"""Re-render the Jaeger figures from saved trace JSON, without rerunning the stack.

Starts from a running Jaeger (docker run -p 16686:16686 -p 4318:4318 jaegertracing/jaeger:2.22.0),
replays each file in ../screenshots/traces/ into it over OTLP with its original
IDs and timestamps, opens the trace, widens the
span-name column and saves a print-sized PNG (5.2 in at 300 dpi, UI text near 7 pt)
plus the row positions used for annotations.
"""
import json
import sys
import time
import urllib.request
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


def _value(v):
    if isinstance(v, bool):
        return {"boolValue": v}
    if isinstance(v, int):
        return {"intValue": str(v)}
    if isinstance(v, float):
        return {"doubleValue": v}
    return {"stringValue": str(v)}


KINDS = {"internal": 1, "server": 2, "client": 3, "producer": 4, "consumer": 5}


def replay(trace):
    """Jaeger JSON -> OTLP JSON, posted to Jaeger's OTLP receiver."""
    by_service = {}
    for sp in trace["spans"]:
        service = trace["processes"][sp["processID"]]["serviceName"]
        tags = {t["key"]: t["value"] for t in sp.get("tags", [])}
        refs = sp.get("references", [])
        # Jaeger reports a Kafka consumer's parent as FOLLOWS_FROM; it is still the parent.
        parent = next((r["spanID"] for r in refs if r["refType"] == "CHILD_OF"),
                      refs[0]["spanID"] if refs else "")
        status = {}
        if tags.get("otel.status_code") == "ERROR" or tags.get("error") is True:
            status = {"code": 2, "message": tags.get("otel.status_description", "")}
        attrs = [{"key": k, "value": _value(v)} for k, v in tags.items()
                 if k not in ("span.kind", "otel.status_code", "otel.status_description", "error",
                              "internal.span.format", "otel.scope.name")]
        by_service.setdefault(service, []).append({
            "traceId": sp["traceID"], "spanId": sp["spanID"], "parentSpanId": parent,
            "name": sp["operationName"], "kind": KINDS.get(tags.get("span.kind"), 1),
            "startTimeUnixNano": str(sp["startTime"] * 1000),
            "endTimeUnixNano": str((sp["startTime"] + sp["duration"]) * 1000),
            "attributes": attrs, "status": status})
    body = {"resourceSpans": [{"resource": {"attributes": [
        {"key": "service.name", "value": {"stringValue": svc}}]},
        "scopeSpans": [{"spans": spans}]} for svc, spans in by_service.items()]}
    req = urllib.request.Request("http://localhost:4318/v1/traces", data=json.dumps(body).encode(),
                                 headers={"content-type": "application/json"})
    urllib.request.urlopen(req).read()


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
            replay(json.loads(f.read_text())["data"][0])
            time.sleep(3)
            page.goto(f"http://localhost:16686/trace/{tid}", wait_until="load")
            time.sleep(5)
            widen(page)
            positions[name] = rows(page)
            page.screenshot(path=str(OUT / f"{name}.png"), full_page=True)
            print(f"saved {name}.png ({len(positions[name])} rows)")
        browser.close()
    (OUT / "rows.json").write_text(json.dumps({"scale": SCALE, "rows": positions}, indent=1))


if __name__ == "__main__":
    sys.exit(main())
