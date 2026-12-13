"""The API gateway: the fast path of Listing 1.2, or Listing 1.1 on request.

GATEWAY_MODE=table (default, Listing 1.2)
    handle_request looks the path up in the routing table and forwards.
    The table is reloaded by a background thread; if the table store is
    slow or down, the gateway keeps the last good table. No request waits
    on the control plane, and this process never reads a model key.

GATEWAY_MODE=model_in_path (Listing 1.1, the anti-pattern)
    handle_request asks the model which backend to use, on every request,
    with a 2000 ms timeout, no schema and no fallback. Run only by the
    gateway-in-path service, so it can be measured beside the real gateway.

Every request writes one telemetry row (request_log) from a background
thread: backend, status, upstream time and the gateway's own overhead.
"""
import json
import queue
import threading
import time

import httpx

from common import config, db, model
from common.http import Response, serve
from common.table import load_active

_state = {"version": None, "table": None, "backends": {}}
_telemetry = queue.Queue(maxsize=50_000)
_client = httpx.Client(timeout=config.UPSTREAM_TIMEOUT_S,
                       limits=httpx.Limits(max_connections=200, max_keepalive_connections=50))


# ------------------------------------------------------------ fast path

def handle_request(request):
    """Listing 1.2, fast path: a table lookup, then forward."""
    route = _state["table"].lookup(request.path) if _state["table"] else None   #D
    if route is None:
        return None, Response(404, {"error": "no_route", "path": request.path})
    return route.backend, forward(request, route.backend)


def handle_request_in_path(request):
    """Listing 1.1: every request waits on a model call."""
    backend = model.ask_model(                                                   #A
        "Which backend should handle this? " + describe(request),
        timeout=config.IN_PATH_TIMEOUT_MS / 1000,                                #B
        job="gateway_in_path",
        max_tokens=16,
        fake=_fake_backend,
    )
    return backend, forward(request, backend)                                   #C


def describe(request):
    names = ", ".join(sorted(_state["backends"]) or config.BACKENDS)
    return (f"Backends: {names}. Request: {request.method} {request.path}. "
            "Answer with the backend name only.")


def _fake_backend(prompt):
    """Deterministic stand-in for the model, keyed on the first path segment."""
    path = prompt.split("Request: ", 1)[1].split(" ", 1)[1].split(".", 1)[0]
    first = path.strip("/").split("/", 1)[0].split("?", 1)[0]
    for name, desc in sorted(_state["backends"].items()):
        if first and first.rstrip("s") in desc["description"].lower():
            return name
    return "unknown"


def forward(request, backend):
    """Send the request to `backend` unchanged. A backend name that is not
    registered (a malformed model answer, or None) is a 502."""
    target = _state["backends"].get(backend) if isinstance(backend, str) else None
    if target is None:
        return Response(502, {"error": "bad_backend", "backend": backend})
    headers = {k: v for k, v in request.headers.items()
               if k.lower() not in ("host", "content-length", "connection")}
    started = time.perf_counter()
    try:
        r = _client.request(request.method, target["url"] + request.path,
                            content=request.body, headers=headers)
        resp = Response(r.status_code, r.content,
                        {"Content-Type": r.headers.get("content-type", "application/json")})
    except httpx.HTTPError as exc:
        resp = Response(502, {"error": "upstream_unreachable", "detail": type(exc).__name__})
    resp.upstream_ms = (time.perf_counter() - started) * 1000   # excluded from overhead
    return resp


def handle(request):
    if request.path.startswith("/__gateway/"):
        return Response(200, {"mode": config.GATEWAY_MODE, "table_version": _state["version"],
                              "routes": len(_state["table"] or [])})
    started = time.perf_counter()
    if config.GATEWAY_MODE == "model_in_path":
        backend, resp = handle_request_in_path(request)
    else:
        backend, resp = handle_request(request)
    total_ms = (time.perf_counter() - started) * 1000
    upstream_ms = getattr(resp, "upstream_ms", 0.0)
    _log(request, backend, resp.status, upstream_ms, total_ms, _misroute_reason(resp))
    resp.headers.update({"X-Gateway-Mode": config.GATEWAY_MODE,
                         "X-Backend": backend if isinstance(backend, str) else "",
                         "X-Table-Version": _state["version"] or ""})
    return resp


def _misroute_reason(resp):
    if resp.status == 404:
        try:
            err = json.loads(resp.body).get("error")
        except Exception:
            err = None
        return "no_route" if err == "no_route" else "not_found_on_backend"
    if resp.status == 502:
        return "bad_backend_or_unreachable"
    if resp.status >= 500:
        return "backend_error"
    return None


def _log(request, backend, status, upstream_ms, total_ms, reason):
    row = (config.GATEWAY_MODE, request.method, request.path.split("?", 1)[0],
           backend if isinstance(backend, str) else None, status,
           round(upstream_ms, 3), round(total_ms - upstream_ms, 3), round(total_ms, 3),
           _state["version"], reason is not None, reason)
    try:
        _telemetry.put_nowait(row)
    except queue.Full:
        pass   # telemetry is best effort; the request already went through


# ------------------------------------------------------------ background threads

def _reload_loop():
    """Pick up a newly published (or rolled-back) table. On any failure,
    keep serving the last good table."""
    while True:
        try:
            version, table = load_active()
            backends = {r["name"]: {"url": r["url"], "description": r["description"]}
                        for r in db.query("SELECT name, url, description FROM backends")}
            if version != _state["version"]:
                print(f"routing table v{version} loaded ({len(table)} routes)", flush=True)
            _state.update(version=version, table=table, backends=backends)
        except Exception as exc:
            db.reset()
            if _state["table"] is not None:
                print(f"table store unavailable ({type(exc).__name__}); "
                      f"keeping v{_state['version']}", flush=True)
        time.sleep(config.TABLE_RELOAD_S)


def _telemetry_loop():
    from common import db as tdb
    while True:
        rows = [_telemetry.get()]
        while len(rows) < 500:
            try:
                rows.append(_telemetry.get_nowait())
            except queue.Empty:
                break
        try:
            with tdb.conn().cursor() as cur:
                cur.executemany(
                    "INSERT INTO request_log (gateway, method, path, backend, status, upstream_ms,"
                    " overhead_ms, total_ms, table_version, misrouted, reason)"
                    " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", rows)
        except Exception:
            tdb.reset()    # dropped rows; the fast path is unaffected


def main():
    if config.GATEWAY_MODE == "table" and config.MODEL_API_KEY:
        raise SystemExit("the table-mode gateway must not be given MODEL_API_KEY")
    threading.Thread(target=_reload_loop, name="table-reload", daemon=True).start()
    threading.Thread(target=_telemetry_loop, name="telemetry", daemon=True).start()
    for _ in range(100):                     # wait for the first table at startup only
        if _state["table"] is not None:
            break
        time.sleep(0.2)
    print(f"gateway ({config.GATEWAY_MODE}) listening on :{config.GATEWAY_PORT}", flush=True)
    serve(config.GATEWAY_PORT, handle)


if __name__ == "__main__":
    main()
