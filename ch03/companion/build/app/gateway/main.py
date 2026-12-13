"""Gateway: routes by path prefix and enforces the published contract bundle.

Request path: Listing 3.1 (gateway/handler.py). The bundle is refreshed from
the control-plane database by a background thread every BUNDLE_REFRESH_S
seconds; a request never waits on that refresh. Until the first bundle is
published, every request passes through unchecked, as in chapter 2.

Upstream failures use the shared error format (Listing 3.5): a timeout after
UPSTREAM_TIMEOUT_S is UPSTREAM_TIMEOUT with retry_after_ms.
"""
import json
from contextlib import asynccontextmanager
from urllib.parse import parse_qs

import httpx
from fastapi import FastAPI, Request, Response

from common import config
from common.logs import log
from contracts.bundle import Message, bundles
from contracts.errors import error_response

from . import recorder, stats
from .handler import handle

# Upstream headers a caller needs: deprecation signals (Listing 3.7), replay
# markers (Listing 3.9) and the contract version an agent caches by (Listing 3.8).
PASSED_HEADERS = ("deprecation", "sunset", "link", "idempotent-replay", "retry-after",
                  "x-contract-version")

client = httpx.AsyncClient(timeout=httpx.Timeout(config.UPSTREAM_TIMEOUT_S, connect=2.0),
                           limits=httpx.Limits(max_connections=500))


@asynccontextmanager
async def lifespan(app):
    bundles.refresh()
    bundles.run_forever()
    recorder.start()
    log("INFO", "gateway started", bundle=bundles.current().version)
    yield
    await client.aclose()


app = FastAPI(title="gateway", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok", "service": "gateway", "bundle": bundles.current().version}


@app.get("/internal/stats")
def internal_stats(reset: bool = False):
    snap = {"bundle": bundles.current().version, "failed_bundle": bundles.failed_version,
            **stats.snapshot()}
    if reset:
        stats.reset()
    return snap


def _upstream(service):
    return next((url for prefix, url in config.ROUTES.items() if prefix.strip("/") == service),
                None)


async def forward(request, service):
    target = _upstream(service)
    if target is None:
        status, body = error_response(422, type="validation_error",
                                      error_code="UNKNOWN_OPERATION",
                                      message=f"No service serves {request.path}.",
                                      field="path", hint="Use /catalog, /checkout or /orders.")
        return Message(status=status, body=body)
    content = json.dumps(request.body).encode() if request.mappings else request.raw
    try:
        upstream = await client.request(request.method, f"{target}{request.path}",
                                        params=[(k, v) for k, vs in request.query.items()
                                                for v in vs],
                                        content=content,
                                        headers={"content-type": request.headers.get(
                                            "content-type", "application/json")})
    except httpx.TimeoutException:
        status, body = error_response(
            503, type="server_error", error_code="UPSTREAM_TIMEOUT",
            message=f"{service.capitalize()} did not answer within "
                    f"{config.UPSTREAM_TIMEOUT_S:g} s.",
            retryable=True, retry_after_ms=config.UPSTREAM_RETRY_AFTER_MS)
        return Message(status=status, body=body)
    except httpx.TransportError as exc:
        log("ERROR", f"upstream {service} unreachable", error=type(exc).__name__)
        status, body = error_response(
            503, type="server_error", error_code="UPSTREAM_UNAVAILABLE",
            message=f"{service.capitalize()} could not be reached.",
            retryable=True, retry_after_ms=config.UPSTREAM_RETRY_AFTER_MS)
        return Message(status=status, body=body)
    try:
        body = upstream.json()
    except ValueError:
        body = None
    headers = {k: v for k, v in upstream.headers.items()
               if k.lower() in PASSED_HEADERS}
    return Message(status=upstream.status_code, body=body, raw=upstream.content,
                   headers=headers)


@app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
async def proxy(path: str, request: Request):
    raw = await request.body()
    try:
        body = json.loads(raw) if raw else None
    except ValueError:
        body = None
    msg = Message(method=request.method, path="/" + path,
                  query=parse_qs(request.url.query, keep_blank_values=True),
                  body=body, raw=raw, headers=dict(request.headers))
    if msg.path.endswith("/openapi.json"):
        # Contract discovery is not itself an operation in the contract.
        response = await forward(msg, bundles.current().for_path(msg.path).service)
    else:
        response = await handle(msg, forward)
        if not response.rejected:
            recorder.record(bundles.current().for_path(msg.path).service, msg, response)
    content = json.dumps(response.body).encode() if (
        response.mappings or not response.raw) and response.body is not None else response.raw
    return Response(content, status_code=response.status, media_type="application/json",
                    headers={k: v for k, v in response.headers.items() if v})
