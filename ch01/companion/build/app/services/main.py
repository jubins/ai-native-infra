"""Stub domain services from section 1.7: Catalog, Checkout and Orders.

Each answers the paths it owns and returns 404 for anything else, so a
request the gateway sends to the wrong service shows up as misrouted in the
gateway's telemetry. SERVICE_NAME picks which service this process is.
"""
from common import config
from common.http import Response, serve

OWNED = {
    "catalog": ("/catalog", "/search", "/products"),
    "checkout": ("/cart", "/checkout", "/payments"),
    "orders": ("/orders", "/shipments", "/returns"),
}


def owns(service, path):
    p = path.split("?", 1)[0]
    return any(p == pre or p.startswith(pre + "/") for pre in OWNED[service])


def handle(request):
    name = config.SERVICE_NAME
    if request.path == "/health":
        return Response(200, {"service": name, "ok": True})
    if owns(name, request.path):
        return Response(200, {"service": name, "path": request.path})
    return Response(404, {"service": name, "error": "not_found", "path": request.path})


def main():
    if config.SERVICE_NAME not in OWNED:
        raise SystemExit(f"SERVICE_NAME must be one of {sorted(OWNED)}")
    print(f"{config.SERVICE_NAME} listening on :{config.SERVICE_PORT}", flush=True)
    serve(config.SERVICE_PORT, handle)


if __name__ == "__main__":
    main()
