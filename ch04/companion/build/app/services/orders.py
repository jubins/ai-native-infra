"""Orders service: the API that the orders MCP server and every other client call."""
from fastapi import FastAPI, HTTPException

from common import config, db

app = FastAPI(title="orders")
URL = config.DATABASE_URL
COLUMNS = "id, customer_id, status, items, total_cents, created_at"


@app.get("/health")
def health():
    return {"status": "ok", "service": "orders"}


@app.get("/orders/{order_id}")
def get_order(order_id: str):
    row = db.one(f"SELECT {COLUMNS} FROM orders WHERE id = %s", (order_id,), url=URL)
    if not row:
        raise HTTPException(404, "not found")
    return row


@app.get("/orders")
def list_orders(customer: str, limit: int = 10):
    return db.query(f"SELECT {COLUMNS} FROM orders WHERE customer_id = %s"
                    " ORDER BY created_at DESC LIMIT %s", (customer, limit), url=URL)
