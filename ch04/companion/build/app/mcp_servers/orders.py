"""Listing 4.8 The orders MCP server.

    python -m mcp_servers.orders
"""
import os
from datetime import timedelta

from .framework import MCPServer, ServiceAPI

Order = dict
orders_api = ServiceAPI(os.getenv("ORDERS_URL", "http://orders:8003"))

server = MCPServer("orders")


@server.tool(read_only=True)                                    # A
def get_order(order_id: str) -> Order:
    """Status, items and totals for one order.
    Does NOT return payment details. Use list_charges on the
    checkout server for charges and refunds."""                 # B
    return orders_api.get(f"/orders/{order_id}")                 # C


@server.tool(read_only=True)
def list_orders(customer_id: str, limit: int = 10) -> list[Order]:
    """Recent orders for one customer, newest first."""
    return orders_api.get("/orders", customer=customer_id, limit=limit)


server.cache_tool_list(ttl=timedelta(minutes=10), scope="public")  # D

if __name__ == "__main__":
    server.serve(transport="streamable-http")                    # E

# A Read-only tools only. Cancelling an order remains an API call that a person
#   or an approved workflow makes.
# B The docstring becomes the tool description that the model and the registry
#   both read, exclusion included.
# C The server calls the same API as every other client, so the orders service
#   does not change.
# D Sets ttlMs and cacheScope on the tool list. A public list can be cached once
#   at the gateway for every caller.
# E Stateless by default, so any instance can answer any call behind an
#   ordinary load balancer.
