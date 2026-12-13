"""Checkout service: opens a cart and reads the order it belongs to from orders."""
import asyncio
import os
from contextlib import asynccontextmanager

import asyncpg
import httpx
from fastapi import FastAPI

from common.logs import log, new_trace

ORDERS_URL = os.getenv("ORDERS_URL", "http://orders:8003")
state = {}


@asynccontextmanager
async def lifespan(app):
    for _ in range(60):
        try:
            state["pool"] = await asyncpg.create_pool(os.environ["DATABASE_URL"], max_size=10)
            break
        except (OSError, asyncpg.PostgresError):
            await asyncio.sleep(1)
    log("INFO", "checkout started")
    yield


app = FastAPI(title="checkout", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok", "service": "checkout"}


@app.post("/checkout/carts")
async def open_cart(customer_id: str):
    async with state["pool"].acquire() as conn:
        cart_id = await conn.fetchval(
            "INSERT INTO carts (customer_id) VALUES ($1) RETURNING id", customer_id)
    return {"cart_id": cart_id, "customer_id": customer_id}


@app.get("/checkout/orders/{order_id}")
async def order_status(order_id: int):
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(f"{ORDERS_URL}/orders/{order_id}")
    except httpx.TransportError as exc:
        log("ERROR", "upstream orders connection refused", route="/checkout/orders/{id}",
            trace=new_trace(), error=type(exc).__name__)
        return {"error": "orders unavailable"}
    return r.json()
