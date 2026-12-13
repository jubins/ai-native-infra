"""Checkout service. The path rules under /checkout stay with the checkout team
(Table 4.1). This build adds one read endpoint for the charges on an order."""
from fastapi import FastAPI

from common import config, db

app = FastAPI(title="checkout")
URL = config.DATABASE_URL


@app.get("/health")
def health():
    return {"status": "ok", "service": "checkout"}


@app.get("/checkout/orders/{order_id}/charges")
def list_charges(order_id: str):
    return db.query("SELECT id, order_id, amount_cents, status, created_at FROM charges"
                    " WHERE order_id = %s ORDER BY created_at", (order_id,), url=URL)
