"""Gateway: routes by path prefix to catalog, checkout and orders.

It never calls a model (Listing 2.10 #B). An unreachable service is an ERROR
line; a slow or busy one is passed through with its own status.
"""
import os

import httpx
from fastapi import FastAPI, Request, Response

from common.logs import log, new_trace

ROUTES = {
    "/products": os.getenv("CATALOG_URL", "http://catalog:8001"),
    "/checkout": os.getenv("CHECKOUT_URL", "http://checkout:8002"),
    "/orders": os.getenv("ORDERS_URL", "http://orders:8003"),
}
client = httpx.AsyncClient(timeout=httpx.Timeout(320.0, connect=2.0),
                           limits=httpx.Limits(max_connections=500))
app = FastAPI(title="gateway")


@app.get("/health")
def health():
    return {"status": "ok", "service": "gateway"}


@app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
async def proxy(path: str, request: Request):
    target = next((url for prefix, url in ROUTES.items()
                   if ("/" + path).startswith(prefix)), None)
    if target is None:
        return Response(status_code=404)
    try:
        upstream = await client.request(request.method, f"{target}/{path}",
                                        params=request.query_params,
                                        content=await request.body(),
                                        headers={"content-type": request.headers.get(
                                            "content-type", "application/json")})
    except httpx.TransportError as exc:
        service = target.split("//")[1].split(":")[0]
        log("ERROR", f"upstream {service} connection refused", route="/" + path.split("/")[0],
            trace=new_trace(), error=type(exc).__name__)
        return Response(status_code=502)
    return Response(upstream.content, status_code=upstream.status_code,
                    media_type=upstream.headers.get("content-type"))
