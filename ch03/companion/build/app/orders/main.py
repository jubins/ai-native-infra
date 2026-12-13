"""Orders service: a pool of 20 connections to the orders database.

A request that cannot get a connection within ACQUIRE_TIMEOUT_S logs the
ERROR line the triage worker reads:

  <ts> orders-pod-<pod> ERROR timeout acquiring a connection from the pool
       route=<route> db=orders trace=<id> waiting=<n> idle=<n>

GET /pool is the read-only endpoint behind the agent's pool_metrics tool. It
uses its own connection, outside the pool, so it still answers when the pool
is exhausted. GET /orders/reports/daily is a long-running report query that
holds one pooled connection; scripts/exhaust_orders_pool.sh opens 25 of them.
"""
import asyncio
import os
from contextlib import asynccontextmanager

import asyncpg
from fastapi import FastAPI, HTTPException

from common.logs import log, new_trace

POOL_SIZE = int(os.getenv("POOL_SIZE", "20"))
ACQUIRE_TIMEOUT_S = float(os.getenv("ACQUIRE_TIMEOUT_S", "2"))
LONG_QUERY_S = float(os.getenv("LONG_QUERY_S", "1"))

state = {"pool": None, "metrics_conn": None, "in_use": 0, "waiting": 0}


@asynccontextmanager
async def lifespan(app):
    url = os.environ["DATABASE_URL"]
    for _ in range(60):
        try:
            state["pool"] = await asyncpg.create_pool(url, min_size=POOL_SIZE, max_size=POOL_SIZE)
            state["metrics_conn"] = await asyncpg.connect(url)
            break
        except (OSError, asyncpg.PostgresError):
            await asyncio.sleep(1)
    log("INFO", "orders started", pool_size=POOL_SIZE)
    yield
    await state["pool"].close()


app = FastAPI(title="orders", lifespan=lifespan)


@asynccontextmanager
async def connection(route, timeout=None):
    """Acquire from the pool, counting waiters; log an ERROR on timeout."""
    pool = state["pool"]
    state["waiting"] += 1
    try:
        conn = await asyncio.wait_for(pool.acquire(), timeout=timeout or ACQUIRE_TIMEOUT_S)
    except asyncio.TimeoutError:
        log("ERROR", "timeout acquiring a connection from the pool", route=route, db="orders",
            trace=new_trace(), waiting=state["waiting"], idle=pool.get_idle_size())
        raise HTTPException(503, "database busy")
    finally:
        state["waiting"] -= 1
    state["in_use"] += 1
    try:
        yield conn
    finally:
        state["in_use"] -= 1
        await pool.release(conn)


@app.get("/health")
def health():
    return {"status": "ok", "service": "orders"}


@app.get("/pool")
async def pool_metrics():
    pool = state["pool"]
    rows = await state["metrics_conn"].fetch(
        """SELECT pid, round(extract(epoch FROM now() - xact_start)::numeric, 1)::float AS seconds,
                  state, left(query, 120) AS query
           FROM pg_stat_activity
           WHERE datname = 'orders' AND pid <> pg_backend_pid() AND xact_start IS NOT NULL
             AND now() - xact_start > make_interval(secs => $1)
           ORDER BY xact_start LIMIT 10""", LONG_QUERY_S)
    return {"service": "orders", "size": pool.get_size(), "max": POOL_SIZE,
            "in_use": state["in_use"], "idle": pool.get_idle_size(),
            "waiting": state["waiting"], "acquire_timeout_s": ACQUIRE_TIMEOUT_S,
            "long_running": [dict(r) for r in rows]}


@app.get("/orders/reports/daily")
async def daily_report(hold_s: float = 60):
    # A batch job: it queues for a connection instead of timing out after 2 s.
    async with connection("/orders/reports/daily", timeout=min(hold_s, 300) + 30) as conn:
        async with conn.transaction():
            await conn.fetchval("SELECT pg_sleep($1) /* daily order report */",
                                min(hold_s, 300))
    return {"report": "daily", "held_s": hold_s}


@app.get("/orders/{order_id}")
async def get_order(order_id: int):
    async with connection("/orders/{id}") as conn:
        row = await conn.fetchrow(
            "SELECT id, customer_id, status, due_date FROM orders WHERE id = $1", order_id)
    if not row:
        raise HTTPException(404, "not found")
    return dict(row)


@app.get("/orders")
async def list_orders(customer_id: str, limit: int = 20):
    async with connection("/orders") as conn:
        rows = await conn.fetch(
            "SELECT id, customer_id, status, due_date FROM orders WHERE customer_id = $1"
            " ORDER BY created_at DESC LIMIT $2", customer_id, limit)
    return [dict(r) for r in rows]
