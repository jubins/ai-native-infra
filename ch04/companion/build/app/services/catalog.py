"""Catalog service: product lookup, unchanged by this build apart from its data."""
from fastapi import FastAPI, HTTPException

from common import config, db

app = FastAPI(title="catalog")
URL = config.DATABASE_URL


@app.get("/health")
def health():
    return {"status": "ok", "service": "catalog"}


@app.get("/products")
def search(q: str = "", limit: int = 20):
    words = [w for w in q.lower().split() if len(w) > 2] or [""]
    clause = " OR ".join(["name ILIKE %s OR description ILIKE %s"] * len(words))
    params = [p for w in words for p in (f"%{w}%", f"%{w}%")]
    return db.query(f"SELECT id, name, price_cents FROM products WHERE {clause}"
                    " ORDER BY id LIMIT %s", (*params, limit), url=URL)


@app.get("/products/{product_id}")
def get_product(product_id: str):
    row = db.one("SELECT id, name, description, price_cents FROM products WHERE id = %s",
                 (product_id,), url=URL)
    if not row:
        raise HTTPException(404, "not found")
    return row
