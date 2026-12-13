"""The catalog MCP server: same shape as Listing 4.8 (section 4.7.4).

    python -m mcp_servers.catalog
"""
import os
from datetime import timedelta

from .framework import MCPServer, ServiceAPI

Product = dict
catalog_api = ServiceAPI(os.getenv("CATALOG_URL", "http://catalog:8001"))

server = MCPServer("catalog")


@server.tool(read_only=True)
def search_catalog(query: str, limit: int = 5) -> list[Product]:
    """Search products by name or description.
    Does NOT show stock, prices for a customer's past orders, or order status."""
    return catalog_api.get("/products", q=query, limit=limit)


@server.tool(read_only=True)
def get_product(product_id: str) -> Product:
    """Name, description and price of one product.
    Does NOT show stock or delivery dates."""
    return catalog_api.get(f"/products/{product_id}")


server.cache_tool_list(ttl=timedelta(minutes=10), scope="public")

if __name__ == "__main__":
    server.serve(transport="streamable-http")
