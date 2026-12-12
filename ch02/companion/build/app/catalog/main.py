"""Catalog service: product lookup with plain ILIKE search."""
import asyncio
import os
from contextlib import asynccontextmanager

import asyncpg
from fastapi import FastAPI

from common.logs import log

state = {}


@asynccontextmanager
async def lifespan(app):
    for _ in range(60):
        try:
            state["pool"] = await asyncpg.create_pool(os.environ["DATABASE_URL"], max_size=10)
            break
        except (OSError, asyncpg.PostgresError):
            await asyncio.sleep(1)
    log("INFO", "catalog started")
    yield


app = FastAPI(title="catalog", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok", "service": "catalog"}


@app.get("/products")
async def search(q: str = ""):
    async with state["pool"].acquire() as conn:
        rows = await conn.fetch(
            "SELECT id, name, price_cents FROM products WHERE name ILIKE $1 OR description ILIKE $1",
            f"%{q}%")
    return [dict(r) for r in rows]
