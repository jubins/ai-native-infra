"""The gateway: path rules as before, plus /agent/query and /mcp (section 4.7).

The gateway has no model client: its container starts with MODEL_API_KEY
blanked, and nothing here imports ask_model. Its only outbound AI call is the
embedding of a text request, inside a 40 ms budget.
"""
import hashlib
import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from common import config, db

from . import mcp, policy, routing

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("gateway")

PATH_RULES = {
    "/products": config.SERVICE_URLS["catalog"],
    "/checkout": config.SERVICE_URLS["checkout"],
    "/orders": config.SERVICE_URLS["orders"],
}
proxy_client = httpx.Client(timeout=httpx.Timeout(10.0, connect=2.0))
pool = ThreadPoolExecutor(max_workers=8)
app = FastAPI(title="gateway")


# ---------------------------------------------------------------- the current route table

class RouteTables:
    """route_tables.current(): the version the pointer names, held in memory.

    If a reload fails, the last good table stays (Table 4.2). A table older
    than an hour means the refresher has stopped: alert, keep serving.
    """

    def __init__(self):
        self._table = None
        self._checked = 0.0
        self._lock = threading.Lock()
        self._stale_alerted = None

    def current(self):
        now = time.monotonic()
        if self._table is None or now - self._checked > config.TABLE_RELOAD_EVERY_S:
            with self._lock:
                self._checked = now
                self._reload()
        return self._table

    def _reload(self):
        try:
            row = db.one(
                "SELECT t.version, t.entries, t.embedding_model, t.threshold, t.margin,"
                " t.published_at, extract(epoch FROM now() - t.published_at) AS age_s"
                " FROM route_table_pointer p JOIN route_tables t ON t.version = p.version"
                " WHERE p.name = 'current'")
        except Exception as exc:
            log.error("ALERT route table failed to load (%s); keeping version %s",
                      type(exc).__name__, getattr(self._table, "version", None))
            return
        if row is None:
            return
        if self._table is None or row["version"] != self._table.version:
            try:
                table = routing.RouteTable.from_row(row)
            except Exception:
                log.exception("ALERT route table %s is invalid; keeping the last good one",
                              row["version"])
                return
            self._table = table
            mcp.index.reviewed = {e["id"].split(".", 1)[1]: e["description"]
                                  for e in row["entries"] if e["kind"] == "tool"}
            log.info("loaded route table version %s (%s entries)", table.version,
                     len(table.entries))
        if row["age_s"] > config.TABLE_STALE_AFTER_S and self._stale_alerted != row["version"]:
            self._stale_alerted = row["version"]
            log.warning("ALERT route table %s is older than %ss: the refresher has stopped",
                        row["version"], config.TABLE_STALE_AFTER_S)


route_tables = RouteTables()


@app.get("/health")
def health():
    table = route_tables.current()
    return {"status": "ok", "service": "gateway",
            "route_table_version": table.version if table else None,
            "embedding_circuit_open": routing.breaker.is_open()}


# ---------------------------------------------------------------- Listing 4.7

def audit_write(caller, text, decision, version):
    db.execute(
        "INSERT INTO routing_audit (at, caller, query_hash, decision, targets, best_score,"
        " margin, table_version) VALUES (now(), %s, %s, %s, %s, %s, %s, %s)",
        (caller.name, hashlib.sha256(routing.normalize(text).encode()).hexdigest()[:16],
         decision.kind if decision.kind != "fallback" else f"fallback:{decision.reason}",
         decision.targets or None, decision.score, decision.margin, version or 0))


def record_unrouted(text, decision):
    try:
        db.execute("INSERT INTO unrouted_requests (text, reason) VALUES (%s, %s)",
                   (text, decision.reason or decision.kind))
    except Exception:
        log.exception("could not store unrouted request")


def record_timings(decision, timings, total_ms):
    try:
        route_ms = sum(timings.get(k, 0) for k in
                       ("normalize_ms", "cache_ms", "embed_ms", "nearest_ms", "check_ms"))
        db.execute(
            "INSERT INTO route_timings (decision, cache_hit, normalize_ms, cache_ms, embed_ms,"
            " nearest_ms, check_ms, route_ms, total_ms) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (decision.kind if decision.kind != "fallback" else f"fallback:{decision.reason}",
             timings.get("cache_hit", False), timings.get("normalize_ms"), timings.get("cache_ms"),
             timings.get("embed_ms"), timings.get("nearest_ms"), timings.get("check_ms"),
             route_ms, total_ms))
    except Exception:
        log.exception("could not record timings")


@app.post("/agent/query")
async def agent_query_route(request: Request):
    return await run_in_threadpool(agent_query, request.headers, await request.body())


def agent_query(headers, body):
    started = time.perf_counter()
    caller = policy.authenticate(headers.get("authorization"))           # A
    if caller is None:
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    text = _request_text(body)
    if not text:
        return JSONResponse({"error": 'send {"text": "..."}'}, status_code=400)
    table = route_tables.current()
    timings = {}
    decision = routing.cached_route(caller.tenant, text, table, timings)
    try:
        audit_write(caller, text, decision, table.version if table else None)   # B
    except Exception:
        log.exception("audit write failed; refusing the request")
        return JSONResponse({"error": "audit unavailable"}, status_code=503)
    if decision.kind != "route":
        record_unrouted(text, decision)
        record_timings(decision, timings, (time.perf_counter() - started) * 1000)
        return JSONResponse(decision.body() | {"table_version":                 # C
                                               table.version if table else None})
    results = dict(pool.map(lambda t: mcp.call_target(caller, t, text),          # D
                            decision.targets))
    record_timings(decision, timings, (time.perf_counter() - started) * 1000)
    servers = ", ".join(dict.fromkeys(t.split(".")[0] for t in decision.targets))
    return JSONResponse(decision.body() | {"table_version": table.version,        # E
                                           "results": results},
                        headers={"X-Routed-To": servers})


def _request_text(raw):
    # Listing 4.9 sends JSON with curl -d and no content-type, so parse the
    # body as JSON whatever the header says.
    try:
        return (json.loads(raw or b"{}").get("text") or "").strip()
    except (json.JSONDecodeError, AttributeError):
        return ""


# ---------------------------------------------------------------- /mcp

@app.post("/mcp")
async def mcp_route(request: Request):
    return await run_in_threadpool(mcp_call, request.headers, await request.body())


def mcp_call(headers, body):
    caller = policy.authenticate(headers.get("authorization"))
    if caller is None:
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    method = headers.get("mcp-method")
    if method == "tools/list":
        tools, ttl, public = mcp.index.all_tools()
        visible = [t for t in tools if t["name"] in caller.tools]
        result = {"tools": visible}
        if ttl is not None:
            result.update(ttlMs=max(ttl, 0), cacheScope="public" if public else "private")
        try:
            rid = json.loads(body or b"{}").get("id")
        except json.JSONDecodeError:
            rid = None
        return JSONResponse({"jsonrpc": "2.0", "id": rid, "result": result})
    if method != "tools/call":
        return JSONResponse({"error": "only tools/list and tools/call pass the gateway"},
                            status_code=400)
    tool = headers.get("mcp-name")               # routed and checked on the header alone
    if not tool:
        return JSONResponse({"error": "Mcp-Name header required"}, status_code=400)
    try:
        arguments = (json.loads(body).get("params") or {}).get("arguments") or {}
    except (json.JSONDecodeError, AttributeError):
        arguments = {}
    status, payload = mcp.forward(caller, tool, body, arguments, "mcp")
    return JSONResponse(payload, status_code=status)


# ---------------------------------------------------------------- path rules, unchanged

@app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
async def proxy_route(path: str, request: Request):
    return await run_in_threadpool(proxy, path, request, await request.body())


def proxy(path, request, body):
    target = next((url for prefix, url in PATH_RULES.items()
                   if ("/" + path).startswith(prefix)), None)
    if target is None:
        return Response(status_code=404)
    try:
        upstream = proxy_client.request(request.method, f"{target}/{path}",
                                        params=request.query_params, content=body,
                                        headers={"content-type": request.headers.get(
                                            "content-type", "application/json")})
    except httpx.TransportError:
        return Response(status_code=502)
    return Response(upstream.content, status_code=upstream.status_code,
                    media_type=upstream.headers.get("content-type"))
