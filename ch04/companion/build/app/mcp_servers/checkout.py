"""The checkout MCP server: one read-only tool, list_charges (section 4.7.4).

It offers nothing that can move money or change a cart.

    python -m mcp_servers.checkout
"""
import os
from datetime import timedelta

from .framework import MCPServer, ServiceAPI

Charge = dict
checkout_api = ServiceAPI(os.getenv("CHECKOUT_URL", "http://checkout:8002"))

server = MCPServer("checkout")


@server.tool(read_only=True)
def list_charges(order_id: str) -> list[Charge]:
    """Payment charges and refunds recorded for one order, oldest first.
    Does NOT issue refunds, take payments or change a cart."""
    return checkout_api.get(f"/checkout/orders/{order_id}/charges")


server.cache_tool_list(ttl=timedelta(minutes=10), scope="public")

if __name__ == "__main__":
    server.serve(transport="streamable-http")
