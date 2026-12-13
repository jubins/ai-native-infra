"""A thin MCP server adapter for the 2026-07-28 revision (section 4.5.2).

It gives Listing 4.8 its exact shape:

    server = MCPServer("orders")
    @server.tool(read_only = True)
    def get_order(order_id: str) -> Order: ...
    server.cache_tool_list(ttl = 10 min, scope = "public")
    server.serve(transport = "streamable-http")

What it implements: JSON-RPC 2.0 over Streamable HTTP at POST /mcp, stateless
(no initialize handshake, no session), the Mcp-Method and Mcp-Name headers
checked against the body, tools/list with ttlMs and cacheScope, tools/call with
errors returned as data (isError). Nothing else from the specification.
"""
import inspect
import json
import os
import typing
from datetime import timedelta

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

PROTOCOL_VERSION = "2026-07-28"
_JSON_TYPES = {str: "string", int: "integer", float: "number", bool: "boolean"}


class ServiceAPI:
    """The same HTTP API every other client of the service uses."""

    def __init__(self, base_url):
        self.base_url = base_url.rstrip("/")

    def get(self, path, **params):
        r = httpx.get(self.base_url + path, params={k: v for k, v in params.items()
                                                     if v is not None}, timeout=5)
        r.raise_for_status()
        return r.json()


class MCPServer:
    def __init__(self, name):
        self.name = name
        self.tools = {}
        self.ttl_ms = None
        self.cache_scope = None
        self.app = FastAPI(title=f"mcp-{name}")
        self.app.post("/mcp")(self._handle)
        self.app.get("/health")(lambda: {"status": "ok", "server": self.name})

    # ------------------------------------------------------------ registration

    def tool(self, read_only):
        def register(fn):
            doc = inspect.getdoc(fn) or ""
            self.tools[fn.__name__] = {
                "fn": fn,
                "definition": {
                    "name": fn.__name__,
                    "description": " ".join(doc.split()),
                    "inputSchema": _input_schema(fn),
                    "annotations": {"readOnlyHint": bool(read_only)},
                },
            }
            return fn
        return register

    def cache_tool_list(self, ttl, scope):
        if isinstance(ttl, timedelta):
            ttl = ttl.total_seconds()
        self.ttl_ms = int(ttl * 1000)
        self.cache_scope = scope

    def serve(self, transport="streamable-http", port=None):
        if transport != "streamable-http":
            raise ValueError("this adapter serves Streamable HTTP only")
        import uvicorn
        uvicorn.run(self.app, host="0.0.0.0", port=int(port or os.getenv("PORT", "9000")),
                    log_level="warning")

    # ------------------------------------------------------------ the wire

    async def _handle(self, request: Request):
        try:
            body = json.loads(await request.body())
        except json.JSONDecodeError:
            return _error(None, -32700, "parse error", 400)
        rid = body.get("id")
        method = body.get("method")
        params = body.get("params") or {}
        version = request.headers.get("mcp-protocol-version") or \
            (params.get("_meta") or {}).get("io.modelcontextprotocol/protocolVersion")
        if version != PROTOCOL_VERSION:
            return _error(rid, -32600, f"unsupported protocol version {version!r}", 400)
        # The headers must match the body, so a caller cannot pass a policy
        # check with one tool name and call another (section 4.5.3).
        if request.headers.get("mcp-method") != method:
            return _error(rid, -32600, "Mcp-Method header does not match the body", 400)
        if method == "tools/call" and request.headers.get("mcp-name") != params.get("name"):
            return _error(rid, -32600, "Mcp-Name header does not match the body", 400)

        if method == "tools/list":
            result = {"tools": [t["definition"] for t in self.tools.values()]}
            if self.ttl_ms is not None:
                result.update(ttlMs=self.ttl_ms, cacheScope=self.cache_scope)
            return JSONResponse({"jsonrpc": "2.0", "id": rid, "result": result})
        if method == "tools/call":
            tool = self.tools.get(params.get("name"))
            if tool is None:
                return _error(rid, -32602, f"unknown tool {params.get('name')!r}", 200)
            try:
                value = tool["fn"](**(params.get("arguments") or {}))
                result = {"content": [{"type": "text", "text": json.dumps(value)}],
                          "structuredContent": value if isinstance(value, dict)
                          else {"items": value},
                          "isError": False}
            except Exception as exc:   # errors come back as data the model can read
                result = {"content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}],
                          "isError": True}
            return JSONResponse({"jsonrpc": "2.0", "id": rid, "result": result})
        return _error(rid, -32601, f"method {method!r} not supported", 200)


def _error(rid, code, message, status):
    return JSONResponse({"jsonrpc": "2.0", "id": rid,
                         "error": {"code": code, "message": message}}, status_code=status)


def _input_schema(fn):
    hints = typing.get_type_hints(fn)
    props, required = {}, []
    for name, param in inspect.signature(fn).parameters.items():
        props[name] = {"type": _JSON_TYPES.get(hints.get(name), "string")}
        if param.default is inspect.Parameter.empty:
            required.append(name)
        else:
            props[name]["default"] = param.default
    return {"type": "object", "properties": props, "required": required}
