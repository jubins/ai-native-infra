"""Listing 4.8 The orders MCP server.

The runnable version is ../build/app/mcp_servers/orders.py.
"""
from datetime import timedelta

from build_helpers import (MCPServer, contracts)  # noqa: F401


server = MCPServer("orders")
server.tools_from_contract(                                     #A
    contracts.get("orders"),
    operations=["get_order", "list_orders"],
    read_only=True)                                             #B
server.cache_tool_list(ttl=timedelta(minutes=10), scope="public")  #C
server.serve(transport="streamable-http")                       #D

# #A Names, descriptions and schemas come from the merged Orders contract, Does NOT
#    sentences included. Nothing is typed twice.
# #B Read-only tools only. Cancelling an order remains an API call that a person or an
#    approved workflow makes.
# #C Sets ttlMs and cacheScope on the tool list. A public list can be cached once at
#    the gateway for every caller.
# #D Stateless by default: any instance can answer any call behind an ordinary load
#    balancer.
