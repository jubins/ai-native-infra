"""The gateway's side of MCP: the tool index, the policy check and the audited call.

Both /mcp and /agent/query call tools through call_tool, so the allowlist,
the rate limits and the audit row apply to every tool call (Listing 4.7, #D).
"""
import itertools
import json
import logging
import re
import threading
import time

import httpx

from common import config, db

from . import policy

log = logging.getLogger("gateway.mcp")
_ids = itertools.count(1)
client = httpx.Client(timeout=httpx.Timeout(5.0, connect=1.0))


def headers(method, name=None):
    h = {"content-type": "application/json",
         "MCP-Protocol-Version": config.MCP_PROTOCOL_VERSION, "Mcp-Method": method}
    if name:
        h["Mcp-Name"] = name
    return h


class ToolIndex:
    """Tool name -> server and definition, from each server's tools/list.

    A list marked cacheScope "public" is fetched once and shared by every
    caller until its ttlMs runs out (section 4.5.3).
    """

    def __init__(self):
        self._lists = {}            # server -> (definitions, expires_at, scope)
        self._lock = threading.Lock()
        self.reviewed = {}          # tool name -> reviewed description (from the route table)

    def server_list(self, server):
        with self._lock:
            cached = self._lists.get(server)
            if cached and cached[1] > time.monotonic():
                return cached[0]
        body = {"jsonrpc": "2.0", "id": next(_ids), "method": "tools/list", "params": {}}
        try:
            r = client.post(config.MCP_SERVERS[server], json=body, headers=headers("tools/list"))
            result = r.json()["result"]
        except Exception as exc:
            log.warning("tools/list from %s failed: %s", server, type(exc).__name__)
            return cached[0] if cached else []
        tools = result.get("tools", [])
        self._check_drift(server, tools)
        if result.get("cacheScope") == "public" and result.get("ttlMs"):
            with self._lock:
                self._lists[server] = (tools, time.monotonic() + result["ttlMs"] / 1000,
                                       "public")
        return tools

    def _check_drift(self, server, tools):
        for t in tools:
            reviewed = self.reviewed.get(t["name"])
            if reviewed is not None and reviewed != t["description"]:
                log.error("ALERT tools/list drift: %s.%s description differs from the reviewed"
                          " registry entry", server, t["name"])

    def find(self, tool):
        for server in config.MCP_SERVERS:
            for definition in self.server_list(server):
                if definition["name"] == tool:
                    return server, definition
        return None, None

    def all_tools(self):
        out, ttl, public = [], None, True
        for server in config.MCP_SERVERS:
            tools = self.server_list(server)
            out.extend(tools)
            cached = self._lists.get(server)
            if cached:
                left = int((cached[1] - time.monotonic()) * 1000)
                ttl = left if ttl is None else min(ttl, left)
            else:
                public = False
        return out, ttl, public


index = ToolIndex()


def audit_start(caller, server, tool, arguments, via):
    row = db.one("INSERT INTO tool_call_audit (caller, server, tool, arguments, outcome, via)"
                 " VALUES (%s,%s,%s,%s,'started',%s) RETURNING id",
                 (caller, server, tool, db.jsonb(arguments), via))
    return row["id"]


def audit_finish(audit_id, outcome, latency_ms):
    try:
        db.execute("UPDATE tool_call_audit SET outcome = %s, latency_ms = %s WHERE id = %s",
                   (outcome, round(latency_ms, 2), audit_id))
    except Exception:
        log.exception("audit update failed for tool call %s", audit_id)


def audit_refused(caller, server, tool, arguments, outcome, via):
    db.execute("INSERT INTO tool_call_audit (caller, server, tool, arguments, outcome, via)"
               " VALUES (%s,%s,%s,%s,%s,%s)",
               (caller, server, tool, db.jsonb(arguments), outcome, via))


def forward(caller, tool, raw_body, arguments, via):
    """Policy check, audit row, then the call. Returns (http_status, json_body)."""
    server, definition = index.find(tool)
    ok, why = policy.allowed(caller, tool, definition)
    if not ok:
        audit_refused(caller.name, server, tool, arguments, "denied:" + why, via)
        return 403, {"error": "tool not allowed for this caller", "reason": why}
    if not policy.limiter.allow(caller.name, tool):
        audit_refused(caller.name, server, tool, arguments, "rate_limited", via)
        return 429, {"error": "rate limit for this tool"}
    audit_id = audit_start(caller.name, server, tool, arguments, via)   # before the call
    started = time.perf_counter()
    try:
        r = client.post(config.MCP_SERVERS[server], content=raw_body,
                        headers=headers("tools/call", tool))
        payload = r.json()
    except Exception as exc:
        audit_finish(audit_id, "upstream_error", (time.perf_counter() - started) * 1000)
        return 502, {"error": f"{server} MCP server unavailable", "detail": type(exc).__name__}
    if r.status_code != 200 or "error" in payload:
        outcome = "rejected"
    else:
        outcome = "tool_error" if payload["result"].get("isError") else "ok"
    audit_finish(audit_id, outcome, (time.perf_counter() - started) * 1000)
    return r.status_code, payload


def call_tool(caller, tool, arguments, via):
    body = {"jsonrpc": "2.0", "id": next(_ids), "method": "tools/call",
            "params": {"name": tool, "arguments": arguments,
                       "_meta": {"io.modelcontextprotocol/protocolVersion":
                                 config.MCP_PROTOCOL_VERSION}}}
    return forward(caller, tool, json.dumps(body).encode(), arguments, via)


# ---------------------------------------------------------------- arguments from text

ORDER_ID = re.compile(r"\border\s*(?:number|no\.?|#)?\s*#?(\d{3,})", re.I)


def arguments_for(definition, caller, text):
    """Deterministic argument filling for /agent/query. No model involved.

    order_id comes from "order 1234" in the text, customer_id from the caller,
    query from the text itself. A missing required argument is reported.
    """
    args, missing = {}, []
    for name in (definition.get("inputSchema") or {}).get("required", []):
        if name == "order_id":
            m = ORDER_ID.search(text)
            if m:
                args[name] = m.group(1)
        elif name == "customer_id" and caller.customer_id:
            args[name] = caller.customer_id
        elif name == "query":
            args[name] = text
        if name not in args:
            missing.append(name)
    return args, missing


def call_target(caller, target, text):
    """mcp.call(caller, target, request) from Listing 4.7: target is server.tool."""
    server, _, tool = target.partition(".")
    found_server, definition = index.find(tool)
    if definition is None or found_server != server:
        return target, {"isError": True, "error": f"no tool {target} on the MCP servers"}
    args, missing = arguments_for(definition, caller, text)
    if missing:
        audit_refused(caller.name, server, tool, args, "missing_argument", "agent_query")
        return target, {"isError": True, "error": "missing argument: " + ", ".join(missing)}
    status, payload = call_tool(caller, tool, args, "agent_query")
    if status != 200 or "error" in payload:
        return target, {"isError": True, "status": status,
                        "error": payload.get("error")}
    result = payload["result"]
    if result.get("isError"):
        return target, {"isError": True, "error": result["content"][0]["text"]}
    return target, result.get("structuredContent")
